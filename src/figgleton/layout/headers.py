from __future__ import annotations

from matplotlib.lines import Line2D
from matplotlib.transforms import ScaledTranslation, blended_transform_factory

RULE = 5.0
STEP = 3.5
LIFT = 3.0
COLUMN_LIFT = 3.0
TICK = 3.0
TICK_PAD = 1.0
TITLE_GAP = 2.0
TITLE_LEFT = 10.0


def lift(ax, points: float, dx: float = 0.0):
    return ScaledTranslation(dx / 72.0, points / 72.0, ax.figure.dpi_scale_trans)


def xform(ax, coords: str, points: float):
    base = blended_transform_factory(ax.transData if coords == "data" else ax.transAxes, ax.transAxes)
    return base + lift(ax, points)


def above(ax, artists, renderer) -> float:
    top = ax.bbox.y1
    best = 0.0
    for a in artists:
        if a is None or not a.get_visible():
            continue
        try:
            bb = a.get_tightbbox(renderer) if hasattr(a, "get_tightbbox") else a.get_window_extent(renderer)
        except Exception:
            continue
        if bb is None:
            continue
        best = max(best, (bb.y1 - top) * 72.0 / ax.figure.dpi)
    return best


def top_axis(pc, theme):
    spec = pc.top
    ax = pc.ax
    muted = theme.color("muted")
    sec = ax.secondary_xaxis("top")
    sec.set_xticks(list(spec.ticks))
    sec.set_xticklabels(list(spec.labels), fontsize=theme.size("key"), color=muted)
    sec.tick_params(axis="x", which="major", length=TICK, color=muted, pad=TICK_PAD)
    sec.tick_params(axis="x", which="minor", length=0)
    sec.spines["top"].set_visible(False)
    return sec


def draw_title(pc, theme, base: float):
    spec = pc.top
    ax = pc.ax
    kw = {"fontsize": theme.size("key"), "color": theme.color("muted"), "clip_on": False}
    if spec.title_at == "left":
        return ax.text(0.0, 1.0, spec.title, transform=ax.transAxes + lift(ax, TICK + TICK_PAD, -TITLE_LEFT),
                       ha="right", va="bottom", **kw)
    return ax.text(0.5, 1.0, spec.title, transform=ax.transAxes + lift(ax, base + TITLE_GAP), ha="center",
                   va="bottom", **kw)


def rule(ax, x0, x1, coords, points, theme, layer, fctx):
    line = Line2D([x0, x1], [1.0, 1.0], transform=xform(ax, coords, points), color=theme.color("muted"), lw=0.8,
                  clip_on=False, solid_capstyle="butt")
    ax.add_artist(line)
    fctx.tag(layer, line)
    return line


def label(ax, x, text, coords, points, theme, layer, fctx):
    t = ax.text(x, 1.0, text, transform=xform(ax, coords, points), ha="center", va="bottom",
                fontsize=theme.size("header"), color=theme.color("muted"), clip_on=False)
    fctx.tag(layer, t)
    return t


CLEAR = 4.0
UNDER_GAP = 2.0


def groups_below(L) -> bool:
    opts = L.plan.options if isinstance(L.plan.options, dict) else {}
    ws = str(opts.get("layout") or "").lower().replace(",", " ").split()
    return "groups" in ws and "below" in ws


def under(fctx, L, pc, g) -> None:
    ax = pc.ax
    theme = fctx.theme
    base = blended_transform_factory(ax.transData if g.coords == "data" else ax.transAxes, ax.transAxes)
    t = fctx.figure.text(0.5 * (g.x0 + g.x1), 0.0, g.text, transform=base, ha="center", va="top",
                         fontsize=theme.size("header"), color=theme.color("muted"))
    fctx.tag(g.layer, t)
    L.float_on(pc.index, t)
    i = pc.index

    def hook(lay, t=t, i=i, base=base):
        core = lay.core[i][2] if i < len(lay.core) else 0.15
        t.set_transform(base + ScaledTranslation(0.0, -(core * 72.0 + UNDER_GAP) / 72.0,
                                                 lay.figure.dpi_scale_trans))
    L.hooks.append(hook)


