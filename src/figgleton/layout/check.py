from __future__ import annotations

import numpy as np
from matplotlib.legend import Legend
from matplotlib.text import Text

TOL = 1e-3
SHRINK = 1.0
LIMIT = 40


def all_axes(figure) -> list:
    out = []
    for ax in figure.axes:
        out.append(ax)
        out.extend(getattr(ax, "child_axes", []))
    return out


def tick_texts(ax, owners=None) -> list:
    out = []
    for axis in (ax.xaxis, ax.yaxis):
        try:
            ticks = axis._update_ticks()
        except Exception:
            continue
        for t in ticks:
            for lab, on in ((t.label1, t.label1.get_visible()), (t.label2, t.label2.get_visible())):
                if on and lab.get_text():
                    out.append(lab)
                    if owners is not None:
                        owners[id(lab)] = id(axis)
    return out


def corners(t, bb, renderer):
    angle = t.get_rotation() % 180.0
    if min(angle, 180.0 - angle) < 1.0 or abs(angle - 90.0) < 1.0:
        return None
    saved = t.get_rotation()
    try:
        t.set_rotation(0.0)
        flat = t.get_window_extent(renderer)
    finally:
        t.set_rotation(saved)
    w, h = flat.width / 2.0, flat.height / 2.0
    cx, cy = (bb.x0 + bb.x1) / 2.0, (bb.y0 + bb.y1) / 2.0
    th = np.deg2rad(saved)
    c, s = np.cos(th), np.sin(th)
    local = np.array([[-w, -h], [w, -h], [w, h], [-w, h]])
    return local @ np.array([[c, s], [-s, c]]) + np.array([cx, cy])


def rect(bb):
    return np.array([[bb.x0, bb.y0], [bb.x1, bb.y0], [bb.x1, bb.y1], [bb.x0, bb.y1]])


def separated(pa, pb, shrink: float = SHRINK) -> bool:
    for poly in (pa, pb):
        for k in range(4):
            e = poly[(k + 1) % 4] - poly[k]
            n = np.array([-e[1], e[0]])
            norm = np.hypot(*n)
            if norm == 0:
                continue
            n = n / norm
            a, b = pa @ n, pb @ n
            if a.max() - shrink <= b.min() + shrink or b.max() - shrink <= a.min() + shrink:
                return True
    return False


def legends(figure) -> list:
    out = list(figure.legends)
    for ax in all_axes(figure):
        if ax.get_legend() is not None:
            out.append(ax.get_legend())
        out.extend(a for a in ax.artists if isinstance(a, Legend))
    return out


def texts(figure, owners=None) -> list:
    out = list(figure.texts)
    for ax in all_axes(figure):
        if not ax.get_visible():
            continue
        out.extend(tick_texts(ax, owners))
        out.extend(ax.texts)
        out.extend([ax.xaxis.label, ax.yaxis.label, ax.title, ax._left_title, ax._right_title])
    for leg in legends(figure):
        out.extend(leg.get_texts())
    return [t for t in dict.fromkeys(out) if isinstance(t, Text) and t.get_visible() and t.get_text().strip()
            and (t.get_alpha() is None or t.get_alpha() > 0.05) and t.get_gid() != "halo"]


def overlap(a, b, shrink: float = SHRINK) -> bool:
    return (a.x0 + shrink < b.x1 - shrink and b.x0 + shrink < a.x1 - shrink and a.y0 + shrink < b.y1 - shrink
            and b.y0 + shrink < a.y1 - shrink)


def snippet(t) -> str:
    s = t.get_text().replace("\n", " ")
    return s if len(s) <= 24 else s[:21] + "..."


AREA_MIN = 4.0
AREA_SHARE = 0.15
TEXT_AREA = 1.0
LEAD = 0.1
INSIDE = 0.85


def core(t, bb):
    from matplotlib.transforms import Bbox
    angle = float(t.get_rotation()) % 180.0
    if min(angle, 180.0 - angle) < 1.0:
        d = LEAD * bb.height
        return Bbox([[bb.x0, bb.y0 + d], [bb.x1, bb.y1 - d]])
    if abs(angle - 90.0) < 1.0:
        d = LEAD * bb.width
        return Bbox([[bb.x0 + d, bb.y0], [bb.x1 - d, bb.y1]])
    return bb
