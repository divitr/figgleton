from pathlib import Path

import numpy as np
import pytest
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from figgleton.diagram import chain, ink
from figgleton.diagram.glyphs import draw
from figgleton.diagram.place import parse_field, place_on
from figgleton.diagram.scene import Scene
from figgleton.spec.parser import parse

ROOT = Path(__file__).resolve().parents[1]
FREYA = ROOT / "parity" / "freya"
RBDSM = ROOT / "parity" / "rbdsm"
OUT = ROOT / "tests" / "_out" / "diagrams"

CHAIN = '''
fig c:
  chain:
    color: delayed
    node rb = Rb94 "2.7 s" at 0,0 above "fission product"
    node sr94 = Sr94 "75 s" at 0,1 ghost
    node sr93 = Sr93 "7.4 min" at 1,1
    node y = Y93m "0.82 s" | Y93 "10.2 h" at 1,2
    node zr = Zr93 "1.5 Myr" at 1,3
    rb -> sr94 "89.5%" ghost
    rb -> sr93 beta-n "10.5%" emit n "$t$ = 5.4 s"
    sr93 -> y emit gamma 2 "$t$ = 110 s"
    y.0 ~> y.1 side right emit gamma 2 "$t$ = 113 s"
    y -> zr emit gamma "$t$ = 25 h"
'''


def statements(text):
    spec, diags = parse(text)
    assert not [d for d in diags if d.level == "error"]
    return spec.figures[0].panels[0].statements


def render(project_dir, figure_id, medium="paper"):
    from figgleton.build.project import open_project
    from figgleton.kinds import load_all
    from figgleton.render import render as do_render
    from figgleton.spec.resolve import resolve
    from figgleton.style.theme import theme
    load_all()
    project = open_project(project_dir)
    if not project.data.exists() or not any(project.data.glob("*.parquet")):
        pytest.skip("parity data not generated")
    spec = project.spec.figure(figure_id)
    with project.using():
        plans, diags = resolve(project.spec, spec, medium, project.data)
        assert not [d for d in diags if d.level == "error"], diags
        th = theme(version=project.style, venue_spec=project.venue(medium), medium=medium, dark=False,
                   series=project.spec.series)
        return plans[0], do_render(plans[0], th)


def errors(r):
    return [d for d in r.diagnostics if d.level == "error" or "geometry:" in d.message or "glyph" in d.message]


def test_nuclide_label():
    assert chain.nuclide_label("Y93m") == r"$^{93{\rm m}}$Y"
    assert chain.nuclide_label("Rb94") == r"$^{94}$Rb"


def test_chain_parse_and_arrange():
    c = chain.parse(statements(CHAIN))
    assert list(c.nodes) == ["rb", "sr94", "sr93", "y", "zr"]
    assert c.nodes["sr94"].ghost and c.nodes["rb"].above == "fission product"
    assert [p.life for p in c.nodes["y"].parts] == ["0.82 s", "10.2 h"]
    e = c.edges[1]
    assert e.beta_n and e.branch == "10.5%" and e.emits[0].particle == "n"
    assert c.edges[2].emits[0].count == 2 and c.edges[3].curved and c.edges[3].side == "right"
    chain.arrange(c)
    ys = [round(c.nodes[k].y, 3) for k in ("rb", "sr93", "y", "zr")]
    assert ys == [0.0, -1.8, -3.75, -5.7]
    assert c.nodes["sr93"].x == pytest.approx(2.7) and c.nodes["y"].h == pytest.approx(1.3)
    assert c.nodes["y"].part_y(0) > c.nodes["y"].y > c.nodes["y"].part_y(1)


def test_chain_draws_on_canvas():
    sc = Scene.canvas(unit=chain.UNIT)
    c = chain.parse(statements(CHAIN))
    chain.arrange(c)
    painter = chain.draw_chain(sc.ax, c, "#7A6418", "#EFECE3")
    assert len(painter.artists) > 30
    for n in c.nodes.values():
        sc.include((n.x - n.w / 2, n.y - n.h / 2), (n.x + n.w / 2, n.y + n.h / 2))
    sc.fit()
    w, h = sc.figure.get_size_inches()
    assert 2.0 < w < 2.6 and 2.2 < h < 2.8


