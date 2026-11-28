from pathlib import Path

import numpy as np
import pytest
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from matplotlib.text import Text

from figgleton.diagram import ink
from figgleton.diagram.glyphs import load
from figgleton.diagram.place import place_on
from figgleton.diagram.scene import Scene, stage

OUT = Path(__file__).parent / "_out"


def canvas(dpi, xlim=(0, 10), ylim=(0, 6), size=(4.0, 2.4)):
    figure = Figure(figsize=size, dpi=dpi)
    FigureCanvasAgg(figure)
    ax = figure.add_axes((0.1, 0.1, 0.8, 0.8))
    ax.set_xlim(*xlim)
    ax.set_ylim(*ylim)
    return figure, ax


PRIMS = {
    "arrowhead": lambda ax: ink.arrowhead(ax, (5, 3), 30.0, anchor="center"),
    "arrow": lambda ax: ink.arrow(ax, (1, 1), (6, 4)),
    "arrow_arc": lambda ax: ink.arrow(ax, (1, 1), (6, 1), rad=-0.4, both=True, ls=(0, (3, 2))),
    "fermion": lambda ax: ink.fermion(ax, (1, 3), (8, 3)),
    "photon": lambda ax: ink.photon(ax, (1, 2), (8, 4)),
    "photon_taper": lambda ax: ink.photon(ax, (1, 2), (8, 4), amp=1.4, wavelength=4.2, taper=0.3, head=(5.0, 1.8)),
    "doubleline": lambda ax: ink.doubleline(ax, (1, 3), (7, 3)),
    "blob_pt": lambda ax: ink.blob(ax, (5, 3), r_pt=7.0),
    "label": lambda ax: ink.label(ax, (5, 3), "lab", dx=4, dy=-3),
    "end_label": lambda ax: ink.end_label(ax, (5, 3), (1, 1), "$n$"),
    "separator": lambda ax: ink.separator(ax, (5, 3)),
    "curved": lambda ax: ink.curved_text(ax, np.column_stack([np.linspace(0, 10, 50), 3 + np.sin(np.linspace(0, 3, 50))]),
                                         "neutron threshold", offset=4.0),
    "halo": lambda ax: ink.halo_text(ax, (5, 3), "$r_\\sigma$"),
}


def extents_pt(figure, artists):
    figure.canvas.draw()
    r = figure.canvas.get_renderer()
    s = figure.dpi / 72.0
    out = []
    for a in artists:
        if isinstance(a, Text):
            out.append(np.r_[a.get_transform().transform(a.get_position()), 0, 0] / s)
        elif isinstance(a, ink.CurvedText):
            out.append(np.r_[[g.get_position() for g in a.glyphs]].ravel()[:4] / s)
        else:
            out.append(a.get_window_extent(r).extents / s)
    return np.array(out)


@pytest.mark.parametrize("name", sorted(PRIMS))
def test_dpi_invariant(name):
    got = []
    for dpi in (100, 300):
        figure, ax = canvas(dpi)
        got.append(extents_pt(figure, PRIMS[name](ax)))
    assert np.allclose(got[0], got[1], atol=0.15), (got[0], got[1])


@pytest.mark.parametrize("name", ["arrowhead", "blob_pt", "doubleline", "fermion"])
def test_ornament_size_independent_of_aspect(name):
    sizes = []
    for xlim in ((0, 10), (0, 100)):
        figure, ax = canvas(100, xlim=xlim)
        e = extents_pt(figure, PRIMS[name](ax)[-1:])[0]
        sizes.append([e[2] - e[0], e[3] - e[1]])
    if name == "photon_taper":
        assert np.isclose(sizes[0][0], sizes[1][0], atol=0.05) and np.isclose(sizes[0][1], sizes[1][1], atol=0.05)
    else:
        assert np.allclose(sorted(sizes[0]), sorted(sizes[1]), atol=0.05)


def test_arrowhead_geometry_in_points():
    figure, ax = canvas(200)
    h = ink.arrowhead(ax, (5, 3), 0.0, head=(4.0, 2.0), lw=0)[0]
    figure.canvas.draw()
    v = h.get_path().vertices / (figure.dpi / 72.0)
    assert np.isclose(v[0, 0] - v[1, 0], 4.0)
    assert np.isclose(v[1, 1] - v[2, 1], 4.0)


def test_photon_wave_count_from_length():
    figure, ax = canvas(100)
    a = ink.photon(ax, (0, 3), (10, 3), wavelength=4.0)[0]
    figure.canvas.draw()
    s = figure.dpi / 72.0
    v = a.get_path().vertices / s
    length = v[-1, 0] - v[0, 0]
    y = v[:, 1] - v[0, 1]
    peaks = np.sum((y[1:-1] > y[:-2]) & (y[1:-1] >= y[2:]) & (y[1:-1] > 0.5))
    assert peaks == round(length / 4.0)


