from __future__ import annotations

import math
import re

from matplotlib.collections import LineCollection
from matplotlib.container import ErrorbarContainer
from matplotlib.legend import Legend
from matplotlib.lines import Line2D
from matplotlib.offsetbox import DrawingArea
from matplotlib.patches import Patch
from matplotlib.transforms import ScaledTranslation

from . import grid
from .corners import ALIGN, ANCHOR, CLEAN, LEGEND_LOC, cost, direction, find, occupancy, offset, union

GROUPS = ("main", "color", "marker", "flag")
GAP = 4.0
ROW_STEP = 2.0
ROW = {"frameon": False, "borderpad": 0.0, "borderaxespad": 0.0, "handletextpad": 0.4, "columnspacing": 1.6,
       "handlelength": 1.8}
KEY = {"frameon": False, "handletextpad": 0.4, "borderpad": 0.0, "borderaxespad": 0.0, "labelspacing": 0.3,
       "handlelength": 1.3}
KEY_COMPACT = {"frameon": False, "handletextpad": 0.25, "borderpad": 0.0, "borderaxespad": 0.0, "labelspacing": 0.15,
               "handlelength": 0.8}
KEY_INSET = 5.0
LETTER_GAP = 2.0
OVERHANG = 4.0
DIRTY = 2.0
EDGES = ("center right", "upper center", "lower center", "center left")



def label_color(theme) -> str:
    from ..style.house import fixed
    return theme.color("ink" if fixed(theme, "legend-ink") else "muted")

def errorbar_handle(m, capped: bool = True):
    kw = m.point_kw()
    kw.pop("zorder", None)
    data = Line2D([], [], **kw)
    bars = LineCollection([], colors=[m.color], linewidths=[m.elw], alpha=m.alpha)
    caps = ()
    if capped and m.capsize:
        caps = (Line2D([], [], marker="_", ls="none", ms=2 * m.capsize, mew=m.elw, color=m.color, alpha=m.alpha),
                Line2D([], [], marker="_", ls="none", ms=2 * m.capsize, mew=m.elw, color=m.color, alpha=m.alpha))
    return ErrorbarContainer((data, caps, (bars,)), has_xerr=False, has_yerr=True)


def handle_for(entry):
    m = entry.handle.mark
    form = entry.handle.form
    if form == "line":
        return Line2D([], [], **m.line_kw())
    if form == "linepoint":
        kw = m.line_kw()
        kw.update(marker=m.marker or "o", ms=m.ms, mfc=m.mfc or m.color, mec=m.mec or m.color, mew=m.mew)
        return Line2D([], [], **kw)
    if form == "errorbar":
        return errorbar_handle(m, True)
    if form == "xerrorbar":
        from ..marks.handles import errorbar_handle as xbar
        return xbar(m.with_(capsize=0.0), xerr=True)
    if form == "whisker":
        return errorbar_handle(m, False)
    if form == "band":
        return (Patch(facecolor=m.color, alpha=0.18, lw=0), Line2D([], [], **m.line_kw()))
    if form == "patch":
        return Patch(facecolor=m.color, edgecolor=m.mec or "none", alpha=m.alpha, lw=0.5 if m.mec else 0)
    return Line2D([], [], **m.point_kw())


def parts(legend) -> list[list]:
    return [box.get_children() + [text] for box, text in zip(legend.findobj(DrawingArea), legend.get_texts())]


def tag(fctx, legend, entries) -> None:
    for e, p in zip(entries, parts(legend)):
        if e.layer is not None:
            fctx.tag(e.layer, p)


def ordered(entries):
    return [e for _, e in sorted(enumerate(entries), key=lambda ie: (ie[1].order, ie[0]))]


def words(plan) -> list[str]:
    opts = plan.options if isinstance(plan.options, dict) else {}
    return str(opts.get("legend") or "").lower().replace(",", " ").split()


