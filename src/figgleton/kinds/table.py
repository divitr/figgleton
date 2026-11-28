from __future__ import annotations

import re
from typing import Any

import numpy as np
from matplotlib.lines import Line2D
from matplotlib.patches import Rectangle
from matplotlib.text import Text
from matplotlib.transforms import ScaledTranslation

from ..spec import values as V
from .base import FieldSpec, Kind, Needs, register

EN_DASH = "\u2013"
ROW = 0.22
GAP = 0.07
PAD = 0.18
RULE = {"top": 0.9, "mid": 0.5, "bottom": 0.9}
SIZE = 9.0
FOOT = 1.5
FOOT_COLOR = "#333333"
EDGE = 0.08


def raw(f) -> str:
    return f.raw.strip()


def outside_math(text: str, fn) -> str:
    return "".join(p if p.startswith("$") else fn(p) for p in re.split(r"(\$[^$]*\$)", text))


def mpl(text: str) -> str:
    return outside_math(text, lambda s: s.replace("--", EN_DASH))


def tex(text: str) -> str:
    return outside_math(text, lambda s: s.replace("%", r"\%").replace("&", r"\&").replace("_", r"\_")
                        .replace(EN_DASH, "--").replace("\u2212", "$-$"))


def wrap(text: str, width: float, extent) -> list[str]:
    lines: list[list[str]] = [[]]
    for word in re.findall(r"(?:\$[^$]*\$|[^\s$])+", text):
        if lines[-1] and extent(" ".join(lines[-1] + [word])) > width:
            lines.append([])
        lines[-1].append(word)
    return [" ".join(w) for w in lines]


def cell(v: Any) -> str:
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return ""
    return str(v)


def content(plan) -> dict[str, Any]:
    ds = next(iter(plan.data.values()))
    attrs = ds.attrs or {}
    opts = plan.options
    cols = list(opts.get("columns") or [])
    if not cols:
        cols = list(attrs.get("keys") or [c for c in ds.columns if ds.role(c) == "text"])
    cols = [c for c in cols if ds.has(c)]
    keys = list(attrs.get("keys") or [])
    titles = list(attrs.get("columns") or [])
    names = {k: t for k, t in zip(keys, titles)}
    header = [names.get(c, c.replace("_", " ")) for c in cols]
    align = attrs.get("align") or ""
    amap = {k: a for k, a in zip(keys, align)}
    al = "".join(amap.get(c, "l" if i == 0 else "r") for i, c in enumerate(cols))
    frame = ds.frame
    sort = opts.get("sort")
    if isinstance(sort, str) and sort in frame.columns:
        frame = frame.sort_values(sort, kind="stable")
    group = opts.get("groups")
    body: list = []
    last = object()
    for _, r in frame.iterrows():
        if isinstance(group, str) and group in frame.columns and r[group] != last:
            last = r[group]
            if cell(last):
                body.append(cell(last))
        body.append([cell(r[c]) for c in cols])
    footer = [str(f) for f in (attrs.get("footer") or [])]
    return {"columns": header, "body": body, "align": al, "footer": footer}


def latex(columns, body, align: str, footer=()) -> str:
    n = len(columns)
    out = [r"\begin{tabular}{" + align + "}", r"\toprule", " & ".join(tex(c) for c in columns) + r" \\", r"\midrule"]
    for i, r in enumerate(body):
        if isinstance(r, str):
            out += ([r"\addlinespace"] if i else []) + [rf"\multicolumn{{{n}}}{{l}}{{\textit{{{tex(r)}}}}} \\"]
        else:
            out.append(" & ".join(tex(c) for c in r) + r" \\")
    out += [r"\bottomrule", r"\end{tabular}"]
    if footer:
        out += [r"\par\smallskip{\footnotesize " + "\n".join(tex(f) + r"\par" for f in footer) + "}"]
    return "\n".join(out) + "\n"


class Cell(Text):
    def __init__(self, *args, **kw) -> None:
        super().__init__(*args, **kw)
        self.set_in_layout(False)

    def draw(self, renderer) -> None:
        import matplotlib as mpl_
        with mpl_.rc_context({"text.hinting": "no_hinting"}):
            super().draw(renderer)


class Measure:
    def __init__(self, scale: float = 1.0) -> None:
        from matplotlib.figure import Figure
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        self.figure = Figure(figsize=(4, 1))
        FigureCanvasAgg(self.figure)
        self.renderer = self.figure.canvas.get_renderer()
        self.scale = scale

    def __call__(self, text: str, size: float = SIZE, italic: bool = False) -> float:
        import matplotlib as mpl_
        with mpl_.rc_context({"text.hinting": "no_hinting"}):
            t = self.figure.text(0, 0, mpl(text), fontsize=size * self.scale, style="italic" if italic else "normal")
            w = t.get_window_extent(self.renderer).width / self.figure.dpi
            t.remove()
        return w


