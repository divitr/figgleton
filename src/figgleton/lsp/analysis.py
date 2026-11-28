from __future__ import annotations

import re
import threading
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import unquote, urlparse

from ..spec.ast import FIGURE_FIELDS
from ..spec.parser import FIELD, FIGURE, PANEL, TOP, parse, scan
from ..spec.values import split_top, unquote as unquote_value
from ..types import CORNERS, MEDIA, Diagnostic, Span, error
from . import docs as D

KEY_RE = re.compile(r"^([A-Za-z_][\w\-]*!?)(?:\[([^\]]*)\])?:\s*(.*)$")
QUAL_RE = re.compile(r"^([A-Za-z_][\w\-]*!?)\[([^\]]*)$")
HEAD_RE = re.compile(r"^([A-Za-z_][\w\-]*)\s+([A-Za-z_][\w\-.]*)\s*:\s*(.*)$")
NAMING_RE = re.compile(r"^([A-Za-z_][\w\-]*)\s+([\w\-.]*)$")
FIGHEAD_RE = re.compile(r"^fig\s+[A-Za-z_][\w\-]*\s*\[([^\]]*)$")
LEVEL_RE = re.compile(r"([A-Za-z_][\w\-.]*)\s*(?:==|=|!=)\s*\"?([^;=&|,\"]*)$")
WORD_CHARS = re.compile(r"[\w.!\-]")
SAFE_KEY = re.compile(r"^[\w.\-*]+$")

FIELD_KIND, CLASS_KIND, MODULE_KIND, PROPERTY_KIND, VALUE_KIND = 5, 7, 9, 10, 12
KEYWORD_KIND, SNIPPET_KIND, ENUM_KIND, CONSTANT_KIND = 14, 15, 20, 21


def uri_to_path(uri: str) -> Path | None:
    p = urlparse(uri)
    if p.scheme != "file":
        return None
    return Path(unquote(p.path))


def to_utf16(line: str, col: int) -> int:
    return len(line[:col].encode("utf-16-le")) // 2


def from_utf16(line: str, units: int) -> int:
    n = 0
    for i, ch in enumerate(line):
        if n >= units:
            return i
        n += 2 if ord(ch) > 0xFFFF else 1
    return len(line)


def split_lines(text: str) -> list[str]:
    return [s[:-1] if s.endswith("\r") else s for s in text.split("\n")]


def body_of(line: str) -> str:
    return scan(line.replace("\t", "    "))[0]


def indent_of(s: str) -> int:
    s = s.replace("\t", "    ")
    return len(s) - len(s.lstrip(" "))


def significant(line: str) -> bool:
    return bool(body_of(line).strip())


def load_kinds() -> None:
    try:
        from ..kinds import load_all
        load_all()
    except Exception:
        pass


def kind_names() -> list[str]:
    load_kinds()
    try:
        from ..kinds.base import names
        return names()
    except Exception:
        return []


def kind_lookup(name: str):
    load_kinds()
    try:
        from ..kinds.base import lookup
        return lookup(name)[0]
    except Exception:
        return None


def all_flags() -> dict[str, str]:
    out = dict(D.FLAGS)
    try:
        from ..kinds.base import FLAGS
        for f in FLAGS:
            out.setdefault(f, "Panel flag.")
    except Exception:
        pass
    return out


def field_specs(kind_name: str | None) -> dict:
    kind = kind_lookup(kind_name) if kind_name else None
    if kind is not None:
        try:
            return kind.field_specs()
        except Exception:
            pass
    try:
        from ..kinds.base import COMMON
        out = {f.name: f for f in COMMON}
    except Exception:
        out = {}
    for k in D.FIELDS:
        if k not in FIGURE_FIELDS or k in ("data", "note", "xlabel", "ylabel", "title", "order"):
            out.setdefault(k, None)
    return out


@dataclass
class ProjectPaths:
    figs: Path | None
    data: Path | None
    config: dict = field(default_factory=dict)


def project_paths(path: Path | None) -> ProjectPaths:
    if path is None:
        return ProjectPaths(None, None)
    figs = path.parent
    config: dict = {}
    cfg = figs / "figgleton.toml"
    if cfg.exists():
        try:
            config = tomllib.loads(cfg.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError):
            config = {}
    d = config.get("data")
    return ProjectPaths(figs, figs / d if d else figs / "data", config)