def test_dl_chain_natural_size():
    plan, r = render(FREYA, "dl_chain")
    assert not errors(r)
    w, h = r.figure.get_size_inches()
    assert w == pytest.approx(2.3, abs=0.15) and h == pytest.approx(2.5, abs=0.15)
    OUT.mkdir(parents=True, exist_ok=True)
    r.figure.savefig(OUT / "dl_chain.png", dpi=120)


def test_event_strip_reveal_meta_icons():
    from figgleton.kinds.base import lookup
    plan, r = render(FREYA, "event_strip", "slides")
    assert not errors(r)
    assert [sorted(s) for s in r.steps][-1] == sorted(["formation", "scission", "deexcite", "delayed"])
    assert len(r.steps) == 4 and all(len(r.context.layers[s]) > 3 for s in ("formation", "delayed"))
    cells = r.context.meta["panels"]
    assert [c["stage"] for c in cells] == ["formation", "scission", "deexcite", "delayed"]
    assert all(0 <= c["x0"] < c["x1"] <= 1 for c in cells)
    assert all(a["x1"] < b["x0"] for a, b in zip(cells, cells[1:]))
    w, h = r.figure.get_size_inches()
    assert w == pytest.approx(5.85, abs=0.2) and h < 1.3
    kind, _ = lookup("flow")
    extras = kind.extras(plan)
    assert [n for n, _ in extras] == ["icon_1_formation", "icon_2_scission", "icon_3_deexcite", "icon_4_delayed"]
    icon = extras[2][1](r.context)
    assert icon.patch.get_alpha() == 0.0 and not any(t.get_text() for t in icon.axes[0].texts)
    OUT.mkdir(parents=True, exist_ok=True)
    icon.savefig(OUT / "icon_3.png", dpi=120, transparent=True)


def test_de_ej_geometry():
    plan, r = render(FREYA, "de_ej")
    assert not errors(r), [d.message for d in r.diagnostics]
    ax = r.context.panels[0].ax
    assert r.figure.get_size_inches() == pytest.approx((2.42, 2.29), abs=0.01)
    assert ax.get_xlim() == (0.0, 20.0) and not ax.get_xticks().size
    texts = [t.get_text() for t in ax.texts]
    assert "forbidden" in texts and "after scission" in texts
    assert any(isinstance(a, ink.CurvedText) for a in ax.artists)


def test_geometry_expressions():
    from types import SimpleNamespace
    from figgleton.diagram.geometry import Curve, Geometry, Style
    figure = Figure()
    FigureCanvasAgg(figure)
    ax = figure.add_subplot()
    plan = SimpleNamespace(options={"xlim": (0.0, 20.0), "ylim": (0.0, 26.0)}, keys={}, data={}, spec=None)
    ctx = SimpleNamespace(ax=ax, plan=plan, theme=None, option=lambda k, d=None: plan.options.get(k, d))
    geo = Geometry(ctx)
    geo.curves["yrast"] = Curve("yrast", "0.035*x*(x+1)", None, Style(), geo)
    geo.curves["thr"] = Curve("thr", "yrast + 6.0", None, Style(), geo)
    assert geo.curves["thr"](10.0) == pytest.approx(0.035 * 110 + 6.0)
    assert geo.point(("13", "yrast+0.15")) == pytest.approx([13.0, 0.035 * 13 * 14 + 0.15])
    assert np.allclose(geo.curves["thr"](np.array([0.0, 1.0])), [6.0, 6.07])


def test_hero_geometry():
    plan, r = render(RBDSM, "hero_diagram")
    assert not errors(r), [d.message for d in r.diagnostics]
    ax = r.context.panels[0].ax
    assert not ax.axison
    texts = [t for t in ax.texts if t.get_text() == r"$T_z M$"]
    assert texts and texts[0].get_color() != "tangent_guide"


