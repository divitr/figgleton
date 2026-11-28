import warnings

import matplotlib

matplotlib.use("Agg")
import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
import pytest

from figgleton.style import dark, fonts, palette, tokens
from figgleton.style.theme import theme
from figgleton.style.venues import VENUES, venue

MEDIUM = {"beamer": "slides", "poster": "poster", "web": "web", "png": "png"}


@pytest.mark.parametrize("name", sorted(VENUES))
@pytest.mark.parametrize("is_dark", [False, True])
@pytest.mark.parametrize("version", ["2026.1", "2026.2"])
def test_rc_valid_for_every_venue(name, is_dark, version):
    t = theme(version, name, MEDIUM.get(name, "paper"), is_dark)
    rc = t.rc()
    validated = mpl.RcParams()
    for k, v in rc.items():
        validated[k] = v
    with mpl.rc_context(rc):
        f, ax = plt.subplots(figsize=(2, 1.5))
        ax.plot([-1, 1], [-2, 3])
        ax.set_xlabel(r"label $\alpha_2$ (MeV)")
        f.canvas.draw()
        plt.close(f)


def test_venue_widths():
    assert venue("article(margin=1.15in)").wide == pytest.approx(6.2)
    assert venue("article(margin=1in)").wide == pytest.approx(6.5)
    assert venue("article(margin=2.5cm, paper=a4)").wide == pytest.approx(8.27 - 5 / 2.54)
    assert (venue("prl").col, venue("prl").wide) == (3.375, 7.0)
    assert venue("beamer").canvas == (6.4, 3.6)
    assert venue("icml").font == "cm" and venue("web").font == "charter" and venue("site").name == "web"
    assert theme("2026.1", "aps", "paper").width("col") == 3.375
    with pytest.raises(ValueError):
        venue("nature")


def test_fonts_resolve():
    for name in ("times", "charter", "cm", "stix"):
        assert fonts.resolve(name) in fonts.FAMILIES
    if fonts.available("Charter"):
        assert fonts.resolve("charter") == "charter"
    rc = fonts.font_rc("charter", "stix")
    assert rc["font.serif"][0] in ("Charter", "STIXGeneral") and rc["mathtext.fontset"] == "stix"
    assert fonts.font_rc("times", "times")["mathtext.rm"] == "Times New Roman" or fonts.resolve("times") == "stix"
    assert fonts.font_rc("cm", "cm")["mathtext.fontset"] == "cm"


def test_charter_faces_are_distinct_when_present():
    from matplotlib import font_manager as fm
    if not fonts.available("Charter"):
        pytest.skip("Charter not installed")
    styles = {fm.get_font(fonts._find("Charter", s, w)).style_name for s, w in fonts.VARIANTS}
    assert len(styles) == 3


def test_cm_venue_renders_minus_without_glyph_warnings():
    t = theme("2026.1", "icml", "paper")
    with mpl.rc_context(t.rc()), warnings.catch_warnings():
        warnings.simplefilter("error")
        f, ax = plt.subplots(figsize=(2, 1.5))
        ax.plot([-3, 3], [-1, 1])
        f.canvas.draw()
        labels = [x.get_text() for x in ax.get_xticklabels()]
        assert any("-" in s or "\u2212" in s for s in labels)
        plt.close(f)


@pytest.mark.parametrize("is_dark", [False, True])
@pytest.mark.parametrize("n", range(2, 9))
def test_ramp_lightness_monotonic(n, is_dark):
    r = palette.ramp(n, is_dark)
    L = [palette.lightness(c) for c in r]
    Y = [palette.luminance(c) for c in r]
    assert all(a > b for a, b in zip(L, L[1:]))
    assert all(a > b for a, b in zip(Y, Y[1:]))
    assert min(a - b for a, b in zip(L, L[1:])) >= 5.0
    assert len(set(r)) == n


def test_ramp_harmonizes_with_ours():
    assert palette.ramp(1)[0].upper() == tokens.OURS
    assert abs(palette.lightness(palette.ramp(5)[2]) - palette.lightness(tokens.OURS)) < 1.0
    t = theme("2026.1", "article", "paper")
    assert t.ramp(0, 1) == tokens.OURS


def test_diverging_and_sequential_maps():
    div = palette.cmap("diverging")
    Ls = [palette.lightness(palette.hex_of(div(x)[:3])) for x in np.linspace(0, 1, 21)]
    assert Ls.index(max(Ls)) == 10
    seq = palette.cmap("sequential")
    Ls = [palette.lightness(palette.hex_of(seq(x)[:3])) for x in np.linspace(0, 1, 21)]
    assert all(a >= b - 0.5 for a, b in zip(Ls, Ls[1:]))
    seqd = palette.cmap("sequential", True)
    Ld = [palette.lightness(palette.hex_of(seqd(x)[:3])) for x in np.linspace(0, 1, 21)]
    assert all(a <= b + 0.5 for a, b in zip(Ld, Ld[1:]))


