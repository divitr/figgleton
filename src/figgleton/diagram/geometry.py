from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np

from ..kinds.base import FieldSpec, Kind, Needs
from ..spec import values as V
from . import ink
from .kinds import canvas, pt, quoted, unquote
from .scene import stage

TEXT_SIZE = 6.5
SYMBOL_SIZE = 7.5
NOTE_SIZE = 7.0
MUTED = ink.GRAY
SOFT = "#9A9A9A"
DOT = 3.2
ROLES = ("ours", "prior", "reference", "measured", "accent")
LS = {"dashed": (0, (3, 2)), "dotted": (0, (1, 1.6)), "solid": "-", "--": (0, (3, 2)), ":": (0, (1, 1.6)),
      "-": "-", "-.": "-."}
FUNCS = {name: getattr(np, name) for name in ("sin", "cos", "tan", "exp", "log", "log10", "sqrt", "abs", "tanh",
                                               "arctan", "arcsin", "arccos", "sinh", "cosh", "minimum", "maximum",
                                               "where", "clip")}
FUNCS.update({"pi": np.pi, "e": np.e, "np": np})
STYLE_WORDS = {"muted", "ink", "tint", "dashed", "dotted", "solid", "open", "filled", "nohead", "halo", "italic",
               "bold", "dot", "left", "right", "center", "above", "below"} | set(ROLES)
VALUE_WORDS = {"lw", "size", "alpha", "offset", "over", "at", "z"}


@dataclass
class Style:
    color: Any = None
    ls: Any = "-"
    lw: float | None = None
    size: float | None = None
    alpha: float | None = None
    filled: bool | None = None
    head: bool = True
    halo: bool = False
    italic: bool = False
    bold: bool = False
    z: float | None = None


def style_of(ws: list[str], palette: Callable[[str], Any]) -> Style:
    st = Style()
    i = 0
    while i < len(ws):
        w = ws[i]
        lw = w.lower()
        if lw in ("lw", "size", "alpha", "z") and i + 1 < len(ws):
            setattr(st, lw, float(ws[i + 1]))
            i += 2
            continue
        if lw in LS:
            st.ls = LS[lw]
        elif lw == "open":
            st.filled = False
        elif lw == "filled":
            st.filled = True
        elif lw == "nohead":
            st.head = False
        elif lw == "halo":
            st.halo = True
        elif lw == "italic":
            st.italic = True
        elif lw == "bold":
            st.bold = True
        elif quoted(w) and unquote(w).startswith("#"):
            st.color = unquote(w)
        elif w.startswith("#") or lw in ("muted", "ink", "tint") or lw in ROLES:
            st.color = palette(w)
        i += 1
    return st


class Curve:
    def __init__(self, name: str, expr: str, over: tuple[float, float] | None, style: Style, scope: "Geometry") -> None:
        self.name = name
        self.expr = expr
        self.over = over
        self.style = style
        self.scope = scope

    def __call__(self, x: Any) -> np.ndarray:
        return self.scope.evaluate(self.expr, x)

    def xs(self, n: int = 600) -> np.ndarray:
        lo, hi = self.over if self.over else self.scope.xlim
        return np.linspace(lo, hi, n)


def coord_pair(ws: list[str], i: int) -> tuple[tuple[str, str], int]:
    a = ws[i]
    j = i + 1
    if j < len(ws) and ws[j] == ",":
        j += 1
    return (a, ws[j]), j + 1


def split_coords(raw: str) -> tuple[str, str]:
    parts = V.split_top(raw, ",")
    return parts[0].strip(), parts[1].strip()


@dataclass
class Step:
    op: str
    to: tuple[str, str] | None = None
    text: str | None = None
    side: str | None = None
    at: tuple[str, str] | None = None
    dot: bool = False
    along: str | None = None
    start: float = 0.0
    stop: float = 0.0
    step: float = -2.0
    offset: float = 0.0
    style: list[str] = field(default_factory=list)


def tail(raw: str, op: str) -> str:
    return raw.strip()[len(op):].strip()


