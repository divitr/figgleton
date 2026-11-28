from __future__ import annotations

import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

import matplotlib

matplotlib.use("Agg")
import matplotlib as mpl
import matplotlib.pyplot as plt

from .context import FigureContext, PanelContext
from .kinds.base import lookup
from .plan import FigurePlan
from .style.theme import Theme
from .types import Diagnostic, error


@dataclass
class Rendered:
    figure: Any
    context: FigureContext
    steps: list[frozenset[str]]
    extras: list[tuple[str, Callable[[], Any]]] = field(default_factory=list)
    diagnostics: list[Diagnostic] = field(default_factory=list)
    rc: dict = field(default_factory=dict)


def build_axes(plan: FigurePlan, theme: Theme):
    try:
        from .layout import engine
        return engine.build(plan, theme)
    except ImportError:
        from .layout import grid
        return grid.build(plan, theme)


def finish(fctx: FigureContext) -> None:
    try:
        from .layout import engine
        return engine.finish(fctx)
    except ImportError:
        from .layout import finish as naive
        return naive.finish(fctx)


def narrow(plan: FigurePlan, theme: Theme) -> Theme:
    if theme.compact or theme.medium == "poster":
        return theme
    from dataclasses import replace
    from .layout.grid import explicit_width
    own = explicit_width(plan)
    if not own and not theme.venue.canvas:
        from .style.house import fixed
        if fixed(theme, "compact-by-width"):
            own = theme.width(getattr(plan, "size", "wide") or "wide")
    if not own:
        return theme
    canvas = theme.venue.canvas
    limit = canvas[0] - 1e-6 if theme.medium == "slides" and canvas else 0.6 * theme.width("wide")
    return replace(theme, compact=True) if own < limit else theme


def render(plan: FigurePlan, theme: Theme) -> Rendered:
    from .style.engine import figure_scope
    with figure_scope(plan):
        return render_scoped(plan, theme)


def render_scoped(plan: FigurePlan, theme: Theme) -> Rendered:
    theme = narrow(plan, theme)
    rc = theme.rc()
    with mpl.rc_context(rc):
        figure, axes = build_axes(plan, theme)
        fctx = FigureContext(figure, plan, theme)
        raw_overrides(fctx)
        for p, ax in zip(plan.panels, axes):
            fctx.panels.append(PanelContext(ax, p, theme, fctx))
        for pc in fctx.panels:
            kind, _ = lookup(pc.plan.kind)
            if kind is None:
                fctx.diagnostics.append(error(f"{plan.name}: unknown kind {pc.plan.kind!r}", pc.plan.spec.span))
                continue
            try:
                kind.draw(pc)
            except Exception as exc:
                tb = traceback.format_exc(limit=4)
                fctx.diagnostics.append(error(f"{plan.name}: {pc.plan.kind} failed: {exc}", pc.plan.spec.span,
                                              tb.strip().splitlines()[-1]))
        finish(fctx)
        extras = []
        for pc in fctx.panels:
            kind, _ = lookup(pc.plan.kind)
            if kind is not None:
                for name, fn in kind.extras(plan):
                    extras.append((name, fn))
    return Rendered(figure, fctx, list(plan.steps), extras, list(fctx.diagnostics), rc)


def raw_overrides(fctx: FigureContext) -> None:
    from .style.scope import active
    sheet = active()
    if sheet is not None:
        for name, key in sheet.raw():
            fctx.warn(f"raw rc override {key} from stylesheet {name}")


def visible(r: Rendered, shown: frozenset[str]) -> None:
    for layer, artists in r.context.layers.items():
        on = layer in shown
        for a in artists:
            a.set_visible(on)


def write(r: Rendered, stem: Path, formats: tuple[str, ...] = ("pdf", "png")) -> list[Path]:
    from .build.reveal import write_steps
    return write_steps(r, Path(stem), formats)


def close(r: Rendered) -> None:
    plt.close(r.figure)