def test_dark_tokens_soft_and_lighter():
    assert palette.lightness(dark.PAPER) > 3 and palette.lightness(dark.PAPER) < 15
    assert palette.lightness(dark.DARK["ours"]) > palette.lightness(tokens.OURS)
    assert palette.lightness(dark.DARK["measured"]) > 90
    t = theme("2026.1", "web", "web", True)
    assert t.color("ours") == dark.DARK["ours"] and t.color("#0072B2") == dark.DARK["ours"]
    s, f = t.stage("formation")
    assert palette.lightness(s) > palette.lightness(f)


def test_sizes_and_presets():
    p = theme("2026.1", "article", "paper")
    s = theme("2026.1", "beamer", "slides")
    assert p.size("key") == 7.5 and p.size("label") == 10.5 and p.size("letter") == 10.0
    assert s.size("offscale") == 7.5 and p.size("offscale") == 8.0
    assert theme("2026.1", "poster", "poster").size("tick") == pytest.approx(9.5 * 2.4)
    assert p.mark("ours", "line").lw == 1.6 and s.mark("ours", "line").lw == 2.0
    assert p.mark("ours", "point").ms == 6.5 and s.mark("ours", "point").ms == 7.0
    pt = p.mark("ours", "point")
    assert pt.mec == "#ffffff" and pt.mew == 0.5 and pt.marker == "^"
    m = p.mark("measured", "errorbar")
    assert (m.ms, m.capsize, m.marker, m.color) == (3.0, 2.0, "o", "#000000")
    assert s.mark("measured", "errorbar").ms == pytest.approx(3.9)
    bar = p.mark("measured", "refbar")
    assert (bar.elw, bar.capsize, bar.arrow) == (1.0, 2.5, 4.5) and s.mark("measured", "refbar").arrow == 5.5
    ex = p.mark("excluded", "point")
    assert (ex.mfc, ex.mec, ex.ms, ex.mew) == ("#ffffff", "#888888", 3.2, 0.8)
    assert p.mark("prior", "line").ls == "--" and p.mark("reference", "line").ls == ":"
    w = p.mark("ours", "whisker")
    assert w.capsize == 0 and w.ecolor and w.ecolor != w.color
    assert p.mark("ours", "point", ["muted"]).color == tokens.FAINT
    assert p.mark("ours", "point", ["ghost"]).alpha == tokens.GHOST_ALPHA
    assert p.mark("ours", "point", ["hollow"]).mfc == "#ffffff"
    ref = p.refline()
    assert (ref.ls, ref.lw, ref.alpha) == ("--", 0.9, 0.55)


def test_series_roles_and_categorical():
    class D:
        def __init__(self, key, role, label=None):
            self.key, self.role, self.label = key, role, label
    t = theme("2026.1", "article", "paper", False, [D("v3", "ours", "model v3.0"), D("v2", "prior")])
    assert t.series("v3", "line").color == tokens.OURS and t.series("v3").label == "model v3.0"
    assert t.series("a").color == tokens.RANKED[0] and t.series("b").color == tokens.RANKED[1]
    assert t.series("a").color == tokens.RANKED[0]
    plain = theme("2026.1", "article", "paper")
    assert plain.categorical(0) == tokens.OURS


ROLES = ("ours", "prior", "reference", "measured", "second", "theory", "other", "excluded")
FORMS = ("line", "linepoint", "point", "errorbar", "refbar", "whisker", "band", "bar")
TEXT = ("label", "tick", "legend", "key", "header", "letter", "note", "offscale", "small", "title", "cell", "axis")
MEDIA_VENUES = (("paper", "article"), ("slides", "beamer"), ("web", "web"), ("poster", "poster"))
FIELDS = ("lw", "ms", "elw", "capsize", "arrow", "text")
SLIDE_SCALE = 0.6 * 252.0748 / 72.27 / 3.6
LINE_SCALE = 398.3386 / 72.27 / 6.4


def test_house_versions_registered():
    from figgleton.style import house
    assert house.VERSIONS == ("2026.1", "2026.2", "2026.3") and house.CURRENT == "2026.3"
    assert set(tokens.HOUSE) == set(house.VERSIONS)
    assert theme("2026.2", "beamer", "slides").version == "2026.2"