def parse_step(stmt) -> Step:
    raw = stmt.raw.strip().rstrip(":")
    ws = list(stmt.words)
    op = ws[0]
    st = Step(op)
    if op == "ladder":
        m = re.match(r"ladder\s+along\s+(\w+)\s+from\s+(\S+)\s+to\s+(\S+)(.*)$", raw)
        if not m:
            raise ValueError(f"cannot read {raw!r}")
        st.along, st.start, st.stop = m.group(1), float(m.group(2)), float(m.group(3))
        rest = m.group(4)
    else:
        m = re.match(rf"{op}\s+to\s+(.*)$", raw)
        if not m:
            raise ValueError(f"cannot read {raw!r}")
        rest = m.group(1)
        coords, rest = coords_prefix(rest)
        st.to = coords
    read_options(st, rest)
    return st


def coords_prefix(s: str) -> tuple[tuple[str, str], str]:
    toks = V.tokens(s)
    cut = len(toks)
    for k, t in enumerate(toks):
        if quoted(t) or t in STYLE_WORDS or t in VALUE_WORDS or t == "step":
            cut = k
            break
    head = s
    if cut < len(toks):
        idx = s.find(toks[cut])
        head, s = s[:idx], s[idx:]
    else:
        s = ""
    return split_coords(head), s


def read_options(st: Step, rest: str) -> None:
    toks = V.tokens(rest)
    i = 0
    while i < len(toks):
        t = toks[i]
        if quoted(t):
            st.text = unquote(t)
        elif t == "step":
            st.step = float(toks[i + 1])
            i += 1
        elif t == "offset":
            st.offset = float(toks[i + 1])
            i += 1
        elif t == "at":
            (a, b), j = coord_pair(toks, i + 1)
            st.at = (a, b)
            i = j - 1
        elif t == "dot":
            st.dot = True
        elif t in ("left", "right", "above", "below"):
            st.side = t
        else:
            st.style.append(t)
        i += 1


