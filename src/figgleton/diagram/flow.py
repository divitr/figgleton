from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

import numpy as np

from ..kinds.base import FieldSpec, Kind, Needs
from ..spec import values as V
from ..style.scope import Layered
from . import ink
from .kinds import layout_of, natural, numbers, pt, unquote, words
from .scene import Hue, Scene, stage

UNIT = 43.2
CELLS: Layered = Layered("cells")
GAP = 0.42
CAPTION_Y = 0.955
CAPTION_SIZE = 11.0
NAME_SIZE = 10.2
SMALL = 9.2
LW = ink.LW
STRIP_IN = 5.8
PAD_X = 0.09
TOP = 1.0
BOTTOM = -0.72


@dataclass
class StageContext:
    ax: Any
    name: str
    o: np.ndarray
    width: float
    hue: Hue
    data: dict[str, Any] = field(default_factory=dict)
    text: bool = True
    theme: Any = None

    @property
    def ink(self) -> str:
        return self.hue.ink

    @property
    def tint(self) -> str:
        return self.hue.tint

    def frame(self, name: str):
        for k, ds in self.data.items():
            if k == name or k.endswith("_" + name):
                return ds.frame
        raise KeyError(f"stage {self.name}: no dataset {name!r}; have {sorted(self.data)}")

    def attrs(self, name: str) -> dict:
        for k, ds in self.data.items():
            if k == name or k.endswith("_" + name):
                return dict(ds.attrs or {})
        return {}

    def blob(self, c, r: float, z: float = 6) -> list:
        return ink.blob(self.ax, tuple(np.asarray(c, float)), r, color=self.ink, face=self.tint, lw=LW, z=z)

    def label(self, xy, s: str, size: float = SMALL, color: Any = None, **kw: Any) -> list:
        if not self.text:
            return []
        return ink.label(self.ax, tuple(np.asarray(xy, float)), s, color or self.ink, size, **kw)

    def end_label(self, tip, u, s: str, size: float = SMALL, gap: float = 2.6) -> list:
        if not self.text:
            return []
        return ink.end_label(self.ax, tuple(np.asarray(tip, float)), tuple(np.asarray(u, float)), s, self.ink, size,
                             gap=gap)


def registered(name: str) -> Callable[[StageContext], Any] | None:
    alias = {"deexcite": "deexcitation", "deexcitation": "deexcite"}.get(name)
    return CELLS.get(name) or (CELLS.get(alias) if alias else None)


def stage_function(mod: Any, name: str) -> Callable[[StageContext], Any] | None:
    if mod is None:
        return registered(name)
    table = getattr(mod, "STAGES", None)
    if isinstance(table, dict) and name in table:
        return table[name]
    fn = getattr(mod, name, None)
    if callable(fn):
        return fn
    alias = {"deexcite": "deexcitation", "deexcitation": "deexcite"}.get(name)
    fn = getattr(mod, alias, None) if alias else None
    return fn if callable(fn) else None


def short_data(data: dict) -> dict[str, Any]:
    out = {}
    for k, ds in data.items():
        if k == "main":
            continue
        out[k] = ds
    if not out and "main" in data:
        out["main"] = data["main"]
    return out


def centers(widths: list[float], gap: float) -> tuple[list[float], float]:
    x, out = 0.0, []
    for w in widths:
        out.append(x + w / 2)
        x += w + gap
    return out, x - gap


def children(ax) -> list:
    return list(ax.get_children())


class Flow:
    def __init__(self, stages: list[str], widths: list[float], gap: float, captions: list[str], mod: Any,
                 data: dict, theme: Any) -> None:
        self.stages = stages
        self.widths = widths
        self.gap = gap
        self.captions = captions
        self.mod = mod
        self.data = data
        self.theme = theme

    def stage(self, ax, i: int, o: np.ndarray, text: bool = True) -> list:
        name = self.stages[i]
        before = {id(a) for a in children(ax)}
        hue = stage(name, self.theme)
        fn = stage_function(self.mod, name) or registered(name)
        sc = StageContext(ax, name, o, self.widths[i], hue, self.data, text, self.theme)
        if fn is not None:
            fn(sc)
        if text and i < len(self.captions) and self.captions[i]:
            ink.label(ax, (o[0], o[1] + CAPTION_Y), self.captions[i], hue.ink, CAPTION_SIZE, va="top")
        return [a for a in children(ax) if id(a) not in before]

    def draw(self, ax, layer: Callable[[str, list], Any] | None = None) -> list[tuple[str, float, float]]:
        xs, _ = centers(self.widths, self.gap)
        cells = []
        for i, name in enumerate(self.stages):
            o = np.array([xs[i], 0.0])
            arts = self.stage(ax, i, o)
            cells.append((name, xs[i] - self.widths[i] / 2, xs[i] + self.widths[i] / 2))
            if i > 0:
                xm = xs[i - 1] + self.widths[i - 1] / 2 + self.gap / 2
                arts += ink.separator(ax, (xm, 0.0))
            if layer is not None:
                layer(name, arts)
        ax.update_datalim([(cells[0][1], -0.5), (cells[-1][2], CAPTION_Y)])
        return cells