def test_2026_1_snapshot():
    p = theme("2026.1", "article", "paper")
    s = theme("2026.1", "beamer", "slides")
    assert [p.size(r) for r in TEXT] == [10.5, 9.5, 8.5, 7.5, 8.5, 10.0, 6.8, 8.0, 6.5, 12.0, 6.5, 8.5]
    assert [s.size(r) for r in TEXT] == [10.5, 9.5, 8.5, 7.5, 8.5, 10.0, 6.8, 7.5, 6.5, 12.0, 6.5, 8.5]
    assert (s.mark("ours", "line").lw, s.mark("ours", "point").ms, s.mark("measured", "errorbar").ms) == (2.0, 7.0, 3.9)
    assert (p.mark("measured", "errorbar").elw, p.mark("ours", "errorbar").ms, s.mark("ours", "errorbar").ms) == (0.9, 5.0, 6.5)
    assert p.mark("ours", "point", ["dense"]).ms == 2.6 and p.refline().lw == 0.9
    assert (p.scale, s.scale) == (1.0, 1.3)
    rc = s.rc()
    assert (rc["axes.linewidth"], rc["xtick.major.size"], rc["lines.linewidth"], rc["errorbar.capsize"]) == (0.8, 4.0, 2.0, 2.5)
    from dataclasses import replace
    c = replace(s, compact=True)
    assert (c.size("label"), c.size("tick"), c.stretch, c.scale, c.tier) == (8.0, 7.0, 0.75, 1.0, "paper")


@pytest.mark.parametrize("medium,name", MEDIA_VENUES)
def test_2026_2_never_smaller(medium, name):
    old, new = theme("2026.1", name, medium), theme("2026.2", name, medium)
    for r in TEXT:
        assert new.size(r) >= old.size(r), r
    for role in ROLES:
        for form in FORMS:
            for mods in ((), ("dense",), ("hollow",)):
                a, b = old.mark(role, form, mods), new.mark(role, form, mods)
                for f in FIELDS:
                    assert getattr(b, f) >= getattr(a, f) - 1e-9, (role, form, mods, f)
    assert new.refline().lw >= old.refline().lw and new.scale >= old.scale
    ro, rn = old.rc(), new.rc()
    for k, v in ro.items():
        if k.endswith(("size", "width")) and isinstance(v, (int, float)) and not isinstance(v, bool):
            assert rn[k] >= v, k


def test_2026_2_compact_not_smaller():
    from dataclasses import replace
    old = replace(theme("2026.1", "beamer", "slides"), compact=True)
    new = replace(theme("2026.2", "beamer", "slides"), compact=True)
    for r in TEXT:
        assert new.size(r) >= old.size(r), r
    assert new.stretch > old.stretch and new.tier == "paper"
    assert new.size("label") >= 8.0 and new.size("tick") >= 7.0 and new.size("legend") >= 6.5


def test_2026_2_slide_text_readable():
    old, new = theme("2026.1", "beamer", "slides"), theme("2026.2", "beamer", "slides")
    for r in TEXT:
        if r != "offscale":
            assert 1.25 <= new.size(r) / old.size(r) <= 1.45, r
    freya = {"label": 10.5 * 2.093 / 3.254, "tick": 9.5 * 2.093 / 3.254, "legend": 8.5 * 2.093 / 3.254}
    for r, eff in freya.items():
        assert new.size(r) * SLIDE_SCALE >= 1.05 * eff, r
    talk = {"label": 8.0 * 2.204 / 2.3, "tick": 7.0 * 2.204 / 2.3, "legend": 8.0 * 5.345 / 5.717,
            "small": 9.0 * 4.96 / 5.86}
    for r, eff in talk.items():
        assert new.size(r) * LINE_SCALE >= eff, r
    assert new.size("tick") * SLIDE_SCALE >= 7.0 and new.size("key") >= 10.0
    paper = theme("2026.2", "article", "paper")
    assert paper.size("label") >= 10.5 and paper.size("tick") >= 9.5 and paper.size("legend") >= 8.5


def test_2026_2_markers_cover_originals():
    p = theme("2026.2", "article", "paper")
    s = theme("2026.2", "beamer", "slides")
    assert p.mark("measured", "errorbar").ms >= 4.5 and p.mark("measured", "point").ms >= 4.5
    assert p.mark("ours", "point").ms >= 6.5 and p.mark("ours", "whisker").ms >= 6.5
    assert p.mark("ours", "linepoint").ms >= 5.5 and p.mark("reference", "point").ms >= 4.5
    assert p.mark("excluded", "point").ms >= 4.5 and p.mark("second", "errorbar").ms >= 4.5
    assert p.mark("measured", "point", ["dense"]).ms >= 3.6 and p.mark("measured", "errorbar", ["dense"]).elw >= 0.9
    assert p.mark("measured", "errorbar").capsize >= 2.5 and p.mark("ours", "line").lw >= 1.6
    for role in ROLES:
        for form in ("errorbar", "refbar", "whisker"):
            assert p.mark(role, form).elw >= 0.9
        for form in FORMS:
            a, b = p.mark(role, form), s.mark(role, form)
            assert b.lw >= a.lw and b.ms > a.ms and b.elw > a.elw, (role, form)
