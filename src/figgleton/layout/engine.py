from __future__ import annotations

import matplotlib.pyplot as plt

from . import grid

X_SCALE = ("logx", "loglog", "log")
Y_SCALE = ("logy", "loglog", "log")


def option(p, name):
    from ..context import PanelContext
    try:
        return PanelContext(None, p, None, None).option(name)
    except Exception:
        return p.options.get(name)


def signature(p, axis: str):
    flags = X_SCALE if axis == "x" else Y_SCALE
    scale = tuple(bool(option(p, f)) for f in flags)
    if axis == "x":
        name = option(p, "x")
    else:
        ys = option(p, "y")
        name = p.keys.get("y") or (ys[0] if isinstance(ys, list) and ys else ys)
    lim = option(p, axis + "lim")
    return (p.kind, str(name), scale, str(lim))


def share_groups(L, axis: str) -> dict[int, int]:
    plan = L.plan
    mode = plan.share_x if axis == "x" else plan.share_y
    if mode == "none":
        return {}
    out: dict[int, int] = {}
    leaders: dict[tuple, int] = {}
    for i, p in enumerate(plan.panels):
        r0, r1, c0, c1 = L.cells[i]
        if mode == "all":
            line = 0
        elif axis == "x":
            if c1 - c0 != 1:
                continue
            line = c0
        else:
            if r1 - r0 != 1:
                continue
            line = r0
        key = (line, signature(p, axis))
        if key in leaders:
            out[i] = leaders[key]
        else:
            leaders[key] = i
            out[i] = i
    return out


def build(plan, theme):
    L = grid.create(plan, theme)
    needs = grid.needs_of(plan)
    L.stack = any(bool(getattr(n, "stack", False)) for n in needs if n is not None)
    layout_opt = str(plan.options.get("layout") or "") if isinstance(plan.options, dict) else ""
    if "stack" in layout_opt or "open" in layout_opt:
        L.stack = True
    h0 = L.height or grid.default_height(L.width, L.rows, L.cols)
    figure = plt.figure(figsize=(L.width, h0))
    gs = figure.add_gridspec(L.rows, L.cols, width_ratios=L.wr, height_ratios=L.hr)
    L.figure = figure
    projected = {i for i, n in enumerate(needs) if n is not None and (n.projection or n.equal)}
    gx = {i: g for i, g in share_groups(L, "x").items() if i not in projected}
    gy = {i: g for i, g in share_groups(L, "y").items() if i not in projected}
    axes = []
    for i, p in enumerate(plan.panels):
        r0, r1, c0, c1 = L.cells[i]
        kw = {}
        n = needs[i]
        if n is not None and n.projection:
            kw["projection"] = n.projection
        if i in gx and gx[i] != i:
            kw["sharex"] = axes[gx[i]]
        if i in gy and gy[i] != i:
            kw["sharey"] = axes[gy[i]]
        ax = figure.add_subplot(gs[r0:r1, c0:c1], **kw)
        axes.append(ax)
    L.axes = axes
    L.sharex = gx
    L.sharey = gy
    inner_labels(L)
    figure.figgleton = L
    L.apply()
    return figure, axes


def members(groups: dict[int, int]) -> dict[int, list[int]]:
    out: dict[int, list[int]] = {}
    for i, g in groups.items():
        out.setdefault(g, []).append(i)
    return {g: m for g, m in out.items() if len(m) > 1}


def keep_labels(L) -> bool:
    opts = L.plan.options if isinstance(L.plan.options, dict) else {}
    ws = str(opts.get("share") or "").lower().replace(",", " ").split()
    return "labels" in ws or "ticklabels" in ws


def inner_labels(L) -> None:
    if keep_labels(L):
        return
    for m in members(L.sharex).values():
        bottom = max(L.cells[i][1] for i in m)
        for i in m:
            if L.cells[i][1] < bottom:
                L.axes[i].tick_params(axis="x", which="both", labelbottom=False)
                if L.stack and L.plan.share_x != "none":
                    L.axes[i].spines["bottom"].set_visible(False)
                    L.axes[i].tick_params(axis="x", which="both", bottom=False)
    for m in members(L.sharey).values():
        left = min(L.cells[i][2] for i in m)
        for i in m:
            if L.cells[i][2] > left:
                L.axes[i].tick_params(axis="y", which="both", labelleft=False)


def fixed_aspect(ax) -> bool:
    a = ax.get_aspect()
    return not (isinstance(a, str) and a == "auto") or ax.get_box_aspect() is not None


def top_anchor(L) -> None:
    for ax in L.axes:
        if fixed_aspect(ax) and ax.get_anchor() == "C":
            ax.set_anchor("N")


def layout_of(figure):
    return getattr(figure, "figgleton", None)


def finish(fctx) -> None:
    L = layout_of(fctx.figure)
    if L is None:
        from . import finish as naive
        return naive.finish(fctx)
    from . import check, headers, knock, labels, legend, letters, notes, size
    from ..build.reveal import freeze
    freeze(fctx.figure)
    top_anchor(L)
    inner_labels(L)
    labels.dedupe(fctx, L)
    labels.col_labels(fctx, L)
    L.apply()
    letters.reserve(fctx, L)
    headers.place(fctx, L)
    size.fit(L)
    if size.grow(L):
        size.fit(L)
    legend.place(fctx, L, "outer")
    labels.row_labels(fctx, L)
    size.fit(L)
    legend.place(fctx, L, "keys")
    notes.place(fctx, L)
    letters.place(fctx, L)
    size.fit(L)
    knock.place(fctx, L)
    knock.thin(L)
    from ..build.fast import quick
    if quick():
        return
    for msg in check.problems(fctx.figure, L):
        fctx.warn(msg)
