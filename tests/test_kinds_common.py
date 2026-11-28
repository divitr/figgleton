import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest

from figgleton.context import FigureContext, PanelContext
from figgleton.data import meta as M
from figgleton.data.store import Dataset
from figgleton.kinds import common as C
from figgleton.plan import FigurePlan, PanelPlan
from figgleton.spec.ast import PanelSpec, SeriesDecl
from figgleton.style.theme import theme
from figgleton.types import Span


def decls():
    return [SeriesDecl("v3.0", "ours", "model v3.0", Span("t", 1)),
            SeriesDecl("eval", "reference", "evaluation", Span("t", 1)),
            SeriesDecl("Chi-Nu", "measured", None, Span("t", 1)),
            SeriesDecl("$r=*$", "ramp", None, Span("t", 1))]


def model():
    frame = pd.DataFrame({"series": ["v3.0"] * 3 + ["eval"] * 3, "x": [1, 2, 3] * 2,
                          "y": [1.0, 2.0, 3.0, 1.1, 2.1, 3.1], "system": ["u235"] * 6,
                          "system_label": ["U-235"] * 6})
    return Dataset("model", frame, {"series": M.series(), "system_label": M.text()})


def measured():
    frame = pd.DataFrame({"series": ["Chi-Nu"] * 3, "x": [1, 2, 3], "y": [1.0, 2.0, 2.9], "dy": [0.1, 0.1, 0.2],
                          "hollow": [False, True, False], "system": ["u235"] * 3})
    return Dataset("measured", frame, {"series": M.series(), "dy": M.err("y"), "hollow": M.flag()})


def make(options=None, data=None, keys=None, fig_options=None, row=0):
    th = theme(series=decls())
    data = data if data is not None else {"main": model(), "model": model(), "measured": measured()}
    spec = PanelSpec("xy", "model", "x -> y", [], [], Span("t", 1))
    opts = {"x": "x", "y": ["y"]}
    opts.update(options or {})
    pp = PanelPlan(0, "xy", spec, dict(keys or {}), data, opts, row, 0)
    fp = FigurePlan("t", "wide", [pp], (1, 1), options=dict(fig_options or {}))
    figure, ax = plt.subplots()
    fctx = FigureContext(figure, fp, th)
    ctx = PanelContext(ax, pp, th, fctx)
    fctx.panels.append(ctx)
    return ctx


@pytest.fixture(autouse=True)
def close_all():
    yield
    plt.close("all")


def test_datasets_order_and_grouping():
    ctx = make()
    got = [(g.dataset, g.key, len(g.data)) for g in C.datasets(ctx)]
    assert got == [("model", "v3.0", 3), ("model", "eval", 3), ("measured", "Chi-Nu", 3)]
    names = [n for n, _ in C.dataset_names(ctx)]
    assert names == ["model", "measured"]


def test_datasets_by_column():
    ctx = make({"by": "system"})
    assert [g.key for g in C.datasets(ctx)] == ["u235", "u235"]


def test_draw_form_resolution():
    ctx = make({"draw": {"eval": "points", "measured": "errorbar", "*": "line"}})
    assert C.draw_form(ctx, "model", "eval", "line") == "points"
    assert C.draw_form(ctx, "measured", "Chi-Nu", "points") == "errorbar"
    assert C.draw_form(ctx, "model", "v3.0", "band") == "line"
    raw = make({"draw": "eval = line; \"eval yields\" = points"})
    assert C.draw_form(raw, "model", "eval yields", "line") == "points"
    assert C.draw_form(make(), "model", "v3.0", "line") == "line"


def test_mark_for_flags():
    ctx = make()
    base, layer = C.mark_for(ctx, "v3.0", "points")
    hollow, _ = C.mark_for(ctx, "v3.0", "points", ("hollow",))
    assert hollow.mfc == ctx.theme.color("paper") and hollow.mec == base.color
    second, _ = C.mark_for(ctx, "v3.0", "points", ("second",))
    assert second.color == C.SECOND and second.marker == "s"
    opened, _ = C.mark_for(ctx, "v3.0", "points", ("open",))
    assert opened.color == C.OPEN and opened.marker == "o"


def test_mark_for_ramp():
    frame = pd.DataFrame({"series": ["$r=1$", "$r=2$", "$r=3$"], "x": [1, 2, 3], "y": [1, 2, 3]})
    ds = Dataset("d", frame, {"series": M.series()})
    ctx = make(data={"main": ds, "d": ds})
    cols = [C.mark_for(ctx, k, "points")[0].color for k in ("$r=1$", "$r=2$", "$r=3$")]
    assert cols == [ctx.theme.ramp(i, 3) for i in range(3)]


def test_text_forms():
    notes = Dataset("notes", pd.DataFrame({"system": ["u235"], "note": ["hello"], "e": [0.5]}), {})
    data = {"main": model(), "model": model(), "notes": notes}
    ctx = make(data=data, keys={"system": "u235"})
    assert C.text(ctx, "system_label") == "U-235"
    assert C.text(ctx, '"{note} at {e}" from notes') == "hello at 0.5"
    assert C.text(ctx, '"{note}" from notes') == "hello"
    assert C.text(ctx, '"plain"') == "plain"


