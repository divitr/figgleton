from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Iterator

import numpy as np

from .. import marks
from ..context import HandleSpec, HeaderBand, LegendEntry, TopAxis
from ..spec import values as V

if TYPE_CHECKING:
    from ..context import PanelContext
    from ..data.store import Dataset
    from ..style.theme import Mark

FORMS = ("line", "points", "errorbar", "step", "band", "fill", "linepoint", "dots", "whisker", "bars")
THEME_FORM = {"line": "line", "step": "line", "points": "point", "point": "point", "dots": "point",
              "errorbar": "errorbar", "bars": "errorbar", "whisker": "point", "band": "band", "fill": "band",
              "linepoint": "linepoint"}
HANDLE_FORM = {"line": "line", "step": "line", "points": "point", "point": "point", "dots": "point",
               "errorbar": "errorbar", "bars": "errorbar", "whisker": "whisker", "band": "band", "fill": "band",
               "linepoint": "linepoint"}
FLAG_FIELDS = ("hollow", "open", "second")
SECOND = "#666666"
OPEN = "#888888"
CORNER_WORDS = {"upper", "lower", "center", "left", "right", "top", "bottom"}


@dataclass
class Group:
    dataset: str
    key: Any
    data: "Dataset"
    role: str = "main"
    extra: dict = field(default_factory=dict)

    def __iter__(self):
        return iter((self.dataset, self.key, self.data))


def quoted(s: Any) -> bool:
    return isinstance(s, str) and len(s.strip()) >= 2 and s.strip()[0] == '"' and s.strip()[-1] == '"'


def unquote(s: Any) -> str:
    return V.unquote(str(s).strip()) if quoted(s) else str(s).strip()


def split_items(raw: Any, sep: str = ";") -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        out = []
        for r in raw:
            out.extend(split_items(r, sep))
        return out
    return [p.strip() for p in V.split_top(str(raw), sep) if p.strip()]


def keyed_map(raw: Any) -> dict[str, Any]:
    if raw is None:
        return {}
    if isinstance(raw, dict):
        return {str(k): v for k, v in raw.items()}
    out: dict[str, Any] = {}
    for part in split_items(raw, ";"):
        toks = V.tokens(part)
        if "=" in toks:
            i = toks.index("=")
            k = " ".join(unquote(t) for t in toks[:i])
            out[k] = part.split("=", 1)[1].strip()
        else:
            out["*"] = part
    return out


def option_map(ctx: "PanelContext", name: str) -> dict[str, Any]:
    v = ctx.plan.options.get(name)
    if v is None:
        return {}
    if isinstance(v, dict):
        out: dict[str, Any] = {}
        for k, val in v.items():
            if k == "*" and isinstance(val, str) and "=" in val and ";" in val:
                out.update(keyed_map(val))
            else:
                out[unquote(k)] = val
        return out
    if isinstance(v, str) and "=" in v and not v.strip().startswith(("x =", "y =", "x=", "y=")):
        return keyed_map(v)
    return {"*": v}


def number(v: Any, default: float | None = None) -> float | None:
    try:
        return float(str(v).strip())
    except (TypeError, ValueError):
        return default


def floats(raw: Any) -> list[float]:
    if raw is None:
        return []
    if isinstance(raw, (list, tuple)):
        items = raw
    else:
        items = V.split_top(str(raw), ",")
    out = []
    for i in items:
        f = number(i)
        if f is not None:
            out.append(f)
    return out


def span_of(raw: Any) -> tuple[float, float] | None:
    if raw is None:
        return None
    if isinstance(raw, (tuple, list)) and len(raw) == 2:
        return float(raw[0]), float(raw[1])
    try:
        return V.parse_range(str(raw))
    except ValueError:
        return None


def series_column(ctx: "PanelContext", ds: "Dataset") -> str | list[str] | None:
    by = ctx.option("by")
    if isinstance(by, str) and by.strip():
        cols = [c.strip() for c in V.split_top(by, ",") if c.strip()]
        cols = [("series" if c == "series" and not ds.has("series") and ds.series_column() is None else c)
                for c in cols]
        cols = [c if ds.has(c) else (ds.series_column() if c == "series" else c) for c in cols]
        cols = [c for c in cols if c and ds.has(c)]
        if len(cols) == 1:
            return cols[0]
        if cols:
            return cols
    return ds.series_column()


def dataset_names(ctx: "PanelContext") -> list[tuple[str, "Dataset"]]:
    data = ctx.plan.data
    if not data:
        return []
    out: list[tuple[str, "Dataset"]] = []
    main = data.get("main")
    seen: set[str] = set()
    if main is not None:
        out.append((main.name, main))
        seen.add(main.name)
    for k, ds in data.items():
        if k == "main" or k in seen:
            continue
        if main is not None and ds is main:
            continue
        out.append((k, ds))
        seen.add(k)
    return out


def datasets(ctx: "PanelContext") -> Iterator[Group]:
    for name, ds in dataset_names(ctx):
        col = series_column(ctx, ds)
        for key, sub in ds.groups(col):
            if len(sub) == 0:
                continue
            if isinstance(key, tuple) and len(key) == 1:
                key = key[0]
            yield Group(name, key, sub, "main" if name == dataset_names(ctx)[0][0] else "extra")


def column_for(ctx: "PanelContext", name: str, dataset: str, default: str | None) -> str | None:
    m = option_map(ctx, name)
    if dataset in m:
        v = m[dataset]
        if isinstance(v, list):
            v = v[0] if v else None
        return None if v is None else str(v).strip()
    return default


def ycol(ctx: "PanelContext", dataset: str, default: str | None) -> str | None:
    return column_for(ctx, "y", dataset, default)


def xcol(ctx: "PanelContext", dataset: str, default: str | None) -> str | None:
    v = column_for(ctx, "x", dataset, None)
    return default if v is None else v


