from __future__ import annotations

from typing import Any, Callable

import numpy as np

from figgleton import nuclear as N
from figgleton.diagram import ink
from figgleton.diagram.glyphs import Extent, GlyphContext, draw
from figgleton.stylesheet import stylesheet

MN, AMU, C = 939.565, 931.494, 29.9792458
R0 = 0.0275
NAME = 8.0
PHOTON_L = 0.3
PHOTON_GAP = 0.015
HUES = {
    "formation": ("#33307A", "#E9E8F4"),
    "scission": ("#8E2F52", "#F5E6EC"),
    "deexcitation": ("#1D6F63", "#E2F1EE"),
    "delayed": ("#7A6418", "#F6EFD9"),
}

style = stylesheet("nuclear")
style.tokens(**HUES)
style.alias("decay", "chain", color="delayed", tint="#EFECE3")
style.alias("levels", "geometry", color="deexcitation")


def speed(ke: Any, mass: float) -> Any:
    gamma = 1.0 + np.asarray(ke, float) / mass
    return C * np.sqrt(1.0 - 1.0 / gamma ** 2)


def radius(A: float, r0: float = R0) -> float:
    return r0 * float(A) ** (1.0 / 3.0)


def nlength(E: float) -> float:
    return 0.2 + 0.19 * float(speed(E, MN))


def basis(direction: Any) -> tuple[np.ndarray, np.ndarray]:
    f = np.asarray(direction, float)
    f = f / np.linalg.norm(f)
    z = np.array([0.0, 0.0, 1.0])
    e2 = z - z.dot(f) * f
    return f, e2 / np.linalg.norm(e2)


def flat(v: Any, f: np.ndarray, e2: np.ndarray) -> np.ndarray:
    p = np.array([np.dot(v, f), np.dot(v, e2)])
    n = np.linalg.norm(p)
    return p / n if n > 1e-9 else np.array([1.0, 0.0])


def angle(u: Any) -> float:
    return float(np.degrees(np.arctan2(u[1], u[0])) % 360.0)


def nuclide(A: Any, Z: Any, star: bool = False) -> str:
    return rf"$^{{{int(A)}}}${N.symbol(int(Z))}" + (r"$^{*}$" if star else "")


def point(p: Any) -> tuple[float, float]:
    a = np.asarray(p, float)
    return float(a[0]), float(a[1])


def fermion(g: Any, a: Any, b: Any, color: Any = None, **kw: Any) -> list:
    return ink.fermion(g.ax, point(a), point(b), color or g.ink, **kw)


def photon(g: Any, a: Any, u: Any, r: float = 0.0, length: float = PHOTON_L, color: Any = None, **kw: Any) -> list:
    a, u = np.asarray(a, float), np.asarray(u, float)
    kw.setdefault("z", 3)
    return ink.photon(g.ax, point(a + u * (r + PHOTON_GAP)), point(a + u * (r + PHOTON_GAP + length)), color or g.ink,
                      **kw)


def doubleline(g: Any, a: Any, b: Any, color: Any = None, **kw: Any) -> list:
    return ink.doubleline(g.ax, point(a), point(b), color or g.ink, **kw)


def nucleus(g: Any, at: Any, A: float, Z: Any = None, star: bool = False, label_y: float | None = None,
            va: str = "bottom", size: float = NAME, r0: float = R0) -> float:
    r = radius(A, r0)
    g.blob(np.asarray(at, float), r)
    if Z is not None and label_y is not None:
        g.label((float(np.asarray(at)[0]), label_y), nuclide(A, Z, star), size, va=va)
    return r


def emit(g: Any, at: Any, r: float, u: Any, E: float) -> np.ndarray:
    at, u = np.asarray(at, float), np.asarray(u, float)
    tip = at + u * (r + nlength(E))
    fermion(g, at + u * r, tip)
    return tip


def stages(sheet: Any, table: dict[str, Callable]) -> None:
    for name, fn in table.items():
        sheet.stage(name)(fn)


