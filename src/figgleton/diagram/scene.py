from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
from matplotlib.axis import Axis
from matplotlib.spines import Spine
from matplotlib.transforms import Bbox

from ..style import tokens
from . import ink

GRAY_INK = "#C4C4C4"
GRAY_TINT = "#F3F3F3"
STAGE_ALIAS = {"deexcite": "deexcitation", "de-excitation": "deexcitation"}
SIDES = {
    "top": (0.0, 0.5), "bottom": (0.0, -0.5), "left": (-0.5, 0.0), "right": (0.5, 0.0),
    "top-left": (-0.5, 0.5), "top-right": (0.5, 0.5), "bottom-left": (-0.5, -0.5), "bottom-right": (0.5, -0.5),
}


@dataclass(frozen=True)
class Hue:
    ink: str
    tint: str


def stage(name: str, theme: Any = None, active: bool = True) -> Hue:
    if not active:
        if ink.is_dark(theme):
            return Hue(ink.tone(theme, GRAY_INK), ink.tone(theme, GRAY_TINT))
        return Hue(GRAY_INK, GRAY_TINT)
    key = STAGE_ALIAS.get(name, name)
    if ink.is_dark(theme) and hasattr(theme, "stage"):
        return Hue(*theme.stage(key))
    dark, tint = tokens.STAGES[key]
    if theme is not None:
        c = theme.color(key)
        dark = c if isinstance(c, str) and c.startswith("#") else dark
    return Hue(dark, tint)


@dataclass
class Node:
    x: float
    y: float
    w: float = 0.0
    h: float = 0.0
    r: float = 0.0
    shape: str = "box"
    artists: list = field(default_factory=list)
    name: str | None = None

    @property
    def center(self) -> np.ndarray:
        return np.array([self.x, self.y])

    def port(self, side: Any = "top", inset: float = 0.0, along: float = 0.0, gap: float = 0.0) -> np.ndarray:
        if self.shape == "circle":
            u = ink.heading(float(side)) if np.isscalar(side) and not isinstance(side, str) else self.vector(side)
            return self.center + u * (self.r + gap)
        sx, sy = SIDES[side]
        p = self.center + np.array([sx * self.w, sy * self.h])
        if sx and sy:
            p[0] -= np.sign(sx) * inset
        elif sy:
            p[0] += along
            p[1] += np.sign(sy) * gap
        else:
            p[1] += along
            p[0] += np.sign(sx) * gap
        if sy and not sx:
            p[1] -= np.sign(sy) * inset
        if sx and not sy:
            p[0] -= np.sign(sx) * inset
        return p

    def vector(self, side: Any) -> np.ndarray:
        if isinstance(side, str):
            sx, sy = SIDES[side]
            return ink.unit((sx, sy))
        return ink.unit(side)

    def toward(self, p, gap: float = 0.0) -> np.ndarray:
        d = np.asarray(p, float) - self.center
        u = ink.unit(d)
        if self.shape == "circle":
            return self.center + u * (self.r + gap)
        tx = (self.w / 2) / abs(u[0]) if abs(u[0]) > 1e-12 else np.inf
        ty = (self.h / 2) / abs(u[1]) if abs(u[1]) > 1e-12 else np.inf
        return self.center + u * (min(tx, ty) + gap)

    def bounds(self) -> tuple[float, float, float, float]:
        if self.shape == "circle":
            return self.x - self.r, self.x + self.r, self.y - self.r, self.y + self.r
        return self.x - self.w / 2, self.x + self.w / 2, self.y - self.h / 2, self.y + self.h / 2