def draw_form(ctx: "PanelContext", dataset: str | None, key: Any, default: str = "line") -> str:
    m = option_map(ctx, "draw")
    for k in ((None if key is None else str(key)), dataset):
        if k is not None and k in m:
            return str(m[k]).strip()
    if "*" in m and str(m["*"]).strip() in FORMS:
        return str(m["*"]).strip()
    if ctx.option("step") is True and default == "line":
        return "step"
    return default


def role_of(ctx: "PanelContext", key: Any) -> str:
    return ctx.theme.role_of(None if key is None else str(key))


def default_form(ctx: "PanelContext", key: Any, sub: "Dataset | None" = None, y: str | None = None) -> str:
    role = role_of(ctx, key)
    if role in ("measured", "second", "excluded"):
        return "errorbar"
    if role == "reference" and key is not None and str(key) in ctx.theme.roles and \
            "open" in str(ctx.theme.labels.get(str(key), "")):
        return "points"
    return "line"


def flag_spec(ctx: "PanelContext", name: str) -> tuple[str | None, str | None]:
    raw = ctx.option(name)
    if raw is None or raw is True:
        return (name if raw is True else None), None
    raw = str(raw).strip()
    toks = V.tokens(raw)
    if not toks:
        return None, None
    col = toks[0]
    text = " ".join(unquote(t) for t in toks[1:]) or None
    return col, text


def flag_mask(ctx: "PanelContext", sub: "Dataset", name: str) -> np.ndarray:
    col, _ = flag_spec(ctx, name)
    n = len(sub)
    if not col or not sub.has(col):
        return np.zeros(n, dtype=bool)
    v = sub.frame[col]
    try:
        return v.fillna(False).astype(bool).to_numpy()
    except (TypeError, ValueError):
        return np.asarray([bool(x) and str(x).lower() not in ("false", "0", "no", "") for x in v], dtype=bool)


def flags(ctx: "PanelContext", sub: "Dataset") -> dict[str, np.ndarray]:
    return {name: flag_mask(ctx, sub, name) for name in FLAG_FIELDS}


def ramp_keys(ctx: "PanelContext") -> list[str]:
    got = getattr(ctx, "ramp_keys", None)
    if got is not None:
        return got
    out: list[str] = []
    for _, ds in dataset_names(ctx):
        col = series_column(ctx, ds)
        if not isinstance(col, str):
            continue
        for k in ds.levels(col):
            if ctx.theme.role_of(str(k)) == "ramp" and str(k) not in out:
                out.append(str(k))
    ctx.ramp_keys = out
    return out


def ramp_color(ctx: "PanelContext", key: Any) -> str | None:
    if key is None or ctx.theme.role_of(str(key)) != "ramp":
        return None
    keys = ramp_keys(ctx)
    if str(key) not in keys:
        return None
    return ctx.theme.ramp(keys.index(str(key)), len(keys))


def mark_for(ctx: "PanelContext", key: Any, form: str = "line", row_flags: Any = (),
             mods: tuple[str, ...] = ()) -> tuple["Mark", str | None]:
    tform = THEME_FORM.get(form, form)
    mark, layer = ctx.series(key, tform, *mods)
    rc = ramp_color(ctx, key)
    if rc is not None:
        mark = mark.with_(color=rc, mec=mark.mec if mark.mec and mark.mec != mark.color else rc,
                          mfc=None if mark.mfc in (None, mark.color) else mark.mfc, ecolor=None)
    over = option_map(ctx, "color!")
    if key is not None and str(key) in over and mark.color != ctx.theme.resolve_color(unquote(over[str(key)])):
        c = ctx.theme.resolve_color(unquote(over[str(key)]))
        mark = mark.with_(color=c, mec=c if mark.mec in (None, mark.color) else mark.mec,
                          mfc=None if mark.mfc in (None, mark.color) else mark.mfc, ecolor=None)
    fl = set(row_flags or ())
    if form == "dots":
        mark = mark.with_(ms=2.2 * ctx.theme.stretch, alpha=0.16, mew=0.0)
    if "second" in fl:
        base = ctx.theme.mark("second", tform)
        mark = mark.with_(color=SECOND, mec=SECOND, mfc=ctx.theme.color("paper"), marker="s", ms=base.ms,
                          mew=base.mew, ecolor=None, ls="none" if tform != "line" else mark.ls)
    if "open" in fl:
        base = ctx.theme.mark("excluded", tform)
        mark = mark.with_(color=OPEN, mec=OPEN, mfc=ctx.theme.color("paper"), marker="o", ms=base.ms, mew=base.mew,
                          ecolor=None, alpha=1.0)
    if "hollow" in fl:
        mark = mark.hollow(ctx.theme.color("paper")).with_(z=mark.z + 0.6, alpha=1.0)
    return fixed_marks(ctx, key, mark), layer


def fixed_marks(ctx: "PanelContext", key: Any, mark: "Mark") -> "Mark":
    for field, attr in (("ms!", "ms"), ("cap!", "capsize"), ("elw!", "elw")):
        got = option_map(ctx, field)
        v = got.get(str(key), got.get("*")) if key is not None else None
        if v is not None and number(v) is not None:
            mark = mark.with_(**{attr: float(number(v))})
    if key is not None:
        for field, attr in (("alpha!", "alpha"), ("mew!", "mew")):
            got = option_map(ctx, field)
            if str(key) in got and number(got[str(key)]) is not None:
                mark = mark.with_(**{attr: float(number(got[str(key)]))})
        got = option_map(ctx, "marker!")
        if str(key) in got:
            mark = mark.with_(marker=unquote(str(got[str(key)])).strip())
        for field, attr in (("ecolor!", "ecolor"), ("mec!", "mec"), ("mfc!", "mfc")):
            got = option_map(ctx, field)
            if str(key) in got:
                raw = unquote(str(got[str(key)])).strip()
                if attr == "mfc" and raw.lower() in ("filled", "fill", "solid"):
                    mark = mark.with_(mfc=None)
                    continue
                mark = mark.with_(**{attr: ctx.theme.resolve_color(raw)})
    return mark


