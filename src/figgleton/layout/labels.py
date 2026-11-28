from __future__ import annotations

from matplotlib.transforms import ScaledTranslation

from ..context import HeaderBand

ROW_LABEL_GAP = 4.0


def items(raw) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        return [str(x) for x in raw]
    from ..spec import values as V
    return [V.unquote(x.strip()) for x in V.split_top(str(raw), ",") if x.strip()]


def dedupe(fctx, L) -> None:
    axes = L.axes
    cells = L.cells
    n = len(axes)
    for i in range(n):
        ax = axes[i]
        text = ax.get_xlabel()
        if text:
            for j in range(n):
                if j != i and cells[j][2:] == cells[i][2:] and cells[j][1] > cells[i][1] and axes[j].get_xlabel() == text:
                    ax.set_xlabel("")
                    break
        text = ax.get_ylabel()
        if text:
            for j in range(n):
                if j != i and cells[j][:2] == cells[i][:2] and cells[j][2] < cells[i][2] and axes[j].get_ylabel() == text:
                    ax.set_ylabel("")
                    break
    opts = L.plan.options if isinstance(L.plan.options, dict) else {}
    joint_x = bool(opts.get("xlabel")) or L.plan.share_x != "none" or L.stack
    joint_y = bool(opts.get("ylabel")) or L.plan.share_x != "none" or L.stack
    bottom = [i for i in range(n) if cells[i][1] == L.rows and axes[i].get_xlabel()]
    if not joint_x and L.theme.medium != "paper" and len({cells[i][0] for i in bottom}) == 1:
        from ..style.house import fixed
        joint_x = fixed(L.theme, "shared-labels")
    if joint_x and len(bottom) > 1 and len({axes[i].get_xlabel() for i in bottom}) == 1:
        host = center(L, bottom, "x")
        for i in bottom:
            if i != host:
                axes[i].set_xlabel("")
        L.shared.setdefault(host, set()).add("x")
        L.hooks.append(lambda lay, h=host, g=bottom: centre_label(lay, h, g, "x"))
    left = [i for i in range(n) if cells[i][2] == 0 and axes[i].get_ylabel()]
    same = len(left) > 1 and len({axes[i].get_ylabel() for i in left}) == 1
    if same and not joint_y and len({cells[i][0] for i in left}) == len(left):
        joint_y = crowded_rows(L, left) or L.theme.medium != "paper"
    if joint_y and same:
        host = center(L, left, "y")
        for i in left:
            if i != host:
                axes[i].set_ylabel("")
        L.shared.setdefault(host, set()).add("y")
        L.hooks.append(lambda lay, h=host, g=left: centre_label(lay, h, g, "y"))
    from .engine import fixed_aspect
    try:
        fctx.figure.align_ylabels([axes[i] for i in range(n) if cells[i][2] == 0 and not fixed_aspect(axes[i])])
        fctx.figure.align_xlabels([axes[i] for i in range(n) if cells[i][1] == L.rows and not fixed_aspect(axes[i])])
    except Exception:
        pass


def crowded_rows(L, group) -> bool:
    _, boxes = L.compute()
    figure = L.figure
    renderer = figure.canvas.get_renderer()
    for i in group:
        lab = L.axes[i].yaxis.label
        try:
            length = lab.get_window_extent(renderer).height / figure.dpi
        except Exception:
            continue
        r = L.cells[i][1] - 1
        pitch = boxes[i][3] + (L.rowgaps[r] if r < len(L.rowgaps) else 0.0)
        if length > pitch:
            return True
    return False


def span(L, group, axis):
    boxes = [L.axes[i].get_position() for i in group]
    if axis == "x":
        return min(b.x0 for b in boxes), max(b.x1 for b in boxes)
    return min(b.y0 for b in boxes), max(b.y1 for b in boxes)


def center(L, group, axis) -> int:
    if axis == "x":
        lo = min(L.cells[i][2] for i in group)
        hi = max(L.cells[i][3] for i in group)
        mid = 0.5 * (lo + hi)
        return min(group, key=lambda i: (abs(0.5 * (L.cells[i][2] + L.cells[i][3]) - mid), L.cells[i][2]))
    lo = min(L.cells[i][0] for i in group)
    hi = max(L.cells[i][1] for i in group)
    mid = 0.5 * (lo + hi)
    return min(group, key=lambda i: (abs(0.5 * (L.cells[i][0] + L.cells[i][1]) - mid), L.cells[i][0]))


def centre_label(L, host, group, axis) -> None:
    ax = L.axes[host]
    pos = ax.get_position()
    lo, hi = span(L, group, axis)
    mid = 0.5 * (lo + hi)
    if axis == "x" and pos.width > 0:
        ax.xaxis.label.set_x((mid - pos.x0) / pos.width)
    elif axis == "y" and pos.height > 0:
        ax.yaxis.label.set_y((mid - pos.y0) / pos.height)