def test_curved_text_glyph_count():
    figure, ax = canvas(100)
    ct = ink.curved_text(ax, [(0, 1), (10, 5)], "neutron threshold")[0]
    assert len(ct.glyphs) == 16
    ct2 = ink.curved_text(ax, [(0, 1), (10, 5)], r"statistical $\gamma$ rays")[0]
    assert [g.get_text() for g in ct2.glyphs][-5] == r"$\gamma$"
    assert len(ct2.glyphs) == 16
    figure.canvas.draw()
    angles = {round(g.get_rotation(), 3) for g in ct.glyphs}
    assert len(angles) == 1


def test_curved_text_offset_dpi_invariant():
    pos = []
    for dpi in (100, 300):
        figure, ax = canvas(dpi)
        ct = ink.curved_text(ax, [(0, 3), (10, 3)], "abc", offset=6.0)[0]
        figure.canvas.draw()
        line_y = ax.transData.transform((0, 3))[1]
        pos.append((ct.glyphs[1].get_position()[1] - line_y) / (dpi / 72.0))
    assert np.allclose(pos, 6.0)


def test_place_aspect_and_width_after_adjust():
    load()
    figure, ax = canvas(150, size=(4.0, 3.0))
    placed = place_on(ax, "dinuclear", (0.5, 0.5), 60.0, coords="axes", shape="S1", flip=True)
    for adjust in ({}, {"left": 0.3, "right": 0.95, "bottom": 0.4, "top": 0.9}):
        if adjust:
            figure.subplots_adjust(**adjust)
            ax.set_position((0.3, 0.4, 0.65, 0.5))
        figure.canvas.draw()
        bb = placed.ax.get_window_extent()
        s = figure.dpi / 72.0
        assert np.isclose(bb.width / s, 60.0, atol=0.05)
        assert np.isclose(bb.height / bb.width, placed.extent.aspect, atol=1e-3)
        c = ax.transAxes.transform((0.5, 0.5))
        x0, y0, w, h = placed.offset_pt
        assert np.isclose(bb.x0, c[0] + x0 * s, atol=0.6)
    b = placed.bbox()
    assert b.x0 < 0.5 < b.x1


def test_place_heavy_anchor():
    load()
    figure, ax = canvas(100)
    placed = place_on(ax, "dinuclear", (5, 3), 50.0, anchor="heavy", shape="S1_134", centers=True)
    figure.canvas.draw()
    hx, hy = placed.extent.anchors["heavy"]
    p = placed.ax.transData.transform((hx, hy))
    q = ax.transData.transform((5, 3))
    assert np.allclose(p, q, atol=0.6)


def test_scene_unit_and_fit():
    sc = Scene.canvas(unit=40.0)
    a = sc.box((0, 0), 1.6, 1.0, name="Rb", life="2.7 s", face="delayed.tint", color="delayed")
    b = sc.blob((3, 0), 0.4, color="scission", face="scission.tint")
    ink.arrow(sc.ax, a.port("right"), b.port(180.0))
    sc.fit()
    assert np.isclose(sc.unit_now(), 40.0, rtol=1e-3)
    assert not sc.overflow()
    w, h = sc.size_pt()
    assert 4.2 * 40 < w < 4.2 * 40 + 20
    assert np.allclose(a.port("bottom-right", inset=0.06), (0.74, -0.5))
    assert np.allclose(b.toward((10, 0)), (3.4, 0))
    assert stage("deexcite").ink == "#1D6F63"
    assert stage("formation", active=False).ink == "#C4C4C4"


def test_fan():
    angles = ink.fan(3, 0.0, [0.0])
    assert len(angles) == 3
    assert all(abs(a) > 30 for a in angles)