CLEAR = 4.0
EDGE = 0.5
FAINT = 0.12
ANCHOR_PT = 6.0
MIN_PANEL = {"slides": 1.0}
MIN_PANEL_DEFAULT = 0.8


def area_pt(a, b, dpi) -> float:
    ix = min(a.x1, b.x1) - max(a.x0, b.x0)
    iy = min(a.y1, b.y1) - max(a.y0, b.y0)
    if ix <= 0 or iy <= 0:
        return 0.0
    return ix * iy * (72.0 / dpi) ** 2


class Names:
    def __init__(self, figure, L=None):
        self.figure = figure
        self.L = L
        axes = list(L.axes) if L is not None else [a for a in figure.axes]
        self.index = {id(ax): k for k, ax in enumerate(axes)}
        for ax in all_axes(figure):
            if id(ax) not in self.index:
                host = getattr(ax, "_axes", None) or getattr(ax, "axes", None)
                if host is not None and id(host) in self.index:
                    self.index[id(ax)] = self.index[id(host)]
        self.kind: dict[int, str] = {}
        self.owner: dict[int, int | None] = {}

    def panel(self, k) -> str:
        if k is None:
            return "figure"
        letter = None
        if self.L is not None and k < len(self.L.plan.panels):
            letter = self.L.plan.panels[k].letter
        return f"panel {k + 1}" + (f" ({letter})" if letter else "")

    def of_axes(self, ax):
        return self.index.get(id(ax)) if ax is not None else None

    def text(self, t) -> str:
        kind = self.kind.get(id(t), "text")
        k = self.owner.get(id(t))
        where = f" of {self.panel(k)}" if k is not None else ""
        return f"{kind} {snippet(t)!r}{where}"


def shown(t) -> bool:
    from matplotlib.colors import to_rgba
    if not t.get_visible() or not t.get_text().strip():
        return False
    if t.get_alpha() is not None and t.get_alpha() <= 0.05:
        return False
    try:
        if to_rgba(t.get_color())[3] <= 0.05:
            return False
    except Exception:
        pass
    return t.axes is None or t.axes.get_visible()


def catalog(figure, names) -> list:
    out = []
    seen = set()

    def add(t, kind, k):
        if id(t) in seen or not isinstance(t, Text):
            return
        if not shown(t):
            return
        seen.add(id(t))
        names.kind[id(t)] = kind
        names.owner[id(t)] = k
        out.append(t)
    for leg in legends(figure):
        k = names.of_axes(leg.axes) if leg.axes is not None and leg in leg.axes.artists + [leg.axes.get_legend()] else None
        for t in leg.get_texts():
            add(t, "legend entry" if k is None else "key entry", k)
    for ax in all_axes(figure):
        if not ax.get_visible():
            continue
        k = names.of_axes(ax)
        for axis, name in ((ax.xaxis, "x"), (ax.yaxis, "y")):
            if not ax.axison or not axis.get_visible():
                continue
            try:
                ticks = axis._update_ticks()
            except Exception:
                ticks = []
            for tk in ticks:
                for lab in (tk.label1, tk.label2):
                    if lab.get_visible():
                        add(lab, f"{name} tick label", k)
        add(ax.xaxis.label, "x label", k)
        add(ax.yaxis.label, "y label", k)
        for tt in (ax.title, ax._left_title, ax._right_title):
            add(tt, "title", k)
        for t in ax.texts:
            add(t, "annotation" if hasattr(t, "xy") else "text", k)
    for t in figure.texts:
        add(t, "label", None)
    return out


def darkness(color, alpha) -> float:
    from matplotlib.colors import to_rgba
    try:
        r, g, b, a = to_rgba(color)
    except Exception:
        return 1.0
    a = a * (1.0 if alpha is None else alpha)
    lum = 0.299 * r + 0.587 * g + 0.114 * b
    return a * (1.0 - lum)