def label_column(ctx: "PanelContext") -> str | None:
    v = ctx.option("series-label")
    return None if v is None else tex_column(ctx, str(v).strip())


def tex_column(ctx: "PanelContext", col: str) -> str:
    from ..style.engine import is_tex
    if not is_tex():
        return col
    for ds in (ctx.plan.data or {}).values():
        if ds.has(col + "_tex"):
            return col + "_tex"
    return col


def series_label(ctx: "PanelContext", key: Any, sub: "Dataset | None" = None, mark: "Mark | None" = None) -> str:
    labels = option_map(ctx, "labels")
    if key is not None and str(key) in labels:
        return unquote(labels[str(key)])
    col = label_column(ctx)
    if col and sub is not None and sub.has(col) and len(sub):
        v = sub.frame[col].dropna()
        if len(v):
            return str(v.iloc[0])
    if mark is not None and mark.label:
        return mark.label
    if key is None:
        return ""
    if isinstance(key, tuple):
        return ", ".join(str(k) for k in key)
    return ctx.theme.label_of(str(key)) or str(key)


def order_of(ctx: "PanelContext", key: Any) -> float:
    order = ctx.theme.order
    k = None if key is None else str(key)
    given = ctx.option("order")
    if isinstance(given, list) and k in [str(g) for g in given]:
        return -100.0 + [str(g) for g in given].index(k)
    if k in order:
        return float(order.index(k))
    return 50.0


def key_option(ctx: "PanelContext") -> tuple[str | None, set[str]]:
    raw = ctx.option("key")
    if raw is None:
        return None, set()
    s = str(raw).strip().lower()
    if s in ("none", "off"):
        return "none", set()
    words = set(re.split(r"[\s,]+", s))
    return s, words


def scope_for(ctx: "PanelContext", key: Any, factor: str | None = None) -> str:
    raw, words = key_option(ctx)
    if raw is None or raw == "none":
        return "figure"
    if "all" in words:
        return f"panel:{ctx.index}"
    if factor is not None:
        return f"panel:{ctx.index}" if factor in words else "figure"
    if words & {"color", "marker"}:
        return "figure"
    role = role_of(ctx, key)
    if role in ("measured", "reference", "second", "excluded"):
        return f"panel:{ctx.index}"
    return "figure"


def legend_series(ctx: "PanelContext", key: Any, form: str, mark: "Mark", layer: str | None = None,
                  label: str | None = None, sub: "Dataset | None" = None, scope: str | None = None,
                  group: str = "main", order: float | None = None) -> None:
    if ctx.option("nolegend") is True:
        return
    text = label if label is not None else series_label(ctx, key, sub, mark)
    if not text:
        return
    hform = HANDLE_FORM.get(form, form)
    sc = scope or scope_for(ctx, key)
    ent_key = str(key) if key is not None else text
    if sc.startswith("panel:") or group != "main":
        ent_key = f"{group}:{ent_key}"
    ctx.legend(LegendEntry(ent_key, text, HandleSpec(hform, mark.with_(label=None)), layer, sc, group,
                           order_of(ctx, key) if order is None else order))


def legend_flag(ctx: "PanelContext", name: str, text: str | None = None, mark: "Mark | None" = None,
                layer: str | None = None) -> None:
    _, given = flag_spec(ctx, name)
    text = text or given
    if not text:
        return
    paper = ctx.theme.color("paper")
    muted = ctx.theme.color("muted")
    if mark is None:
        if name == "second":
            base = ctx.theme.mark("second", "point")
            mark = base.with_(color=SECOND, mec=SECOND, mfc=paper, marker="s")
        elif name == "open":
            base = ctx.theme.mark("excluded", "point")
            mark = base.with_(color=OPEN, mec=OPEN, mfc=paper, marker="o")
        else:
            base = ctx.theme.mark("measured", "point")
            mark = base.with_(color=muted, mec=muted, mfc=paper, marker="o", mew=max(base.mew, 0.9), alpha=1.0)
    scope = f"panel:{ctx.index}" if "all" in key_option(ctx)[1] else "figure"
    ctx.legend(LegendEntry(f"flag:{name}", text, HandleSpec("point", mark), layer, scope, "flag", 90.0))


def legend_factor(ctx: "PanelContext", factor: str, value: Any, mark: "Mark", label: str | None = None,
                  layer: str | None = None, order: float = 0.0, form: str | None = None) -> None:
    scope = scope_for(ctx, None, factor)
    text = label if label is not None else str(value)
    form = form or ("line" if factor == "color" and not mark.marker else "point")
    ctx.legend(LegendEntry(f"{factor}:{value}", text, HandleSpec(form, mark), layer, scope, factor, order))


def legend_options(ctx: "PanelContext") -> dict[str, Any]:
    raw = ctx.option("legend")
    out: dict[str, Any] = {"row": None, "factor": None, "corner": None}
    if not isinstance(raw, str):
        return out
    ws = raw.lower().replace(",", " ").split()
    if "row" in ws:
        out["row"] = "below" if "below" in ws else "above"
    if "factor" in ws:
        out["factor"] = "color"
        for w in ws:
            if w in ("color", "marker", "form"):
                out["factor"] = w
    corner = " ".join(w for w in ws if w in CORNER_WORDS)
    out["corner"] = corner or None
    return out


def env_row(ctx: "PanelContext", role: str = "main") -> dict[str, Any]:
    try:
        return ctx.panel_row(role) if ctx.plan.data else {}
    except KeyError:
        return {}