def place(fctx, L, part: str = "all") -> None:
    plan = L.plan
    w = words(plan)
    off = "none" in w or "off" in w
    unique = []
    seen = set()
    for e, i in fctx.legends:
        sig = (e.scope, e.label, e.handle.form)
        if sig in seen:
            continue
        seen.add(sig)
        unique.append((e, i))
    figure_entries = [] if off else [(e, i) for e, i in unique if e.scope == "figure"]
    rows: dict[int, list] = {}
    panels: dict[int, list] = {}
    for e, i in unique:
        if off and not e.scope.startswith("panel:"):
            continue
        if e.scope.startswith("row:"):
            try:
                rows.setdefault(int(e.scope[4:]), []).append(e)
            except ValueError:
                figure_entries.append((e, i))
        elif e.scope.startswith("panel:"):
            try:
                panels.setdefault(int(e.scope[6:]), []).append(e)
            except ValueError:
                panels.setdefault(i, []).append(e)
    if "inside" in w and figure_entries:
        panels.setdefault(0, [])[0:0] = [e for e, _ in figure_entries]
        figure_entries = []
    if part in ("all", "outer"):
        for r, entries in sorted(rows.items()):
            row_legend(fctx, L, r, ordered(entries))
        if figure_entries and "right" in w:
            side(fctx, L, [e for e, _ in figure_entries])
        elif figure_entries:
            headline(fctx, L, [e for e, _ in figure_entries], "below" in w)
    if part in ("all", "keys"):
        for k, entries in sorted(panels.items()):
            if k < len(fctx.panels):
                for raw, chunk in split_keys(fctx.panels[k], ordered(entries)):
                    panel_key(fctx, L, fctx.panels[k], chunk, raw)


SPACING = ((1.6, 1.8), (1.2, 1.6), (0.9, 1.4), (0.7, 1.2), (0.5, 1.0))


def make(figure, entries, theme, ncol, loc, anchor_ax, size_role="legend", spacing=None):
    handles = [handle_for(e) for e in entries]
    labels = [e.label for e in entries]
    kw = dict(ROW)
    if spacing is not None:
        kw["columnspacing"], kw["handlelength"] = spacing
    return figure.legend(handles, labels, loc=loc, bbox_to_anchor=(0.0, 1.0 if loc.startswith("lower") else 0.0),
                         bbox_transform=anchor_ax.transAxes, ncol=ncol, fontsize=theme.size(size_role),
                         labelcolor=label_color(theme), **kw)


def layouts(n: int, ncol: int | None = None):
    if ncol is not None:
        for sp in SPACING:
            yield min(ncol, max(n, 1)), sp
        return
    for rows in range(1, n + 1):
        ncol = math.ceil(n / rows)
        if rows > 1 and math.ceil(n / ncol) != rows:
            continue
        for sp in SPACING:
            yield ncol, sp


def fitted(fctx, L, entries, loc, anchor_ax, available=None, ncol=None):
    figure = fctx.figure
    theme = L.theme
    if available is None:
        available = L.width - 2 * grid.PAD
    limit = available * figure.dpi
    renderer = figure.canvas.get_renderer()
    n = len(entries)
    leg = None
    for nc, sp in layouts(n, ncol):
        if leg is not None:
            leg.remove()
        leg = make(figure, entries, theme, nc, loc, anchor_ax, spacing=sp)
        if leg.get_window_extent(renderer).width <= limit:
            return leg
    return leg


def single(fctx, L, entries, loc, anchor_ax):
    figure = fctx.figure
    limit = (L.width - 2 * grid.PAD) * figure.dpi
    renderer = figure.canvas.get_renderer()
    for sp in SPACING:
        leg = make(figure, entries, L.theme, len(entries), loc, anchor_ax, spacing=sp)
        if leg.get_window_extent(renderer).width <= limit:
            return leg
        leg.remove()
    return None


GRAYS = ("#7f7f7f", "#888888", "#999999", "#808080", "#555555", "#aaaaaa", "grey", "gray")


def rank_of(e) -> int:
    key = str(e.key)
    form = e.handle.form
    m = e.handle.mark
    if key.startswith("flag:") or e.group == "flag":
        return 3
    if key.startswith(("ref", "identity")) or form in ("refline", "identity"):
        return 2
    if str(getattr(m, "color", "")).lower() in GRAYS:
        return 2
    return 0


def declared_key(e, declared) -> bool:
    k = str(e.key)
    return k in declared or k.split(":", 1)[-1] in declared