class Occupancy:
    def __init__(self, ax, renderer):
        self.ax = ax
        self.dpi = ax.figure.dpi
        bb = ax.bbox
        self.x0 = int(np.floor(bb.x0))
        self.y0 = int(np.floor(bb.y0))
        w = max(int(np.ceil(bb.x1)) - self.x0, 1)
        h = max(int(np.ceil(bb.y1)) - self.y0, 1)
        self.ids = np.zeros((h, w), dtype=np.int16)
        self.names = [""]
        self.units = [float("inf")]
        self.build()

    def item(self, name, unit=float("inf")) -> int:
        self.names.append(name)
        self.units.append(unit)
        return min(len(self.names) - 1, 32000)

    def stamp(self, pts, radius_pt, k) -> None:
        if pts is None or len(pts) == 0:
            return
        pts = np.asarray(pts, float)
        pts = pts[np.all(np.isfinite(pts), axis=1)]
        if len(pts) == 0:
            return
        r = max(radius_pt * self.dpi / 72.0, 0.5)
        ri = int(np.ceil(r))
        idx = np.unique(np.round(pts - [self.x0, self.y0]).astype(int), axis=0)
        h, w = self.ids.shape
        idx = idx[(idx[:, 0] >= -ri) & (idx[:, 0] < w + ri) & (idx[:, 1] >= -ri) & (idx[:, 1] < h + ri)]
        if len(idx) == 0:
            return
        dx, dy = np.meshgrid(np.arange(-ri, ri + 1), np.arange(-ri, ri + 1))
        keep = dx * dx + dy * dy <= r * r + 0.25
        dx, dy = dx[keep], dy[keep]
        xs = (idx[:, 0][:, None] + dx[None, :]).ravel()
        ys = (idx[:, 1][:, None] + dy[None, :]).ravel()
        m = (xs >= 0) & (xs < w) & (ys >= 0) & (ys < h)
        self.ids[ys[m], xs[m]] = k

    def polyline(self, d, lw_pt, k) -> None:
        d = np.asarray(d, float)
        if len(d) == 0:
            return
        good = np.all(np.isfinite(d), axis=1)
        out = []
        run = []
        for p, g in zip(d, good):
            if g:
                run.append(p)
            elif run:
                out.append(np.array(run))
                run = []
        if run:
            out.append(np.array(run))
        for seg in out:
            if len(seg) == 1:
                self.stamp(seg, lw_pt / 2.0, k)
                continue
            pieces = [seg[:1]]
            for a, b in zip(seg[:-1], seg[1:]):
                n = int(min(np.hypot(*(b - a)) / 0.5, 4000))
                if n > 1:
                    t = np.linspace(0.0, 1.0, n)[:, None]
                    pieces.append(a + t * (b - a))
                else:
                    pieces.append(b[None, :])
            self.stamp(np.vstack(pieces), lw_pt / 2.0, k)

    def fill(self, path, k) -> None:
        from matplotlib.path import Path
        v = path.vertices
        if len(v) < 3:
            return
        v = v[np.all(np.isfinite(v), axis=1)]
        if len(v) < 3:
            return
        h, w = self.ids.shape
        lo = np.floor(v.min(axis=0) - [self.x0, self.y0]).astype(int)
        hi = np.ceil(v.max(axis=0) - [self.x0, self.y0]).astype(int)
        lo = np.maximum(lo, 0)
        hi = np.minimum(hi, [w, h])
        if hi[0] <= lo[0] or hi[1] <= lo[1]:
            return
        xs, ys = np.meshgrid(np.arange(lo[0], hi[0]), np.arange(lo[1], hi[1]))
        cells = np.column_stack([xs.ravel() + self.x0 + 0.5, ys.ravel() + self.y0 + 0.5])
        inside = Path(v).contains_points(cells)
        self.ids[ys.ravel()[inside], xs.ravel()[inside]] = k

    def build(self) -> None:
        from matplotlib.collections import LineCollection, PathCollection, PolyCollection
        from matplotlib.lines import Line2D
        ax = self.ax
        for line in ax.lines:
            if not isinstance(line, Line2D) or not line.get_visible() or (line.get_alpha() or 1.0) <= 0.05:
                continue
            try:
                d = line.get_transform().transform(np.asarray(line.get_xydata(), float))
            except Exception:
                continue
            name = line.get_label()
            name = "line" if not name or name.startswith("_") else f"line {name!r}"
            k = self.item(name, 0.0)
            if line.get_linestyle() not in ("None", "none", "", " ") and len(d) > 1:
                self.polyline(d, float(line.get_linewidth() or 0.0), k)
            marker = line.get_marker()
            if marker not in (None, "None", "none", "", " ", ","):
                r = 0.5 * float(line.get_markersize() or 0.0) + 0.5 * float(line.get_markeredgewidth() or 0.0)
                self.stamp(d, r, self.item(name.replace("line", "marker", 1), (2.0 * r) ** 2))
        for coll in ax.collections:
            if not coll.get_visible() or (coll.get_alpha() is not None and coll.get_alpha() <= 0.05):
                continue
            try:
                if isinstance(coll, LineCollection):
                    k = self.item("error bars" if coll.get_label().startswith("_") else f"lines {coll.get_label()!r}",
                                  0.0)
                    tr = coll.get_transform()
                    lws = coll.get_linewidths()
                    for j, seg in enumerate(coll.get_segments()[:4000]):
                        lw = float(lws[j % len(lws)]) if len(lws) else 1.0
                        self.polyline(tr.transform(np.asarray(seg, float)), lw, k)
                elif isinstance(coll, PathCollection):
                    offs = np.asarray(coll.get_offsets(), float)
                    if offs.ndim != 2 or not len(offs):
                        continue
                    d = coll.get_offset_transform().transform(offs)
                    sizes = coll.get_sizes()
                    r = 0.5 * float(np.sqrt(sizes.max())) if len(sizes) else 3.0
                    self.stamp(d, r, self.item("markers", (2.0 * r) ** 2))
                elif isinstance(coll, PolyCollection):
                    fc = coll.get_facecolor()
                    if not len(fc) or darkness(fc[0], coll.get_alpha()) < FAINT:
                        continue
                    k = self.item("filled region")
                    tr = coll.get_transform()
                    for path in coll.get_paths()[:200]:
                        self.fill(tr.transform_path(path), k)
            except Exception:
                continue
        for patch in ax.patches:
            try:
                if not patch.get_visible() or not patch.get_fill():
                    continue
                if darkness(patch.get_facecolor(), patch.get_alpha()) < FAINT:
                    continue
                self.fill(patch.get_transform().transform_path(patch.get_path()), self.item("bar"))
            except Exception:
                continue

    def hit(self, bb, shrink_px=0.5, anchor=None):
        x0 = int(np.floor(bb.x0 + shrink_px)) - self.x0
        x1 = int(np.ceil(bb.x1 - shrink_px)) - self.x0
        y0 = int(np.floor(bb.y0 + shrink_px)) - self.y0
        y1 = int(np.ceil(bb.y1 - shrink_px)) - self.y0
        h, w = self.ids.shape
        x0, x1, y0, y1 = max(x0, 0), min(x1, w), max(y0, 0), min(y1, h)
        if x1 <= x0 or y1 <= y0:
            return 0.0, None
        sub = self.ids[y0:y1, x0:x1].copy()
        if anchor is not None:
            ax_, ay_ = anchor[0] - self.x0 - x0, anchor[1] - self.y0 - y0
            r = ANCHOR_PT * self.dpi / 72.0
            yy, xx = np.mgrid[0:sub.shape[0], 0:sub.shape[1]]
            sub[(xx - ax_) ** 2 + (yy - ay_) ** 2 <= r * r] = 0
        hits = sub[sub > 0]
        if not len(hits):
            return 0.0, None
        top = int(np.bincount(hits).argmax())
        return len(hits) * (72.0 / self.dpi) ** 2, self.names[top]

    def unit(self, name) -> float:
        for k, n in enumerate(self.names):
            if n == name:
                return self.units[k]
        return float("inf")


