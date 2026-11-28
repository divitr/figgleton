from __future__ import annotations

import numpy as np
from matplotlib.collections import Collection
from matplotlib.lines import Line2D
from matplotlib.text import Text
from matplotlib.transforms import ScaledTranslation

ORDER = ("upper left", "upper right", "lower right", "lower left")
INSET_X = 5.0
INSET_Y = 4.0
ALIGN = {"upper left": ("left", "top"), "upper right": ("right", "top"), "lower left": ("left", "bottom"),
         "lower right": ("right", "bottom"), "upper center": ("center", "top"), "lower center": ("center", "bottom"),
         "center left": ("left", "center"), "center right": ("right", "center"), "center": ("center", "center")}
ANCHOR = {"upper left": (0.0, 1.0), "upper right": (1.0, 1.0), "lower left": (0.0, 0.0), "lower right": (1.0, 0.0),
          "upper center": (0.5, 1.0), "lower center": (0.5, 0.0), "center left": (0.0, 0.5),
          "center right": (1.0, 0.5), "center": (0.5, 0.5)}
LEGEND_LOC = {c: c for c in ANCHOR}
WORDS = {"upper", "lower", "top", "bottom", "left", "right", "center", "centre", "middle", "ul", "ur", "ll", "lr"}


def normal(corner) -> str | None:
    if corner is None:
        return None
    c = " ".join(str(corner).lower().replace("-", " ").replace("centre", "center").replace("middle", "center").split())
    aliases = {"ul": "upper left", "ur": "upper right", "ll": "lower left", "lr": "lower right",
               "top left": "upper left", "top right": "upper right", "bottom left": "lower left",
               "bottom right": "lower right", "left upper": "upper left", "right upper": "upper right",
               "left lower": "lower left", "right lower": "lower right", "top center": "upper center",
               "bottom center": "lower center", "center top": "upper center", "center bottom": "lower center",
               "left center": "center left", "right center": "center right", "top": "upper center",
               "bottom": "lower center", "left": "center left", "right": "center right", "center upper":
               "upper center", "center lower": "lower center"}
    c = aliases.get(c, c)
    return c if c in ALIGN else None


def find(raw) -> str | None:
    if raw is None:
        return None
    ws = str(raw).lower().replace(",", " ").replace("-", " ").split()
    picked = " ".join(w for w in ws if w in WORDS)
    return normal(picked) if picked else None


def direction(corner: str) -> tuple[float, float]:
    ha, va = ALIGN[corner]
    sx = 1.0 if ha == "left" else (-1.0 if ha == "right" else 0.0)
    sy = -1.0 if va == "top" else (1.0 if va == "bottom" else 0.0)
    return sx, sy


def offset(ax, corner: str, dy_points: float = 0.0):
    sx, sy = direction(corner)
    return ax.transAxes + ScaledTranslation(sx * INSET_X / 72.0, (sy * INSET_Y + dy_points) / 72.0,
                                            ax.figure.dpi_scale_trans)


def points(ax, step: float = 3.0) -> np.ndarray:
    out = []
    for line in ax.lines:
        if not isinstance(line, Line2D) or not line.get_visible():
            continue
        xy = np.asarray(line.get_xydata(), float)
        if xy.size == 0:
            continue
        try:
            d = line.get_transform().transform(xy)
        except Exception:
            continue
        d = d[np.all(np.isfinite(d), axis=1)]
        if len(d) == 0:
            continue
        out.append(d)
        marker = line.get_marker()
        if marker not in (None, "None", "none", "", " ") and len(d) <= 400:
            r = 0.5 * float(line.get_markersize() or 0.0) * ax.figure.dpi / 72.0
            if r > 0:
                for dx, dy in ((r, 0.0), (-r, 0.0), (0.0, r), (0.0, -r)):
                    out.append(d + np.array([dx, dy]))
        if line.get_linestyle() not in ("None", "none", "", " ") and len(d) > 1:
            seg = np.diff(d, axis=0)
            length = np.hypot(seg[:, 0], seg[:, 1])
            for a, s, n in zip(d[:-1], seg, length):
                k = int(min(n / step, 400))
                if k > 1:
                    t = np.linspace(0, 1, k, endpoint=False)[1:, None]
                    out.append(a + t * s)
    for coll in ax.collections:
        if not isinstance(coll, Collection) or not coll.get_visible():
            continue
        offs = coll.get_offsets()
        if offs is not None and len(offs) and np.ndim(offs) == 2:
            try:
                out.append(coll.get_offset_transform().transform(np.asarray(offs, float)))
            except Exception:
                pass
        try:
            tr = coll.get_transform()
            for path in coll.get_paths()[:200]:
                v = path.vertices
                if len(v):
                    out.append(tr.transform(v))
        except Exception:
            pass
    if not out:
        return np.zeros((0, 2))
    allp = np.vstack(out)
    return allp[np.all(np.isfinite(allp), axis=1)]


