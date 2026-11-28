from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np
from matplotlib.transforms import Bbox

from . import ink
from .glyphs import Extent, draw


class Pin:
    def __init__(self, parent, at, coords: Any, bounds_pt: tuple[float, float, float, float]) -> None:
        self.parent = parent
        self.at = np.asarray(at, float)
        self.coords = coords
        self.bounds_pt = bounds_pt

    def display(self) -> Bbox:
        figure = self.parent.figure
        s = figure.dpi * ink.PT
        p = ink.frame(self.parent, self.coords).transform(np.atleast_2d(self.at))[0]
        x0, y0, w, h = self.bounds_pt
        return Bbox.from_bounds(p[0] + x0 * s, p[1] + y0 * s, w * s, h * s)

    def __call__(self, axes, renderer) -> Bbox:
        return self.display().transformed(self.parent.figure.transSubfigure.inverted())


@dataclass
class Placed:
    ax: Any
    parent: Any
    extent: Extent
    pin: Pin
    width_pt: float
    height_pt: float

    @property
    def offset_pt(self) -> tuple[float, float, float, float]:
        return self.pin.bounds_pt

    def bbox(self) -> Bbox:
        return self.pin.display().transformed(self.parent.transAxes.inverted())

    def left(self) -> float:
        return self.bbox().x0

    def right(self) -> float:
        return self.bbox().x1

    def side(self, side: str, gap: float = 2.0) -> tuple[float, float, str, str]:
        x0, y0, w, h = self.pin.bounds_pt
        if side == "left":
            return x0 - gap, 0.0, "right", "center"
        if side == "right":
            return x0 + w + gap, 0.0, "left", "center"
        if side == "top":
            return x0 + w / 2, y0 + h + gap, "center", "bottom"
        if side == "bottom":
            return x0 + w / 2, y0 - gap, "center", "top"
        raise ValueError(f"unknown side {side!r}")

    def label(self, side: str, text: str, color: Any = "ink", size: float = 7.5, gap: float = 2.0, **kw: Any) -> list:
        dx, dy, ha, va = self.side(side, gap)
        kw.setdefault("ha", ha)
        kw.setdefault("va", va)
        return ink.label(self.parent, tuple(self.pin.at), text, color, size, dx=dx, dy=dy, coords=self.pin.coords, **kw)

    def artists(self) -> list:
        return [self.ax]


def place_on(ax, glyph: str, at, width_pt: float, coords: Any = "data", theme: Any = None, anchor: Any = "center",
             z: float = 5, scale_pt: float | None = None, **params: Any) -> Placed:
    theme = theme if theme is not None else ink.theme_of(ax)
    if theme is not None and ink.theme_of(ax) is None:
        ink.set_theme(ax, theme)
    inset = ax.inset_axes([0.0, 0.0, 1.0, 1.0])
    inset.set_zorder(z)
    inset.axis("off")
    inset.patch.set_visible(False)
    inset.set_xticks([])
    inset.set_yticks([])
    ext = draw(glyph, inset, theme, width_pt, **params)
    if scale_pt is not None:
        width_pt = ext.width * scale_pt
    height_pt = width_pt * ext.aspect
    ax_, ay_ = ext.anchor(anchor)
    x0 = -(ax_ - ext.x0) / ext.width * width_pt
    y0 = -(ay_ - ext.y0) / ext.height * height_pt
    pin = Pin(ax, at, coords, (x0, y0, width_pt, height_pt))
    inset.set_axes_locator(pin)
    inset.set_aspect("auto")
    inset.set_xlim(ext.x0, ext.x1)
    inset.set_ylim(ext.y0, ext.y1)
    inset.set_autoscale_on(False)
    return Placed(inset, ax, ext, pin, width_pt, height_pt)


def place(ctx, glyph: str, at, width_pt: float, coords: str = "data", **params: Any) -> Placed:
    layer = params.pop("layer", None)
    raw = params.pop("raw", None)
    params.pop("width", None)
    spec = parse_field(raw) if raw else None
    ensure(ctx, glyph)
    if spec is not None:
        params = dict(spec.params, **params)
        if spec.anchor is not None:
            params.setdefault("anchor", spec.anchor)
    scale = params.pop("scale", None)
    if spec is not None and spec.scale is not None:
        scale = spec.scale
    if scale is not None:
        params["scale_pt"] = float(scale)
    placed = place_on(ctx.ax, glyph, at, width_pt, coords, ctx.theme, **params)
    ctx.add([placed.ax], layer)
    if spec is not None:
        ctx.add(decorate(ctx, placed, spec), layer)
    return placed


@dataclass
class GlyphField:
    name: str
    at: tuple[float, float]
    width: float | None = None
    scale: float | None = None
    anchor: str | None = None
    labels: dict[str, str] = field(default_factory=dict)
    leader: tuple[float, float] | None = None
    params: dict[str, Any] = field(default_factory=dict)


