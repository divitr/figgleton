from __future__ import annotations

import math
from typing import Any

import numpy as np

from .. import marks
from . import common as C
from .base import FieldSpec, Kind, Needs, register

MARKERS = ("o", "s", "^", "D", "v", "p", "h", "<", ">")


def parse_limits(raw: Any) -> dict[str, Any]:
    out: dict[str, Any] = {"square": False, "pad": None, "pct": None, "min": None, "box": True}
    if not isinstance(raw, str):
        return {"square": True, "pad": ("pct", 0.04), "min": None, "box": True}
    if raw.strip().lower() in ("free", "auto", "none"):
        return out
    toks = raw.replace(",", " ").split()
    i = 0
    while i < len(toks):
        t = toks[i].lower()
        if t == "square":
            out["square"] = True
        elif t == "equal":
            out["square"] = True
            out["box"] = False
        elif t in ("pad", "min") and i + 1 < len(toks):
            v = toks[i + 1].lower()
            if v.endswith("%"):
                out["pct" if t == "pad" else "min"] = ("pct", float(v[:-1]) / 100.0)
            elif v.endswith("x"):
                out["pad" if t == "pad" else "min"] = ("x", float(v[:-1]))
            else:
                out["pad" if t == "pad" else "min"] = ("frac", float(v))
            i += 1
        i += 1
    if out["pct"] is not None:
        out["pad"] = out.pop("pct")
    else:
        out.pop("pct")
    return out


def padded(lo: float, hi: float, spec: dict[str, Any], log: bool) -> tuple[float, float]:
    pad = spec.get("pad")
    least = spec.get("min")
    if log:
        lo, hi = max(lo, 1e-300), max(hi, 1e-300)
        decades = math.log10(hi / lo) if hi > lo else 0.0
        f = 1.0
        if pad is not None:
            kind, v = pad
            f = v if kind == "x" else 10 ** (v * decades)
        if least is not None:
            kind, v = least
            f = max(f, v if kind == "x" else 10 ** (v * decades))
        return lo / f, hi * f
    width = hi - lo if hi > lo else (abs(hi) or 1.0)
    d = 0.0
    if pad is not None:
        kind, v = pad
        d = (v - 1.0) * width if kind == "x" else v * width
    if least is not None:
        kind, v = least
        d = max(d, (v - 1.0) * width if kind == "x" else v * width)
    return lo - d, hi + d


def factor_column(ctx, name: str, ds) -> str | None:
    raw = ctx.option(name)
    if not isinstance(raw, str):
        return None
    col = raw.strip()
    return col if ds.has(col) else None


def marker_cycle(ctx) -> tuple[str, ...]:
    got = [C.unquote(g).strip() for g in C.split_items(ctx.option("markers"), ",")]
    got = [g for g in got if g]
    return tuple(got) or MARKERS


def palette_of(ctx) -> tuple[str, ...]:
    items = [C.unquote(t).strip() for t in C.split_items(ctx.option("palette"), ",")]
    items = [t for t in items if t]
    if len(items) == 1 and items[0].lower() == "categorical":
        from ..style import tokens
        items = list(tokens.CATEGORICAL)
    return tuple(ctx.theme.color(t) for t in items)


