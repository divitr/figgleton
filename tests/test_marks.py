from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
import pytest
from matplotlib.container import ErrorbarContainer

from figgleton import marks
from figgleton.style.theme import theme

OUT = Path(__file__).parent / "_out"


class Decl:
    def __init__(self, key, role, label):
        self.key, self.role, self.label = key, role, label


SERIES = [Decl("v3", "ours", "model v3.0"), Decl("v2", "prior", "model v2.0.2"), Decl("endf", "reference", "evaluation"),
          Decl("data", "measured", "Duke 2016"), Decl("data2", "second", "Kelly 2022"), Decl("x", "excluded", "not scored")]

MEDIA = {"paper": "article(margin=1.15in)", "slides": "beamer", "web": "web", "poster": "poster"}


def make(medium, dark=False, version="2026.1"):
    return theme(version, MEDIA[medium], medium, dark, SERIES)


class Recorder:
    def __init__(self):
        self.layers = {}

    def add(self, artists, layer=None):
        self.layers.setdefault(layer, []).append(artists)
        return artists


def strip_panel(ax, t, rec=None):
    lim = (0.94, 1.10)
    rng = np.random.default_rng(3)
    xs = np.arange(6.0)
    marks.refline(ax, 1.0, t.refline())
    marks.refbar(ax, xs, [0.005, 0.02, 0.004, 0.2, 0.012, 0.03], t.mark("measured", "refbar"), limits=lim)
    v3 = 1 + rng.normal(0, 0.02, 6)
    v3[2] = 1.21
    v2 = 1 + rng.normal(0, 0.03, 6)
    v2[4] = 0.81
    marks.offscale(ax, xs, v3, t.series("v3", "point"), limits=lim, offset=(6.0, 0.0), layer_ctx=(rec, "v3"))
    marks.offscale(ax, xs, v2, t.series("v2", "point"), limits=lim, offset=(-6.0, 0.0), layer_ctx=(rec, "v2"))
    ax.set_ylim(*lim)
    ax.set_xlim(-0.6, 5.6)
    ax.set_ylabel(r"$D_2$, FREYA / measured")


def curve_panel(ax, t):
    x = np.linspace(0.5, 20, 40)
    y3 = 2.6 + 0.01 * x + 0.03 * np.sin(x / 2)
    y2 = 2.6 + 0.012 * x + 0.05 * np.cos(x / 3)
    ours = t.series("v3", "band")
    marks.band(ax, x, y3 - 0.012, y3 + 0.012, ours)
    marks.line(ax, x, y3, ours)
    marks.line(ax, x, y2, t.series("v2", "line"))
    marks.line(ax, x, y3 - 0.04, t.series("endf", "line"))
    xe = np.linspace(1, 19, 14)
    marks.errorbar(ax, xe, 2.6 + 0.01 * xe + 0.03 * np.sin(xe / 2) + 0.01, 0.007, t.series("data", "errorbar"))
    marks.errorbar(ax, xe + 0.3, 2.6 + 0.01 * xe + 0.03 * np.sin(xe / 2) + 0.03, 0.006, t.series("data2", "errorbar"))
    marks.point(ax, [3, 9], [2.55, 2.58], t.series("x", "point"))
    marks.value(ax, [x[-1]], [y3[-1]], ["v3"], ours, side="right")
    ax.set_xlabel(r"incident neutron energy $E_n$ (MeV)")
    ax.set_ylabel(r"$\langle E\rangle$ (MeV)")


def ramp_panel(ax, t):
    x = np.linspace(0, 1, 50)
    for i in range(6):
        marks.line(ax, x, x ** (0.5 + 0.4 * i), t.mark(t.ramp(i, 6), "line"))
    for i, c in enumerate(("formation", "scission", "deexcitation", "delayed")):
        stroke, fill = t.stage(c)
        ax.add_patch(plt.Rectangle((0.05 + 0.23 * i, -0.35), 0.2, 0.2, facecolor=fill, edgecolor=stroke, lw=1.2,
                                   clip_on=False))
    for i, m in enumerate(("S1", "S2", "SL")):
        ax.plot([0.1 + 0.3 * i], [-0.5], "o", ms=8, color=t.mode(m), clip_on=False)
    w = marks.whisker(ax, [0.2, 0.5, 0.8], [0.8, 0.6, 0.9], 0.08, t.series("v3", "whisker"))
    assert isinstance(w, ErrorbarContainer)
    ax.set_ylim(-0.6, 1.05)


def handles_for(t):
    return [marks.handle("point", t.series("v3", "point")), marks.handle("point", t.series("v2", "point")),
            marks.handle("errorbar", t.mark("measured", "refbar"), r"measured $\pm1\sigma$"),
            marks.handle("band", t.series("v3", "band")), marks.handle("line", t.series("v2", "line")),
            marks.handle("line", t.series("endf", "line")), marks.handle("errorbar", t.series("data2", "errorbar")),
            marks.handle("whisker", t.series("v3", "whisker"), "spread"), marks.handle("point", t.series("x", "point"))]


