from __future__ import annotations

import difflib
import math
import re
import shlex
from dataclasses import dataclass, replace
from typing import Any, Callable, Sequence

import numpy as np
import pandas as pd

from .expr import ExprError, evaluate_frame
from .meta import ColumnMeta, Quantity
from .readers import melt
from .store import Dataset, to_frame

__all__ = ["TransformError", "ratio", "normalize", "hist", "rebin", "median_range", "mean_se", "quantiles",
           "kde_reflect", "cumulative", "powerlaw", "powerlaw_fit", "powerlaw_table", "aggregate", "derive",
           "where", "sort", "apply", "melt", "PowerLaw", "OPS"]


class TransformError(ValueError):
    pass


def as_dataset(data: Any, name: str = "data", column: str = "value") -> Dataset:
    if isinstance(data, Dataset):
        return data
    if isinstance(data, np.ndarray) and data.ndim == 1 and not data.dtype.names:
        return Dataset(name, pd.DataFrame({column: data}))
    if isinstance(data, (list, tuple)) and data and all(isinstance(v, (int, float, np.number)) for v in data):
        return Dataset(name, pd.DataFrame({column: np.asarray(data, dtype=float)}))
    return Dataset(name, to_frame(data))


def need(ds: Dataset, *cols: str | None) -> None:
    for c in cols:
        if c is not None and c not in ds.frame.columns:
            hint = difflib.get_close_matches(c, ds.columns, n=1)
            extra = f"; did you mean {hint[0]!r}?" if hint else f" (columns: {', '.join(ds.columns)})"
            raise TransformError(f"dataset {ds.name!r} has no column {c!r}{extra}")


def listify(x: Any) -> list:
    if x is None:
        return []
    if isinstance(x, str):
        return [p.strip() for p in x.split(",") if p.strip()]
    return list(x)


def numeric(ds: Dataset, c: str) -> bool:
    return pd.api.types.is_numeric_dtype(ds.frame[c].dtype) and not pd.api.types.is_bool_dtype(ds.frame[c].dtype)


def err_names(ds: Dataset) -> set[str]:
    out = {c for c in ds.columns if ds.role(c) == "err"}
    for c in ds.columns:
        lo, hi = ds.err_columns(c)
        out |= {x for x in (lo, hi) if x}
    return out


def default_by(ds: Dataset, by: Any) -> list[str]:
    if by is not None:
        cols = listify(by)
        need(ds, *cols)
        return cols
    s = ds.series_column()
    return [s] if s else []


def categorical(ds: Dataset, exclude: set[str]) -> list[str]:
    out = []
    for c in ds.columns:
        if c in exclude:
            continue
        if ds.role(c) in ("key", "series", "flag") or not numeric(ds, c):
            if ds.role(c) != "text":
                out.append(c)
    return out


def split_columns(ds: Dataset, over: str, values: Any = None) -> tuple[list[str], list[str]]:
    need(ds, over)
    errs = err_names(ds)
    texts = {c for c in ds.columns if ds.role(c) == "text"}
    exclude = {over} | errs | texts
    cats = categorical(ds, exclude)
    nums = [c for c in ds.columns if c not in exclude and c not in cats and numeric(ds, c)]
    vals = listify(values)
    if vals:
        need(ds, *vals)
        return cats + [c for c in nums if c not in vals], vals
    coords, outs = [], []
    groups = [g for _, g in ds.frame.groupby(cats, sort=False, dropna=False)] if cats else [ds.frame]
    for c in nums:
        same = True
        for g in groups:
            ref = None
            for _, sub in g.groupby(over, sort=False, dropna=False):
                v = np.sort(sub[c].to_numpy(dtype=float, na_value=np.nan))
                if ref is None:
                    ref = v
                elif v.shape != ref.shape or not np.allclose(v, ref, equal_nan=True, rtol=0, atol=0):
                    same = False
                    break
            if not same:
                break
        (coords if same else outs).append(c)
    if not outs:
        raise TransformError(f"no value column varies over {over!r} in {ds.name!r}; name the column with 'of'")
    return cats + coords, outs


def grouped(frame: pd.DataFrame, by: list[str]):
    if by:
        return frame.groupby(by, sort=False, dropna=False)
    return frame.groupby(np.zeros(len(frame), dtype=int), sort=False)


