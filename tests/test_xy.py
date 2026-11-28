import numpy as np
import pandas as pd
import pytest
from matplotlib.collections import PolyCollection
from matplotlib.text import Text

import figgleton as fig
from figgleton.kinds import load_all, lookup
from figgleton.render import close, render
from figgleton.spec.parser import parse
from figgleton.spec.resolve import resolve
from figgleton.style.theme import theme

SPEC = """style: 2026.1
series:
  v3.0 = ours "model v3.0"
  v2.0.2 = prior "model v2.0.2"
  eval = reference "evaluation"
  "$r=*$" = ramp
  * = measured

fig width [wide]:
  xy width_model: nubar -> value
    data: width_model, width_measured
    rows: moment
    cols: system
    by: series
    open: not_scored "not scored"
    second: hollow
    top-axis[D2]: marks nubar "{energy_text}"
    top-title: left "$E_n$ (MeV)"
    header: system_label
    ylabel: D2 = "$D_2$"; D3 = "$D_3$"
  share: both
  reveal: none, v2.0.2, v3.0

fig keyed [wide]:
  xy width_model: nubar -> value
    data: width_model, width_measured
    cols: system
    where: moment == "D2"
    by: series
    key: upper left
    labels: v3.0 = "model"

fig emission [wide]:
  xy curves: t -> frac
    data: curves, curves_measured
    cols: system
    by: series
    draw: curves_measured = points
    logx
    xticks: 0.1, 1, 10
    xfmt: %g
    letter: merge "{energy_text}" from notes
    note: lower right "{note}" from notes
    header: "{title}" from notes

fig sweep [wide]:
  sweep depth: eps -> tau
    data: depth, depth_theory
    by: depth
    y[depth_theory]: predicted
    draw: depth_theory = line; depth = points
    spread: whisker
    hollow: calibration "calibration"
    loglog

fig split [col]:
  xy split_model: energy -> nu
    by: series
    draw: line
    group: group
    label: end group
    band: between "a" "b"

fig stack [col]:
  stacked modes: A -> y
    by: mode
    order: SL, S1
    color!: SL = mode.SL; S1 = mode.S1
"""


