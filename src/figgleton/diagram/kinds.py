from __future__ import annotations

import importlib
import re
from typing import Any

import numpy as np

from ..spec import values as V
from ..style.venues import length

INCH = 72.0
PAD_PT = 2.88
LOADED = False
MODULES = ("chain", "flow", "geometry", "custom")


def load() -> None:
    global LOADED
    if LOADED:
        return
    LOADED = True
    from ..kinds.base import register
    for name in MODULES:
        mod = importlib.import_module(f"{__package__}.{name}")
        register(mod.KIND)


def layout_of(ax) -> Any:
    return getattr(ax.figure, "figgleton", None)


def unquote(w: str) -> str:
    return V.unquote(w) if w.startswith('"') else w


def quoted(w: Any) -> bool:
    return isinstance(w, str) and len(w) >= 2 and w.startswith('"') and w.endswith('"')


def pt(raw: Any, default_unit: str = "pt") -> float:
    s = str(raw).strip()
    m = re.fullmatch(r"(-?[0-9.]+)\s*(in|cm|mm|pt|bp)?", s)
    if not m:
        raise ValueError(f"bad length {raw!r}")
    v = float(m.group(1))
    unit = m.group(2) or default_unit
    sign = -1.0 if v < 0 else 1.0
    return sign * length(f"{abs(v)}{'bp' if unit == 'pt' else unit}") * INCH


def lengths(raw: str) -> tuple[float, float]:
    a, b = re.split("\\s*[x\u00d7]\\s*", raw.strip(), maxsplit=1)
    return pt(a, "in") / INCH, pt(b, "in") / INCH


def numbers(raw: Any) -> list[float]:
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        return [float(x) for x in raw]
    return [float(x) for x in V.split_top(str(raw), ",") if x.strip()]


def words(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        return [str(x) for x in raw]
    return [w for w in V.tokens(str(raw)) if w != ","]


def content_bounds(ax) -> tuple[float, float, float, float]:
    from matplotlib.axis import Axis
    from matplotlib.spines import Spine
    from matplotlib.transforms import Bbox
    figure = ax.figure
    r = figure._get_renderer()
    skip = {id(ax.patch), id(ax.title), id(ax._left_title), id(ax._right_title)}
    boxes = []
    for a in ax.get_children():
        if id(a) in skip or isinstance(a, (Axis, Spine)) or not a.get_visible():
            continue
        if hasattr(a, "get_text") and not a.get_text():
            continue
        try:
            loc = a.get_axes_locator() if hasattr(a, "get_axes_locator") else None
            bb = loc.display() if hasattr(loc, "display") else a.get_window_extent(r)
        except Exception:
            continue
        if bb is None or not np.all(np.isfinite(bb.extents)) or (bb.width == 0 and bb.height == 0):
            continue
        boxes.append(bb)
    lim = ax.dataLim
    if np.all(np.isfinite(lim.extents)) and lim.width >= 0 and lim.height >= 0:
        boxes.append(Bbox(ax.transData.transform(lim.get_points())))
    if not boxes:
        return 0.0, 1.0, 0.0, 1.0
    bb = Bbox.union(boxes)
    inv = ax.transData.inverted()
    (x0, y0), (x1, y1) = inv.transform([(bb.x0, bb.y0), (bb.x1, bb.y1)])
    return min(x0, x1), max(x0, x1), min(y0, y1), max(y0, y1)


class Natural:
    def __init__(self, ax, unit_pt: float, pad_pt: float = PAD_PT, fixed: tuple | None = None,
                 canvas: tuple[float, float] | None = None) -> None:
        self.ax = ax
        self.canvas = canvas
        self.unit = unit_pt
        self.pad = pad_pt / INCH
        self.bounds = fixed
        self.fixed = fixed is not None

    def limits(self, *_: Any) -> None:
        ax = self.ax
        x0, x1, y0, y1 = self.bounds
        w, h = ax.figure.get_size_inches()
        pos = ax.get_position()
        hw = pos.width * w * INCH / self.unit / 2
        hh = pos.height * h * INCH / self.unit / 2
        cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
        ax.set_xlim(cx - hw, cx + hw)
        ax.set_ylim(cy - hh, cy + hh)

    def fit_canvas(self) -> None:
        if self.canvas is None:
            return
        x0, x1, y0, y1 = self.bounds
        w, h = self.canvas
        hw = max((w - 2 * self.pad) * INCH / self.unit, x1 - x0) / 2
        hh = max((h - 2 * self.pad) * INCH / self.unit, y1 - y0) / 2
        cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
        self.bounds = (cx - hw, cx + hw, cy - hh, cy + hh)

    def size(self) -> tuple[float, float]:
        x0, x1, y0, y1 = self.bounds
        return (x1 - x0) * self.unit / INCH + 2 * self.pad, (y1 - y0) * self.unit / INCH + 2 * self.pad

    def apply(self) -> None:
        ax = self.ax
        w, h = self.size()
        L = layout_of(ax)
        if L is not None:
            L.width, L.height = w, h
            L.margins = {"l": self.pad, "r": self.pad, "b": self.pad, "t": self.pad}
            L.colgaps = [0.0] * len(L.colgaps)
            L.rowgaps = [0.0] * len(L.rowgaps)
            L.apply()
        else:
            ax.figure.set_size_inches(w, h)
            ax.set_position([self.pad / w, self.pad / h, 1 - 2 * self.pad / w, 1 - 2 * self.pad / h])
        self.limits()

    def run(self, iters: int = 3) -> "Natural":
        ax = self.ax
        ax.set_aspect("auto")
        ax.set_axis_off()
        ax.set_autoscale_on(False)
        if self.bounds is None:
            lim = ax.dataLim
            ok = np.all(np.isfinite(lim.extents)) and lim.width >= 0
            self.bounds = (lim.x0, lim.x1, lim.y0, lim.y1) if ok else (0.0, 1.0, 0.0, 1.0)
        for _ in range(iters):
            self.apply()
            if self.fixed:
                break
            self.bounds = content_bounds(ax)
            self.fit_canvas()
        self.apply()
        L = layout_of(ax)
        if L is not None:
            L.hooks.append(self.limits)
        return self


def natural(ctx, unit_pt: float, pad_pt: float = PAD_PT, fixed: tuple | None = None,
            canvas_in: tuple[float, float] | None = None) -> Natural:
    return Natural(ctx.ax, unit_pt, pad_pt, fixed, canvas_in).run()


def canvas(ctx, raw: str | None) -> None:
    if not raw:
        return
    w, h = lengths(str(raw))
    L = layout_of(ctx.ax)
    if L is not None:
        L.width, L.height = w, h
    else:
        ctx.ax.figure.set_size_inches(w, h)


__all__ = ["load", "natural", "canvas", "Natural", "unquote", "quoted", "pt", "lengths", "numbers", "words",
           "content_bounds", "layout_of"]