def finish_groups(agg: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    if by:
        return agg.reset_index()
    return agg.reset_index(drop=True)


def frac(q: float) -> float:
    q = float(q)
    return q / 100.0 if q > 1 else q


def spread_meta(ds: Dataset, v: str, lo: str, hi: str, kind: str, over: str) -> dict[str, ColumnMeta]:
    base = ds.meta.get(v, ColumnMeta("value"))
    extra = dict(base.extra)
    extra.update({"spread": kind, "over": over})
    return {v: replace(base, err=None, err_lo=lo, err_hi=hi, extra=extra),
            lo: ColumnMeta("err", extra={"of": v, "side": "lo", "kind": kind}),
            hi: ColumnMeta("err", extra={"of": v, "side": "hi", "kind": kind})}


def median_range(ds: Dataset, over: str = "replicate", values: Any = None, lo: float = 0.0, hi: float = 1.0,
                 count: str | None = "n") -> Dataset:
    by, vals = split_columns(ds, over, values)
    qlo, qhi = frac(lo), frac(hi)
    g = grouped(ds.frame, by)
    parts = {}
    meta: dict[str, ColumnMeta] = {}
    for v in vals:
        med = g[v].median()
        parts[v] = med
        parts[f"{v}_err_lo"] = (med - g[v].quantile(qlo)).clip(lower=0)
        parts[f"{v}_err_hi"] = (g[v].quantile(qhi) - med).clip(lower=0)
        meta.update(spread_meta(ds, v, f"{v}_err_lo", f"{v}_err_hi", "median_range", over))
    if count and count not in by and count not in vals:
        parts[count] = g[vals[0]].count()
        meta[count] = ColumnMeta("text")
    frame = finish_groups(pd.DataFrame(parts), by)
    out = ds.derive(frame, meta=meta, attrs={"spread": {"kind": "median_range", "over": over, "lo": qlo,
                                                        "hi": qhi}})
    return out


def mean_se(ds: Dataset, over: str = "replicate", values: Any = None, count: str | None = "n") -> Dataset:
    by, vals = split_columns(ds, over, values)
    g = grouped(ds.frame, by)
    parts = {}
    meta: dict[str, ColumnMeta] = {}
    for v in vals:
        n = g[v].count()
        parts[v] = g[v].mean()
        se = g[v].std(ddof=1) / np.sqrt(n)
        parts[f"{v}_se"] = se.where(n > 1, 0.0)
        base = ds.meta.get(v, ColumnMeta("value"))
        extra = {**base.extra, "spread": "mean_se", "over": over}
        meta[v] = replace(base, err=f"{v}_se", err_lo=None, err_hi=None, extra=extra)
        meta[f"{v}_se"] = ColumnMeta("err", extra={"of": v, "kind": "mean_se"})
    if count and count not in by and count not in vals:
        parts[count] = g[vals[0]].count()
        meta[count] = ColumnMeta("text")
    frame = finish_groups(pd.DataFrame(parts), by)
    return ds.derive(frame, meta=meta, attrs={"spread": {"kind": "mean_se", "over": over}})


def err_pair(ds: Dataset, frame: pd.DataFrame, c: str) -> tuple[np.ndarray, np.ndarray]:
    lo, hi = ds.err_columns(c)
    n = len(frame)
    if lo is None or lo not in frame.columns:
        return np.zeros(n), np.zeros(n)
    hi = hi if hi in frame.columns else lo
    return frame[lo].to_numpy(dtype=float, na_value=np.nan), frame[hi].to_numpy(dtype=float, na_value=np.nan)


def quad_ratio(a, b, ealo, eahi, eblo, ebhi) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    with np.errstate(all="ignore"):
        r = a / b
        lo = np.abs(r) * np.hypot(ealo / a, eblo / b)
        hi = np.abs(r) * np.hypot(eahi / a, ebhi / b)
    return r, lo, hi


def ratio_columns(ds: Dataset, a: str, b: str, name: str | None) -> Dataset:
    name = name or f"{a}_over_{b}"
    f = ds.frame
    ea, eb = err_pair(ds, f, a), err_pair(ds, f, b)
    r, lo, hi = quad_ratio(f[a].to_numpy(dtype=float), f[b].to_numpy(dtype=float), ea[0], ea[1], eb[0], eb[1])
    frame = f.copy()
    frame[name] = r
    meta = {name: ColumnMeta("value", Quantity(name, label=f"{a} / {b}"), extra={"ratio_to": b})}
    if ds.err_columns(a)[0] or ds.err_columns(b)[0]:
        frame[f"{name}_err_lo"] = lo
        frame[f"{name}_err_hi"] = hi
        meta[name] = replace(meta[name], err_lo=f"{name}_err_lo", err_hi=f"{name}_err_hi")
        meta[f"{name}_err_lo"] = ColumnMeta("err", extra={"of": name, "side": "lo"})
        meta[f"{name}_err_hi"] = ColumnMeta("err", extra={"of": name, "side": "hi"})
    return ds.derive(frame, meta=meta)


def ratio(ds: Dataset, a: str, b: str, on: Any = None, values: Any = None, series: str | None = None,
          name: str | None = None, keep_reference: bool = False) -> Dataset:
    if a in ds.frame.columns and b in ds.frame.columns:
        return ratio_columns(ds, a, b, name)
    scol = series or ds.series_column()
    if scol is None:
        raise TransformError(f"ratio {a} / {b}: {a!r} and {b!r} are not columns and {ds.name!r} has no series column")
    need(ds, scol)
    levels = [str(x) for x in ds.levels(scol)]
    if b not in levels:
        hint = difflib.get_close_matches(b, levels, n=1)
        raise TransformError(f"ratio: no series {b!r} in {ds.name!r}" + (f"; did you mean {hint[0]!r}?" if hint
                                                                           else f" (series: {', '.join(levels)})"))
    nums = [x for x in levels if x != b] if a.strip() in ("*", "all") else listify(a)
    for x in nums:
        if x not in levels:
            hint = difflib.get_close_matches(x, levels, n=1)
            raise TransformError(f"ratio: no series {x!r} in {ds.name!r}" +
                                 (f"; did you mean {hint[0]!r}?" if hint else f" (series: {', '.join(levels)})"))
    errs = err_names(ds)
    texts = {c for c in ds.columns if ds.role(c) == "text"}
    if on is None:
        keys = [c for c in ds.columns if c != scol and c not in errs and c not in texts and ds.role(c) == "key"]
        if not keys:
            first = [c for c in ds.columns if c != scol and c not in errs and c not in texts and numeric(ds, c)]
            keys = first[:1]
        on = keys
    on = listify(on)
    need(ds, *on)
    vals = listify(values) or [c for c in ds.columns if c not in on and c != scol and c not in errs
                               and c not in texts and numeric(ds, c) and ds.role(c) == "value"]
    if not vals:
        raise TransformError(f"ratio: no value column to divide in {ds.name!r}")
    sstr = ds.frame[scol].astype(str)
    den = ds.frame[sstr == b]
    parts = []
    for level in nums + ([b] if keep_reference else []):
        num = ds.frame[sstr == level]
        m = num.merge(den, on=on, how="left", suffixes=("", "__den"), sort=False)
        cols = {c: (c if c in on else f"{c}__den") for c in den.columns}
        if len(on) == 1 and numeric(ds, on[0]) and len(num) and m[cols[vals[0]]].isna().all():
            m = num.copy()
            xd = den[on[0]].to_numpy(dtype=float)
            order = np.argsort(xd)
            xn = num[on[0]].to_numpy(dtype=float)
            for c in den.columns:
                if c in on or not numeric(ds, c):
                    continue
                yd = den[c].to_numpy(dtype=float)[order]
                m[f"{c}__den"] = np.interp(xn, xd[order], yd, left=np.nan, right=np.nan)
        out = m[[c for c in num.columns]].copy()
        for v in vals:
            ea = err_pair(ds, m, v)
            dlo, dhi = ds.err_columns(v)
            if dlo is not None and f"{dlo}__den" in m.columns:
                eb = (m[f"{dlo}__den"].to_numpy(dtype=float), m[f"{dhi or dlo}__den"].to_numpy(dtype=float))
            else:
                eb = (np.zeros(len(m)), np.zeros(len(m)))
            r, lo, hi = quad_ratio(m[v].to_numpy(dtype=float), m[f"{v}__den"].to_numpy(dtype=float),
                                   ea[0], ea[1], eb[0], eb[1])
            out[v] = r
            out[f"{v}_err_lo"] = lo
            out[f"{v}_err_hi"] = hi
        parts.append(out)
    frame = pd.concat(parts, ignore_index=True) if parts else ds.frame.iloc[:0].copy()
    fresh = {f"{v}_err_{s}" for v in vals for s in ("lo", "hi")}
    stale = {c for v in vals for c in ds.err_columns(v) if c} - fresh
    frame = frame.drop(columns=[c for c in stale if c in frame.columns])
    meta: dict[str, ColumnMeta] = {}
    for v in vals:
        base = ds.meta.get(v, ColumnMeta("value"))
        meta[v] = replace(base, err=None, err_lo=f"{v}_err_lo", err_hi=f"{v}_err_hi",
                          extra={**base.extra, "ratio_to": b})
        meta[f"{v}_err_lo"] = ColumnMeta("err", extra={"of": v, "side": "lo"})
        meta[f"{v}_err_hi"] = ColumnMeta("err", extra={"of": v, "side": "hi"})
    out_ds = ds.derive(frame, meta=meta, attrs={"ratio_to": b})
    for c in list(out_ds.meta):
        if c not in out_ds.frame.columns:
            del out_ds.meta[c]
    return out_ds


def scale_group(ds: Dataset, frame: pd.DataFrame, col: str, factor: np.ndarray) -> None:
    frame[col] = frame[col].to_numpy(dtype=float) * factor
    lo, hi = ds.err_columns(col)
    for e in {lo, hi} - {None}:
        if e in frame.columns:
            frame[e] = frame[e].to_numpy(dtype=float) * factor


def normalize(ds: Dataset, col: str, by: Any = None, to: Any = "sum", x: str | None = None) -> Dataset:
    need(ds, col, x)
    by = default_by(ds, by)
    frame = ds.frame.copy()
    frame[col] = frame[col].astype(float)
    factor = np.ones(len(frame))
    keys = grouped(frame, by).ngroup().to_numpy() if by else np.zeros(len(frame), dtype=int)
    for k in np.unique(keys):
        idx = np.flatnonzero(keys == k)
        y = frame[col].to_numpy(dtype=float)[idx]
        if isinstance(to, (int, float)) and not isinstance(to, bool):
            d = float(to)
        elif to == "sum":
            d = np.nansum(y)
        elif to == "max":
            d = np.nanmax(np.abs(y)) if y.size else 1.0
        elif to in ("first", "last"):
            xs = frame[x].to_numpy(dtype=float)[idx] if x else np.arange(idx.size)
            d = y[np.argmin(xs)] if to == "first" else y[np.argmax(xs)]
        elif to == "area":
            if x is None:
                raise TransformError("normalize to area needs x")
            xs = frame[x].to_numpy(dtype=float)[idx]
            o = np.argsort(xs)
            d = np.trapezoid(y[o], xs[o])
        else:
            raise TransformError(f"normalize: unknown target {to!r} (sum, max, area, first, last or a number)")
        factor[idx] = 1.0 / d if d not in (0, 0.0) and np.isfinite(d) else np.nan
    scale_group(ds, frame, col, factor)
    base = ds.meta.get(col, ColumnMeta("value"))
    meta = {col: replace(base, extra={**base.extra, "normalized": to if isinstance(to, str) else float(to)})}
    return ds.derive(frame, meta=meta)


def edges_for(values: np.ndarray, bins: Any, rng: Any) -> np.ndarray:
    if isinstance(bins, (list, tuple, np.ndarray)):
        e = np.asarray(bins, dtype=float)
        if e.ndim != 1 or e.size < 2 or np.any(np.diff(e) <= 0):
            raise TransformError("hist: edges must be increasing with at least two values")
        return e
    finite = values[np.isfinite(values)]
    lo, hi = (None, None) if rng is None else rng
    lo = float(np.min(finite)) if lo is None and finite.size else (0.0 if lo is None else float(lo))
    hi = float(np.max(finite)) if hi is None and finite.size else (1.0 if hi is None else float(hi))
    if hi <= lo:
        hi = lo + 1.0
    if isinstance(bins, str):
        return np.histogram_bin_edges(finite, bins=bins, range=(lo, hi))
    return np.linspace(lo, hi, int(bins) + 1)


def hist(data: Any, col: str | None = None, bins: Any = 10, range: Any = None, density: bool = False,
         percent: bool = False, weights: str | None = None, by: Any = None, value: str | None = None) -> Dataset:
    ds = as_dataset(data)
    col = col or ("value" if "value" in ds.columns else ds.columns[0])
    need(ds, col, weights)
    by = listify(by) if by is not None else ([] if ds.series_column() is None else [ds.series_column()])
    need(ds, *by)
    allv = ds.frame[col].to_numpy(dtype=float)
    e = edges_for(allv, bins, range)
    widths = np.diff(e)
    mode = "percent" if percent else ("density" if density else "count")
    value = value or mode
    rows = []
    frame = ds.frame
    groups = [((), frame)] if not by else list(frame.groupby(by, sort=False, dropna=False))
    for keys, sub in groups:
        v = sub[col].to_numpy(dtype=float)
        w = sub[weights].to_numpy(dtype=float) if weights else np.ones(v.size)
        ok = np.isfinite(v) & np.isfinite(w)
        c, _ = np.histogram(v[ok], bins=e, weights=w[ok])
        c2, _ = np.histogram(v[ok], bins=e, weights=w[ok] ** 2)
        total = w[ok].sum()
        y, err = c.astype(float), np.sqrt(c2)
        if percent or density:
            norm = total if total else np.nan
            y, err = y / norm, err / norm
            if density:
                y, err = y / widths, err / widths
            if percent:
                y, err = 100 * y, 100 * err
        keys = keys if isinstance(keys, tuple) else (keys,)
        part = {b: np.repeat(np.asarray([k], dtype=object), e.size - 1) for b, k in zip(by, keys)}
        part.update({f"{col}_lo": e[:-1], f"{col}_hi": e[1:], col: 0.5 * (e[:-1] + e[1:]), value: y,
                     f"{value}_err": err})
        rows.append(pd.DataFrame(part))
    out = pd.concat(rows, ignore_index=True)
    for b in by:
        out[b] = out[b].astype(ds.frame[b].dtype) if not numeric(ds, b) else pd.to_numeric(out[b])
    q = ds.quantity(col)
    unit = f"{q.unit}$^{{-1}}$" if density and q.unit and not percent else None
    label = {"count": "counts", "density": "probability density", "percent": "percent"}[mode]
    if density and percent:
        label = "percent per bin width"
    meta = {col: ds.meta.get(col, ColumnMeta("value", q)), f"{col}_lo": ColumnMeta("text"),
            f"{col}_hi": ColumnMeta("text"),
            value: ColumnMeta("value", Quantity(value, label=label, unit=unit), err=f"{value}_err",
                              extra={"hist": mode}),
            f"{value}_err": ColumnMeta("err", extra={"of": value})}
    meta = {k: v for k, v in meta.items()}
    keep = {k: v for k, v in ds.meta.items() if k in by}
    keep.update(meta)
    return Dataset(ds.name, out, keep, {**ds.attrs, "hist": {"column": col, "bins": int(e.size - 1),
                                                           "range": [float(e[0]), float(e[-1])], "mode": mode}},
                   ds.source, ds.digest)


def rebin(ds: Dataset, x: str, y: str, edges: Any, how: str = "sum", by: Any = None) -> Dataset:
    need(ds, x, y)
    e = np.asarray(edges, dtype=float)
    if e.ndim != 1 or e.size < 2 or np.any(np.diff(e) <= 0):
        raise TransformError("rebin: edges must be increasing with at least two values")
    by = default_by(ds, by)
    lo_c, hi_c = f"{x}_lo", f"{x}_hi"
    has_w = lo_c in ds.columns and hi_c in ds.columns
    elo, ehi = ds.err_columns(y)
    parts = []
    groups = [((), ds.frame)] if not by else list(ds.frame.groupby(by, sort=False, dropna=False))
    for keys, sub in groups:
        xc = sub[x].to_numpy(dtype=float)
        yv = sub[y].to_numpy(dtype=float)
        w = (sub[hi_c] - sub[lo_c]).to_numpy(dtype=float) if has_w else np.ones(xc.size)
        ev = sub[elo].to_numpy(dtype=float) if elo and elo in sub.columns else np.zeros(xc.size)
        idx = np.digitize(xc, e) - 1
        ok = (idx >= 0) & (idx < e.size - 1) & np.isfinite(yv)
        nb = e.size - 1
        if how == "sum":
            yy = np.bincount(idx[ok], yv[ok], nb)
            ee = np.sqrt(np.bincount(idx[ok], ev[ok] ** 2, nb))
        elif how in ("mean", "density"):
            ww = np.bincount(idx[ok], w[ok], nb)
            with np.errstate(all="ignore"):
                yy = np.bincount(idx[ok], yv[ok] * w[ok], nb) / ww
                ee = np.sqrt(np.bincount(idx[ok], (ev[ok] * w[ok]) ** 2, nb)) / ww
        else:
            raise TransformError(f"rebin: how must be sum, mean or density (got {how!r})")
        keys = keys if isinstance(keys, tuple) else (keys,)
        part = pd.DataFrame({lo_c: e[:-1], hi_c: e[1:], x: 0.5 * (e[:-1] + e[1:]), y: yy})
        if elo:
            part[f"{y}_err"] = ee
        for b, k in zip(by, keys):
            part.insert(0, b, k)
        parts.append(part)
    frame = pd.concat(parts, ignore_index=True)
    for b in by:
        frame[b] = frame[b].astype(ds.frame[b].dtype)
    base = ds.meta.get(y, ColumnMeta("value"))
    meta = {lo_c: ColumnMeta("text"), hi_c: ColumnMeta("text")}
    if elo:
        meta[y] = replace(base, err=f"{y}_err", err_lo=None, err_hi=None)
        meta[f"{y}_err"] = ColumnMeta("err", extra={"of": y})
    out = ds.derive(frame, meta=meta)
    return out


def quantiles(ds: Dataset, col: str, qs: Sequence[float] = (0.05, 0.25, 0.5, 0.75, 0.95), by: Any = None,
              wide: bool = False) -> Dataset:
    need(ds, col)
    by = default_by(ds, by)
    qs = [frac(q) for q in qs]
    g = grouped(ds.frame, by)
    if wide:
        parts = {f"q{round(q * 100):02d}": g[col].quantile(q) for q in qs}
        frame = finish_groups(pd.DataFrame(parts), by)
        meta = {k: ds.meta.get(col, ColumnMeta("value", ds.quantity(col))) for k in parts}
        return ds.derive(frame, meta=meta)
    rows = []
    for q in qs:
        part = finish_groups(g[col].quantile(q).to_frame(col), by)
        part.insert(len(by), "q", q)
        rows.append(part)
    frame = pd.concat(rows, ignore_index=True)
    return ds.derive(frame, meta={"q": ColumnMeta("key", Quantity("q", label="quantile"))})


def bandwidth(x: np.ndarray, bw: Any, w: np.ndarray | None = None) -> float:
    n = x.size if w is None else (w.sum() ** 2 / (w ** 2).sum())
    if w is None:
        sd = np.std(x, ddof=1) if x.size > 1 else 1.0
    else:
        mu = np.average(x, weights=w)
        sd = math.sqrt(np.average((x - mu) ** 2, weights=w) * n / max(n - 1, 1))
    if not np.isfinite(sd) or sd <= 0:
        sd = 1.0
    if bw is None or bw == "scott":
        return float(sd * n ** (-1 / 5))
    if bw == "silverman":
        return float(sd * (n * 3 / 4) ** (-1 / 5))
    try:
        h = float(bw)
    except (TypeError, ValueError):
        raise TransformError(f"kde: bw must be scott, silverman or a number (got {bw!r})") from None
    if h <= 0:
        raise TransformError("kde: bw must be positive")
    return h


def kde_numpy(pts: np.ndarray, wts: np.ndarray, grid: np.ndarray, h: float) -> np.ndarray:
    out = np.zeros(grid.size)
    norm = 1.0 / (h * math.sqrt(2 * math.pi))
    step = max(1, 2_000_000 // max(grid.size, 1))
    for i in range(0, pts.size, step):
        d = (grid[:, None] - pts[None, i:i + step]) / h
        out += (np.exp(-0.5 * d * d) * wts[None, i:i + step]).sum(axis=1)
    return out * norm


def kde_scipy(pts: np.ndarray, wts: np.ndarray, grid: np.ndarray, h: float) -> np.ndarray | None:
    try:
        from scipy.stats import gaussian_kde
    except ImportError:
        return None
    if pts.size < 2:
        return None
    total = wts.sum()
    k = gaussian_kde(pts, weights=wts / total)
    k.set_bandwidth(h / math.sqrt(k.covariance[0, 0] / k.factor ** 2))
    return k(grid) * total


def kde_curve(x: np.ndarray, w: np.ndarray | None, bounds: tuple, grid: Any, bw: Any,
              engine: str = "auto") -> tuple[np.ndarray, np.ndarray]:
    ok = np.isfinite(x)
    if w is not None:
        ok &= np.isfinite(w)
    x = x[ok]
    w = None if w is None else w[ok]
    if x.size == 0:
        return np.array([]), np.array([])
    lo, hi = bounds
    h = bandwidth(x, bw, w)
    if lo is not None and hi is not None and hi <= lo:
        raise TransformError(f"kde: bounds {lo}..{hi} are empty")
    if lo is not None:
        x = np.clip(x, lo, None)
    if hi is not None:
        x = np.clip(x, None, hi)
    a = float(lo) if lo is not None else float(x.min() - 3 * h)
    b = float(hi) if hi is not None else float(x.max() + 3 * h)
    gx = np.asarray(grid, dtype=float) if isinstance(grid, (list, tuple, np.ndarray)) else np.linspace(a, b, int(grid))
    wts = np.ones(x.size) if w is None else np.asarray(w, dtype=float)
    pts = [x]
    if lo is not None:
        pts.append(2 * lo - x)
    if hi is not None:
        pts.append(2 * hi - x)
    allp = np.concatenate(pts)
    allw = np.tile(wts, len(pts))
    dens = kde_scipy(allp, allw, gx, h) if engine in ("auto", "scipy") else None
    if dens is None:
        if engine == "scipy":
            raise TransformError("kde: scipy is not available")
        dens = kde_numpy(allp, allw, gx, h)
    dens = dens / wts.sum()
    if lo is not None:
        dens[gx < lo] = 0.0
    if hi is not None:
        dens[gx > hi] = 0.0
    return gx, dens


def kde_reflect(ds: Any, col: str | None = None, bounds: Any = (None, None), grid: Any = 256, bw: Any = "scott",
                by: Any = None, weights: str | None = None, value: str = "density", engine: str = "auto") -> Dataset:
    ds = as_dataset(ds)
    col = col or ("value" if "value" in ds.columns else ds.columns[0])
    need(ds, col, weights)
    by = default_by(ds, by)
    bounds = tuple(bounds) if bounds is not None else (None, None)
    if len(bounds) != 2:
        raise TransformError("kde: bounds must be (lo, hi)")
    parts = []
    groups = [((), ds.frame)] if not by else list(ds.frame.groupby(by, sort=False, dropna=False))
    for keys, sub in groups:
        w = sub[weights].to_numpy(dtype=float) if weights else None
        gx, d = kde_curve(sub[col].to_numpy(dtype=float), w, bounds, grid, bw, engine)
        part = pd.DataFrame({col: gx, value: d})
        keys = keys if isinstance(keys, tuple) else (keys,)
        for b, k in zip(by, keys):
            part.insert(0, b, k)
        parts.append(part)
    frame = pd.concat(parts, ignore_index=True)
    for b in by:
        frame[b] = frame[b].astype(ds.frame[b].dtype)
    meta = {value: ColumnMeta("value", Quantity(value, label="density"), extra={"kde": True})}
    return ds.derive(frame, meta=meta, attrs={"kde": {"column": col, "bounds": list(bounds), "bw": str(bw)}})


def cumulative(ds: Dataset, col: str, x: str | None = None, by: Any = None, normalize: bool = False,
               reverse: bool = False, name: str | None = None) -> Dataset:
    need(ds, col, x)
    by = default_by(ds, by)
    parts = []
    groups = [((), ds.frame)] if not by else list(ds.frame.groupby(by, sort=False, dropna=False))
    if x is None:
        name = name or "cdf"
        for keys, sub in groups:
            v = np.sort(sub[col].to_numpy(dtype=float))
            v = v[np.isfinite(v)]
            n = v.size
            c = np.arange(1, n + 1) / n if n else np.array([])
            if reverse:
                c = 1.0 - c + (1.0 / n if n else 0)
            if not normalize:
                c = c * n
            part = pd.DataFrame({col: v, name: c})
            keys = keys if isinstance(keys, tuple) else (keys,)
            for b, k in zip(by, keys):
                part.insert(0, b, k)
            parts.append(part)
        frame = pd.concat(parts, ignore_index=True)
        for b in by:
            frame[b] = frame[b].astype(ds.frame[b].dtype)
        label = "cumulative fraction" if normalize else "cumulative count"
        meta = {name: ColumnMeta("value", Quantity(name, label=label))}
        return Dataset(ds.name, frame, {**{k: v for k, v in ds.meta.items() if k in frame.columns}, **meta},
                       dict(ds.attrs), ds.source, ds.digest)
    name = name or f"{col}_cum"
    for keys, sub in groups:
        sub = sub.sort_values(x, ascending=not reverse, kind="stable").copy()
        c = np.nancumsum(sub[col].to_numpy(dtype=float))
        if normalize and c.size and c[-1]:
            c = c / c[-1]
        sub[name] = c
        parts.append(sub)
    frame = pd.concat(parts, ignore_index=True)
    q = ds.quantity(col)
    meta = {name: ColumnMeta("value", Quantity(name, label=f"cumulative {q.label or col}"))}
    return ds.derive(frame, meta=meta)


@dataclass(frozen=True)
class PowerLaw:
    slope: float
    prefactor: float
    slope_err: float
    prefactor_err: float
    n: int

    def __call__(self, x):
        return self.prefactor * np.power(np.asarray(x, dtype=float), self.slope)

    def as_dict(self) -> dict:
        return {"slope": self.slope, "prefactor": self.prefactor, "slope_err": self.slope_err,
                "prefactor_err": self.prefactor_err, "n": self.n}


def powerlaw_fit(x: Any, y: Any, xmin: float | None = None, xmax: float | None = None) -> PowerLaw:
    x = np.asarray(x, dtype=float)
    y = np.asarray(y, dtype=float)
    ok = np.isfinite(x) & np.isfinite(y) & (x > 0) & (y > 0)
    if xmin is not None:
        ok &= x >= xmin
    if xmax is not None:
        ok &= x <= xmax
    n = int(ok.sum())
    if n < 2:
        raise TransformError(f"powerlaw: need at least two positive points (have {n})")
    lx, ly = np.log(x[ok]), np.log(y[ok])
    A = np.vstack([lx, np.ones(n)]).T
    coef, res, _, _ = np.linalg.lstsq(A, ly, rcond=None)
    s, c = float(coef[0]), float(coef[1])
    if n > 2:
        resid = ly - (s * lx + c)
        s2 = float(resid @ resid) / (n - 2)
        cov = s2 * np.linalg.inv(A.T @ A)
        se_s, se_c = math.sqrt(cov[0, 0]), math.sqrt(cov[1, 1])
    else:
        se_s = se_c = 0.0
    pre = math.exp(c)
    return PowerLaw(s, pre, se_s, pre * se_c, n)


def powerlaw(ds: Dataset, x: str, y: str, by: Any = None, xmin: float | None = None, xmax: float | None = None,
             name: str | None = None) -> Dataset:
    need(ds, x, y)
    by = default_by(ds, by)
    name = name or f"{y}_fit"
    frame = ds.frame.copy()
    fitted = np.full(len(frame), np.nan)
    fits: dict[str, dict] = {}
    keys = grouped(frame, by).ngroup().to_numpy() if by else np.zeros(len(frame), dtype=int)
    labels = {}
    for k in np.unique(keys):
        idx = np.flatnonzero(keys == k)
        p = powerlaw_fit(frame[x].to_numpy(dtype=float)[idx], frame[y].to_numpy(dtype=float)[idx], xmin, xmax)
        fitted[idx] = p(frame[x].to_numpy(dtype=float)[idx])
        label = "all" if not by else "/".join(str(frame[b].iloc[idx[0]]) for b in by)
        labels[label] = p
        fits[label] = p.as_dict()
    frame[name] = fitted
    base = ds.meta.get(y, ColumnMeta("value"))
    meta = {name: ColumnMeta("value", base.quantity, extra={"fit": "powerlaw", "of": y})}
    attrs = {"powerlaw": fits["all"] if not by else fits}
    if not by:
        attrs.update({"slope": fits["all"]["slope"], "prefactor": fits["all"]["prefactor"]})
    return ds.derive(frame, meta=meta, attrs=attrs)


def powerlaw_table(ds: Dataset, x: str, y: str, by: Any = None, xmin: float | None = None,
                   xmax: float | None = None) -> Dataset:
    need(ds, x, y)
    by = default_by(ds, by)
    rows = []
    groups = [((), ds.frame)] if not by else list(ds.frame.groupby(by, sort=False, dropna=False))
    for keys, sub in groups:
        p = powerlaw_fit(sub[x], sub[y], xmin, xmax)
        keys = keys if isinstance(keys, tuple) else (keys,)
        rows.append({**dict(zip(by, keys)), **p.as_dict()})
    frame = pd.DataFrame(rows)
    return ds.derive(frame, meta={"n": ColumnMeta("text")})


AGG = {"mean", "median", "sum", "min", "max", "std", "count", "first", "last", "sem", "var", "size"}


def aggregate(ds: Dataset, by: Any, how: Any = "mean", values: Any = None) -> Dataset:
    by = listify(by)
    need(ds, *by)
    errs = err_names(ds)
    if isinstance(how, dict):
        spec = dict(how)
    else:
        if how not in AGG:
            raise TransformError(f"aggregate: unknown function {how!r} ({', '.join(sorted(AGG))})")
        vals = listify(values) or [c for c in ds.columns if c not in by and c not in errs and numeric(ds, c)]
        spec = {v: how for v in vals}
    need(ds, *spec)
    g = grouped(ds.frame, by)
    frame = finish_groups(g.agg(spec), by)
    return ds.derive(frame)


def derive(ds: Dataset, name: str, expr: str, meta: Any = None) -> Dataset:
    try:
        vals = evaluate_frame(expr, ds.frame)
    except ExprError as e:
        raise TransformError(f"derive {name}: {e}") from None
    return ds.with_column(name, vals, meta)


def where(ds: Dataset, expr: str) -> Dataset:
    try:
        mask = evaluate_frame(expr, ds.frame)
    except ExprError as e:
        raise TransformError(f"where: {e}") from None
    return ds.where(np.asarray(mask, dtype=bool))


def sort(ds: Dataset, cols: Any, descending: bool = False) -> Dataset:
    cols = listify(cols)
    need(ds, *cols)
    return ds.derive(ds.frame.sort_values(cols, ascending=not descending, kind="stable"))


RANGE = re.compile(r"^(-?[\w.+]*?)\.\.(-?[\w.+]*)$")


def number(t: str) -> Any:
    try:
        return int(t)
    except ValueError:
        pass
    try:
        return float(t)
    except ValueError:
        return t


def span(t: Any) -> tuple:
    if isinstance(t, (tuple, list)) and len(t) == 2:
        return tuple(t)
    m = RANGE.match(str(t))
    if not m:
        raise TransformError(f"expected a range like 0..1, got {t!r}")
    lo, hi = m.group(1), m.group(2)
    return (float(lo) if lo else None, float(hi) if hi else None)


def tokens(text: str) -> list[str]:
    try:
        raw = shlex.split(text.replace(",", " , "), posix=True)
    except ValueError as e:
        raise TransformError(f"cannot read {text!r}: {e}") from None
    out: list[str] = []
    join = False
    for t in raw:
        if t == ",":
            join = True
            continue
        if join and out:
            out[-1] = out[-1] + "," + t
        else:
            out.append(t)
        join = False
    return out


def args_of(text: str, keywords: set[str], flags: set[str]) -> tuple[list[str], dict[str, Any]]:
    pos: list[str] = []
    kw: dict[str, Any] = {}
    toks = tokens(text)
    i = 0
    while i < len(toks):
        t = toks[i]
        if t in flags:
            kw[t] = True
        elif t in keywords:
            if i + 1 >= len(toks):
                raise TransformError(f"{t!r} needs a value")
            kw[t] = toks[i + 1]
            i += 1
        elif "=" in t and t.split("=", 1)[0] in keywords:
            k, v = t.split("=", 1)
            kw[k] = v
        else:
            pos.append(t)
        i += 1
    return pos, kw


def floats(v: Any) -> list[float]:
    return [float(x) for x in listify(v)]


def edges_arg(v: str) -> list[float]:
    if ".." in v and ":" in v:
        r, n = v.split(":", 1)
        lo, hi = span(r)
        return list(np.linspace(lo, hi, int(n) + 1))
    return floats(v)


def one(pos: list[str], op: str, what: str = "column") -> str | None:
    if len(pos) > 1:
        raise TransformError(f"{op}: expected one {what}, got {' '.join(pos)!r}")
    return pos[0] if pos else None


def op_median_range(ds: Dataset, rest: str) -> Dataset:
    pos, kw = args_of(rest, {"over", "of", "range"}, set())
    values = kw.get("of") or (",".join(pos) if pos else None)
    lo, hi = span(kw["range"]) if "range" in kw else (0.0, 1.0)
    return median_range(ds, kw.get("over", "replicate"), values, lo if lo is not None else 0.0,
                        hi if hi is not None else 1.0)


def op_mean_se(ds: Dataset, rest: str) -> Dataset:
    pos, kw = args_of(rest, {"over", "of"}, set())
    return mean_se(ds, kw.get("over", "replicate"), kw.get("of") or (",".join(pos) if pos else None))


def op_ratio(ds: Dataset, rest: str) -> Dataset:
    pos, kw = args_of(rest, {"on", "of", "as", "series"}, {"keep"})
    body = " ".join(pos)
    if "/" not in body:
        raise TransformError(f"ratio: expected 'a / b', got {rest!r}")
    a, b = (p.strip() for p in body.split("/", 1))
    if not a or not b:
        raise TransformError(f"ratio: expected 'a / b', got {rest!r}")
    return ratio(ds, a, b, on=kw.get("on"), values=kw.get("of"), series=kw.get("series"), name=kw.get("as"),
                 keep_reference=bool(kw.get("keep")))


def op_normalize(ds: Dataset, rest: str) -> Dataset:
    pos, kw = args_of(rest, {"by", "to", "x"}, set())
    col = one(pos, "normalize")
    if col is None:
        raise TransformError("normalize: which column?")
    to = number(kw.get("to", "sum"))
    return normalize(ds, col, by=kw.get("by"), to=to, x=kw.get("x"))


def op_hist(ds: Dataset, rest: str) -> Dataset:
    pos, kw = args_of(rest, {"bins", "edges", "range", "by", "weights", "as"}, {"density", "percent"})
    col = one(pos, "hist")
    bins: Any = number(kw.get("bins", "10"))
    if "edges" in kw:
        bins = edges_arg(kw["edges"])
    rng = span(kw["range"]) if "range" in kw else None
    return hist(ds, col, bins=bins, range=rng, density=bool(kw.get("density")), percent=bool(kw.get("percent")),
                weights=kw.get("weights"), by=kw.get("by"), value=kw.get("as"))


def op_rebin(ds: Dataset, rest: str) -> Dataset:
    pos, kw = args_of(rest, {"x", "edges", "how", "by"}, set())
    y = one(pos, "rebin")
    if y is None or "x" not in kw or "edges" not in kw:
        raise TransformError("rebin: expected 'rebin y x <col> edges a,b,c'")
    return rebin(ds, kw["x"], y, edges_arg(kw["edges"]), kw.get("how", "sum"), kw.get("by"))


def op_quantiles(ds: Dataset, rest: str) -> Dataset:
    pos, kw = args_of(rest, {"q", "by"}, {"wide"})
    col = one(pos, "quantiles")
    qs = floats(kw["q"]) if "q" in kw else (0.05, 0.25, 0.5, 0.75, 0.95)
    return quantiles(ds, col, qs, kw.get("by"), bool(kw.get("wide")))


def op_kde(ds: Dataset, rest: str) -> Dataset:
    pos, kw = args_of(rest, {"bounds", "grid", "bw", "by", "weights", "as"}, set())
    col = one(pos, "kde")
    bounds = span(kw["bounds"]) if "bounds" in kw else (None, None)
    return kde_reflect(ds, col, bounds, int(kw.get("grid", 256)), number(kw.get("bw", "scott")), kw.get("by"),
                       kw.get("weights"), kw.get("as", "density"))


def op_cumulative(ds: Dataset, rest: str) -> Dataset:
    pos, kw = args_of(rest, {"x", "by", "as"}, {"normalize", "reverse"})
    col = one(pos, "cumulative")
    return cumulative(ds, col, kw.get("x"), kw.get("by"), bool(kw.get("normalize")), bool(kw.get("reverse")),
                      kw.get("as"))


def op_powerlaw(ds: Dataset, rest: str) -> Dataset:
    pos, kw = args_of(rest, {"x", "by", "range", "as"}, set())
    if "vs" in pos:
        i = pos.index("vs")
        y, x = " ".join(pos[:i]), " ".join(pos[i + 1:])
    else:
        y, x = one(pos, "powerlaw"), kw.get("x")
    if not y or not x:
        raise TransformError("powerlaw: expected 'powerlaw y vs x'")
    lo, hi = span(kw["range"]) if "range" in kw else (None, None)
    return powerlaw(ds, x, y, kw.get("by"), lo, hi, kw.get("as"))


def op_aggregate(ds: Dataset, rest: str) -> Dataset:
    pos, kw = args_of(rest, {"by", "of"}, set())
    how = [p for p in pos if p in AGG]
    vals = [p for p in pos if p not in AGG]
    if len(how) > 1:
        raise TransformError(f"aggregate: one function please, got {how}")
    if "by" not in kw:
        raise TransformError("aggregate: expected 'aggregate [cols] <fn> by <cols>'")
    return aggregate(ds, kw["by"], how[0] if how else "mean", kw.get("of") or (vals or None))


def op_derive(ds: Dataset, rest: str) -> Dataset:
    m = re.match(r"^\s*([A-Za-z_]\w*)\s*[=:]\s*(.+)$", rest)
    if not m or m.group(2).lstrip().startswith("="):
        raise TransformError(f"derive: expected 'derive name = expression', got {rest!r}")
    return derive(ds, m.group(1), m.group(2))


def op_where(ds: Dataset, rest: str) -> Dataset:
    return where(ds, rest)


def op_select(ds: Dataset, rest: str) -> Dataset:
    eq: dict[str, Any] = {}
    for part in re.split(r",(?![^\[]*\])", rest):
        if not part.strip():
            continue
        if "=" not in part:
            raise TransformError(f"select: expected 'col = value', got {part.strip()!r}")
        k, v = (s.strip() for s in part.split("=", 1))
        need(ds, k)
        vals = [x.strip().strip("'\"") for x in v.strip("[]").split("|")]
        conv = [number(x) if numeric(ds, k) else x for x in vals]
        eq[k] = conv if len(conv) > 1 else conv[0]
    return ds.select(**eq)


def op_sort(ds: Dataset, rest: str) -> Dataset:
    pos, kw = args_of(rest, set(), {"desc"})
    return sort(ds, ",".join(pos), bool(kw.get("desc")))


def op_drop(ds: Dataset, rest: str) -> Dataset:
    pos, _ = args_of(rest, set(), set())
    cols = listify(",".join(pos))
    need(ds, *cols)
    return ds.derive(ds.frame.drop(columns=cols))


OPS: dict[str, Callable[[Dataset, str], Dataset]] = {
    "median_range": op_median_range, "mean_se": op_mean_se, "ratio": op_ratio, "normalize": op_normalize,
    "hist": op_hist, "rebin": op_rebin, "quantiles": op_quantiles, "kde": op_kde, "kde_reflect": op_kde,
    "cumulative": op_cumulative, "cdf": op_cumulative, "powerlaw": op_powerlaw, "aggregate": op_aggregate,
    "agg": op_aggregate, "groupby": op_aggregate, "derive": op_derive, "where": op_where, "filter": op_where,
    "select": op_select, "sort": op_sort, "drop": op_drop,
}


def steps(spec: str) -> list[str]:
    out, buf, depth, quote = [], [], 0, None
    for ch in spec:
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
            continue
        if ch in "\"'":
            quote = ch
        elif ch in "([{":
            depth += 1
        elif ch in ")]}":
            depth -= 1
        elif ch in ";\n" and depth == 0:
            out.append("".join(buf).strip())
            buf = []
            continue
        buf.append(ch)
    out.append("".join(buf).strip())
    return [s for s in out if s]


def apply(ds: Any, spec: str | Sequence[str] | None) -> Dataset:
    ds = as_dataset(ds)
    if not spec:
        return ds
    items = steps(spec) if isinstance(spec, str) else [s for x in spec for s in steps(x)]
    for step in items:
        op, _, rest = step.partition(" ")
        fn = OPS.get(op)
        if fn is None:
            hint = difflib.get_close_matches(op, list(OPS), n=1)
            raise TransformError(f"unknown transform {op!r}" + (f"; did you mean {hint[0]!r}?" if hint else
                                                                 f" (known: {', '.join(sorted(OPS))})"))
        try:
            ds = fn(ds, rest.strip())
        except TransformError as e:
            msg = str(e)
            raise TransformError(msg if msg.startswith(op) else f"{op}: {msg}") from None
        except KeyError as e:
            raise TransformError(f"{op}: {e.args[0] if e.args else e}") from None
    return ds
