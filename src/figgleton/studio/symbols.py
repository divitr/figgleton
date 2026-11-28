from __future__ import annotations

import inspect
import re
from pathlib import Path

from ..lsp import analysis as A
from ..spec.parser import FIGURE, PANEL
from . import files as F

LAYER_OF = {"glyph": ("glyphs",), "stage": ("cells",), "kind": ("kinds", "aliases"),
            "token": ("colors", "stages", "modes", "mode_edges")}
CALLS = {"glyph": "glyph", "stage": "stage", "kind": "(?:kind|alias)", "token": "(?:tokens|modes|web|site)"}
DATASET_KEYS = {"data", "frame"}
GLYPH_KEYS = {"glyph", "glyphs", "icon", "icons"}
COLOR_KEYS = {"color", "tint", "color!", "edge", "fill"}
FILE_RE = re.compile(r"^[\w./\-]+\.(?:py|figs|toml)$")
SRC = Path(__file__).resolve().parents[1]


def resolve(st, query: dict, data: dict) -> dict:
    project = st.project
    data = data or {}
    word = data.get("word") or query.get("word")
    if word:
        return Resolver(st).by_word(str(word), data.get("figure") or query.get("figure"),
                                    data.get("field") or query.get("field"))
    text = data.get("text")
    path = data.get("path") or query.get("path") or F.rel(project, project.spec_path)
    if text is None:
        p, _ = F.allowed(project, path)
        text = F.read_text(p) if p.is_file() else ""
    try:
        line = int(data.get("line") or query.get("line") or 0)
        col = int(data.get("col") if data.get("col") is not None else query.get("col") or 0)
    except (TypeError, ValueError):
        return {"kind": None}
    lines = A.split_lines(str(text))
    if line < 1 or line > len(lines):
        return {"kind": None}
    if not str(path).endswith(".figs"):
        return {"kind": None}
    return Resolver(st).at(lines, line - 1, max(0, col))


