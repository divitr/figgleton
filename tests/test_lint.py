import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from figgleton.lint import checks, text as T
from figgleton.lint.core import Rec, Spec, run_checks
from figgleton.lint.fix import apply
from figgleton.spec.parser import parse_file

FIX = Path(__file__).parent / "fixture"

SPEC = """style: 2026.1
series:
  v3.0 = ours "model v3.0"
  v2.0.2 = prior "model v2.0.2"
  eval = reference "evaluation"
  * = measured

fig one [wide]:
  xy nubar: En -> nubar
    by: series
  caption: Mean multiplicity.

fig two [wide]:
  xy nubar: En -> nubar
    by: series
    labels: v3.0 = "Exact Agreement"
    ylabel: "energy [MeV]"
  caption: Mean multiplicity.

fig three [wide]:
  xy nubar: En -> nubar
  caption: Mean multiplicity.
"""


@pytest.fixture
def spec(tmp_path):
    p = tmp_path / "project.figs"
    p.write_text(SPEC, encoding="utf-8")
    return Spec(parse_file(p)[0], p)


def entry(key, label=None, color="#0072b2", marker="", ls="-", form="line", panel=0, filled=True, explicit=False,
          scope="figure"):
    return {"key": key, "label": label or key, "color": color, "marker": marker, "linestyle": ls, "form": form,
            "panel": panel, "filled": filled, "explicit": explicit, "scope": scope, "group": "main"}


def axis(label="", column=None, quantity=None, ticks=(), size=10.5):
    return {"label": label, "column": column, "quantity": quantity, "ticks": list(ticks), "scale": "linear",
            "size": size if label else None, "tick_size": 9.5}


def rec(name, legend=(), axes=None, placement="above", caption=None, medium="paper", line=9, **extra):
    entries = list(legend)
    data = {"legends": [{"placement": placement, "entries": entries, "size": 8.5}] if entries else [],
            "series": entries, "axes": axes or [{"panel": 0, "kind": "xy", "line": line, "x": axis(), "y": axis()}],
            "letters": [], "headers": [], "notes": [], "sizes": {}, "compact": False, "kinds": ["xy"]}
    data.update(extra)
    return Rec(name, name, medium, None, caption, data)


def messages(findings, check=None):
    return [f.message for f in findings if check is None or f.check == check]


def test_legend_order_flags_minority_and_fixes(spec):
    a = rec("one", [entry("v3.0"), entry("v2.0.2")])
    b = rec("three", [entry("v3.0"), entry("v2.0.2")])
    c = rec("two", [entry("v2.0.2"), entry("v3.0")], line=14)
    found = checks.legend_order(spec, [a, b, c], "paper")
    assert len(found) == 1 and "two" in found[0].message and "'v2.0.2' before 'v3.0'" in found[0].message
    assert found[0].fix and found[0].fix[0]["keys"] == ["v3.0", "v2.0.2"]
    new, applied = apply(SPEC, found)
    assert applied == ["legend-order"]
    assert "  xy nubar: En -> nubar\n    order: v3.0, v2.0.2\n    by: series\n    labels" in new


def test_legend_order_tie_uses_declaration_and_respects_explicit(spec):
    a = rec("one", [entry("v3.0"), entry("v2.0.2")])
    b = rec("two", [entry("v2.0.2", explicit=True), entry("v3.0", explicit=True)])
    found = checks.legend_order(spec, [a, b], "paper")
    assert len(found) == 1 and "legend order in two" in found[0].message
    assert not found[0].fix and "explicit order" in found[0].hint


def test_series_identity(spec):
    a = rec("one", [entry("v3.0", "model v3.0"), entry("eval", color="#7f7f7f", marker="D", form="point",
                                                          filled=False, ls="")])
    b = rec("two", [entry("v3.0", "this work", color="#d55e00"), entry("eval", color="#7f7f7f", marker="s",
                                                                       form="point", filled=True, ls="")])
    found = checks.series_identity(spec, [a, b], "paper")
    text = " | ".join(messages(found))
    assert "legend labels" in text and "'model v3.0' in one" in text and "'this work' in two" in text
    assert "colors" in text and "markers" in text and "marker fills" in text
    label = next(f for f in found if "legend labels" in f.message)
    assert label.span.line == 16


