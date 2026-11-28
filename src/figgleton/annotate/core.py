from __future__ import annotations

import numpy as np
from matplotlib.lines import Line2D

from ..layout.corners import points

SPAN_ALPHA = 0.12
LABEL_OFFSET = 4.0


def muted(ctx) -> str:
    return ctx.theme.color("muted")


def note(ctx, lines, corner=None, layer=None, merge_letter=False):
    if isinstance(lines, str):
        lines = [(t, layer) for t in lines.split("\n")]
    ctx.note(list(lines), corner, merge_letter)


def value(ctx, x, y, text, dx=3.0, dy=0.0, ha="left", va="center", color=None, layer=None, size="offscale"):
    art = ctx.ax.annotate(text, (x, y), xytext=(dx, dy), textcoords="offset points", ha=ha, va=va,
                          fontsize=ctx.theme.size(size), color=ctx.theme.legible(color or ctx.theme.color("ink")),
                          annotation_clip=False, zorder=6)
    return ctx.add(art, layer)


def span(ctx, lo, hi, label=None, axis="x", layer=None, color=None):
    ax = ctx.ax
    c = color or ctx.theme.color("reference")
    patch = (ax.axvspan if axis == "x" else ax.axhspan)(lo, hi, color=c, alpha=SPAN_ALPHA, lw=0, zorder=0)
    arts = [patch]
    if label:
        from matplotlib.transforms import blended_transform_factory
        if axis == "x":
            tr = blended_transform_factory(ax.transData, ax.transAxes)
            t = ax.annotate(label, (0.5 * (lo + hi), 1.0), xycoords=tr, xytext=(0, -LABEL_OFFSET),
                            textcoords="offset points", ha="center", va="top", fontsize=ctx.theme.size("key"),
                            color=muted(ctx), annotation_clip=False)
        else:
            tr = blended_transform_factory(ax.transAxes, ax.transData)
            t = ax.annotate(label, (1.0, 0.5 * (lo + hi)), xycoords=tr, xytext=(-LABEL_OFFSET, 0),
                            textcoords="offset points", ha="right", va="center", fontsize=ctx.theme.size("key"),
                            color=muted(ctx), annotation_clip=False)
        if axis == "x" and flush_fixed(ctx):
            pin(ax, t, lo, hi)
        arts.append(t)
    ctx.add(arts, layer)
    return arts


def flush_fixed(ctx) -> bool:
    from ..style.house import fixed
    return fixed(ctx.theme, "flush-labels")


def overflow(ax, t) -> int:
    try:
        renderer = ax.figure.canvas.get_renderer()
        bb, box = t.get_window_extent(renderer), ax.get_window_extent(renderer)
    except Exception:
        return 0
    if bb.x0 < box.x0 - 0.5:
        return -1
    if bb.x1 > box.x1 + 0.5:
        return 1
    return 0


def pin(ax, t, lo, hi, pad: float = LABEL_OFFSET) -> None:
    a, b = sorted((float(lo), float(hi)))
    x0, x1 = sorted(ax.get_xlim())
    if b >= x1 and a > x0:
        t.xy = (b, t.xy[1])
        t.set_ha("right")
        t.set_position((-pad, t.get_position()[1]))
    else:
        t.xy = (max(a, x0), t.xy[1])
        t.set_ha("left")
        t.set_position((pad, t.get_position()[1]))


def keep_inside(ax, t, lo, hi, pad: float = LABEL_OFFSET) -> None:
    side = overflow(ax, t)
    if side < 0:
        t.xy = (min(lo, hi) if ax.get_xlim()[0] <= ax.get_xlim()[1] else max(lo, hi), t.xy[1])
        t.set_ha("left")
        t.set_position((pad, t.get_position()[1]))
        if overflow(ax, t) < 0:
            t.xy = (ax.get_xlim()[0], t.xy[1])
    elif side > 0:
        t.xy = (max(lo, hi) if ax.get_xlim()[0] <= ax.get_xlim()[1] else min(lo, hi), t.xy[1])
        t.set_ha("right")
        t.set_position((-pad, t.get_position()[1]))
        if overflow(ax, t) > 0:
            t.xy = (ax.get_xlim()[1], t.xy[1])


def flip_inside(ax, t) -> None:
    side = overflow(ax, t)
    if side == 0:
        return
    dx, dy = t.get_position()
    t.set_ha("right" if side > 0 else "left")
    t.set_position((-abs(dx) if side > 0 else abs(dx), dy))


def candidates(n: int, at):
    if at is None:
        fr = [0.5, 0.4, 0.6, 0.3, 0.7, 0.2, 0.8, 0.15, 0.85]
        return [(f, s) for f in fr for s in (1, -1)]
    if isinstance(at, (int, float)):
        return [(float(at), 1), (float(at), -1)]
    f = float(at[0])
    side = 1 if len(at) < 2 else (1 if at[1] in ("above", 1, "up") else -1)
    return [(f, side)]