def flow_of(ctx_like, plan_options: Callable[[str], Any], data: dict, theme: Any) -> Flow:
    from .custom import resolve_glyphs
    stages = [unquote(s) for s in (plan_options("stages") or [])]
    widths = numbers(plan_options("widths")) or [2.0] * len(stages)
    if len(widths) < len(stages):
        widths += [widths[-1]] * (len(stages) - len(widths))
    gap = float(plan_options("gap") or GAP)
    caps = plan_options("captions")
    captions = [unquote(c) for c in words(caps)] if caps else [s for s in stages]
    mod = resolve_glyphs(ctx_like, plan_options("glyphs"))
    return Flow(stages, widths, gap, captions, mod, short_data(data), theme)


class PlanView:
    def __init__(self, plan) -> None:
        self.plan = plan

    def warn(self, msg: str) -> None:
        pass


class FlowKind(Kind):
    name = "flow"
    statements = True
    fields = (
        FieldSpec("glyphs"),
        FieldSpec("widths"),
        FieldSpec("gap", V.number),
        FieldSpec("captions", V.items),
        FieldSpec("reveal"),
        FieldSpec("icons"),
        FieldSpec("unit"),
    )

    def head(self, raw: str, span) -> dict[str, Any]:
        return {"stages": [s.strip() for s in V.split_top(raw or "", ",") if s.strip()]}

    def needs(self, plan) -> Needs:
        return Needs(canvas=True)

    def draw(self, ctx) -> None:
        ax = ctx.ax
        Scene(ax, theme=ctx.theme)
        flow = flow_of(ctx, ctx.option, ctx.plan.data, ctx.theme)
        cells = flow.draw(ax, lambda name, arts: ctx.add(arts, name))
        _, full = centers(flow.widths, flow.gap)
        unit = pt(ctx.option("unit"), "pt") if ctx.option("unit") else STRIP_IN * 72.0 / (full + 0.08)
        nat = natural(ctx, unit, 0.0, (-PAD_X, full + PAD_X, BOTTOM, TOP))
        meta_hook(ctx, cells, nat)
        stepped(ctx, flow.stages)

    def extras(self, plan) -> list[tuple[str, Callable[..., Any]]]:
        out = []
        for p in plan.panels:
            if p.kind != self.name:
                continue
            icons = words(p.options.get("icons"))
            if not icons:
                continue
            stages = [unquote(s) for s in (p.options.get("stages") or [])]
            for i, name in enumerate(stages):
                out.append((f"icon_{i + 1}_{name}", icon_maker(p, i, "notext" in icons, "transparent" in icons)))
        return out


def stepped(ctx, stages: list[str]) -> None:
    plan = ctx.figure.plan
    if plan.steps or str(ctx.option("reveal") or "").strip() not in ("cumulative", "stages", "each"):
        return
    plan.steps = [frozenset(stages[:k]) for k in range(1, len(stages) + 1)]


def meta_hook(ctx, cells: list[tuple[str, float, float]], nat) -> None:
    ax = ctx.ax
    fctx = ctx.figure

    def update(*_: Any) -> None:
        figure = ax.figure
        inv = figure.transFigure.inverted()
        out = []
        for name, x0, x1 in cells:
            a = inv.transform(ax.transData.transform((x0, 0.0)))[0]
            b = inv.transform(ax.transData.transform((x1, 0.0)))[0]
            out.append({"stage": name, "x0": round(float(a), 5), "x1": round(float(b), 5),
                        "width": round(float(b - a), 5)})
        fctx.meta["panels"] = out
    update()
    L = layout_of(ax)
    if L is not None:
        L.hooks.append(update)


def icon_maker(panel, index: int, notext: bool, transparent: bool) -> Callable[..., Any]:
    def make(fctx: Any = None) -> Any:
        theme = getattr(fctx, "theme", None)
        view = PlanView(panel)
        flow = flow_of(view, panel.options.get, panel.data, theme)
        unit = pt(panel.options["unit"], "pt") if panel.options.get("unit") else UNIT
        scene = Scene.canvas(unit=unit, theme=theme, pad=2.88, transparent=transparent)
        flow.stage(scene.ax, index, np.array([0.0, 0.0]), text=not notext)
        scene.fit()
        return scene.figure
    make.transparent = transparent
    return make


KIND = FlowKind()

__all__ = ["KIND", "FlowKind", "Flow", "StageContext", "flow_of", "centers", "icon_maker"]
