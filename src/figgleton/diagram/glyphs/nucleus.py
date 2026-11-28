from __future__ import annotations

from typing import Any

from .. import ink
from . import Extent, GlyphContext, glyph


def radius(A: float, r0: float = 1.0) -> float:
    return r0 * float(A) ** (1.0 / 3.0)


@glyph("nucleus")
def nucleus(g: GlyphContext, A: float = 236, label: str | None = None, color: Any = "scission", face: Any = None,
            lw: float = 0.8, where: str = "below", size: float = 8.0, gap: float = 2.5, **_: Any) -> Extent:
    ax = g.ax
    r = radius(A)
    fc = face if face is not None else (color + ".tint" if isinstance(color, str) and not color.startswith("#") else "paper")
    ink.blob(ax, (0.0, 0.0), r, color=color, face=fc, lw=lw)
    pad = 0.06 * r
    x0, x1, y0, y1 = -r - pad, r + pad, -r - pad, r + pad
    if label and where != "none":
        dpp = (x1 - x0) / g.width_pt
        h = (size * 1.1 + gap) * dpp
        if where == "above":
            ink.label(ax, (0.0, r), label, color, size, dy=gap, va="bottom")
            y1 += h
        elif where == "inside":
            ink.label(ax, (0.0, 0.0), label, color, size)
        else:
            ink.label(ax, (0.0, -r), label, color, size, dy=-gap, va="top")
            y0 -= h
    return Extent(x0, x1, y0, y1, {"center": (0.0, 0.0)})