class Datasets:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.cache: dict[tuple[str, str], tuple[tuple, object]] = {}

    def names(self, root: Path | None) -> list[str]:
        if root is None:
            return []
        try:
            from ..data.store import names
            return names(root)
        except Exception:
            return []

    def get(self, root: Path | None, name: str):
        if root is None or not name:
            return None
        try:
            from ..data.store import find, load, sidecar
            path = find(name, root)
        except Exception:
            return None
        if path is None:
            return None
        side = sidecar(path)
        sig = (path.stat().st_mtime_ns, side.stat().st_mtime_ns if side.exists() else 0)
        key = (str(root), name)
        with self.lock:
            hit = self.cache.get(key)
        if hit and hit[0] == sig:
            return hit[1]
        try:
            ds = load(name, root)
        except Exception:
            return None
        with self.lock:
            self.cache[key] = (sig, ds)
        return ds


@dataclass
class Ctx:
    where: str
    figure: str | None = None
    fig_line: int | None = None
    panel_kind: str | None = None
    panel_line: int | None = None
    parent_key: str | None = None
    datasets: list[str] = field(default_factory=list)


def ancestors(lines: list[str], n: int, indent: int) -> list[tuple[int, str]]:
    out: list[tuple[int, str]] = []
    cur = indent
    for i in range(n - 1, -1, -1):
        if cur == 0:
            break
        body = body_of(lines[i])
        if not body.strip():
            continue
        ind = indent_of(body)
        if ind < cur:
            out.append((i, body.strip()))
            cur = ind
    return out


def block(lines: list[str], i: int) -> list[int]:
    base = indent_of(lines[i])
    out = []
    for j in range(i + 1, len(lines)):
        body = body_of(lines[j])
        if not body.strip():
            continue
        if indent_of(body) <= base:
            break
        out.append(j)
    return out


def field_values(lines: list[str], idxs: list[int], key: str, depth: int | None = None) -> list[str]:
    out = []
    for j in idxs:
        body = body_of(lines[j])
        if depth is not None and indent_of(body) != depth:
            continue
        m = KEY_RE.match(body.strip())
        if m and m.group(1) == key:
            out.append(m.group(3))
    return out


def dataset_words(raw: str) -> list[str]:
    out = []
    for part in split_top(raw, ","):
        w = unquote_value(part.strip()).split("=")[0].strip()
        if w:
            out.append(w)
    return out


def is_figure_field(text: str) -> str | None:
    m = FIELD.match(text)
    if m and m.group(1) in FIGURE_FIELDS:
        return m.group(1)
    return None


def panel_datasets(lines: list[str], fig_line: int, panel_line: int) -> list[str]:
    out: list[str] = []
    pm = PANEL.match(body_of(lines[panel_line]).strip())
    if pm and pm.group(2):
        out.append(pm.group(2))
    for raw in field_values(lines, block(lines, panel_line), "data"):
        out.extend(dataset_words(raw))
    fig_body = block(lines, fig_line)
    if fig_body:
        depth = indent_of(lines[fig_body[0]])
        for raw in field_values(lines, fig_body, "data", depth):
            out.extend(dataset_words(raw))
    seen: list[str] = []
    for d in out:
        if d not in seen:
            seen.append(d)
    return seen


def locate(lines: list[str], n: int, char: int) -> Ctx:
    line = lines[n] if n < len(lines) else ""
    if significant(line):
        indent = indent_of(line)
    else:
        prefix = line[:char].replace("\t", "    ")
        indent = len(prefix) - len(prefix.lstrip(" "))
    anc = ancestors(lines, n, indent)
    if not anc:
        return Ctx("top")
    top_i, top_text = anc[-1]
    fm = FIGURE.match(top_text)
    if fm:
        if len(anc) == 1:
            return Ctx("figure", fm.group(1), top_i)
        child_i, child_text = anc[-2]
        key = is_figure_field(child_text)
        if key:
            return Ctx("figvalue", fm.group(1), top_i, parent_key=key)
        pm = PANEL.match(child_text)
        if pm:
            return Ctx("panel", fm.group(1), top_i, pm.group(1), child_i,
                       datasets=panel_datasets(lines, top_i, child_i))
        return Ctx("figure", fm.group(1), top_i)
    km = KEY_RE.match(top_text)
    key = km.group(1) if km else None
    if key in ("series", "quantities", "venues"):
        return Ctx(key)
    return Ctx("topvalue", parent_key=key)


def scope_of(path: Path | None):
    from contextlib import nullcontext
    if path is None:
        return nullcontext(), None
    try:
        from ..stylesheet import for_path
        from ..style.scope import using
        sheet = for_path(path)
    except Exception as exc:
        return nullcontext(), exc
    return (using(sheet) if sheet is not None else nullcontext()), None