def box_pt(bb, dpi) -> float:
    return max(bb.width, 0.0) * max(bb.height, 0.0) * (72.0 / dpi) ** 2


def real_overlap(a, bb, unit, dpi) -> bool:
    box = box_pt(bb, dpi)
    if unit == float("inf") and a >= INSIDE * box:
        return False
    return a > max(AREA_MIN, AREA_SHARE * min(box, unit))


def measuring(figure):
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    canvas = figure.canvas
    fresh = not isinstance(canvas, FigureCanvasAgg)
    if fresh:
        canvas = FigureCanvasAgg(figure)
    renderer = canvas.get_renderer()
    if fresh or figure.stale:
        figure.draw_without_rendering()
    return renderer


def anchor_of(t):
    if not hasattr(t, "xy"):
        return None
    try:
        return t._get_xy_display()
    except Exception:
        return None


def edge_problems(figure, renderer, items, legs, names) -> list[str]:
    out = []
    fb = figure.bbox
    pt = 72.0 / figure.dpi
    for what, bb in items + legs:
        over = {"left": fb.x0 - bb.x0, "right": bb.x1 - fb.x1, "bottom": fb.y0 - bb.y0, "top": bb.y1 - fb.y1}
        side, d = max(over.items(), key=lambda kv: kv[1])
        if d * pt > EDGE:
            out.append(f"{what} runs off the {side} edge by {d * pt:.1f} pt")
    return out


