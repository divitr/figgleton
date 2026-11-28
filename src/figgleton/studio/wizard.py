from __future__ import annotations

import re

from ..spec.resolve import SHAPES, WIDTHS

SKIP_ROLES = {"err", "flag", "text", "series"}
ID = re.compile(r"[^A-Za-z0-9_\-]+")


def listify(v) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        return [p.strip() for p in v.split(",") if p.strip()]
    return [str(p).strip() for p in v if str(p).strip()]


def ident(text: str) -> str:
    s = ID.sub("_", str(text)).strip("_") or "figure"
    return s if re.match(r"[A-Za-z_]", s) else "f_" + s


def unique(base: str, taken) -> str:
    taken = set(taken)
    base = ident(base)
    if base not in taken:
        return base
    k = 2
    while f"{base}_{k}" in taken:
        k += 1
    return f"{base}_{k}"


def numeric(ds, c: str) -> bool:
    import pandas as pd
    return pd.api.types.is_numeric_dtype(ds.frame[c].dtype) and not pd.api.types.is_bool_dtype(ds.frame[c].dtype)


def guess(ds) -> tuple[str | None, list[str], str | None]:
    by = ds.series_column()
    cols = [c for c in ds.columns if ds.role(c) not in SKIP_ROLES and c != by]
    values = [c for c in cols if ds.role(c) == "value" and numeric(ds, c)]
    with_q = [c for c in values if ds.column_meta(c).quantity is not None] or values
    keys = [c for c in cols if ds.role(c) == "key"]
    x = with_q[0] if with_q else (keys[0] if keys else (cols[0] if cols else None))
    ys = [c for c in with_q if c != x][:1] or [c for c in values if c != x][:1]
    return x, ys, by


def phrase(ds, c: str) -> str:
    q = ds.column_meta(c).quantity
    if q is not None and q.label:
        return q.label
    return c.replace("_", " ")


def caption(ds, x: str | None, ys: list[str]) -> str | None:
    if not x or not ys:
        return None
    text = " and ".join(phrase(ds, y) for y in ys) + " against " + phrase(ds, x) + "."
    return text[:1].upper() + text[1:]


def quote(text: str) -> str:
    if "#" in text or '"' in text or ":" in text:
        return '"' + text.replace('"', '\\"') + '"'
    return text


def size_flags(size) -> list[str]:
    words = listify(size) if not isinstance(size, str) else re.split(r"[,\s]+", size)
    out = [w for w in words if w in WIDTHS or w in SHAPES]
    if not any(w in WIDTHS for w in out):
        out.insert(0, "wide")
    return list(dict.fromkeys(out))


def block(ds, req: dict, taken) -> tuple[str, list[str]]:
    kind = str(req.get("kind") or "xy").strip()
    gx, gys, gby = guess(ds)
    x = str(req.get("x") or "").strip() or gx
    ys = listify(req.get("y")) or gys
    by = req.get("by")
    by = gby if by is None else (str(by).strip() or None)
    problems = [c for c in [x, *ys, by, *listify(req.get("cols")), *listify(req.get("rows"))]
                if c and not ds.has(c)]
    fid = str(req.get("id") or "").strip()
    fid = ident(fid) if fid else unique(f"{ds.name}_{ys[0]}" if ys else ds.name, taken)
    flags = size_flags(req.get("size"))
    head = f"{x} -> {', '.join(ys)}" if x and ys else (x or "")
    rows = [f"fig {fid} [{', '.join(flags)}]:", f"  {kind} {ds.name}: {head}".rstrip()]
    if by and kind not in ("table", "tabular"):
        rows.append(f"    by: {by}")
    for key in ("cols", "rows"):
        got = listify(req.get(key))
        if got:
            rows.append(f"    {key}: {got[0]}")
    for flag in ("logx", "logy"):
        if req.get(flag):
            rows.append(f"    {flag}")
    cap = caption(ds, x, ys)
    if cap:
        rows.append(f"  caption: {quote(cap)}")
    return "\n".join(rows), [f"dataset {ds.name!r} has no column {c!r}" for c in problems]