def test_quantity_labels_and_units(spec):
    q = {"name": "energy", "symbol": "$E$", "label": "energy", "unit": "MeV"}
    a = rec("one", axes=[{"panel": 0, "line": 9, "x": axis(), "y": axis("energy $E$ (MeV)", "energy", q)}])
    b = rec("three", axes=[{"panel": 0, "line": 21, "x": axis(), "y": axis("energy $E$ (MeV)", "energy", q)}])
    c = rec("two", axes=[{"panel": 0, "line": 14, "x": axis(), "y": axis("energy [MeV]", "energy", q)}])
    found = checks.quantities(spec, [a, b, c], "paper")
    lab = [f for f in found if f.check == "quantity-label"]
    unit = [f for f in found if f.check == "unit-style"]
    assert lab and "symbols differ" in lab[0].message and "'energy [MeV]' in two" in lab[0].message
    assert unit and "[unit]" in unit[0].message and unit[0].fix
    new, _ = apply(SPEC, unit)
    assert 'ylabel: "energy (MeV)"' in new


def test_typography_rules(spec):
    a = rec("one", [entry("v3.0", "Exact Agreement")],
            notes=[{"lines": ["fit over 1-8 MeV", "slope -2.5", "Smith et al 2020"], "panel": 0}])
    b = rec("two", [entry("v2.0.2", "recommended value (Sears 2021)")],
            headers=[{"text": "235U(n,f)", "level": 0, "rule": True, "size": 8.5}])
    c = rec("three", headers=[{"text": "$^{235}$U(n,f)", "level": 0, "rule": True, "size": 8.5},
                              {"text": "$^{239}$Pu(n,f)", "level": 0, "rule": True, "size": 8.5}],
            notes=[{"lines": ["Smith (2020)", "Jones (2019)"], "panel": 0}])
    found = checks.typography(spec, [a, b, c], "paper")
    text = " | ".join(messages(found))
    assert "capitalizes generic word(s) Exact, Agreement" in text
    assert "range '1-8'" in text and "hyphen as minus sign in '-2.5'" in text and "'et al'" in text
    assert "nuclide notation '235U'" in text
    assert "uses Author YYYY" in text or "uses Author (YYYY)" in text
    caps = next(f for f in found if "capitalizes" in f.message)
    assert caps.fix and caps.span.line == 16
    new, _ = apply(SPEC, [caps])
    assert 'labels: v3.0 = "exact agreement"' in new


def test_tick_decimals(spec):
    q = {"name": "nubar", "symbol": "$\\bar\\nu$", "label": "mean multiplicity"}
    t1 = ["$\\mathdefault{2.5}$", "$\\mathdefault{3.0}$", "$\\mathdefault{3.5}$"]
    t2 = ["2.50", "3.00", "3.50"]
    a = rec("one", axes=[{"panel": 0, "line": 9, "x": axis(), "y": axis("m", "nubar", q, t1)}])
    b = rec("two", axes=[{"panel": 0, "line": 14, "x": axis(), "y": axis("m", "nubar", q, t2)}])
    c = rec("three", axes=[{"panel": 0, "line": 21, "x": axis(), "y": axis("m", "nubar", q, t1)}])
    found = checks.tick_decimals(spec, [a, b, c], "paper")
    assert len(found) == 1 and "2 in two" in found[0].message and "1 in one, three" in found[0].message


def test_layout_letters_placement_sizes_headers(spec):
    def lets(fmt, weight="normal", corner="upper left"):
        return [{"panel": i, "letter": "ab"[i], "format": fmt, "weight": weight, "size": 10.0, "corner": corner,
                 "merged": False} for i in range(2)]
    hdr = [{"text": "U", "level": 0, "rule": True, "size": 8.5}]
    a = rec("one", [entry("v3.0"), entry("v2.0.2")], letters=lets("({})"), sizes={"legend": 8.5, "label": 10.5},
            headers=hdr, kinds=["strip"])
    b = rec("three", [entry("v3.0"), entry("v2.0.2")], letters=lets("({})"), sizes={"legend": 8.5, "label": 10.5},
            headers=hdr, kinds=["strip"])
    c = rec("two", [entry("v3.0"), entry("v2.0.2")], placement="inside", letters=lets("{}", "bold"),
            sizes={"legend": 7.0, "label": 10.5}, headers=[{"text": "U", "level": 0, "rule": False, "size": 7.0}],
            kinds=["strip"])
    found = checks.layout(spec, [a, b, c], "paper")
    text = " | ".join(messages(found))
    assert "panel letter style (format/weight/size) in two" in text
    assert "headline legend placement of strip figures in two is inside" in text
    assert "legend text is 7.0pt in two but 8.5pt in one, three" in text
    assert "level-0 header style" in text