def text(ctx: "PanelContext", value: Any, row: dict[str, Any] | None = None) -> str | None:
    if value is None:
        return None
    if isinstance(value, (list, tuple)):
        value = " ".join(str(v) for v in value)
    s = str(value).strip()
    if not s:
        return None
    m = re.search(r"\s+from\s+([A-Za-z_][\w.\-]*)\s*$", s)
    if m and (quoted(s[:m.start()]) or re.fullmatch(r"[A-Za-z_]\w*", s[:m.start()].strip())):
        try:
            row = ctx.panel_row(m.group(1))
        except KeyError:
            ctx.warn(f"no dataset {m.group(1)!r} for text {s!r}")
            row = {}
        s = s[:m.start()].strip()
    if row is None:
        row = env_row(ctx)
    if quoted(s):
        return ctx.template(V.unquote(s), row)
    if re.fullmatch(r"[A-Za-z_]\w*", s) and s in row:
        from ..style.engine import is_tex
        v = row[s + "_tex"] if is_tex() and (s + "_tex") in row else row[s]
        return None if v is None or (isinstance(v, float) and math.isnan(v)) else str(v)
    if re.fullmatch(r"[A-Za-z_]\w*", s) and ctx.plan.data:
        try:
            ds = ctx.data()
            if ds.has(s):
                vals = ds.frame[s].dropna()
                return str(vals.iloc[0]) if len(vals) else None
        except KeyError:
            pass
    return ctx.template(s, row)


def sci_label(v: float, pos: Any = None) -> str:
    if v == 0 or not np.isfinite(v):
        return "$0$"
    k = int(math.floor(math.log10(abs(v)) + 1e-9))
    m = v / 10 ** k
    if abs(m - round(m)) < 1e-6:
        m = round(m)
    ms = f"{m:g}"
    if ms == "1":
        return f"$10^{{{k}}}$"
    if k == 0:
        return f"${ms}$"
    if ms == "1":
        return f"$10^{{{k}}}$"
    return f"${ms}\\!\\times\\!10^{{{k}}}$"


def formatter(spec: Any):
    from matplotlib.ticker import FormatStrFormatter, FuncFormatter
    s = str(spec).strip()
    if s == "sci":
        return FuncFormatter(sci_label)
    if s in ("g", "%g", "plain"):
        return FuncFormatter(lambda v, p: f"{v:g}".replace("-", "\u2212"))
    if s in ("int", "d", "%d"):
        return FuncFormatter(lambda v, p: f"{int(round(v))}".replace("-", "\u2212"))
    if "%" in s:
        return FuncFormatter(lambda v, p, f=s: (f % v).replace("-", "\u2212"))
    if "{" in s:
        return FuncFormatter(lambda v, p, f=s: f.format(v).replace("-", "\u2212"))
    return FormatStrFormatter(s)


def axis_label(ctx: "PanelContext", axis: str, col: str | None) -> str | None:
    raw = ctx.option(axis + "label")
    if isinstance(raw, dict):
        raw = None
    if raw is None:
        fopts = getattr(getattr(ctx.figure, "plan", None), "options", None)
        if isinstance(fopts, dict) and isinstance(fopts.get(axis + "label"), str):
            raw = fopts[axis + "label"]
    if raw is not None:
        if quoted(raw) or " from " in str(raw):
            return text(ctx, raw)
        return ctx.template(str(raw), env_row(ctx))
    if col is None or not ctx.plan.data:
        return None
    for _, ds in dataset_names(ctx):
        if ds.has(col):
            return ds.quantity(col).axis_label()
    return ctx.data().quantity(col).axis_label()


def scales(ctx: "PanelContext") -> None:
    ax = ctx.ax
    o = ctx.option
    if o("loglog") is True or o("log") is True:
        ax.set_xscale("log")
        ax.set_yscale("log")
    if o("logx") is True:
        ax.set_xscale("log")
    if o("logy") is True:
        ax.set_yscale("log")


def ticks(ctx: "PanelContext", axis: str) -> None:
    from matplotlib.ticker import FixedLocator, MultipleLocator, NullFormatter
    ax = ctx.ax
    a = ax.xaxis if axis == "x" else ax.yaxis
    log = (ax.get_xscale() if axis == "x" else ax.get_yscale()) == "log"
    t = ctx.option(axis + "ticks")
    fmt = ctx.option(axis + "fmt")
    if isinstance(fmt, dict):
        fmt = None
    vals = floats(t) if t is not None and not isinstance(t, dict) else []
    if vals:
        a.set_major_locator(FixedLocator(vals))
        if log:
            a.set_minor_formatter(NullFormatter())
            if fmt is None:
                fmt = "sci"
    step = ctx.option(axis + "step")
    if step is not None and not isinstance(step, dict) and not vals:
        st = number(step)
        if st:
            a.set_major_locator(MultipleLocator(st))
    minor = ctx.option(axis + "minor")
    if minor is not None and not isinstance(minor, dict):
        mv = floats(minor)
        if mv:
            a.set_minor_locator(FixedLocator(mv))
        elif number(minor):
            a.set_minor_locator(MultipleLocator(number(minor)))
    if fmt is not None:
        a.set_major_formatter(formatter(fmt))
    if log and (vals or fmt is not None):
        a.set_minor_formatter(NullFormatter())


def limits(ctx: "PanelContext") -> None:
    ax = ctx.ax
    xl = span_of(ctx.option("xlim"))
    yl = span_of(ctx.option("ylim"))
    if xl:
        ax.set_xlim(*xl)
    if yl:
        ax.set_ylim(*yl)


def title(ctx: "PanelContext") -> None:
    raw = ctx.option("title")
    if raw is None or isinstance(raw, dict):
        return
    t = text(ctx, raw) if quoted(raw) or " from " in str(raw) else ctx.template(str(raw), env_row(ctx))
    if t:
        from ..style.scope import defined
        size = ctx.theme.size("subtitle") if defined("sizes", "subtitle") else ctx.theme.size("key")
        ctx.ax.set_title(t, fontsize=size, color=ctx.theme.color("muted"), fontweight="normal")


def axes(ctx: "PanelContext", x: str | None, y: str | None) -> None:
    ax = ctx.ax
    scales(ctx)
    xl = axis_label(ctx, "x", x)
    yl = axis_label(ctx, "y", y)
    if xl is not None:
        ax.set_xlabel(xl)
    if yl is not None:
        ax.set_ylabel(yl)
    limits(ctx)
    ticks(ctx, "x")
    ticks(ctx, "y")
    title(ctx)