def test_sheet():
    load()
    OUT.mkdir(exist_ok=True)
    sc = Scene.canvas(unit=42.9)
    ax = sc.ax
    hue = sc.stage("scission")
    y = 0.0
    ink.label(ax, (-0.2, y), "arrow", "muted", ha="right")
    ink.arrow(ax, (0, y), (1.2, y))
    ink.arrow(ax, (1.5, y - 0.15), (2.7, y - 0.15), rad=-0.5, both=True)
    ink.arrow(ax, (3.0, y), (4.2, y), ls=(0, (3, 2)), color="faint", lw=0.8)
    ink.arrowhead(ax, (4.6, y), 90.0, anchor="center")
    ink.separator(ax, (5.2, y))
    y = -0.6
    ink.label(ax, (-0.2, y), "fermion/photon", "muted", ha="right")
    ink.fermion(ax, (0, y), (1.2, y), hue.ink)
    ink.photon(ax, (1.5, y), (2.7, y), hue.ink)
    ink.photon(ax, (3.0, y), (4.2, y), "deexcitation", amp=1.4, wavelength=4.2, taper=0.3, head=(5.0, 1.8))
    ink.doubleline(ax, (4.5, y), (5.7, y), hue.ink)
    y = -1.4
    ink.label(ax, (-0.2, y), "blobs", "muted", ha="right")
    n1 = sc.blob((0.4, y), 0.0275 * 236 ** (1 / 3) * 1.0, color=hue.ink, face=hue.tint)
    ink.label(ax, n1.port(150.0), "${}^{236}$U$^*$", hue.ink, 8.0, dx=-6.0, ha="right", va="bottom")
    for a in ink.fan(4, 0.0, [0.0, 60.0]):
        u = ink.heading(a)
        ink.photon(ax, n1.port(a, gap=0.015), n1.port(a, gap=0.015 + 0.3), "deexcitation")
    ink.fermion(ax, n1.port(60.0), n1.port(60.0, gap=0.4), "deexcitation")
    ink.end_label(ax, n1.port(60.0, gap=0.4), (np.cos(np.pi / 3), np.sin(np.pi / 3)), "$n$", "deexcitation")
    ink.blob(ax, (1.6, y), r_pt=4.0, color="formation", face="formation.tint")
    ink.dot(ax, (2.0, y), 3.2, "delayed")
    ink.halo_text(ax, (2.6, y), r"$r_\sigma(z)$", "ours", 9.0)
    ink.line(ax, [(3.0, y - 0.3), (4.4, y + 0.3)], "ink", 2.0)
    ink.halo_text(ax, (3.7, y), "halo", "ink", 9.0, halo_pt=2.0)
    ink.stamp(ax, (4.7, y), "5.4 s", "delayed")
    y = -2.6
    ink.label(ax, (-0.2, y), "boxes", "muted", ha="right")
    sc.box((0.6, y), 1.2, 0.75, name=r"$^{94}$Rb", life="2.7 s", face="#EFECE3", color="delayed")
    sc.box((2.0, y), 1.2, 0.75, name=r"$^{94}$Sr", life="75 s", ghost=True)
    ink.split_box(ax, (3.4, y), 1.2, 1.0, [(r"$^{93{\rm m}}$Y", "0.82 s"), (r"$^{93}$Y", "10.2 h")], "delayed", "#EFECE3")
    y = -3.6
    ink.label(ax, (-0.2, y), "curved", "muted", ha="right")
    xs = np.linspace(0, 5.5, 200)
    curve = np.column_stack([xs, y - 0.3 + 0.03 * xs ** 2])
    ink.line(ax, curve, "#8A8A8A", 0.9)
    ink.curved_text(ax, curve, "neutron threshold", x=2.5, offset=4.0, color="#8A8A8A", size=6.5)
    ink.curved_text(ax, curve[::-1], r"yrast $\gamma$ line", x=5.0, align="right", offset=-5.0, color="#8A8A8A", size=7)
    y = -4.6
    ink.label(ax, (-0.2, y), "glyphs", "muted", ha="right")
    sc.include((0, y - 0.6), (6, y + 0.6))
    p = place_on(ax, "dinuclear", (0.6, y), 55.0, shape="S1", color="S1", flip=True)
    p.label("bottom", "S1", "S1.edge")
    place_on(ax, "dinuclear", (1.9, y), 55.0, shape="S1", hot=True, heat_arrow=True, flip=True)
    place_on(ax, "dinuclear", (3.2, y), 55.0, shape="S1", spins="wriggling", flip=True)
    p = place_on(ax, "dinuclear", (5.1, y), 45.0, shape="S1_134", centers=True, color="S1", flip=True, anchor="heavy")
    p.label("left", "S1", "S1.edge")
    p.label("right", r"$D = 16.4$ fm", "#4A4A4A", 7)
    y = -5.9
    sc.include((0, y - 0.6), (6, y + 0.6))
    place_on(ax, "potential", (1.0, y), 80.0)
    place_on(ax, "particle", (2.6, y), 22.0, velocity=(1.2, 0.6))
    place_on(ax, "nucleus", (3.8, y), 30.0, A=236, label="${}^{236}$U", color="formation")
    place_on(ax, "dinuclear", (5.2, y), 55.0, shape="SL", color="SL", edge="SL.edge", flip=True)
    sc.fit()
    sc.figure.savefig(OUT / "ink.png", dpi=250, facecolor="white")
    assert (OUT / "ink.png").exists()


def test_dark_tone_maps_light_tints_and_keeps_theme_colors():
    from matplotlib.colors import to_rgb
    from figgleton.style.theme import theme
    dark = theme(medium="web", dark=True)
    light = theme(medium="web")
    assert ink.tone(light, "#F3F3F3") == "#F3F3F3"
    assert sum(to_rgb(ink.tone(dark, "#F3F3F3"))) < 1.0
    assert sum(to_rgb(ink.tone(dark, "#222222"))) > 2.0
    ink_c, tint = dark.stage("scission")
    assert ink.tone(dark, ink_c) == ink_c and ink.tone(dark, tint) == tint
    assert stage("scission", dark) == stage("scission", dark).__class__(*dark.stage("scission"))
