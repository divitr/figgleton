from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any, Literal

from matplotlib.container import Container

from .types import Diagnostic, warning

if TYPE_CHECKING:
    from matplotlib.artist import Artist
    from matplotlib.axes import Axes
    from matplotlib.figure import Figure

    from .data.store import Dataset
    from .plan import FigurePlan, PanelPlan
    from .style.theme import Mark, Theme


@dataclass(frozen=True)
class HandleSpec:
    form: Literal["line", "point", "errorbar", "whisker", "band", "patch", "linepoint"]
    mark: "Mark"


@dataclass(frozen=True)
class LegendEntry:
    key: str
    label: str
    handle: HandleSpec
    layer: str | None = None
    scope: str = "figure"
    group: str = "main"
    order: float = 0.0


@dataclass(frozen=True)
class HeaderBand:
    text: str
    x0: float
    x1: float
    coords: Literal["data", "axes"] = "axes"
    level: int = 0
    layer: str | None = None
    rule: bool = True


@dataclass(frozen=True)
class TopAxis:
    ticks: list[float]
    labels: list[str]
    title: str | None = None
    title_at: Literal["left", "above"] = "left"


@dataclass
class Note:
    lines: list[tuple[str, str | None]]
    corner: str | None = None
    merge_letter: bool = False
    size: str = "note"
    box: bool = False


def flat(objs: Any) -> list:
    out = []
    if objs is None:
        return out
    if isinstance(objs, (list, tuple, Container)):
        for o in objs:
            out.extend(flat(o))
        return out
    out.append(objs)
    return out


