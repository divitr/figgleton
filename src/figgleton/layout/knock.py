from __future__ import annotations

import numpy as np
from matplotlib.lines import Line2D
from matplotlib.ticker import Formatter

GAP_PT = 1.5
SOLID = ("-", "solid", "None", "none", "", " ")


def guide(line) -> bool:
    if not isinstance(line, Line2D) or not line.get_visible():
        return False
    if line.get_linestyle() in SOLID:
        return False
    if line.get_marker() not in (None, "None", "none", "", " "):
        return False
    return len(line.get_xydata()) == 2


def gaps(d, boxes, horizontal, pad):
    lo, hi = (0, 1) if horizontal else (1, 0)
    a, b = sorted((d[0][lo], d[1][lo]))
    level = d[0][hi]
    cuts = []
    for bb in boxes:
        span = (bb.x0, bb.x1) if horizontal else (bb.y0, bb.y1)
        across = (bb.y0, bb.y1) if horizontal else (bb.x0, bb.x1)
        if not (across[0] - pad <= level <= across[1] + pad):
            continue
        s0, s1 = span[0] - pad, span[1] + pad
        if s1 <= a or s0 >= b:
            continue
        cuts.append((max(s0, a), min(s1, b)))
    if not cuts:
        return None
    cuts.sort()
    merged = [list(cuts[0])]
    for c0, c1 in cuts[1:]:
        if c0 <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], c1)
        else:
            merged.append([c0, c1])
    pieces = []
    start = a
    for c0, c1 in merged:
        if c0 > start:
            pieces.append((start, c0))
        start = max(start, c1)
    if start < b:
        pieces.append((start, b))
    out = []
    for p0, p1 in pieces:
        for v in (p0, p1):
            out.append((v, level) if horizontal else (level, v))
        out.append((np.nan, np.nan))
    return np.array(out[:-1]) if out else np.zeros((0, 2))


def place(fctx, L) -> None:
    figure = fctx.figure
    renderer = figure.canvas.get_renderer()
    pad = GAP_PT * figure.dpi / 72.0
    for ax in L.axes:
        texts = [t for t in ax.texts if t.get_visible() and t.get_text().strip()]
        if not texts:
            continue
        boxes = []
        for t in texts:
            try:
                boxes.append(t.get_window_extent(renderer))
            except Exception:
                continue
        for line in list(ax.lines):
            if not guide(line):
                continue
            tr = line.get_transform()
            try:
                d = tr.transform(np.asarray(line.get_xydata(), float))
            except Exception:
                continue
            if not np.all(np.isfinite(d)):
                continue
            if abs(d[0][1] - d[1][1]) < 0.5:
                horizontal = True
            elif abs(d[0][0] - d[1][0]) < 0.5:
                horizontal = False
            else:
                continue
            new = gaps(d, boxes, horizontal, pad)
            if new is None:
                continue
            if len(new) == 0:
                line.set_visible(False)
                continue
            inv = tr.inverted()
            good = np.all(np.isfinite(new), axis=1)
            data = np.full_like(new, np.nan)
            data[good] = inv.transform(new[good])
            line.set_data(data[:, 0], data[:, 1])


THIN_GAP = 2.0


def thin(L) -> None:
    figure = L.figure
    figure.draw_without_rendering()
    renderer = figure.canvas.get_renderer()
    pad = THIN_GAP * figure.dpi / 72.0
    for ax in L.axes:
        if not ax.get_visible() or not ax.axison:
            continue
        for axis in (ax.xaxis, ax.yaxis):
            major = [t.label1 for t in axis.get_major_ticks() if t.label1.get_visible() and t.label1.get_text()]
            minor = [t.label1 for t in axis.get_minor_ticks() if t.label1.get_visible() and t.label1.get_text()]
            if not minor:
                continue
            kept = []
            for lab in major:
                try:
                    kept.append(lab.get_window_extent(renderer))
                except Exception:
                    continue
            hide = []
            for lab in sorted(minor, key=lambda t: t.get_position()[0 if axis is ax.xaxis else 1]):
                try:
                    bb = lab.get_window_extent(renderer)
                except Exception:
                    continue
                if any(bb.x0 < k.x1 + pad and k.x0 < bb.x1 + pad and bb.y0 < k.y1 + pad and k.y0 < bb.y1 + pad
                       for k in kept):
                    hide.append(lab.get_position())
                else:
                    kept.append(bb)
            if hide:
                where = {round(p[0 if axis is ax.xaxis else 1], 12) for p in hide}
                fmt = axis.get_minor_formatter()
                axis.set_minor_formatter(Hidden(fmt, where))


class Hidden(Formatter):
    def __init__(self, inner, where):
        self.inner = inner
        self.where = where

    def set_axis(self, axis):
        super().set_axis(axis)
        self.inner.set_axis(axis)

    def set_locs(self, locs):
        self.inner.set_locs(locs)

    def __call__(self, x, pos=None):
        return "" if round(x, 12) in self.where else self.inner(x, pos)