def test_coverage_stylesheet_kind():
    plan, r = render(FREYA, "coverage")
    assert not errors(r), [d.message for d in r.diagnostics]
    assert len(r.context.panels) == 2
    labels = [t.get_text() for t in r.context.panels[0].ax.texts]
    assert "242m" in labels and "232" in labels
    keys = {e.key for e, _ in r.context.legends}
    assert {"v2.0.2", "v3.0"} <= keys


def test_custom_resolve_dotted_and_file():
    from types import SimpleNamespace
    from figgleton.diagram.custom import resolve
    ctx = SimpleNamespace(plan=SimpleNamespace(spec=SimpleNamespace(span=SimpleNamespace(
        file=str(FREYA / "figs" / "project.figs")))))
    assert resolve(ctx, "style.py:nuclide_chart").__name__ == "nuclide_chart"
    assert resolve(ctx, "numpy:sqrt") is np.sqrt
    assert resolve(ctx, "numpy.sqrt") is np.sqrt


def test_glyph_field_syntax():
    g = parse_field('g_SL at 0.2, 0.78 width 0.45in label "SL" leader 118, 0.5')
    assert g.name == "g_SL" and g.at == (0.2, 0.78) and g.width == pytest.approx(32.4)
    assert g.labels == {"below": "SL"} and g.leader == (118.0, 0.5)
    g = parse_field('g_S1D at 0.62, 0.81 scale 0.17in anchor heavy label left "S1" right "$D = 16.0$ fm"')
    assert g.scale == pytest.approx(12.24) and g.anchor == "heavy"
    assert g.labels == {"left": "S1", "right": "$D = 16.0$ fm"}
    g = parse_field('g_bending at 0.75, 1.35 width 0.6in label above "spins opposite" below "bending"')
    assert g.labels == {"above": "spins opposite", "below": "bending"}


def test_scission_glyph_fields():
    plan, r = render(FREYA, "sc_tke")
    assert not [d for d in r.diagnostics if "glyph" in d.message]
    ax = r.context.panels[0].ax
    assert len(ax.child_axes) == 2
    texts = [t.get_text() for t in ax.texts]
    assert "$D = 16.0$ fm" in texts and "S1" in texts


def test_potential_harmonic_default():
    figure = Figure()
    FigureCanvasAgg(figure)
    ax = figure.add_subplot()
    ext = draw("potential", ax, None, 100.0)
    px, py = ext.anchors["particle"]
    assert ext.x0 < px < 0 < ext.x1 and ext.y0 < py < ext.y1
    assert len(ax.patches) >= 6
    ext2 = draw("potential", ax, None, 100.0, shape="double")
    assert ext2.width > 3.0


def test_place_scale_sets_width():
    figure = Figure(figsize=(3, 3))
    FigureCanvasAgg(figure)
    ax = figure.add_subplot()
    p = place_on(ax, "dinuclear", (0.5, 0.5), 10.0, "axes", shape="S1", scale_pt=12.0)
    assert p.width_pt == pytest.approx(p.extent.width * 12.0)
    assert not p.ax.get_xticks().size


def test_glyph_field_extra_params():
    g = parse_field('potential at 0.8, 0.2 width 0.8in shape=tilted family=[0, 0.5, "a"] current=0.4 '
                    'kick = 2 x=-1.5 label "hi"')
    assert g.width == pytest.approx(57.6) and g.labels == {"below": "hi"}
    assert g.params == {"shape": "tilted", "family": [0, 0.5, "a"], "current": 0.4, "kick": 2, "x": -1.5}


def test_geometry_places_glyphs(tmp_path):
    import pandas as pd
    import figgleton as figg
    root = tmp_path / "figs"
    root.mkdir()
    figg.save("dummy", pd.DataFrame({"x": [0.0, 1.0]}), root=root / "data")
    (root / "project.figs").write_text(
        "fig g:\n  geometry:\n    xlim: -1..1\n    ylim: 0..1\n    curve u = 0.5*x**2 over -1..1 muted\n"
        "    glyph: potential at 0.8, 0.5 width 0.6in shape=tilted\n")
    plan, r = render(tmp_path, "g")
    assert not errors(r), [d.message for d in r.diagnostics]
    ax = r.context.panels[0].ax
    assert len(ax.child_axes) == 1
