from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np
from matplotlib.colors import to_rgb
from matplotlib.patches import Polygon

from .. import ink
from . import Extent, GlyphContext, glyph

INK = "scission"
SHADE = {False: ("#FCF6F8", "#DDB6C6"), True: ("#F6DCE6", "#C98AA3")}
LIGHT = np.array([-0.45, 0.55, 0.7]) / np.linalg.norm([-0.45, 0.55, 0.7])
GRAY = "#8A8A8A"
LW = 0.7


def q_of(beta: float) -> float:
    return (1 + 0.6308 * beta) ** 1.5


def spheroid(A: float, q: float) -> tuple[float, float]:
    return 0.115 * A ** (1 / 3) * q ** (2 / 3), 0.115 * A ** (1 / 3) * q ** (-1 / 3)


@dataclass(frozen=True)
class Shape:
    Ah: float
    qh: float
    Al: float
    ql: float
    k: float = 0.07

    @property
    def H(self) -> tuple[float, float]:
        return spheroid(self.Ah, self.qh)

    @property
    def L(self) -> tuple[float, float]:
        return spheroid(self.Al, self.ql)

    @property
    def xh(self) -> float:
        return -(self.H[0] - 0.01)

    @property
    def xl(self) -> float:
        return self.L[0] - 0.01

    def grid(self, n: int = 900) -> np.ndarray:
        return np.linspace(self.xh - self.H[0] - 0.02, self.xl + self.L[0] + 0.02, n)

    def radius(self, X: np.ndarray) -> np.ndarray:
        H, L, k = self.H, self.L, self.k

        def f(r: np.ndarray) -> np.ndarray:
            f1 = ((X - self.xh) / H[0]) ** 2 + (r / H[1]) ** 2 - 1
            f2 = ((X - self.xl) / L[0]) ** 2 + (r / L[1]) ** 2 - 1
            m = np.minimum(f1, f2)
            return m - k * np.log(np.exp(-(f1 - m) / k) + np.exp(-(f2 - m) / k))
        lo, hi = np.zeros_like(X), np.full_like(X, 1.5)
        for _ in range(60):
            mid = 0.5 * (lo + hi)
            inside = f(mid) < 0
            lo, hi = np.where(inside, mid, lo), np.where(inside, hi, mid)
        return np.where(f(np.zeros_like(X)) < 0, lo, 0.0)

    def height(self) -> float:
        return max(self.H[1], self.L[1])


PRESETS = {
    "S1": Shape(134, 1.12, 102, 1.6),
    "S2": Shape(142, 1.6, 94, 1.6),
    "SL": Shape(118, 1.75, 118, 1.75),
    "S1_134": Shape(134, q_of(0.20), 102, q_of(0.55)),
    "S2_134": Shape(134, q_of(0.55), 102, q_of(0.55)),
}


def shape_of(shape: Any) -> Shape:
    if isinstance(shape, Shape):
        return shape
    if isinstance(shape, str):
        return PRESETS[shape]
    return Shape(*shape)


def palette(color: Any, paper: Any = None) -> tuple[np.ndarray, np.ndarray]:
    c = np.array(to_rgb(color))
    if paper is not None:
        p = np.array(to_rgb(paper))
        return 0.55 * c + 0.45 * p, 0.25 * c + 0.75 * p
    return 0.12 * c + 0.88, 0.45 * c + 0.55


def margins(shape: Shape, spins: str | None, centers: bool, heat_arrow: bool, orbital: str | None = None) -> tuple[float, float]:
    top = shape.height() + (0.64 if spins else (0.5 if heat_arrow else 0.06))
    bottom = shape.height() + (0.66 if spins else (0.3 if centers else 0.06))
    if spins == "wriggling" or (spins and orbital):
        bottom = shape.height() + 1.02
    return top, bottom