def ranked(entries, declared=()):
    declared = set(declared)

    def key(ie):
        e = ie[1]
        if e.order <= -50:
            return (0, e.order, ie[0])
        if declared_key(e, declared):
            return (1, e.order, ie[0])
        return (2 + rank_of(e), e.order, ie[0])
    return [e for _, e in sorted(enumerate(entries), key=key)]


def asked_ncol(plan) -> int | None:
    opts = plan.options if isinstance(plan.options, dict) else {}
    m = re.search(r"ncols?\s*=\s*(\d+)", str(opts.get("legend") or "").lower())
    return max(1, int(m.group(1))) if m else None


def anchor_top(L) -> int:
    return min(range(len(L.axes)), key=lambda i: (L.cells[i][0], L.cells[i][2]))


def anchor_bottom(L) -> int:
    return min(range(len(L.axes)), key=lambda i: (-L.cells[i][1], L.cells[i][2]))


def headline(fctx, L, entries, below: bool) -> None:
    groups = {}
    for e in entries:
        groups.setdefault(e.group if e.group in GROUPS else "main", []).append(e)
    seq = [ranked(groups[g], L.theme.order) for g in GROUPS if g in groups]
    ncol = asked_ncol(L.plan)
    if len(seq) > 1 and ncol is None:
        flat = ranked([e for es in seq for e in es], L.theme.order)
        i = anchor_bottom(L) if below else anchor_top(L)
        leg = single(fctx, L, flat, "upper left" if below else "lower left", L.axes[i])
        if leg is not None:
            tag(fctx, leg, flat)
            L.loose.append(leg)
            L.hooks.append(lambda lay: stack(lay, i, [leg], below))
            return
    if below:
        i = anchor_bottom(L)
        legs = [fitted(fctx, L, es, "upper left", L.axes[i], ncol=ncol) for es in seq]
    else:
        i = anchor_top(L)
        legs = [fitted(fctx, L, es, "lower left", L.axes[i], ncol=ncol) for es in reversed(seq)]
        seq = list(reversed(seq))
    for leg, es in zip(legs, seq):
        tag(fctx, leg, es)
        L.loose.append(leg)
    L.hooks.append(lambda lay: stack(lay, i, legs, below))


SIDE = {**KEY, "labelspacing": 0.8, "handlelength": 1.6}


def side(fctx, L, entries) -> None:
    flat = ranked(entries, L.theme.order)
    i = max(range(len(L.axes)), key=lambda k: (L.cells[k][3], -L.cells[k][0]))
    ax = L.axes[i]
    tr = ax.transAxes + ScaledTranslation(3 * GAP / 72.0, 0.0, fctx.figure.dpi_scale_trans)
    leg = Legend(ax, [handle_for(e) for e in flat], [e.label for e in flat], loc="center left",
                 bbox_to_anchor=(1.0, 0.5), bbox_transform=tr, fontsize=L.theme.size("legend"),
                 labelcolor=label_color(L.theme), ncol=asked_ncol(L.plan) or 1, **SIDE)
    leg.set_zorder(8)
    ax.add_artist(leg)
    tag(fctx, leg, flat)
    L.float_on(i, leg)


def heights(L, legs) -> list[float]:
    out = []
    for leg in legs:
        try:
            out.append(leg.get_window_extent(L.figure.canvas.get_renderer()).height * 72.0 / L.figure.dpi)
        except Exception:
            out.append(10.0)
    return out


def pull(L, ax, leg) -> float:
    try:
        w = leg.get_window_extent(L.figure.canvas.get_renderer()).width / L.figure.dpi
    except Exception:
        return 0.0
    x0 = ax.get_position().x0 * L.width
    over = x0 + w - (L.width - grid.PAD)
    if over <= 0:
        return 0.0
    return -min(over, max(x0 - grid.PAD, 0.0)) * 72.0


