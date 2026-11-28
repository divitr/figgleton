from __future__ import annotations

import io
import re

from . import grid

TOL = 0.0005
ITER = 14


def extent(a, renderer):
    try:
        if not a.get_visible():
            return None
        bb = a.get_window_extent(renderer)
    except Exception:
        return None
    if bb is None or not (bb.width > 0 or bb.height > 0):
        return None
    return bb


def tight(ax, renderer, hide=()):
    labels = [ax.xaxis.label if h == "x" else ax.yaxis.label for h in hide]
    saved = [lab.get_visible() for lab in labels]
    for lab in labels:
        lab.set_visible(False)
    try:
        tb = ax.get_tightbbox(renderer, for_layout_only=True)
        if tb is not None:
            extra = [extent(lab, renderer) for lab in (ax.xaxis.label, ax.yaxis.label) if lab.get_text()]
            extra = [b for b in extra if b is not None]
            if extra:
                from matplotlib.transforms import Bbox
                tb = Bbox.union([tb] + extra)
    except Exception:
        tb = None
    finally:
        for lab, v in zip(labels, saved):
            lab.set_visible(v)
    return tb if tb is not None else ax.bbox


def decos(L, renderer):
    dpi = L.figure.dpi
    core, full = [], []
    for i, ax in enumerate(L.axes):
        pos = ax.bbox
        tb = tight(ax, renderer)
        c = (max(pos.x0 - tb.x0, 0.0) / dpi, max(tb.x1 - pos.x1, 0.0) / dpi, max(pos.y0 - tb.y0, 0.0) / dpi,
             max(tb.y1 - pos.y1, 0.0) / dpi)
        core.append(c)
        x0, x1, y0, y1 = tb.x0, tb.x1, tb.y0, tb.y1
        hide = L.shared.get(i)
        if hide:
            hb = tight(ax, renderer, sorted(hide))
            if "x" in hide:
                x0, x1 = hb.x0, hb.x1
            if "y" in hide:
                y0, y1 = hb.y0, hb.y1
        for a in L.floating.get(i, []):
            bb = extent(a, renderer)
            if bb is None:
                continue
            x0, x1, y0, y1 = min(x0, bb.x0), max(x1, bb.x1), min(y0, bb.y0), max(y1, bb.y1)
        full.append((max(pos.x0 - x0, 0.0) / dpi, max(x1 - pos.x1, 0.0) / dpi, max(pos.y0 - y0, 0.0) / dpi,
                     max(y1 - pos.y1, 0.0) / dpi))
    return core, full


def canvas(L, renderer):
    box = L.figure.get_tightbbox(renderer)
    x0, y0, x1, y1 = box.x0, box.y0, box.x1, box.y1
    dpi = L.figure.dpi
    for arts in L.floating.values():
        for a in arts:
            bb = extent(a, renderer)
            if bb is not None:
                x0, y0 = min(x0, bb.x0 / dpi), min(y0, bb.y0 / dpi)
                x1, y1 = max(x1, bb.x1 / dpi), max(y1, bb.y1 / dpi)
    return x0, y0, x1, y1


def gaps(L, full):
    pt = 1.0 / 72.0
    cols = []
    for c in range(L.cols - 1):
        left = [full[i][1] for i, cell in enumerate(L.cells) if cell[3] - 1 == c]
        right = [full[i][0] for i, cell in enumerate(L.cells) if cell[2] == c + 1]
        cols.append(max(left + [0.0]) + max(right + [0.0]) + grid.COL_GAP * pt)
    rows = []
    for r in range(L.rows - 1):
        upper = [full[i][2] for i, cell in enumerate(L.cells) if cell[1] - 1 == r]
        lower = [full[i][3] for i, cell in enumerate(L.cells) if cell[0] == r + 1]
        rows.append(max(upper + [0.0]) + max(lower + [0.0]) + grid.ROW_GAP * pt)
    for r, below, leg in getattr(L, "bands", []):
        k = r if below else r - 1
        if 0 <= k < len(rows):
            bb = extent(leg, L.figure.canvas.get_renderer())
            if bb is not None:
                rows[k] += bb.height / L.figure.dpi + 4.0 * pt
    return cols, rows


def state(L):
    return dict(L.margins), list(L.colgaps), list(L.rowgaps)


def restore(L, s) -> None:
    L.margins, L.colgaps, L.rowgaps = dict(s[0]), list(s[1]), list(s[2])


def measure(L):
    L.figure.draw_without_rendering()
    renderer = L.figure.canvas.get_renderer()
    core, full = decos(L, renderer)
    L.core, L.full = core, full
    return renderer, core, full


SIDES = ("l", "r", "b", "t")
EPS = 1e-9
PATIENCE = 4
LOOSE = 0.01


def close(a, b) -> bool:
    return len(a) == len(b) and all(abs(x - y) <= EPS for x, y in zip(a, b))


def same(a, b) -> bool:
    flat = []
    for got in (a, b):
        flat.append([x for group in got for row in group for x in row])
    return close(flat[0], flat[1])


def variables(L) -> list[float]:
    return [L.margins[k] for k in SIDES] + list(L.colgaps) + list(L.rowgaps)


