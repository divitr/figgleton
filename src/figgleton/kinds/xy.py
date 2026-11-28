from __future__ import annotations

import re
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from .. import marks
from ..context import HandleSpec, LegendEntry
from ..spec import values as V
from . import common as C
from .base import FieldSpec, Kind, Needs, register

FROM = re.compile(r"\sfrom\s+([A-Za-z_][\w.\-]*)\s*$")
LINES = ("line", "step", "linepoint")
POINTS = ("points", "dots", "errorbar", "bars", "whisker")
FILL_ALPHA = 0.16
OUTLINE = "#5A5A5A"
SECOND_Z = 4.0
RANK = {"ours": 0, "prior": 1, "theory": 2, "measured": 3, "second": 4, "excluded": 5, "reference": 6}
EDGE = 1.0


def raw(f) -> str:
    return f.raw.strip()


@dataclass
class Entry:
    key: Any
    label: str
    role: str
    layer: str | None
    order: float
    marks: dict[str, Any] = field(default_factory=dict)
    sub: Any = None


def token_color(ctx, v: Any) -> str:
    s = C.unquote(str(v)).strip()
    if s.startswith(("mode.", "stage.")):
        return ctx.theme.resolve_color(s)
    return ctx.theme.color(s)


BOX_EDGE = "#bbbbbb"


def is_boxed(raw) -> bool:
    return isinstance(raw, str) and "boxed" in [t for t in V.tokens(raw) if not C.quoted(t)]


@contextmanager
def boxed_notes(ctx):
    raws = ctx.option("note")
    items = raws if isinstance(raws, list) else ([raws] if isinstance(raws, str) else [])
    boxed = [r for r in items if is_boxed(r)]
    if not boxed:
        yield
        return
    had = "note" in ctx.plan.options
    saved = ctx.plan.options.get("note")
    rest = [r for r in items if not is_boxed(r)]
    if rest:
        ctx.plan.options["note"] = rest if len(rest) > 1 else rest[0]
    else:
        ctx.plan.options.pop("note", None)
    try:
        for r in boxed:
            box_note(ctx, r)
        yield
    finally:
        if had:
            ctx.plan.options["note"] = saved


def box_note(ctx, raw: str):
    from ..layout.corners import normal
    corner, lines, _ = C.parse_note(ctx, raw)
    corner = normal(corner) or "upper left"
    parts = [(p, layer) for t, layer in lines for p in str(t).split("\n") if p.strip()]
    if not parts:
        return None
    ctx.note(parts, corner)
    ctx.notes[-1].box = True
    return ctx.notes[-1]


SPREAD_GAP = 1.0


def spread(ax, arts, base) -> None:
    for a, b in zip(arts, base):
        a.xyann = b
    renderer = ax.figure.canvas.get_renderer()
    pt = ax.figure.dpi / 72.0
    boxes = []
    for a in arts:
        try:
            boxes.append((a, a.get_window_extent(renderer)))
        except Exception:
            continue
    boxes.sort(key=lambda ab: (ab[1].y0 + ab[1].y1) / 2.0)
    for k in range(1, len(boxes)):
        a, bb = boxes[k]
        _, prev = boxes[k - 1]
        if bb.x0 >= prev.x1 or bb.x1 <= prev.x0:
            continue
        need = prev.y1 + SPREAD_GAP * pt - bb.y0
        if need > 0:
            x, y = a.xyann
            a.xyann = (x, y + need / pt)
            boxes[k] = (a, bb.translated(0, need))


def spread_later(ax, arts) -> None:
    if len(arts) < 2:
        return
    base = [tuple(a.xyann) for a in arts]
    lay = getattr(ax.figure, "figgleton", None)
    if lay is None:
        spread(ax, arts, base)
        return
    lay.hooks.append(lambda _l: spread(ax, arts, base))


def ordered_levels(ds, col) -> list:
    if col is None or isinstance(col, list) or not ds.has(col):
        return []
    return list(ds.levels(col))


def positive(ax, axis: str, v: np.ndarray) -> np.ndarray:
    scale = ax.get_yscale() if axis == "y" else ax.get_xscale()
    if scale == "log":
        v = np.where(v > 0, v, np.nan)
    return v


