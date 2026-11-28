from __future__ import annotations

import numpy as np
import pandas as pd
from matplotlib.ticker import FixedLocator, NullLocator

from ..spec import values as V
from ..style import house
from . import common as C
from .base import FieldSpec, Kind, register

DARK_TEXT = 0.22


def raw(f) -> str:
    return f.raw.strip()


def colormap(theme, name):
    import matplotlib
    if name is None or name in ("sequential", "diverging", "family"):
        return theme.cmap(name or "diverging")
    try:
        return matplotlib.colormaps[str(name)]
    except KeyError:
        return theme.cmap("diverging")


def scale(grid, vlim, name, center):
    finite = grid[np.isfinite(grid)]
    lo, hi = (float(finite.min()), float(finite.max())) if finite.size else (0.0, 1.0)
    c = 0.0 if center is None else float(center)
    diverging = name == "diverging" or center is not None or (name in (None, "") and lo < c < hi)
    if name in (None, ""):
        name = "diverging" if diverging else "sequential"
    if vlim is not None:
        return vlim, name
    if diverging:
        m = max(abs(lo - c), abs(hi - c)) or 1.0
        return (c - m, c + m), name
    if hi <= lo:
        hi = lo + 1.0
    return (lo, hi), name


def readable(img, v: float, ink: str, light: str) -> bool:
    from ..style.palette import contrast, hex_of
    cell = hex_of(img.cmap(img.norm(v))[:3])
    return contrast(light, cell) > contrast(ink, cell)


class BarLocator:

    def __init__(self, parent, gap: float, width: float) -> None:
        self.parent, self.gap, self.width = parent, gap, width

    def __call__(self, ax, renderer):
        from matplotlib.transforms import Bbox
        w, _ = self.parent.figure.get_size_inches()
        p = self.parent.get_position(original=False)
        x0 = p.x1 + self.gap / w
        return Bbox.from_bounds(x0, p.y0, self.width / w, p.height)


def colorbar(ctx, img, label) -> None:
    from matplotlib.ticker import MaxNLocator
    theme = ctx.theme
    k = theme.stretch * (1.4 if theme.tier == "slides" else 1.0)
    ax = ctx.ax
    cax = ax.inset_axes([1.0, 0.0, 0.05, 1.0])
    cax.set_axes_locator(BarLocator(ax, 0.07 * k, 0.075 * k))
    bar = ax.figure.colorbar(img, cax=cax)
    bar.outline.set_visible(False)
    bar.ax.tick_params(length=house.ticks(theme, "major") * 0.6 * theme.stretch, labelsize=theme.size("tick"),
                       width=house.weight(theme, "tick") * theme.stretch)
    bar.locator = MaxNLocator(nbins=4 if theme.tier == "slides" else 5, steps=[1, 2, 2.5, 5, 10])
    bar.minorticks_off()
    bar.update_ticks()
    if label:
        bar.set_label(label, size=theme.size("label"))
    ctx.add(cax, None)