def legend_name(leg, names) -> str:
    k = names.of_axes(leg.axes) if leg.axes is not None and leg in leg.axes.artists + [leg.axes.get_legend()] else None
    first = next((t.get_text() for t in leg.get_texts() if t.get_text()), "")
    first = first if len(first) <= 20 else first[:17] + "..."
    return ("legend" if k is None else f"key of {names.panel(k)}") + (f" ({first!r}...)" if first else "")


def problems(figure, L=None) -> list[str]:
    renderer = measuring(figure)
    dpi = figure.dpi
    w, h = figure.get_size_inches()
    out = []
    medium = getattr(getattr(L, "theme", None), "medium", None)
    tag = f"[{medium}] " if medium else ""
    if L is not None:
        from .size import canvas
        x0, y0, x1, y1 = canvas(L, renderer)
    else:
        box = figure.get_tightbbox(renderer)
        x0, y0, x1, y1 = box.x0, box.y0, box.x1, box.y1
    if x0 < -TOL or y0 < -TOL or x1 > w + TOL or y1 > h + TOL:
        out.append(f"drawing runs off the canvas: {x0:.2f} {y0:.2f} {x1:.2f} {y1:.2f} in on {w:.2f}x{h:.2f}")
    if L is not None:
        out.extend(fit_problems(L))
    names = Names(figure, L)
    texts_ = catalog(figure, names)
    items = []
    for t in texts_:
        try:
            items.append((t, t.get_window_extent(renderer)))
        except Exception:
            continue
    polys = [corners(t, bb, renderer) for t, bb in items]
    legs = []
    for leg in legends(figure):
        if not leg.get_visible():
            continue
        try:
            legs.append((leg, leg.get_window_extent(renderer)))
        except Exception:
            continue
    found = []
    panels = [ax for ax in figure.axes if ax.get_visible()]
    for leg, bb in legs:
        owner = leg.axes if leg.axes is not None and leg in leg.axes.artists + [leg.axes.get_legend()] else None
        for ax in panels:
            if ax is owner or ax.bbox.width <= 0:
                continue
            if overlap(bb, ax.bbox):
                k = names.of_axes(ax)
                found.append((area_pt(bb, ax.bbox, dpi), f"{legend_name(leg, names)} overlaps the axes of "
                                                        f"{names.panel(k)}"))
    for k, ax in enumerate(panels):
        for t in ax.texts:
            if not t.get_visible() or not t.get_text().strip():
                continue
            bb = t.get_window_extent(renderer)
            if bb.y0 < ax.bbox.y1 - 1:
                continue
            for other in panels:
                if other is not ax and overlap(bb, other.bbox):
                    found.append((area_pt(bb, other.bbox, dpi), f"header {names.text(t)} overlaps the axes of "
                                                                f"{names.panel(names.of_axes(other))}"))
    for a in range(len(items)):
        ta, ba = items[a]
        for b in range(a + 1, len(items)):
            tb, bb = items[b]
            if ta is tb:
                continue
            ka, kb = names.kind.get(id(ta), ""), names.kind.get(id(tb), "")
            if ta.get_text() == tb.get_text() and (ba.x0, ba.y0) == (bb.x0, bb.y0):
                continue
            shared = area_pt(core(ta, ba), core(tb, bb), dpi)
            if shared <= TEXT_AREA:
                continue
            if polys[a] is not None or polys[b] is not None:
                pa = polys[a] if polys[a] is not None else rect(ba)
                pb = polys[b] if polys[b] is not None else rect(bb)
                if separated(pa, pb):
                    continue
            found.append((shared, f"text: {names.text(ta)} overlaps {names.text(tb)}"))
    occ = {}
    for ax in panels:
        if ax.axison and ax.bbox.width > 1 and ax.bbox.height > 1:
            try:
                occ[id(ax)] = Occupancy(ax, renderer)
            except Exception:
                continue
    for t, bb in items:
        kind = names.kind.get(id(t), "")
        if kind in ("legend entry", "key entry"):
            continue
        own = names.owner.get(id(t))
        for ax in panels:
            o = occ.get(id(ax))
            if o is None or not overlap(bb, ax.bbox, 0.0):
                continue
            if kind.endswith("tick label") and names.of_axes(ax) == own:
                continue
            a, what = o.hit(bb, anchor=anchor_of(t))
            if what is not None and real_overlap(a, bb, o.unit(what), dpi):
                found.append((a, f"data: {names.text(t)} sits on {what} of {names.panel(names.of_axes(ax))}"))
    for leg, bb in legs:
        for ax in panels:
            o = occ.get(id(ax))
            if o is None or not overlap(bb, ax.bbox, 0.0):
                continue
            a, what = o.hit(bb)
            if what is not None and real_overlap(a, bb, o.unit(what), dpi):
                found.append((a, f"data: {legend_name(leg, names)} sits on {what} of "
                                 f"{names.panel(names.of_axes(ax))}"))
    for t, bb in items:
        if not names.kind.get(id(t), "").endswith("tick label"):
            continue
        own = names.owner.get(id(t))
        for ax in panels:
            k = names.of_axes(ax)
            if k is None or k == own or own is None or not ax.axison:
                continue
            pad = CLEAR * dpi / 72.0
            if (bb.x0 - pad < ax.bbox.x1 and ax.bbox.x0 < bb.x1 + pad and bb.y0 - pad < ax.bbox.y1
                    and ax.bbox.y0 < bb.y1 + pad):
                gap = max(ax.bbox.x0 - bb.x1, bb.x0 - ax.bbox.x1, ax.bbox.y0 - bb.y1, bb.y0 - ax.bbox.y1)
                found.append((max(-gap, 0.0) * (72.0 / dpi) * bb.height * (72.0 / dpi),
                              f"gap: {names.text(t)} comes within {max(gap, 0.0) * 72.0 / dpi:.1f} pt of the axes "
                              f"of {names.panel(k)} (want >= {CLEAR:g} pt)"))
    edges = edge_problems(figure, renderer, [(names.text(t), bb) for t, bb in items],
                          [(legend_name(leg, names), bb) for leg, bb in legs], names)
    seen = set()
    for a, msg in found:
        if msg in seen:
            continue
        seen.add(msg)
        out.append(f"{tag}{msg} ({a:.1f} pt^2)" if not msg.startswith("gap:") else f"{tag}{msg}")
        if len(out) >= LIMIT:
            return out
    for msg in edges:
        out.append(f"{tag}{msg}")
        if len(out) >= LIMIT:
            break
    return out


def fit_problems(L) -> list[str]:
    medium = getattr(L.theme, "medium", "paper")
    need = MIN_PANEL.get(medium, MIN_PANEL_DEFAULT)
    from .grid import explicit_width
    if L.plan.height is not None and explicit_width(L.plan):
        return []
    dpi = L.figure.dpi
    worst = None
    for k, ax in enumerate(L.axes):
        if not ax.get_visible() or not ax.axison:
            continue
        w, h = ax.bbox.width / dpi, ax.bbox.height / dpi
        short = min(w, h)
        if short < need and (worst is None or short < worst[0]):
            worst = (short, k, w, h)
    if worst is None:
        return []
    _, k, w, h = worst
    side = "tall" if h <= w else "wide"
    size = h if h <= w else w
    if medium in ("slides", "poster"):
        hint = (f"try `{medium}: split <key>`, `{medium}: panels a, b`, `{medium}: skip`, or a medium-specific "
                f"height such as `height[{medium}]: ...`")
    else:
        hint = f"try a taller `height[{medium}]: ...`, fewer rows or columns, or a wider size"
    return [f"does not fit {medium}: panel {k + 1} is only {size:.2f} in {side} (needs >= {need:g} in); {hint}"]
