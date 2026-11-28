from __future__ import annotations

import numpy as np
import pandas as pd
from matplotlib.ticker import FixedLocator, NullLocator

from ..spec import values as V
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


class Heatmap(Kind):
    name = "heatmap"
    aliases = {"grid": {}}
    fields = (
        FieldSpec("sort", raw),
        FieldSpec("text", raw),
        FieldSpec("text-color", raw),
        FieldSpec("cmap", raw),
        FieldSpec("vlim", V.span_range),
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
        vlim = C.span_of(ctx.option("vlim"))
        if vlim is None:
            m = np.nanmax(np.abs(grid)) if np.isfinite(grid).any() else 1.0
            vlim = (-m, m)
        cmap = colormap(ctx.theme, ctx.option("cmap")).with_extremes(bad=ctx.theme.color("paper"))
        ax = ctx.ax
        img = ax.imshow(np.ma.masked_invalid(grid), cmap=cmap, vmin=vlim[0], vmax=vlim[1], origin="lower",
                        aspect="auto", interpolation="nearest", extent=(-0.5, len(xs) - 0.5, -0.5, len(yl) - 0.5),
                        zorder=1)
        ctx.add(img, None)
        self.cells(ctx, frame, xcat, ycat, value, xi, yi, vlim)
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

    def cells(self, ctx, frame, xcat, ycat, value, xi, yi, vlim) -> None:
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
            if flag_col is not None and flag_col in frame.columns:
                dark = bool(r[flag_col])
            else:
                dark = np.isfinite(v) and abs(v) > DARK_TEXT * max(abs(vlim[0]), abs(vlim[1])) / 0.35
            color = ctx.theme.color(flag_color or "paper") if dark else ink
            ctx.ax.text(xi[r[xcat]], yi[r[ycat]], t, ha="center", va="center", fontsize=size, color=color, zorder=3)


register(Heatmap())