class Heatmap(Kind):
    name = "heatmap"
    aliases = {"grid": {}}
    fields = (
        FieldSpec("sort", raw),
        FieldSpec("text", raw),
        FieldSpec("text-color", raw),
        FieldSpec("cmap", raw),
        FieldSpec("vlim", V.span_range),
        FieldSpec("center", raw),
        FieldSpec("colorbar", raw),
        FieldSpec("fmt", raw),
    )

    def draw(self, ctx) -> None:
        xcat = ctx.option("category")
        ycat = ctx.option("x")
        ys = ctx.option("y") or []
        value = ys[0] if ys else None
        if xcat is None or ycat is None or value is None:
            ctx.warn("heatmap needs 'xcat, ycat -> value'")
            return
        ds = ctx.data()
        frame = ds.frame
        xs = list(pd.unique(frame[xcat].dropna()))
        sort = ctx.option("sort")
        if isinstance(sort, str) and sort in frame.columns:
            order = frame.groupby(ycat, sort=False)[sort].min().sort_values(kind="stable")
            yl = list(order.index)
        else:
            yl = list(pd.unique(frame[ycat].dropna()))
        xi = {v: i for i, v in enumerate(xs)}
        yi = {v: i for i, v in enumerate(yl)}
        grid = np.full((len(yl), len(xs)), np.nan)
        for _, r in frame.iterrows():
            if r[xcat] in xi and r[ycat] in yi:
                grid[yi[r[ycat]], xi[r[xcat]]] = float(r[value])
        fixed = house.fixed(ctx.theme, "heatmap")
        if fixed:
            vlim, name = scale(grid, C.span_of(ctx.option("vlim")), ctx.option("cmap"), C.number(ctx.option("center")))
        else:
            vlim, name = C.span_of(ctx.option("vlim")), ctx.option("cmap")
            if vlim is None:
                m = np.nanmax(np.abs(grid)) if np.isfinite(grid).any() else 1.0
                vlim = (-m, m)
        cmap = colormap(ctx.theme, name).with_extremes(bad=ctx.theme.color("paper"))
        ax = ctx.ax
        img = ax.imshow(np.ma.masked_invalid(grid), cmap=cmap, vmin=vlim[0], vmax=vlim[1], origin="lower",
                        aspect="auto", interpolation="nearest", extent=(-0.5, len(xs) - 0.5, -0.5, len(yl) - 0.5),
                        zorder=1)
        ctx.add(img, None)
        self.cells(ctx, frame, xcat, ycat, value, xi, yi, vlim, img if fixed else None)
        if fixed:
            ax.tick_params(length=0)
            for side in ax.spines.values():
                side.set_visible(False)
            if str(ctx.option("colorbar") or "").strip().lower() not in ("none", "off", "false", "no"):
                colorbar(ctx, img, C.axis_label(ctx, "value", value))
        ax.xaxis.set_major_locator(FixedLocator(list(range(len(xs)))))
        ax.xaxis.set_minor_locator(NullLocator())
        ax.set_xticklabels([str(v) for v in xs])
        ax.yaxis.set_major_locator(FixedLocator(list(range(len(yl)))))
        ax.yaxis.set_minor_locator(NullLocator())
        ax.set_yticklabels([str(v) for v in yl])
        ax.set_xlim(-0.5, len(xs) - 0.5)
        ax.set_ylim(-0.5, len(yl) - 0.5)
        xlabel = C.axis_label(ctx, "x", None)
        if xlabel:
            ax.set_xlabel(xlabel)
        ylabel = C.axis_label(ctx, "y", None)
        if ylabel:
            ax.set_ylabel(ylabel)
        C.title(ctx)
        C.header(ctx)
        C.letter(ctx)
        C.note(ctx)

    def cells(self, ctx, frame, xcat, ycat, value, xi, yi, vlim, img=None) -> None:
        tcol = ctx.option("text")
        fmt = ctx.option("fmt")
        if tcol is None and fmt is None:
            return
        flag_col, flag_color = None, None
        tc = ctx.option("text-color")
        if isinstance(tc, str) and "=" in tc:
            k, v = tc.split("=", 1)
            flag_col, flag_color = k.strip(), C.unquote(v.strip())
        size = ctx.theme.size("cell")
        ink = ctx.theme.color("ink")
        for _, r in frame.iterrows():
            if r[xcat] not in xi or r[ycat] not in yi:
                continue
            v = float(r[value])
            if tcol is not None and tcol in frame.columns:
                t = r[tcol]
                t = "" if t is None or (isinstance(t, float) and np.isnan(t)) else str(t)
            elif np.isfinite(v):
                t = C.formatter(fmt or "%.2f")(v, None)
            else:
                t = ""
            if not t:
                continue
            light = ctx.theme.color(flag_color or "paper")
            if flag_col is not None and flag_col in frame.columns:
                dark = bool(r[flag_col])
            elif img is not None:
                dark = np.isfinite(v) and readable(img, v, ink, light)
            else:
                dark = np.isfinite(v) and abs(v) > DARK_TEXT * max(abs(vlim[0]), abs(vlim[1])) / 0.35
            color = light if dark else ink
            ctx.ax.text(xi[r[xcat]], yi[r[ycat]], t, ha="center", va="center", fontsize=size, color=color, zorder=3)


register(Heatmap())
