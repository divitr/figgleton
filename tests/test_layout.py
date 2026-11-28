import struct
from pathlib import Path

import numpy as np
import pytest

from figgleton.context import HandleSpec, HeaderBand, LegendEntry, TopAxis
from figgleton.kinds.base import Kind, register
from figgleton.plan import FigurePlan, PanelPlan
from figgleton.render import close, render, write
from figgleton.spec.ast import PanelSpec
from figgleton.style.theme import theme
from figgleton.types import Span


class Probe(Kind):
    name = "probe_layout"

    def draw(self, ctx):
        ax = ctx.ax
        x = np.linspace(2.4, 4.6, 40)
        k = ctx.index
        for j, key in enumerate(("v3.0", "v2.0.2")):
            mark, layer = ctx.series(key, "line")
            line = ax.plot(x, 0.8 + 0.02 * j + 0.03 * (x - 2.4) + 0.002 * k, **mark.line_kw())
            ctx.add(line, layer)
            ctx.legend(LegendEntry(key, mark.label or key, HandleSpec("line", mark), layer, order=j))
        mark, layer = ctx.series("data", "errorbar")
        ax.errorbar(x[::5], 0.81 + 0.03 * (x[::5] - 2.4), yerr=0.004, **mark.errorbar_kw())
        ctx.legend(LegendEntry("data", "lab a 1969", HandleSpec("errorbar", mark), None, order=2))
        ax.set_xlabel(r"mean neutron multiplicity $\bar\nu$")
        ax.set_ylabel(ctx.option("ylabel_text") or r"$D_2$")
        if ctx.option("top") and ctx.plan.row == 0:
            ctx.top_axis(TopAxis([2.5, 3.2, 3.9, 4.5], ["thermal", "5", "10", "14"], r"$E_n$ (MeV)", "left"))
        if ctx.option("colhead") and ctx.plan.row == 0:
            ctx.header(HeaderBand(f"system {k}", 0.04, 0.96, "axes", 0))
        if ctx.option("note"):
            ctx.note([("measured 1.00 s", None), ("FREYA +2%", "v3.0")])
        if ctx.option("merge"):
            ctx.note([(f"{0.34 + k:.2f} MeV", None)], merge_letter=True)
        if ctx.option("annot"):
            from figgleton import annotate
            annotate.span(ctx, 3.0, 3.4, r"near $^{132}$Sn")
            annotate.label(ctx, x, 0.8 + 0.03 * (x - 2.4), "v3.0 curve")
            annotate.gap(ctx, 4.0, 0.848, 0.868, "gap")
            annotate.callout(ctx, (2.6, 0.81), "first point")
            annotate.value(ctx, 4.5, 0.87, "1.23")
            annotate.zoom(ctx, (3.0, 3.5), (0.81, 0.84))
        if ctx.option("key"):
            ctx.legend(LegendEntry("src", "source A", HandleSpec("point", mark), None, scope=f"panel:{k}"))


register(Probe())