def parse_reference(raw: str) -> dict[str, Any]:
    toks = V.tokens(str(raw))
    out: dict[str, Any] = {"axis": None, "value": None, "label": None, "ls": None, "band": None}
    i = 0
    while i < len(toks):
        t = toks[i]
        if t == "identity":
            out["axis"] = "identity"
        elif t in ("x", "y") and i + 2 < len(toks) and toks[i + 1] == "=":
            out["axis"] = t
            out["value"] = number(toks[i + 2])
            i += 2
        elif quoted(t):
            out["label"] = unquote(t)
        elif t in ("dotted", "dashed", "solid"):
            out["ls"] = {"dotted": ":", "dashed": "--", "solid": "-"}[t]
        elif t.startswith("#") and len(t) in (4, 7):
            out["color"] = t
        elif t == "lw" and i + 1 < len(toks) and number(toks[i + 1]) is not None:
            out["lw"] = float(number(toks[i + 1]))
            i += 1
        elif t == "band" and i + 1 < len(toks) and number(toks[i + 1]) is not None:
            out["band"] = abs(float(number(toks[i + 1])))
            i += 1
        i += 1
    return out


def reference(ctx: "PanelContext") -> None:
    raws = ctx.option("reference")
    if raws is None:
        return
    xl, yl = ctx.ax.get_xlim(), ctx.ax.get_ylim()
    reference_lines(ctx, raws)
    ctx.ax.set_xlim(*xl)
    ctx.ax.set_ylim(*yl)


def defined_role(name: str) -> bool:
    from ..style.scope import defined
    return defined("roles", name)


def reference_lines(ctx: "PanelContext", raws: Any) -> None:
    for raw in (raws if isinstance(raws, list) else [raws]):
        for part in split_items(raw, ";"):
            r = parse_reference(part)
            mark = ctx.theme.refline()
            if defined_role("refline"):
                mark = ctx.theme.mark("refline", "line").with_(label=None)
            order = 95.0
            if r["label"] and r["label"] in ctx.theme.roles:
                mark, _ = ctx.series(r["label"], "line")
                order = order_of(ctx, r["label"])
                r["label"] = ctx.theme.label_of(r["label"])
            if r["ls"]:
                mark = mark.with_(ls=r["ls"])
            if r.get("color"):
                mark = mark.with_(color=r["color"], alpha=1.0)
            if r.get("lw"):
                mark = mark.with_(lw=r["lw"])
            if r["axis"] == "identity":
                marks.identity(ctx.ax, mark)
                if r["band"]:
                    identity_band(ctx, r["band"])
            elif r["axis"] in ("x", "y") and r["value"] is not None:
                marks.refline(ctx.ax, r["value"], mark, axis=r["axis"])
            else:
                ctx.warn(f"reference: cannot read {part!r}")
                continue
            if r["label"] and r["axis"] == "x":
                from matplotlib.transforms import blended_transform_factory
                tr = blended_transform_factory(ctx.ax.transData, ctx.ax.transAxes)
                t = ctx.ax.annotate(r["label"], (r["value"], 1.0), xycoords=tr, xytext=(2.5, -2.0),
                                    textcoords="offset points", ha="left", va="top", fontsize=ctx.theme.size("key"),
                                    color=ctx.theme.color("muted"), annotation_clip=False)
                from ..annotate.core import flip_inside, flush_fixed
                if flush_fixed(ctx):
                    flip_inside(ctx.ax, t)
            elif r["label"]:
                scope = f"panel:{ctx.index}" if "all" in key_option(ctx)[1] else "figure"
                ctx.legend(LegendEntry(f"ref:{r['label']}", r["label"], HandleSpec("line", mark), None, scope,
                                       "main", order))


def identity_band(ctx: "PanelContext", width: float) -> None:
    ax = ctx.ax
    lo = min(ax.get_xlim()[0], ax.get_ylim()[0])
    hi = max(ax.get_xlim()[1], ax.get_ylim()[1])
    d = hi - lo
    xs = np.array([lo - d, hi + d])
    ref = ctx.theme.refline()
    color = ctx.theme.color("band")
    if ax.get_xscale() == "log" and ax.get_yscale() == "log":
        xs = np.geomspace(max(lo, 1e-300) / 10.0, hi * 10.0, 2)
        art = ax.fill_between(xs, xs / 10 ** width, xs * 10 ** width, color=color, alpha=0.2, lw=0,
                              zorder=ref.z - 1)
    else:
        art = ax.fill_between(xs, xs - width, xs + width, color=color, alpha=0.2, lw=0, zorder=ref.z - 1)


def point_labels(ctx: "PanelContext", sub: "Dataset", xs, ys, layer: str | None = None) -> None:
    raws = ctx.option("annotate")
    for raw in (raws if isinstance(raws, list) else [raws]):
        for part in split_items(raw, ";"):
            toks = V.tokens(part)
            if len(toks) != 1 or not sub.has(toks[0]):
                continue
            vals = sub.frame[toks[0]].to_numpy()
            arts = []
            for xv, yv, t in zip(xs, ys, vals):
                if t is None or (isinstance(t, float) and not np.isfinite(t)) or not str(t).strip():
                    continue
                if not (np.isfinite(xv) and np.isfinite(yv)):
                    continue
                arts.append(ctx.ax.annotate(str(t), (xv, yv), xytext=(3.0, 1.0), textcoords="offset points",
                                            ha="left", va="bottom", fontsize=ctx.theme.size("key"),
                                            color=ctx.theme.color("muted"), annotation_clip=False))
            if arts:
                ctx.add(arts, layer)