def pretty(value) -> str:
    try:
        from .. import nuclear
    except Exception:
        return str(value)
    for name in ("system_label", "system"):
        fn = getattr(nuclear, name, None)
        if callable(fn):
            try:
                out = fn(value)
                if isinstance(out, str) and out:
                    return out
            except Exception:
                continue
    return str(value)


def wide(band: HeaderBand) -> bool:
    return band.coords == "axes" and band.x1 - band.x0 >= 0.8


def col_labels(fctx, L) -> None:
    given = items(L.plan.options.get("col-labels")) if isinstance(L.plan.options, dict) else []
    tops: dict[int, int] = {}
    for i, (r0, r1, c0, c1) in enumerate(L.cells):
        if c1 - c0 == 1 and (c0 not in tops or r0 < L.cells[tops[c0]][0]):
            tops[c0] = i
    auto = {}
    if not given:
        for c, i in tops.items():
            pc = fctx.panels[i] if i < len(fctx.panels) else None
            if pc is None:
                continue
            key = pc.option("cols")
            if isinstance(key, str) and key in pc.plan.keys:
                auto[c] = pc.plan.keys[key]
        if len(set(map(str, auto.values()))) < 2:
            auto = {}
    for c, i in sorted(tops.items()):
        if i >= len(fctx.panels):
            continue
        pc = fctx.panels[i]
        column = [fctx.panels[j] for j in range(len(fctx.panels)) if L.cells[j][2] == c]
        if any(wide(b) for p in column for b in p.headers):
            continue
        if given and c < len(given) and given[c]:
            text = given[c]
        elif c in auto:
            text = pretty(auto[c])
        else:
            continue
        pc.headers.append(HeaderBand(text, 0.02, 0.98, "axes", 0))


def row_labels(fctx, L) -> None:
    plan = L.plan
    opts = plan.options if isinstance(plan.options, dict) else {}
    given = items(opts.get("row-labels"))
    mode = str(opts.get("letters") or "").strip().lower()
    rows_mode = mode.startswith("rows")
    if not given and not rows_mode:
        return
    theme = L.theme
    hosts: dict[int, int] = {}
    for i, (r0, r1, c0, c1) in enumerate(L.cells):
        if r1 - r0 == 1 and (r0 not in hosts or c0 < L.cells[hosts[r0]][2]):
            hosts[r0] = i
    for k, (r, i) in enumerate(sorted(hosts.items())):
        text = given[r] if r < len(given) else ""
        if rows_mode and theme.medium == "paper":
            text = f"({chr(97 + k)}) {text}".strip()
        if not text:
            continue
        ax = L.axes[i]
        text = fit_row_label(L, text, theme.size("header"), L.cells[i][1] - L.cells[i][0])
        art = fctx.figure.text(0.0, 0.5, text, rotation=90, ha="right", va="center", fontsize=theme.size("header"),
                               color=theme.color("ink"), transform=ax.transAxes)
        L.float_on(i, art)
        L.hooks.append(lambda lay, a=art, j=i: shift_row_label(lay, a, j))


def breaks(text: str) -> list[int]:
    out, depth, math = [], 0, False
    for k, ch in enumerate(text):
        if ch == "$" and (k == 0 or text[k - 1] != "\\"):
            math = not math
        elif ch in "{(":
            depth += 1
        elif ch in "})":
            depth = max(depth - 1, 0)
        elif ch == " " and not math and depth == 0:
            out.append(k)
    return out


def text_length(L, text: str, size: float) -> float:
    t = L.figure.text(0, 0, text, fontsize=size)
    try:
        return t.get_window_extent(L.figure.canvas.get_renderer()).width / L.figure.dpi
    except Exception:
        return 0.5 * size * len(text) / 72.0
    finally:
        t.remove()


def fit_row_label(L, text: str, size: float, span: int) -> str:
    if not L.fixed or L.height is None or "\n" in text:
        return text
    room = 0.75 * L.height * span / max(L.rows, 1)
    if text_length(L, text, size) <= room:
        return text
    cuts = breaks(text)
    if not cuts:
        return text
    k = min(cuts, key=lambda c: max(text_length(L, text[:c], size), text_length(L, text[c + 1:], size)))
    return text[:k] + "\n" + text[k + 1:]


def shift_row_label(L, art, i) -> None:
    ax = L.axes[i]
    firsts = [j for j, cell in enumerate(L.cells) if cell[2] == L.cells[i][2] and j < len(L.core)]
    left = max((L.core[j][0] for j in firsts), default=0.4)
    off = left + ROW_LABEL_GAP / 72.0
    art.set_transform(ax.transAxes + ScaledTranslation(-off, 0.0, L.figure.dpi_scale_trans))
