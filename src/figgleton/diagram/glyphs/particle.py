from __future__ import annotations

from typing import Any

import numpy as np
from matplotlib.colors import to_rgb
from matplotlib.patches import Circle

from .. import ink
from . import Extent, GlyphContext, glyph


@glyph("particle")
def particle(g: GlyphContext, color: Any = "ours", edge: Any = None, lw: float = 0.6, velocity: Any = None,
             label: str | None = None, size: float = 7.5, shaded: bool = True, **_: Any) -> Extent:
    ax = g.ax
    c = np.array(to_rgb(ink.paint(ax, color)))
    ec = ink.paint(ax, edge) if edge is not None else tuple(0.7 * c)
    circle = Circle((0.0, 0.0), 1.0, facecolor=tuple(c) if not shaded else "none", edgecolor=ec, linewidth=lw, zorder=3)
    ax.add_patch(circle)
    if shaded:
        n = 200
        gx = np.linspace(-1, 1, n)
        X, Y = np.meshgrid(gx, gx)
        Z = np.sqrt(np.clip(1 - X ** 2 - Y ** 2, 0, None))
        light = np.array([-0.45, 0.55, 0.7]) / np.linalg.norm([-0.45, 0.55, 0.7])
        lam = (0.3 + 0.7 * np.clip(X * light[0] + Y * light[1] + Z * light[2], 0, 1))[..., None]
        img = (0.55 * c + 0.45) * lam + 0.75 * c * (1 - lam)
        im = ax.imshow(np.clip(img, 0, 1), extent=(-1, 1, -1, 1), origin="lower", interpolation="bicubic", zorder=2)
        im.set_clip_path(circle)
    x0, x1, y0, y1 = -1.1, 1.1, -1.1, 1.1
    if velocity is not None:
        v = np.asarray(velocity, float)
        a = ink.unit(v) * 1.15
        b = a + v
        ink.arrow(ax, tuple(a), tuple(b), ec, lw=0.9, z=4)
        x0, x1 = min(x0, b[0] - 0.2), max(x1, b[0] + 0.2)
        y0, y1 = min(y0, b[1] - 0.2), max(y1, b[1] + 0.2)
    if label:
        dpp = (x1 - x0) / g.width_pt
        ink.label(ax, (0.0, -1.0), label, ec, size, dy=-2.0, va="top")
        y0 = min(y0, -1.0 - (size + 3.0) * dpp)
    return Extent(x0, x1, y0, y1, {"center": (0.0, 0.0)})