def plan_for(rows, cols, medium="paper", share=("none", "none"), opts=None, panel_opts=None, steps=(), height=None):
    spec = PanelSpec("probe_layout", None, "", [], [], Span("t", 1))
    panels = [PanelPlan(i, "probe_layout", spec, {}, {}, dict(panel_opts or {}), i // cols, i % cols)
              for i in range(rows * cols)]
    return FigurePlan("t", "wide", panels, (rows, cols), share[0], share[1], steps=[frozenset(s) for s in steps],
                      options=dict(opts or {}), medium=medium, height=height)


def th(medium="paper"):
    from figgleton.spec.ast import SeriesDecl
    decls = [SeriesDecl("v3.0", "ours", "model v3.0", Span("t", 1)),
             SeriesDecl("v2.0.2", "prior", "model v2.0.2", Span("t", 1)),
             SeriesDecl("data", "measured", "lab a 1969", Span("t", 1))]
    venue = "article(margin=1.15in)" if medium == "paper" else None
    return theme("2026.1", venue_spec=venue, medium=medium, series=decls)


def png_size(path: Path):
    with open(path, "rb") as f:
        head = f.read(24)
    return struct.unpack(">II", head[16:24])


def content(r):
    import matplotlib as mpl
    from figgleton.layout.size import content_box
    with mpl.rc_context(r.rc):
        return content_box(r.figure)


@pytest.mark.parametrize("grid", [(1, 1), (2, 3), (5, 1)])
def test_exact_width(grid):
    rows, cols = grid
    t = th()
    share = ("col" if rows > 1 else "none", "row" if cols > 1 else "none")
    r = render(plan_for(rows, cols, share=share, panel_opts={"top": True, "colhead": True}), t)
    from figgleton.layout.size import saved_width
    assert abs(saved_width(r.figure) - 6.2) < 0.002
    x0, y0, x1, y1 = content(r)
    w, h = r.figure.get_size_inches()
    assert abs(x0 - 0.04) < 0.002 and abs(x1 - (w - 0.04)) < 0.002
    assert abs(y0 - 0.04) < 0.002 and abs(y1 - (h - 0.04)) < 0.002
    assert not [d for d in r.diagnostics if d.level == "error"]
    close(r)


def test_slides_fixed_canvas():
    r = render(plan_for(1, 2, medium="slides", panel_opts={"note": True}), th("slides"))
    w, h = r.figure.get_size_inches()
    assert (round(w, 3), round(h, 3)) == (6.4, 3.6)
    x0, y0, x1, y1 = content(r)
    assert x0 >= -1e-3 and y0 >= -1e-3 and x1 <= w + 1e-3 and y1 <= h + 1e-3
    close(r)


def test_steps_identical_size(tmp_path):
    steps = [(), ("v2.0.2",), ("v2.0.2", "v3.0")]
    r = render(plan_for(1, 2, medium="slides", panel_opts={"note": True}, steps=steps), th("slides"))
    files = write(r, tmp_path / "s", ("png",))
    sizes = {png_size(p) for p in files if p.suffix == ".png"}
    assert len(files) == 4 and len(sizes) == 1
    close(r)


def test_ghost_steps(tmp_path):
    steps = [(), ("v2.0.2",), ("v2.0.2", "v3.0")]
    r = render(plan_for(1, 1, medium="slides", opts={"ghost": "true"}, steps=steps), th("slides"))
    files = write(r, tmp_path / "g", ("png",))
    assert len({png_size(p) for p in files}) == 1
    assert all(a.get_visible() for arts in r.context.layers.values() for a in arts)
    close(r)


def test_headers_stay_put_after_fit():
    import matplotlib as mpl
    r = render(plan_for(2, 3, share=("col", "row"), panel_opts={"top": True, "colhead": True}), th())
    mpl.rcParams.update(r.rc)
    ax = r.context.panels[0].ax
    r.figure.draw_without_rendering()
    rend = r.figure.canvas.get_renderer()
    heads = [t for t in ax.texts if t.get_text().startswith("system")]
    assert heads
    before = (heads[0].get_window_extent(rend).y0 - ax.bbox.y1) * 72 / r.figure.dpi
    r.figure.set_size_inches(9.0, 7.0)
    r.figure.draw_without_rendering()
    after = (heads[0].get_window_extent(rend).y0 - ax.bbox.y1) * 72 / r.figure.dpi
    assert abs(before - after) < 0.05
    sec = ax.child_axes[0]
    assert sec.get_tightbbox(rend).y1 < heads[0].get_window_extent(rend).y0
    close(r)


def test_letters_row_major():
    r = render(plan_for(2, 3, share=("col", "row")), th())
    letters = [p.letter for p in r.context.plan.panels]
    assert letters == ["a", "b", "c", "d", "e", "f"]
    for pc in r.context.panels:
        assert any(t.get_text() == f"({pc.plan.letter})" for t in pc.ax.texts)
    close(r)


def test_letters_merge_and_off():
    r = render(plan_for(1, 2, panel_opts={"merge": True}), th())
    texts = [t.get_text() for t in r.context.panels[1].ax.texts]
    assert "(b) 1.34 MeV" in texts
    close(r)
    r = render(plan_for(1, 2, opts={"letters": "none"}), th())
    assert not any(t.get_text().startswith("(") for pc in r.context.panels for t in pc.ax.texts)
    close(r)
    r = render(plan_for(1, 2, medium="slides"), th("slides"))
    assert not any(t.get_text().startswith("(") for pc in r.context.panels for t in pc.ax.texts)
    close(r)


def test_shared_labels_deduped():
    r = render(plan_for(2, 3, share=("col", "row")), th())
    xl = [pc.ax.get_xlabel() for pc in r.context.panels]
    assert sum(bool(s) for s in xl) == 1 and xl[4]
    yl = [pc.ax.get_ylabel() for pc in r.context.panels]
    assert sum(bool(s) for s in yl) == 1
    assert r.context.panels[0].ax.xaxis._major_tick_kw.get("label1On") is False
    assert r.context.panels[3].ax.xaxis._major_tick_kw.get("label1On", True) is not False
    close(r)


def test_legend_row_above_and_tagged():
    steps = [(), ("v2.0.2",), ("v2.0.2", "v3.0")]
    r = render(plan_for(1, 2, medium="slides", steps=steps), th("slides"))
    legs = r.figure.legends
    assert len(legs) == 1
    r.figure.draw_without_rendering()
    rend = r.figure.canvas.get_renderer()
    bb = legs[0].get_window_extent(rend)
    ax = r.context.panels[0].ax
    assert bb.y0 > ax.get_tightbbox(rend).y1 - 1
    assert abs(bb.x0 - ax.bbox.x0) < 2
    tagged = set(map(id, r.context.layers.get("v3.0", [])))
    assert any(id(t) in tagged for t in legs[0].get_texts())
    close(r)


def test_notes_and_keys_inside():
    r = render(plan_for(1, 2, panel_opts={"note": True, "key": True}), th())
    ax = r.context.panels[0].ax
    assert any("FREYA +2%" == t.get_text() for t in ax.texts)
    tagged = set(map(id, r.context.layers.get("v3.0", [])))
    assert any(t.get_text() == "FREYA +2%" and id(t) in tagged for t in ax.texts)
    from matplotlib.legend import Legend
    assert any(isinstance(a, Legend) for a in ax.artists)
    close(r)


def test_check_reports_overlap():
    import matplotlib.pyplot as plt
    from figgleton.layout.check import problems
    f, ax = plt.subplots(figsize=(3, 2))
    ax.text(0.5, 0.5, "hello world", transform=ax.transAxes)
    ax.text(0.5, 0.5, "hello again", transform=ax.transAxes)
    ax.text(1.5, 0.5, "far away", transform=ax.transAxes)
    out = problems(f)
    assert any("overlaps" in m for m in out)
    assert any("off the canvas" in m for m in out)
    plt.close(f)


def test_annotations_render(tmp_path):
    r = render(plan_for(1, 1, panel_opts={"annot": True}), th())
    assert not [d for d in r.diagnostics if d.level == "error"], r.diagnostics
    ax = r.context.panels[0].ax
    texts = [t.get_text() for t in ax.texts]
    assert any("Sn" in t for t in texts) and "v3.0 curve" in texts and "first point" in texts
    assert ax.child_axes
    write(r, tmp_path / "a", ("png",))
    close(r)


class RowProbe(Kind):
    name = "probe_rowlegend"

    def draw(self, ctx):
        ax = ctx.ax
        x = np.linspace(0, 1, 20)
        for j, key in enumerate(("v3.0", "v2.0.2")):
            mark, layer = ctx.series(key, "line")
            ax.plot(x, x * (j + 1), **mark.line_kw())
            ctx.legend(LegendEntry(key, mark.label or key, HandleSpec("line", mark), layer,
                                   scope=f"row:{ctx.plan.row}", order=j))
        ax.set_xlabel("x")
        ax.set_ylabel("y")


register(RowProbe())


def test_row_legend_does_not_widen_columns():
    spec = PanelSpec("probe_rowlegend", None, "", [], [], Span("t", 1))
    panels = [PanelPlan(i, "probe_rowlegend", spec, {}, {}, {"legend": "row below" if i >= 3 else "row above"},
                        i // 3, i % 3) for i in range(6)]
    plan = FigurePlan("t", "wide", panels, (2, 3), "none", "none", options={"row-labels": ["(a) top", "(b) bottom"],
                                                                          "letters": "none"})
    r = render(plan, th())
    xs = [pc.ax.get_position() for pc in r.context.panels[:3]]
    widths = [b.width for b in xs]
    gaps = [xs[1].x0 - xs[0].x1, xs[2].x0 - xs[1].x1]
    assert max(widths) - min(widths) < 1e-6
    assert abs(gaps[0] - gaps[1]) < 0.01
    assert len(r.figure.legends) == 2
    r.figure.draw_without_rendering()
    rend = r.figure.canvas.get_renderer()
    top = r.figure.legends[0].get_window_extent(rend)
    assert top.y0 > r.context.panels[0].ax.bbox.y1
    close(r)


def test_figure_width_option():
    from figgleton.layout.size import saved_width
    r = render(plan_for(1, 1, opts={"width": "2.3in"}), th())
    assert abs(saved_width(r.figure) - 2.3) < 0.002
    close(r)


def test_corner_words():
    from figgleton.layout.corners import ANCHOR, find, normal
    assert normal("upper center") == "upper center"
    assert normal("center") == "center"
    assert normal("center right") == "center right"
    assert find("upper left marker ncol = 2") == "upper left"
    assert find("factor lower center") == "lower center"
    assert find("color") is None
    assert ANCHOR["center left"] == (0.0, 0.5)


def test_key_clears_letter():
    r = render(plan_for(1, 2, panel_opts={"key": "upper left"}), th())
    r.figure.draw_without_rendering()
    rend = r.figure.canvas.get_renderer()
    from matplotlib.legend import Legend
    for pc in r.context.panels:
        leg = [a for a in pc.ax.artists if isinstance(a, Legend)][0].get_window_extent(rend)
        letter = [t for t in pc.ax.texts if t.get_text().startswith("(")][0].get_window_extent(rend)
        assert not (leg.x0 < letter.x1 and letter.x0 < leg.x1 and leg.y0 < letter.y1 and letter.y0 < leg.y1)
    close(r)


def test_headline_one_row_and_ranked():
    from figgleton.layout.legend import ranked
    from figgleton.style.theme import Mark
    gray = Mark(color="#7f7f7f")
    blue = Mark(color="#0072B2")
    es = [LegendEntry("identity", "Exact agreement", HandleSpec("line", gray), order=0),
          LegendEntry("flag:open", "not scored", HandleSpec("point", gray), group="flag", order=-1),
          LegendEntry("data", "measured", HandleSpec("errorbar", Mark(color="black")), order=0),
          LegendEntry("a", "A", HandleSpec("line", blue), order=2),
          LegendEntry("b", "B", HandleSpec("line", blue), order=1)]
    assert [e.label for e in ranked(es)] == ["measured", "B", "A", "Exact agreement", "not scored"]
    r = render(plan_for(1, 3), th())
    assert len(r.figure.legends) == 1
    assert len({round(t.get_window_extent(r.figure.canvas.get_renderer()).y0)
                for t in r.figure.legends[0].get_texts()}) == 1
    close(r)


def test_check_ignores_rotated_tick_labels():
    import matplotlib.pyplot as plt
    from figgleton.layout.check import problems
    f, ax = plt.subplots(figsize=(4, 3))
    ax.set_xticks(range(10))
    ax.set_xticklabels([f"Long label {k}" for k in range(10)], rotation=40, ha="right")
    f.subplots_adjust(bottom=0.45, left=0.3)
    assert not [m for m in problems(f) if "overlaps" in m]
    plt.close(f)


def test_share_labels_keeps_ticklabels():
    r = render(plan_for(1, 2, share=("none", "row"), opts={"share": "y labels"}), th())
    assert r.context.panels[1].ax.yaxis._major_tick_kw.get("label1On", True) is not False
    close(r)
    r = render(plan_for(1, 2, share=("none", "row"), opts={"share": "y"}), th())
    assert r.context.panels[1].ax.yaxis._major_tick_kw.get("label1On") is False
    close(r)


class Crowded(Kind):
    name = "probe_crowded"

    def draw(self, ctx):
        ax = ctx.ax
        x = np.linspace(5.0, 10.0, 12)
        mark, layer = ctx.series("data", "errorbar")
        ax.errorbar(x, 6.0 + 0.4 * (x - 5.0), yerr=0.2, **mark.errorbar_kw())
        ax.set_xlim(0, 10)
        ax.set_ylim(0, 10)
        for j, label in enumerate(("Popeko 1976", "Hwang 1974\n(excluded)")):
            ctx.legend(LegendEntry(f"s{j}", label, HandleSpec("errorbar", mark), None, scope=f"panel:{ctx.index}"))


register(Crowded())


def test_key_avoids_data_with_multiline_entry():
    spec = PanelSpec("probe_crowded", None, "", [], [], Span("t", 1))
    plan = FigurePlan("t", "col", [PanelPlan(0, "probe_crowded", spec, {}, {}, {"key": "upper right"}, 0, 0)],
                      (1, 1), "none", "none", medium="paper")
    r = render(plan, th())
    r.figure.draw_without_rendering()
    rend = r.figure.canvas.get_renderer()
    from matplotlib.legend import Legend
    ax = r.context.panels[0].ax
    leg = [a for a in ax.artists if isinstance(a, Legend)][0].get_window_extent(rend)
    x = np.linspace(5.0, 10.0, 12)
    pts = ax.transData.transform(np.column_stack([x, 6.0 + 0.4 * (x - 5.0)]))
    inside = (pts[:, 0] > leg.x0) & (pts[:, 0] < leg.x1) & (pts[:, 1] > leg.y0) & (pts[:, 1] < leg.y1)
    assert not inside.any()
    close(r)


def test_narrow_width_on_slides_uses_compact_text():
    full = render(plan_for(1, 1, medium="slides"), th("slides"))
    narrow = render(plan_for(1, 1, medium="slides", opts={"width": "2.3in"}), th("slides"))
    try:
        assert narrow.context.theme.compact and not full.context.theme.compact
        assert narrow.context.theme.tier == "paper"
        assert narrow.rc["xtick.labelsize"] < full.rc["xtick.labelsize"]
        assert narrow.rc["xtick.labelsize"] <= 7.5 and narrow.rc["axes.labelsize"] <= 8.5
        w, _ = narrow.figure.get_size_inches()
        assert abs(w - 2.3) < 0.01
    finally:
        close(full)
        close(narrow)


ROOT = Path(__file__).resolve().parents[1]


def parity_render(project_dir, fid, medium="paper"):
    from figgleton.build.project import open_project
    from figgleton.kinds import load_all
    from figgleton.spec.resolve import resolve
    load_all()
    project = open_project(project_dir)
    with project.using():
        plans, _ = resolve(project.spec, project.spec.figure(fid), medium, project.data)
        th_ = theme(version=project.style, venue_spec=project.venue(medium), medium=medium,
                    series=project.spec.series)
        return render(plans[0], th_)


def test_legend_respects_declared_order_over_form():
    from figgleton.layout.legend import ranked
    from figgleton.style.theme import Mark
    blue = Mark(color="#0072B2")
    es = [LegendEntry("v3.0", "FREYA", HandleSpec("point", blue), order=-99.0),
          LegendEntry("measured", "measured", HandleSpec("errorbar", Mark(color="black")), order=-100.0)]
    assert [e.label for e in ranked(es)] == ["measured", "FREYA"]
    es = [LegendEntry("data", "data", HandleSpec("errorbar", Mark(color="black")), order=0),
          LegendEntry("a", "A", HandleSpec("line", blue), order=1)]
    assert [e.label for e in ranked(es)] == ["data", "A"]


def test_headline_ncol_is_honoured():
    r = render(plan_for(1, 2, opts={"legend": "above ncol = 1"}), th())
    try:
        rend = r.figure.canvas.get_renderer()
        ys = {round(t.get_window_extent(rend).y0) for leg in r.figure.legends for t in leg.get_texts()}
        assert len(ys) == 3
    finally:
        close(r)


def test_equal_aspect_panels_anchor_top_and_skip_label_alignment():
    import matplotlib.pyplot as plt
    from types import SimpleNamespace
    from figgleton.layout.engine import fixed_aspect, top_anchor
    f, (a, b) = plt.subplots(1, 2)
    a.set_aspect("equal")
    top_anchor(SimpleNamespace(axes=[a, b]))
    assert a.get_anchor() == "N" and b.get_anchor() == "C"
    assert fixed_aspect(a) and not fixed_aspect(b)
    plt.close(f)


def test_delayed_parity_label_stays_with_its_axes():
    r = parity_render(ROOT / "parity" / "freya" / "figs", "delayed")
    try:
        r.figure.draw_without_rendering()
        rend = r.figure.canvas.get_renderer()
        ax = r.context.panels[0].ax
        lab = ax.xaxis.label.get_window_extent(rend)
        assert ax.bbox.y0 - lab.y1 < 40 * r.figure.dpi / 72.0
        right = r.context.panels[1].ax
        assert abs(ax.bbox.y1 - right.bbox.y1) < 2.0
    finally:
        close(r)


def test_bench_isomers_rows_keep_original_height():
    r = parity_render(ROOT / "parity" / "freya" / "figs", "bench_isomers")
    try:
        r.figure.draw_without_rendering()
        hs = [pc.ax.bbox.height / r.figure.dpi for pc in r.context.panels]
        assert len(hs) == 5 and min(hs) >= 0.9
    finally:
        close(r)


def test_slide_headline_fits_canvas():
    from figgleton.context import LegendEntry as LE

    class Wide(Probe):
        name = "probe_wide_legend"

        def draw(self, ctx):
            super().draw(ctx)
            mark, layer = ctx.series("v3.0", "line")
            for k in range(6):
                ctx.legend(LE(f"x{k}", f"a rather long legend entry number {k}", HandleSpec("line", mark), None,
                              order=10 + k))
    register(Wide())
    spec = PanelSpec("probe_wide_legend", None, "", [], [], Span("t", 1))
    plan = FigurePlan("t", "wide", [PanelPlan(0, "probe_wide_legend", spec, {}, {}, {}, 0, 0)], (1, 1), "none",
                      "none", medium="slides")
    r = render(plan, th("slides"))
    try:
        r.figure.draw_without_rendering()
        rend = r.figure.canvas.get_renderer()
        for leg in r.figure.legends:
            bb = leg.get_window_extent(rend)
            assert bb.x0 >= -0.5 and bb.x1 <= r.figure.bbox.x1 + 0.5
    finally:
        close(r)


def test_house_hinting_only_in_new_style():
    new = theme(version="2026.2", medium="paper").rc()
    old = theme(version="2026.1", medium="paper").rc()
    assert new["text.hinting"] == "no_hinting"
    assert "text.hinting" not in old


def test_compare_cli_passes_squash_and_sheet_flags():
    from figgleton.cli import parser
    args = parser().parse_args(["compare", "parity/freya", "--no-squash", "--no-sheets"])
    assert args.no_squash and args.no_sheets


def test_check_flags_text_on_data_with_area():
    import matplotlib.pyplot as plt
    from figgleton.layout.check import problems
    f, ax = plt.subplots(figsize=(3, 2))
    ax.plot([0, 1], [0, 1], lw=2)
    ax.text(0.5, 0.5, "on the line", ha="center", va="center")
    out = problems(f)
    hit = [m for m in out if "sits on line" in m]
    assert hit and "pt^2" in hit[0]
    plt.close(f)


def test_check_ignores_hidden_tick_labels():
    import matplotlib.pyplot as plt
    from figgleton.layout.check import problems
    f, (a, b) = plt.subplots(1, 2, figsize=(4, 2))
    a.set_xticks([0.5])
    a.set_xticklabels(["hidden label"])
    a.text(0.5, -0.1, "visible", transform=a.transAxes, ha="center", va="top")
    a.xaxis.set_visible(False)
    assert not [m for m in problems(f) if "hidden label" in m]
    plt.close(f)


def test_check_reports_tick_labels_near_neighbour():
    import matplotlib.pyplot as plt
    from figgleton.layout.check import problems
    f, (a, b) = plt.subplots(1, 2, figsize=(4, 2))
    f.subplots_adjust(wspace=0.0)
    b.set_yticks([0.5])
    b.set_yticklabels(["0.50"])
    assert [m for m in problems(f) if m.startswith("gap:") and "panel 1" in m]
    plt.close(f)


def test_does_not_fit_warning_on_cramped_slides():
    r = render(plan_for(6, 1, medium="slides"), th("slides"))
    try:
        msgs = [d.message for d in r.context.diagnostics]
        assert any("does not fit slides" in m and "split" in m for m in msgs)
    finally:
        close(r)


def test_stacked_identical_ylabels_collapse_on_slides():
    r = render(plan_for(4, 1, medium="slides", panel_opts={"ylabel_text": "isomer / total"}), th("slides"))
    try:
        shown = [pc.ax.get_ylabel() for pc in r.context.panels]
        assert shown.count("isomer / total") == 1
        assert not [d for d in r.context.diagnostics if "overlaps" in d.message and "isomer" in d.message]
    finally:
        close(r)


def test_paper_keeps_per_row_ylabels_when_they_fit():
    r = render(plan_for(2, 1, panel_opts={"ylabel_text": "D"}), th())
    try:
        assert [pc.ax.get_ylabel() for pc in r.context.panels] == ["D", "D"]
    finally:
        close(r)


def test_wrap_label_and_key_floor():
    from figgleton.layout.legend import key_floor, wrap_label
    assert "\n" in wrap_label("Schuster 2019, 1-4 MeV")
    assert wrap_label("short") == "short"
    t = th("slides")
    assert key_floor(t) <= t.size("key")


def test_row_label_wraps_on_fixed_canvas():
    from types import SimpleNamespace
    import matplotlib.pyplot as plt
    from figgleton.layout.labels import breaks, fit_row_label
    f = plt.figure(figsize=(6.4, 3.6))
    L = SimpleNamespace(fixed=True, height=3.6, rows=2, figure=f)
    text = r"(a) Equilibrium distribution with a long name ($\sigma = 0.3$)"
    out = fit_row_label(L, text, 12.0, 1)
    assert "\n" in out and out.replace("\n", " ") == text
    assert all(text[k] == " " for k in breaks(text))
    plt.close(f)


def test_note_moves_off_data_when_corner_is_crowded():
    spec = PanelSpec("probe_note_crowd", None, "", [], [], Span("t", 1))

    class Crowd(Probe):
        name = "probe_note_crowd"

        def draw(self, ctx):
            ax = ctx.ax
            x = np.linspace(0, 1, 50)
            ax.plot(x, 0.035 + 0.0 * x, color="k")
            ax.set_ylim(0, 1)
            ctx.note([("a note that is wide", None)], corner="lower right")
    register(Crowd())
    plan = FigurePlan("t", "col", [PanelPlan(0, "probe_note_crowd", spec, {}, {}, {}, 0, 0)], (1, 1), "none",
                      "none", medium="paper")
    r = render(plan, th())
    try:
        ax = r.context.panels[0].ax
        t = [x for x in ax.texts if x.get_text() == "a note that is wide"][0]
        r.figure.draw_without_rendering()
        bb = t.get_window_extent(r.figure.canvas.get_renderer())
        assert bb.y0 > ax.bbox.y0 + 0.5 * ax.bbox.height
    finally:
        close(r)


def test_split_slides_keep_shared_y():
    from figgleton.spec.resolve import split_share
    assert split_share("row", [None, None], "y") == "row"
    assert split_share("none", [None, None], "y") == "none"


def test_groups_below_layout_keyword():
    r = parity_render(ROOT / "parity" / "freya" / "figs", "sc_heat_check")
    try:
        r.figure.draw_without_rendering()
        rend = r.figure.canvas.get_renderer()
        ax = r.context.panels[0].ax
        under = [t for t in r.figure.texts if "MeV" in t.get_text()]
        assert under and all(t.get_window_extent(rend).y1 < ax.bbox.y0 for t in under)
        assert ax.bbox.height / r.figure.dpi > 0.5
    finally:
        close(r)


def test_declared_order_leads_legend():
    from figgleton.layout.legend import ranked
    from figgleton.style.theme import Mark
    def entry(key, order, color="#0072B2"):
        return LegendEntry(key, key, HandleSpec("line", Mark(color=color)), None, order=order)
    got = ranked([entry("v3.0", 1.0), entry("ref", 1200.0, "#7f7f7f"), entry("v2.0.2", 0.0),
                  entry("other", 1300.0)], ["v2.0.2", "v3.0"])
    assert [e.key for e in got] == ["v2.0.2", "v3.0", "other", "ref"]


def test_note_wrap_keeps_value_with_error():
    from figgleton.layout.notes import split, wrapped
    assert split("measured 10.37 $\\pm$ 0.15 s") == ["measured", "10.37 $\\pm$ 0.15 s"]
    assert split("average half-life") == ["average", "half-life"]
    lines = wrapped([("short", None), ("measured 9.06 \u00b1 0.05 s", "v3.0")], True)
    assert lines == [("short", None), ("measured", "v3.0"), ("9.06 \u00b1 0.05 s", "v3.0")]


def test_reference_line_breaks_around_text():
    import matplotlib.pyplot as plt
    from figgleton.layout.knock import gaps
    from matplotlib.transforms import Bbox
    d = np.array([[0.0, 50.0], [100.0, 50.0]])
    out = gaps(d, [Bbox.from_extents(40, 45, 60, 55)], True, 1.0)
    assert np.isnan(out[2]).all() and out[1][0] == 39.0 and out[3][0] == 61.0
    assert gaps(d, [Bbox.from_extents(40, 60, 60, 70)], True, 1.0) is None
    plt.close("all")


def test_crowded_note_shrinks_then_clears_data():
    plan = plan_for(1, 3, medium="slides", panel_opts={"note": True})
    r = render(plan, theme(medium="slides"))
    try:
        msgs = [d.message for d in r.diagnostics if "sits on" in d.message and "text" in d.message]
        assert not msgs, msgs
    finally:
        close(r)