def label(ctx, x, y, text, color=None, at=None, nudge=(0.0, 0.0), layer=None, size="key"):
    ax = ctx.ax
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    ok = np.isfinite(x) & np.isfinite(y)
    x, y = x[ok], y[ok]
    if len(x) == 0:
        return None
    order = np.argsort(x)
    x, y = x[order], y[order]
    figure = ax.figure
    renderer = figure.canvas.get_renderer()
    pts = points(ax)
    best = None
    for f, side in candidates(len(x), at):
        i = int(round(min(max(f, 0.0), 1.0) * (len(x) - 1)))
        t = ax.annotate(text, (x[i], y[i]), xytext=(nudge[0], side * LABEL_OFFSET + nudge[1]),
                        textcoords="offset points", ha="center", va="bottom" if side > 0 else "top",
                        fontsize=ctx.theme.size(size), color=color or ctx.theme.color("ink"), zorder=6)
        bb = t.get_window_extent(renderer)
        inside = ax.bbox
        off = 0 if (bb.x0 >= inside.x0 and bb.x1 <= inside.x1 and bb.y0 >= inside.y0 and bb.y1 <= inside.y1) else 1
        m = ((pts[:, 0] >= bb.x0 - 2) & (pts[:, 0] <= bb.x1 + 2) & (pts[:, 1] >= bb.y0 - 2) & (pts[:, 1] <= bb.y1 + 2))
        s = int(m.sum()) + 1000 * off
        if best is None or s < best[0]:
            if best is not None:
                best[1].remove()
            best = (s, t)
        else:
            t.remove()
    return ctx.add(best[1], layer)


def gap(ctx, x, y0, y1, text=None, layer=None, color=None):
    ax = ctx.ax
    c = color or muted(ctx)
    arrow = ax.annotate("", (x, y1), xytext=(x, y0), arrowprops={"arrowstyle": "<->", "color": c, "lw": 0.8,
                                                                   "shrinkA": 0, "shrinkB": 0})
    arts = [arrow]
    if text:
        arts.append(ax.annotate(text, (x, 0.5 * (y0 + y1)), xytext=(3, 0), textcoords="offset points", ha="left",
                                va="center", fontsize=ctx.theme.size("key"), color=c))
    ctx.add(arts, layer)
    return arts


def zoom(ctx, xlim, ylim, rect=(0.58, 0.08, 0.38, 0.38), layer=None, connectors=True):
    ax = ctx.ax
    inset = ax.inset_axes(list(rect), zorder=7)
    inset.set_facecolor(ctx.theme.color("paper"))
    for line in ax.lines:
        if not isinstance(line, Line2D) or line.get_transform() != ax.transData:
            continue
        inset.plot(line.get_xdata(), line.get_ydata(), color=line.get_color(), ls=line.get_linestyle(),
                   lw=line.get_linewidth(), marker=line.get_marker(), ms=line.get_markersize(),
                   mfc=line.get_markerfacecolor(), mec=line.get_markeredgecolor(), alpha=line.get_alpha(),
                   zorder=line.get_zorder())
    inset.set_xscale(ax.get_xscale())
    inset.set_yscale(ax.get_yscale())
    inset.set_xlim(*xlim)
    inset.set_ylim(*ylim)
    inset.tick_params(labelsize=ctx.theme.size("small"), length=2)
    for s in ("top", "right"):
        inset.spines[s].set_visible(True)
    arts = [inset]
    if connectors:
        arts.extend(link(ctx, ax, inset, xlim, ylim, rect))
    ctx.add(arts, layer)
    return inset


def link(ctx, ax, inset, xlim, ylim, rect) -> list:
    from matplotlib.patches import ConnectionPatch, Rectangle
    c, lw = muted(ctx), 0.6 * ctx.theme.stretch
    (x0, x1), (y0, y1) = sorted(xlim), sorted(ylim)
    box = Rectangle((x0, y0), x1 - x0, y1 - y0, fill=False, edgecolor=c, lw=lw, zorder=6)
    ax.add_patch(box)
    out = [box]
    try:
        to_axes = ax.transAxes.inverted().transform
        (bx0, by0), (bx1, by1) = to_axes(ax.transData.transform([(x0, y0), (x1, y1)]))
    except Exception:
        return out
    ix0, iy0, iw, ih = rect
    if ix0 >= bx1:
        pairs = [((x1, y0), (0, 0)), ((x1, y1), (0, 1))]
        inset.yaxis.tick_right()
    elif ix0 + iw <= bx0:
        pairs = [((x0, y0), (1, 0)), ((x0, y1), (1, 1))]
    elif iy0 >= by1:
        pairs = [((x0, y1), (0, 0)), ((x1, y1), (1, 0))]
        inset.xaxis.tick_top()
    else:
        pairs = [((x0, y0), (0, 1)), ((x1, y0), (1, 1))]
    for here, there in pairs:
        line = ConnectionPatch(xyA=here, coordsA=ax.transData, xyB=there, coordsB=inset.transAxes, color=c, lw=lw,
                               zorder=6)
        ax.add_artist(line)
        out.append(line)
    return out


def callout(ctx, xy, text, offset=(18.0, 14.0), layer=None, color=None, coords="data"):
    ax = ctx.ax
    c = color or muted(ctx)
    art = ax.annotate(text, xy, xycoords=coords, xytext=offset, textcoords="offset points",
                      ha="left" if offset[0] >= 0 else "right", va="bottom" if offset[1] >= 0 else "top",
                      fontsize=ctx.theme.size("key"), color=c,
                      arrowprops={"arrowstyle": "-", "color": c, "lw": 0.6, "shrinkA": 1, "shrinkB": 2},
                      annotation_clip=False, zorder=6)
    return ctx.add(art, layer)