def glyph_names() -> list[str]:
    try:
        from ..diagram.glyphs import GLYPHS, load
        load()
        return sorted(GLYPHS)
    except Exception:
        return []


def color_tokens() -> list[tuple[str, str]]:
    try:
        from ..style import tokens
    except Exception:
        return []
    out = [(k, v) for k, v in tokens.COLORS.items()]
    out += [(k, f"{v[0]} / {v[1]}") for k, v in tokens.STAGES.items()]
    out += [(f"stage.{k}", v[0]) for k, v in tokens.STAGES.items()]
    out += [(f"mode.{k}", v) for k, v in tokens.MODES.items()]
    return out


def role_names() -> list[str]:
    try:
        from ..style import tokens
        return list(dict.fromkeys((*D.ROLES, *tokens.ROLES)))
    except Exception:
        return list(D.ROLES)


def origin(layer: str, name: str) -> str:
    try:
        from ..style.scope import active
        sheet = active()
    except Exception:
        return "house"
    if sheet is not None:
        for s in reversed(sheet.chain):
            if name in s.layers[layer]:
                return f"stylesheet {s.name}"
    return "house"


class Analyzer:
    def __init__(self) -> None:
        self.datasets = Datasets()

    def complete(self, text: str, path: Path | None, n: int, char: int) -> list[dict]:
        scope, _ = scope_of(path)
        with scope:
            return self.complete_in(text, path, n, char)

    def hover(self, text: str, path: Path | None, n: int, char: int) -> dict | None:
        scope, _ = scope_of(path)
        with scope:
            return self.hover_in(text, path, n, char)

    def diagnostics(self, text: str, path: Path | None, media: tuple[str, ...] = ("paper", "slides")) -> list[dict]:
        scope, exc = scope_of(path)
        with scope:
            out = self.diagnostics_in(text, path, media)
        if exc is not None:
            out.insert(0, lsp_diagnostic(error(f"stylesheet: {type(exc).__name__}: {exc}", Span(str(path), 1)),
                                         split_lines(text)))
        return out

    def project(self, text: str, path: Path | None):
        spec, _ = parse(text, str(path) if path else "<buffer>")
        return spec

    def series_keys(self, spec, paths: ProjectPaths, ds_names: list[str]) -> list[tuple[str, str]]:
        out: list[tuple[str, str]] = []
        for s in spec.series:
            if s.key != "*" and "*" not in s.key:
                out.append((s.key, f"series: {s.role}" + (f" \"{s.label}\"" if s.label else "")))
        known = {k for k, _ in out}
        for name in ds_names:
            ds = self.datasets.get(paths.data, name)
            if ds is None:
                continue
            try:
                col = ds.series_column()
                levels = ds.levels(col) if col else []
            except Exception:
                levels = []
            for lv in levels[:60]:
                s = str(lv)
                if s not in known:
                    known.add(s)
                    out.append((s, f"series level in {name}"))
        return out

    def columns(self, paths: ProjectPaths, ds_names: list[str]) -> list[tuple[str, str, str]]:
        out, seen = [], set()
        for name in ds_names:
            ds = self.datasets.get(paths.data, name)
            if ds is None:
                continue
            for c in ds.columns:
                if c in seen:
                    continue
                seen.add(c)
                out.append((c, name, column_detail(ds, c)))
        return out

    def levels(self, paths: ProjectPaths, ds_names: list[str], col: str) -> list[str]:
        for name in ds_names:
            ds = self.datasets.get(paths.data, name)
            if ds is not None and ds.has(col):
                try:
                    return [str(x) for x in ds.levels(col)][:80]
                except Exception:
                    return []
        return []

    def complete_in(self, text: str, path: Path | None, n: int, char: int) -> list[dict]:
        lines = split_lines(text)
        line = lines[n] if n < len(lines) else ""
        prefix = line[:char]
        if "#" in prefix and scan(prefix)[0] != prefix.rstrip():
            return []
        ctx = locate(lines, n, char)
        paths = project_paths(path)
        spec = self.project(text, path)
        stripped = prefix.lstrip()
        items: list[dict] = []

        qm = QUAL_RE.match(stripped)
        if qm:
            for m in MEDIA:
                items.append(item(m, ENUM_KIND, "medium qualifier", insert=m + "]: "))
            if ctx.where == "panel":
                for lv in self.facet_levels(lines, ctx, paths):
                    items.append(item(lv, VALUE_KIND, "facet key", insert=lv + "]: "))
            return items

        if ctx.where == "top":
            hm = FIGHEAD_RE.match(stripped)
            if hm:
                return [item(f, KEYWORD_KIND, "figure flag") for f in D.FIGURE_FLAGS]
            km = KEY_RE.match(stripped)
            if km:
                return self.top_values(km.group(1), km.group(3), spec)
            if " " not in stripped:
                items.append(item("fig", SNIPPET_KIND, "figure block", insert="fig ${1:id} [${2:wide}]:\n  ${0}",
                                  snippet=True, doc=D.TOP["fig"]))
                for k in TOP + ("style", "venues", "series", "quantities"):
                    if k == "fig":
                        continue
                    items.append(item(k, FIELD_KIND, "top-level", insert=k + ": ", doc=D.TOP.get(k)))
            return dedupe(items)

        if ctx.where == "series":
            if re.search(r"=\s*[\w]*$", stripped) and stripped.count("=") == 1:
                return [item(r, ENUM_KIND, "series role") for r in role_names()]
            return []

        if ctx.where == "quantities":
            return []

        if ctx.where == "figure":
            km = KEY_RE.match(stripped)
            if km and km.group(1) in FIGURE_FIELDS:
                return self.values(km.group(1), km.group(3), ctx, paths, spec)
            hm = HEAD_RE.match(stripped)
            if hm:
                return self.head_items(hm.group(3), [hm.group(2)], paths)
            if km:
                return self.head_items(km.group(3), [], paths)
            nm = NAMING_RE.match(stripped)
            if nm:
                return [item(d, MODULE_KIND, "dataset") for d in self.datasets.names(paths.data)]
            if " " not in stripped:
                for k in kind_names():
                    items.append(item(k, CLASS_KIND, "panel kind", insert=k + " ", doc=kind_doc(k)))
                for k in sorted(FIGURE_FIELDS):
                    items.append(item(k, FIELD_KIND, "figure field", insert=k + ": ", doc=D.FIELDS.get(k)))
            return items

        if ctx.where == "panel":
            km = KEY_RE.match(stripped)
            if km:
                return self.values(km.group(1), km.group(3), ctx, paths, spec)
            if " " not in stripped:
                specs = field_specs(ctx.panel_kind)
                for k, fs in sorted(specs.items()):
                    tags = []
                    if fs is not None and fs.keyed:
                        tags.append("keyed")
                    if fs is not None and fs.multi:
                        tags.append("multi")
                    detail = f"{ctx.panel_kind} field" + (f" [{', '.join(tags)}]" if tags else "")
                    items.append(item(k, FIELD_KIND, detail, insert=k + ": ", doc=D.FIELDS.get(k)))
                for f, d in sorted(all_flags().items()):
                    items.append(item(f, KEYWORD_KIND, "flag", doc=d))
                return items
            return self.generic(ctx, paths, spec)

        if ctx.where == "figvalue":
            return self.values(ctx.parent_key or "", stripped, ctx, paths, spec)
        if ctx.where == "topvalue":
            return self.top_values(ctx.parent_key or "", stripped, spec)
        return []

    def facet_levels(self, lines: list[str], ctx: Ctx, paths: ProjectPaths) -> list[str]:
        out: list[str] = []
        if ctx.panel_line is None:
            return out
        for key in ("rows", "cols"):
            for raw in field_values(lines, block(lines, ctx.panel_line), key):
                col = raw.split("=")[0].strip()
                if "=" in raw:
                    out.extend(x.strip() for x in raw.split("=", 1)[1].split(",") if x.strip())
                else:
                    out.extend(self.levels(paths, ctx.datasets, col))
        return list(dict.fromkeys(out))

    def top_values(self, key: str, value: str, spec) -> list[dict]:
        if key == "style":
            try:
                from ..style.house import VERSIONS
                return [item(v, CONSTANT_KIND, "house style") for v in VERSIONS]
            except Exception:
                return []
        if key == "palette":
            from ..style.palettes import PALETTES
            return [item(n, CONSTANT_KIND, "palette", doc=p["character"]) for n, p in PALETTES.items()]
        if key == "venues":
            return [item(w, KEYWORD_KIND, "venue") for w in ("paper = ", "talk = beamer", "web", "poster",
                                                               "article(margin=1.15in)", "beamer", "jmlr")]
        if key == "media":
            return [item(m, ENUM_KIND, "medium") for m in MEDIA]
        return []

    def head_items(self, value: str, ds_names: list[str], paths: ProjectPaths) -> list[dict]:
        items = [item(c, PROPERTY_KIND, f"column of {d}", doc=detail)
                 for c, d, detail in self.columns(paths, ds_names)]
        if "->" in value or "~>" in value:
            items += [item(f, KEYWORD_KIND, "flag", doc=d) for f, d in sorted(all_flags().items())]
        else:
            items.append(item("->", KEYWORD_KIND, "x -> y"))
        return items

    def generic(self, ctx: Ctx, paths: ProjectPaths, spec) -> list[dict]:
        items = [item(c, PROPERTY_KIND, f"column of {d}", doc=detail)
                 for c, d, detail in self.columns(paths, ctx.datasets)]
        items += [item(k, VALUE_KIND, d, insert=quote_key(k)) for k, d in self.series_keys(spec, paths, [])]
        items += [item(q.name, CONSTANT_KIND, "quantity") for q in spec.quantities]
        items += [item(f, KEYWORD_KIND, "flag", doc=d) for f, d in sorted(all_flags().items())]
        return dedupe(items)

    def values(self, key: str, value: str, ctx: Ctx, paths: ProjectPaths, spec) -> list[dict]:
        base = key.rstrip("!")
        lm = LEVEL_RE.search(value)
        if lm and key not in ("labels", "draw", "color!", "ls!", "lw!", "ylim", "xlim", "ylabel", "ystep"):
            lv = self.levels(paths, ctx.datasets, lm.group(1))
            if lv:
                return [item(x, VALUE_KIND, f"level of {lm.group(1)}", insert=quote_key(x)) for x in lv]
        if key in D.CORNER_FIELDS:
            items = [item(c, ENUM_KIND, "corner") for c in CORNERS] + [item("none", KEYWORD_KIND, "off")]
            items += [item(c, ENUM_KIND, key) for c in D.CHOICES.get(key, ())]
            if key == "letter":
                items.append(item("merge", KEYWORD_KIND, "merge \"<template>\""))
            return dedupe(items)
        if key in ("data", "frame"):
            return [item(d, MODULE_KIND, "dataset") for d in self.datasets.names(paths.data)]
        if key == "glyph" and " " not in value.strip():
            return [item(g, CLASS_KIND, f"glyph ({origin('glyphs', g)})") for g in glyph_names()]
        if key in ("color", "tint") or (key == "color!" and re.search(r"=\s*[\w.]*$", value)):
            items = [item(t, CONSTANT_KIND, f"color token {v}") for t, v in color_tokens()]
            if key == "color":
                items += [item(c, PROPERTY_KIND, f"column of {d}", doc=detail)
                          for c, d, detail in self.columns(paths, ctx.datasets)]
            return dedupe(items)
        if key == "top-axis":
            words = value.split()
            if len(words) == 0 or (len(words) == 1 and not value.endswith(" ")):
                return [item(d, MODULE_KIND, "dataset") for d in self.datasets.names(paths.data)]
            return [item(c, PROPERTY_KIND, f"column of {d}", doc=detail)
                    for c, d, detail in self.columns(paths, [words[0]])]
        if key == "reveal":
            return [item("none", KEYWORD_KIND, "empty step")] + [
                item(k, VALUE_KIND, d, insert=quote_key(k)) for k, d in self.series_keys(spec, paths, ctx.datasets)]
        if key in ("draw",) and re.search(r"=\s*[\w]*$", value):
            return [item(f, ENUM_KIND, "mark form") for f in D.FORMS]
        if key in D.SERIES_FIELDS or base in ("color", "ls", "lw") and key.endswith("!"):
            items = [item(k, VALUE_KIND, d, insert=quote_key(k))
                     for k, d in self.series_keys(spec, paths, ctx.datasets)]
            if key == "draw":
                items = [item("*", KEYWORD_KIND, "default")] + items
                items += [item(d, MODULE_KIND, "dataset") for d in ctx.datasets]
            if key in ("order",):
                items += [item(c, PROPERTY_KIND, f"column of {d}", doc=detail)
                          for c, d, detail in self.columns(paths, ctx.datasets)]
            return dedupe(items)
        if key in D.CHOICES:
            items = [item(c, ENUM_KIND, key) for c in D.CHOICES[key]]
            if key == "header":
                items += [item(c, PROPERTY_KIND, f"column of {d}", doc=detail)
                          for c, d, detail in self.columns(paths, ctx.datasets)]
            return items
        if ctx.where in ("figure", "figvalue"):
            if key in ("legend", "letters"):
                return [item(c, ENUM_KIND, "corner") for c in CORNERS]
            return []
        return self.generic(ctx, paths, spec)

    def hover_in(self, text: str, path: Path | None, n: int, char: int) -> dict | None:
        lines = split_lines(text)
        if n >= len(lines):
            return None
        line = lines[n]
        word, start, end = word_at(line, char)
        if not word:
            return None
        md = self.hover_md(text, lines, path, n, char, word, start)
        if not md:
            return None
        return {"contents": {"kind": "markdown", "value": md},
                "range": {"start": {"line": n, "character": to_utf16(line, start)},
                          "end": {"line": n, "character": to_utf16(line, end)}}}

    def hover_md(self, text: str, lines: list[str], path: Path | None, n: int, char: int, word: str,
                 start: int) -> str | None:
        line = lines[n]
        ctx = locate(lines, n, char)
        paths = project_paths(path)
        stripped = line.strip()
        lead = len(line) - len(line.lstrip())
        km = KEY_RE.match(stripped)
        on_key = km is not None and start <= lead + len(km.group(1)) and start >= lead
        if ctx.where in ("panel", "figure", "top", "figvalue") and on_key:
            md = self.field_hover(km.group(1), ctx)
            if md:
                return md
        if ctx.where == "figure" and start == lead:
            pm = PANEL.match(stripped)
            if pm and not is_figure_field(stripped):
                return kind_doc(pm.group(1)) or f"unknown kind `{pm.group(1)}`"
        if ctx.where == "top" and FIGURE.match(stripped):
            return f"**figure** `{FIGURE.match(stripped).group(1)}`"
        spec = self.project(text, path)
        names = self.datasets.names(paths.data)
        if word in names:
            return dataset_md(self.datasets.get(paths.data, word))
        ds_names = list(ctx.datasets)
        if ctx.where == "figure" and ctx.fig_line is not None:
            pm = HEAD_RE.match(stripped)
            if pm:
                ds_names = [pm.group(2)] + panel_datasets(lines, ctx.fig_line, n)
        for name in ds_names:
            ds = self.datasets.get(paths.data, name)
            if ds is not None and ds.has(word):
                return column_md(ds, word, spec)
        for s in spec.series:
            if s.key == word:
                md = f"**series** `{s.key}`\n\nrole: {s.role}"
                if s.label:
                    md += f"\n\nlabel: {s.label}"
                if s.options:
                    md += "\n\n" + ", ".join(f"{k}={v}" for k, v in s.options.items())
                return md
        for q in spec.quantities:
            if q.name == word:
                return quantity_md(q)
        flags = all_flags()
        if word in flags:
            return f"**flag** `{word}`\n\n{flags[word]}"
        md = scoped_hover(word)
        if md:
            return md
        if ctx.where == "series" and word in role_names():
            return f"**series role** `{word}`"
        return None

    def field_hover(self, key: str, ctx: Ctx) -> str | None:
        if ctx.where == "top":
            doc = D.TOP.get(key)
            return f"**{key}** (top level)\n\n{doc}" if doc else None
        if ctx.where in ("figure", "figvalue") and key in FIGURE_FIELDS:
            doc = D.FIELDS.get(key, "")
            return f"**{key}** (figure field)\n\n{doc}".rstrip()
        if ctx.where == "panel":
            specs = field_specs(ctx.panel_kind)
            fs = specs.get(key)
            doc = D.FIELDS.get(key)
            if fs is None and doc is None:
                return f"**{key}**: not a field of `{ctx.panel_kind}`"
            md = f"**{key}** ({ctx.panel_kind} field)"
            if doc:
                md += f"\n\n{doc}"
            if fs is not None:
                parse_name = getattr(fs.parse, "__name__", "text")
                tags = [t for t, on in (("keyed", fs.keyed), ("multi", fs.multi)) if on]
                md += f"\n\nvalue: {parse_name}" + (f" ({', '.join(tags)})" if tags else "")
                if fs.default is not None:
                    md += f", default {fs.default!r}"
                md += "\n\nqualifiers: " + ", ".join(f"`{key}[{m}]`" for m in ("paper", "slides", "web"))
            elif kind_lookup(ctx.panel_kind or "") is not None:
                md += f"\n\n(not declared by kind `{ctx.panel_kind}`)"
            return md
        return None

    def symbols(self, text: str, path: Path | None) -> list[dict]:
        spec = self.project(text, path)
        lines = split_lines(text)
        out = []
        for f in spec.figures:
            kids = []
            for p in f.panels:
                name = p.kind + (f" {p.name}" if p.name else "")
                kids.append(symbol(name, p.head, 8, p.span, lines))
            out.append(symbol(f.id, " ".join(f.flags), 5, f.span, lines, kids))
        return out

    def figure_at(self, text: str, n: int) -> str | None:
        lines = split_lines(text)
        for i in range(min(n, len(lines) - 1), -1, -1):
            m = FIGURE.match(body_of(lines[i]).rstrip())
            if m and indent_of(lines[i]) == 0:
                return m.group(1)
        for i in range(n, len(lines)):
            m = FIGURE.match(body_of(lines[i]).rstrip())
            if m and indent_of(lines[i]) == 0:
                return m.group(1)
        return None

    def diagnostics_in(self, text: str, path: Path | None, media: tuple[str, ...] = ("paper", "slides")) -> list[dict]:
        file = str(path) if path else "<buffer>"
        spec, diags = parse(text, file)
        if path is not None:
            spec.path = path
        diags = list(diags)
        diags.extend(style_check(spec, text, file))
        paths = project_paths(path)
        if paths.data is not None and spec.figures:
            load_kinds()
            from ..spec.resolve import resolve
            for medium in media:
                for f in spec.figures:
                    try:
                        _, ds = resolve(spec, f, medium, paths.data)
                    except Exception as exc:
                        ds = [error(f"{f.id} ({medium}): {type(exc).__name__}: {exc}", f.span)]
                    diags.extend(ds)
        lines = split_lines(text)
        out, seen = [], set()
        for d in diags:
            if d.span is not None and d.span.file not in (file, "<spec>"):
                continue
            k = (d.level, d.message, d.hint, d.span.line if d.span else 0)
            if k in seen:
                continue
            seen.add(k)
            out.append(lsp_diagnostic(d, lines))
        out.sort(key=lambda x: (x["range"]["start"]["line"], x["range"]["start"]["character"]))
        return out