def geometry(tab: dict[str, Any], scale: float = 1.0) -> dict[str, Any]:
    extent = Measure(scale)
    cells = [r for r in tab["body"] if not isinstance(r, str)]
    widths = [max(extent(c) for c in col) for col in zip(tab["columns"], *cells)]
    pad = PAD * scale
    left = [sum(widths[:i]) + i * pad for i in range(len(widths))]
    total = left[-1] + widths[-1]
    lines = [ln for f in tab["footer"] for ln in wrap(f, total, lambda t: extent(t, SIZE - FOOT))]
    groups = sum(isinstance(r, str) for r in tab["body"])
    row, gap = ROW * scale, GAP * scale
    height = row * (1 + len(tab["body"])) + gap * (3 + groups) + row * 0.9 * len(lines)
    return {"widths": widths, "left": left, "total": total, "lines": lines, "height": height, "row": row,
            "gap": gap, "scale": scale}


def fitted(tab: dict[str, Any], width: float) -> dict[str, Any]:
    g = geometry(tab)
    if g["total"] > width:
        g = geometry(tab, width / g["total"] * 0.995)
    return g


class Table(Kind):
    name = "table"
    aliases = {"tabular": {}}
    fields = (FieldSpec("sort", raw), FieldSpec("groups", raw), FieldSpec("width", V.number))

    def head(self, raw_head: str, span) -> dict[str, Any]:
        cols = [c.strip() for c in V.split_top(raw_head, ",") if c.strip()] if raw_head else []
        return {"columns": cols}

    def needs(self, plan) -> Needs:
        try:
            g = fitted(content(plan), 6.2 - EDGE)
            return Needs(aspect=g["height"] / min(g["total"], 6.2 - EDGE))
        except Exception:
            return Needs()

    def draw(self, ctx) -> None:
        ax = ctx.ax
        tab = content(ctx.plan)
        if not tab["columns"]:
            ctx.warn("table: no columns")
            return
        L = getattr(ax.figure, "figgleton", None)
        width = (L.width if L is not None else ax.figure.get_size_inches()[0]) - EDGE
        g = fitted(tab, width)
        if L is not None:
            from ..layout.grid import explicit_width
            if explicit_width(L.plan) is None and g["total"] < width:
                width = g["total"]
                L.width = width + EDGE
            L.aspect = g["height"] / width
        for s in ax.spines.values():
            s.set_visible(False)
        ax.set_xticks([])
        ax.set_yticks([])
        ax.patch.set_alpha(0.0)
        origin = ax.figure.dpi_scale_trans + ScaledTranslation(0.5, 1.0, ax.transAxes)
        ink = ctx.theme.color("ink")
        size = SIZE * g["scale"]
        x0 = -g["total"] / 2.0
        row, gap = g["row"], g["gap"]
        y = 0.0

        def rule(kind: str) -> None:
            ax.add_artist(Line2D([x0, x0 + g["total"]], [y, y], lw=RULE[kind], color=ink, clip_on=False,
                                 solid_capstyle="butt", transform=origin))

        def text_row(texts, italic: bool = False) -> None:
            for t, x, w, a in zip(texts, g["left"], g["widths"], tab["align"]):
                ha = {"l": "left", "r": "right", "c": "center"}.get(a, "left")
                xx = {"l": x, "r": x + w, "c": x + w / 2}.get(a, x)
                ax.add_artist(Cell(x0 + xx, y - row / 2, mpl(t), transform=origin, ha=ha, va="center",
                                   fontsize=size, style="italic" if italic else "normal", color=ink, clip_on=False))

        ax.add_artist(Rectangle((x0, -g["height"]), g["total"], g["height"], fill=False, lw=0, transform=origin,
                                clip_on=False))
        rule("top")
        y -= gap
        text_row(tab["columns"])
        y -= row + gap / 2
        rule("mid")
        y -= gap / 2
        for i, r in enumerate(tab["body"]):
            if isinstance(r, str):
                y -= gap if i else 0
                text_row([r], italic=True)
            else:
                text_row(r)
            y -= row
        y -= gap / 2
        rule("bottom")
        y -= gap
        for f in g["lines"]:
            ax.add_artist(Cell(x0, y - row * 0.45, mpl(f), transform=origin, ha="left", va="center",
                               fontsize=(SIZE - FOOT) * g["scale"], color=FOOT_COLOR, clip_on=False))
            y -= row * 0.9
        ctx.figure.meta["table"] = {"columns": tab["columns"], "rows": len(tab["body"])}

    def extras(self, plan) -> list:
        panels = [p for p in plan.panels if p.kind in ("table", "tabular")]
        if not panels:
            return []
        tab = content(panels[0])
        text = latex(tab["columns"], tab["body"], tab["align"], tab["footer"])
        return [(".tex", lambda fctx=None, t=text: t)]


register(Table())