def span(ctx: "PanelContext") -> None:
    from .. import annotate
    raws = ctx.option("span")
    if raws is None:
        return
    for raw in (raws if isinstance(raws, list) else [raws]):
        toks = V.tokens(str(raw))
        if not toks:
            continue
        axis = "x"
        if toks[0] in ("x", "y"):
            axis = toks.pop(0)
        rng = None
        label = None
        if len(toks) >= 3 and toks[1] == "..":
            rng = (number(toks[0]), number(toks[2]))
            toks = toks[3:]
        elif toks and ".." in toks[0]:
            rng = span_of(toks.pop(0))
        color = None
        for t in toks:
            if quoted(t):
                label = unquote(t)
            elif t.startswith("#") and len(t) in (4, 7):
                color = t
        if not rng or rng[0] is None or rng[1] is None:
            ctx.warn(f"span: cannot read {raw!r}")
            continue
        arts = annotate.span(ctx, rng[0], rng[1], label, axis=axis, color=color)
        if color and arts:
            arts[0].set_alpha(1.0)


def key(ctx: "PanelContext") -> str | None:
    raw, _ = key_option(ctx)
    return raw


def header_text(ctx: "PanelContext") -> tuple[str | None, bool]:
    raw = ctx.option("header")
    if raw is None or isinstance(raw, dict):
        return None, True
    s = str(raw).strip()
    if s.lower() in ("none", "off"):
        return None, True
    rule = True
    if s.lower().startswith("left"):
        rule = False
        s = s[4:].strip()
    return text(ctx, s), rule


def header(ctx: "PanelContext") -> None:
    if ctx.plan.row != 0:
        return
    t, rule = header_text(ctx)
    if not t:
        return
    if rule:
        ctx.header(HeaderBand(t, 0.0, 1.0, "axes", 0, None, True))
    else:
        ctx.header(HeaderBand(t, 0.0, 0.0, "axes", 0, None, False))


def letter(ctx: "PanelContext") -> None:
    raw = ctx.option("letter")
    if not isinstance(raw, str):
        return
    s = raw.strip()
    if not s.lower().startswith("merge") or " from " not in s:
        return
    t = text(ctx, s[5:].strip())
    if t:
        ctx.note([(t, None)], None, merge_letter=True)


def parse_note(ctx: "PanelContext", raw: str) -> tuple[str | None, list[tuple[str, str | None]], dict]:
    toks = V.tokens(str(raw))
    corner_words = []
    i = 0
    while i < len(toks) and toks[i] in CORNER_WORDS:
        corner_words.append(toks[i])
        i += 1
    opts: dict[str, Any] = {}
    lines: list[list] = []
    src = None
    while i < len(toks):
        t = toks[i]
        if quoted(t):
            lines.append([unquote(t), None])
        elif t == "in" and i + 1 < len(toks):
            if lines:
                lines[-1][1] = toks[i + 1]
            i += 1
        elif t == "from" and i + 1 < len(toks):
            src = toks[i + 1]
            i += 1
        else:
            opts[t] = True
        i += 1
    row = None
    if src:
        try:
            row = ctx.panel_row(src)
        except KeyError:
            ctx.warn(f"note: no dataset {src!r}")
            row = {}
    if row is None:
        row = env_row(ctx)
    out = [(ctx.template(t, row), layer) for t, layer in lines]
    corner = " ".join(corner_words) or None
    return corner, out, opts


def note(ctx: "PanelContext") -> None:
    raws = ctx.option("note")
    if raws is None:
        return
    for raw in (raws if isinstance(raws, list) else [raws]):
        corner, lines, _ = parse_note(ctx, raw)
        expanded = []
        for t, layer in lines:
            for part in str(t).split("\n"):
                expanded.append((part, layer))
        if expanded:
            ctx.note(expanded, corner)


def top_axis(ctx: "PanelContext") -> None:
    raw = ctx.option("top-axis")
    if raw is None or isinstance(raw, dict):
        return
    toks = V.tokens(str(raw))
    if len(toks) < 2:
        return
    name, col = toks[0], toks[1]
    tmpl = next((unquote(t) for t in toks[2:] if quoted(t)), "{" + col + "}")
    try:
        ds = ctx.data(name)
    except KeyError:
        from ..data.store import load
        ds = None
        for _, d in dataset_names(ctx):
            if d.source is not None:
                try:
                    ds = load(name, d.source.parent)
                except Exception:
                    ds = None
                break
        if ds is None:
            ctx.warn(f"top-axis: no dataset {name!r}")
            return
    frame = ds.frame
    for k, v in ctx.plan.keys.items():
        if k in frame.columns:
            frame = frame[frame[k] == v]
    if col not in frame.columns or not len(frame):
        return
    from ..data.expr import template_rows
    labels = template_rows(tmpl, frame, dict(ctx.plan.keys))
    tt = ctx.option("top-title")
    title_text, at = None, "left"
    if isinstance(tt, str) and tt.strip():
        tw = V.tokens(tt)
        if tw and tw[0] in ("left", "above"):
            at = tw[0]
            tw = tw[1:]
        title_text = " ".join(unquote(t) for t in tw) or None
    ctx.top_axis(TopAxis([float(v) for v in frame[col]], labels, title_text, at))


def frame(ctx: "PanelContext") -> None:
    raw = ctx.option("frame")
    if raw is None or isinstance(raw, dict):
        return
    toks = V.tokens(str(raw))
    if not toks:
        return
    name = toks[0]
    spec = {"xlo": "xlo", "xhi": "xhi", "ylo": "ylo", "yhi": "yhi"}
    i = 1
    while i < len(toks):
        if i + 2 < len(toks) and toks[i + 1] == "=":
            spec[toks[i]] = toks[i + 2]
            i += 3
        else:
            i += 1
    try:
        row = ctx.panel_row(name)
    except KeyError:
        ctx.warn(f"frame: no dataset {name!r}")
        return
    if not row:
        return

    def val(k):
        v = spec[k]
        n = number(v)
        if n is not None:
            return n
        got = row.get(v)
        try:
            f = float(got)
        except (TypeError, ValueError):
            return None
        return None if not np.isfinite(f) else f

    ax = ctx.ax
    x0, x1, y0, y1 = val("xlo"), val("xhi"), val("ylo"), val("yhi")
    if x0 is not None or x1 is not None:
        cur = ax.get_xlim()
        ax.set_xlim(x0 if x0 is not None else cur[0], x1 if x1 is not None else cur[1])
    if y0 is not None or y1 is not None:
        cur = ax.get_ylim()
        ax.set_ylim(y0 if y0 is not None else cur[0], y1 if y1 is not None else cur[1])


