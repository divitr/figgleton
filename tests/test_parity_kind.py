from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pytest

from figgleton.kinds import load_all
from figgleton.kinds.base import lookup
from figgleton.kinds.parity import padded, parse_limits
from figgleton.render import render
from figgleton.spec.parser import parse_file
from figgleton.spec.resolve import resolve
from figgleton.style.theme import theme

ROOT = Path(__file__).resolve().parents[1]
SADDLE = ROOT / "parity" / "saddle" / "figs"
FREYA = ROOT / "parity" / "freya" / "figs"


def rendered(figs, fid, medium="paper"):
    from figgleton.build.project import open_project
    load_all()
    project = open_project(figs)
    figure = project.spec.figure(fid)
    with project.using():
        out, diags = resolve(project.spec, figure, medium, project.data)
        assert not [d for d in diags if d.level == "error"]
        th = theme(version=project.style, venue_spec=project.venue(medium), medium=medium,
                   series=project.spec.series)
        return render(out[0], th)


@pytest.fixture(autouse=True)
def close_all():
    yield
    plt.close("all")


def test_registered():
    load_all()
    kind, _ = lookup("parity")
    assert kind is not None and kind.name == "parity"


def test_parse_limits():
    assert parse_limits("square pad 1.8x") == {"square": True, "pad": ("x", 1.8), "min": None, "box": True}
    assert parse_limits("equal pad 1.8x") == {"square": True, "pad": ("x", 1.8), "min": None, "box": False}
    got = parse_limits("square pad 3.5% min 1.18x")
    assert got["pad"] == ("pct", 0.035) and got["min"] == ("x", 1.18)
    assert parse_limits(None)["square"] is True
    assert parse_limits("free")["square"] is False


def test_padded_matches_saddle_attrs():
    lo, hi = padded(177.85742732812673, 14387.259290234739, parse_limits("square pad 3.5% min 1.18x"), True)
    assert lo == pytest.approx(150.72663332892097) and hi == pytest.approx(16976.96596247698)
    lo, hi = padded(0.25, 1.0019377885824925, parse_limits("square pad 1.25x"), True)
    assert lo == pytest.approx(0.2) and hi == pytest.approx(1.2524222357281156)
    lo, hi = padded(2.0, 4.0, {"square": True, "pad": ("frac", 0.05), "min": None}, False)
    assert (lo, hi) == pytest.approx((1.9, 4.1))


@pytest.mark.skipif(not (SADDLE / "data" / "real_targets.parquet").exists(), reason="saddle data missing")
def test_saddle_figure3_factorized():
    r = rendered(SADDLE, "figure3")
    fctx = r.context
    assert len(fctx.panels) == 3
    for pc in fctx.panels:
        ax = pc.ax
        assert ax.get_xscale() == "log" and ax.get_yscale() == "log"
        assert ax.get_xlim() == pytest.approx(ax.get_ylim())
    a = fctx.panels[0].ax
    assert a.get_xlim() == pytest.approx((150.72663332892097, 16976.96596247698), rel=1e-6)
    entries = [(e.label, e.scope, e.group) for e, _ in fctx.legends]
    panel0 = {(lab, g) for lab, sc, g in entries if sc == "panel:0"}
    assert {lab for lab, g in panel0 if g == "marker"} == {"PC1", "PC10", "mixture", "two-mode"}
    assert {"MNIST", "CIFAR-10", "calibration", "exact agreement"} <= {lab for lab, g in panel0 if g != "marker"}
    assert not [lab for lab, sc, _ in entries if sc == "figure"]
    assert fctx.panels[0].ax.get_ylabel() in ("observed escape time $\\tau_\\theta$", "observed escape time", "")


