from __future__ import annotations

from matplotlib.transforms import ScaledTranslation

GAP = 3.0
FLAG = "_figgleton_below"


def mark(artist) -> None:
    setattr(artist, FLAG, True)


def ours(ax) -> list:
    return [a for a in list(ax.texts) + list(ax.artists) if getattr(a, FLAG, False)]


def depth(L, i, renderer) -> float:
    from .size import tight
    row = L.cells[i][1]
    hidden = []
    for j, ax in enumerate(L.axes):
        if L.cells[j][1] == row:
            for a in ours(ax):
                if a.get_visible():
                    a.set_visible(False)
                    hidden.append(a)
    try:
        d = 0.0
        for j, ax in enumerate(L.axes):
            if L.cells[j][1] != row or not ax.get_visible():
                continue
            tb = tight(ax, renderer)
            d = max(d, ax.bbox.y0 - tb.y0)
        for a in L.figure.texts:
            try:
                bb = a.get_window_extent(renderer)
            except Exception:
                continue
            ax = L.axes[i]
            if a.get_visible() and a.get_text() and bb.y1 <= ax.bbox.y0 and bb.x1 > ax.bbox.x0 and bb.x0 < ax.bbox.x1:
                d = max(d, ax.bbox.y0 - bb.y0)
    finally:
        for a in hidden:
            a.set_visible(True)
    return d * 72.0 / L.figure.dpi


def used(L, i, renderer) -> float:
    ax = L.axes[i]
    lo = None
    for a in ours(ax):
        try:
            bb = a.get_window_extent(renderer)
        except Exception:
            continue
        lo = bb.y0 if lo is None else min(lo, bb.y0)
    if lo is None:
        return 0.0
    return max(ax.bbox.y0 - lo, 0.0) * 72.0 / L.figure.dpi


def drop(L, i, renderer) -> float:
    base = depth(L, i, renderer)
    taken = used(L, i, renderer)
    return max(base, taken) + GAP


def transform(ax, x, dy_points):
    return ax.transAxes + ScaledTranslation(0.0, -dy_points / 72.0, ax.figure.dpi_scale_trans)
