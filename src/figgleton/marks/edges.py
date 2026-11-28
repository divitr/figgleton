from __future__ import annotations

from typing import Any

import numpy as np

from ..style import tokens
from ..style.theme import Mark
from .base import Scale, arr, edge_transform, shift, tag

UP = {"y": "^", "x": ">"}
DOWN = {"y": "v", "x": "<"}


def _limits(ax, limits, axis: str) -> tuple[float, float]:
    if limits is None:
        limits = ax.get_ylim() if axis == "y" else ax.get_xlim()
    lo, hi = float(min(limits)), float(max(limits))
    return lo, hi


def refbar(ax, x, rel, mark: Mark, layer_ctx: Any = None, center: float = 1.0, limits=None,
           offset: tuple[float, float] = (0.0, 0.0)) -> list:
    lo, hi = _limits(ax, limits, "y")
    xs = arr(x)
    rels = np.broadcast_to(arr(rel), xs.shape)
    s = Scale(ax, "y")
    pad = tokens.REFBAR_PAD * (s.fwd(hi) - s.fwd(lo))
    trans = shift(ax, *offset)
    color = mark.color
    out = []
    for xi, r in zip(xs, rels):
        if not np.isfinite(r):
            continue
        a, b = center - r * center, center + r * center
        if lo < a and b < hi:
            kw = {**mark.errorbar_kw(), "label": None, "zorder": mark.z}
            if offset != (0.0, 0.0):
                kw["transform"] = trans
            out.append(ax.errorbar([xi], [center], yerr=[[center - a], [b - center]], **kw))
            continue
        low_off, high_off = a <= lo, b >= hi
        ya = s.inv(s.fwd(lo) + pad) if low_off else a
        yb = s.inv(s.fwd(hi) - pad) if high_off else b
        out += ax.plot([xi, xi], [ya, yb], color=color, lw=mark.elw, alpha=mark.alpha, zorder=mark.z, transform=trans,
                       solid_capstyle="butt")
        for y, off, arrow in ((ya, low_off, "v"), (yb, high_off, "^")):
            if off:
                out += ax.plot([xi], [y], marker=arrow, ms=mark.arrow, mew=0.0, color=color, ls="none", alpha=mark.alpha,
                               zorder=mark.z, transform=trans, clip_on=False)
            elif mark.capsize > 0:
                out += ax.plot([xi], [y], marker="_", ms=2 * mark.capsize, mew=mark.elw, color=color, ls="none",
                               alpha=mark.alpha, zorder=mark.z, transform=trans)
        out += ax.plot([xi], [center], marker=mark.marker or "o", ms=mark.ms, color=color, mfc=mark.mfc or color,
                       mec=mark.mec or color, mew=mark.mew, ls="none", alpha=mark.alpha, zorder=mark.z, transform=trans)
    return tag(out, layer_ctx)


def offscale(ax, x, y, mark: Mark, layer_ctx: Any = None, limits=None, fmt: str = "{:.2f}", axis: str = "y",
             offset: tuple[float, float] = (0.0, 0.0), text: bool = True, size: float | None = None,
             gap: float = 1.0, text_color: str | None = None) -> list:
    pos, val = (arr(x), arr(y)) if axis == "y" else (arr(y), arr(x))
    lo, hi = _limits(ax, limits, axis)
    inside = (val > lo) & (val < hi) | ~np.isfinite(val)
    out = []
    kw = {**mark.point_kw(), "label": None}
    if inside.any():
        xs, ys = (pos[inside], val[inside]) if axis == "y" else (val[inside], pos[inside])
        out += ax.plot(xs, ys, transform=shift(ax, *offset), **kw)
    edge = edge_transform(ax, axis)
    e = tokens.OFFSCALE_EDGE
    for p, v in zip(pos[~inside], val[~inside]):
        up = v >= hi
        frac = 1.0 - e if up else e
        xy = (p, frac) if axis == "y" else (frac, p)
        marker = UP[axis] if up else DOWN[axis]
        out += ax.plot([xy[0]], [xy[1]], transform=shift(ax, *offset, base=edge),
                       **{**kw, "marker": marker, "clip_on": False})
        if text:
            d = 0.5 * mark.ms + gap
            dx, dy = (offset[0] + d, offset[1]) if axis == "y" else (offset[0], offset[1] + d)
            ha, va = ("left", "center") if axis == "y" else ("center", "bottom")
            out.append(ax.text(xy[0], xy[1], fmt.format(v), transform=shift(ax, dx, dy, base=edge), ha=ha, va=va,
                               fontsize=size or mark.text, color=text_color or mark.color, zorder=mark.z,
                               clip_on=False))
    return tag(out, layer_ctx)


def value(ax, x, y, labels, mark: Mark, layer_ctx: Any = None, side: str = "right", gap: float = 1.5,
          size: float | None = None, color: str | None = None, fmt: str = "{:g}",
          offset: tuple[float, float] = (0.0, 0.0)) -> list:
    xs, ys = arr(x), arr(y)
    if isinstance(labels, str):
        labels = [labels] * len(xs)
    elif labels is None:
        labels = [fmt.format(v) for v in ys]
    else:
        labels = [t if isinstance(t, str) else fmt.format(t) for t in np.atleast_1d(labels)]
    d = 0.5 * (mark.ms if mark.marker else 0.0) + gap
    dx, dy, ha, va = {"right": (d, 0.0, "left", "center"), "left": (-d, 0.0, "right", "center"),
                      "above": (0.0, d, "center", "bottom"), "below": (0.0, -d, "center", "top")}[side]
    out = []
    for xi, yi, t in zip(xs, ys, labels):
        out.append(ax.text(xi, yi, t, transform=shift(ax, dx + offset[0], dy + offset[1]), ha=ha, va=va,
                           fontsize=size or mark.text, color=color or mark.color, zorder=mark.z + 0.1))
    return tag(out, layer_ctx)