def test_font_size_points_at_sizes_field(tmp_path):
    p = tmp_path / "project.figs"
    p.write_text(SPEC.replace("fig two [wide]:\n", "fig two [wide]:\n  sizes: legend = 7\n"), encoding="utf-8")
    spec = Spec(parse_file(p)[0], p)
    a = rec("one", sizes={"legend": 8.5})
    b = rec("three", sizes={"legend": 8.5})
    c = rec("two", sizes={"legend": 7.0})
    found = [f for f in checks.layout(spec, [a, b, c], "paper") if f.check == "font-size"]
    assert found and found[0].span.line == 14 and "stylesheet" in found[0].hint
    assert found[0].level == "info" and found[0].diagnostic().level == "info"


def test_captions(spec):
    a = rec("one", caption="Mean multiplicity vs. incident energy.")
    b = rec("three", caption="Spectra vs. energy.")
    c = rec("two", caption="mean multiplicity versus Incident Neutron Energy")
    found = checks.captions(spec, [a, b, c])
    text = " | ".join(messages(found))
    assert "caption of two starts lowercase" in text
    assert "caption of two does not end with a period" in text
    assert "Title Case" in text and "'versus' but one, three use 'vs.'" in text


def test_text_helpers():
    assert T.unit_style("energy (MeV)") == ("(unit)", "MeV")
    assert T.unit_style("energy [MeV]") == ("[unit]", "MeV")
    assert T.unit_style("energy in MeV") == ("in unit", "MeV")
    assert T.title_words("Monte Carlo estimate", set()) == []
    assert T.title_words("recommended value (Sears 2021)", set()) == []
    assert [s for _, s in T.nuclides("$^{235}$U and Pu-239 and 252Cf")] == ["$^{A}$X", "X-A", "AX"]
    assert T.nuclides("model v3.0, evaluation") == []
    assert T.decimals("$\\mathdefault{0.25}$") == 2
    assert T.hyphen_minus("$-1$ and \u22121") == []


def test_run_checks_groups_by_medium(spec):
    a = rec("one", [entry("v3.0"), entry("v2.0.2")])
    b = rec("two", [entry("v2.0.2"), entry("v3.0")], medium="slides")
    assert not [f for f in run_checks(spec, {"paper": [a], "slides": [b]}) if f.check == "legend-order"]


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    root = tmp_path_factory.mktemp("lint") / "fx"
    shutil.copytree(FIX, root, ignore=shutil.ignore_patterns("out", "project.figs"))
    subprocess.run([sys.executable, str(root / "make.py")], check=True)
    (root / "figs" / "project.figs").write_text(SPEC.replace("eval = reference \"evaluation\"\n", ""),
                                                encoding="utf-8")
    from figgleton.build.engine import build
    from figgleton.build.project import open_project
    res = build(open_project(root), ("paper",), jobs=1)
    return root, res


def test_build_appends_consistency_warnings(built):
    root, res = built
    lint = [d for d in res.diagnostics if d.message.startswith("consistency: ")]
    assert lint and all(d.level == "warning" for d in lint)
    text = " | ".join(d.message for d in lint)
    assert "series 'v3.0'" in text and "'Exact Agreement'" in text
    data = json.loads((root / "figs" / "out" / "paper" / "two.json").read_text())
    assert [e["key"] for e in data["lint"]["legends"][0]["entries"]][:2] == ["v3.0", "v2.0.2"]
    assert data["lint"]["axes"][0]["y"]["label"] == "energy [MeV]"


