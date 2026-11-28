from __future__ import annotations

import importlib
from dataclasses import dataclass, field
from typing import Any, Callable

from ...style.scope import Layered


@dataclass
class Extent:
    x0: float
    x1: float
    y0: float
    y1: float
    anchors: dict[str, tuple[float, float]] = field(default_factory=dict)
    meta: dict[str, Any] = field(default_factory=dict)

    @property
    def width(self) -> float:
        return self.x1 - self.x0

    @property
    def height(self) -> float:
        return self.y1 - self.y0

    @property
    def aspect(self) -> float:
        return self.height / self.width

    def anchor(self, name: Any = "center") -> tuple[float, float]:
        if not isinstance(name, str):
            return float(name[0]), float(name[1])
        if name in self.anchors:
            return self.anchors[name]
        fx = {"left": 0.0, "right": 1.0}.get(name.split("-")[-1], 0.5)
        fy = {"top": 1.0, "bottom": 0.0}.get(name.split("-")[0], 0.5)
        return self.x0 + fx * self.width, self.y0 + fy * self.height


@dataclass
class GlyphContext:
    ax: Any
    theme: Any
    width_pt: float
    params: dict[str, Any] = field(default_factory=dict)


GLYPHS: Layered = Layered("glyphs")
BUILTIN = ("dinuclear", "potential", "particle", "nucleus")


def glyph(name: str):
    def deco(fn):
        GLYPHS[name] = fn
        return fn
    return deco


def load() -> None:
    for mod in BUILTIN:
        importlib.import_module(f"{__name__}.{mod}")


def lookup(name: str) -> Callable[..., Extent]:
    if name not in GLYPHS:
        load()
    if name not in GLYPHS:
        raise KeyError(f"unknown glyph {name!r}; known: {', '.join(sorted(GLYPHS))}")
    return GLYPHS[name]


def draw(name: str, ax, theme: Any = None, width_pt: float = 72.0, **params: Any) -> Extent:
    from .. import ink
    ink.set_theme(ax, theme if theme is not None else ink.theme_of(ax))
    return lookup(name)(GlyphContext(ax, theme, width_pt, params), **params)


def draw_glyph(ax, name: str, at, width_pt: float, coords: str = "data", theme: Any = None, **params: Any) -> Any:
    from ..place import place_on
    return place_on(ax, name, at, width_pt, coords, theme, **params)


__all__ = ["Extent", "GlyphContext", "GLYPHS", "glyph", "load", "lookup", "draw", "draw_glyph"]