def annotate_text(ctx: "PanelContext") -> None:
    raws = ctx.option("annotate")
    if raws is None:
        return
    for raw in (raws if isinstance(raws, list) else [raws]):
        for part in split_items(raw, ";"):
            toks = V.tokens(part)
            if not toks or toks[0] != "at":
                continue
            opts: dict[str, float] = {}
            for k in ("size", "rotate"):
                if k in toks and toks.index(k) + 1 < len(toks) and number(toks[toks.index(k) + 1]) is not None:
                    opts[k] = float(number(toks[toks.index(k) + 1]))
            skip = {toks.index(k) + 1 for k in opts}
            nums = [number(t) for i, t in enumerate(toks[1:], 1) if number(t) is not None and i not in skip][:2]
            label = next((unquote(t) for t in toks if quoted(t)), None)
            ha = "right" if "right" in toks else ("left" if "left" in toks else "center")
            va = next((v for t, v in (("bottom", "bottom"), ("baseline", "baseline"), ("middle", "center"))
                       if t in toks), "top")
            color = next((t for t in toks if t.startswith("#") and len(t) in (4, 7)), None)
            if len(nums) < 2 or label is None:
                continue
            ctx.ax.text(nums[0], nums[1], text(ctx, f'"{label}"') or label,
                        transform=ctx.ax.transData if "data" in toks else ctx.ax.transAxes,
                        ha=ha, va=va, rotation=opts.get("rotate", 0.0), rotation_mode="anchor",
                        fontsize=max(opts.get("size", 0.0), ctx.theme.size("key")),
                        color=color or ctx.theme.color("muted"), clip_on=False)


def curves(ctx: "PanelContext") -> dict[str, tuple[np.ndarray, np.ndarray, str]]:
    if not hasattr(ctx, "curves"):
        ctx.curves = {}
    return ctx.curves


def remember(ctx: "PanelContext", key: Any, x, y, color: str) -> None:
    curves(ctx)[str(key)] = (np.asarray(x, float), np.asarray(y, float), color)


def labels_along(ctx: "PanelContext") -> None:
    from .. import annotate
    raws = ctx.option("label")
    if raws is None:
        return
    store = curves(ctx)
    for raw in (raws if isinstance(raws, list) else [raws]):
        s = str(raw).strip()
        toks = V.tokens(s)
        if toks and toks[0] == "end" and len(toks) >= 2:
            col = toks[1]
            placed = []
            for g in datasets(ctx):
                if not g.data.has(col) or str(g.key) not in store:
                    continue
                xs, ys, color = store[str(g.key)]
                ok = np.isfinite(xs) & np.isfinite(ys)
                if not ok.any():
                    continue
                i = int(np.argmax(np.where(ok, xs, -np.inf)))
                v = g.data.frame[col].dropna()
                if len(v):
                    placed.append((xs[i], ys[i], str(v.iloc[0])))
            end_labels(ctx, placed)
            continue
        if s.startswith("at"):
            s = s[2:].strip()
        found = []
        for part in split_items(s, ";"):
            pt = V.tokens(part)
            if len(pt) < 3:
                continue
            k = unquote(pt[0])
            xv = number(pt[1])
            label = next((unquote(t) for t in pt[2:] if quoted(t)), None)
            if k not in store or xv is None or label is None:
                continue
            xs, ys, color = store[k]
            ok = np.isfinite(xs) & np.isfinite(ys)
            if not ok.any():
                continue
            o = np.argsort(xs[ok])
            yv = float(np.interp(xv, xs[ok][o], ys[ok][o]))
            found.append((xv, yv, label, color))
        curve_labels(ctx, found)


def curve_labels(ctx: "PanelContext", found: list) -> None:
    from .. import annotate
    if not found:
        return
    lo, hi = ctx.ax.get_xlim()
    near = abs(hi - lo) * 0.12
    order = sorted(range(len(found)), key=lambda k: found[k][1])
    side = {}
    for a in order:
        for b in order:
            if a != b and abs(found[a][0] - found[b][0]) <= near:
                side[a] = "below" if found[a][1] < found[b][1] else side.get(a, "above")
    for k, (xv, yv, label, color) in enumerate(found):
        where = side.get(k)
        if where == "below":
            annotate.value(ctx, xv, yv, label, dx=0.0, dy=-CURVE_GAP, ha="left", va="top", color=color, size="key")
        elif where == "above":
            annotate.value(ctx, xv, yv, label, dx=0.0, dy=CURVE_GAP, ha="right", va="bottom", color=color,
                           size="key")
        else:
            annotate.value(ctx, xv, yv, label, dx=0.0, dy=CURVE_GAP, ha="center", va="bottom", color=color,
                           size="key")


END_GAP = 4.0
CURVE_GAP = 4.0


def repel(ys: list[float], step: float) -> list[float]:
    if not ys:
        return []
    order = sorted(range(len(ys)), key=lambda k: ys[k])
    out = [float(ys[k]) for k in order]
    for _ in range(50):
        moved = False
        for a in range(len(out) - 1):
            gap = out[a + 1] - out[a]
            if gap < step - 1e-9:
                push = 0.5 * (step - gap)
                out[a] -= push
                out[a + 1] += push
                moved = True
        if not moved:
            break
    res = [0.0] * len(ys)
    for k, v in zip(order, out):
        res[k] = v
    return res