def stack(L, i, legs, below: bool) -> None:
    ax = L.axes[i]
    full = L.full if getattr(L, "full", None) else L.core
    if not full:
        return
    shifts = [pull(L, ax, leg) for leg in legs]
    if below:
        rows = [j for j in range(len(L.axes)) if L.cells[j][1] == L.rows]
        base = max(full[j][2] for j in rows) * 72.0 + GAP
        h = heights(L, legs)
        y = -base
        for leg, hh, dx in zip(legs, h, shifts):
            leg.set_bbox_to_anchor((0.0, 0.0), ax.transAxes + ScaledTranslation(dx / 72.0, y / 72.0,
                                                                                ax.figure.dpi_scale_trans))
            y -= hh + ROW_STEP
        return
    rows = [j for j in range(len(L.axes)) if L.cells[j][0] == 0]
    base = max(full[j][3] for j in rows) * 72.0 + GAP
    h = heights(L, legs)
    y = base
    for leg, hh, dx in zip(legs, h, shifts):
        leg.set_bbox_to_anchor((0.0, 1.0), ax.transAxes + ScaledTranslation(dx / 72.0, y / 72.0,
                                                                            ax.figure.dpi_scale_trans))
        y += hh + ROW_STEP


def row_side(fctx, L, r) -> bool:
    for j, pc in enumerate(fctx.panels):
        if j < len(L.cells) and L.cells[j][0] <= r < L.cells[j][1]:
            raw = pc.option("legend")
            if isinstance(raw, str) and "row" in raw.lower():
                return "below" in raw.lower()
    return False


def row_legend(fctx, L, r, entries) -> None:
    below = row_side(fctx, L, r)
    row = [j for j in range(len(L.axes)) if (L.cells[j][1] == r + 1 if below else L.cells[j][0] == r)]
    if not row:
        headline(fctx, L, entries, below)
        return
    boxes = [L.axes[j].get_position() for j in row]
    span = (max(b.x1 for b in boxes) - min(b.x0 for b in boxes)) * L.width
    leg = fitted(fctx, L, ranked(entries, L.theme.order), "upper center" if below else "lower center", L.axes[row[0]],
                 available=max(span, L.width - 2 * grid.PAD))
    tag(fctx, leg, entries)
    L.bands.append((r, below, leg))
    L.hooks.append(lambda lay: shift_row(lay, leg, row, below))


def shift_row(L, leg, row, below) -> None:
    full = L.full if getattr(L, "full", None) else L.core
    if not full:
        return
    boxes = [L.axes[j].get_position() for j in row]
    x = 0.5 * (min(b.x0 for b in boxes) + max(b.x1 for b in boxes))
    tr = L.figure.dpi_scale_trans
    if below:
        y = min(b.y0 for b in boxes)
        off = -(max(full[j][2] for j in row) * 72.0 + GAP)
    else:
        y = max(b.y1 for b in boxes)
        off = max(full[j][3] for j in row) * 72.0 + GAP
    leg.set_bbox_to_anchor((x, y), L.figure.transFigure + ScaledTranslation(0, off / 72.0, tr))


def split_keys(pc, entries):
    raw = pc.option("key")
    if not isinstance(raw, str) or ";" not in raw:
        return [(None, entries)]
    out, left = [], list(entries)
    for part in [p.strip() for p in raw.split(";") if p.strip()]:
        ws = set(re.split(r"[\s,=]+", part.lower()))
        groups = {g for g in GROUPS if g in ws}
        take = left if ("all" in ws or not groups) else [e for e in left if e.group in groups]
        left = [e for e in left if all(e is not t for t in take)]
        if take:
            out.append((part, take))
    return out


def key_spec(pc, given=None):
    want, ncol = None, 1
    for name in ("key", "legend"):
        raw = pc.option(name) if given is None else (given if name == "key" else None)
        if not isinstance(raw, str):
            continue
        low = raw.strip().lower()
        if low in ("none", "off"):
            return "off", 1
        if name == "legend" and "row" in low.split():
            continue
        m = re.search(r"ncols?\s*=\s*(\d+)", low)
        if m:
            ncol = max(1, int(m.group(1)))
        want = find(re.sub(r"ncols?\s*=\s*\d+", " ", low)) or want
    return want, ncol


def letter_box(L, i, renderer):
    mark = L.marks.get(i)
    if not mark:
        return None, None
    letter, merged, corner = mark
    from .letters import outside
    if outside(merged):
        return None, None
    parts = ([f"({letter})"] if letter else []) + ([merged] if merged else [])
    ax = L.axes[i]
    ha, va = ALIGN[corner]
    size = L.theme.size("header") if merged else L.theme.size("letter")
    t = ax.text(*ANCHOR[corner], " ".join(parts), transform=offset(ax, corner), ha=ha, va=va, fontsize=size)
    try:
        bb = t.get_window_extent(renderer)
    finally:
        t.remove()
    return corner, bb


