from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable

import matplotlib.pyplot as plt

PAD = 0.04
COL_GAP = 8.0
ROW_GAP = 8.0
MIN_AXIS = 0.25


def infer(n: int) -> tuple[int, int]:
    if n <= 3:
        return 1, max(n, 1)
    if n == 4:
        return 2, 2
    if n <= 6:
        return 2, 3
    cols = math.ceil(math.sqrt(n))
    return math.ceil(n / cols), cols


def default_height(width: float, rows: int, cols: int) -> float:
    return width * 0.62 * rows / max(cols, 1) ** 0.35


def aspect(rows: int, cols: int) -> float:
    a = 0.62 * max(cols, 1) ** 0.3
    if rows > cols:
        a *= (cols / rows) ** 0.9
    return a


@dataclass
class Layout:
    plan: Any
    theme: Any
    rows: int
    cols: int
    width: float
    height: float | None
    fixed: bool
    aspect: float
    cells: list[tuple[int, int, int, int]]
    wr: list[float]
    hr: list[float]
    figure: Any = None
    axes: list = field(default_factory=list)
    margins: dict[str, float] = field(default_factory=lambda: {"l": 0.6, "r": 0.1, "b": 0.5, "t": 0.3})
    colgaps: list[float] = field(default_factory=list)
    rowgaps: list[float] = field(default_factory=list)
    hooks: list[Callable[["Layout"], None]] = field(default_factory=list)
    floating: dict[int, list] = field(default_factory=dict)
    bands: list = field(default_factory=list)
    loose: list = field(default_factory=list)
    core: list = field(default_factory=list)
    full: list = field(default_factory=list)
    shared: dict[int, set] = field(default_factory=dict)
    stack: bool = False
    reserved: dict[int, list[str]] = field(default_factory=dict)
    sharex: dict[int, int] = field(default_factory=dict)
    sharey: dict[int, int] = field(default_factory=dict)
    marks: dict[int, tuple] = field(default_factory=dict)

    @property
    def dpi(self) -> float:
        return self.figure.dpi

    def float_on(self, index: int, artist: Any) -> Any:
        self.floating.setdefault(index, []).append(artist)
        return artist

    def edge(self, i: int) -> tuple[bool, bool, bool, bool]:
        r0, r1, c0, c1 = self.cells[i]
        return r0 == 0, r1 == self.rows, c0 == 0, c1 == self.cols

    def compute(self) -> tuple[float, list[tuple[float, float, float, float]]]:
        m = self.margins
        w = self.width
        aw = max(w - m["l"] - m["r"] - sum(self.colgaps), MIN_AXIS * self.cols)
        cw = [aw * r / sum(self.wr) for r in self.wr]
        if self.height is not None:
            h = self.height
            ah = max(h - m["t"] - m["b"] - sum(self.rowgaps), MIN_AXIS * self.rows)
            rh = [ah * r / sum(self.hr) for r in self.hr]
        else:
            base = self.aspect * aw / self.cols
            mean = sum(self.hr) / len(self.hr)
            rh = [base * r / mean for r in self.hr]
            h = m["b"] + m["t"] + sum(rh) + sum(self.rowgaps)
        xs = []
        x = m["l"]
        for c in range(self.cols):
            xs.append(x)
            x += cw[c] + (self.colgaps[c] if c < self.cols - 1 else 0.0)
        ys = []
        y = h - m["t"]
        for r in range(self.rows):
            ys.append(y)
            y -= rh[r] + (self.rowgaps[r] if r < self.rows - 1 else 0.0)
        boxes = []
        for r0, r1, c0, c1 in self.cells:
            x0 = xs[c0]
            x1 = xs[c1 - 1] + cw[c1 - 1]
            top = ys[r0]
            bottom = ys[r1 - 1] - rh[r1 - 1]
            boxes.append((x0, bottom, x1 - x0, top - bottom))
        return h, boxes

    def apply(self) -> float:
        h, boxes = self.compute()
        figure = self.figure
        figure.set_size_inches(self.width, h, forward=False)
        for ax, (x0, y0, bw, bh) in zip(self.axes, boxes):
            ax.set_position([x0 / self.width, y0 / h, bw / self.width, bh / h])
        for hook in self.hooks:
            hook(self)
        return h


def create(plan, theme) -> Layout:
    rows, cols = plan.grid
    rows = max(rows, max((p.row + p.rowspan for p in plan.panels), default=1))
    cols = max(cols, max((p.col + p.colspan for p in plan.panels), default=1))
    canvas = theme.venue.canvas
    own = explicit_width(plan)
    if own:
        canvas = None
    width = canvas[0] if canvas else (own or theme.width(plan.size))
    height = canvas[1] if canvas else plan.height
    cells = [(p.row, p.row + p.rowspan, p.col, p.col + p.colspan) for p in plan.panels]
    wr = list(plan.width_ratios) if plan.width_ratios and len(plan.width_ratios) == cols else [1.0] * cols
    hr = list(plan.height_ratios) if plan.height_ratios and len(plan.height_ratios) == rows else [1.0] * rows
    a = aspect(rows, cols)
    asked = [n.aspect for n in needs_of(plan) if n is not None and n.aspect]
    if asked:
        a = max(asked)
    raw = plan.options.get("aspect") if isinstance(plan.options, dict) else None
    if raw:
        try:
            a = float(str(raw).strip())
        except ValueError:
            pass
    pt = 1.0 / 72.0
    return Layout(plan, theme, rows, cols, width, height, bool(canvas), a, cells, wr, hr,
                  colgaps=[COL_GAP * pt * 4] * (cols - 1), rowgaps=[ROW_GAP * pt * 4] * (rows - 1))


def explicit_width(plan) -> float | None:
    from ..style.venues import length
    opts = plan.options if isinstance(plan.options, dict) else {}
    for key in ("width", "size"):
        raw = opts.get(key)
        if raw is None:
            continue
        try:
            w = length(str(raw).split("#")[0])
        except ValueError:
            continue
        if w > 0:
            return w
    return None


def needs_of(plan) -> list:
    from ..kinds.base import lookup
    out = []
    for p in plan.panels:
        kind, _ = lookup(p.kind)
        try:
            out.append(kind.needs(p) if kind is not None else None)
        except Exception:
            out.append(None)
    return out


def build(plan, theme):
    from . import engine
    return engine.build(plan, theme)