@pytest.fixture(scope="module")
def project(tmp_path_factory):
    root = tmp_path_factory.mktemp("xy")
    rows, meas, marks = [], [], []
    for c, sid in enumerate(("u235", "u238")):
        for moment in ("D2", "D3"):
            for series, off in (("v3.0", 0.0), ("v2.0.2", 0.02)):
                for nb in np.linspace(2.5, 4.5, 6):
                    rows.append({"system": sid, "system_label": f"sys {sid}", "moment": moment, "series": series,
                                 "nubar": nb, "value": 0.6 + 0.05 * nb + off})
            for k, nb in enumerate(np.linspace(2.6, 4.4, 5)):
                meas.append({"system": sid, "system_label": f"sys {sid}", "moment": moment, "series": "lab a",
                             "nubar": nb, "value": 0.6 + 0.05 * nb, "value_err": 0.005, "not_scored": k == 4,
                             "hollow": False})
                meas.append({"system": sid, "system_label": f"sys {sid}", "moment": moment, "series": "Second",
                             "nubar": nb + 0.05, "value": 0.61 + 0.05 * nb, "value_err": 0.005, "not_scored": False,
                             "hollow": True})
        for e, nb in ((0.0, 2.5), (5.0, 3.2), (10.0, 4.0)):
            marks.append({"system": sid, "series": "v3.0", "nubar": nb,
                          "energy_text": "thermal" if e == 0 else f"{e:g}"})
    fig.save("width_model", pd.DataFrame(rows), root=root, series=fig.series(), system_label=fig.text())
    fig.save("width_measured", pd.DataFrame(meas), root=root, series=fig.series(), value_err=fig.err("value"),
             not_scored=fig.flag("not scored"), hollow=fig.flag(), system_label=fig.text())
    fig.save("marks", pd.DataFrame(marks), root=root, series=fig.series(), energy_text=fig.text())

    t = np.geomspace(0.1, 100, 40)
    curves, cm, notes = [], [], []
    for sid in ("u235", "pu239"):
        for series, tau in (("v3.0", 3.0), ("eval", 2.5)):
            curves += [{"system": sid, "series": series, "t": ti, "frac": 1 - np.exp(-ti / tau)} for ti in t]
        cm += [{"system": sid, "series": "Piksaikin", "t": ti, "frac": 1 - np.exp(-ti / 2.8), "frac_err": 0.01}
               for ti in (0.2, 1, 5, 20)]
        notes.append({"system": sid, "energy_text": f"0.3{len(notes)} MeV", "note": "measured 9 s\nFREYA +1%",
                      "title": f"E = {sid}"})
    fig.save("curves", pd.DataFrame(curves), root=root, series=fig.series())
    fig.save("curves_measured", pd.DataFrame(cm), root=root, series=fig.series(), frac_err=fig.err("frac"))
    fig.save("notes", pd.DataFrame(notes), root=root, energy_text=fig.text(), note=fig.text(), title=fig.text())

    eps = np.array([0.008, 0.02, 0.06])
    depth, theory = [], []
    for r in (1, 2, 3):
        for i, e in enumerate(eps):
            tau = 10.0 ** r * (0.01 / e) ** r
            depth.append({"depth": f"$r={r}$", "eps": e, "tau": tau, "tau_lo": 0.1 * tau, "tau_hi": 0.2 * tau,
                          "calibration": i == 0})
        theory += [{"depth": f"$r={r}$", "eps": e, "predicted": 10.0 ** r * (0.01 / e) ** r}
                   for e in np.geomspace(0.008, 0.06, 20)]
    fig.save("depth", pd.DataFrame(depth), root=root, depth=fig.series(), tau_lo=fig.err("tau", "tau_lo", "tau_hi"),
             calibration=fig.flag("calibration"))
    fig.save("depth_theory", pd.DataFrame(theory), root=root, depth=fig.series())

    split = []
    for g, slope in (("light", 0.05), ("heavy", 0.1)):
        split += [{"series": "v3.0", "group": g, "energy": e, "nu": 1.0 + slope * e} for e in range(6)]
    split += [{"series": s, "group": "x", "energy": e, "nu": 1.0 + k + 0.1 * e} for k, s in enumerate("ab")
              for e in range(6)]
    fig.save("split_model", pd.DataFrame(split), root=root, series=fig.series())

    A = np.arange(80, 160, 1.0)
    modes = []
    base = np.zeros_like(A)
    for m, c in (("SL", 118.0), ("S1", 134.0)):
        y = np.exp(-0.5 * ((A - c) / 6.0) ** 2)
        modes += [{"mode": m, "A": a, "y": yi, "base": b, "top": b + yi} for a, yi, b in zip(A, y, base)]
        base = base + y
    fig.save("modes", pd.DataFrame(modes), root=root)
    return root


def rendered(project, fid, medium="paper"):
    load_all()
    spec, _ = parse(SPEC, "t.figs")
    f = next(x for x in spec.figures if x.id == fid)
    plans, diags = resolve(spec, f, medium, project)
    assert not [d for d in diags if d.level == "error"], diags
    th = theme("2026.1", None, medium, False, spec.series)
    out = []
    for plan in plans:
        out.append((plan, render(plan, th)))
    return out


def errors(r):
    return [d for d in r.diagnostics if d.level == "error"]


def texts(r):
    out = []
    for ax in r.figure.axes:
        out += [t.get_text() for t in ax.findobj(Text)]
    for leg in r.figure.legends:
        out += [t.get_text() for t in leg.get_texts()]
    return out


def headline(r):
    from figgleton.layout.legend import ranked
    return [e.label for e in ranked([e for e, _ in r.context.legends if e.scope == "figure"], r.context.theme.order)]


def test_aliases_registered():
    load_all()
    for name in ("overlay", "sweep", "series", "curve", "cumulative", "kde", "hist", "step", "stacked", "learning"):
        kind, _ = lookup(name)
        assert kind is not None and kind.name == "xy"


def test_width_grid_legend_flags_and_top_axis(project):
    [(plan, r)] = rendered(project, "width")
    try:
        assert not errors(r), r.diagnostics
        assert plan.grid == (2, 2)
        labels = headline(r)
        assert labels[:3] == ["model v3.0", "model v2.0.2", "lab a"]
        assert "not scored" in labels and labels.index("not scored") == len(labels) - 1
        tops = [pc.top for pc in r.context.panels]
        assert tops[0] is not None and tops[0].labels == ["thermal", "5", "10"]
        assert tops[0].title == "$E_n$ (MeV)" and tops[0].title_at == "left"
        assert tops[2] is None
        heads = [h.text for pc in r.context.panels for h in pc.headers]
        assert "sys u235" in heads and "sys u238" in heads
        assert r.context.panels[0].ax.get_ylabel() == "$D_2$"
        ax = r.context.panels[0].ax
        gray = [ln for ln in ax.lines if ln.get_marker() == "o" and ln.get_mfc() not in (ln.get_color(),)]
        assert gray, "open (not scored) rows drawn hollow"
        squares = [ln for ln in ax.lines if ln.get_marker() == "s"]
        assert squares and all(ln.get_color() == "#666666" for ln in squares)
        caps = [c for cont in ax.containers for c in cont[1]]
        assert caps and all(c.get_markeredgewidth() > 0 for c in caps)
    finally:
        close(r)