def mode_glyph(shape: str, mode: str, **extra: Any) -> Callable[..., Extent]:
    edge = mode + ".edge"

    def build(g: GlyphContext, **params: Any) -> Extent:
        params.pop("anchor", None)
        kw = dict(shape=shape, color=mode, edge=edge, flip=True)
        kw.update(extra)
        kw.update({k: v for k, v in params.items() if k in ("hot", "centers", "spins", "heat_arrow")})
        ext = draw("dinuclear", g.ax, g.theme, g.width_pt, **kw)
        ext.meta["color"] = edge
        return ext
    return build


def plain_glyph(shape: str, hue: str = "scission", **extra: Any) -> Callable[..., Extent]:
    def build(g: GlyphContext, **params: Any) -> Extent:
        params.pop("anchor", None)
        ext = draw("dinuclear", g.ax, g.theme, g.width_pt, shape=shape, flip=True, **extra)
        ext.meta["color"] = hue
        return ext
    return build


def dinuclear(sheet: Any, table: dict[str, Callable[..., Extent]]) -> None:
    for name, fn in table.items():
        sheet.glyph(name)(fn)


@style.glyph("vertex")
def vertex(g: GlyphContext, incoming: int = 1, outgoing: int = 2, color: Any = "ink", lines: str = "fermion",
           out: str | None = None, length: float = 1.0, spread: float = 70.0, dot: float = 3.0,
           label: str | None = None, size: float = 7.2, **_: Any) -> Extent:
    ax = g.ax
    kinds = {"fermion": ink.fermion, "photon": ink.photon, "double": ink.doubleline, "line": ink.line}
    first, second = kinds.get(lines, ink.fermion), kinds.get(out or lines, ink.fermion)
    pts = [(0.0, 0.0)]

    def fan(n: int, base: float) -> list[float]:
        if n <= 1:
            return [base]
        return list(np.linspace(base - spread / 2, base + spread / 2, n))
    for a in fan(incoming, 180.0):
        p = point(ink.heading(a) * length)
        if first is ink.line:
            first(ax, [p, (0.0, 0.0)], color)
        else:
            first(ax, p, (0.0, 0.0), color)
        pts.append(p)
    for a in fan(outgoing, 0.0):
        p = point(ink.heading(a) * length)
        if second is ink.line:
            second(ax, [(0.0, 0.0), p], color)
        else:
            second(ax, (0.0, 0.0), p, color)
        pts.append(p)
    ink.dot(ax, (0.0, 0.0), dot, color)
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    pad = 0.12 * length
    y0 = min(ys) - pad
    if label:
        ink.label(ax, (0.0, min(ys)), label, color, size, dy=-2.0, va="top")
        y0 -= (size + 3.0) * (max(xs) - min(xs) + 2 * pad) / g.width_pt
    return Extent(min(xs) - pad, max(xs) + pad, y0, max(ys) + pad, {"center": (0.0, 0.0)})


@style.glyph("nuclide")
def nuclide_glyph(g: GlyphContext, A: float = 236, Z: Any = 92, star: bool = False, color: Any = "scission",
                  where: str = "below", size: float = NAME, gap: float = 2.5, **_: Any) -> Extent:
    ax = g.ax
    r = radius(A, 1.0)
    face = color + ".tint" if isinstance(color, str) and not color.startswith("#") else "paper"
    ink.blob(ax, (0.0, 0.0), r, color=color, face=face, lw=ink.LW)
    pad = 0.06 * r
    x0, x1, y0, y1 = -r - pad, r + pad, -r - pad, r + pad
    if where != "none":
        z = N.charge(Z) if isinstance(Z, str) else int(Z)
        text = nuclide(A, z, star)
        h = (size * 1.1 + gap) * (x1 - x0) / g.width_pt
        if where == "above":
            ink.label(ax, (0.0, r), text, color, size, dy=gap, va="bottom")
            y1 += h
        else:
            ink.label(ax, (0.0, -r), text, color, size, dy=-gap, va="top")
            y0 -= h
    return Extent(x0, x1, y0, y1, {"center": (0.0, 0.0)})


__all__ = ["speed", "radius", "nlength", "basis", "flat", "angle", "nuclide", "fermion", "photon",
           "doubleline", "nucleus", "emit", "stages", "mode_glyph", "plain_glyph", "dinuclear", "vertex", "HUES"]
