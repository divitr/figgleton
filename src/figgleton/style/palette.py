from __future__ import annotations

import math
from functools import lru_cache

import numpy as np

from .scope import Layered

WHITE = (0.95047, 1.0, 1.08883)
TO_XYZ = np.array([[0.4124564, 0.3575761, 0.1804375], [0.2126729, 0.7151522, 0.0721750], [0.0193339, 0.1191920, 0.9503041]])
TO_RGB = np.linalg.inv(TO_XYZ)

RAMP_LCH = ((80.0, 28.0, 235.0), (46.0, 41.5, 266.2), (18.0, 40.0, 300.0))
RAMP_DARK_LCH = ((88.0, 24.0, 235.0), (66.0, 40.0, 258.0), (42.0, 44.0, 292.0))
SEQ_LCH = ((97.0, 5.0, 230.0), (80.0, 28.0, 235.0), (46.0, 41.5, 266.2), (18.0, 40.0, 300.0))
SEQ_DARK_LCH = ((14.0, 6.0, 270.0), (42.0, 44.0, 292.0), (66.0, 40.0, 258.0), (90.0, 20.0, 235.0))
DIV_LCH = ((30.0, 40.0, 275.0), (46.0, 41.5, 266.2), (96.0, 2.0, 80.0), (54.2, 76.7, 55.6), (36.0, 58.0, 45.0))
DIV_DARK_LCH = ((72.0, 34.0, 250.0), (55.0, 42.0, 262.0), (20.0, 3.0, 280.0), (60.0, 72.0, 55.0), (76.0, 50.0, 60.0))
CATEGORICAL = ("#0072B2", "#E69F00", "#009E73", "#CC79A7", "#56B4E9", "#D55E00", "#F0E442", "#000000")
RANKED = ("#009E73", "#CC79A7", "#56B4E9", "#D55E00", "#F0E442", "#000000")
DARK_CATEGORICAL = ("#56A8E0", "#F0B13C", "#2FC497", "#E297C0", "#8FD0F5", "#F07A2E", "#F0E442", "#ececec")
DARK_RANKED = ("#2FC497", "#E297C0", "#8FD0F5", "#F07A2E", "#F0E442", "#ececec")

SEQ = Layered("seq", {
    "categorical": CATEGORICAL, "ranked": RANKED, "dark_categorical": DARK_CATEGORICAL, "dark_ranked": DARK_RANKED,
    "ramp": RAMP_LCH, "ramp_dark": RAMP_DARK_LCH, "sequential": SEQ_LCH, "sequential_dark": SEQ_DARK_LCH,
    "diverging": DIV_LCH, "diverging_dark": DIV_DARK_LCH,
})


def hex_of(rgb) -> str:
    r, g, b = (int(round(255 * min(1.0, max(0.0, float(c))))) for c in rgb)
    return f"#{r:02X}{g:02X}{b:02X}"


def rgb_of(color: str) -> tuple[float, float, float]:
    from matplotlib.colors import to_rgb
    return to_rgb(color)


def _lin(c):
    c = np.asarray(c, float)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def _gamma(c):
    c = np.clip(np.asarray(c, float), 0.0, 1.0)
    return np.where(c <= 0.0031308, 12.92 * c, 1.055 * c ** (1 / 2.4) - 0.055)


def lab(color: str) -> tuple[float, float, float]:
    xyz = TO_XYZ @ _lin(rgb_of(color)) / np.array(WHITE)
    f = np.where(xyz > 216 / 24389, np.cbrt(xyz), (24389 / 27 * xyz + 16) / 116)
    return float(116 * f[1] - 16), float(500 * (f[0] - f[1])), float(200 * (f[1] - f[2]))


def lch(color: str) -> tuple[float, float, float]:
    L, a, b = lab(color)
    return L, math.hypot(a, b), math.degrees(math.atan2(b, a)) % 360


def lightness(color: str) -> float:
    return lab(color)[0]


def luminance(color: str) -> float:
    r, g, b = _lin(rgb_of(color))
    return float(0.2126 * r + 0.7152 * g + 0.0722 * b)


def _from_lab(L: float, a: float, b: float):
    fy = (L + 16) / 116
    f = np.array([fy + a / 500, fy, fy - b / 200])
    xyz = np.where(f ** 3 > 216 / 24389, f ** 3, (116 * f - 16) / (24389 / 27)) * np.array(WHITE)
    return TO_RGB @ xyz


