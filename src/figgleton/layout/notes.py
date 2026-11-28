from __future__ import annotations

import re

from .corners import ALIGN, ALL, ANCHOR, CLEAN, cost, normal, occupancy, offset, union

SPACING = 1.25
LINE_GAP = 0.8
PREFERENCE = ("lower right", "upper right", "lower left", "upper left")
STEP = 0.5
RESERVED = 500.0
BOX_EDGE = "#bbbbbb"
DIRTY = 2.0
OPERATOR = re.compile("^(\\$?\\\\pm\\$?|\u00b1|=|\\+|-|\u2212|\\$=\\$|\\$\\\\times\\$|\u00d7)$")


def make(ax, note, corner, theme, size=None, lines=None):
    if size is None:
        size = theme.size(note.size) if note.size else theme.size("note")
    ha, va = ALIGN[corner]
    lines = list(note.lines) if lines is None else lines
    if getattr(note, "box", False):
        text = "\n".join(t for t, _ in lines)
        t = ax.text(*ANCHOR[corner], text, transform=offset(ax, corner), ha=ha, va=va, fontsize=size,
                    color=theme.color("ink"), zorder=9, clip_on=False, linespacing=1.15,
                    bbox=dict(boxstyle="round,pad=0.3", fc=theme.color("paper"), ec=BOX_EDGE, lw=0.6, alpha=0.95))
        return [t]
    n = len(lines)
    arts = []
    for text, _ in lines:
        arts.append(ax.text(*ANCHOR[corner], text, transform=offset(ax, corner), ha=ha, va=va, fontsize=size,
                            color=theme.color("muted"), zorder=9, clip_on=False, linespacing=1.1))
    step = size * SPACING
    if n > 1:
        renderer = ax.figure.canvas.get_renderer()
        pt = ax.figure.dpi / 72.0
        tallest = max(a.get_window_extent(renderer).height / pt for a in arts)
        step = max(step, tallest + LINE_GAP)
    for k, t in enumerate(arts):
        if va == "top":
            dy = -k * step
        elif va == "center":
            dy = ((n - 1) / 2.0 - k) * step
        else:
            dy = (n - 1 - k) * step
        t.set_transform(offset(ax, corner, dy))
    return arts


def extent(a, renderer):
    bb = a.get_window_extent(renderer)
    patch = a.get_bbox_patch() if hasattr(a, "get_bbox_patch") else None
    if patch is None:
        return bb
    try:
        a.update_bbox_position_size(renderer)
        return union([bb, patch.get_window_extent(renderer)])
    except Exception:
        return bb


def floor_of(theme, base) -> float:
    from dataclasses import replace
    try:
        low = replace(theme, compact=True).size("note")
    except Exception:
        low = base
    return min(base, low)


def sizes(base, low) -> list[float]:
    out = [base]
    while out[-1] - STEP >= low - 1e-6:
        out.append(round(out[-1] - STEP, 2))
    if out[-1] > low + 1e-6:
        out.append(low)
    return out


def split(text: str) -> list[str]:
    if "\n" in text or len(text) < 14:
        return [text]
    words = text.split(" ")
    if len(words) < 2:
        return [text]
    best = None
    for k in range(1, len(words)):
        left, right = " ".join(words[:k]), " ".join(words[k:])
        if left.count("$") % 2 or OPERATOR.match(words[k - 1]) or OPERATOR.match(words[k]):
            continue
        if len(left.replace("$", "")) <= 2 or len(right.replace("$", "")) <= 2:
            continue
        s = max(len(left), len(right))
        if best is None or s < best[0]:
            best = (s, [left, right])
    return best[1] if best else [text]


def wrapped(lines, only_longest: bool):
    if not lines:
        return list(lines)
    longest = max(range(len(lines)), key=lambda i: len(lines[i][0]))
    out = []
    for i, (text, layer) in enumerate(lines):
        parts = split(text) if (i == longest or not only_longest) else [text]
        out.extend((part, layer) for part in parts)
    return out


def variants(note) -> list[list]:
    out = [list(note.lines)]
    for only in (True, False):
        w = wrapped(note.lines, only)
        if all(w != v for v in out):
            out.append(w)
    return out


def letter_avoid(L, i, renderer):
    try:
        from .legend import letter_box
        return [letter_box(L, i, renderer)[1]]
    except Exception:
        return []