def room(L, ax, side) -> float:
    pt = ax.figure.dpi / 72.0
    box = ax.get_position().transformed(ax.figure.transFigure)
    if side == "right":
        gaps = [ax.figure.bbox.x1 - box.x1 - 2 * pt]
        gaps += [o.get_position().transformed(ax.figure.transFigure).x0 - box.x1 - 8 * pt for o in L.axes
                 if o is not ax and o.get_position().transformed(ax.figure.transFigure).x0 >= box.x1
                 and o.get_position().y0 < ax.get_position().y1 and o.get_position().y1 > ax.get_position().y0]
    else:
        gaps = [box.x0 - ax.figure.bbox.x0 - 2 * pt]
        gaps += [box.x0 - o.get_position().transformed(ax.figure.transFigure).x1 - 8 * pt for o in L.axes
                 if o is not ax and o.get_position().transformed(ax.figure.transFigure).x1 <= box.x0
                 and o.get_position().y0 < ax.get_position().y1 and o.get_position().y1 > ax.get_position().y0]
    return max(OVERHANG, min(gaps) / pt)


def key_floor(theme) -> float:
    from dataclasses import replace
    try:
        return min(theme.size("key"), replace(theme, compact=True).size("key"))
    except Exception:
        return theme.size("key")


def wrap_label(text: str) -> str:
    if "\n" in text or "$" in text or len(text) < 14:
        return text
    cuts = [i for i, ch in enumerate(text) if ch == " "]
    if not cuts:
        return text
    k = min(cuts, key=lambda i: abs(i - len(text) / 2))
    return text[:k] + "\n" + text[k + 1:]


def beneath(L, pc, handles, labels, theme, renderer):
    from .below import drop, mark, transform
    ax = pc.ax
    dy = drop(L, pc.index, renderer)
    leg = None
    for ncol in range(len(handles), 0, -1):
        if leg is not None:
            leg.remove()
        leg = Legend(ax, handles, labels, loc="upper center", bbox_to_anchor=(0.5, 0.0),
                     bbox_transform=transform(ax, 0.5, dy), fontsize=theme.size("key"),
                     labelcolor=label_color(theme), ncol=ncol, columnspacing=1.0, **KEY)
        leg.set_zorder(8)
        ax.add_artist(leg)
        ax.figure.draw_without_rendering()
        if leg.get_window_extent(renderer).width <= ax.bbox.width + OVERHANG * ax.figure.dpi / 72.0:
            break
    mark(leg)
    L.float_on(pc.index, leg)
    return leg


def hits(a, b, pad=1.0) -> bool:
    return a.x0 < b.x1 + pad and b.x0 < a.x1 + pad and a.y0 < b.y1 + pad and b.y0 < a.y1 + pad