class Geometry:
    def __init__(self, ctx) -> None:
        self.ctx = ctx
        self.ax = ctx.ax
        self.curves: dict[str, Curve] = {}
        self.colors: dict[str, Any] = {}
        token = ctx.option("color")
        self.hue = None
        if token:
            try:
                self.hue = stage(str(token), ctx.theme)
            except KeyError:
                self.hue = None
        self.ink = self.hue.ink if self.hue else ink.paint(self.ax, str(token) if token else "ink")
        self.tint = self.hue.tint if self.hue else "#EEEEEE"
        xl = span(ctx.option("xlim"))
        yl = span(ctx.option("ylim"))
        self.xlim = xl or (0.0, 1.0)
        self.ylim = yl or (0.0, 1.0)

    def palette(self, w: str) -> Any:
        w = unquote(w)
        if w.startswith("#"):
            return ink.paint(self.ax, w)
        if w == "ink":
            return self.ink
        if w == "tint":
            return self.tint
        if w == "muted":
            return ink.paint(self.ax, MUTED)
        if w in ROLES:
            return self.ctx.theme.color(w)
        return ink.paint(self.ax, w)

    def namespace(self, x: Any) -> dict[str, Any]:
        ns: dict[str, Any] = dict(FUNCS)
        ns["x"] = x
        for name, c in self.curves.items():
            ns[name] = Lazy(c, x)
        return ns

    def evaluate(self, expr: str, x: Any) -> Any:
        xv = np.asarray(x, float)
        ns = self.namespace(xv)
        out = eval(expr, {"__builtins__": {}}, ns)
        if isinstance(out, Lazy):
            out = out.value()
        return np.broadcast_to(np.asarray(out, float), xv.shape) if np.ndim(xv) else float(np.asarray(out, float))

    def point(self, pair: tuple[str, str]) -> np.ndarray:
        x = float(self.evaluate(pair[0], 0.0))
        y = float(self.evaluate(pair[1], x))
        return np.array([x, y])

    def run(self) -> None:
        ctx = self.ctx
        for s in ctx.plan.spec.statements:
            if not s.words:
                continue
            try:
                self.statement(s)
            except Exception as exc:
                ctx.warn(f"geometry: {s.raw.strip()!r}: {type(exc).__name__}: {exc}")

    def statement(self, s) -> None:
        op = s.words[0]
        fn = getattr(self, "do_" + op, None)
        if fn is None:
            if len(s.words) == 1:
                return
            raise ValueError(f"unknown statement {op!r}")
        fn(s)

    def do_curve(self, s) -> None:
        m = re.match(r"curve\s+(\w+)\s*=\s*(.*)$", s.raw.strip())
        name, rest = m.group(1), m.group(2)
        toks = rest.split()
        over = None
        style: list[str] = []
        if " over " in f" {rest} ":
            k = toks.index("over")
            over = V.parse_range(toks[k + 1])
            style = toks[k + 2:]
            toks = toks[:k]
        else:
            while toks and (toks[-1].lower() in STYLE_WORDS or toks[-1].startswith("#") or toks[-1].startswith('"#')
                            or (len(toks) >= 2 and toks[-2] in ("lw", "alpha", "z"))):
                if len(toks) >= 2 and toks[-2] in ("lw", "alpha", "z"):
                    style = toks[-2:] + style
                    toks = toks[:-2]
                else:
                    style = toks[-1:] + style
                    toks = toks[:-1]
        st = style_of(style, self.palette)
        c = Curve(name, " ".join(toks), over, st, self)
        self.curves[name] = c
        color = st.color if st.color is not None else ink.paint(self.ax, MUTED)
        self.colors[name] = color
        xs = c.xs()
        lw = st.lw if st.lw is not None else (0.9 if st.ls == "-" else 0.7)
        art = self.ax.plot(xs, c(xs), color=color, lw=lw, ls=st.ls, zorder=st.z or 1, solid_capstyle="round")
        if st.alpha is not None:
            art[0].set_alpha(st.alpha)

    def do_fill(self, s) -> None:
        ws = list(s.words)
        how = ws[1]
        style = style_of(ws[3:] if how in ("below", "above") else ws[4:], self.palette)
        color = ink.paint(self.ax, style.color or "#F1F1F1")
        if how == "between":
            a, b = self.curves[ws[2]], self.curves[ws[3]]
            xs = a.xs()
            lo, hi = a(xs), b(xs)
        else:
            c = self.curves[ws[2]]
            xs = c.xs()
            y = c(xs)
            edge = self.ylim[0] if how == "below" else self.ylim[1]
            lo, hi = (np.full_like(xs, edge), y) if how == "below" else (y, np.full_like(xs, edge))
        self.ax.fill_between(xs, lo, hi, color=color, lw=0, zorder=0, alpha=style.alpha)

    def do_band(self, s) -> None:
        ws = list(s.words)
        axis = ws[1]
        lo, hi = V.parse_range(ws[2])
        style = style_of(ws[3:], self.palette)
        color = ink.paint(self.ax, style.color or self.tint)
        fn = self.ax.axhspan if axis == "y" else self.ax.axvspan
        fn(lo, hi, color=color, lw=0, zorder=0, alpha=style.alpha)

    def do_text(self, s) -> None:
        ws = list(s.words)
        if len(ws) > 1 and ws[1] == "along":
            name = ws[2]
            text = unquote(ws[3])
            i = 4
            at, align, offset, rest = None, "center", 0.0, []
            while i < len(ws):
                w = ws[i]
                if w == "at":
                    at = float(ws[i + 1])
                    i += 2
                    continue
                if w == "offset":
                    offset = pt(ws[i + 1])
                    i += 2
                    continue
                if w in ("left", "right", "center"):
                    align = w
                else:
                    rest.append(w)
                i += 1
            st = style_of(rest, self.palette)
            color = st.color if st.color is not None else self.colors.get(name, ink.paint(self.ax, MUTED))
            size = st.size or (TEXT_SIZE if len(text) > 6 else NOTE_SIZE)
            curve = self.curves[name]
            ink.curved_text(self.ax, lambda x, c=curve: c(x), text, x=at, align=align, offset=offset, size=size,
                            color=color)
            return
        text = unquote(ws[1])
        i = 2
        xy = None
        ha, rest = "left", []
        while i < len(ws):
            w = ws[i]
            if w == "at":
                pair, i = coord_pair(ws, i + 1)
                xy = self.point(pair)
                continue
            if w in ("left", "right", "center"):
                ha = w
            else:
                rest.append(w)
            i += 1
        st = style_of(rest, self.palette)
        color = st.color if st.color is not None else self.ink
        if color == ink.paint(self.ax, MUTED) and "muted" in rest:
            color = ink.paint(self.ax, SOFT)
        kw = {"style": "italic"} if st.italic else {}
        if st.bold:
            kw["weight"] = "bold"
        ink.label(self.ax, tuple(xy), text, color, st.size or TEXT_SIZE, ha=ha, va="center", **kw)

    def do_path(self, s) -> None:
        m = re.match(r"path\s+(\w+)\s+from\s+(.*)$", s.raw.strip().rstrip(":"))
        (a, b), rest = coords_prefix(m.group(2))
        head = Step("start", text=None)
        read_options(head, rest)
        start = self.point((a, b))
        cur = start
        last = None
        for b_ in s.body:
            if not hasattr(b_, "words") or not b_.words:
                continue
            st = parse_step(b_)
            cur, last = self.step(cur, st)
        if head.dot:
            ink.dot(self.ax, tuple(start), DOT, self.ink, z=7)
        if head.text:
            side = head.side or "left"
            dx = -3.0 if side == "left" else 3.0
            ink.label(self.ax, tuple(start), head.text, ink.TEXT, NOTE_SIZE, dx=dx, dy=3.0,
                      ha="right" if side == "left" else "left", va="bottom")

    def seg_label(self, a: np.ndarray, b: np.ndarray, st: Step) -> None:
        if not st.text:
            return
        size = SYMBOL_SIZE if st.text.startswith("$") and st.text.endswith("$") and st.text.count("$") == 2 \
            and len(st.text) <= 6 else TEXT_SIZE
        if st.at is not None:
            xy = self.point(st.at)
            ink.label(self.ax, tuple(xy), st.text, self.ink, size, ha="left", va="center")
            return
        m = 0.5 * (a + b)
        side = st.side or "right"
        dx = {"left": -3.0, "right": 3.0}.get(side, 0.0)
        dy = {"above": 3.0, "below": -3.0}.get(side, 0.0)
        ha = {"left": "right", "right": "left"}.get(side, "center")
        va = {"above": "bottom", "below": "top"}.get(side, "center")
        ink.label(self.ax, tuple(m), st.text, self.ink, size, dx=dx, dy=dy, ha=ha, va=va)

    def photon(self, a, b, waves: int | None = None) -> None:
        ink.photon(self.ax, tuple(a), tuple(b), self.ink, lw=0.8, amp=1.4, wavelength=4.2, waves=waves, taper=0.3,
                   head=(5.0, 1.8), z=5)

    def step(self, cur: np.ndarray, st: Step) -> tuple[np.ndarray, Any]:
        if st.op == "ladder":
            c = self.curves[st.along]
            j = st.start
            sgn = np.sign(st.stop - st.start) or -1.0
            step = abs(st.step) * sgn
            a = np.array([j, float(c(j)) + st.offset])
            first = a.copy()
            while (st.stop - j) * sgn > 1e-9:
                j2 = j + step
                if (j2 - st.stop) * sgn > 1e-9:
                    j2 = st.stop
                b = np.array([j2, float(c(j2)) + st.offset])
                self.photon(a, b, waves=2)
                a, j = b, j2
            self.seg_label(first, a, st)
            return a, None
        b = self.point(st.to)
        if st.op == "arrow":
            ink.arrow(self.ax, tuple(cur), tuple(b), self.ink, lw=0.9, head=(3.9, 1.8))
        elif st.op == "photon":
            self.photon(cur, b)
        elif st.op == "line":
            ink.line(self.ax, [tuple(cur), tuple(b)], self.ink, 0.9)
        if st.dot:
            ink.dot(self.ax, tuple(b), 3.0, self.ink, z=7)
        self.seg_label(cur, b, st)
        return b, None

    def rows(self, s) -> tuple[Any, list[str]]:
        m = re.search(r"\bfrom\s+(\S+)(.*)$", s.raw.strip())
        name, rest = m.group(1), m.group(2).strip()
        ds = self.ctx.data(name) if name in self.ctx.plan.data else self.load(name)
        frame = ds.frame
        if rest.startswith("where"):
            stops = "|".join(sorted(STYLE_WORDS | {"lw", "size", "alpha", "z"}))
            w = re.match(rf"where\s+(.+?)(?=\s+(?:(?:{stops})\b|#)|\s*$)(.*)$", rest)
            expr, rest = w.group(1).strip(), w.group(2)
            frame = frame[frame.eval(expr)]
            q = re.match(r"\s*(\w+)\s*==\s*[\"']?([^\"']+)[\"']?\s*$", expr)
            if q:
                self.pending = q.group(2)
        return frame, V.tokens(rest)

    def load(self, name: str) -> Any:
        from ..data.store import load
        main = next(iter(self.ctx.plan.data.values()), None)
        if main is not None and main.source:
            from pathlib import Path
            return load(name, Path(main.source).parent)
        from .custom import figs_dir
        base = figs_dir(self.ctx)
        return load(name, base / "data")

    def do_point(self, s) -> None:
        ws = list(s.words)
        name = ws[1]
        pair, i = coord_pair(ws, ws.index("at") + 1)
        st = style_of(ws[i:], self.palette)
        self.colors[name] = st.color or self.ink
        self.marker(np.array([self.point(pair)]), st)

    def do_points(self, s) -> None:
        ws = list(s.words)
        self.pending = None
        frame, rest = self.rows(s)
        st = style_of(rest, self.palette)
        self.register(ws[1], st.color or self.ink)
        self.marker(np.column_stack([frame["x"].to_numpy(float), frame["y"].to_numpy(float)]), st)

    def register(self, name: str, color: Any) -> None:
        self.colors[name] = color
        if getattr(self, "pending", None):
            self.colors[self.pending] = color

    def marker(self, P: np.ndarray, st: Style) -> None:
        color = st.color or self.ink
        size = st.size or 30.0
        d = float(np.sqrt(size))
        filled = st.filled is not False
        for p in P:
            if filled:
                ink.dot(self.ax, tuple(p), d, color, z=st.z or 10)
            else:
                ink.blob(self.ax, tuple(p), r_pt=d / 2, color=color, face="white", lw=st.lw or 1.6, z=st.z or 8)

    def do_arrows(self, s) -> None:
        ws = list(s.words)
        self.pending = None
        frame, rest = self.rows(s)
        st = style_of(rest, self.palette)
        color = st.color or self.ink
        self.register(ws[1], color)
        for _, r in frame.iterrows():
            lw = st.lw if st.lw is not None else float(r["lw"]) if "lw" in r and r["lw"] == r["lw"] else 0.9
            alpha = st.alpha if st.alpha is not None else (float(r["alpha"]) if "alpha" in r else None)
            head = st.head and bool(r["head"]) if "head" in r else st.head
            ls = st.ls if st.ls != "-" else LS.get(str(r["ls"]), "-") if "ls" in r else "-"
            z = st.z or (float(r["z"]) if "z" in r else 5)
            a, b = (float(r["x0"]), float(r["y0"])), (float(r["x1"]), float(r["y1"]))
            if head:
                hl = float(r["head_length"]) if "head_length" in r else 3.0 + 1.0 * lw
                hw = float(r["head_width"]) if "head_width" in r else hl * 0.42
                ink.arrow(self.ax, a, b, color, lw=lw, ls=ls, head=(hl, hw), alpha=alpha, z=z)
            else:
                ink.line(self.ax, [a, b], color, lw, ls=ls, alpha=alpha, z=z)

    def label_color(self, name: Any) -> Any:
        n = str(name)
        if n in self.colors:
            return self.colors[n]
        if n in ("label", "text", "ink"):
            return ink.TEXT if self.hue else "#222222"
        try:
            return self.palette(n)
        except Exception:
            return "#222222"

    def do_labels(self, s) -> None:
        ws = list(s.words)
        frame, rest = self.rows(s)
        halo = "halo" in rest
        for _, r in frame.iterrows():
            size = float(r["fontsize"]) if "fontsize" in r else TEXT_SIZE
            color = self.label_color(r["color"]) if "color" in r else self.ink
            ha = str(r["ha"]) if "ha" in r else "left"
            va = str(r["va"]) if "va" in r else "baseline"
            xy = (float(r["x"]), float(r["y"]))
            if halo:
                ink.halo_text(self.ax, xy, str(r["text"]), color, size, halo="white", halo_pt=2.5, box=True, ha=ha,
                              va=va, z=12)
            else:
                ink.label(self.ax, xy, str(r["text"]), color, size, ha=ha, va=va, z=12)


