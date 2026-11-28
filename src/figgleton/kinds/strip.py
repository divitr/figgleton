from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
from matplotlib.ticker import FixedLocator, NullLocator
from matplotlib.transforms import Bbox

from .. import marks
from ..context import HandleSpec, LegendEntry
from ..spec import values as V
from ..style.theme import Mark
from . import common as C
from .base import FieldSpec, Kind, Needs, register

RANK = {"prior": 0, "reference": 1, "excluded": 1, "second": 1, "measured": 2, "ours": 3}
MARKERS = ("o", "s", "^", "D", "v", "P")
NOTE_COLOR = "#999999"
SMALL = 3.6
LARGE = 5.5
PAD = 0.6
KEY = "_category"


def raw(f) -> str:
    return f.raw.strip()


FIELDS = (
    FieldSpec("sort", raw),
    FieldSpec("tick", raw),
    FieldSpec("groups", raw),
    FieldSpec("new", raw),
    FieldSpec("gap", raw),
    FieldSpec("dodge", V.number, keyed=True),
    FieldSpec("stack", raw),
    FieldSpec("small", raw),
    FieldSpec("refbar", raw),
    FieldSpec("offscale", raw),
    FieldSpec("above", raw),
    FieldSpec("stack-label", V.text),
    FieldSpec("openstack", V.flag),
    FieldSpec("predicted", raw),
    FieldSpec("orient", raw),
    FieldSpec("join", V.flag),
    FieldSpec("bottomup", V.flag),
)


@dataclass
class Axis:
    cat: str
    numeric: bool
    order: list = field(default_factory=list)
    pos: dict = field(default_factory=dict)
    first: pd.DataFrame | None = None
    ticks: list[float] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)
    rotate: float = 0.0


def words(raw: Any) -> list[str]:
    return [] if raw is None else V.tokens(str(raw))


def parse_tick(raw: Any) -> dict[str, Any]:
    toks = words(raw)
    out: dict[str, Any] = {"col": None, "rotate": 0.0, "per": None, "at": None, "size": None, "stagger": False}
    i = 0
    while i < len(toks):
        t = toks[i]
        if t in ("rotate", "per", "at", "size") and i + 1 < len(toks):
            out[t] = float(toks[i + 1]) if t in ("rotate", "size") else toks[i + 1]
            i += 2
            continue
        if t == "rotate":
            out["rotate"] = 90.0
        elif t == "stagger":
            out["stagger"] = True
        elif out["col"] is None:
            out["col"] = t
        i += 1
    return out


STAGGER_GAP = 2.0
LEADER = "#c8c8c8"


def label_length(text: str, size: float) -> float:
    from matplotlib.font_manager import FontProperties
    from matplotlib.textpath import TextToPath
    w, _, _ = TextToPath().get_text_width_height_descent(text, FontProperties(size=size), ismath="$" in text)
    return w


def stagger(ctx, axis, kw) -> None:
    ax = ctx.ax
    size = kw.get("fontsize") or ctx.theme.size("key")
    even, odd = axis.ticks[0::2], axis.ticks[1::2]
    le, lo = axis.labels[0::2], axis.labels[1::2]
    ax.xaxis.set_major_locator(FixedLocator(even))
    ax.set_xticklabels(le, **kw)
    ax.xaxis.set_minor_locator(FixedLocator(odd))
    ax.set_xticks(odd, lo, minor=True, **kw)
    reach = max([label_length(t, size) for t in le] + [0.0]) + STAGGER_GAP
    ax.tick_params(axis="x", which="minor", length=reach, width=0.4, color=ctx.theme.color(LEADER),
                   pad=1.0)


def parse_gap(raw: Any) -> list[tuple[str, float]]:
    out = []
    for part in C.split_items(raw, ";"):
        toks = part.split()
        if len(toks) >= 2 and C.number(toks[1]) is not None:
            out.append((toks[0], float(toks[1])))
        elif len(toks) == 1 and C.number(toks[0]) is not None:
            out.append(("*", float(toks[0])))
    return out


