import numpy as np

from figgleton import annotate, marks
from figgleton.context import HandleSpec, LegendEntry


def draw(ctx):
    ax = ctx.ax
    ds = ctx.data("trace")
    curves = {}
    for i, key in enumerate(("v1", "v2")):
        sub = ds.select(series=key)
        x, y = sub.col("x"), sub.col("y")
        mark, layer = ctx.series(key, "line")
        marks.line(ax, x, y, mark, (ctx, layer))
        ctx.legend(LegendEntry(key, ctx.theme.label_of(key), HandleSpec("line", mark), layer, order=i))
        curves[key] = (x, y)
    m = ds.select(series="measured")
    mark, layer = ctx.series("measured", "errorbar")
    marks.errorbar(ax, m.col("x"), m.col("y"), np.vstack([m.col("y_err")] * 2), mark, (ctx, layer))
    ctx.legend(LegendEntry("measured", "measured", HandleSpec("errorbar", mark), layer, order=2))

    ax.set_xlim(0, 10)
    ax.set_ylim(0, 1.45)
    ax.set_xlabel(ds.quantity("x").axis_label())
    ax.set_ylabel(ds.quantity("y").axis_label())

    # the helpers figgleton uses itself: an inset, a gap arrow, and a callout
    annotate.zoom(ctx, (4.75, 5.25), (0.74, 0.96), rect=(0.6, 0.52, 0.36, 0.42), layer="v2")
    x1, y1 = curves["v1"]
    x2, y2 = curves["v2"]
    at = 9.5
    annotate.gap(ctx, at, np.interp(at, x1, y1), np.interp(at, x2, y2), "drift", layer="v2")
    annotate.callout(ctx, (3.05, 1.12), "broad bump", offset=(22.0, 10.0))