def test_axes_labels_ticks_and_formats():
    ctx = make({"xlabel": "time $t$", "ylabel": {"D2": "two", "*": "fallback"}, "loglog": True,
                "xticks": ["8e-3", "2e-2", "6e-2"], "xfmt": "sci", "ylim": (1.0, 10.0)}, keys={"y": "D2"})
    C.axes(ctx, "x", "y")
    ax = ctx.ax
    assert ax.get_xlabel() == "time $t$"
    assert ax.get_ylabel() == "two"
    assert ax.get_xscale() == "log" and ax.get_yscale() == "log"
    assert list(ax.get_xticks()) == [8e-3, 2e-2, 6e-2]
    assert ax.get_ylim() == (1.0, 10.0)
    assert C.sci_label(8e-3) == "$8\\!\\times\\!10^{-3}$"
    assert C.sci_label(1000.0) == "$10^{3}$"
    assert C.formatter("%.2f")(0.5, 0) == "0.50"


def test_axes_label_falls_back_to_figure_and_quantity():
    ctx = make(fig_options={"xlabel": "shared x"})
    C.axes(ctx, "x", "y")
    assert ctx.ax.get_xlabel() == "shared x"
    assert ctx.ax.get_ylabel() == "y"


def test_reference_keeps_limits_and_registers_label():
    ctx = make({"reference": ['identity "Exact agreement"', "y = 1"]})
    ctx.ax.set_xlim(0, 2)
    ctx.ax.set_ylim(0, 2)
    C.reference(ctx)
    assert ctx.ax.get_xlim() == (0, 2)
    labels = [e.label for e, _ in ctx.figure.legends]
    assert labels == ["Exact agreement"]


def test_draw_group_legend_and_flags():
    ctx = make({"hollow": 'hollow "flagged"', "key": "upper left"})
    for g in C.datasets(ctx):
        C.draw_group(ctx, g, "x", "y")
    entries = {e.label: e for e, _ in ctx.figure.legends}
    assert entries["model v3.0"].scope == "figure"
    assert entries["Chi-Nu"].scope == "panel:0"
    assert entries["Chi-Nu"].handle.form == "errorbar"
    assert entries["flagged"].group == "flag"


def test_series_label_sources():
    ctx = make({"labels": {"eval": "custom"}})
    assert C.series_label(ctx, "eval") == "custom"
    assert C.series_label(ctx, "v3.0") == "model v3.0"
    frame = pd.DataFrame({"series": ["a"], "label": ["from column"]})
    ds = Dataset("d", frame, {"series": M.series()})
    ctx2 = make({"series-label": "label"}, data={"main": ds, "d": ds})
    assert C.series_label(ctx2, "a", ds) == "from column"


def test_header_note_letter_top_axis_frame():
    notes = Dataset("notes", pd.DataFrame({"system": ["u235"], "note": ["n1"], "title": ["T"]}), {})
    marks_ds = Dataset("ticks", pd.DataFrame({"system": ["u235", "u235"], "nubar": [2.5, 3.0],
                                              "label": ["a", "b"]}), {})
    frame_ds = Dataset("frames", pd.DataFrame({"system": ["u235"], "xlo": [0.0], "xhi": [5.0], "top": [9.0]}), {})
    data = {"main": model(), "model": model(), "notes": notes, "ticks": marks_ds, "frames": frame_ds}
    ctx = make({"header": "system_label", "note": ['upper left "{note}" "second" in v3.0 from notes'],
                "letter": 'merge "{title}" from notes', "top-axis": 'ticks nubar "{label}"',
                "top-title": 'left "$E_n$"', "frame": "frames yhi = top ylo = 0"},
               data=data, keys={"system": "u235"})
    C.header(ctx)
    C.note(ctx)
    C.letter(ctx)
    C.top_axis(ctx)
    C.frame(ctx)
    assert ctx.headers[0].text == "U-235" and ctx.headers[0].rule
    assert ctx.notes[0].corner == "upper left"
    assert ctx.notes[0].lines == [("n1", None), ("second", "v3.0")]
    assert ctx.notes[1].merge_letter and ctx.notes[1].lines == [("T", None)]
    assert ctx.top.ticks == [2.5, 3.0] and ctx.top.labels == ["a", "b"] and ctx.top.title == "$E_n$"
    assert ctx.ax.get_xlim() == (0.0, 5.0) and ctx.ax.get_ylim() == (0.0, 9.0)


def test_header_left_and_none():
    ctx = make({"header": "left system_label"})
    C.header(ctx)
    assert ctx.headers[0].rule is False
    off = make({"header": "none"})
    C.header(off)
    assert off.headers == []
    lower = make({"header": "system_label"}, row=1)
    C.header(lower)
    assert lower.headers == []


def test_span_and_finish_panel_runs():
    ctx = make({"span": ['x 1..2 "region"'], "reference": ["y = 1"], "draw": {"*": "line"}})
    for g in C.datasets(ctx):
        C.draw_group(ctx, g, "x", "y")
    C.finish_panel(ctx, "x", "y")
    assert any(t.get_text() == "region" for t in ctx.ax.texts)


def test_legend_options_and_keyed_map():
    ctx = make({"legend": "factor upper left"})
    assert C.legend_options(ctx) == {"row": None, "factor": "color", "corner": "upper left"}
    assert C.keyed_map('a = 1; "b c" = x') == {"a": "1", "b c": "x"}
    assert np.allclose(C.floats("1, 2e-2, x"), [1.0, 0.02])


def test_repel_separates_close_labels():
    out = C.repel([10.0, 11.0, 50.0], 8.0)
    assert out[1] - out[0] >= 8.0 - 1e-6
    assert abs(out[2] - 50.0) < 1e-9


def test_annotate_text_alignment():
    ctx = make({"annotate": 'at 0.47, 0.98 "light" right; at 0.51, 0.98 "heavy" left'})
    C.annotate_text(ctx)
    got = {t.get_text(): t.get_ha() for t in ctx.ax.texts}
    assert got == {"light": "right", "heavy": "left"}