def shade(ax, X: np.ndarray, r: np.ndarray, sx: float, light: np.ndarray, lite, dark, hot: bool, neck: float,
          outline, paper=None) -> Any:
    rm = r.max()
    gx = np.linspace(X[0], X[-1], 700)
    gy = np.linspace(-rm, rm, 360)
    R = np.interp(gx, X, r)[None, :]
    dR = np.interp(gx, X, np.gradient(r, X))[None, :]
    Y = gy[:, None]
    Z = np.sqrt(np.clip(R ** 2 - Y ** 2, 0, None))
    n = np.stack([np.broadcast_to(-R * dR, Z.shape), np.broadcast_to(Y, Z.shape), Z], -1)
    n = n / np.clip(np.linalg.norm(n, axis=-1, keepdims=True), 1e-9, None)
    lam = (0.25 + 0.75 * np.clip(n @ light, 0, 1))[..., None]
    img = dark * (1 - lam) + lite * lam
    if hot:
        if paper is not None:
            hl, hd = np.clip(lite + 0.45 * (lite - dark), 0, 1), np.clip(dark + 0.45 * (lite - dark), 0, 1)
        else:
            hl, hd = (np.array(to_rgb(c)) for c in SHADE[True])
        w = (gx[None, :] <= neck)[..., None]
        img = np.where(w, hd * (1 - lam) + hl * lam, img)
    x0, x1 = sorted((sx * gx[0], sx * gx[-1]))
    if sx < 0:
        img = img[:, ::-1]
    im = ax.imshow(img, extent=(x0, x1, gy[0], gy[-1]), origin="lower", interpolation="bicubic", zorder=2,
                   aspect="auto")
    im.set_clip_path(outline)
    return im


@glyph("dinuclear")
def dinuclear(g: GlyphContext, shape: Any = "S1", hot: bool = False, centers: bool = False, spins: str | None = None,
              color: Any = None, edge: Any = None, flip: bool = False, heat_arrow: bool = False, lw: float = LW,
              head=(3.0, 1.3), orbital: str | None = None, **_: Any) -> Extent:
    ax = g.ax
    s = shape_of(shape)
    fill = ink.paint(ax, color) if color is not None else None
    edge_c = ink.paint(ax, edge) if edge is not None else (fill if fill is not None else ink.paint(ax, INK))
    sx = -1.0 if flip else 1.0
    light = LIGHT * np.array([-1.0, 1.0, 1.0]) if flip else LIGHT
    X = s.grid()
    r = s.radius(X)
    keep = r > 0
    X, r = X[keep], r[keep]
    neck = X[np.argmin(np.where((X > s.xh) & (X < s.xl), r, np.inf))]
    pts = np.concatenate([np.stack([sx * X, r], 1), np.stack([sx * X[::-1], -r[::-1]], 1)])
    outline = Polygon(pts, closed=True, facecolor="none", edgecolor="none", zorder=2)
    ax.add_patch(outline)
    theme = ink.theme_of(ax)
    paper = ink.paint(ax, "paper") if ink.is_dark(theme) else None
    if fill is not None:
        lite, dark = palette(fill, paper)
    elif paper is not None:
        lite, dark = palette(ink.paint(ax, INK), paper)
    else:
        lite, dark = (np.array(to_rgb(c)) for c in SHADE[False])
    shade(ax, X, r, sx, light, lite, dark, hot, neck, outline, paper)
    ax.add_patch(Polygon(pts, closed=True, facecolor="none", edgecolor=edge_c, linewidth=lw, zorder=3,
                         joinstyle="round"))
    xh, xl = sx * s.xh, sx * s.xl
    h = s.height()
    if centers:
        for x in (xh, xl):
            ink.dot(ax, (x, 0.0), 1.8, edge_c, z=6)
        y = -h - 0.16
        ink.arrow(ax, (xh, y), (xl, y), edge_c, lw=0.6, head=(2.6, 1.0), both=True, z=6)
    if spins:
        sg = (1, 1) if spins == "wriggling" else (1, -1)
        for x, b, sgn in ((xh, s.H[1], sg[0]), (xl, s.L[1], sg[1])):
            ink.arrow(ax, (x, sgn * (b + 0.03)), (x, sgn * (b + 0.58)), edge_c if color else INK, lw=0.9,
                      head=(3.6, 1.6), z=6)
        if spins == "wriggling":
            ink.arrow(ax, (0.0, -h * 0.55), (0.0, -h - 0.42), GRAY, lw=0.9, head=(3.6, 1.6), z=6)
            ink.label(ax, (0.0, -h - 0.42), orbital or r"$\mathbf{L}$", GRAY, 6.5, dy=-1.5, va="top")
        elif orbital:
            ink.label(ax, (0.0, -h - 0.42), orbital, GRAY, 6.5, dy=-1.5, va="top")
    if heat_arrow:
        ink.arrow(ax, (xl, s.L[1] + 0.08), (xh, s.H[1] + 0.08), edge_c if color else INK, lw=lw,
                  head=head, rad=-0.45, z=6)
    pad = 0.08
    top, bottom = margins(s, spins, centers, heat_arrow, orbital)
    x0, x1 = sorted((sx * (X[0] - pad), sx * (X[-1] + pad)))
    return Extent(x0, x1, -bottom, top, {"heavy": (xh, 0.0), "light": (xl, 0.0), "neck": (sx * neck, 0.0),
                                        "center": (0.5 * (x0 + x1), 0.0)})
