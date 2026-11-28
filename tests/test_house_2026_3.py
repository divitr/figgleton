from __future__ import annotations

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
import pytest

from figgleton.build.output import describe_svg
from figgleton.kinds.heatmap import scale
from figgleton.style import house, palette, tokens
from figgleton.style.palettes import PALETTES
from figgleton.style.theme import theme


def test_fixes_only_from_2026_3():
    assert house.CURRENT == "2026.3"
    for v in ("2026.1", "2026.2"):
        t = theme(v)
        assert not any(house.fixed(t, f) for f in tokens.FIXES_2026_3)
    t = theme("2026.3")
    assert all(house.fixed(t, f) for f in tokens.FIXES_2026_3)
    assert theme().version == house.CURRENT


@pytest.mark.parametrize("name", list(PALETTES))
@pytest.mark.parametrize("dark", [False, True])
def test_diverging_arms_keep_their_hue(name, dark):
    cm = palette.cmap("diverging", dark, neutral=True)
    for arm in (np.linspace(0.0, 0.46, 24), np.linspace(0.54, 1.0, 24)):
        hues = [palette.lch(palette.hex_of(cm(t)[:3]))[2] for t in arm
                if palette.lch(palette.hex_of(cm(t)[:3]))[1] > 6]
        spread = max(((h - hues[0] + 180) % 360) - 180 for h in hues) - min(
            ((h - hues[0] + 180) % 360) - 180 for h in hues)
        assert spread < 45, (name, dark, spread)


def test_okabe_diverging_has_no_purple_midtones():
    old = palette.cmap("diverging", False, neutral=False)
    new = palette.cmap("diverging", False, neutral=True)
    assert palette.hex_of(old(0.3)[:3]) != palette.hex_of(new(0.3)[:3])
    for t in np.linspace(0.05, 0.45, 9):
        assert 240 < palette.lch(palette.hex_of(new(t)[:3]))[2] < 290


def test_legible_text_meets_contrast_and_keeps_good_colors():
    for c in ("#E69F00", "#56B4E9", "#F0E442", "#009E73"):
        assert palette.contrast(palette.legible(c, "#ffffff"), "#ffffff") >= 4.5
    assert palette.legible("#0072B2", "#ffffff") == "#0072B2"
    assert palette.contrast(palette.legible("#2c3e50", "#151516"), "#151516") >= 4.5
    t = theme("2026.3")
    assert palette.contrast(t.legible("#E69F00"), t.color("paper")) >= 4.5
    assert theme("2026.2").legible("#E69F00") == "#E69F00"


def test_faint_line_colors_go_last():
    cycle = tokens.CATEGORICAL
    out = palette.line_cycle(tuple(cycle), "#ffffff")
    assert out[-1] == "#F0E442" and set(out) == set(cycle)
    t = theme("2026.3")
    assert "#F0E442" not in [t.categorical(i) for i in range(7)]
    assert "#F0E442" in [theme("2026.2").categorical(i) for i in range(8)][:7]


def test_heatmap_scale_is_sequential_unless_it_straddles_the_center():
    pos = np.array([[0.2, 0.5], [0.9, 1.4]])
    assert scale(pos, None, None, None) == ((0.2, 1.4), "sequential")
    both = np.array([[-0.3, 0.1], [0.2, 0.4]])
    (lo, hi), name = scale(both, None, None, None)
    assert name == "diverging" and lo == -hi == -0.4
    (lo, hi), name = scale(pos, None, None, 1.0)
    assert name == "diverging" and lo == pytest.approx(0.2) and hi == pytest.approx(1.8)
    assert scale(pos, (0.0, 2.0), "diverging", None) == ((0.0, 2.0), "diverging")


def test_halo_text_stays_live(tmp_path):
    from figgleton.diagram import ink
    f, ax = plt.subplots()
    arts = ink.halo_text(ax, (0.5, 0.5), "live", halo="#ffffff")
    assert arts[0].get_path_effects() == [] and arts[-1].get_gid() == "halo"
    out = tmp_path / "t.svg"
    with matplotlib.rc_context({"svg.fonttype": "none"}):
        f.savefig(out)
    assert ">live<" in out.read_text()
    plt.close(f)


def test_svg_gets_title_and_desc(tmp_path):
    p = tmp_path / "a.svg"
    p.write_text('<?xml version="1.0"?>\n<svg xmlns="http://www.w3.org/2000/svg" width="10">\n<g/></svg>\n')
    describe_svg(p, "decay", "Signal & noise against time.")
    text = p.read_text()
    assert '<svg xmlns="http://www.w3.org/2000/svg" width="10" role="img">' in text
    assert "<title>decay</title>" in text and "<desc>Signal &amp; noise against time.</desc>" in text
    describe_svg(p, "decay", "again")
    assert text == p.read_text()
