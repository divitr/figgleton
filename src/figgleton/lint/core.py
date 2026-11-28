from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..types import Diagnostic, Span

PREFIX = "consistency: "


@dataclass(eq=False)
class Rec:
    figure: str
    name: str
    medium: str
    variant: str | None
    caption: str | None
    data: dict

    @property
    def title(self) -> str:
        return f"{self.figure}_{self.variant}" if self.variant else self.figure

    def get(self, key: str, default: Any = None) -> Any:
        return self.data.get(key, default)

    def panel_line(self, panel: int) -> int | None:
        for a in self.data.get("axes", []):
            if a.get("panel") == panel:
                return a.get("line")
        return None


@dataclass
class Finding:
    check: str
    message: str
    span: Span | None
    hint: str
    figures: list[str] = field(default_factory=list)
    fix: list[dict] = field(default_factory=list)
    level: str = "warning"

    def diagnostic(self) -> Diagnostic:
        return Diagnostic(self.level, PREFIX + self.message, self.span, self.hint)

    def as_dict(self) -> dict:
        d = self.diagnostic().as_dict()
        d.update(check=self.check, figures=list(self.figures), fixable=bool(self.fix))
        return d


class Spec:
    def __init__(self, spec, path: Path | None) -> None:
        self.spec = spec
        self.path = Path(path) if path else None
        try:
            self.lines = self.path.read_text(encoding="utf-8").splitlines() if self.path else []
        except OSError:
            self.lines = []
        self.order = [s.key for s in (spec.series if spec is not None else []) if s.key != "*"]
        starts = sorted((f.span.line, f.id) for f in (spec.figures if spec is not None else []))
        self.ranges = {}
        for i, (line, fid) in enumerate(starts):
            end = starts[i + 1][0] - 1 if i + 1 < len(starts) else len(self.lines)
            self.ranges[fid] = (line, end)

    @property
    def file(self) -> str:
        return str(self.path) if self.path else ""

    def figure(self, fid: str):
        return self.spec.figure(fid) if self.spec is not None else None

    def span(self, fid: str | None, line: int | None = None) -> Span | None:
        if not self.path:
            return None
        if line:
            return Span(self.file, line)
        f = self.figure(fid) if fid else None
        return f.span if f is not None else None

    def declares(self, fid: str, key: str, word: str, medium: str | None = None) -> bool:
        f = self.figure(fid)
        if f is None:
            return False
        fields = list(f.get(key)) + [x for p in f.panels for x in p.get(key)]
        pat = re.compile(r"(?<![A-Za-z_])" + re.escape(word) + r"\s*=")
        return any((medium is None or applies(x.qualifier, medium)) and pat.search(x.raw or "") for x in fields)

    def field_span(self, fid: str, key: str, medium: str | None = None) -> Span | None:
        f = self.figure(fid)
        if f is None:
            return None
        fields = list(f.get(key)) + [x for p in f.panels for x in p.get(key)]
        for x in fields:
            if medium is None or applies(x.qualifier, medium):
                return x.span
        return None

    def decl(self, key: str):
        for s in (self.spec.series if self.spec is not None else []):
            if s.key == key:
                return s
        return None

    def rank(self, key: str) -> int | None:
        return self.order.index(key) if key in self.order else None

    def find(self, text: str, fid: str | None = None, quoted: bool = True) -> int | None:
        if not text:
            return None
        needle = f'"{text}"' if quoted else text
        lo, hi = self.ranges.get(fid, (1, len(self.lines))) if fid else (1, len(self.lines))
        for scope in ((lo, hi), (1, len(self.lines))):
            for n in range(scope[0], min(scope[1], len(self.lines)) + 1):
                line = self.lines[n - 1]
                if needle in line.split("#", 1)[0] or (quoted and needle in line):
                    return n
        return None

    def names(self) -> set[str]:
        out = set()
        for s in (self.spec.series if self.spec is not None else []):
            for w in re.findall(r"[A-Z][A-Za-z]+", s.key):
                out.add(w)
        return out


def applies(qualifier: str | None, medium: str) -> bool:
    from ..types import MEDIUM_WORDS, canonical
    if not qualifier:
        return True
    words = [w.strip() for w in qualifier.split(",")]
    media = [canonical(w) for w in words if w in MEDIUM_WORDS]
    return not media or canonical(medium) in media


def names_list(figs: list[str], limit: int = 4) -> str:
    figs = list(dict.fromkeys(figs))
    if len(figs) <= limit:
        return ", ".join(figs)
    return ", ".join(figs[:limit]) + f" and {len(figs) - limit} more"


def majority(counter: Counter, prefer=None):
    if not counter:
        return None
    top = max(counter.values())
    best = [k for k, v in counter.items() if v == top]
    if len(best) > 1 and prefer is not None:
        ranked = sorted(best, key=prefer)
        return ranked[0]
    return best[0]


def load(out: Path, medium: str, ids: set[str] | None = None) -> list[Rec]:
    folder = Path(out) / medium
    recs = []
    if not folder.is_dir():
        return recs
    for p in sorted(folder.glob("*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict) or "figure" not in d or not isinstance(d.get("lint"), dict):
            continue
        if "error" in d["lint"]:
            continue
        if ids is not None and d["figure"] not in ids:
            continue
        recs.append(Rec(d["figure"], d.get("name") or p.stem, d.get("medium") or medium, d.get("variant"),
                        d.get("caption"), d["lint"]))
    return recs


def run_checks(spec: Spec, groups: dict[str, list[Rec]]) -> list[Finding]:
    from . import checks
    out: list[Finding] = []
    for medium, recs in groups.items():
        if not recs:
            continue
        for fn in checks.PER_MEDIUM:
            out.extend(fn(spec, recs, medium))
    first: dict[str, Rec] = {}
    for medium in sorted(groups, key=lambda m: (m != "paper", m)):
        for r in groups[medium]:
            first.setdefault(r.figure, r)
    out.extend(checks.captions(spec, list(first.values())))
    return dedupe(out)


def dedupe(findings: list[Finding]) -> list[Finding]:
    seen, out = set(), []
    for f in findings:
        k = (f.message, f.span)
        if k in seen:
            continue
        seen.add(k)
        out.append(f)
    return out


def lint_project(project, media: tuple[str, ...] | None = None) -> list[Finding]:
    from ..types import media_list
    media = media_list(media) or tuple(project.media)
    ids = {f.id for f in project.spec.figures}
    groups = {m: load(project.out, m, ids) for m in media}
    return run_checks(Spec(project.spec, project.spec_path), groups)


def lint(project, media: tuple[str, ...] | None = None) -> list[Diagnostic]:
    return [f.diagnostic() for f in lint_project(project, media)]