SIDES = ("left", "right", "above", "below", "top", "bottom")


def length_pt(s: str) -> float:
    s = str(s).strip()
    for unit, k in (("in", 72.0), ("pt", 1.0), ("bp", 1.0), ("cm", 72.0 / 2.54), ("mm", 72.0 / 25.4)):
        if s.endswith(unit):
            return float(s[:-len(unit)]) * k
    return float(s)


def param_value(v: str) -> Any:
    from ..spec import values as V
    v = str(v).strip()
    if v.startswith("[") and v.endswith("]"):
        return [param_value(x) for x in v[1:-1].split(",") if x.strip()]
    if v.startswith('"'):
        return V.unquote(v)
    low = v.lower()
    if low in ("true", "yes", "on"):
        return True
    if low in ("false", "no", "off"):
        return False
    if low == "none":
        return None
    try:
        return int(v)
    except ValueError:
        pass
    try:
        return float(v)
    except ValueError:
        return v


def parse_field(raw: str) -> GlyphField:
    from ..spec import values as V
    toks = [t for t in V.tokens(str(raw)) if t != ","]
    if len(toks) < 4 or toks[1] != "at":
        raise ValueError(f"glyph: expected '<name> at <x>, <y> ...', got {raw!r}")
    g = GlyphField(toks[0], (float(toks[2]), float(toks[3])))
    i = 4
    while i < len(toks):
        t = toks[i]
        if t == "width":
            g.width = length_pt(toks[i + 1])
            i += 2
        elif t == "scale":
            g.scale = length_pt(toks[i + 1])
            i += 2
        elif t == "anchor":
            g.anchor = toks[i + 1]
            i += 2
        elif t == "leader":
            g.leader = (float(toks[i + 1]), float(toks[i + 2]))
            i += 3
        elif t == "label":
            i += 1
            if i < len(toks) and toks[i].startswith('"'):
                g.labels["below"] = V.unquote(toks[i])
                i += 1
            while i + 1 < len(toks) and toks[i] in SIDES and toks[i + 1].startswith('"'):
                g.labels[toks[i]] = V.unquote(toks[i + 1])
                i += 2
        elif i + 2 < len(toks) and toks[i + 1] == "=":
            k = t
            i += 2
            if toks[i].startswith("["):
                parts = []
                while i < len(toks):
                    parts.append(toks[i])
                    i += 1
                    if parts[-1].endswith("]"):
                        break
                g.params[k] = param_value(" , ".join(parts))
            else:
                g.params[k] = param_value(toks[i])
                i += 1
        elif "=" in t and not t.startswith('"'):
            k, _, v = t.partition("=")
            g.params[k] = param_value(v)
            i += 1
        else:
            i += 1
    return g


LABEL = {"below": ("glyph", 7.5), "above": ("#7A7A7A", 6.5), "left": ("glyph", 7.5), "right": ("#4A4A4A", 7.0)}
LEADER_GAP = 7.0
SIDE_OF = {"above": "top", "below": "bottom", "top": "top", "bottom": "bottom", "left": "left", "right": "right"}


def decorate(ctx, placed: Placed, spec: GlyphField) -> list:
    out: list = []
    color = placed.extent.meta.get("color", "ink") if hasattr(placed.extent, "meta") else "ink"
    for side, text in spec.labels.items():
        c, size = LABEL.get(side, ("ink", 7.5))
        c = color if c == "glyph" else c
        gap = 1.5 if side in ("left", "right") else 2.0
        if side == "below" and spec.leader is not None:
            gap = LEADER_GAP
        out += placed.label(SIDE_OF[side], text, c, size, gap=gap)
    if spec.leader is not None and "below" in spec.labels:
        out += leader(ctx, placed, spec.leader, color)
    return out


def leader(ctx, placed: Placed, target, color: Any) -> list:
    ax = ctx.ax
    x0, y0, w, h = placed.pin.bounds_pt
    size = 7.5
    tip_pt = (x0 + w / 2, y0 - LEADER_GAP - size * 1.15)

    def build(s: float):
        p = ink.frame(ax, placed.pin.coords).transform(np.atleast_2d(placed.pin.at))[0]
        a = p + np.array(tip_pt) * s
        b = ax.transData.transform(np.atleast_2d(np.asarray(target, float)))[0]
        u = ink.unit(b - a)
        return ink.open_path(np.vstack([a + u * 1.0 * s, b - u * 1.0 * s]))
    return [ink.stroke(ax, build, color, 0.7, z=4)]


GLYPH_DIRS: dict[str, bool] = {}


def ensure(ctx, glyph: str) -> None:
    from .glyphs import GLYPHS, load
    if glyph in GLYPHS:
        return
    load()
    if glyph in GLYPHS:
        return
    try:
        from .custom import project_glyphs
        project_glyphs(ctx)
    except Exception as exc:
        ctx.warn(f"project glyphs: {type(exc).__name__}: {exc}")