class Member:
    def __init__(self, L, pc, note, renderer):
        self.pc = pc
        self.note = note
        self.ax = pc.ax
        self.reserved = L.reserved.setdefault(pc.index, [])
        self.want = normal(note.corner)
        self.variants = variants(note)
        self.occ = occupancy(self.ax, renderer)
        self.avoid = letter_avoid(L, pc.index, renderer)
        self.renderer = renderer

    def order(self) -> list[str]:
        head = [self.want] if self.want else []
        out = head + [c for c in PREFERENCE if c not in head and c not in self.reserved]
        out += [c for c in ALL if c not in out and c not in self.reserved]
        return out + [c for c in ALL if c not in out]

    def trial(self, theme, vi, size, corner, held=()):
        lines = self.variants[min(vi, len(self.variants) - 1)]
        arts = make(self.ax, self.note, corner, theme, size, lines)
        bb = union([extent(a, self.renderer) for a in arts])
        s = cost(self.ax, bb, self.renderer, self.occ, exclude=list(arts) + list(held), avoid=self.avoid)
        s += RESERVED if (corner in self.reserved and corner != self.want) else 0.0
        return s, arts, lines


def drop(arts) -> None:
    for a in arts:
        a.remove()


def configs(theme, members):
    base = min(theme.size(m.note.size) if m.note.size else theme.size("note") for m in members)
    nv = max(len(m.variants) for m in members)
    order = members[0].order()
    for c in [c for m in members for c in m.order()]:
        if c not in order:
            order.append(c)
    for vi in range(nv):
        for si, size in enumerate(sizes(base, floor_of(theme, base))):
            for k, c in enumerate(order):
                yield (vi, si, k), vi, size, c


def joint(theme, members):
    for _, vi, size, c in configs(theme, members):
        if any(c in m.reserved and c != m.want for m in members):
            continue
        done = []
        ok = True
        for m in members:
            s, arts, lines = m.trial(theme, vi, size, c)
            done.append((arts, lines))
            if s >= CLEAN:
                ok = False
                break
        if ok:
            return [(c, arts, lines) for arts, lines in done]
        for arts, _ in done:
            drop(arts)
    return None


def single(theme, m):
    best = None
    for rank, vi, size, c in configs(theme, [m]):
        s, arts, lines = m.trial(theme, vi, size, c, best[2] if best else ())
        if s < CLEAN:
            if best is not None:
                drop(best[2])
            return c, arts, lines
        if best is None or (s, rank) < best[0]:
            if best is not None:
                drop(best[2])
            best = ((s, rank), c, arts, lines)
        else:
            drop(arts)
    return best[1], best[2], best[3]


def beneath(L, m, theme, renderer, lines):
    from .below import drop as depth, mark, transform
    ax = m.ax
    dy = depth(L, m.pc.index, renderer)
    size = theme.size(m.note.size) if m.note.size else theme.size("note")
    arts = []
    for k, (text, _) in enumerate(lines):
        t = ax.text(0.5, 0.0, text, transform=transform(ax, 0.5, dy + k * size * SPACING), ha="center", va="top",
                    fontsize=size, color=theme.color("muted"), zorder=9, clip_on=False, linespacing=1.1)
        mark(t)
        L.float_on(m.pc.index, t)
        arts.append(t)
    return arts


def groups(todo) -> list[list]:
    out: dict[tuple, list] = {}
    for pc, note, k in todo:
        out.setdefault((k, note.corner, note.size), []).append((pc, note))
    return list(out.values())


def place(fctx, L) -> None:
    theme = L.theme
    figure = fctx.figure
    todo = []
    for pc in fctx.panels:
        live = [n for n in pc.notes if not n.merge_letter and n.lines]
        todo.extend((pc, n, k) for k, n in enumerate(live))
    if not todo:
        return
    figure.draw_without_rendering()
    renderer = figure.canvas.get_renderer()
    for group in groups(todo):
        members = [Member(L, pc, note, renderer) for pc, note in group]
        found = joint(theme, members) if len(members) > 1 else None
        if found is None:
            found = [single(theme, m) for m in members]
        for m, (corner, arts, lines) in zip(members, found):
            bb = union([extent(a, renderer) for a in arts])
            if cost(m.ax, bb, renderer, m.occ, exclude=arts, avoid=m.avoid, pad=0.0) >= DIRTY:
                drop(arts)
                lines = list(m.note.lines)
                arts = beneath(L, m, theme, renderer, lines)
            else:
                m.reserved.append(corner)
            for (_, layer), art in zip(lines, arts):
                fctx.tag(layer, art)
