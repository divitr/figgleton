from __future__ import annotations

import itertools
import re
from dataclasses import replace
from pathlib import Path
from typing import Any

from ..data.store import Dataset, find, load
from ..kinds.base import FLAGS, lookup
from ..plan import FigurePlan, PanelPlan
from ..types import CORNERS, MEDIA, MEDIUM_ALIASES, MEDIUM_WORDS, Diagnostic, SpecError, canonical, error, warning
from . import values as V
from .ast import FIGURE_FIELDS, Field, FigureSpec, PanelSpec, ProjectSpec
from .diagnostics import suggest

WIDTHS = {"wide", "col", "full", "half", "slide"}
SHAPES = {"tall", "short", "square"}
COLUMN_KINDS = {"xy", "strip", "parity", "heatmap"}
IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
SIZES = WIDTHS | SHAPES
FIGURE_FLAGS = SIZES | {"nolegend", "noletters", "draft"}
AXIS_KEYED = {"xlim", "ylim", "xticks", "yticks", "xstep", "ystep", "xfmt", "yfmt", "xlabel", "ylabel"}
RESOLVER_FLAGS = {"overlay"}
LEGEND_WHERE = {"above", "below", "right", "left", "inside", "none", "panel", "rows", "off"}


def slug(v: Any) -> str:
    s = str(v).lower()
    return "".join(c if c.isalnum() else "_" for c in s).strip("_")


def qualifier_parts(q: str | None) -> tuple[set[str], str | None]:
    if not q:
        return set(), None
    parts = [p for p in re.split(r"[,\s]+", q) if p]
    media = {canonical(p) for p in parts if p in MEDIUM_WORDS}
    rest = [p for p in parts if p not in MEDIUM_WORDS]
    return media, (" ".join(rest) if rest else None)


def matches(value: Any, key: str) -> bool:
    s = str(value)
    return s == key or s.lower() == key.lower() or slug(s) == slug(key)


