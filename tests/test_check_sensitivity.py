import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
from matplotlib import transforms
import pytest
from matplotlib.figure import Figure

from figgleton.layout.check import problems
from figgleton.style.theme import theme

NUCLIDES = ["$^{232}$Th(n,f)", "$^{248}$Cm(n,f)", "$^{232}$U(n,f)", "$^{237}$Np(n,f)", "$^{233}$U(n,f)",
            "$^{240}$Pu(n,f)", "$^{234}$U(n,f)", "$^{239}$Pu(n,f)", "$^{242m}$Am(n,f)", "$^{238}$Pu(n,f)"] * 2


@pytest.fixture
def web_rc():
    with matplotlib.rc_context(theme(medium="web").rc()):
        yield


def category_rows(height):
    f, ax = plt.subplots(figsize=(4, height))
    ax.set_yticks(range(len(NUCLIDES)))
    ax.set_yticklabels(NUCLIDES)
    ax.set_ylim(-0.5, len(NUCLIDES) - 0.5)
    f.subplots_adjust(left=0.35, bottom=0.05, top=0.98)
    return f


def tick_overlaps(out):
    return [m for m in out if "y tick label" in m and "overlaps y tick label" in m]


def test_web_mathtext_category_ticks_measured_clean(web_rc):
    f = category_rows(5.0)
    assert matplotlib.rcParams["svg.fonttype"] == "none"
    assert not tick_overlaps(problems(f))
    plt.close(f)


def test_web_mathtext_category_ticks_real_overlap_detected(web_rc):
    f = category_rows(1.2)
    assert tick_overlaps(problems(f))
    plt.close(f)


def test_measures_figure_without_agg_canvas(web_rc):
    f = Figure(figsize=(3, 2))
    ax = f.add_subplot()
    ax.text(0.5, 0.5, "hello world", transform=ax.transAxes)
    ax.text(0.5, 0.5, "hello again", transform=ax.transAxes)
    assert any("overlaps" in m for m in problems(f))


def marker_with_label(dx_pt):
    f, ax = plt.subplots(figsize=(3, 2))
    ax.plot([0.5], [0.5], "o", ms=8)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    shift = transforms.offset_copy(ax.transData, fig=f, x=dx_pt, y=0.0, units="points")
    ax.text(0.5, 0.5, "241", transform=shift, ha="left", va="center", fontsize=7)
    return f


def marker_hits(out):
    return [m for m in out if "sits on marker" in m]


def test_label_touching_marker_is_not_flagged():
    from figgleton.layout.check import Occupancy, measuring
    f = marker_with_label(3.6)
    renderer = measuring(f)
    area, what = Occupancy(f.axes[0], renderer).hit(f.axes[0].texts[0].get_window_extent(renderer))
    assert what == "marker" and area > 2.0
    assert not marker_hits(problems(f))
    plt.close(f)


def test_label_on_marker_is_flagged():
    f, ax = plt.subplots(figsize=(3, 2))
    ax.plot([0.5], [0.5], "o", ms=8)
    ax.text(0.5, 0.5, "241", ha="center", va="center", fontsize=7)
    assert marker_hits(problems(f))
    plt.close(f)


def text_pair(gap_pt):
    f, ax = plt.subplots(figsize=(3, 2))
    a = ax.text(0.2, 0.5, "241", fontsize=7, ha="left", va="center")
    f.draw_without_rendering()
    w = a.get_window_extent().width * 72.0 / f.dpi
    ax.annotate("242m", (0.2, 0.5), xytext=(w + gap_pt, 0), textcoords="offset points", fontsize=7, ha="left",
                va="center")
    return f


def text_hits(out):
    return [m for m in out if m.startswith("text:") and "'241'" in m and "'242m'" in m]


def test_abutting_texts_not_flagged():
    f = text_pair(-0.05)
    assert not text_hits(problems(f))
    plt.close(f)


def test_intersecting_texts_flagged():
    f = text_pair(-0.6)
    assert text_hits(problems(f))
    plt.close(f)


def test_line_through_text_still_flagged():
    f, ax = plt.subplots(figsize=(3, 2))
    ax.plot([0, 1], [0.5, 0.5], lw=1.5)
    ax.text(0.5, 0.5, "curve key", ha="center", va="center")
    assert [m for m in problems(f) if "sits on line" in m]
    plt.close(f)


def stacked(share):
    f, ax = plt.subplots(figsize=(3, 2))
    a = ax.text(0.2, 0.5, "$^{90}$Rb", fontsize=7, rotation=90)
    f.draw_without_rendering()
    w = a.get_window_extent().width * 72.0 / f.dpi
    shift = transforms.offset_copy(ax.transData, fig=f, x=w * share, y=0.0, units="points")
    ax.text(0.2, 0.5, "$^{99}$Nb", fontsize=7, rotation=90, transform=shift)
    return f


def test_line_height_padding_is_not_an_overlap():
    f = stacked(0.85)
    assert not [m for m in problems(f) if "overlaps" in m]
    plt.close(f)


def test_stacked_glyphs_overlap_detected():
    f = stacked(0.5)
    assert [m for m in problems(f) if "overlaps" in m]
    plt.close(f)


def test_label_inside_filled_region_is_not_flagged_but_edge_crossing_is():
    f, ax = plt.subplots(figsize=(3, 2))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.fill_between([0.0, 1.0], 0.0, 0.5, color="#555555")
    ax.text(0.5, 0.25, "forbidden", ha="center", va="center", fontsize=8)
    assert not [m for m in problems(f) if "filled region" in m]
    ax.text(0.2, 0.5, "straddles", ha="center", va="center", fontsize=8)
    assert [m for m in problems(f) if "filled region" in m and "straddles" in m]
    plt.close(f)