def scoped_hover(word: str) -> str | None:
    if word in glyph_names():
        return f"**glyph** `{word}`\n\n{origin('glyphs', word)}"
    tokens = dict(color_tokens())
    if word not in tokens:
        return None
    prefix, _, name = word.rpartition(".")
    layer = {"mode": "modes", "stage": "stages"}.get(prefix) or ("stages" if " / " in tokens[word] else "colors")
    return f"**color token** `{word}` = {tokens[word]}\n\n{origin(layer, name)}"


def style_check(spec, text: str, file: str) -> list[Diagnostic]:
    try:
        from ..style.house import VERSIONS
    except Exception:
        return []
    if spec.style in VERSIONS:
        return []
    line = 1
    for n, raw in enumerate(split_lines(text), 1):
        if raw.startswith("style:"):
            line = n
            break
    return [error(f"unknown house style version {spec.style!r}", Span(file, line),
                  f"known versions: {', '.join(VERSIONS)}")]


def lsp_range(span: Span | None, lines: list[str]) -> dict:
    if span is None:
        return {"start": {"line": 0, "character": 0}, "end": {"line": 0, "character": 0}}
    l0 = min(max(span.line - 1, 0), max(len(lines) - 1, 0))
    text = lines[l0] if lines else ""
    c0 = min(span.col, len(text))
    if span.end_line == span.line and span.end_col > span.col:
        c1 = min(span.end_col, len(text))
    else:
        c1 = len(body_of(text).rstrip())
    if c1 <= c0:
        c0 = indent_of(text)
        c1 = max(len(text.rstrip()), c0)
    return {"start": {"line": l0, "character": to_utf16(text, c0)},
            "end": {"line": l0, "character": to_utf16(text, c1)}}


