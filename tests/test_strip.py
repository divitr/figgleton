import numpy as np
import pandas as pd
import pytest
from matplotlib.text import Text

import figgleton as fig
from figgleton.kinds import load_all
from figgleton.render import close, render
from figgleton.spec.parser import parse
from figgleton.spec.resolve import resolve
from figgleton.style.theme import theme

HEAD = """style: 2026.1
series:
  v3.0 = ours "model v3.0"
  v2.0.2 = prior "model v2.0.2"
  * = measured
"""

STRIP = HEAD + """
fig moments [wide]:
  strip moments: system -> ratio
    rows: moment
    by: series
    sort: order
    tick: system_label rotate 35
    groups: group
    new: new "new to v3.0.0" in v3.0
    gap: group 0.7
    dodge: 0.2
    refbar: ref_rel "measured $\\pm1\\sigma$"
    offscale: "{ratio:.2f}"
    above: sources
    reference: y = 1
    ylim: D2 = 0.9..1.1; D3 = 0.8..1.4
    ylabel: D2 = "$D_2$"; D3 = "$D_3$"
    stack-label[slides]: "FREYA / measured"
    openstack
  share: x
  reveal: none, v2.0.2, v3.0

fig skew [wide]:
  rows skew: label -> value
    by: series
    sort: order
    reference: x = 0

fig bell [col]:
  dumbbell bell: label -> value
    by: series
    sort: order
    span: x -0.5..0.5
    reference: x = 0

fig grid [wide]:
  heatmap grid: energy, label -> logr
    sort: row
    text: cell
    text-color: dark = white
    cmap: PuOr_r
    vlim: -0.35..0.35
"""


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    root = tmp_path_factory.mktemp("strip")
    rows = []
    systems = [("a", "thermal", False, 0), ("b", "thermal", False, 1), ("c", "spont", False, 2), ("d", "spont", True, 3)]
    for sid, group, new, order in systems:
        for moment in ("D2", "D3"):
            for series, ratio in (("v3.0", 1.01), ("v2.0.2", 0.97)):
                if new and series == "v2.0.2":
                    continue
                r = 1.5 if (sid == "c" and moment == "D2" and series == "v3.0") else ratio
                rows.append({"system": sid, "system_label": f"sys {sid}", "group": group, "new": new, "order": order,
                             "moment": moment, "series": series, "ratio": r, "ref_rel": 0.2 if sid == "b" else 0.01,
                             "sources": f"{order + 1}"})
    fig.save("moments", pd.DataFrame(rows), root=root, ratio=("", "FREYA / measured", ""), series=fig.series(),
             new=fig.flag("new"), system_label=fig.text(), sources=fig.text())
    skew = pd.DataFrame({"label": ["x", "x", "y", "y"], "order": [0, 0, 1, 1],
                         "series": ["measured", "v3.0", "measured", "v3.0"], "value": [0.1, 0.12, -0.1, -0.05],
                         "value_err": [0.02, np.nan, 0.03, np.nan]})
    fig.save("skew", skew, root=root, series=fig.series(), value_err=fig.err("value"))
    fig.save("bell", skew.drop(columns="value_err").replace("measured", "v2.0.2"), root=root, series=fig.series())
    grid = pd.DataFrame({"energy": ["th", "1", "th", "1"], "label": ["p", "p", "q", "q"], "row": [0, 0, 1, 1],
                         "logr": [0.3, -0.1, np.nan, 0.05], "cell": ["1.35", "0.90", "", "1.05"],
                         "dark": [True, False, False, False]})
    fig.save("grid", grid, root=root, dark=fig.flag("dark"))
    return root


def rendered(project, fid, medium="paper"):
    load_all()
    spec, _ = parse(STRIP, "t.figs")
    f = next(x for x in spec.figures if x.id == fid)
    plans, diags = resolve(spec, f, medium, project)
    assert not [d for d in diags if d.level == "error"], diags
    plan = plans[0]
    th = theme("2026.1", None, medium, False, spec.series)
    return plan, render(plan, th)


def texts(r):
    out = []
    for ax in r.figure.axes:
        out += [t.get_text() for t in ax.findobj(Text)]
    return out


def test_strip_categories_dodge_and_groups(project):
    plan, r = rendered(project, "moments")
    try:
        assert not [d for d in r.diagnostics if d.level == "error"], r.diagnostics
        assert len(plan.panels) == 2
        top = r.context.panels[0]
        labels = [t.get_text() for t in r.context.panels[1].ax.get_xticklabels()]
        assert labels == ["sys a", "sys b", "sys c", "sys d"]
        ticks = list(top.ax.get_xticks())
        assert ticks[2] - ticks[1] == pytest.approx(1.7)
        bands = [h.text for h in top.headers]
        assert "thermal" in bands and "spont" in bands and "new to v3.0.0" in bands
        assert not r.context.panels[1].headers
        tri = [ln for ln in top.ax.get_lines() if ln.get_marker() == "^" and len(ln.get_xdata()) == 1]
        sq = [ln for ln in top.ax.get_lines() if ln.get_marker() == "s"]
        assert sq and tri
        assert min(float(ln.get_xdata()[0]) for ln in sq) == pytest.approx(0.2)
        assert "1.50" in texts(r)
        assert "1" in [t.get_text() for t in top.ax.texts]
        keys = {e.key for e, _ in r.context.legends}
        assert {"v3.0", "v2.0.2", "refbar"} <= keys
        assert top.ax.get_ylim() == pytest.approx((0.9, 1.1))
        assert r.context.panels[1].ax.get_ylim() == pytest.approx((0.8, 1.4))
    finally:
        close(r)


def test_strip_reveal_layers(project):
    plan, r = rendered(project, "moments", "slides")
    try:
        assert len(r.steps) == 3
        assert "v3.0" in r.context.layers and "v2.0.2" in r.context.layers
        new = [a for a in r.context.layers["v3.0"] if isinstance(a, Text) and a.get_text() == "new to v3.0.0"]
        assert new
        assert any(t == "FREYA / measured" for t in texts(r))
    finally:
        close(r)


def test_rows_orientation_and_dumbbell(project):
    _, r = rendered(project, "skew")
    try:
        ax = r.context.panels[0].ax
        assert [t.get_text() for t in ax.get_yticklabels()] == ["x", "y"]
        assert list(ax.get_yticks()) == [1.0, 0.0]
        assert ax.get_ylabel() == ""
    finally:
        close(r)
    _, r = rendered(project, "bell")
    try:
        ax = r.context.panels[0].ax
        assert list(ax.get_yticks()) == [0.0, 1.0]
        joins = [ln for ln in ax.get_lines() if len(ln.get_xdata()) == 2 and ln.get_marker() in ("None", "", None)]
        assert len(joins) >= 2
    finally:
        close(r)


def test_heatmap_cells(project):
    _, r = rendered(project, "grid")
    try:
        ax = r.context.panels[0].ax
        assert [t.get_text() for t in ax.get_xticklabels()] == ["th", "1"]
        assert [t.get_text() for t in ax.get_yticklabels()] == ["p", "q"]
        cells = {t.get_text(): t.get_color() for t in ax.texts}
        assert cells["1.35"] == "white"
        assert "0.90" in cells and "" not in cells
        img = ax.get_images()[0]
        assert np.ma.is_masked(img.get_array()[1, 0])
    finally:
        close(r)