class PanelContext:
    def __init__(self, ax: "Axes", plan: "PanelPlan", theme: "Theme", figure: "FigureContext") -> None:
        self.ax = ax
        self.plan = plan
        self.theme = theme
        self.figure = figure
        self.notes: list[Note] = []
        self.top: TopAxis | None = None
        self.headers: list[HeaderBand] = []

    @property
    def medium(self) -> str:
        return self.theme.medium

    @property
    def index(self) -> int:
        return self.plan.index

    def data(self, role: str = "main") -> "Dataset":
        if role in self.plan.data:
            return self.plan.data[role]
        if role == "main" and self.plan.data:
            return next(iter(self.plan.data.values()))
        raise KeyError(f"panel has no dataset {role!r}")

    def panel_row(self, role: str) -> dict[str, Any]:
        ds = self.data(role)
        frame = ds.frame
        for k, v in self.plan.keys.items():
            if k in frame.columns:
                frame = frame[frame[k] == v]
        if len(frame) == 0:
            return {}
        return {k: (None if v is None else v) for k, v in frame.iloc[0].to_dict().items()}

    def option(self, name: str, default: Any = None) -> Any:
        v = self.plan.options.get(name)
        if isinstance(v, dict) and v and all(isinstance(k, str) for k in v):
            for key in self.plan.keys.values():
                if str(key) in v:
                    return v[str(key)]
            if "*" in v:
                return v["*"]
            return v
        return default if v is None else v

    def option_map(self, name: str) -> dict[str, Any]:
        v = self.plan.options.get(name)
        if v is None:
            return {}
        if isinstance(v, dict):
            return dict(v)
        return {"*": v}

    def keyed(self, name: str, key: Any, default: Any = None) -> Any:
        m = self.option_map(name)
        if key is not None and str(key) in m:
            return m[str(key)]
        return m.get("*", default)

    def layer_for(self, key: Any) -> str | None:
        k = None if key is None else str(key)
        for step in self.figure.plan.steps:
            if k in step:
                return k
        return None

    def series(self, key: Any, form: str = "line", *mods: str) -> tuple["Mark", str | None]:
        extra = set(mods)
        emph = self.option("emphasize") or []
        mute = self.option("mute") or []
        if key is not None and str(key) in [str(m) for m in mute]:
            extra.add("muted")
        mark = self.theme.series(None if key is None else str(key), form, extra)
        if emph and key is not None and str(key) not in [str(e) for e in emph]:
            from dataclasses import replace

            from .style import tokens
            from .style.house import fixed
            if fixed(self.theme, "emphasis-gray"):
                mark = replace(mark.muted(self.theme.color("faint")), lw=mark.lw * 0.75)
            else:
                mark = replace(mark, alpha=mark.alpha * tokens.EMPHASIS_ALPHA)
        overrides = self.option("color!")
        if isinstance(overrides, str):
            overrides = {"*": overrides}
        if isinstance(overrides, dict) and key is not None and str(key) in overrides:
            from dataclasses import replace
            raw = str(overrides[str(key)]).strip().strip('"')
            if raw.startswith(("mode.", "stage.")):
                color = self.theme.resolve_color(raw)
            else:
                color = self.theme.color(raw)
            mark = replace(mark, color=color, mec=color)
            if raw.startswith("#"):
                self.figure.warn(f"raw color override for {key}")
        return mark, self.layer_for(key)

    def add(self, artists: Any, layer: str | None = None) -> Any:
        if layer is not None:
            self.figure.layers.setdefault(layer, []).extend(flat(artists))
        return artists

    def legend(self, entry: LegendEntry) -> None:
        self.figure.add_legend(entry, self.index)

    def header(self, band: HeaderBand) -> None:
        self.headers.append(band)

    def groups(self, spans: list[tuple[str, float, float, float | None]], new_label: str | None = None,
               layer: str | None = None) -> None:
        for label, start, end, first_new in spans:
            self.headers.append(HeaderBand(label, start - 0.38, end + 0.38, "data", 0))
            if new_label and first_new is not None and first_new > start:
                self.headers.append(HeaderBand(new_label, first_new - 0.38, end + 0.38, "data", 1, layer))
            elif new_label and first_new is not None:
                self.headers.append(HeaderBand(new_label, start - 0.38, end + 0.38, "data", 1, layer))

    def top_axis(self, spec: TopAxis) -> None:
        self.top = spec

    def note(self, lines: list[tuple[str, str | None]] | str, corner: str | None = None,
             merge_letter: bool = False) -> None:
        if isinstance(lines, str):
            lines = [(lines, None)]
        self.notes.append(Note(list(lines), corner, merge_letter))

    def place(self, glyph: str, at: tuple[float, float], width_pt: float, coords: str = "data", **params: Any) -> Any:
        from .diagram.place import place
        return place(self, glyph, at, width_pt, coords, **params)

    def template(self, text: str, row: dict[str, Any] | None = None) -> str:
        from .data.expr import template
        env = dict(self.plan.keys)
        if row:
            env.update(row)
        return template(text, env)

    def warn(self, message: str) -> None:
        self.figure.warn(f"panel {self.index}: {message}")


class FigureContext:
    def __init__(self, figure: "Figure", plan: "FigurePlan", theme: "Theme") -> None:
        self.figure = figure
        self.plan = plan
        self.theme = theme
        self.panels: list[PanelContext] = []
        self.layers: dict[str, list["Artist"]] = {}
        self.legends: list[tuple[LegendEntry, int]] = []
        self.diagnostics: list[Diagnostic] = []
        self.meta: dict[str, Any] = {}
        self.extras: list[tuple[str, Any]] = []

    def add_legend(self, entry: LegendEntry, panel: int) -> None:
        for e, _ in self.legends:
            if e.key == entry.key and e.scope == entry.scope and e.group == entry.group:
                return
        self.legends.append((entry, panel))

    def tag(self, layer: str | None, artists: Any) -> Any:
        if layer is not None:
            self.layers.setdefault(layer, []).extend(flat(artists))
        return artists

    def warn(self, message: str) -> None:
        if not any(d.message == message for d in self.diagnostics):
            self.diagnostics.append(warning(f"{self.plan.name}: {message}"))