def sheet(t, path):
    size = (6.4, 3.6) if t.medium == "slides" else (t.width(), 4.4)
    with mpl.rc_context(t.rc()):
        f = plt.figure(figsize=size)
        axes = f.subplots(1, 3, gridspec_kw={"left": 0.08, "right": 0.98, "bottom": 0.14, "top": 0.8, "wspace": 0.35})
        rec = Recorder()
        strip_panel(axes[0], t, rec)
        curve_panel(axes[1], t)
        ramp_panel(axes[2], t)
        hs = handles_for(t)
        f.legend(loc="lower left", bbox_to_anchor=(0.08, 0.83), ncol=5, fontsize=t.size("legend"),
                 **marks.legend_kwargs(hs))
        axes[1].legend(handles=hs[5:7], loc="upper left", fontsize=t.size("key"), handlelength=1.3, handletextpad=0.1)
        path.parent.mkdir(parents=True, exist_ok=True)
        f.savefig(path, dpi=150)
        plt.close(f)
    assert set(rec.layers) == {"v3", "v2"}
    return path


@pytest.mark.parametrize("medium,dark", [("paper", False), ("slides", False), ("web", False), ("web", True),
                                         ("poster", False)])
def test_sheet_draws(medium, dark):
    t = make(medium, dark)
    p = sheet(t, OUT / f"marks_{medium}{'_dark' if dark else ''}.png")
    assert p.exists() and p.stat().st_size > 1000


def test_offscale_places_edge_arrow_and_text():
    t = make("paper")
    with mpl.rc_context(t.rc()):
        f, ax = plt.subplots()
        arts = marks.offscale(ax, [0, 1, 2], [1.0, 1.5, 0.2], t.series("v3", "point"), limits=(0.9, 1.1))
        texts = [a for a in arts if hasattr(a, "get_text")]
        assert [x.get_text() for x in texts] == ["1.50", "0.20"]
        lines = [a for a in arts if not hasattr(a, "get_text")]
        assert [ln.get_marker() for ln in lines] == ["^", "^", "v"]
        plt.close(f)


def test_refbar_inside_is_capped_errorbar_and_outside_has_arrows():
    t = make("paper")
    with mpl.rc_context(t.rc()):
        f, ax = plt.subplots()
        inside = marks.refbar(ax, [0], [0.01], t.mark("measured", "refbar"), limits=(0.9, 1.1))
        assert isinstance(inside[0], ErrorbarContainer) and len(inside[0][1]) == 2
        out = marks.refbar(ax, [1], [0.5], t.mark("measured", "refbar"), limits=(0.9, 1.1))
        assert sorted(a.get_marker() for a in out if a.get_marker() not in ("None", "o")) == ["^", "v"]
        half = marks.refbar(ax, [2], [0.15], t.mark("measured", "refbar"), limits=(0.9, 1.2))
        assert sorted(a.get_marker() for a in half if a.get_marker() not in ("None", "o")) == ["_", "v"]
        plt.close(f)


def test_errorbar_handle_has_caps_and_whisker_none():
    t = make("paper")
    h = marks.handle("errorbar", t.mark("measured", "errorbar"), "m")
    assert len(h[1]) == 2 and h.has_yerr
    w = marks.handle("whisker", t.series("v3", "whisker"), "w")
    assert len(w[1]) == 0
    with mpl.rc_context(t.rc()):
        f, ax = plt.subplots()
        lg = ax.legend(**marks.legend_kwargs([h, w, marks.handle("band", t.series("v3", "band"))]))
        f.canvas.draw()
        assert len(lg.get_texts()) == 3
        plt.close(f)


def test_jitter_deterministic():
    a = marks.jitter(10, 0.3, "k")
    assert np.allclose(a, marks.jitter(10, 0.3, "k"))
    assert np.all(np.abs(a) <= 0.15) and len(set(np.round(a, 6))) == 10
    assert marks.dodge(0, 2, 0.2) == pytest.approx(-0.1)


def test_layer_tagging_tuple_and_context():
    t = make("paper")
    rec = Recorder()
    f, ax = plt.subplots()
    marks.line(ax, [0, 1], [0, 1], t.series("v3", "line"), layer_ctx=(rec, "v3"))
    marks.point(ax, [0, 1], [0, 1], t.series("v3", "point"), layer_ctx=rec)
    assert "v3" in rec.layers and None in rec.layers
    plt.close(f)


def test_identity_and_log_identity():
    t = make("paper")
    f, ax = plt.subplots()
    marks.identity(ax, t.refline())
    ax.set_xscale("log")
    ax.set_yscale("log")
    marks.refline(ax, "identity")
    f.canvas.draw()
    plt.close(f)


@pytest.mark.parametrize("medium", ["paper", "slides"])
def test_sheet_draws_2026_2(medium):
    t = make(medium, False, "2026.2")
    p = sheet(t, OUT / f"marks_{medium}_2026_2.png")
    assert p.exists() and p.stat().st_size > 1000


def test_2026_2_marks_grow_with_handles():
    old, new = make("slides"), make("slides", version="2026.2")
    for key, form in (("data", "errorbar"), ("v3", "point"), ("v3", "line"), ("x", "point"), ("v3", "whisker")):
        a, b = old.series(key, form), new.series(key, form)
        assert b.ms >= a.ms and b.lw >= a.lw and b.elw >= a.elw
    h = marks.handle("errorbar", new.series("data", "errorbar"))
    assert h is not None