@pytest.mark.skipif(not (SADDLE / "data" / "interference_parity.parquet").exists(), reason="saddle data missing")
def test_saddle_figure2_parity_ticks():
    r = rendered(SADDLE, "figure2")
    ax = r.context.panels[1].ax
    assert list(ax.get_xticks()) == [700.0, 1000.0, 3000.0, 5000.0]
    labels = [ax.xaxis.get_major_formatter()(v, 0) for v in (700.0, 1000.0)]
    assert labels == ["$7\\!\\times\\!10^{2}$", "$10^{3}$"]
    assert ax.get_xlabel() == "predicted $\\tau_\\theta=C/\\Gamma$"
    assert any(e.label == "theory" and e.scope == "panel:1" for e, _ in r.context.legends)


@pytest.mark.skipif(not (FREYA / "data" / "photofission.parquet").exists(), reason="freya data missing")
def test_freya_photofission_equal_unshared():
    r = rendered(FREYA, "photofission")
    a, b = (pc.ax for pc in r.context.panels)
    assert a.get_xlim() == pytest.approx(a.get_ylim())
    assert b.get_xlim() == pytest.approx(b.get_ylim())
    assert a.get_ylim()[1] < 10 and b.get_ylim()[0] > 100
    assert a.get_xlabel() == "neutron-induced $\\bar\\nu$"
    assert b.get_ylabel() == "photofission mean post-neutron TKE (MeV)"


@pytest.mark.skipif(not (SADDLE / "data" / "depth_parity.parquet").exists(), reason="saddle data missing")
def test_saddle_figure1_ramp_colours():
    r = rendered(SADDLE, "figure1")
    pc = r.context.panels[1]
    th = r.context.theme
    colors = []
    for line in pc.ax.lines:
        c = line.get_color()
        if line.get_linestyle() in ("None", "none", "") and c not in colors:
            colors.append(c)
    assert "#a9dfbf" in colors and "#4a235a" in colors
    assert np.isclose(pc.ax.get_xlim()[0], 0.08799831773044677)


def test_reference_band_parsed():
    from figgleton.kinds.common import parse_reference
    r = parse_reference("identity solid #888888 lw 1.0 band 0.1")
    assert r["axis"] == "identity" and r["band"] == pytest.approx(0.1) and r["ls"] == "-" and r["lw"] == 1.0
    assert parse_reference("y = 1")["band"] is None


def test_xerrorbar_handle_is_horizontal():
    from figgleton.context import HandleSpec, LegendEntry
    from figgleton.layout.legend import handle_for
    from figgleton.style.theme import Mark
    h = handle_for(LegendEntry("k", "k", HandleSpec("xerrorbar", Mark(color="#0072B2", marker="s"))))
    assert h.has_xerr and not h.has_yerr


@pytest.mark.skipif(not (FREYA / "data" / "isomers_parity.parquet").exists(), reason="freya data missing")
def test_freya_slide_isomers_parity():
    r = rendered(FREYA, "slide_isomers", "slides")
    fctx = r.context
    ax = fctx.panels[0].ax
    assert ax.get_xlim() == pytest.approx((0.0, 1.0)) and ax.get_ylim() == pytest.approx((0.0, 1.0))
    assert ax.get_box_aspect() == pytest.approx(1.0)
    texts = sorted(t.get_text() for t in ax.texts)
    assert texts == ["I-132", "Nb-99", "Pr-148"]
    assert any(len(c.get_paths()) for c in ax.collections if c.get_alpha() == pytest.approx(0.2))
    colors = {}
    for line in ax.lines:
        if line.get_marker() not in (None, "None", "none", "") and line.get_linestyle() in ("None", "none", ""):
            colors.setdefault(line.get_marker(), line.get_color())
    assert colors["o"].lower() == "#0072b2" and colors["s"].lower() == "#d55e00"
    assert colors["D"].lower() == "#009e73" and colors["^"].lower() == "#cc79a7" and colors["v"].lower() == "#56b4e9"
    entries = [e for e, _ in fctx.legends if e.group == "color"]
    assert [e.handle.form for e in entries] == ["xerrorbar"] * 5
    assert entries[0].label.startswith("$^{235}$U")
    assert not [e for e, _ in fctx.legends if e.group == "marker"]