def test_reveal_layers_tag_series(project):
    [(plan, r)] = rendered(project, "width", "slides")
    try:
        assert not errors(r), r.diagnostics
        assert set(r.context.layers) >= {"v3.0", "v2.0.2"}
        assert len(plan.steps) == 3
    finally:
        close(r)


def test_panel_key_and_labels_override(project):
    [(plan, r)] = rendered(project, "keyed")
    try:
        assert not errors(r), r.diagnostics
        scopes = {e.label: e.scope for e, _ in r.context.legends}
        assert scopes["model"] == "figure"
        assert scopes["lab a"].startswith("panel:")
    finally:
        close(r)


def test_emission_log_ticks_notes_and_merged_letter(project):
    [(plan, r)] = rendered(project, "emission")
    try:
        assert not errors(r), r.diagnostics
        ax = r.context.panels[0].ax
        assert ax.get_xscale() == "log"
        assert list(ax.get_xticks()) == [0.1, 1.0, 10.0]
        assert len(ax.xaxis.get_minor_locator().tick_values(0.1, 10)) == 0
        notes = r.context.panels[0].notes
        merged = [n for n in notes if n.merge_letter]
        assert merged and merged[0].lines[0][0] == "0.30 MeV"
        plain = [n for n in notes if not n.merge_letter]
        assert [t for t, _ in plain[0].lines] == ["measured 9 s", "FREYA +1%"]
        assert r.context.panels[0].headers[0].text == "E = u235"
        pts = [ln for ln in ax.lines if ln.get_linestyle() == "None" and len(ln.get_xdata()) == 4]
        assert pts, "measured drawn as points"
        assert "Piksaikin" in headline(r)
    finally:
        close(r)


def test_sweep_ramp_whisker_hollow_and_dataset_y(project):
    [(plan, r)] = rendered(project, "sweep")
    try:
        assert not errors(r), r.diagnostics
        ax = r.context.panels[0].ax
        assert ax.get_xscale() == "log" and ax.get_yscale() == "log"
        lines = [ln for ln in ax.lines if len(ln.get_xdata()) == 20]
        assert len(lines) == 3
        colors = {ln.get_color() for ln in lines}
        assert len(colors) == 3
        hollow = [ln for ln in ax.lines if ln.get_marker() == "o" and ln.get_mfc() != ln.get_color()
                  and len(ln.get_xdata()) == 1]
        assert len(hollow) == 3
        caps = [c for cont in ax.containers for c in cont[1]]
        assert not caps, "computed spread is capless"
        entries = {e.label: e for e, _ in r.context.legends}
        assert entries["$r=1$"].handle.form == "linepoint"
        assert "calibration" in entries
    finally:
        close(r)


def test_group_lines_end_labels_and_band_between(project):
    [(plan, r)] = rendered(project, "split")
    try:
        assert not errors(r), r.diagnostics
        ax = r.context.panels[0].ax
        t = [x.get_text() for x in ax.texts]
        assert "light" in t and "heavy" in t
        assert any(isinstance(c, PolyCollection) for c in ax.collections)
        assert [e.label for e, _ in r.context.legends].count("model v3.0") == 1
    finally:
        close(r)


def test_stacked_modes_use_mode_colours(project):
    [(plan, r)] = rendered(project, "stack")
    try:
        assert not errors(r), r.diagnostics
        ax = r.context.panels[0].ax
        polys = [c for c in ax.collections if isinstance(c, PolyCollection)]
        assert len(polys) == 2
        from matplotlib.colors import to_hex
        from figgleton.style import tokens
        assert to_hex(polys[0].get_facecolor()[0]).upper() == tokens.MODES["SL"].upper()
        outline = [ln for ln in ax.lines if ln.get_drawstyle() == "steps-mid"]
        assert outline
    finally:
        close(r)