def lsp_diagnostic(d: Diagnostic, lines: list[str]) -> dict:
    sev = {"error": 1, "warning": 2, "info": 3}.get(d.level, 3)
    msg = d.message + (f"\nhint: {d.hint}" if d.hint else "")
    return {"range": lsp_range(d.span, lines), "severity": sev, "source": "figgleton", "message": msg}


def symbol(name: str, detail: str, kind: int, span: Span, lines: list[str], kids: list | None = None) -> dict:
    l0 = max(span.line - 1, 0)
    l1 = max((span.end_line or span.line) - 1, l0)
    first = lines[l0] if l0 < len(lines) else ""
    last = lines[l1] if l1 < len(lines) else ""
    rng = {"start": {"line": l0, "character": to_utf16(first, span.col)},
           "end": {"line": l1, "character": to_utf16(last, len(last))}}
    sel = {"start": {"line": l0, "character": to_utf16(first, span.col)},
           "end": {"line": l0, "character": to_utf16(first, len(first.rstrip()))}}
    out = {"name": name or "?", "detail": detail or "", "kind": kind, "range": rng, "selectionRange": sel}
    if kids is not None:
        out["children"] = kids
    return out


def word_at(line: str, char: int) -> tuple[str, int, int]:
    q = [i for i, c in enumerate(line) if c == '"' and (i == 0 or line[i - 1] != "\\")]
    for a, b in zip(q[::2], q[1::2]):
        if a < char <= b:
            return line[a + 1:b], a, b + 1
    s = e = min(char, len(line))
    while s > 0 and WORD_CHARS.match(line[s - 1]):
        s -= 1
    while e < len(line) and WORD_CHARS.match(line[e]):
        e += 1
    word = line[s:e].rstrip(".")
    return word, s, s + len(word)