class XY(Kind):
    name = "xy"
    aliases = {"overlay": {}, "sweep": {}, "series": {}, "curve": {}, "cumulative": {}, "learning": {},
               "kde": {"kde": True}, "hist": {"step": True}, "step": {"step": True}, "stacked": {"stacked": True}}
    fields = (
        FieldSpec("group", raw),
        FieldSpec("fill", raw),
        FieldSpec("form-labels", raw),
        FieldSpec("measured-entry", raw),
        FieldSpec("stack-label", raw),
        FieldSpec("palette", V.items),
    )

    def factor_color(self, ctx, i: int) -> str:
        pal = ctx.option("palette")
        if isinstance(pal, list) and pal:
            return ctx.theme.resolve_color(C.unquote(str(pal[i % len(pal)])).strip())
        return ctx.theme.categorical(i)

    def expand(self, panel, options: dict, data: dict) -> list[dict[str, Any]]:
        y = options.get("y")
        if isinstance(y, dict):
            options["y@"] = {C.unquote(k): v for k, v in y.items() if k != "*"}
            base = y.get("*")
            options["y"] = base if isinstance(base, list) else ([base] if base else [])
        x = options.get("x")
        if isinstance(x, dict):
            options["x@"] = {C.unquote(k): v for k, v in x.items() if k != "*"}
        wanted = set()
        for k, v in options.items():
            for s in (v if isinstance(v, list) else list(v.values()) if isinstance(v, dict) else [v]):
                if isinstance(s, str):
                    m = FROM.search(s)
                    if m:
                        wanted.add(m.group(1))
        for k in ("top-axis", "frame"):
            v = options.get(k)
            for s in (list(v.values()) if isinstance(v, dict) else [v]):
                if isinstance(s, str) and s.strip():
                    wanted.add(V.tokens(s)[0])
        main = data.get("main")
        root = Path(main.source).parent if main is not None and main.source else None
        if root is not None:
            from ..data.store import load
            for name in sorted(wanted):
                if name in data:
                    continue
                try:
                    data[name] = load(name, root)
                except Exception:
                    pass
        return [{}]

    def needs(self, plan) -> Needs:
        return Needs(top_axis=plan.options.get("top-axis") is not None)

    def column(self, ctx, axis: str, dataset: str, default):
        m = ctx.plan.options.get(axis + "@") or {}
        v = m.get(dataset)
        if isinstance(v, list):
            v = v[0] if v else None
        return default if v is None else str(v)

    def names(self, ctx) -> list[str]:
        given = ctx.option("data")
        main = ctx.plan.data.get("main")
        if isinstance(given, str):
            given = [given]
        if not given:
            return [main.name] if main is not None else []
        return [n for n in given if n in ctx.plan.data]

    def draw(self, ctx) -> None:
        self.ctx = ctx
        ctx.curves = {}
        x = ctx.option("x")
        ys = ctx.option("y") or []
        if isinstance(ys, str):
            ys = [ys]
        y = ctx.plan.keys.get("y") or (ys[0] if ys else None)
        if x is None or y is None:
            ctx.warn("xy needs 'x -> y'")
            return
        C.scales(ctx)
        self.entries: dict[str, Entry] = {}
        self.flagged: dict[str, Any] = {}
        self.ends: list = []
        names = self.names(ctx)
        self.factor = self.color_factor(ctx, names)
        for name in names:
            ds = ctx.plan.data[name]
            xc = self.column(ctx, "x", name, x)
            yc = self.column(ctx, "y", name, y)
            if not ds.has(xc) or not ds.has(yc):
                ctx.warn(f"{name}: no column {xc if not ds.has(xc) else yc!r}")
                continue
            if ctx.option("stacked") is True:
                self.stacked(ctx, ds, xc, yc)
                continue
            self.dataset(ctx, name, ds, xc, yc)
        self.bands(ctx, names, x, y)
        self.legends(ctx)
        labels = ctx.plan.options.pop("label", None)
        try:
            with boxed_notes(ctx):
                C.finish_panel(ctx, x, y)
        finally:
            if labels is not None:
                ctx.plan.options["label"] = labels
        self.curve_labels(ctx, labels)
        self.minor(ctx)
        self.figure_labels(ctx)
        self.rotated_spans(ctx)

    def color_factor(self, ctx, names):
        col = ctx.option("color")
        if not isinstance(col, str) or not names:
            return None
        main = ctx.plan.data[names[0]]
        if not main.has(col.strip()):
            return None
        col = col.strip()
        levels: list = []
        for name in names:
            for v in ordered_levels(ctx.plan.data[name], col):
                if v not in levels:
                    levels.append(v)
        return col, levels

    def mark(self, ctx, key, form: str, flags: tuple = ()):
        k = None if key is None else str(key)
        mark, layer = C.mark_for(ctx, k, form, flags)
        if "second" in flags:
            mark = mark.with_(z=SECOND_Z)
        over = C.option_map(ctx, "color!")
        if k is not None and k in over:
            c = token_color(ctx, over[k])
            filled = mark.mfc is None or mark.mfc == mark.color
            mark = mark.with_(color=c, mec=c if mark.mec != mark.fill else mark.mec, mfc=None if filled else mark.mfc)
        ls = C.option_map(ctx, "ls!")
        if k is not None and k in ls:
            mark = mark.with_(ls={"dashed": "--", "dotted": ":", "solid": "-", "dashdot": "-."}.get(
                C.unquote(ls[k]), C.unquote(ls[k])))
        if form == "errorline":
            line, _ = C.mark_for(ctx, k, "line")
            mark = mark.with_(ls=line.ls, lw=line.lw, alpha=line.alpha)
        if form in ("errorbar", "bars") and mark.mew == 0.0:
            mark = mark.with_(mew=EDGE * ctx.theme.stretch, mec=mark.mec or mark.color)
        lw = C.option_map(ctx, "lw!")
        if k is not None and k in lw and C.number(lw[k]) is not None:
            mark = mark.with_(lw=float(C.number(lw[k])))
        return C.fixed_marks(ctx, k, mark), layer

    def default_form(self, ctx, key, sub, y) -> str:
        if ctx.option("kde") is True:
            return "line"
        role = ctx.theme.role_of(None if key is None else str(key))
        if role in ("measured", "second", "excluded"):
            return "errorbar" if sub.err(y) is not None else "points"
        return C.default_form(ctx, key, sub, y)

    def dataset(self, ctx, name, ds, x, y) -> None:
        col = C.series_column(ctx, ds)
        gcol = ctx.option("group")
        gcol = gcol.strip() if isinstance(gcol, str) and ds.has(gcol.strip()) else None
        fcol = self.factor[0] if self.factor and ds.has(self.factor[0]) else None
        for key, sub in ds.groups(col):
            if len(sub) == 0:
                continue
            if isinstance(key, tuple) and len(key) == 1:
                key = key[0]
            parts = [(None, sub)]
            if gcol:
                parts = sub.groups(gcol)
            if fcol:
                parts = [(gk, p) for _, q in parts for gk, p in q.groups(fcol)]
            for gk, part in parts:
                if len(part):
                    self.series(ctx, name, key, part, x, y, gk if fcol else None, sub)

    def label(self, ctx, key, sub, mark) -> str:
        raw = ctx.option("series-label")
        if raw is not None and "{" in str(raw) and sub is not None and len(sub):
            got = ctx.template(C.unquote(str(raw)), sub.frame.iloc[0].to_dict())
            if got and "{" not in got and str(key) not in C.option_map(ctx, "labels"):
                return got
        col = C.label_column(ctx)
        if col and sub is not None and sub.has(col):
            vals = sub.frame[col].dropna().astype(str)
            vals = vals[vals.str.strip() != ""]
            if len(vals) and str(key) not in C.option_map(ctx, "labels"):
                return str(vals.iloc[0])
        return C.series_label(ctx, key, sub.derive(sub.frame.iloc[0:0]) if sub is not None else None, mark)

    def series(self, ctx, name, key, sub, x, y, factor_value=None, whole=None) -> None:
        ax = ctx.ax
        form = C.draw_form(ctx, name, key, self.default_form(ctx, key, sub, y))
        xs = np.asarray(sub.col(x), dtype=float)
        vs = positive(ax, "y", np.asarray(sub.col(y), dtype=float))
        err = C.yerr(sub, y)
        spread = C.spread_kind(ctx, sub, y)
        mark, layer = self.mark(ctx, key, form)
        if factor_value is not None:
            i = self.factor[1].index(factor_value)
            c = self.factor_color(ctx, i)
            mark = mark.with_(color=c, mec=c if mark.mec != mark.fill else mark.mec)
        lc = (ctx, layer)
        k = str(key) if key is not None else name
        entry = self.entries.get(k)
        if entry is None:
            role = ctx.theme.role_of(k)
            entry = Entry(key, self.label(ctx, key, whole if whole is not None else sub, mark), role, layer,
                          self.rank(ctx, k, role), sub=sub)
            self.entries[k] = entry
        if form == "errorline":
            o = np.argsort(xs, kind="stable")
            marks.line(ax, xs[o], vs[o], mark, lc)
            if err is not None:
                m2 = mark.with_(marker="none", ls="none")
                marks.errorbar(ax, xs[o], vs[o], err[:, o], m2, lc)
            entry.marks.setdefault("line", mark)
            C.remember(ctx, key if key is not None else name, xs[o], vs[o], mark.color)
            return
        if form in LINES:
            o = np.argsort(xs, kind="stable")
            if form == "linepoint":
                marks.linepoint(ax, xs[o], vs[o], mark, lc)
            else:
                marks.line(ax, xs[o], vs[o], mark, lc, step="mid" if form == "step" else None)
            band = err is not None and spread in ("band", "computed")
            if band:
                marks.band(ax, xs[o], vs[o] - err[0][o], vs[o] + err[1][o], mark, lc)
            if self.filled(ctx, key):
                marks.band(ax, xs[o], np.zeros_like(vs[o]), vs[o], mark, lc, alpha=FILL_ALPHA)
                entry.marks.setdefault("band", mark)
            entry.marks.setdefault("band" if band else form if form == "linepoint" else "line", mark)
            C.remember(ctx, key if key is not None else name, xs[o], vs[o], mark.color)
            self.ends.append((xs[o], vs[o], sub))
            return
        if form in ("band", "fill"):
            o = np.argsort(xs, kind="stable")
            if err is not None:
                marks.band(ax, xs[o], vs[o] - err[0][o], vs[o] + err[1][o], mark, lc)
            else:
                marks.band(ax, xs[o], np.zeros_like(vs[o]), vs[o], mark, lc, alpha=FILL_ALPHA)
            entry.marks.setdefault("band", mark)
            return
        fl = C.flags(ctx, sub)
        plain = ~(fl["hollow"] | fl["open"] | fl["second"])
        for which, mask in (("plain", plain), ("hollow", fl["hollow"] & ~fl["open"] & ~fl["second"]),
                            ("second", fl["second"] & ~fl["open"]), ("open", fl["open"])):
            if not mask.any():
                continue
            m2 = mark
            if which != "plain":
                m2, _ = self.mark(ctx, key, form, (which,))
                if factor_value is not None:
                    m2 = m2.with_(color=mark.color, mec=mark.color)
            e2 = None if err is None else err[:, mask]
            if e2 is not None and not np.isfinite(e2).any():
                e2 = None
            if which == "open":
                marks.point(ax, xs[mask], vs[mask], m2, lc)
                self.flag(ctx, "open", m2)
                continue
            if form == "dots" or e2 is None or (form == "points" and spread is None):
                marks.point(ax, xs[mask], vs[mask], m2, lc)
                got = "points"
            elif form in ("points", "whisker") or spread in ("whisker", "computed"):
                marks.whisker(ax, xs[mask], vs[mask], e2, m2, lc)
                got = "whisker"
            else:
                marks.errorbar(ax, xs[mask], vs[mask], e2, m2, lc)
                got = "errorbar"
            if which == "plain":
                entry.marks.setdefault(got, m2)
            elif which == "second":
                entry.marks.setdefault("second:" + got, m2)
            else:
                entry.marks.setdefault("hollow:" + got, m2)
                self.flag(ctx, "hollow", m2)

    def rank(self, ctx, k: str, role) -> float:
        given = ctx.option("order")
        if isinstance(given, list) and k in [str(g) for g in given]:
            return -1000.0 + [str(g) for g in given].index(k)
        order = ctx.theme.order
        if k in order:
            return float(order.index(k))
        return 1000.0 + 100.0 * RANK.get(role, 2)

    def filled(self, ctx, key) -> bool:
        f = ctx.option("fill")
        if f is True:
            return True
        if not isinstance(f, str) or key is None:
            return False
        return str(key) in [C.unquote(s) for s in V.split_top(f, ",")]

    def flag(self, ctx, name: str, mark) -> None:
        if name in self.flagged:
            return
        _, text = C.flag_spec(ctx, name)
        if not text:
            return
        paper = ctx.theme.color("paper")
        if name == "hollow":
            muted = ctx.theme.color("muted")
            m = mark.with_(color=muted, mec=muted, mfc=paper, marker="o", alpha=1.0)
        else:
            m = mark
        self.flagged[name] = m
        scope = f"panel:{ctx.index}" if "all" in C.key_option(ctx)[1] else "figure"
        ctx.legend(LegendEntry(f"flag:{name}", text, HandleSpec("point", m.with_(label=None)), None, scope,
                               "main", 1000.0 + len(self.flagged)))

    def scope(self, ctx, entry: Entry) -> str:
        lo = C.legend_options(ctx)
        if lo["row"]:
            return f"row:{ctx.plan.row}"
        raw, words = C.key_option(ctx)
        if raw is None or raw == "none":
            return "figure"
        if "all" in words:
            return f"panel:{ctx.index}"
        if len(ctx.figure.plan.panels) == 1:
            return f"panel:{ctx.index}"
        if entry.role in ("measured", "second", "excluded") and not self.generic(entry):
            return f"panel:{ctx.index}"
        return "figure"

    def generic(self, entry: Entry) -> bool:
        return entry.role == "measured" and str(entry.label).strip().lower() in ("measured", "")

    def measured_entry(self, ctx) -> None:
        text = ctx.option("measured-entry")
        if not isinstance(text, str) or not text.strip():
            return
        for e in self.entries.values():
            if e.role != "measured":
                continue
            form, mark = self.handle(e)
            if form is None:
                continue
            ink = ctx.theme.color("measured")
            m = mark.with_(color=ink, mec=ink if mark.mec != mark.fill else mark.mec, mfc=None, label=None)
            ctx.legend(LegendEntry("measured:entry", C.unquote(text.strip()), HandleSpec(form, m), None, "figure",
                                   "main", 100.0 * RANK["measured"]))
            return

    def handle(self, entry: Entry):
        ms = entry.marks
        line = ms.get("line") or ms.get("linepoint")
        point = next((ms[f] for f in ("points", "whisker", "errorbar") if f in ms), None)
        if line is not None and point is not None:
            m = line.with_(marker=point.marker or "o", ms=point.ms, mfc=point.mfc, mec=point.mec, mew=point.mew)
            return "linepoint", m
        for f in ("errorbar", "whisker", "points", "linepoint", "line", "band"):
            if f in ms:
                return {"points": "point"}.get(f, f), ms[f]
        for f in ("second:errorbar", "second:whisker", "second:points", "hollow:errorbar", "hollow:whisker",
                  "hollow:points"):
            if f in ms:
                g = f.split(":")[1]
                return {"points": "point"}.get(g, g), ms[f]
        return None, None

    def legends(self, ctx) -> None:
        if ctx.option("nolegend") is True:
            return
        raw, _ = C.key_option(ctx)
        hide_keyed = raw == "none"
        fl = ctx.option("form-labels")
        forms = self.form_labels(fl) if isinstance(fl, str) else {}
        factor = self.factor is not None
        fopt = C.legend_options(ctx)
        fscope = "figure"
        if fopt["factor"]:
            fscope = f"panel:{ctx.index}"
        if factor:
            for i, v in enumerate(self.factor[1]):
                c = self.factor_color(ctx, i)
                m = ctx.theme.mark("ours", "line").with_(color=c, ls="-", marker=None)
                ctx.legend(LegendEntry(f"color:{v}", str(v), HandleSpec("line", m), None, fscope, "color", float(i)))
        for k, e in self.entries.items():
            form, mark = self.handle(e)
            if form is None or not e.label:
                continue
            if forms and any("{label}" in t for t in forms.values()):
                self.paired(ctx, k, e, forms)
                continue
            if forms:
                m = mark.with_(ls="-", marker=None, label=None)
                ctx.legend(LegendEntry(f"color:{k}", e.label, HandleSpec("line", m), e.layer, "figure", "color",
                                       e.order))
                continue
            if factor:
                ink = ctx.theme.color("muted")
                m = mark.with_(color=ink, mec=ink if mark.mec != mark.fill else mark.mec, mfc=None if
                               mark.mfc in (None, mark.color) else mark.mfc, label=None)
                ctx.legend(LegendEntry(f"marker:{k}", e.label, HandleSpec(form, m), e.layer, fscope, "marker",
                                       1000.0 + e.order))
                continue
            scope = self.scope(ctx, e)
            if hide_keyed and e.role in ("measured", "second", "excluded") and not self.generic(e):
                continue
            key = k if scope == "figure" else f"{scope}:{k}"
            ctx.legend(LegendEntry(key, e.label, HandleSpec(form, mark.with_(label=None)), e.layer, scope, "main",
                                   e.order))
        self.measured_entry(ctx)
        if forms and not any("{label}" in t for t in forms.values()):
            ink = ctx.theme.color("ink")
            for i, (f, text) in enumerate(forms.items()):
                tf = C.HANDLE_FORM.get(f, f)
                base = ctx.theme.mark("ours", C.THEME_FORM.get(f, f))
                m = base.with_(color=ink, mec=ink if base.mec != base.fill else base.mec, mfc=None, ls="-",
                               marker="o" if tf != "line" else None, label=None)
                ctx.legend(LegendEntry(f"form:{f}", C.unquote(text), HandleSpec(tf, m), None, "figure", "marker",
                                       float(i)))

    def paired(self, ctx, k, e, forms) -> None:
        scope = f"panel:{ctx.index}" if "all" in C.key_option(ctx)[1] else "figure"
        for i, (f, text) in enumerate(forms.items()):
            tf = C.HANDLE_FORM.get(f, f)
            if tf == "line":
                mark = e.marks.get("line") or e.marks.get("band") or e.marks.get("linepoint")
            else:
                mark = next((e.marks[g] for g in ("points", "whisker", "errorbar") if g in e.marks), None)
                tf = "point" if tf == "points" else tf
            if mark is None:
                continue
            label = C.unquote(text).replace("{label}", e.label)
            ctx.legend(LegendEntry(f"{scope}:pair:{k}:{f}", label, HandleSpec(tf, mark.with_(label=None)), e.layer,
                                   scope, "main", e.order + 0.01 * i))

    def form_labels(self, raw: str) -> dict[str, str]:
        out = {}
        for part in C.split_items(raw, ";"):
            toks = V.tokens(part)
            if len(toks) >= 2:
                out[toks[0]] = C.unquote(toks[1])
        return out

    def bands(self, ctx, names, x, y) -> None:
        raws = ctx.option("band")
        if raws is None:
            return
        ax = ctx.ax
        for r in (raws if isinstance(raws, list) else [raws]):
            toks = V.tokens(str(r))
            if toks and toks[0] == "between":
                keys = [C.unquote(t) for t in toks[1:] if t != ","]
                store = C.curves(ctx)
                if len(keys) < 2 or keys[0] not in store or keys[1] not in store:
                    ctx.warn(f"band: no curves for {keys}")
                    continue
                xa, ya, _ = store[keys[0]]
                xb, yb, cb = store[keys[1]]
                ok = np.isfinite(xb) & np.isfinite(yb)
                hi = np.interp(xa, xb[ok], yb[ok], left=np.nan, right=np.nan)
                lo = ya
                good = np.isfinite(lo) & np.isfinite(hi)
                mark, layer = self.mark(ctx, keys[1], "band")
                ax.fill_between(xa, lo, hi, where=good & (hi >= lo), color=cb, alpha=mark.band, lw=0,
                                zorder=mark.z - 1)
                continue
            cols = [C.unquote(t) for t in toks if t != ","]
            if len(cols) < 2:
                continue
            lo_c, hi_c = cols[0], cols[1]
            for name in names:
                ds = ctx.plan.data[name]
                if not (ds.has(lo_c) and ds.has(hi_c)):
                    continue
                xc = self.column(ctx, "x", name, x)
                col = C.series_column(ctx, ds)
                for key, sub in ds.groups(col):
                    if len(sub) == 0:
                        continue
                    xs = np.asarray(sub.col(xc), float)
                    o = np.argsort(xs, kind="stable")
                    lo = positive(ax, "y", np.asarray(sub.col(lo_c), float))[o]
                    hi = positive(ax, "y", np.asarray(sub.col(hi_c), float))[o]
                    mark, layer = self.mark(ctx, key, "band")
                    marks.band(ax, xs[o], lo, hi, mark, (ctx, layer))
                    e = self.entries.get(str(key))
                    if e is not None and "line" in e.marks:
                        e.marks["band"] = e.marks.pop("line")

    def stacked(self, ctx, ds, x, y) -> None:
        ax = ctx.ax
        col = C.series_column(ctx, ds)
        by = ctx.option("by")
        if isinstance(by, str) and ds.has(by.strip()):
            col = by.strip()
        order = ctx.option("order") or ordered_levels(ds, col)
        if isinstance(order, str):
            order = [s.strip() for s in order.split(",")]
        total = None
        xs_all = None
        step = "mid" if ctx.option("step") is not False else None
        for k in order:
            sub = ds.select(**{col: k}) if col else ds
            if len(sub) == 0:
                continue
            xs = np.asarray(sub.col(x), float)
            o = np.argsort(xs, kind="stable")
            xs = xs[o]
            if sub.has("base") and sub.has("top"):
                lo = np.asarray(sub.col("base"), float)[o]
                hi = np.asarray(sub.col("top"), float)[o]
            else:
                v = np.asarray(sub.col(y), float)[o]
                lo = np.zeros_like(v) if total is None else np.interp(xs, xs_all, total)
                hi = lo + v
            mark, layer = self.mark(ctx, k, "band")
            over = C.option_map(ctx, "color!")
            color = token_color(ctx, over[str(k)]) if str(k) in over else mark.color
            art = ax.fill_between(xs, lo, hi, step=step, color=color, lw=0, zorder=2)
            ctx.add(art, layer)
            total = hi if total is None else np.maximum(np.interp(xs, xs_all, total), hi)
            xs_all = xs
            label = C.series_label(ctx, k, sub, mark)
            from ..style.theme import Mark
            ctx.legend(LegendEntry(str(k), label, HandleSpec("patch", Mark(color=color, label=None)), layer,
                                   "figure", "main", C.order_of(ctx, k)))
        if total is not None:
            ax.plot(xs_all, total, drawstyle=f"steps-{step}" if step else "default", color=OUTLINE, lw=0.5, zorder=3)

    def curve_labels(self, ctx, raws) -> None:
        from .. import annotate
        if raws is None:
            return
        store = C.curves(ctx)
        muted = ctx.theme.color("muted")
        ends: list = []
        for r in (raws if isinstance(raws, list) else [raws]):
            text = str(r).strip()
            toks = V.tokens(text)
            if toks and toks[0] == "end" and len(toks) >= 2:
                col = toks[1]
                for xs, vs, sub in self.ends:
                    ok = np.isfinite(xs) & np.isfinite(vs)
                    if not ok.any() or not sub.has(col):
                        continue
                    vals = sub.frame[col].dropna().astype(str)
                    vals = vals[vals.str.strip() != ""]
                    if not len(vals):
                        continue
                    i = int(np.flatnonzero(ok)[-1])
                    got = annotate.value(ctx, xs[i], vs[i], vals.iloc[0], color=muted, size="key")
                    ends.extend(got if isinstance(got, list) else [got])
                spread_later(ctx.ax, [a for a in ends if hasattr(a, "xyann")])
                continue
            if text.startswith("at"):
                text = text[2:].strip()
            for part in C.split_items(text, ";"):
                pt = V.tokens(part)
                if len(pt) < 3:
                    continue
                k = C.unquote(pt[0])
                xv = C.number(pt[1])
                label = next((C.unquote(t) for t in pt[2:] if C.quoted(t)), None)
                if k not in store or xv is None or label is None:
                    continue
                xs, ys, color = store[k]
                ok = np.isfinite(xs) & np.isfinite(ys)
                if not ok.any():
                    continue
                yv = float(np.interp(xv, xs[ok], ys[ok]))
                li = next(i for i, t in enumerate(pt) if i >= 2 and C.quoted(t))
                tail = pt[li + 1:]
                shift = next((C.number(t) for t in tail if C.number(t) is not None), None)
                color = next((t for t in tail if t.startswith("#")), color)
                ha = next((t for t in pt[2:] if t in ("left", "right", "center")), None)
                if ha is None and (xv < xs[ok].min() or xv > xs[ok].max()):
                    left = xv < xs[ok].min()
                    annotate.value(ctx, xv, yv + (shift or 0.0), label, dx=0.0, dy=0.0,
                                   ha="right" if left else "left", va="center", color=color, size="key")
                    continue
                below = "below" in pt[2:] or (shift is not None and shift < 0)
                annotate.value(ctx, xv, yv + (shift or 0.0), label, dx=0.0,
                               dy=0.0 if shift is not None else (-2.0 if below else 2.0), ha=ha or "center",
                               va="top" if below else "bottom", color=color, size="key")

    def minor(self, ctx) -> None:
        from matplotlib.ticker import NullFormatter, NullLocator
        from ..style.scope import defined
        ax = ctx.ax
        if defined("sizes", "minor"):
            ax.tick_params(which="minor", labelsize=ctx.theme.size("minor"))
        for axis in ("x", "y"):
            log = (ax.get_xscale() if axis == "x" else ax.get_yscale()) == "log"
            t = ctx.option(axis + "ticks")
            if log and t is not None and not isinstance(t, dict) and ctx.option(axis + "minor") is None \
                    and ctx.option(axis + "fmt") != "sci":
                (ax.xaxis if axis == "x" else ax.yaxis).set_minor_locator(NullLocator())
            if log and ctx.option(axis + "fmt") == "plain":
                a = ax.xaxis if axis == "x" else ax.yaxis
                a.set_major_formatter(C.formatter("g"))
                a.set_minor_formatter(NullFormatter())

    def figure_labels(self, ctx) -> None:
        opts = ctx.figure.plan.options
        ax = ctx.ax
        for axis in ("x", "y"):
            if ctx.option(axis + "label") is not None:
                continue
            given = opts.get(axis + "label") if isinstance(opts, dict) else None
            if isinstance(given, str) and given.strip():
                (ax.set_xlabel if axis == "x" else ax.set_ylabel)(given)

    def rotated_spans(self, ctx) -> None:
        raws = ctx.option("span")
        if raws is None:
            return
        for r in (raws if isinstance(raws, list) else [raws]):
            toks = V.tokens(str(r))
            if "rotate" not in toks:
                continue
            ax = ctx.ax
            label = next((C.unquote(t) for t in toks if C.quoted(t)), None)
            nums = [C.number(t) for t in toks if C.number(t) is not None]
            if not label or len(nums) < 2:
                continue
            for t in list(ax.texts):
                if t.get_text() == label:
                    t.remove()
            from matplotlib.transforms import blended_transform_factory
            tr = blended_transform_factory(ax.transData, ax.transAxes)
            ax.annotate(label, (nums[0], 0.53), xycoords=tr, xytext=(-2, 0), textcoords="offset points",
                        rotation=90, ha="right", va="bottom", fontsize=ctx.theme.size("small"),
                        color=ctx.theme.color("muted"), annotation_clip=False)


register(XY())