def clear(figure, squeezed, placed, panels) -> None:
    renderer = figure.canvas.get_renderer()
    pt = figure.dpi / 72.0
    for ax, t, g, n, _ in squeezed:
        if not hasattr(t, "_figgleton_base"):
            t._figgleton_base = t.get_transform()
        t.set_transform(t._figgleton_base)
        bb = t.get_window_extent(renderer)
        base = xform(ax, g.coords, 0.0)
        right = base.transform((n.x0, 1.0))[0]
        pc = next((p for p in panels if p.ax is ax), None)
        prior = [h.x1 for h in (pc.headers if pc is not None else []) if h.level == 0 and h.coords == g.coords
                 and h.x1 <= g.x0]
        left = (base.transform((max(prior), 1.0))[0] + CLEAR * pt) if prior else ax.bbox.x0
        for other in placed.get(pc.index if pc is not None else -1, []):
            if other is t or not hasattr(other, "get_text"):
                continue
            ob = other.get_window_extent(renderer)
            if ob.x0 >= bb.x0 and ob.y0 < bb.y1 and bb.y0 < ob.y1:
                right = min(right, ob.x0)
        limit = right - CLEAR * pt
        if bb.x1 <= limit:
            continue
        dx = max(limit - bb.x1, left - bb.x0)
        if dx < 0:
            t.set_transform(t._figgleton_base + ScaledTranslation(dx / figure.dpi, 0.0, figure.dpi_scale_trans))


def place(fctx, L) -> None:
    from .labels import wide
    theme = fctx.theme
    figure = fctx.figure
    tops = {}
    titles = {}
    seen_left = set()
    for pc in fctx.panels:
        if pc.top is None:
            continue
        tops[pc.index] = top_axis(pc, theme)
    if not tops and not any(pc.headers for pc in fctx.panels):
        return
    figure.draw_without_rendering()
    renderer = figure.canvas.get_renderer()
    base = {}
    for pc in fctx.panels:
        sec = tops.get(pc.index)
        b = above(pc.ax, [sec], renderer) if sec is not None else 0.0
        if sec is not None and pc.top.title:
            row = L.cells[pc.index][0]
            if pc.top.title_at == "left":
                key = (row, pc.top.title)
                if key not in seen_left:
                    seen_left.add(key)
                    titles[pc.index] = draw_title(pc, theme, b)
            else:
                titles[pc.index] = draw_title(pc, theme, b)
        base[pc.index] = b
    if titles:
        figure.draw_without_rendering()
        for i, t in titles.items():
            if fctx.panels[i].top.title_at == "above":
                base[i] = max(base[i], above(fctx.panels[i].ax, [t], renderer))
    placed = {}
    squeezed = []
    below = groups_below(L)
    for pc in fctx.panels:
        ax = pc.ax
        b = base[pc.index]
        groups = [h for h in pc.headers if not wide(h)]
        if below:
            for g in [h for h in groups if h.level == 0 and h.text]:
                under(fctx, L, pc, g)
            groups = [h for h in groups if h.level != 0]
        new = [h for h in groups if h.level >= 1]
        arts = []
        split_any = any(n.x0 > g.x0 + 1e-9 and n.x0 < g.x1 for g in groups if g.level == 0 for n in new)
        labeled = False
        for g in groups:
            r = b + RULE + STEP * g.level
            arts.append(rule(ax, g.x0, g.x1, g.coords, r, theme, g.layer, fctx))
            if g.level == 0:
                cut = [n for n in new if n.x0 > g.x0 + 1e-9 and n.x0 < g.x1]
                if cut:
                    n = min(cut, key=lambda h: h.x0)
                    gap = 0.24 if g.coords == "data" else 0.0
                    x = 0.5 * (g.x0 + n.x0 - gap)
                else:
                    x = 0.5 * (g.x0 + g.x1)
                if g.text:
                    t = label(ax, x, g.text, g.coords, r + LIFT, theme, g.layer, fctx)
                    arts.append(t)
                    if cut:
                        squeezed.append((ax, t, g, n, len(arts)))
            else:
                parent = [p for p in groups if p.level == 0 and g.x0 > p.x0 + 1e-9 and g.x0 < p.x1]
                if g.text and (parent or (not split_any and not labeled)):
                    labeled = True
                    arts.append(label(ax, 0.5 * (g.x0 + g.x1), g.text, g.coords, r + LIFT, theme, g.layer, fctx))
        placed[pc.index] = arts
    if squeezed:
        figure.draw_without_rendering()
        clear(figure, squeezed, placed, fctx.panels)
        L.hooks.append(lambda lay: clear(lay.figure, squeezed, placed, fctx.panels))
    if any(wide(h) for pc in fctx.panels for h in pc.headers):
        figure.draw_without_rendering()
        for pc in fctx.panels:
            ax = pc.ax
            cols = [h for h in pc.headers if wide(h)]
            if not cols:
                continue
            arts = placed.get(pc.index, [])
            b = max(base[pc.index], above(ax, arts, renderer))
            for k, h in enumerate(cols):
                r = b + (RULE if h.rule else 0.0) + k * (RULE + theme.size("header") * 1.4)
                if h.rule:
                    rule(ax, h.x0, h.x1, h.coords, r, theme, h.layer, fctx)
                label(ax, 0.5 * (h.x0 + h.x1), h.text, h.coords, r + COLUMN_LIFT, theme, h.layer, fctx)