def panel_key(fctx, L, pc, entries, given=None) -> None:
    if not entries or pc.option("nolegend"):
        return
    theme = L.theme
    ax = pc.ax
    handles = [handle_for(e) for e in entries]
    labels = [e.label for e in entries]
    given_labels = list(labels)
    reserved = L.reserved.setdefault(pc.index, [])
    want, ncol = key_spec(pc, given)
    if want == "off":
        return

    renderer = fctx.figure.canvas.get_renderer()
    lcorner, lbox = letter_box(L, pc.index, renderer)
    pt = fctx.figure.dpi / 72.0

    style = dict(KEY)
    font = {"size": theme.size("key")}

    def build(corner, dx=0.0, dy=0.0):
        sx, sy = direction(corner)
        tr = ax.transAxes + ScaledTranslation(sx * (KEY_INSET + dx) / 72.0, sy * (KEY_INSET + dy) / 72.0,
                                              ax.figure.dpi_scale_trans)
        leg = Legend(ax, handles, labels, loc=LEGEND_LOC[corner], bbox_to_anchor=ANCHOR[corner], bbox_transform=tr,
                     fontsize=font["size"], labelcolor=label_color(theme), ncol=min(ncol, len(entries)),
                     columnspacing=1.0, **style)
        leg.set_zorder(8)
        ax.add_artist(leg)
        return leg

    def make_key(corner):
        leg = build(corner)
        if lbox is None:
            return [leg]
        bb = leg.get_window_extent(renderer)
        if not hits(bb, lbox):
            return [leg]
        leg.remove()
        cha = ALIGN[corner][0]
        need = (lbox.x1 + LETTER_GAP * pt - bb.x0) if cha == "right" else (bb.x1 - lbox.x0 + LETTER_GAP * pt)
        if cha in ("left", "right") and 0 < need <= (KEY_INSET + room(L, ax, cha)) * pt and bb.y0 < lbox.y1:
            leg = build(corner, dx=-need / pt)
            if not hits(leg.get_window_extent(renderer), lbox, pad=0.0):
                return [leg]
            leg.remove()
        lha, lva = ALIGN[lcorner]
        if lha in ("left", "right") and lva != "center":
            side = "upper" if lva == "top" else "lower"
            near = f"{side} {lha}"
            dx = lbox.width / pt + LETTER_GAP + 1.0
            leg = build(near, dx=dx)
            bb = leg.get_window_extent(renderer)
            if ax.bbox.x0 - 1 <= bb.x0 and bb.x1 <= ax.bbox.x1 + OVERHANG * pt:
                return [leg]
            leg.remove()
            return [build(near, dy=lbox.height / pt + LETTER_GAP)]
        return [build(corner, dy=lbox.height / pt + LETTER_GAP)]

    fctx.figure.draw_without_rendering()
    renderer = fctx.figure.canvas.get_renderer()
    free = [c for c in ("upper right", "upper left", "lower right", "lower left") if c not in reserved]
    corners = ([want] + [c for c in free if c != want]) if want else (free or ["upper right"])
    occ = occupancy(ax, renderer)
    extra = [c for c in EDGES if c not in corners and c not in reserved]

    def select(held=()):
        best = None
        k = 0
        for compact in (False, True):
            style.clear()
            style.update(KEY_COMPACT if compact else KEY)
            for c in corners + extra:
                arts = make_key(c)
                bb = union([a.get_window_extent(renderer) for a in arts])
                s = cost(ax, bb, renderer, occ, exclude=list(arts) + list(held) + (list(best[2]) if best else []))
                s += 500.0 if c in reserved and c != want else 0.0
                rank = (s if s >= CLEAN else 0.0, k)
                k += 1
                if best is None or rank < best[0]:
                    if best is not None:
                        for a in best[2]:
                            a.remove()
                    best = (rank, c, arts)
                else:
                    for a in arts:
                        a.remove()
                if best[0][0] < CLEAN:
                    break
            if best[0][0] < CLEAN:
                break
        return best

    def too_wide(arts) -> float:
        bb = union([a.get_window_extent(renderer) for a in arts])
        return bb.width - (ax.bbox.width + OVERHANG * pt)

    best = select()
    floor = key_floor(theme)
    tries = 0
    while (too_wide(best[2]) > 0 or best[0][0] >= CLEAN) and tries < 12:
        tries += 1
        if font["size"] - 0.5 >= floor - 1e-6:
            font["size"] -= 0.5
        else:
            wrapped = [wrap_label(t) for t in labels]
            if wrapped == labels:
                break
            labels[:] = wrapped
        cand = select(best[2])
        if too_wide(best[2]) > 0 or cand[0][0] < best[0][0]:
            for a in best[2]:
                a.remove()
            best = cand
        else:
            for a in cand[2]:
                a.remove()
    if too_wide(best[2]) > 0:
        fctx.warn(f"key of panel {pc.index + 1} is {too_wide(best[2]) / pt:.0f} pt wider than the panel")
    corner, arts = best[1], best[2]
    bb = union([a.get_window_extent(renderer) for a in arts])
    if cost(ax, bb, renderer, occ, exclude=arts, pad=0.0) >= DIRTY:
        for a in arts:
            a.remove()
        tag(fctx, beneath(L, pc, handles, list(given_labels), theme, renderer), entries)
        return
    reserved.append(corner)
    leg = arts[0]
    tag(fctx, leg, entries)