def test_cli_lint_json_and_fix(built, capsys):
    from figgleton.cli import main
    root, _ = built
    assert main(["lint", str(root), "--media", "paper", "--json"]) == 0
    rows = json.loads(capsys.readouterr().out)
    assert rows and {"check", "figures", "fixable", "message"} <= set(rows[0])
    spec = root / "figs" / "project.figs"
    before = spec.read_text()
    assert main(["lint", str(root), "--media", "paper", "--fix"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("---") and '"exact agreement"' in spec.read_text()
    assert (root / "figs" / "project.figs.bak").read_text() == before


def test_quantity_shared_within_one_figure_is_not_a_conflict(spec):
    q = {"name": "gamma", "symbol": "$y$", "label": "value", "unit": None}
    a = rec("one", axes=[{"panel": 0, "line": 9, "x": axis(), "y": axis("photofission $\\bar\\nu$", "gamma", q)},
                         {"panel": 1, "line": 9, "x": axis(), "y": axis("mean TKE (MeV)", "gamma", q)}])
    b = Rec("one", "one_b", "paper", "b", None, rec("x", axes=[{"panel": 0, "line": 9, "x": axis(),
                                                                 "y": axis("other wording", "gamma", q)}]).data)
    assert not [f for f in checks.quantities(spec, [a, b], "paper") if f.check == "quantity-label"]
    c = rec("two", axes=[{"panel": 0, "line": 14, "x": axis(), "y": axis("photofission $\\bar\\nu$", "gamma", q)}])
    d = rec("three", axes=[{"panel": 0, "line": 21, "x": axis(), "y": axis("photofission $\\nu$", "gamma", q)}])
    found = [f for f in checks.quantities(spec, [a, b, c, d], "paper") if f.check == "quantity-label"]
    assert len(found) == 1 and "one" not in found[0].figures and {"two", "three"} == set(found[0].figures)


def test_note_size_compares_style_not_fitted_size(spec):
    from figgleton.lint.record import sizes
    nts = [{"panel": 0, "lines": ["$\\bar\\nu_d$ = 0.0163"], "size": 7.5, "base": 9.0}]
    assert sizes([], [], [], [], nts)["note"] == 9.0
    a = rec("one", sizes={"note": 9.0}, notes=[{"lines": ["x = 1"], "size": 9.0, "base": 9.0}])
    b = rec("two", sizes={"note": 9.0}, notes=[{"lines": ["y = 2, longer data"], "size": 7.5, "base": 9.0}])
    assert not [f for f in checks.layout(spec, [a, b], "slides") if f.check == "font-size"]


def test_tick_size_ignores_rotated_category_ticks():
    import matplotlib.pyplot as plt
    from figgleton.lint.record import tick_size
    f, ax = plt.subplots()
    ax.set_xticks([0, 1])
    ax.set_xticklabels(["$^{235}$U", "$^{239}$Pu"], rotation=65, fontsize=7.5)
    ax.set_yticks([0.5, 1.0])
    ax.set_yticklabels(["0.50", "1.00"], fontsize=9.5)
    assert tick_size(ax.xaxis) is None and tick_size(ax.yaxis) == 9.5
    plt.close(f)


def test_undeclared_size_difference_stays_warning(spec):
    a = rec("one", sizes={"tick": 9.5})
    b = rec("three", sizes={"tick": 9.5})
    c = rec("two", sizes={"tick": 7.5})
    found = [f for f in checks.layout(spec, [a, b, c], "paper") if f.check == "font-size"]
    assert found and found[0].level == "warning" and "7.5pt in two" in found[0].message


def test_header_style_skips_declared_and_groups_compact(tmp_path):
    p = tmp_path / "project.figs"
    p.write_text(SPEC.replace("fig two [wide]:\n", "fig two [wide]:\n  sizes: header = 6.5\n"), encoding="utf-8")
    spec = Spec(parse_file(p)[0], p)

    def hdr(size):
        return [{"text": "U", "level": 0, "rule": True, "size": size}]
    a = rec("one", headers=hdr(10.5))
    b = rec("three", headers=hdr(10.5))
    c = rec("two", headers=hdr(8.5))
    d = rec("four", headers=hdr(8.0), compact=True)
    assert not [f for f in checks.layout(spec, [a, b, c, d], "paper") if f.check == "header"]
    e = rec("five", headers=hdr(9.0))
    found = [f for f in checks.layout(spec, [a, b, c, d, e], "paper") if f.check == "header"]
    assert len(found) == 1 and "five" in found[0].message


def test_key_size_uses_base_and_unmatched_keys_are_not_headline():
    from figgleton.lint.record import sizes
    legs = [{"placement": "inside", "entries": [{"key": None, "label": "Vorobyev 2017"}], "size": 7.5},
            {"placement": "below", "entries": [{"key": "a", "scope": "panel:2"}], "size": 8.5, "base": 10.0},
            {"placement": "above", "entries": [{"key": "v3.0", "scope": "figure"}], "size": 8.5}]
    got = sizes([], legs, [], [], [])
    assert got["legend"] == 8.5 and got["key"] == 7.5
    got = sizes([], legs[1:], [], [], [])
    assert got["key"] == 10.0