def boxes(ax, renderer, exclude=()) -> list:
    from matplotlib.legend import Legend
    out = []
    extra = [a for a in ax.artists if isinstance(a, Legend)]
    for t in list(ax.texts) + ([ax.get_legend()] if ax.get_legend() is not None else []) + extra:
        if t in exclude or not t.get_visible():
            continue
        if isinstance(t, Text) and not t.get_text():
            continue
        try:
            out.append(t.get_window_extent(renderer))
        except Exception:
            continue
    return out


def score(ax, bbox, renderer, pts=None, exclude=()) -> float:
    if pts is None:
        pts = points(ax)
    pad = 2.0
    inside = 0
    if len(pts):
        m = ((pts[:, 0] >= bbox.x0 - pad) & (pts[:, 0] <= bbox.x1 + pad) & (pts[:, 1] >= bbox.y0 - pad)
             & (pts[:, 1] <= bbox.y1 + pad))
        inside = int(m.sum())
    clash = 0
    for b in boxes(ax, renderer, exclude):
        if b.x0 < bbox.x1 and b.x1 > bbox.x0 and b.y0 < bbox.y1 and b.y1 > bbox.y0:
            clash += 1
    return inside + 1000.0 * clash


ALL = ("upper left", "upper right", "lower right", "lower left", "upper center", "lower center", "center left",
       "center right", "center")
CLEAN = 1.0
PAD_PT = 1.0


def occupancy(ax, renderer):
    from .check import Occupancy
    try:
        return Occupancy(ax, renderer)
    except Exception:
        return None


def cost(ax, bbox, renderer, occ, exclude=(), avoid=(), pad=PAD_PT) -> float:
    px = pad * ax.figure.dpi / 72.0
    area = 0.0
    if occ is not None:
        area, _ = occ.hit(bbox, shrink_px=-px)
    clash = 0
    for b in list(boxes(ax, renderer, exclude)) + [b for b in avoid if b is not None]:
        if b.x0 < bbox.x1 + px and b.x1 > bbox.x0 - px and b.y0 < bbox.y1 + px and b.y1 > bbox.y0 - px:
            clash += 1
    fb = ax.figure.bbox
    off = max(fb.x0 - bbox.x0, bbox.x1 - fb.x1, fb.y0 - bbox.y0, bbox.y1 - fb.y1, 0.0)
    return area + 1000.0 * clash + 1000.0 * off


def choose(ax, make, candidates, renderer, reserved=()) -> tuple[str, list]:
    pts = points(ax)
    best = None
    for k, corner in enumerate(candidates):
        arts = make(corner)
        bb = union([a.get_window_extent(renderer) for a in arts])
        s = score(ax, bb, renderer, pts, exclude=arts) + (500.0 if corner in reserved else 0.0) + 0.01 * k
        if best is None or s < best[0]:
            if best is not None:
                for a in best[2]:
                    a.remove()
            best = (s, corner, arts)
        else:
            for a in arts:
                a.remove()
    return best[1], best[2]


def union(bbs):
    from matplotlib.transforms import Bbox
    bbs = [b for b in bbs if b is not None and b.width >= 0]
    return Bbox.union(bbs) if bbs else Bbox.from_bounds(0, 0, 0, 0)