class Resolver:
    def __init__(self, st) -> None:
        self.st = st
        self.project = st.project

    def at(self, lines: list[str], n: int, char: int) -> dict:
        line = lines[n]
        word, s, e = A.word_at(line, char)
        if not word or s >= len(A.body_of(line).rstrip()):
            return {"kind": None}
        if line[s] == '"':
            got = self.series(word)
        else:
            got = self.pick(lines, n, word, s)
        if not got:
            return {"kind": None}
        got.update({"word": word, "start": s, "end": e})
        return got

    def by_word(self, word: str, figure: str | None, field: str | None) -> dict:
        ds = []
        if figure:
            spec = self.project.spec.figure(figure)
            if spec is not None:
                from ..build import provenance as P
                ds = P.datasets(spec)
        got = self.value(field or "", word, ds) if field else self.generic(word, ds)
        if not got:
            return {"kind": None}
        got["word"] = word
        return got

    def pick(self, lines: list[str], n: int, word: str, s: int) -> dict | None:
        line = lines[n]
        stripped = line.strip()
        lead = len(line) - len(line.lstrip())
        if lead == 0:
            fm = FIGURE.match(A.body_of(line).strip())
            if fm and word == fm.group(1):
                return self.figure(word)
            km = A.KEY_RE.match(stripped)
            if km and s < len(km.group(1)):
                return None
            if km and km.group(1) == "stylesheet":
                return self.file(word)
            return self.generic(word, [])
        ctx = A.locate(lines, n, s)
        if ctx.where in ("series", "quantities"):
            eq = assign_at(line)
            if eq is not None and s < eq:
                return self.series(word) if ctx.where == "series" else self.quantity(word)
            return self.token(word) or self.generic(word, [])
        if ctx.where == "figure":
            pm = PANEL.match(A.body_of(line).strip())
            if pm and not A.is_figure_field(stripped):
                return self.panel_head(lines, n, ctx, pm, word, s, lead)
            km = A.KEY_RE.match(stripped)
            if km:
                if s < lead + len(km.group(1)):
                    return None
                return self.value(km.group(1), word, self.figure_datasets(lines, ctx))
            return self.generic(word, self.figure_datasets(lines, ctx))
        if ctx.where == "panel":
            km = A.KEY_RE.match(stripped)
            if km:
                if s < lead + len(km.group(1)):
                    return None
                return self.value(km.group(1), word, ctx.datasets)
            return self.generic(word, ctx.datasets)
        if ctx.where == "figvalue":
            return self.value(ctx.parent_key or "", word, self.figure_datasets(lines, ctx))
        return self.generic(word, [])

    def figure_datasets(self, lines: list[str], ctx) -> list[str]:
        out: list[str] = []
        if ctx.fig_line is None:
            return out
        for j in A.block(lines, ctx.fig_line):
            pm = PANEL.match(A.body_of(lines[j]).strip())
            if pm and pm.group(2):
                out.append(pm.group(2))
            for raw in A.field_values(lines, [j], "data"):
                out.extend(A.dataset_words(raw))
        return list(dict.fromkeys(out))

    def panel_head(self, lines, n, ctx, pm, word, s, lead) -> dict | None:
        kind = pm.group(1)
        if s == lead and word == kind:
            return self.kind(word)
        ds = A.panel_datasets(lines, ctx.fig_line, n) if ctx.fig_line is not None else []
        if pm.group(2) and word == pm.group(2):
            return self.dataset(word) or self.generic(word, ds)
        if self.is_flow(kind):
            got = self.stage(word)
            if got:
                return got
        return self.generic(word, ds)

    def is_flow(self, kind: str) -> bool:
        with self.project.using():
            obj = A.kind_lookup(kind)
        return obj is not None and getattr(obj, "name", "") == "flow"

    def value(self, key: str, word: str, ds: list[str]) -> dict | None:
        key = key.strip()
        first: list = []
        if key in DATASET_KEYS:
            first = [self.dataset]
        elif key in GLYPH_KEYS:
            first = [self.glyph]
        elif key in COLOR_KEYS or key.startswith("color"):
            first = [self.token]
        elif key == "top-axis":
            first = [self.dataset]
        elif key in ("stages", "cells"):
            first = [self.stage]
        elif key in ("stylesheet", "script", "scripts"):
            first = [self.file]
        for fn in first:
            got = fn(word)
            if got:
                return got
        return self.generic(word, ds)

    def generic(self, word: str, ds: list[str]) -> dict | None:
        for fn in (self.dataset, lambda w: self.column(w, ds), self.series, self.quantity, self.figure,
                   self.glyph, self.token, self.stage, self.kind, self.file):
            got = fn(word)
            if got:
                return got
        return None

    def dataset(self, word: str) -> dict | None:
        from ..data.store import names
        try:
            known = names(self.project.data)
        except Exception:
            return None
        return {"kind": "dataset", "dataset": word} if word in known else None

    def column(self, word: str, ds: list[str]) -> dict | None:
        from . import api
        for name in ds:
            try:
                d = api.dataset(self.st, name)
            except Exception:
                continue
            if word in list(d.columns):
                return {"kind": "column", "dataset": name, "column": word}
        return None

    def figure(self, word: str) -> dict | None:
        return {"kind": "figure", "figure": word} if self.project.spec.figure(word) is not None else None

    def series(self, word: str) -> dict | None:
        for s in self.project.spec.series:
            if s.key == word:
                return self.spot("series", self.project.spec_path, s.span.line)
        sheet = self.project.stylesheet
        if sheet is not None:
            for sh in reversed(sheet.chain):
                if word in sh.decls and sh.path is not None:
                    return self.spot("series", sh.path, find_line(sh.path, word, "series", None))
        return None

    def quantity(self, word: str) -> dict | None:
        for q in self.project.spec.quantities:
            if q.name == word:
                return self.spot("quantity", self.project.spec_path, q.span.line)
        return None

    def file(self, word: str) -> dict | None:
        w = word.strip('"')
        if not FILE_RE.match(w):
            return None
        for base in (self.project.figs, self.project.root):
            p = (base / w).resolve()
            if p.is_file():
                try:
                    F.allowed(self.project, F.rel(self.project, p))
                except F.Forbidden:
                    continue
                return self.spot("file", p, 1)
        return None

    def glyph(self, word: str) -> dict | None:
        from ..diagram.glyphs import GLYPHS, load
        load()
        return self.layered("glyph", word, lambda: GLYPHS.get(word))

    def stage(self, word: str) -> dict | None:
        from ..diagram.flow import CELLS
        return self.layered("stage", word, lambda: CELLS.get(word))

    def kind(self, word: str) -> dict | None:
        def obj():
            got = A.kind_lookup(word)
            return type(got) if got is not None else None
        return self.layered("kind", word, obj)

    def token(self, word: str) -> dict | None:
        from ..style import tokens
        prefix, _, rest = word.rpartition(".")
        names = [word]
        if prefix in ("stage", "mode") and rest:
            names.append(rest)
        if rest == "edge" and prefix:
            names.append(prefix)
        for name in names:
            with self.project.using():
                known = any(name in m for m in (tokens.COLORS, tokens.STAGES, tokens.MODES))
            if known:
                got = self.layered("token", name, lambda: None, house=Path(tokens.__file__))
                if got:
                    return got
        return None

    def layered(self, what: str, word: str, obj_fn, house: Path | None = None) -> dict | None:
        A.load_kinds()
        sheet = self.project.stylesheet
        with self.project.using():
            if sheet is not None:
                for sh in reversed(sheet.chain):
                    if any(word in sh.layers[layer] for layer in LAYER_OF[what]) and sh.path is not None:
                        got = None
                        for layer in LAYER_OF[what]:
                            if word in sh.layers[layer]:
                                got = sh.layers[layer][word]
                                break
                        return self.spot(what, sh.path, find_line(sh.path, word, what, got))
            obj = obj_fn()
        if obj is not None:
            src = source_of(obj)
            if src is not None:
                return self.spot(what, src[0], src[1])
        if house is not None:
            return self.spot(what, house, find_line(house, word, what, None))
        return self.textual(what, word)

    def textual(self, what: str, word: str) -> dict | None:
        figs = self.project.figs
        cands = [figs / "style.py"]
        sheet = getattr(self.project, "stylesheet", None)
        for sh in getattr(sheet, "chain", []) or []:
            if getattr(sh, "path", None) is not None:
                cands.append(Path(sh.path))
        w = re.escape(word)
        forms = {
            "glyph": r"(?:glyph\(\s*[\"']" + w + r"[\"']|[\"']" + w + r"[\"']\s*:)",
            "stage": r"stage\(\s*[\"']" + w + r"[\"']",
            "kind": r"(?:kind|alias)\(\s*[\"']" + w + r"[\"']",
            "token": r"(?:\b" + w + r"\s*=|[\"']" + w + r"[\"']\s*:)",
        }
        if what not in forms:
            return None
        pat = re.compile(forms[what])
        for path in cands:
            try:
                rows = Path(path).read_text(encoding="utf-8").split("\n")
            except (OSError, UnicodeDecodeError):
                continue
            for i, row in enumerate(rows, 1):
                if pat.search(row) and not row.lstrip().startswith("#"):
                    return self.spot(what, Path(path), i)
        return None

    def spot(self, kind: str, path: Path, line: int) -> dict:
        path = Path(path).resolve()
        rel = F.rel(self.project, path)
        out = {"kind": kind, "path": rel, "line": int(line or 1)}
        try:
            F.allowed(self.project, rel)
            writable = True
        except F.Forbidden:
            writable = False
        if not writable:
            out["readonly"] = True
            out["label"] = path.relative_to(SRC.parent).as_posix() if path.is_relative_to(SRC.parent) else rel
            try:
                out["text"] = F.read_text(path)
            except (OSError, UnicodeDecodeError):
                out["text"] = ""
        return out