def from_lch(L: float, C: float, h: float) -> str:
    c = C
    for _ in range(40):
        rgb = _from_lab(L, c * math.cos(math.radians(h)), c * math.sin(math.radians(h)))
        if np.all(rgb >= -0.02) and np.all(rgb <= 1.02):
            break
        c *= 0.95
    return hex_of(_gamma(rgb))


@lru_cache(maxsize=None)
def anchored(anchors: tuple) -> tuple:
    return tuple(lch(a) if isinstance(a, str) else tuple(float(v) for v in a) for a in anchors)


NEUTRAL_CHROMA = 8.0


def _along(anchors, t: float, neutral: bool = False) -> str:
    anchors = anchored(tuple(anchors))
    t = min(1.0, max(0.0, t))
    seg = (len(anchors) - 1) * t
    i = min(int(seg), len(anchors) - 2)
    u = seg - i
    a, b = anchors[i], anchors[i + 1]
    if neutral and min(a[1], b[1]) < NEUTRAL_CHROMA:
        pa = (a[1] * math.cos(math.radians(a[2])), a[1] * math.sin(math.radians(a[2])))
        pb = (b[1] * math.cos(math.radians(b[2])), b[1] * math.sin(math.radians(b[2])))
        x, y = pa[0] + u * (pb[0] - pa[0]), pa[1] + u * (pb[1] - pa[1])
        return from_lch(a[0] + u * (b[0] - a[0]), math.hypot(x, y), math.degrees(math.atan2(y, x)) % 360)
    dh = ((b[2] - a[2] + 180) % 360) - 180
    return from_lch(a[0] + u * (b[0] - a[0]), a[1] + u * (b[1] - a[1]), a[2] + u * dh)


def positions(n: int) -> list[float]:
    if n <= 1:
        return [0.5]
    span = min(1.0, 0.2 * n)
    lo = 0.5 - span / 2
    return [lo + span * i / (n - 1) for i in range(n)]


def ramp(n: int, dark: bool = False) -> tuple[str, ...]:
    return ramp_of(tuple(SEQ["ramp_dark" if dark else "ramp"]), n)


@lru_cache(maxsize=None)
def ramp_of(anchors: tuple, n: int) -> tuple[str, ...]:
    return tuple(_along(anchors, t) for t in positions(n))


def mix(a: str, b: str, t: float) -> str:
    ra, rb = np.array(rgb_of(a)), np.array(rgb_of(b))
    return hex_of((1 - t) * ra + t * rb)


def cmap(name: str = "sequential", dark: bool = False, neutral: bool = False):
    key = {"sequential": "sequential", "diverging": "diverging", "family": "ramp"}[name]
    return cmap_of(name, tuple(SEQ[key + "_dark" if dark else key]), dark, neutral)


@lru_cache(maxsize=None)
def cmap_of(name: str, anchors: tuple, dark: bool, neutral: bool = False):
    from matplotlib.colors import ListedColormap
    colors = [_along(anchors, t, neutral) for t in np.linspace(0.0, 1.0, 256)]
    return ListedColormap(colors, name=f"figgleton_{name}{'_dark' if dark else ''}")


def contrast(a: str, b: str) -> float:
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


@lru_cache(maxsize=None)
def legible(color: str, paper: str, ratio: float = 4.5) -> str:
    if contrast(color, paper) >= ratio:
        return color
    L, C, h = lch(color)
    up = lightness(paper) < 50
    lo, hi = (L, 100.0) if up else (0.0, L)
    best = from_lch(hi if up else lo, C, h)
    for _ in range(24):
        mid = 0.5 * (lo + hi)
        got = from_lch(mid, C, h)
        if contrast(got, paper) >= ratio:
            best = got
            if up:
                hi = mid
            else:
                lo = mid
        elif up:
            lo = mid
        else:
            hi = mid
    return best


LINE_CONTRAST = 1.5


@lru_cache(maxsize=None)
def line_cycle(colors: tuple, paper: str) -> tuple:
    keep = tuple(c for c in colors if contrast(c, paper) >= LINE_CONTRAST)
    return keep + tuple(c for c in colors if c not in keep)