def item(label: str, kind: int, detail: str = "", insert: str | None = None, doc: str | None = None,
         snippet: bool = False) -> dict:
    out = {"label": label, "kind": kind, "detail": detail}
    if insert is not None:
        out["insertText"] = insert
        out["insertTextFormat"] = 2 if snippet else 1
    if doc:
        out["documentation"] = {"kind": "markdown", "value": doc}
    return out


def dedupe(items: list[dict]) -> list[dict]:
    seen, out = set(), []
    for it in items:
        if it["label"] not in seen:
            seen.add(it["label"])
            out.append(it)
    return out


def quote_key(k: str) -> str:
    return k if SAFE_KEY.match(k) else '"' + k.replace('"', '\\"') + '"'


def kind_doc(name: str) -> str | None:
    kind = kind_lookup(name)
    if kind is None:
        return None
    own = [f.name for f in getattr(kind, "fields", ())]
    md = f"**kind** `{name}`" + (f" (alias of `{kind.name}`)" if kind.name != name else "")
    where = origin("kinds", kind.name)
    if where != "house":
        md += f"\n\nfrom {where}"
    md += "\n\nhead: `dataset: x -> y[, y2] [flags]`"
    if own:
        md += "\n\nfields: " + ", ".join(f"`{f}`" for f in own)
    return md


