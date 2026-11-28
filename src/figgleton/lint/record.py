from __future__ import annotations

from typing import Any

LS = {"solid": "-", "dashed": "--", "dotted": ":", "dashdot": "-.", "None": "", "none": "", " ": "", "": ""}


def hexcolor(c: Any) -> str | None:
    if c is None:
        return None
    try:
        from matplotlib.colors import to_hex
        return to_hex(c, keep_alpha=False)
    except (ValueError, TypeError):
        return str(c)


def linestyle(ls: Any) -> str:
    if isinstance(ls, str):
        return LS.get(ls, ls)
    return "custom" if ls else ""


def filled(mark) -> bool:
    mfc = getattr(mark, "mfc", None)
    if mfc is None:
        return True
    s = str(mfc).lower()
    return s not in ("none", "white", "#ffffff", "w")


def entry_dict(e, panel: int) -> dict:
    m = e.handle.mark
    marker = getattr(m, "marker", None)
    if e.handle.form in ("line", "band", "patch"):
        marker = None
    return {"key": str(e.key), "label": str(e.label), "form": e.handle.form, "color": hexcolor(getattr(m, "color", None)),
            "marker": marker or "", "linestyle": linestyle(getattr(m, "ls", "")) if e.handle.form != "point" else "",
            "filled": filled(m) if marker else True, "scope": e.scope, "group": e.group,
            "explicit": bool(e.order <= -50), "panel": panel}


def renderer_of(figure):
    try:
        return figure.canvas.get_renderer()
    except Exception:
        return None


def axes_box(axes, renderer):
    boxes = []
    for ax in axes:
        try:
            boxes.append(ax.get_window_extent(renderer))
        except Exception:
            continue
    if not boxes:
        return None
    return (min(b.x0 for b in boxes), min(b.y0 for b in boxes), max(b.x1 for b in boxes), max(b.y1 for b in boxes))


def placement(leg, axes, renderer) -> str:
    box = axes_box(axes, renderer)
    if box is None or renderer is None:
        return "unknown"
    try:
        b = leg.get_window_extent(renderer)
    except Exception:
        return "unknown"
    x0, y0, x1, y1 = box
    if b.y0 >= y1 - 2:
        return "above"
    if b.y1 <= y0 + 2:
        return "below"
    if b.x0 >= x1 - 2:
        return "right"
    if b.x1 <= x0 + 2:
        return "left"
    return "inside"


def legends(fctx, figure, renderer) -> list[dict]:
    from matplotlib.legend import Legend
    pool = [(e, i) for e, i in fctx.legends]
    axes = [pc.ax for pc in fctx.panels]
    out = []
    seen = set()
    for leg in figure.findobj(Legend):
        if id(leg) in seen:
            continue
        seen.add(id(leg))
        keys = []
        for t in leg.get_texts():
            text = t.get_text()
            hit = next((k for k, (e, _) in enumerate(pool) if e.label == text), None)
            if hit is None:
                keys.append({"key": None, "label": text})
                continue
            e, i = pool.pop(hit)
            keys.append(entry_dict(e, i))
        if not keys:
            continue
        size = leg.get_texts()[0].get_fontsize()
        row = {"placement": placement(leg, axes, renderer), "entries": keys, "size": round(float(size), 2)}
        if not any(e.get("scope") == "figure" for e in keys):
            row["base"] = role_size(getattr(fctx, "theme", None), "key")
        out.append(row)
    return out


def option(pc, name: str) -> Any:
    try:
        return pc.option(name)
    except Exception:
        return pc.plan.options.get(name)


def column(pc, axis: str) -> str | None:
    if axis == "x":
        v = option(pc, "x")
    else:
        v = pc.plan.keys.get("y") or option(pc, "y")
        if isinstance(v, (list, tuple)):
            v = v[0] if v else None
    return v if isinstance(v, str) else None


def quantity(pc, col: str | None) -> dict | None:
    if not col:
        return None
    for ds in pc.plan.data.values():
        meta = getattr(ds, "meta", {}) or {}
        cm = meta.get(col)
        if cm is not None and getattr(cm, "quantity", None) is not None:
            q = cm.quantity
            return {"name": q.name or col, "symbol": q.symbol, "label": q.label, "unit": q.unit}
    return None


def ticks(axis) -> list[str]:
    out = []
    try:
        lo, hi = sorted(axis.get_view_interval())
        locs = axis.get_majorticklocs()
        labels = axis.get_majorticklabels()
    except Exception:
        return out
    for loc, t in zip(locs, labels):
        text = t.get_text()
        if not text or not t.get_visible():
            continue
        if loc < lo - 1e-9 * max(1.0, abs(lo)) or loc > hi + 1e-9 * max(1.0, abs(hi)):
            continue
        out.append(text)
    return out


def numeric_tick(text: str) -> bool:
    import re
    from .text import number_of
    return number_of(text) is not None or bool(re.search(r"10\^", text))


def flat(t) -> bool:
    angle = float(t.get_rotation()) % 180.0
    return min(angle, 180.0 - angle) < 1.0


def tick_size(axis) -> float | None:
    for t in axis.get_majorticklabels():
        text = t.get_text()
        if text and t.get_visible() and flat(t) and numeric_tick(text):
            return round(float(t.get_fontsize()), 2)
    return None


def builtin(name: str) -> bool:
    try:
        from ..kinds.base import lookup
        kind, _ = lookup(name)
    except Exception:
        return False
    return kind is not None and type(kind).__module__.startswith("figgleton.kinds.")