def assign(L, v) -> None:
    for k, x in zip(SIDES, v[:4]):
        L.margins[k] = max(x, 0.0)
    nc = len(L.colgaps)
    L.colgaps = list(v[4:4 + nc])
    L.rowgaps = list(v[4 + nc:])


def secant(v, t, prev):
    if prev is None:
        return list(t)
    pv, pt = prev
    out = []
    for x, y, px, py in zip(v, t, pv, pt):
        e, pe, dx = y - x, py - px, x - px
        if abs(dx) > 1e-9 and abs(e) > 1e-9:
            g = (pe - e) / dx
            if 0.25 <= g <= 4.0:
                out.append(x + e / g)
                continue
        out.append(y)
    return out


SEEDS: dict = {}


def seed_key(L):
    k = getattr(L, "fitted", 0)
    L.fitted = k + 1
    from ..build.fast import quick
    if not quick():
        return None
    th = L.theme
    return (L.plan.id, getattr(L.plan, "variant", None), getattr(th, "medium", None), getattr(th, "dark", None),
            L.rows, L.cols, round(L.width, 6), L.height, round(L.aspect, 6), len(L.colgaps), len(L.rowgaps), k)


def seed(L, key) -> bool:
    got = SEEDS.get(key) if key is not None else None
    if got is None:
        return False
    restore(L, got[0])
    L.core, L.full = list(got[1]), list(got[2])
    return True


def remember(L, key) -> None:
    if key is None:
        return
    if len(SEEDS) > 512:
        SEEDS.clear()
    SEEDS[key] = (state(L), list(L.core), list(L.full))


def fit(L) -> float:
    key = seed_key(L)
    score = converge(L, seed(L, key))
    remember(L, key)
    return score


def converge(L, seeded: bool = False) -> float:
    pad = grid.PAD
    if not seeded:
        L.full = []
        L.apply()
        measure(L)
    best = None
    prev = None
    last = None
    for n in range(ITER):
        used = (list(L.core), list(L.full))
        h = L.apply()
        renderer, core, full = measure(L)
        x0, y0, x1, y1 = canvas(L, renderer)
        err = max(abs(x0 - pad), abs(L.width - pad - x1), abs(y0 - pad), abs(h - pad - y1))
        cols, rows = gaps(L, full)
        gerr = max([abs(a - b) for a, b in zip(cols, L.colgaps)] + [abs(a - b) for a, b in zip(rows, L.rowgaps)]
                   + [0.0])
        score = max(err, gerr)
        snap = state(L)
        last = n
        stable = same(used, (core, full))
        if best is None or score < best[0]:
            best = (score, snap, n, stable)
        if score < TOL or (n - best[2] >= PATIENCE and best[0] < LOOSE):
            break
        v = variables(L)
        m = L.margins
        t = [m["l"] + pad - x0, m["r"] + x1 - (L.width - pad), m["b"] + pad - y0, m["t"] + y1 - (h - pad)]
        t += list(cols) + list(rows)
        nxt = secant(v, t, prev)
        prev = (v, t)
        assign(L, nxt)
        if stable and close(variables(L), v):
            break
    if best[2] == last and best[3]:
        restore(L, best[1])
        return best[0]
    restore(L, best[1])
    L.apply()
    measure(L)
    L.apply()
    L.figure.draw_without_rendering()
    return best[0]


def saved_width(figure) -> float:
    buf = io.BytesIO()
    figure.savefig(buf, format="pdf")
    box = re.search(rb"/MediaBox\s*\[\s*0\s+0\s+([0-9.]+)", buf.getvalue())
    return float(box.group(1)) / 72.0


def content_box(figure):
    figure.draw_without_rendering()
    renderer = figure.canvas.get_renderer()
    L = getattr(figure, "figgleton", None)
    if L is not None:
        return canvas(L, renderer)
    b = figure.get_tightbbox(renderer)
    return b.x0, b.y0, b.x1, b.y1


ROOM = 1.15


def tick_crowding(ax, renderer) -> float:
    if not ax.get_visible() or not ax.axison or not ax.yaxis.get_visible():
        return 1.0
    labs = []
    for t in ax.yaxis.get_major_ticks():
        lab = t.label1
        if lab.get_visible() and lab.get_text().strip():
            try:
                labs.append(lab.get_window_extent(renderer))
            except Exception:
                continue
    if len(labs) < 3:
        return 1.0
    labs.sort(key=lambda b: (b.y0 + b.y1) / 2.0)
    centers = [(b.y0 + b.y1) / 2.0 for b in labs]
    pitch = min(b - a for a, b in zip(centers[:-1], centers[1:]))
    need = max(b.height for b in labs) * ROOM
    if pitch <= 0:
        return 1.0
    return need / pitch


def grow(L) -> bool:
    if L.height is not None:
        return False
    L.figure.draw_without_rendering()
    renderer = L.figure.canvas.get_renderer()
    ratio = max([tick_crowding(ax, renderer) for ax in L.axes] + [1.0])
    if ratio <= 1.0 + 1e-3:
        return False
    L.aspect *= ratio * 1.02
    return True