def column_and_text(raw: Any) -> tuple[str | None, str | None, dict[str, str]]:
    toks = words(raw)
    col, label, opts = None, None, {}
    i = 0
    while i < len(toks):
        t = toks[i]
        if C.quoted(t):
            label = C.unquote(t)
        elif t in ("in", "size") and i + 1 < len(toks):
            opts[t] = toks[i + 1]
            i += 1
        elif col is None:
            col = t
        i += 1
    return col, label, opts


def first_value(frame: pd.DataFrame, col: str) -> Any:
    v = frame[col].dropna() if col in frame.columns else []
    return v.iloc[0] if len(v) else None


def truthy(v: Any) -> bool:
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return False
    if isinstance(v, str):
        return v.strip().lower() not in ("", "false", "0", "no")
    return bool(v)


class Strip(Kind):
    name = "strip"
    aliases = {"ratio": {}, "coef": {}, "rows": {"orient": "rows"},
               "dumbbell": {"orient": "rows", "join": True, "bottomup": True}}
    fields = FIELDS

    def needs(self, plan) -> Needs:
        return Needs(stack=bool(plan.options.get("openstack")))

    def draw(self, ctx) -> None:
        ys = ctx.option("y") or []
        y = ctx.plan.keys.get("y") or (ys[0] if ys else None)
        cat = ctx.option("x") if ctx.option("category") is None else ctx.option("category")
        if ctx.option("category") is not None:
            cat, y = ctx.option("category"), ctx.option("x")
        if cat is None or y is None:
            ctx.warn("strip needs 'category -> value'")
            return
        rows = str(ctx.option("orient") or "") == "rows"
        main = ctx.data()
        if not main.has(cat):
            ctx.warn(f"strip: no column {cat!r}")
            return
        if not self.numeric(ctx):
            self.keyed(ctx, cat, rows)
            self.residual(ctx, cat, y)
            main = ctx.data()
            axis = self.category_axis(ctx, main, KEY, rows, cat)
        else:
            axis = self.category_axis(ctx, main, cat, rows)
        self.limits(ctx, rows)
        offsets = self.offsets(ctx)
        refbar = self.refbar(ctx, axis, y, rows)
        drawn = self.points(ctx, axis, y, offsets, rows, refbar)
        if ctx.option("join"):
            self.join(ctx, axis, y, rows)
        self.predicted(ctx, y)
        self.decorate(ctx, axis, y, rows, drawn)

    def numeric(self, ctx) -> bool:
        return parse_tick(ctx.option("tick"))["at"] is not None

    def keyed(self, ctx, cat: str, rows: bool) -> None:
        main = ctx.data()
        cols = []
        if not rows:
            g = ctx.option("groups")
            if isinstance(g, str):
                cols.append(g.strip())
            cols += [c for c, _ in parse_gap(ctx.option("gap"))]
        cols = [c for c in dict.fromkeys(cols) if c != cat and main.has(c)] + [cat]
        data = {}
        for name, ds in ctx.plan.data.items():
            if all(ds.has(c) for c in cols):
                vals = ["\x1f".join(str(v) for v in r) for r in ds.frame[cols].itertuples(index=False, name=None)]
                ds = ds.with_column(KEY, vals)
            data[name] = ds
        ctx.plan.data = data

    def residual(self, ctx, cat: str, y: str) -> None:
        spec = ctx.option("transform")
        toks = words(spec)
        if not toks or toks[0] != "residual" or len(toks) < 2:
            return
        ref = C.unquote(toks[1])
        main = ctx.data()
        scol = C.series_column(ctx, main)
        if not isinstance(scol, str):
            return
        frame = main.frame
        is_ref = frame[scol].astype(str) == ref
        if not is_ref.any():
            return
        base = frame[is_ref].groupby(KEY)[y].first()
        rest = frame[~is_ref].copy()
        rest[y] = rest[y].astype(float) - rest[KEY].map(base).astype(float)
        refs = frame[is_ref].drop_duplicates(KEY).set_index(KEY)
        rel_col, _, _ = column_and_text(ctx.option("refbar"))
        if rel_col and rel_col in frame.columns:
            rest[rel_col] = rest[KEY].map(refs[rel_col])
        out = main.derive(rest.reset_index(drop=True))
        ctx.plan.data = {k: (out if v is main else v) for k, v in ctx.plan.data.items()}

    def category_axis(self, ctx, ds, cat: str, rows: bool, label: str | None = None) -> Axis:
        tick = parse_tick(ctx.option("tick"))
        frame = ds.frame
        if tick["at"] is not None:
            at = tick["at"]
            axis = Axis(cat, True)
            col = tick["col"] or at
            if at in frame.columns:
                first = frame.drop_duplicates(at).sort_values(at, kind="stable")
                axis.ticks = [float(v) for v in first[at]]
                axis.labels = [str(v) for v in (first[col] if col in first.columns else first[at])]
            axis.rotate = tick["rotate"]
            return axis
        sort = ctx.option("sort")
        if isinstance(sort, str) and sort in frame.columns:
            keys = frame.groupby(cat, sort=False)[sort].min().sort_values(kind="stable")
            order = list(keys.index)
        else:
            order = list(pd.unique(frame[cat].dropna()))
        group = ctx.option("groups")
        if not rows and isinstance(group, str) and group in frame.columns:
            gfirst = frame.drop_duplicates(cat).set_index(cat)[group]
            rank = {g: i for i, g in enumerate(pd.unique(frame[group]))}
            order = sorted(order, key=lambda c: rank.get(gfirst.get(c), 0))
        first = frame.drop_duplicates(cat).set_index(cat)
        gaps = parse_gap(ctx.option("gap"))
        pos, cursor, prev = {}, 0.0, None
        for c in order:
            if prev is not None:
                extra = 0.0
                for col, g in gaps:
                    if col in first.columns and first.at[c, col] != first.at[prev, col]:
                        extra = max(extra, g)
                cursor += extra
            pos[c] = cursor
            cursor += 1.0
            prev = c
        if rows:
            top = max(pos.values(), default=0.0)
            if not ctx.option("bottomup"):
                pos = {c: top - p for c, p in pos.items()}
        axis = Axis(cat, False, order, pos, first)
        col = tick["col"] if tick["col"] in first.columns else None
        if col is None and label in first.columns:
            col = label
        per = tick["per"] if tick["per"] in first.columns else None
        if per is not None:
            runs: list[tuple[Any, list]] = []
            for c in order:
                v = first.at[c, per]
                if runs and runs[-1][0] == v:
                    runs[-1][1].append(c)
                else:
                    runs.append((v, [c]))
            axis.ticks = [float(np.mean([pos[c] for c in cs])) for _, cs in runs]
            axis.labels = [str(first.at[cs[0], col]) if col else str(v) for v, cs in runs]
        else:
            axis.ticks = [pos[c] for c in order]
            axis.labels = [str(first.at[c, col]) if col else str(c) for c in order]
        axis.rotate = tick["rotate"]
        return axis

    def limits(self, ctx, rows: bool) -> None:
        C.scales(ctx)
        C.limits(ctx)

    def offsets(self, ctx) -> dict[str, float]:
        m = ctx.option_map("dodge")
        keys = []
        for g in C.datasets(ctx):
            if g.role == "main" and str(g.key) not in keys:
                keys.append(str(g.key))
        explicit = {k: float(v) for k, v in m.items() if k != "*"}
        if explicit:
            return {k: explicit.get(k, 0.0) for k in keys}
        d = C.number(m.get("*"), 0.0) or 0.0
        if ctx.option("refbar"):
            keys = [k for k in keys if ctx.theme.role_of(k) != "measured"]
        decl = ctx.theme.order
        ranked = sorted(keys, key=lambda k: ((0, decl.index(k)) if k in decl else (1, RANK.get(ctx.theme.role_of(k), 4)),
                                             keys.index(k)))
        return {k: marks.dodge(i, len(ranked), 2 * d) for i, k in enumerate(ranked)}

    def center(self, ctx) -> float:
        for r in C.split_items(ctx.option("reference") or "", ";"):
            ref = C.parse_reference(r)
            if ref["axis"] in ("x", "y") and ref["value"] is not None:
                return float(ref["value"])
        return 1.0

    def refbar(self, ctx, axis: Axis, y: str, rows: bool) -> set:
        spec = ctx.option("refbar")
        if not spec or axis.numeric or rows:
            return set()
        col, label, _ = column_and_text(spec)
        ds = ctx.data()
        if col is None or not ds.has(col):
            ctx.warn(f"refbar: no column {col!r}")
            return set()
        hcol, _ = C.flag_spec(ctx, "hollow")
        mark = C.fixed_marks(ctx, "refbar", ctx.theme.mark("measured", "refbar"))
        muted = ctx.theme.color("muted")
        paper = ctx.theme.color("paper")
        dim = mark.with_(color=muted, mfc=paper, mec=muted, mew=0.9, alpha=0.7)
        center = self.center(ctx)
        for c in axis.order:
            sub = ds.frame[ds.frame[axis.cat] == c]
            rel = C.number(first_value(sub, col))
            if rel is None or not np.isfinite(rel):
                continue
            flagged = hcol is not None and truthy(first_value(sub, hcol))
            m = dim if flagged else mark
            if center == 0:
                self.zero_bar(ctx, axis.pos[c], rel, m)
            else:
                capped(marks.refbar(ctx.ax, [axis.pos[c]], [rel], m, center=center), m)
        if label:
            ctx.legend(LegendEntry("refbar", label, HandleSpec("errorbar", mark), None, "figure", "main", 60.0))
        return {"refbar"}

    def zero_bar(self, ctx, x: float, half: float, mark: Mark) -> None:
        lo, hi = ctx.ax.get_ylim()
        if -half > lo and half < hi:
            capped(marks.errorbar(ctx.ax, [x], [0.0], [[half], [half]], mark), mark)
            return
        pad = 0.035 * (hi - lo)
        a, b = max(-half, lo + pad), min(half, hi - pad)
        marks.line(ctx.ax, [x, x], [a, b], mark.with_(lw=mark.elw, ls="-"))
        for yv, off, tip in ((a, -half <= lo, "v"), (b, half >= hi, "^")):
            m = mark.with_(marker=tip if off else "_", ms=mark.arrow if off else 2 * mark.capsize,
                           mew=0.0 if off else mark.elw, mfc=mark.color, mec=mark.color)
            marks.point(ctx.ax, [x], [yv], m)
        marks.point(ctx.ax, [x], [0.0], mark)

    def color_index(self, ctx) -> dict[str, str]:
        col = ctx.option("color")
        if not isinstance(col, str) or not ctx.data().has(col):
            return {}
        from ..style.scope import defined
        levels = [str(v) for v in pd.unique(ctx.data().frame[col].dropna())]
        return {v: ctx.theme.color(v) if defined("colors", v) else ctx.theme.categorical(i)
                for i, v in enumerate(levels)}

    def points(self, ctx, axis: Axis, y: str, offsets: dict, rows: bool, refbar: set) -> list:
        ax = ctx.ax
        small_expr = ctx.option("small")
        note_col = ctx.option("annotate")
        note_col = note_col[0] if isinstance(note_col, list) and len(note_col) == 1 else note_col
        note_col = note_col if isinstance(note_col, str) and re.fullmatch(r"[A-Za-z_]\w*", note_col.strip()) else None
        offscale = ctx.option("offscale")
        offscale = C.unquote(offscale) if isinstance(offscale, str) else None
        colors = self.color_index(ctx)
        color_col = ctx.option("color") if colors else None
        marker_col = ctx.option("marker")
        grow = ctx.theme.scale
        drawn = []
        series_keys = []
        for g in C.datasets(ctx):
            if str(g.key) not in series_keys:
                series_keys.append(str(g.key))
        for g in C.datasets(ctx):
            sub = g.data
            if not sub.has(y):
                continue
            key = g.key
            role = ctx.theme.role_of(None if key is None else str(key))
            err = C.yerr(sub, y)
            default = "errorbar" if role in ("measured", "second", "excluded") and err is not None else "points"
            form = C.draw_form(ctx, g.dataset, key, default)
            spread = C.spread_kind(ctx, sub, y)
            if axis.numeric:
                xcol = C.xcol(ctx, g.dataset, axis.cat)
                if not sub.has(xcol):
                    continue
                pos = sub.col(xcol).astype(float)
            else:
                if not sub.has(axis.cat):
                    continue
                off = offsets.get(str(key), 0.0)
                pos = np.array([axis.pos.get(c, np.nan) for c in sub.col(axis.cat)], dtype=float) + off
            vals = sub.col(y).astype(float)
            hollow = C.flag_mask(ctx, sub, "hollow")
            openm = C.flag_mask(ctx, sub, "open")
            small = np.zeros(len(sub), dtype=bool)
            if isinstance(small_expr, str) and small_expr:
                try:
                    from ..data.expr import evaluate_frame
                    small = np.asarray(evaluate_frame(small_expr, sub.frame), dtype=bool)
                except Exception as e:
                    ctx.warn(f"small: {e}")
            base, layer = C.mark_for(ctx, key, form)
            if marker_col and marker_col == C.series_column(ctx, sub):
                base = base.with_(marker=MARKERS[series_keys.index(str(key)) % len(MARKERS)])
            if small_expr:
                base = base.with_(ms=LARGE * grow, mew=0.3, alpha=0.8)
            lc = (ctx, layer)
            row_colors = [colors.get(str(v)) for v in sub.col(color_col)] if color_col and sub.has(color_col) \
                else [None] * len(sub)
            buckets: dict[tuple, list[int]] = {}
            for i in range(len(sub)):
                if not np.isfinite(pos[i]) or not np.isfinite(vals[i]):
                    continue
                kind = "open" if openm[i] else ("hollow" if hollow[i] else "plain")
                buckets.setdefault((kind, bool(small[i]), row_colors[i]), []).append(i)
            for (kind, is_small, color), idx in buckets.items():
                m = base
                if kind != "plain":
                    m, _ = C.mark_for(ctx, key, form, (kind,))
                    if kind == "hollow" and form == "points":
                        m = m.with_(ms=LARGE * grow, mew=1.0)
                if is_small:
                    m = m.with_(ms=SMALL * grow)
                edged = m.mec not in (None, m.color, ctx.theme.color("paper"))
                if color is not None and form in ("points", "point"):
                    m = m.with_(ms=max(m.ms, 6.5 * grow), mec=m.mec if edged else ctx.theme.color("paper"), mew=0.6,
                                alpha=1.0, z=4.0)
                if color is not None:
                    m = m.with_(color=color, mfc=color if m.mfc not in (ctx.theme.color("paper"),) else m.mfc,
                                ecolor=None)
                    if m.mec != ctx.theme.color("paper") and not edged:
                        m = m.with_(mec=color)
                idx = np.asarray(idx)
                px, pv = pos[idx], vals[idx]
                e = None if err is None else err[:, idx]
                self.mark(ctx, form, spread, px, pv, e, m, lc, rows, offscale, sub, idx)
                if note_col and sub.has(note_col):
                    for i in idx:
                        t = sub.frame[note_col].iloc[i]
                        if isinstance(t, str) and t.strip():
                            self.note(ctx, pos[i], vals[i], t.strip(), m, lc, rows)
            if kind_any(hollow):
                C.legend_flag(ctx, "hollow")
            if kind_any(openm):
                C.legend_flag(ctx, "open")
            drawn.append((g, base, form))
            if form != "dots":
                handle = self.handle_form(form, spread, err)
                legend_mark = base.with_(ms=LARGE * grow) if small_expr else base
                if colors:
                    neutral = ctx.theme.color("ink") if role == "measured" else ctx.theme.color("muted")
                    if form in ("points", "point"):
                        legend_mark = legend_mark.with_(ms=max(legend_mark.ms, 6.5 * grow), mec=legend_mark.mec if legend_mark.mec
                                                       not in (None, legend_mark.color) else ctx.theme.color("paper"))
                    legend_mark = legend_mark.with_(color=neutral, mfc=neutral if legend_mark.mfc != ctx.theme.color(
                        "paper") else legend_mark.mfc, ecolor=None)
                scope = C.scope_for(ctx, key) if "all" in C.key_option(ctx)[1] else "figure"
                C.legend_series(ctx, key, handle, legend_mark, layer, sub=sub, scope=scope)
        return drawn

    def handle_form(self, form: str, spread: str | None, err) -> str:
        if form == "errorbar" and err is not None:
            return "whisker" if spread else "errorbar"
        if form == "whisker":
            return "whisker"
        return "points"

    def mark(self, ctx, form, spread, px, pv, e, m, lc, rows, offscale, sub, idx) -> None:
        ax = ctx.ax
        x, yv = (pv, px) if rows else (px, pv)
        if form in ("errorbar", "bars", "whisker") and e is not None:
            kw = {"xerr": e} if rows else {}
            ye = None if rows else e
            if spread or form == "whisker":
                marks.whisker(ax, x, yv, ye, m, lc, **kw)
            else:
                capped(marks.errorbar(ax, x, yv, ye, m, lc, **kw), m)
            return
        if offscale and not rows:
            lo, hi = ax.get_ylim()
            out = (pv <= min(lo, hi)) | (pv >= max(lo, hi))
            if (~out).any():
                marks.point(ax, px[~out], pv[~out], m, lc)
            for j in np.where(out)[0]:
                row = sub.frame.iloc[int(idx[j])].to_dict()
                txt = ctx.template(offscale, row).replace("{", "{{").replace("}", "}}")
                marks.offscale(ax, [px[j]], [pv[j]], m, lc, fmt=txt, size=ctx.theme.size("offscale"),
                               text_color=ctx.theme.legible(m.color))
            return
        marks.point(ax, x, yv, m, lc)

    def note(self, ctx, x, v, text, m, lc, rows) -> None:
        from ..style.house import fixed
        if fixed(ctx.theme, "legible-text"):
            size, color = ctx.theme.size("small"), ctx.theme.color("muted")
        else:
            size, color = (6.0 if ctx.theme.medium == "slides" else 5.5), NOTE_COLOR
        px, py = (v, x) if rows else (x, v)
        marks.value(ctx.ax, [px], [py], [text], m.with_(marker=None), lc, side="right", gap=0.5 * m.ms + 2.5,
                    size=size, color=color)

    def join(self, ctx, axis: Axis, y: str, rows: bool) -> None:
        ds = ctx.data()
        line = Mark(color=ctx.theme.color("faint"), lw=1.2, alpha=0.6, z=2.0)
        for c in axis.order:
            v = ds.frame.loc[ds.frame[axis.cat] == c, y].astype(float).dropna().to_numpy()
            if len(v) < 2:
                continue
            p = axis.pos[c]
            if rows:
                marks.line(ctx.ax, [v.min(), v.max()], [p, p], line)
            else:
                marks.line(ctx.ax, [p, p], [v.min(), v.max()], line)

    def predicted(self, ctx, y: str) -> None:
        spec = ctx.option("predicted")
        if not spec:
            return
        toks = words(spec)
        if not toks:
            return
        try:
            ds = ctx.data(toks[0])
        except KeyError:
            ctx.warn(f"predicted: no dataset {toks[0]!r}")
            return
        rng = next((t for t in toks[1:] if ".." in t and not C.quoted(t)), None)
        if rng is None and len(toks) >= 4 and toks[2] == "..":
            x0c, x1c = toks[1], toks[3]
        elif rng is not None:
            x0c, x1c = rng.split("..", 1)
        else:
            ctx.warn("predicted: needs '<dataset> x0..x1'")
            return
        label = next((C.unquote(t) for t in toks if C.quoted(t)), None)
        colors = self.color_index(ctx)
        ccol = ctx.option("color")
        key = None
        scol = C.series_column(ctx, ds)
        if isinstance(scol, str) and ds.has(scol) and len(ds):
            key = ds.frame[scol].iloc[0]
        base, layer = C.mark_for(ctx, key, "line")
        from ..style import tokens
        own = tokens.ROLES.get(ctx.theme.role_of(None if key is None else str(key))) or {}
        lw = base.lw if "lw" in own else 3.0 * ctx.theme.scale
        for _, r in ds.frame.iterrows():
            row = r.to_dict()
            color = colors.get(str(row.get(ccol))) if colors else base.color
            m = base.with_(color=color, lw=lw, alpha=1.0, z=2.5, ls="-")
            yv = float(row[y])
            x0, x1 = float(row[x0c]), float(row[x1c])
            marks.line(ctx.ax, [x0, x1], [yv, yv], m, (ctx, layer))
            if label:
                marks.value(ctx.ax, [x1], [yv], [ctx.template(label, row)], m.with_(marker=None), (ctx, layer),
                            side="right", gap=3.0, size=ctx.theme.size("legend"), color=ctx.theme.legible(color))
        neutral = ctx.theme.color("muted") if colors else base.color
        C.legend_series(ctx, key, "line", base.with_(color=neutral, lw=lw, ls="-"), layer, sub=ds, scope="figure")

    def decorate(self, ctx, axis: Axis, y: str, rows: bool, drawn: list) -> None:
        ax = ctx.ax
        theme = ctx.theme
        cax = ax.yaxis if rows else ax.xaxis
        if axis.ticks:
            cax.set_major_locator(FixedLocator(axis.ticks))
            cax.set_minor_locator(NullLocator())
            size = theme.size("tick") if rows else theme.size("key") if axis.rotate >= 60 else theme.size("axis")
            given = parse_tick(ctx.option("tick")).get("size")
            kw = {"fontsize": given or size}
            if axis.rotate >= 89 and not rows:
                kw.update(rotation=axis.rotate, ha="center", va="top")
            elif axis.rotate and not rows:
                kw.update(rotation=axis.rotate, ha="right", rotation_mode="anchor")
            (ax.set_yticklabels if rows else ax.set_xticklabels)(axis.labels, **kw)
        if not axis.numeric:
            ax.tick_params(axis="y" if rows else "x", which="both", length=0, pad=3)
            if axis.ticks and not rows and parse_tick(ctx.option("tick")).get("stagger"):
                stagger(ctx, axis, kw)
            lim = C.span_of(ctx.option("ylim" if rows else "xlim"))
            if lim is None and axis.pos:
                lo, hi = min(axis.pos.values()) - PAD, max(axis.pos.values()) + PAD
                (ax.set_ylim if rows else ax.set_xlim)(lo, hi)
        C.ticks(ctx, "x" if rows else "y")
        vlabel = C.axis_label(ctx, "x" if rows else "y", y)
        if vlabel:
            (ax.set_xlabel if rows else ax.set_ylabel)(vlabel)
        clabel = C.axis_label(ctx, "y" if rows else "x", None)
        if clabel:
            (ax.set_ylabel if rows else ax.set_xlabel)(clabel)
        C.title(ctx)
        C.reference(ctx)
        C.span(ctx)
        C.annotate_text(ctx)
        self.header(ctx)
        C.letter(ctx)
        C.note(ctx)
        if not axis.numeric and not rows:
            self.groups(ctx, axis)
            self.above(ctx, axis)
        label = ctx.option("stack-label")
        if isinstance(label, str) and label.strip():
            self.stack_label(ctx, C.unquote(label))

    def header(self, ctx) -> None:
        raw = ctx.option("header")
        if not (isinstance(raw, str) and raw.strip().lower().startswith("left")):
            C.header(ctx)
            return
        t = C.text(ctx, raw.strip()[4:].strip())
        if not t:
            return
        from matplotlib.transforms import ScaledTranslation
        ax = ctx.ax
        lift = ScaledTranslation(0.0, 3.0 / 72.0, ax.figure.dpi_scale_trans)
        ax.text(0.0, 1.0, t, transform=ax.transAxes + lift, ha="left", va="bottom", fontsize=ctx.theme.size("header"),
                color=ctx.theme.color("muted"), clip_on=False)

    def groups(self, ctx, axis: Axis) -> None:
        col = ctx.option("groups")
        if not isinstance(col, str) or ctx.plan.row != 0 or axis.first is None or col not in axis.first.columns:
            return
        ncol, nlabel, nopts = column_and_text(ctx.option("new"))
        layer = nopts.get("in")
        if layer is not None and not any(layer in s for s in ctx.figure.plan.steps):
            layer = None
        spans = []
        run: list = []
        for c in axis.order + [None]:
            if run and (c is None or axis.first.at[c, col] != axis.first.at[run[0], col]):
                label = str(axis.first.at[run[0], col])
                first_new = None
                if ncol and ncol in axis.first.columns:
                    news = [axis.pos[r] for r in run if truthy(axis.first.at[r, ncol])]
                    first_new = news[0] if news else None
                spans.append((label, axis.pos[run[0]], axis.pos[run[-1]], first_new))
                run = []
            if c is not None:
                run.append(c)
        ctx.groups(spans, nlabel, layer)

    def above(self, ctx, axis: Axis) -> None:
        col, _, opts = column_and_text(ctx.option("above"))
        if col is None or ctx.plan.row != 0 or axis.first is None or col not in axis.first.columns:
            return
        size = C.number(opts.get("size"), None) or ctx.theme.size("small")
        ax = ctx.ax
        from matplotlib.transforms import blended_transform_factory
        tr = blended_transform_factory(ax.transData, ax.transAxes)
        for c in axis.order:
            t = axis.first.at[c, col]
            if isinstance(t, str) and t.strip():
                ax.text(axis.pos[c], 0.985, t, transform=tr, ha="center", va="top", fontsize=size,
                        color=ctx.theme.color("muted"), linespacing=1.1, clip_on=False)

    def stack_label(self, ctx, text: str) -> None:
        panels = ctx.figure.plan.panels
        if ctx.plan.row != max(p.row for p in panels) or ctx.plan.col != 0:
            return
        fctx = ctx.figure

        def box(renderer):
            axs = [pc.ax for pc in fctx.panels if pc.plan.col == 0] or [ctx.ax]
            x0 = min(a.yaxis.get_tightbbox(renderer).x0 for a in axs)
            y0 = min(a.bbox.y0 for a in axs)
            y1 = max(a.bbox.y1 for a in axs)
            return Bbox([[x0, y0], [x0 + 1.0, y1]])

        def own(renderer):
            b = box(renderer)
            return Bbox([[b.x0, ctx.ax.bbox.y0], [b.x1, ctx.ax.bbox.y1]])

        size = ctx.ax.yaxis.label.get_fontsize()
        kw = {"xy": (0.0, 0.5), "xytext": (-3.0, 0.0), "textcoords": "offset points", "rotation": 90, "ha": "right",
              "va": "center", "fontsize": size, "annotation_clip": False}
        art = ctx.ax.annotate(text, xycoords=box, **kw)
        art.set_in_layout(False)
        ctx.ax.annotate("F", xycoords=own, alpha=0.0, **kw)


def capped(art, mark: Mark):
    from matplotlib.container import ErrorbarContainer
    for c in (art if isinstance(art, list) else [art]):
        if isinstance(c, ErrorbarContainer):
            for cap in c[1]:
                cap.set_markeredgewidth(mark.elw)
    return art


def kind_any(mask) -> bool:
    return bool(np.asarray(mask).any())


register(Strip())