def end_labels(ctx: "PanelContext", placed: list) -> None:
    from .. import annotate
    if not placed:
        return
    seen = {}
    for x, y, t in placed:
        if t not in seen or x > seen[t][0]:
            seen[t] = (x, y, t)
    items = list(seen.values())
    ax = ctx.ax
    size = ctx.theme.size("offscale")
    scale = 72.0 / ax.figure.dpi
    try:
        disp = [ax.transData.transform((x, y))[1] * scale for x, y, _ in items]
    except Exception:
        disp = [0.0] * len(items)
    moved = repel(disp, size * 1.05)
    for (x, y, t), d0, d1 in zip(items, disp, moved):
        annotate.value(ctx, x, y, t, dx=END_GAP, dy=d1 - d0, ha="left", va="center", color=ctx.theme.color("muted"))


def glyphs(ctx: "PanelContext") -> None:
    raws = ctx.option("glyph")
    if raws is None:
        return
    for raw in (raws if isinstance(raws, list) else [raws]):
        toks = V.tokens(str(raw))
        if len(toks) < 4 or toks[1] != "at":
            ctx.warn(f"glyph: cannot read {raw!r}")
            continue
        name = toks[0]
        nums = []
        i = 2
        while i < len(toks) and len(nums) < 2:
            if toks[i] != ",":
                nums.append(number(toks[i]))
            i += 1
        width = 36.0
        params: dict[str, Any] = {"raw": str(raw)}
        while i < len(toks):
            t = toks[i]
            if t in ("width", "scale") and i + 1 < len(toks):
                w = toks[i + 1]
                width = length_pt(w)
                params[t] = width
                i += 2
                continue
            i += 1
        if None in nums or len(nums) < 2:
            continue
        try:
            ctx.place(name, (nums[0], nums[1]), width, "axes", **params)
        except Exception as e:
            ctx.warn(f"glyph {name}: {type(e).__name__}: {e}")


def length_pt(s: str) -> float:
    s = str(s).strip()
    for unit, k in (("in", 72.0), ("pt", 1.0), ("cm", 72.0 / 2.54), ("mm", 72.0 / 25.4)):
        if s.endswith(unit):
            return float(s[:-len(unit)]) * k
    return float(s)


def spread_kind(ctx: "PanelContext", sub: "Dataset", y: str) -> str | None:
    raw = ctx.option("spread")
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    m = sub.meta.get(y)
    if m is not None and m.extra.get("spread"):
        return "computed"
    if isinstance(sub.attrs.get("spread"), dict):
        return "computed"
    return None


def yerr(sub: "Dataset", y: str) -> np.ndarray | None:
    e = sub.err(y)
    if e is None:
        return None
    if (np.nanmin(e[0], initial=0.0) < 0) or (np.nanmin(e[1], initial=0.0) < 0):
        return None
    return np.vstack([e[0], e[1]])


def draw_group(ctx: "PanelContext", g: Group, x: str, y: str, form: str | None = None, legend: bool = True,
               scope: str | None = None) -> str | None:
    sub = g.data
    if not sub.has(x) or not sub.has(y):
        return None
    form = form or draw_form(ctx, g.dataset, g.key, default_form(ctx, g.key, sub, y))
    xs = np.asarray(sub.col(x), dtype=float)
    ys = np.asarray(sub.col(y), dtype=float)
    fl = flags(ctx, sub)
    err = yerr(sub, y)
    spread = spread_kind(ctx, sub, y)
    ax = ctx.ax
    plain = ~(fl["hollow"] | fl["open"] | fl["second"])
    mark, layer = mark_for(ctx, g.key, form)
    lc = (ctx, layer)
    handle = form
    if form in ("line", "step", "linepoint"):
        o = np.argsort(xs, kind="stable")
        if form == "linepoint":
            marks.linepoint(ax, xs[o], ys[o], mark, lc)
        else:
            marks.line(ax, xs[o], ys[o], mark, lc, step="mid" if form == "step" else None)
        if err is not None:
            marks.band(ax, xs[o], ys[o] - err[0][o], ys[o] + err[1][o], mark, lc)
            handle = "band" if form == "line" else form
        remember(ctx, g.key, xs[o], ys[o], mark.color)
    elif form in ("band", "fill"):
        o = np.argsort(xs, kind="stable")
        if err is not None:
            marks.band(ax, xs[o], ys[o] - err[0][o], ys[o] + err[1][o], mark, lc)
        else:
            marks.band(ax, xs[o], np.zeros_like(ys[o]), ys[o], mark, lc)
        handle = "band"
    else:
        for name, mask in (("plain", plain), ("hollow", fl["hollow"] & ~fl["open"] & ~fl["second"]),
                           ("second", fl["second"] & ~fl["open"]), ("open", fl["open"])):
            if not mask.any():
                continue
            m2, _ = mark_for(ctx, g.key, form, () if name == "plain" else (name,))
            e2 = None if err is None else err[:, mask]
            if form in ("points", "dots", "whisker") or (spread and spread not in ("bars", "measured")):
                if e2 is not None and form != "dots":
                    marks.whisker(ax, xs[mask], ys[mask], e2, m2, lc)
                    handle = "whisker" if name == "plain" else handle
                else:
                    marks.point(ax, xs[mask], ys[mask], m2, lc)
                    handle = "points" if name == "plain" else handle
            else:
                if e2 is not None:
                    marks.errorbar(ax, xs[mask], ys[mask], e2, m2, lc)
                    handle = "errorbar" if name == "plain" else handle
                else:
                    marks.point(ax, xs[mask], ys[mask], m2, lc)
                    handle = "points" if name == "plain" else handle
            if name != "plain":
                legend_flag(ctx, name, layer=None)
        if not plain.any():
            handle = "whisker" if (err is not None and spread) else ("errorbar" if err is not None else "points")
    if legend and form != "dots":
        legend_series(ctx, g.key, handle, mark, layer, sub=sub, scope=scope)
    return handle


def finish_panel(ctx: "PanelContext", x: str | None, y: str | None) -> None:
    axes(ctx, x, y)
    frame(ctx)
    reference(ctx)
    span(ctx)
    annotate_text(ctx)
    labels_along(ctx)
    glyphs(ctx)
    top_axis(ctx)
    header(ctx)
    letter(ctx)
    note(ctx)
