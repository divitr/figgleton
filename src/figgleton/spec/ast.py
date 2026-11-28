from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from ..types import Span

FIGURE_FIELDS = {
    "caption", "layout", "reveal", "slides", "paper", "web", "site", "poster", "png", "letters", "size",
    "legend", "row-labels", "col-labels", "share", "title", "when", "media", "name", "aspect",
    "height", "ghost", "data", "note", "variant", "order", "widths", "heights", "names",
    "xlabel", "ylabel", "stack-label", "width", "sizes", "rc",
}


@dataclass
class Field:
    key: str
    qualifier: str | None
    raw: str
    span: Span
    lines: list[str] = field(default_factory=list)


@dataclass
class Statement:
    words: list[str]
    span: Span
    body: list["Statement | Field"] = field(default_factory=list)
    raw: str = ""


@dataclass
class PanelSpec:
    kind: str
    name: str | None
    head: str
    fields: list[Field]
    statements: list[Statement]
    span: Span

    def get(self, key: str) -> list[Field]:
        return [f for f in self.fields if f.key == key]

    def flags(self) -> set[str]:
        return {s.words[0] for s in self.statements if len(s.words) == 1 and not s.body}


@dataclass
class FigureSpec:
    id: str
    flags: list[str]
    panels: list[PanelSpec]
    fields: list[Field]
    span: Span

    def get(self, key: str) -> list[Field]:
        return [f for f in self.fields if f.key == key]


@dataclass
class SeriesDecl:
    key: str
    role: str
    label: str | None
    span: Span
    options: dict = field(default_factory=dict)


@dataclass
class QuantityDecl:
    name: str
    symbol: str | None
    label: str | None
    unit: str | None
    span: Span
    extra: str = ""


@dataclass
class ProjectSpec:
    style: str
    venues: dict[str, str]
    series: list[SeriesDecl]
    quantities: list[QuantityDecl]
    figures: list[FigureSpec]
    fields: list[Field]
    path: Path

    def figure(self, fid: str) -> FigureSpec | None:
        for f in self.figures:
            if f.id == fid:
                return f
        return None

    def get(self, key: str) -> list[Field]:
        return [f for f in self.fields if f.key == key]
