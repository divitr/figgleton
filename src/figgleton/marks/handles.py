from __future__ import annotations

from typing import Any

from matplotlib.collections import LineCollection
from matplotlib.container import ErrorbarContainer
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

from ..style.theme import Mark
from .draw import whisker_color


def line_handle(mark: Mark, label: str | None = None) -> Line2D:
    return Line2D([], [], **{**mark.line_kw(), "label": label if label is not None else mark.label})


def point_handle(mark: Mark, label: str | None = None) -> Line2D:
    return Line2D([], [], **{**mark.point_kw(), "label": label if label is not None else mark.label})


def linepoint_handle(mark: Mark, label: str | None = None) -> Line2D:
    return Line2D([], [], **{**mark.linepoint_kw(), "label": label if label is not None else mark.label})


def _errorbar(mark: Mark, label: str | None, color: str, caps: bool, xerr: bool, marker: bool) -> ErrorbarContainer:
    kw = mark.point_kw()
    data = Line2D([], [], **{**kw, "marker": kw["marker"] if marker else "none", "label": None})
    bars = LineCollection([], colors=[color], linewidths=[mark.elw], alpha=mark.alpha)
    capl = ()
    if caps and mark.capsize > 0:
        capl = tuple(Line2D([], [], color=color, ls="none", marker="|" if xerr else "_", ms=2 * mark.capsize,
                            mew=mark.elw, alpha=mark.alpha) for _ in range(2))
    return ErrorbarContainer((data, capl, (bars,)), has_xerr=xerr, has_yerr=not xerr,
                             label=label if label is not None else mark.label)


def errorbar_handle(mark: Mark, label: str | None = None, xerr: bool = False) -> ErrorbarContainer:
    return _errorbar(mark, label, mark.ecolor or mark.color, True, xerr, True)


def whisker_handle(mark: Mark, label: str | None = None, xerr: bool = False, marker: bool = True) -> ErrorbarContainer:
    return _errorbar(mark, label, whisker_color(mark), False, xerr, marker)


def band_handle(mark: Mark, label: str | None = None, line: bool = True) -> Any:
    patch = Patch(facecolor=mark.color, alpha=mark.band, lw=0, label=label if label is not None else mark.label)
    if not line or mark.lw <= 0:
        return patch
    return (patch, line_handle(mark, label))


def patch_handle(mark: Mark, label: str | None = None) -> Patch:
    edge = mark.mec if mark.mec and mark.mec != mark.fill else "none"
    return Patch(facecolor=mark.mfc or mark.color, edgecolor=edge, alpha=mark.alpha, lw=mark.mew,
                 label=label if label is not None else mark.label)


BUILDERS = {
    "line": line_handle, "point": point_handle, "linepoint": linepoint_handle, "errorbar": errorbar_handle,
    "refbar": errorbar_handle, "whisker": whisker_handle, "band": band_handle, "patch": patch_handle,
    "bar": patch_handle, "dense": errorbar_handle, "refline": line_handle,
}


def handle(form: Any, mark: Mark | None = None, label: str | None = None) -> Any:
    if mark is None and hasattr(form, "form"):
        form, mark = form.form, form.mark
    return BUILDERS.get(form, line_handle)(mark, label)


def label_of(h: Any) -> str:
    if type(h) is tuple:
        return next((x.get_label() for x in reversed(h) if x.get_label()), "")
    return h.get_label()


def legend_kwargs(handles: list) -> dict:
    from matplotlib.legend_handler import HandlerTuple
    out = {"handles": list(handles), "labels": [label_of(h) for h in handles]}
    if any(type(h) is tuple for h in handles):
        out["handler_map"] = {tuple: HandlerTuple(ndivide=1, pad=0.0)}
    return out