class Parity(Kind):
    name = "parity"
    fields = (FieldSpec("limits"), FieldSpec("palette"), FieldSpec("markers"))

    def needs(self, plan) -> Needs:
        lim = parse_limits(plan.options.get("limits"))
        if (lim["square"] and lim["box"]) or plan.options.get("equal") is True or plan.options.get("square") is True:
            return Needs(aspect=1.0, equal=True)
        if lim["square"]:
            return Needs(equal=True)
        return Needs()

    def draw(self, ctx) -> None:
        x = ctx.option("x")
        ys = ctx.option("y")
        if isinstance(ys, dict):
            ys = ys.get("*")
        if isinstance(ys, str):
            ys = [ys]
        y = ctx.plan.keys.get("y") or (ys[0] if ys else None)
        if x is None or y is None or not ctx.plan.data:
            ctx.warn("parity needs 'predicted -> observed'")
            return
        C.scales(ctx)
        main = ctx.data()
        ccol = factor_column(ctx, "color", main)
        mcol = factor_column(ctx, "marker", main)
        xs_all: list[np.ndarray] = []
        ys_all: list[np.ndarray] = []
        if ccol or mcol:
            self.factorized(ctx, x, y, ccol, mcol, xs_all, ys_all)
            for g in C.datasets(ctx):
                if g.role == "main":
                    continue
                C.draw_group(ctx, g, C.xcol(ctx, g.dataset, x), C.ycol(ctx, g.dataset, y),
                             C.draw_form(ctx, g.dataset, g.key, "line"))
        else:
            for g in C.datasets(ctx):
                gx = C.xcol(ctx, g.dataset, x)
                gy = C.ycol(ctx, g.dataset, y)
                default = "points"
                if C.role_of(ctx, g.key) in ("measured", "second", "excluded"):
                    default = "errorbar"
                form = C.draw_form(ctx, g.dataset, g.key, default)
                if C.draw_group(ctx, g, gx, gy, form) is not None:
                    C.point_labels(ctx, g.data, np.asarray(g.data.col(gx), float), np.asarray(g.data.col(gy), float))
                    xs_all.append(np.asarray(g.data.col(gx), float))
                    ys_all.append(np.asarray(g.data.col(gy), float))
        C.finish_panel(ctx, x, y)
        lim = parse_limits(ctx.option("limits"))
        if lim["square"] and ctx.option("xlim") is None and ctx.option("ylim") is None:
            self.square(ctx, xs_all, ys_all, lim)
        elif lim["square"] and lim.get("box", True):
            ctx.ax.set_box_aspect(1.0)

    def factorized(self, ctx, x, y, ccol, mcol, xs_all, ys_all) -> None:
        main = ctx.data()
        ax = ctx.ax
        clevels = main.levels(ccol) if ccol else [None]
        mlevels = main.levels(mcol) if mcol else [None]
        paired = bool(ccol) and ccol == mcol
        cycle = marker_cycle(ctx)
        colors = palette_of(ctx)
        paper = ctx.theme.color("paper")
        muted = ctx.theme.color("muted")
        hollow_seen = False
        for ci, cv in enumerate(clevels):
            base, layer = C.mark_for(ctx, cv, "points")
            if colors:
                c = colors[ci % len(colors)]
                base = base.with_(color=c, mfc=c, mec=paper, ecolor=c)
            form = "point"
            for mi, mv in enumerate(mlevels):
                if paired and mv != cv:
                    continue
                sub = main
                if ccol:
                    sub = sub.select(**{ccol: cv})
                if mcol and not paired:
                    sub = sub.select(**{mcol: mv})
                if len(sub) == 0 or not sub.has(x) or not sub.has(y):
                    continue
                marker = cycle[mi % len(cycle)] if mcol else (base.marker or "o")
                mark = base.with_(marker=marker)
                if paired:
                    base = mark
                xs = np.asarray(sub.col(x), float)
                vs = np.asarray(sub.col(y), float)
                err = C.yerr(sub, y)
                xerr = C.yerr(sub, x)
                if xerr is not None:
                    form = "xerrorbar"
                hol = C.flag_mask(ctx, sub, "hollow")
                for mask, m in ((~hol, mark), (hol, mark.hollow(paper).with_(z=mark.z + 0.6, alpha=1.0))):
                    if not mask.any():
                        continue
                    if xerr is not None:
                        marks.errorbar(ax, xs[mask], vs[mask], None if err is None else err[:, mask],
                                       m.with_(capsize=0.0), (ctx, layer), xerr=xerr[:, mask])
                    elif err is not None:
                        marks.whisker(ax, xs[mask], vs[mask], err[:, mask], m, (ctx, layer))
                    else:
                        marks.point(ax, xs[mask], vs[mask], m, (ctx, layer))
                if hol.any():
                    hollow_seen = True
                C.point_labels(ctx, sub, xs, vs, layer)
                xs_all.append(xs)
                ys_all.append(vs)
                if mcol and mv is not None and not paired:
                    hm = mark.with_(color=muted, mfc=muted, mec=muted)
                    C.legend_factor(ctx, "marker", mv, hm, label=str(mv), order=float(mi))
            if ccol and cv is not None:
                label = C.series_label(ctx, cv, main.select(**{ccol: cv}), base)
                hm = base.with_(label=None, capsize=0.0) if paired else base.with_(marker="o", label=None)
                C.legend_factor(ctx, "color", cv, hm, label=label, layer=layer,
                                order=50.0 + C.order_of(ctx, cv) + ci * 0.01, form=form if paired else None)
        if hollow_seen:
            C.legend_flag(ctx, "hollow")

    def square(self, ctx, xs_all, ys_all, lim) -> None:
        if not xs_all:
            return
        v = np.concatenate([np.concatenate(xs_all), np.concatenate(ys_all)])
        log = ctx.ax.get_xscale() == "log"
        v = v[np.isfinite(v) & ((v > 0) if log else True)]
        if not len(v):
            return
        lo, hi = padded(float(v.min()), float(v.max()), lim, log)
        ctx.ax.set_xlim(lo, hi)
        ctx.ax.set_ylim(lo, hi)
        if lim.get("box", True):
            ctx.ax.set_box_aspect(1.0)


register(Parity())
