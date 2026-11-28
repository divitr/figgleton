from __future__ import annotations

from typing import Any, Callable, Sequence

import numpy as np

from .. import ink
from . import Extent, GlyphContext, glyph

KICK = "#C8372D"
PARTICLE = "#2F6DB5"
FAINT = "#BDBDBD"
HARMONIC = (0.45, 0.7, 1.0, 1.45)


def tilted(s: float) -> Callable[[np.ndarray], np.ndarray]:
    return lambda x: x ** 4 / 4 - x ** 2 / 2 - s * x


def harmonic(lam: float, center: float = 0.0) -> Callable[[np.ndarray], np.ndarray]:
    return lambda x: 0.5 * lam * (x - center) ** 2


def well(U: Callable[[np.ndarray], np.ndarray], lo: float, hi: float) -> float:
    xs = np.linspace(lo, hi, 4001)
    return float(xs[np.argmin(U(xs))])


def family_of(shape: str, family: Sequence[Any] | None, centers: Sequence[float] | None) -> list:
    if shape == "double":
        fam = family if family is not None else (0.0, 0.12, 0.24)
        return [f if callable(f) else tilted(float(f)) for f in fam]
    fam = family if family is not None else HARMONIC
    cs = list(centers) if centers is not None else [0.0] * len(fam)
    return [f if callable(f) else harmonic(float(f), float(c)) for f, c in zip(fam, cs)]


@glyph("potential")
def potential(g: GlyphContext, shape: str = "harmonic", family: Sequence[Any] | None = None,
              centers: Sequence[float] | None = None, current: int | None = None,
              xlim: tuple[float, float] | None = None, x: float | None = None, color: Any = "ink",
              faint: Any = FAINT, lw: float = 1.3, faint_lw: float = 0.8, particle: Any = PARTICLE,
              particle_pt: float = 5.0, kick: bool = True, kick_color: Any = KICK, kick_angle: float | None = None,
              kick_len: float | None = None, ceiling: float | None = None, **_: Any) -> Extent:
    ax = g.ax
    double = shape == "double"
    curves = family_of(shape, family, centers)
    if current is None:
        current = 1 if double else min(2, len(curves) - 1)
    if xlim is None:
        xlim = (-1.75, 1.75) if double else (-1.6, 1.6)
    xs = np.linspace(xlim[0], xlim[1], 400)
    ys = [U(xs) for U in curves]
    lo = min(float(y.min()) for y in ys)
    top_cap = ceiling if ceiling is not None else (None if double else float(ys[current].max()))
    if top_cap is not None:
        ys = [np.where(y <= top_cap, y, np.nan) for y in ys]
    hi = max(float(np.nanmax(y)) for y in ys)
    span = xlim[1] - xlim[0]
    dpp = span / g.width_pt
    for i, y in enumerate(ys):
        if i != current:
            ink.line(ax, np.column_stack([xs, y])[np.isfinite(y)], faint, faint_lw, z=2, cap="round")
    U = curves[current]
    yc = ys[current]
    ink.line(ax, np.column_stack([xs, yc])[np.isfinite(yc)], color, lw, z=3, cap="round")
    if x is not None:
        px = x
    elif double:
        px = well(U, xlim[0], 0.0)
    else:
        px = 0.42 * xlim[0]
    slope = float((U(np.array([px + 1e-4])) - U(np.array([px - 1e-4])))[0] / 2e-4)
    nrm = ink.unit((-slope, 1.0))
    base = np.array([px, float(U(np.array([px]))[0])])
    pc = base + nrm * (particle_pt / 2 + lw / 2) * dpp
    ink.dot(ax, tuple(pc), particle_pt, particle, z=6, edge="paper", mew=0.5)
    top = hi + 0.1 * (hi - lo)
    x0, x1 = xlim
    if kick:
        angle = kick_angle if kick_angle is not None else (38.0 if double else 100.0)
        length = kick_len if kick_len is not None else (0.75 if double else 0.26 * span)
        u = ink.heading(angle)
        a = pc + u * (particle_pt * 0.9) * dpp
        b = a + u * length
        ink.kick(ax, tuple(a), tuple(b), kick_color, z=7)
        top = max(top, b[1] + 3 * dpp)
        x0, x1 = min(x0, b[0] - 3 * dpp), max(x1, b[0] + 3 * dpp)
    bottom = lo - 0.08 * (hi - lo)
    return Extent(x0, x1, bottom, top, {"particle": (float(pc[0]), float(pc[1])),
                                        "center": (0.5 * (x0 + x1), 0.5 * (top + bottom))},
                  meta={"color": ink.paint(ax, color)})