class Lazy:
    def __init__(self, curve: Curve, x: Any) -> None:
        self.curve = curve
        self.x = x

    def value(self) -> Any:
        return self.curve(self.x)

    def __call__(self, x: Any) -> Any:
        return self.curve(x)

    def __add__(self, o): return self.value() + val(o)
    def __radd__(self, o): return val(o) + self.value()
    def __sub__(self, o): return self.value() - val(o)
    def __rsub__(self, o): return val(o) - self.value()
    def __mul__(self, o): return self.value() * val(o)
    def __rmul__(self, o): return val(o) * self.value()
    def __truediv__(self, o): return self.value() / val(o)
    def __rtruediv__(self, o): return val(o) / self.value()
    def __pow__(self, o): return self.value() ** val(o)
    def __neg__(self): return -self.value()
    def __array__(self, dtype=None, copy=None): return np.asarray(self.value(), dtype=dtype)


def val(o: Any) -> Any:
    return o.value() if isinstance(o, Lazy) else o


def span(v: Any) -> tuple[float, float] | None:
    if v is None:
        return None
    if isinstance(v, dict):
        v = v.get("*")
    if isinstance(v, (list, tuple)) and len(v) == 2:
        return float(v[0]), float(v[1])
    if isinstance(v, str):
        try:
            return V.parse_range(v)
        except ValueError:
            return None
    return None


