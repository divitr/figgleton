from __future__ import annotations

from typing import Any

import numpy as np

from ..style import palette
from ..style.theme import Mark
from .base import arr, default_ref, default_span, err, shift, tag


def point(ax, x, y, mark: Mark, layer_ctx: Any = None, offset: tuple[float, float] = (0.0, 0.0)) -> list:
    art = ax.plot(arr(x), arr(y), transform=shift(ax, *offset), **{**mark.point_kw(), "label": None})
    return tag(art, layer_ctx)


def line(ax, x, y, mark: Mark, layer_ctx: Any = None, sort: bool = False, step: str | None = None) -> list:
    xs, ys = arr(x), arr(y)
    if sort:
        o = np.argsort(xs, kind="stable")
        xs, ys = xs[o], ys[o]
    kw = {**mark.line_kw(), "label": None}
    if step:
        kw["drawstyle"] = f"steps-{step}"
    return tag(ax.plot(xs, ys, **kw), layer_ctx)


def linepoint(ax, x, y, mark: Mark, layer_ctx: Any = None, sort: bool = False) -> list:
    xs, ys = arr(x), arr(y)
    if sort:
        o = np.argsort(xs, kind="stable")
        xs, ys = xs[o], ys[o]
    return tag(ax.plot(xs, ys, **{**mark.linepoint_kw(), "label": None}), layer_ctx)


def errorbar(ax, x, y, yerr, mark: Mark, layer_ctx: Any = None, xerr=None,
             offset: tuple[float, float] = (0.0, 0.0)):
    xs, ys = arr(x), arr(y)
    kw = {**mark.errorbar_kw(), "label": None}
    if offset != (0.0, 0.0):
        kw["transform"] = shift(ax, *offset)
    art = ax.errorbar(xs, ys, yerr=err(yerr, len(ys)), xerr=err(xerr, len(xs)), **kw)
    for cap in art[1]:
        cap.set_markeredgewidth(mark.elw)
    return tag(art, layer_ctx)


def whisker_color(mark: Mark) -> str:
    return mark.ecolor or palette.mix(mark.color, mark.fill if mark.fill != "none" else "#ffffff", 0.5)


def whisker(ax, x, y, yerr, mark: Mark, layer_ctx: Any = None, xerr=None, marker: bool = True,
            offset: tuple[float, float] = (0.0, 0.0)):
    xs, ys = arr(x), arr(y)
    kw = {**mark.errorbar_kw(), "label": None, "capsize": 0.0, "capthick": 0.0, "ecolor": whisker_color(mark),
          "elinewidth": mark.elw}
    if not marker:
        kw["fmt"] = "none"
    if offset != (0.0, 0.0):
        kw["transform"] = shift(ax, *offset)
    art = ax.errorbar(xs, ys, yerr=err(yerr, len(ys)), xerr=err(xerr, len(xs)), **kw)
    for coll in art[2]:
        coll.set_zorder(mark.z - 0.5)
        coll.set_alpha(1.0)
    return tag(art, layer_ctx)


def band(ax, x, lo, hi, mark: Mark, layer_ctx: Any = None, axis: str = "y", alpha: float | None = None):
    kw = mark.band_kw(alpha)
    if axis == "y":
        art = ax.fill_between(arr(x), arr(lo), arr(hi), **kw)
    else:
        art = ax.fill_betweenx(arr(x), arr(lo), arr(hi), **kw)
    return tag(art, layer_ctx)


def span(ax, lo: float, hi: float, mark: Mark | None = None, layer_ctx: Any = None, axis: str = "y"):
    m = mark or default_span()
    kw = {"color": m.color, "alpha": m.band, "lw": 0, "zorder": m.z - 1}
    art = (ax.axhspan if axis == "y" else ax.axvspan)(lo, hi, **kw)
    return tag(art, layer_ctx)


def refline(ax, value: float | str = 1.0, mark: Mark | None = None, layer_ctx: Any = None, axis: str = "y"):
    if value == "identity":
        return identity(ax, mark, layer_ctx)
    m = mark or default_ref()
    kw = {**m.line_kw(), "label": None}
    art = (ax.axhline if axis == "y" else ax.axvline)(float(value), **kw)
    return tag(art, layer_ctx)


def identity(ax, mark: Mark | None = None, layer_ctx: Any = None, slope: float = 1.0):
    m = mark or default_ref()
    kw = {**m.line_kw(), "label": None}
    if ax.get_xscale() == "log" and ax.get_yscale() == "log":
        art = ax.axline((1.0, 1.0), (10.0, 10.0 ** slope), **kw)
    else:
        art = ax.axline((0.0, 0.0), slope=slope, **kw)
    return tag(art, layer_ctx)