def assign_at(line: str) -> int | None:
    quote = False
    for i, c in enumerate(line):
        if c == '"':
            quote = not quote
        elif c == "=" and not quote:
            return i
        elif c == "#" and not quote:
            return None
    return None


def source_of(obj) -> tuple[Path, int] | None:
    target = obj
    if not (inspect.isfunction(target) or inspect.isclass(target) or inspect.ismethod(target)):
        target = type(obj)
    try:
        path = inspect.getsourcefile(target)
        _, line = inspect.getsourcelines(target)
    except (TypeError, OSError):
        return None
    if not path:
        return None
    return Path(path), max(1, line)


def find_line(path: Path, word: str, what: str, obj) -> int:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return 1
    lines = text.split("\n")
    w = re.escape(word)
    call = CALLS.get(what)
    pats = []
    if call:
        pats.append(re.compile(r"\." + call + r"\(\s*[\"']" + w + r"[\"']"))
    if what == "series":
        pats.append(re.compile(r"\.series\(\s*[\"']" + w + r"[\"']"))
    if what == "token":
        pats.append(re.compile(r"(?:^|[(,\s])" + w + r"\s*=(?!=)"))
    pats.append(re.compile(r"[\"']" + w + r"[\"']"))
    for pat in pats:
        for i, raw in enumerate(lines):
            code = raw.split("#", 1)[0] if "#" in raw and not re.search(r"[\"'][^\"']*#", raw) else raw
            if pat.search(code):
                return i + 1
    if obj is not None:
        src = source_of(obj)
        if src is not None and src[0].resolve() == Path(path).resolve():
            return src[1]
    return 1