def axes(ctx, geo: Geometry) -> None:
    ax = ctx.ax
    flags = ctx.plan.spec.flags() | {k for k, v in ctx.plan.options.items() if v is True}
    ax.set_xlim(*geo.xlim)
    ax.set_ylim(*geo.ylim)
    if "equal" in flags:
        ax.set_aspect("equal", adjustable="datalim")
    if "noaxis" in flags:
        ax.set_axis_off()
        return
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    if "noticks" in flags:
        ax.set_xticks([])
        ax.set_yticks([])
    for axis in ("x", "y"):
        lab = ctx.option(axis + "label")
        if isinstance(lab, dict):
            lab = lab.get("*")
        if lab:
            (ax.set_xlabel if axis == "x" else ax.set_ylabel)(unquote(str(lab)))


class GeometryKind(Kind):
    name = "geometry"
    statements = True
    fields = (FieldSpec("canvas"), FieldSpec("unit"))

    def head(self, raw: str, span_) -> dict[str, Any]:
        return {}

    def needs(self, plan) -> Needs:
        from ..context import PanelContext
        pc = PanelContext(None, plan, None, None)
        flags = plan.spec.flags()
        if "equal" in flags:
            xl, yl = span(pc.option("xlim")), span(pc.option("ylim"))
            if xl and yl and xl[1] > xl[0]:
                return Needs(aspect=(yl[1] - yl[0]) / (xl[1] - xl[0]), equal=True)
        return Needs()

    def draw(self, ctx) -> None:
        canvas(ctx, ctx.option("canvas"))
        geo = Geometry(ctx)
        ink.set_theme(ctx.ax, ctx.theme)
        axes(ctx, geo)
        geo.run()
        ctx.ax.set_xlim(*geo.xlim)
        ctx.ax.set_ylim(*geo.ylim)
        from ..kinds.common import glyphs
        glyphs(ctx)


KIND = GeometryKind()

__all__ = ["KIND", "GeometryKind", "Geometry", "Curve", "Style", "style_of"]