def column_detail(ds, c: str) -> str:
    try:
        m = ds.column_meta(c)
        q = m.quantity
        bits = [m.role]
        if q is not None:
            bits.append(q.axis_label())
        return ", ".join(bits)
    except Exception:
        return ""


def column_md(ds, c: str, spec) -> str:
    try:
        d = ds.describe_column(c)
    except Exception as exc:
        return f"**column** `{c}` of `{ds.name}` ({type(exc).__name__})"
    md = [f"**column** `{c}` of dataset `{ds.name}`", f"role: {d.get('role', 'value')}, dtype: {d.get('dtype', '')}"]
    q = d.get("quantity") or {}
    decl = next((x for x in spec.quantities if x.name == c), None)
    if decl is not None:
        q = {"label": decl.label or q.get("label"), "symbol": decl.symbol or q.get("symbol"),
             "unit": decl.unit or q.get("unit")}
    if q:
        parts = [f"{k}: {q[k]}" for k in ("label", "symbol", "unit") if q.get(k)]
        if parts:
            md.append("quantity: " + "; ".join(parts))
    for k in ("err", "err_lo", "err_hi", "flag_label", "family"):
        if d.get(k):
            md.append(f"{k}: {d[k]}")
    if "min" in d:
        md.append(f"range: {d['min']} .. {d['max']}")
    if "levels" in d:
        lv = [str(x) for x in d["levels"]]
        md.append("levels: " + ", ".join(lv[:24]) + (" ..." if len(lv) > 24 else ""))
    elif "n_levels" in d:
        md.append(f"{d['n_levels']} levels")
    return "\n\n".join(md)


def dataset_md(ds) -> str:
    if ds is None:
        return "dataset (cannot load)"
    md = [f"**dataset** `{ds.name}` ({len(ds)} rows)"]
    cols = []
    for c in ds.columns:
        cols.append(f"- `{c}`: {column_detail(ds, c)}")
    md.append("\n".join(cols))
    return "\n\n".join(md)


def quantity_md(q) -> str:
    parts = [f"**quantity** `{q.name}`"]
    for k in ("label", "symbol", "unit"):
        v = getattr(q, k)
        if v:
            parts.append(f"{k}: {v}")
    if q.extra:
        parts.append(f"extra: {q.extra}")
    return "\n\n".join(parts)
