from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from .data.store import Dataset
from .spec.ast import PanelSpec

Share = Literal["none", "col", "row", "all"]


@dataclass
class PanelPlan:
    index: int
    kind: str
    spec: PanelSpec
    keys: dict[str, Any]
    data: dict[str, Dataset]
    options: dict[str, Any]
    row: int = 0
    col: int = 0
    block: int = 0
    rowspan: int = 1
    colspan: int = 1
    letter: str | None = None

    def option(self, name: str, default: Any = None) -> Any:
        v = self.options.get(name, default)
        return default if v is None else v


@dataclass
class FigurePlan:
    id: str
    size: str
    panels: list[PanelPlan]
    grid: tuple[int, int]
    share_x: Share = "none"
    share_y: Share = "none"
    steps: list[frozenset[str]] = field(default_factory=list)
    letters: dict[str, Any] = field(default_factory=dict)
    legend: dict[str, Any] = field(default_factory=dict)
    options: dict[str, Any] = field(default_factory=dict)
    inputs: list[Path] = field(default_factory=list)
    variant: str | None = None
    medium: str = "paper"
    caption: str | None = None
    height: float | None = None
    width_ratios: list[float] | None = None
    height_ratios: list[float] | None = None

    @property
    def name(self) -> str:
        return f"{self.id}_{self.variant}" if self.variant else self.id

    def option(self, name: str, default: Any = None) -> Any:
        v = self.options.get(name, default)
        return default if v is None else v