class Resolver:
    def __init__(self, project: ProjectSpec, medium: str, data_root: Path) -> None:
        self.project = project
        self.medium = canonical(medium)
        self.data_root = Path(data_root)
        self.cache: dict[str, Dataset] = {}
        self.diagnostics: list[Diagnostic] = []

    def warn(self, message: str, span=None, hint: str | None = None) -> None:
        self.diagnostics.append(warning(message, span, hint))

    def fail(self, message: str, span=None, hint: str | None = None) -> None:
        self.diagnostics.append(error(message, span, hint))

    def dataset(self, name: str, span) -> Dataset | None:
        if name in self.cache:
            return self.cache[name]
        try:
            path = find(name, self.data_root)
        except Exception:
            path = None
        if path is None:
            from ..data.store import names
            try:
                known = names(self.data_root)
            except Exception:
                known = []
            self.fail(f"no dataset named {name!r} in {self.data_root}", span, suggest(name, known))
            return None
        try:
            ds = load(name, self.data_root)
        except Exception as e:
            self.fail(f"cannot load dataset {name!r}: {type(e).__name__}: {e}", span)
            return None
        ds = self.apply_quantities(ds)
        self.cache[name] = ds
        return ds

    def apply_quantities(self, ds: Dataset) -> Dataset:
        from ..data.meta import ColumnMeta, Quantity
        for q in self.project.quantities:
            targets = [c for c in ds.frame.columns if c == q.name or
                       (ds.meta.get(c) and ds.meta[c].quantity and ds.meta[c].quantity.name == q.name)]
            for c in targets:
                cm = ds.meta.get(c, ColumnMeta())
                cm = cm.with_quantity(Quantity(c, q.symbol, q.label, q.unit))
                if q.extra:
                    extra = dict(cm.extra)
                    extra["quantity"] = quantity_extra(q.extra)
                    cm = replace(cm, extra=extra)
                ds.meta[c] = cm
        return ds

    def pick(self, fields: list[Field]) -> list[Field]:
        groups: dict[tuple[str, str | None], list[tuple[set[str], Field]]] = {}
        order: list[tuple[str, str | None]] = []
        for f in fields:
            media, keypart = qualifier_parts(f.qualifier)
            k = (f.key, keypart)
            if k not in groups:
                groups[k] = []
                order.append(k)
            groups[k].append((media, f))
        out = []
        for k in order:
            got = groups[k]
            special = [f for m, f in got if self.medium in m]
            general = [f for m, f in got if not m]
            out.extend(special or general)
        return out

    def options(self, kind, panel: PanelSpec, defaults: dict) -> tuple[dict[str, Any], set[str]]:
        specs = kind.field_specs()
        out: dict[str, Any] = dict(defaults)
        keyed: set[str] = set()
        try:
            out.update(kind.head(panel.head, panel.span) or {})
        except SpecError as e:
            self.diagnostics.extend(e.diagnostics)
        except Exception as e:
            self.fail(f"{panel.kind}: cannot read head {panel.head!r}: {e}", panel.span)
        for flagname in panel.flags():
            if flagname in FLAGS or flagname in specs or flagname in RESOLVER_FLAGS:
                out[flagname] = True
            elif not getattr(kind, "statements", False):
                self.warn(f"{panel.kind}: unknown flag {flagname!r}", panel.span,
                          suggest(flagname, sorted(FLAGS | set(specs))))
        for f in self.pick(panel.fields):
            _, keypart = qualifier_parts(f.qualifier)
            spec = specs.get(f.key)
            if spec is None:
                hint = suggest(f.key, list(specs))
                if f.key in FIGURE_FIELDS and not hint:
                    hint = f"{f.key!r} is a figure field; dedent it to the figure level"
                self.warn(f"{panel.kind}: unknown field {f.key!r}", f.span, hint)
                if keypart:
                    prev = out.get(f.key)
                    prev = dict(prev) if isinstance(prev, dict) else ({} if prev is None else {"*": prev})
                    prev[keypart] = f.raw
                    out[f.key] = prev
                    keyed.add(f.key)
                else:
                    out[f.key] = f.raw
                continue
            try:
                if keypart:
                    prev = out.get(f.key)
                    prev = dict(prev) if isinstance(prev, dict) else ({} if prev is None else {"*": prev})
                    prev[keypart] = spec.parse(f)
                    out[f.key] = prev
                    keyed.add(f.key)
                elif spec.keyed:
                    got = V.keyed(f, lambda s, sp=spec, ff=f: sp.parse(Field(ff.key, None, s, ff.span)))
                    prev = out.get(f.key)
                    if isinstance(prev, dict) and set(got) == {"*"}:
                        prev = dict(prev)
                        prev["*"] = got["*"]
                        got = prev
                    out[f.key] = got
                    keyed.add(f.key)
                elif spec.multi:
                    out.setdefault(f.key, []).append(spec.parse(f))
                else:
                    out[f.key] = spec.parse(f)
            except SpecError as e:
                self.diagnostics.extend(e.diagnostics)
            except Exception as e:
                self.fail(f"{panel.kind}: cannot read {f.key}: {type(e).__name__}: {e}", f.span)
        return out, keyed

    def figure_option(self, figure: FigureSpec, key: str) -> Field | None:
        fields = list(figure.get(key))
        for alias, target in MEDIUM_ALIASES.items():
            if target == key:
                fields = list(figure.get(alias)) + fields
        got = self.pick(fields)
        return got[-1] if got else None

    def steps(self, figure: FigureSpec) -> list[frozenset[str]]:
        if self.medium not in ("slides", "poster"):
            return []
        f = self.figure_option(figure, "reveal")
        raw = f.raw if f else None
        items: list[str] | None = None
        if raw is None:
            for p in figure.panels:
                for pf in self.pick(p.get("reveal")):
                    raw = pf.raw
                    if raw.strip() in ("cumulative", "stages", "each"):
                        items = [V.unquote(x) for x in V.split_top(p.head, ",") if x]
        if not raw:
            return []
        if items is not None:
            return [frozenset(items[:k]) for k in range(1, len(items) + 1)]
        names = [V.unquote(x) for x in V.split_top(raw, ",")]
        out, acc = [], []
        for n in names:
            if n and n not in ("none", "nothing"):
                acc.append(n)
            out.append(frozenset(acc))
        return out

    def check_columns(self, kind, ps: PanelSpec, opts: dict, data: dict[str, Dataset]) -> None:
        if kind.name not in COLUMN_KINDS or not data:
            return
        known: set[str] = set()
        for ds in data.values():
            known.update(str(c) for c in ds.frame.columns)
        if not known:
            return
        wanted: list[tuple[str, str]] = []

        def add(field: str, value: Any) -> None:
            if isinstance(value, dict):
                for v in value.values():
                    add(field, v)
                return
            if isinstance(value, (list, tuple)):
                for v in value:
                    add(field, v)
                return
            if not isinstance(value, str):
                return
            name = value.strip().split("=", 1)[0].strip() if field in ("cols", "rows") else value.strip()
            if IDENT.fullmatch(name):
                wanted.append((field, name))

        for field in ("x", "y", "category", "cols", "rows"):
            add(field, opts.get(field))
        by = opts.get("by")
        if isinstance(by, str) and by.strip() not in ("series", "none", ""):
            add("by", by)
        for field, name in wanted:
            if name not in known:
                self.fail(f"{ps.kind}: no column {name!r} ({field}) in {', '.join(sorted(n for n in data if n != 'main'))}",
                          ps.span, suggest(name, sorted(known)))

    def figure(self, figure: FigureSpec) -> list[FigurePlan]:
        media = self.figure_option(figure, "media")
        if media is not None:
            allowed = set(V.items(media)) | set(V.words(media))
            bad = [m for m in allowed if m not in MEDIUM_WORDS and m != ","]
            allowed = {canonical(m) for m in allowed}
            for m in bad:
                self.warn(f"unknown medium {m!r}", media.span, suggest(m, MEDIA))
            if self.medium not in allowed:
                return []
        for flagname in figure.flags:
            if flagname not in FIGURE_FLAGS:
                self.warn(f"unknown figure flag {flagname!r}", figure.span,
                          suggest(flagname, sorted(FIGURE_FLAGS)) or "flags: " + ", ".join(sorted(FIGURE_FLAGS)))
        size = next((f for f in figure.flags if f in WIDTHS), "wide")
        shape = next((f for f in figure.flags if f in SHAPES), None)
        default_data = self.figure_option(figure, "data")
        blocks = []
        inputs: list[Path] = []
        from ..kinds.base import names as kind_names
        for b, ps in enumerate(figure.panels):
            kind, defaults = lookup(ps.kind)
            if kind is None:
                self.warn(f"unknown kind {ps.kind!r}", ps.span,
                          suggest(ps.kind, kind_names() + sorted(FIGURE_FIELDS)))
                continue
            opts, keyed = self.options(kind, ps, defaults)
            data: dict[str, Dataset] = {}
            names = opts.get("data") or ([ps.name] if ps.name else (V.items(default_data) if default_data else []))
            if isinstance(names, str):
                names = [names]
            for i, n in enumerate(names):
                ds = self.dataset(n, ps.span)
                if ds is not None:
                    if i == 0:
                        data["main"] = ds
                    data.setdefault(n, ds)
                    if ds.source and ds.source not in inputs:
                        inputs.append(ds.source)
            self.check_columns(kind, ps, opts, data)
            if opts.get("where"):
                data = self.apply_where(ps, str(opts["where"]), data)
            try:
                keys_list = kind.expand(ps, opts, data) or [{}]
            except Exception as e:
                self.fail(f"{ps.kind}: expand failed: {type(e).__name__}: {e}", ps.span)
                keys_list = [{}]
            if keys_list == [{}]:
                keys_list = self.facets(ps, opts, data)
            blocks.append((b, kind, ps, opts, keyed, data, keys_list))
        panels = self.arrange(blocks)
        panels = self.when(figure, panels)
        rows, cols = self.compact(panels)
        self.resolve_keyed(panels, blocks)
        plan = FigurePlan(figure.id, size, panels, (rows, cols), medium=self.medium, inputs=inputs)
        if shape:
            plan.options["shape"] = shape
        if "nolegend" in figure.flags:
            plan.legend["where"] = "none"
        if "noletters" in figure.flags:
            plan.letters["show"] = False
        plan.steps = self.steps(figure)
        self.figure_level(figure, plan)
        return self.variants(figure, plan)

    def apply_where(self, ps: PanelSpec, cond: str, data: dict[str, Dataset]) -> dict[str, Dataset]:
        from ..data.expr import names_in
        from ..data.transforms import where
        try:
            used = names_in(cond)
        except Exception as e:
            self.fail(f"{ps.kind}: where: cannot read {cond!r}: {e}", ps.span)
            return data
        out: dict[str, Dataset] = {}
        hit = False
        for role, ds in data.items():
            cols = set(ds.columns)
            if used and used & cols and used <= cols | {"pct", "abs", "isfinite", "not", "and", "or"}:
                try:
                    out[role] = where(ds, cond)
                    hit = True
                    continue
                except Exception as e:
                    self.warn(f"{ps.kind}: where {cond!r} failed on {ds.name!r}: {e}", ps.span)
            out[role] = ds
        if data and not hit:
            known = sorted({c for ds in data.values() for c in ds.columns})
            self.warn(f"{ps.kind}: where {cond!r} names no column of the panel data", ps.span,
                      suggest(sorted(used)[0], known) if used else None)
        return out

    def facet_axis(self, ps: PanelSpec, spec: str | None, main: Dataset | None) -> tuple[str | None, list]:
        if not spec:
            return None, [None]
        name, _, explicit = spec.partition("=")
        name = name.strip()
        if name == "y":
            return "y", []
        wanted = [V.unquote(x) for x in V.split_top(explicit, ",") if x] if explicit.strip() else None
        if main is None:
            return name, (wanted or [None])
        if not main.has(name):
            self.warn(f"{ps.kind}: no column {name!r} to facet on in {main.name!r}", ps.span,
                      suggest(name, main.columns))
            return None, [None]
        levels = main.levels(name)
        if wanted is None:
            return name, levels
        out = []
        for w in wanted:
            hit = next((lv for lv in levels if matches(lv, w)), None)
            if hit is None:
                self.warn(f"{ps.kind}: {name} has no level {w!r}", ps.span, suggest(w, [str(x) for x in levels]))
            else:
                out.append(hit)
        return name, out or [None]

    def facets(self, ps: PanelSpec, opts: dict, data: dict[str, Dataset]) -> list[dict[str, Any]]:
        main = data.get("main")
        ys = opts.get("y") or []
        if isinstance(ys, str):
            ys = [ys]
        multi_y = len(ys) > 1 and not opts.get("overlay")
        rname, rlev = self.facet_axis(ps, opts.get("rows") if isinstance(opts.get("rows"), str) else None, main)
        cname, clev = self.facet_axis(ps, opts.get("cols") if isinstance(opts.get("cols"), str) else None, main)
        rdim: list[dict] = [{}] if rname in (None, "y") else [{rname: v} for v in rlev if v is not None] or [{}]
        cdim: list[dict] = [{}] if cname in (None, "y") else [{cname: v} for v in clev if v is not None] or [{}]
        ydim = [{"y": y} for y in ys] if multi_y else [{}]
        has_r = rname not in (None, "y") and rdim != [{}]
        has_c = cname not in (None, "y") and cdim != [{}]
        if multi_y:
            if cname == "y":
                cdim = [dict(c, **y) for y in ydim for c in cdim] if has_c else ydim
                has_c = True
            elif rname == "y" or has_c:
                rdim = [dict(y, **r) for y in ydim for r in rdim]
                has_r = True
            elif has_r:
                cdim = ydim
                has_c = True
            else:
                return [dict(y) for y in ydim]
        if not has_r and not has_c:
            return [{}]
        out = []
        for (ri, r), (ci, c) in itertools.product(enumerate(rdim), enumerate(cdim)):
            k = dict(r)
            k.update(c)
            k["_r"] = ri if has_r else 0
            k["_c"] = ci if has_c else 0
            out.append(k)
        return out

    def arrange(self, blocks) -> list[PanelPlan]:
        from ..layout.grid import infer
        panels: list[PanelPlan] = []
        row0 = 0
        pool: list = []

        def flush():
            nonlocal row0
            if not pool:
                return
            rows, cols = infer(len(pool))
            for j, (b, kind, ps, opts, data, keys) in enumerate(pool):
                panels.append(self.panel(len(panels), kind, ps, opts, data, keys, row0 + j // cols, j % cols, b))
            row0 += rows
            pool.clear()

        for b, kind, ps, opts, keyed, data, keys_list in blocks:
            faceted = any("_r" in k or "_c" in k for k in keys_list)
            if not faceted:
                pool.extend((b, kind, ps, opts, data, k) for k in keys_list)
                continue
            flush()
            nr = max(k.get("_r", 0) for k in keys_list) + 1
            for keys in keys_list:
                panels.append(self.panel(len(panels), kind, ps, opts, data, keys, row0 + keys.get("_r", 0),
                                         keys.get("_c", 0), b))
            row0 += nr
        flush()
        return panels

    def panel(self, i, kind, ps, opts, data, keys, row, col, block) -> PanelPlan:
        clean = {k: v for k, v in keys.items() if not k.startswith("_")}
        filtered = {}
        for role, ds in data.items():
            eq = {k: v for k, v in clean.items() if k != "y" and ds.has(k)}
            filtered[role] = ds.select(**eq) if eq else ds
        return PanelPlan(i, kind.name, ps, clean, filtered, dict(opts), row, col, block)

    def when(self, figure: FigureSpec, panels: list[PanelPlan]) -> list[PanelPlan]:
        fig_when = self.figure_option(figure, "when")
        out = []
        for p in panels:
            cond = p.options.get("when")
            if cond is None and fig_when is not None:
                cond = fig_when.raw
            if cond is None or self.keep(p, str(cond)):
                out.append(p)
        for i, p in enumerate(out):
            p.index = i
        return out

    def keep(self, p: PanelPlan, cond: str) -> bool:
        cond = cond.strip()
        main = p.data.get("main")
        if main is None:
            return False
        if cond.lower() in ("data", "any", "yes", "true", "nonempty", ""):
            return len(main) > 0
        if main.has(cond):
            col = main.frame[cond]
            return bool(len(main) > 0 and col.notna().any())
        try:
            from ..data.expr import evaluate
            got = evaluate(cond, main.frame)
        except Exception as e:
            self.warn(f"when: cannot evaluate {cond!r}: {e}", p.spec.span,
                      suggest(cond, main.columns) or "use 'when: data' or a column name")
            return len(main) > 0
        try:
            import numpy as np
            return bool(np.any(got))
        except Exception:
            return bool(got)

    def compact(self, panels: list[PanelPlan]) -> tuple[int, int]:
        if not panels:
            return 1, 1
        rows = sorted({p.row for p in panels})
        cols = sorted({p.col for p in panels})
        rmap = {r: i for i, r in enumerate(rows)}
        cmap = {c: i for i, c in enumerate(cols)}
        for p in panels:
            p.row, p.col = rmap[p.row], cmap[p.col]
        return len(rows), len(cols)

    def resolve_keyed(self, panels: list[PanelPlan], blocks) -> None:
        keyed_by_block = {b: keyed for b, _, _, _, keyed, _, _ in blocks}
        span_by_block = {b: ps for b, _, ps, _, _, _, _ in blocks}
        values: dict[int, set[str]] = {}
        for p in panels:
            values.setdefault(p.block, set()).update(str(v) for v in p.keys.values())
        warned: set[tuple[int, str, str]] = set()
        for p in panels:
            known = values.get(p.block, set())
            for name in keyed_by_block.get(p.block, set()):
                v = p.options.get(name)
                if not isinstance(v, dict):
                    continue
                ks = [k for k in v if k != "*"]
                if not ks:
                    p.options[name] = v.get("*")
                    continue
                panel_keyed = name in AXIS_KEYED or any(any(matches(kv, k) for kv in known) for k in ks)
                if not panel_keyed:
                    continue
                for k in ks:
                    if not any(matches(kv, k) for kv in known) and (p.block, name, k) not in warned:
                        warned.add((p.block, name, k))
                        ps = span_by_block[p.block]
                        self.warn(f"{ps.kind}: {name} key {k!r} matches no panel", ps.span,
                                  suggest(k, sorted(known)) or ("panel keys: " + ", ".join(sorted(known))
                                                                if known else "this panel is not faceted"))
                hit = next((v[k] for k in ks for kv in p.keys.values() if matches(kv, k)), None)
                p.options[name] = hit if hit is not None else v.get("*")

    def figure_level(self, figure: FigureSpec, plan: FigurePlan) -> None:
        for key in ("letters", "legend", "share", "layout", "height", "caption", "aspect", "row-labels",
                    "col-labels", "title", "note", "ghost", "widths", "heights", "order", "size", "xlabel", "ylabel",
                    "stack-label", "width", "sizes", "rc"):
            f = self.figure_option(figure, key)
            if f is None:
                continue
            plan.options[key] = f.raw
            try:
                getattr(self, "fig_" + key.replace("-", "_"), lambda *_: None)(f, plan)
            except SpecError as e:
                self.diagnostics.extend(e.diagnostics)
            except Exception as e:
                self.fail(f"{key}: cannot read {f.raw!r}: {type(e).__name__}: {e}", f.span)
        if "share" not in plan.options:
            if plan.grid[0] > 1:
                plan.share_x = "col"
            if plan.grid[1] > 1 and plan.panels and all(p.kind == plan.panels[0].kind for p in plan.panels):
                plan.share_y = "row"

    def fig_caption(self, f: Field, plan: FigurePlan) -> None:
        plan.caption = V.unquote(f.raw)

    def fig_title(self, f: Field, plan: FigurePlan) -> None:
        plan.options["title"] = V.unquote(f.raw)

    def fig_xlabel(self, f: Field, plan: FigurePlan) -> None:
        plan.options["xlabel"] = V.unquote(f.raw)

    def fig_ylabel(self, f: Field, plan: FigurePlan) -> None:
        plan.options["ylabel"] = V.unquote(f.raw)

    def fig_stack_label(self, f: Field, plan: FigurePlan) -> None:
        plan.options["stack-label"] = V.unquote(f.raw)

    def fig_height(self, f: Field, plan: FigurePlan) -> None:
        from ..style.venues import length
        try:
            plan.height = length(f.raw)
        except ValueError:
            self.fail(f"height: bad length {f.raw!r}", f.span, "e.g. 2.4in, 6cm, 180pt")

    def fig_size(self, f: Field, plan: FigurePlan) -> None:
        w = f.raw.strip()
        if w in WIDTHS:
            plan.size = w

    def fig_letters(self, f: Field, plan: FigurePlan) -> None:
        raw = " ".join(f.raw.split()).lower()
        if raw in ("none", "off", "no", "false"):
            plan.letters["show"] = False
            return
        plan.letters["show"] = True
        for c in CORNERS:
            if c in raw:
                plan.letters["corner"] = c
                raw = raw.replace(c, "")
        for w in raw.split():
            if w in ("merge", "merged"):
                plan.letters["merge"] = True
            elif w in ("outside", "inside", "bold", "upper", "plain"):
                plan.letters[w] = True
            elif w:
                self.warn(f"letters: unknown word {w!r}", f.span,
                          suggest(w, list(CORNERS) + ["none", "merge", "outside", "bold"]))

    def fig_legend(self, f: Field, plan: FigurePlan) -> None:
        ws = V.words(f)
        i = 0
        while i < len(ws):
            w = ws[i]
            if w in ("ncol", "cols") and i + 2 < len(ws) and ws[i + 1] == "=":
                plan.legend["ncol"] = int(ws[i + 2])
                i += 3
                continue
            if w == "panel" and i + 1 < len(ws):
                plan.legend["where"] = "panel"
                plan.legend["panel"] = ws[i + 1]
                i += 2
                continue
            if w in LEGEND_WHERE:
                plan.legend["where"] = "none" if w == "off" else w
            elif " ".join(ws[i:i + 2]) in CORNERS:
                plan.legend["corner"] = " ".join(ws[i:i + 2])
                i += 2
                continue
            elif w != ",":
                self.warn(f"legend: unknown word {w!r}", f.span, suggest(w, sorted(LEGEND_WHERE) + ["ncol"]))
            i += 1

    def fig_share(self, f: Field, plan: FigurePlan) -> None:
        ws = [w for w in re.split(r"[,\s]+", f.raw.strip().lower()) if w]
        plan.share_x = plan.share_y = "none"
        scope = "all" if "all" in ws else None
        if "both" in ws or ("x" in ws and "y" in ws and scope is None and "row" not in ws and "col" not in ws):
            plan.share_x, plan.share_y = "col", "row"
        if "x" in ws:
            plan.share_x = scope or ("row" if "row" in ws else "col")
        if "y" in ws:
            plan.share_y = scope or ("col" if "col" in ws else "row")
        for w in ws:
            if w not in ("x", "y", "both", "none", "all", "row", "col", "labels", "ticklabels"):
                self.warn(f"share: unknown word {w!r}", f.span, suggest(w, ["x", "y", "both", "none", "all"]))

    def fig_row_labels(self, f: Field, plan: FigurePlan) -> None:
        plan.options["row-labels"] = V.items(f) if "," in f.raw or f.raw.startswith('"') else V.words(f)

    def fig_col_labels(self, f: Field, plan: FigurePlan) -> None:
        plan.options["col-labels"] = V.items(f) if "," in f.raw or f.raw.startswith('"') else V.words(f)

    def ratios(self, f: Field) -> list[float]:
        try:
            return [float(x) for x in V.items(f)]
        except ValueError:
            self.fail(f"{f.key}: expected numbers like 2, 1", f.span)
            return []

    def fig_widths(self, f: Field, plan: FigurePlan) -> None:
        got = self.ratios(f)
        if got and len(got) == plan.grid[1]:
            plan.width_ratios = got
        elif got:
            self.warn(f"widths: {len(got)} values for {plan.grid[1]} columns", f.span)

    def fig_heights(self, f: Field, plan: FigurePlan) -> None:
        got = self.ratios(f)
        if got and len(got) == plan.grid[0]:
            plan.height_ratios = got
        elif got:
            self.warn(f"heights: {len(got)} values for {plan.grid[0]} rows", f.span)

    def fig_layout(self, f: Field, plan: FigurePlan) -> None:
        if set(f.raw.lower().replace(",", " ").split()) <= {"stack", "stacked", "open", "groups", "below"}:
            return
        shape = V.grid_shape(f.raw)
        if shape:
            rows, cols = shape
            if rows * cols < len(plan.panels):
                self.warn(f"layout {rows}x{cols} has room for {rows * cols} of {len(plan.panels)} panels", f.span)
                rows = -(-len(plan.panels) // cols)
            for j, p in enumerate(plan.panels):
                p.row, p.col, p.rowspan, p.colspan = j // cols, j % cols, 1, 1
            plan.grid = (rows, cols)
            return
        grid = V.areas(f.raw)
        if grid is None:
            self.fail(f"layout: expected '2x3' or area rows like \"a a b / c d b\", got {f.raw!r}", f.span,
                      "every area row needs the same number of cells")
            return
        names = []
        for row in grid:
            for cell in row:
                if cell not in (".", "_") and cell not in names:
                    names.append(cell)
        by_name = {}
        for j, p in enumerate(plan.panels):
            by_name[chr(97 + j)] = p
            if p.spec.name and p.spec.name not in by_name:
                by_name[p.spec.name] = p
        for cell in names:
            rs = [r for r, row in enumerate(grid) if cell in row]
            cs = [c for row in grid for c, x in enumerate(row) if x == cell]
            p = by_name.get(cell)
            if p is None:
                self.warn(f"layout: area {cell!r} names no panel", f.span, suggest(cell, list(by_name)))
                continue
            p.row, p.col = min(rs), min(cs)
            p.rowspan, p.colspan = max(rs) - min(rs) + 1, max(cs) - min(cs) + 1
            if sum(row.count(cell) for row in grid) != p.rowspan * p.colspan:
                self.fail(f"layout: area {cell!r} is not a rectangle", f.span)
        placed = {id(by_name[c]) for c in names if c in by_name}
        missing = [chr(97 + j) for j, p in enumerate(plan.panels) if id(p) not in placed]
        if missing:
            self.warn(f"layout: panels {', '.join(missing)} have no area and are dropped", f.span)
            plan.panels = [p for p in plan.panels if id(p) in placed]
            for j, p in enumerate(plan.panels):
                p.index = j
        plan.grid = (len(grid), len(grid[0]))

    def variants(self, figure: FigureSpec, plan: FigurePlan) -> list[FigurePlan]:
        f = self.figure_option(figure, self.medium)
        if f is None:
            return [plan]
        ws = [w for w in V.words(f) if w != ","]
        if not ws:
            return [plan]
        if ws[0] in ("skip", "none", "off"):
            return []
        if ws[0] == "split":
            if len(ws) < 2:
                self.fail(f"{self.medium}: split needs a key, as in 'split system'", f.span)
                return [plan]
            key = ws[1]
            levels: list[Any] = []
            for p in plan.panels:
                v = p.keys.get(key)
                if v is not None and v not in levels:
                    levels.append(v)
            if not levels:
                keys = sorted({k for p in plan.panels for k in p.keys})
                self.warn(f"{self.medium}: split key {key!r} matches no panel key", f.span,
                          suggest(key, keys) or ("panel keys: " + ", ".join(keys) if keys else "panels are not faceted"))
                return [plan]
            out = []
            for lev in levels:
                ps = [p for p in plan.panels if p.keys.get(key) == lev]
                ps.sort(key=lambda p: (p.row, p.col))
                sx, sy = "none", "row"
                if "share" in plan.options:
                    sx, sy = split_share(plan.share_x, ps, "x"), split_share(plan.share_y, ps, "y")
                sub = FigurePlan(plan.id, plan.size, [], (1, len(ps)), sx, sy, list(plan.steps),
                                 dict(plan.letters), dict(plan.legend), dict(plan.options), list(plan.inputs),
                                 variant=slug(lev), medium=plan.medium, caption=plan.caption, height=plan.height)
                for j, p in enumerate(ps):
                    sub.panels.append(PanelPlan(j, p.kind, p.spec, dict(p.keys), p.data, dict(p.options), 0, j,
                                                p.block, 1, 1, p.letter))
                if len({p.kind for p in ps}) > 1 or len({str(p.keys.get("y")) for p in ps}) > 1:
                    sub.share_y = "none"
                out.append(sub)
            return out
        if ws[0] == "panels":
            letters = ws[1:]
            chosen = []
            for w in letters:
                idx = ord(w) - 97 if len(w) == 1 and w.isalpha() else -1
                if 0 <= idx < len(plan.panels):
                    chosen.append(plan.panels[idx])
                else:
                    self.warn(f"{self.medium}: no panel {w!r}", f.span,
                              "panels are lettered a, b, c ... in row-major order")
            from ..layout.grid import infer
            rows, cols = (1, len(chosen)) if len(chosen) <= 4 else infer(len(chosen))
            plan.panels = [PanelPlan(j, p.kind, p.spec, p.keys, p.data, p.options, j // cols, j % cols, p.block)
                           for j, p in enumerate(chosen)]
            plan.grid = (rows, cols)
            return [plan]
        self.warn(f"{self.medium}: unknown directive {ws[0]!r}", f.span,
                  suggest(ws[0], ["split", "panels", "skip"]) or "use 'split <key>', 'panels a, b' or 'skip'")
        return [plan]


def split_share(mode: str, panels: list[PanelPlan], axis: str) -> str:
    if mode == "none":
        return "none"
    if mode == "all" or len(panels) < 2 or axis == "y":
        return "row"
    attr = ("col" if mode == "col" else "row") if axis == "x" else ("row" if mode == "row" else "col")
    return "row" if len({getattr(p, attr) for p in panels}) == 1 else "none"


def quantity_extra(raw: str) -> dict[str, Any]:
    out: dict[str, Any] = {"raw": raw}
    for m in re.finditer(r"([A-Za-z_]\w*)\s*(<=|>=|<|>|=)\s*([-+0-9.eE]+)", raw):
        try:
            out[m.group(1)] = {"op": m.group(2), "value": float(m.group(3))}
        except ValueError:
            pass
    words = re.sub(r"([A-Za-z_]\w*)\s*(<=|>=|<|>|=)\s*([-+0-9.eE]+)", "", raw).split()
    for w in words:
        out.setdefault(w, True)
    return out


def resolve(project: ProjectSpec, figure: FigureSpec, medium: str,
            data_root: Path) -> tuple[list[FigurePlan], list[Diagnostic]]:
    r = Resolver(project, medium, data_root)
    try:
        plans = r.figure(figure)
    except SpecError as e:
        r.diagnostics.extend(e.diagnostics)
        plans = []
    return plans, r.diagnostics
