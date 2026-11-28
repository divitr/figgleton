from __future__ import annotations

from typing import Any, Sequence

import numpy as np

from figgleton.diagram import ink
from figgleton.diagram.glyphs import Extent, GlyphContext, draw
from figgleton.stylesheet import stylesheet

style = stylesheet("statmech")
style.tokens(particle="#2F6DB5", kick="#C8372D", trap="#3A3A3A", hot="#C8372D", cold="#2F6DB5")


@style.glyph("trap")
def trap(g: GlyphContext, stiffness: float = 1.0, center: float = 0.0, x: float | None = None, kick: bool = True,
         color: Any = "trap", **params: Any) -> Extent:
    params.pop("anchor", None)
    return draw("potential", g.ax, g.theme, g.width_pt, shape="harmonic", family=(stiffness,), centers=(center,),
                current=0, x=x, kick=kick, color=color, particle="particle", kick_color="kick", **params)


def loop(points: Sequence[Sequence[float]] | None = None, a: float = 1.0, b: float = 0.6, n: int = 721,
         closed: bool = True) -> np.ndarray:
    if points is None:
        t = np.linspace(0.0, 2 * np.pi, n)
        return np.column_stack([a * np.cos(t), b * np.sin(t)])
    P = np.asarray(points, float)
    if closed and not np.allclose(P[0], P[-1]):
        P = np.vstack([P, P[:1]])
    segs = []
    for p, q in zip(P[:-1], P[1:]):
        k = max(2, int(n * np.linalg.norm(q - p) / max(1e-9, ink.arclen(P)[-1])))
        segs.append(np.linspace(p, q, k, endpoint=False))
    segs.append(P[-1:])
    return np.vstack(segs)


def ticks(ax: Any, path: np.ndarray, n: int, color: Any = "ink", half: float = 0.04, lw: float = 0.7,
          speed: Any = None) -> list:
    S = ink.arclen(path)
    if speed is None:
        at = np.linspace(0.0, S[-1], n, endpoint=False)
    else:
        w = np.asarray(speed(np.linspace(0.0, 1.0, len(path))), float)
        tau = np.concatenate([[0.0], np.cumsum(np.diff(S) / np.maximum(w[1:], 1e-9))])
        at = np.interp(np.linspace(0.0, tau[-1], n, endpoint=False), tau, S)
    out = []
    for s in at:
        p = ink.point_at(path, S, s)
        q = ink.point_at(path, S, min(S[-1], s + 1e-3 * S[-1]))
        u = ink.unit(q - p)
        nrm = ink.perp(u) * half
        out += ink.line(ax, [tuple(p - nrm), tuple(p + nrm)], color, lw, z=5)
    return out


def arrows(ax: Any, path: np.ndarray, n: int = 2, color: Any = "ink", offset: float = 0.125) -> list:
    S = ink.arclen(path)
    out = []
    for k in range(n):
        s = (offset + k / n) * S[-1]
        p = ink.point_at(path, S, s)
        q = ink.point_at(path, S, min(S[-1], s + 1e-3 * S[-1]))
        out += ink.arrowhead(ax, tuple(p), tuple(q), color, anchor="center")
    return out


@style.glyph("cycle")
def cycle(g: GlyphContext, points: Sequence[Sequence[float]] | None = None, a: float = 1.0, b: float = 0.6,
          ticks_n: int = 12, arrows_n: int = 2, color: Any = "ink", lw: float = 1.1, labels: Any = None,
          size: float = 7.2, speed: Any = None, **_: Any) -> Extent:
    ax = g.ax
    P = loop(points, a, b)
    dpp = float(np.ptp(P[:, 0]) or 1.0) / g.width_pt
    ink.line(ax, P, color, lw, z=4)
    ticks(ax, P, ticks_n, color, half=2.2 * dpp, speed=speed)
    arrows(ax, P, arrows_n, color)
    x0, x1 = float(P[:, 0].min()), float(P[:, 0].max())
    y0, y1 = float(P[:, 1].min()), float(P[:, 1].max())
    pad = 0.08 * max(x1 - x0, y1 - y0)
    if labels and points is not None:
        for (px, py), text in zip(points, labels):
            if text:
                va = "bottom" if py >= 0.5 * (y0 + y1) else "top"
                ink.label(ax, (px, py), text, color, size, dy=3.0 if va == "bottom" else -3.0, va=va)
        pad *= 2.5
    return Extent(x0 - pad, x1 + pad, y0 - pad, y1 + pad, {"center": (0.5 * (x0 + x1), 0.5 * (y0 + y1))})


def jump(ax: Any, x: float, y0: float, y1: float, color: Any = "muted", label: str | None = None, lw: float = 0.9,
         size: float = 7.0, side: str = "right") -> list:
    out = ink.line(ax, [(x, y0), (x, y1)], color, lw, ls=(0, (2.5, 1.8)), z=4)
    out += ink.arrowhead(ax, (x, y1), (x, y1 + (y1 - y0)), color)
    if label:
        dx = 3.0 if side == "right" else -3.0
        out += ink.label(ax, (x, 0.5 * (y0 + y1)), label, color, size, dx=dx,
                         ha="left" if side == "right" else "right")
    return out


__all__ = ["trap", "cycle", "loop", "ticks", "arrows", "jump"]
