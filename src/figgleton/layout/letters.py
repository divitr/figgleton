from __future__ import annotations

from ..spec import values as V
from .corners import ALIGN, ANCHOR, normal, offset
from .labels import items

OFF = ("none", "off", "no", "false", "hide")


def letter_of(k: int) -> str:
    out = ""
    k += 1
    while k:
        k, r = divmod(k - 1, 26)
        out = chr(97 + r) + out
    return out


def figure_mode(plan) -> str:
    opts = plan.options if isinstance(plan.options, dict) else {}
    return str(opts.get("letters") or "").strip()


def corners_for(raw: str, n: int) -> list[str | None]:
    if not raw:
        return [None] * n
    parts = [normal(x) for x in items(raw)]
    if len(parts) == 1:
        return parts * n
    return [parts[i] if i < len(parts) else None for i in range(n)]


def merge_text(pc) -> str | None:
    for note in pc.notes:
        if note.merge_letter:
            return "\n".join(t for t, _ in note.lines)
    for name in ("letter", "letters"):
        raw = pc.option(name)
        if isinstance(raw, str) and raw.strip().lower().startswith("merge"):
            rest = raw.strip()[5:].strip()
            if not rest:
                return None
            text = V.unquote(rest)
            try:
                return pc.template(text, pc.panel_row("main") if pc.plan.data else None)
            except Exception:
                return text
    return None


def reserve(fctx, L) -> None:
    plan = L.plan
    theme = L.theme
    mode = figure_mode(plan)
    low = mode.lower()
    forced = low.startswith("always") or low.startswith("on")
    show = (theme.medium == "paper" or forced) and low not in OFF and not low.startswith("rows")
    if len(fctx.panels) < 2 and not forced:
        show = False
    default = corners_for("" if forced else mode, len(fctx.panels))
    order = sorted(range(len(fctx.panels)), key=lambda i: (L.cells[i][0], L.cells[i][2], i))
    k = 0
    for i in order:
        pc = fctx.panels[i]
        own = None
        skip = bool(pc.option("noletter"))
        for name in ("letter", "letters"):
            raw = pc.option(name)
            if isinstance(raw, str) and raw.strip():
                w = raw.strip().lower()
                if w in OFF:
                    skip = True
                elif not w.startswith("merge"):
                    own = normal(w) or own
        corner = own or default[i] or "upper left"
        merged = merge_text(pc)
        letter = None
        if show and not skip:
            letter = pc.plan.letter or letter_of(k)
            pc.plan.letter = letter
            k += 1
        if letter is None and merged is None:
            continue
        L.marks[i] = (letter, merged, corner)
        if outside(merged):
            continue
        L.reserved.setdefault(i, []).append(corner)


def place(fctx, L) -> None:
    theme = L.theme
    for i, (letter, merged, corner) in L.marks.items():
        ax = L.axes[i]
        parts = []
        if letter:
            parts.append(f"({letter})")
        if merged:
            parts.append(merged)
        text = " ".join(parts)
        ha, va = ALIGN[corner]
        size = theme.size("header") if merged else theme.size("letter")
        st = styled(merged)
        if st:
            if letter:
                from ..style.engine import is_tex
                parts[0] = st.get("fmt", "({})").format(letter)
                if is_tex() and st.get("weight") == "bold":
                    parts[0] = "\\textbf{" + parts[0] + "}"
            text = " ".join(parts)
            kw = {"fontsize": st.get("size") or size, "fontweight": st.get("weight") or "normal",
                  "color": theme.color(st.get("color") or "ink"), "rotation": st.get("rotation", 0.0)}
            if st.get("inside", True) is False and st.get("at") is not None:
                ax.text(*st["at"], text, transform=ax.transAxes, ha=st.get("ha") or "left",
                        va=st.get("va") or "bottom", zorder=10, clip_on=False, **kw)
                continue
            ax.text(*ANCHOR[corner], text, transform=offset(ax, corner), ha=st.get("ha") or ha,
                    va=st.get("va") or va, zorder=10, clip_on=False, **kw)
            continue
        ax.text(*ANCHOR[corner], text, transform=offset(ax, corner),
                ha=ha, va=va, fontsize=size, color=theme.color("ink"), zorder=10, clip_on=False)


def style() -> dict:
    from ..style.scope import active
    sheet = active()
    if sheet is None or not hasattr(sheet, "own") or "letters" not in getattr(sheet, "layers", {}):
        return {}
    return sheet.own("letters")


def styled(merged=None) -> dict:
    st = style()
    if merged and st.get("inside", True) is False:
        return {}
    return st


def outside(merged=None) -> bool:
    st = styled(merged)
    return st.get("inside", True) is False and st.get("at") is not None