class Scene:
    def __init__(self, ax, unit: float | None = None, theme: Any = None, pad: float = 4.0, resize: bool = False) -> None:
        self.ax = ax
        self.unit_pt = unit
        self.theme = theme
        self.pad = pad
        self.resize = resize
        self.nodes: list[Node] = []
        ax._ink_scene = self
        ink.set_theme(ax, theme)
        ax.set_aspect("equal", adjustable="datalim")
        ax.axis("off")

    @classmethod
    def canvas(cls, unit: float = 36.0, theme: Any = None, pad: float = 4.0, dpi: float = 100.0,
               transparent: bool = False) -> "Scene":
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure
        figure = Figure(figsize=(4, 3), dpi=dpi)
        FigureCanvasAgg(figure)
        ax = figure.add_axes((0.0, 0.0, 1.0, 1.0))
        if transparent:
            figure.patch.set_alpha(0.0)
        return cls(ax, unit, theme, pad, resize=True)

    @property
    def figure(self) -> Any:
        return self.ax.figure

    def color(self, token: Any) -> Any:
        return ink.paint(self.ax, token)

    def stage(self, name: str, active: bool = True) -> Hue:
        return stage(name, self.theme, active)

    def box(self, center, w: float, h: float, key: str | None = None, **kw: Any) -> Node:
        node = Node(float(center[0]), float(center[1]), w, h, shape="box", name=key)
        node.artists = ink.box(self.ax, center, w, h, **kw)
        self.nodes.append(node)
        return node

    def blob(self, center, r: float, key: str | None = None, **kw: Any) -> Node:
        node = Node(float(center[0]), float(center[1]), r=r, shape="circle", name=key)
        node.artists = ink.blob(self.ax, center, r, **kw)
        self.nodes.append(node)
        return node

    def node(self, center, w: float = 0.0, h: float = 0.0, r: float = 0.0, key: str | None = None) -> Node:
        shape = "circle" if r and not (w or h) else "box"
        node = Node(float(center[0]), float(center[1]), w, h, r, shape, name=key)
        x0, x1, y0, y1 = node.bounds()
        self.ax.update_datalim([(x0, y0), (x1, y1)])
        self.nodes.append(node)
        return node

    def include(self, *pts) -> None:
        self.ax.update_datalim(np.atleast_2d(np.asarray(pts, float)))

    def renderer(self) -> Any:
        return self.figure._get_renderer()

    def content(self) -> Bbox:
        r = self.renderer()
        ax = self.ax
        skip = {id(ax.patch), id(ax.title), id(ax._left_title), id(ax._right_title)}
        boxes = []
        for a in ax.get_children():
            if id(a) in skip or isinstance(a, (Axis, Spine)) or not a.get_visible() or not a.get_in_layout():
                continue
            if hasattr(a, "get_text") and not a.get_text():
                continue
            try:
                bb = a.get_window_extent(r)
            except Exception:
                continue
            if bb is None or not np.all(np.isfinite(bb.extents)) or (bb.width == 0 and bb.height == 0 and bb.x0 == 0):
                continue
            boxes.append(bb)
        for child in ax.child_axes:
            boxes.append(child.get_window_extent(r))
        if not boxes:
            return ax.bbox
        return Bbox.union(boxes)

    def data_bounds(self) -> tuple[float, float, float, float]:
        lim = self.ax.dataLim
        if not np.all(np.isfinite(lim.extents)) or lim.width < 0 or lim.height < 0:
            return 0.0, 1.0, 0.0, 1.0
        x0, y0, x1, y1 = lim.extents
        if x1 - x0 <= 0:
            x0, x1 = x0 - 0.5, x1 + 0.5
        if y1 - y0 <= 0:
            y0, y1 = y0 - 0.5, y1 + 0.5
        return x0, x1, y0, y1

    def measured(self) -> tuple[float, float, float, float]:
        bb = self.content()
        inv = self.ax.transData.inverted()
        (x0, y0), (x1, y1) = inv.transform([(bb.x0, bb.y0), (bb.x1, bb.y1)])
        return min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)

    def fit(self, pad: float | None = None, iters: int = 3) -> "Scene":
        pad = self.pad if pad is None else pad
        ax = self.ax
        x0, x1, y0, y1 = self.data_bounds()
        if self.resize:
            u = self.unit_pt or 36.0
            ax.set_aspect("auto")
            for _ in range(max(iters, 2)):
                p = pad / u
                ax.set_xlim(x0 - p, x1 + p)
                ax.set_ylim(y0 - p, y1 + p)
                self.figure.set_size_inches((x1 - x0 + 2 * p) * u / 72.0, (y1 - y0 + 2 * p) * u / 72.0)
                x0, x1, y0, y1 = self.measured()
            p = pad / u
            ax.set_xlim(x0 - p, x1 + p)
            ax.set_ylim(y0 - p, y1 + p)
            self.figure.set_size_inches((x1 - x0 + 2 * p) * u / 72.0, (y1 - y0 + 2 * p) * u / 72.0)
            return self
        if self.unit_pt:
            ax.set_aspect("equal", adjustable="datalim")
            for _ in range(max(iters, 2)):
                self.frame_unit(x0, x1, y0, y1)
                x0, x1, y0, y1 = self.measured()
            self.frame_unit(x0, x1, y0, y1)
            return self
        ax.set_aspect("equal", adjustable="datalim")
        for _ in range(max(iters, 3)):
            ax.set_xlim(x0, x1)
            ax.set_ylim(y0, y1)
            ax.apply_aspect()
            k = self.unit_now()
            p = pad / k
            ax.set_xlim(x0 - p, x1 + p)
            ax.set_ylim(y0 - p, y1 + p)
            ax.apply_aspect()
            x0, x1, y0, y1 = self.measured()
        k = self.unit_now()
        ax.set_xlim(x0 - pad / k, x1 + pad / k)
        ax.set_ylim(y0 - pad / k, y1 + pad / k)
        return self

    def frame_unit(self, x0: float, x1: float, y0: float, y1: float) -> None:
        pos = self.ax.get_position()
        wpt = pos.width * self.figure.get_figwidth() * 72.0
        hpt = pos.height * self.figure.get_figheight() * 72.0
        cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
        hw, hh = wpt / self.unit_pt / 2, hpt / self.unit_pt / 2
        self.ax.set_xlim(cx - hw, cx + hw)
        self.ax.set_ylim(cy - hh, cy + hh)

    def overflow(self) -> bool:
        x0, x1, y0, y1 = self.measured()
        a, b = self.ax.get_xlim()
        c, d = self.ax.get_ylim()
        return x0 < a or x1 > b or y0 < c or y1 > d

    def unit_now(self) -> float:
        ax = self.ax
        p = ax.transData.transform([(0.0, 0.0), (1.0, 0.0)])
        return float(abs(p[1, 0] - p[0, 0])) / (self.figure.dpi / 72.0)

    def size_pt(self) -> tuple[float, float]:
        w, h = self.figure.get_size_inches()
        return float(w * 72.0), float(h * 72.0)


__all__ = ["Hue", "Node", "Scene", "stage", "GRAY_INK", "GRAY_TINT"]