def axes_info(fctx) -> list[dict]:
    out = []
    for pc in fctx.panels:
        ax = pc.ax
        row = {"panel": pc.plan.index, "kind": pc.plan.kind, "line": pc.plan.spec.span.line if pc.plan.spec else 0,
               "builtin": builtin(pc.plan.kind)}
        for a in ("x", "y"):
            axis = ax.xaxis if a == "x" else ax.yaxis
            col = column(pc, a)
            row[a] = {"label": axis.label.get_text(), "column": col, "quantity": quantity(pc, col),
                      "ticks": ticks(axis), "scale": axis.get_scale(),
                      "size": round(float(axis.label.get_fontsize()), 2) if axis.label.get_text() else None,
                      "tick_size": tick_size(axis)}
        out.append(row)
    return out


def texts_by_string(figure) -> dict[str, Any]:
    from matplotlib.text import Text
    out: dict[str, Any] = {}
    for t in figure.findobj(Text):
        s = t.get_text()
        if s and s not in out:
            out[s] = t
    return out


def letter_fmt(text: str, letter: str) -> str | None:
    import re
    m = re.search(r"(?<![A-Za-z])" + re.escape(letter) + r"(?![A-Za-z])", text)
    if m is None:
        return None
    s = text[:m.start()] + "{}" + text[m.end():]
    for tok in s.split(" "):
        if "{}" in tok:
            return tok
    return None


def letters(fctx, figure) -> list[dict]:
    L = getattr(figure, "figgleton", None)
    marks = getattr(L, "marks", None) or {}
    axes = getattr(L, "axes", None) or [pc.ax for pc in fctx.panels]
    out = []
    for i, val in sorted(marks.items()):
        try:
            letter, merged, corner = val
        except (TypeError, ValueError):
            continue
        if not letter or i >= len(axes):
            continue
        hit = None
        for t in axes[i].texts:
            fmt = letter_fmt(t.get_text(), letter)
            if fmt is not None and t.get_zorder() == 10:
                hit = (t, fmt)
                break
        if hit is None:
            continue
        t, fmt = hit
        out.append({"panel": i, "letter": letter, "format": fmt, "weight": str(t.get_fontweight()),
                    "size": round(float(t.get_fontsize()), 2), "corner": corner, "merged": bool(merged)})
    return out


def headers(fctx, strings) -> list[dict]:
    out = []
    for pc in fctx.panels:
        for b in pc.headers:
            t = strings.get(b.text)
            out.append({"panel": pc.plan.index, "text": b.text, "level": b.level, "rule": bool(b.rule),
                        "size": round(float(t.get_fontsize()), 2) if t is not None else None})
    return out


def role_size(theme, role: str) -> float | None:
    if theme is None:
        return None
    try:
        return round(float(theme.size(role)), 2)
    except Exception:
        return None


def note_base(theme, n) -> float | None:
    if theme is None:
        return None
    try:
        return round(float(theme.size(n.size) if getattr(n, "size", None) else theme.size("note")), 2)
    except Exception:
        return None


def notes(fctx, strings) -> list[dict]:
    out = []
    theme = getattr(fctx, "theme", None)
    for pc in fctx.panels:
        for n in pc.notes:
            lines = [str(t) for t, _ in n.lines]
            t = strings.get("\n".join(lines)) or (strings.get(lines[0]) if lines else None)
            out.append({"panel": pc.plan.index, "lines": lines, "corner": n.corner, "merge": bool(n.merge_letter),
                        "size": round(float(t.get_fontsize()), 2) if t is not None else None,
                        "base": note_base(theme, n)})
    return out


def first(values):
    for v in values:
        if v is not None:
            return v
    return None


def sizes(axes, legs, lets, heads, nts) -> dict[str, float]:
    out = {}
    label = first(a[k]["size"] for a in axes for k in ("x", "y"))
    tick = first(a[k]["tick_size"] for a in axes for k in ("x", "y"))
    head = [g for g in legs if any(e.get("scope") == "figure" for e in g["entries"])]
    keys = [g for g in legs if g not in head]
    pairs = (("label", label), ("tick", tick), ("legend", first(g["size"] for g in head)),
             ("key", first(g.get("base") or g["size"] for g in keys)),
             ("letter", first(x["size"] for x in lets if not x["merged"])),
             ("header", first(h["size"] for h in heads)), ("note", first(n.get("base") or n["size"] for n in nts)))
    for k, v in pairs:
        if v is not None:
            out[k] = v
    return out


def record(r, plan) -> dict[str, Any]:
    fctx = r.context
    figure = r.figure
    renderer = renderer_of(figure)
    strings = texts_by_string(figure)
    legs = legends(fctx, figure, renderer)
    axes = axes_info(fctx)
    lets = letters(fctx, figure)
    heads = headers(fctx, strings)
    nts = notes(fctx, strings)
    series = []
    seen = set()
    for e, i in fctx.legends:
        d = entry_dict(e, i)
        sig = (d["key"], d["label"], d["form"], d["color"], d["marker"], d["linestyle"], d["filled"])
        if sig not in seen:
            seen.add(sig)
            series.append(d)
    theme = getattr(fctx, "theme", None)
    return {"legends": legs, "series": series, "axes": axes, "letters": lets, "headers": heads, "notes": nts,
            "sizes": sizes(axes, legs, lets, heads, nts), "compact": bool(getattr(theme, "compact", False)),
            "kinds": [pc.plan.kind for pc in fctx.panels], "legend_option": str(plan.options.get("legend") or "")}
