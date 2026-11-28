from pathlib import Path

import pandas as pd
import pytest

from figgleton.data.store import save
from figgleton.kinds import load_all
from figgleton.spec import values as V
from figgleton.spec.ast import Field, Statement
from figgleton.spec.parser import parse, parse_file
from figgleton.spec.resolve import resolve

PARITY = Path(__file__).resolve().parent.parent / "parity"


def setup_module():
    load_all()


def errors(diags):
    return [d for d in diags if d.level == "error"]


@pytest.fixture
def root(tmp_path):
    rows = []
    for system in ("U235", "Pu239", "U238"):
        for series in ("v3.0", "v2.0.2", "measured"):
            for e in (0.0, 5.0, 10.0):
                rows.append(dict(system=system, series=series, En=e, D2=1.0 + e / 100, D3=1.1 + e / 50,
                                 note="x"))
    save("moments", pd.DataFrame(rows), root=tmp_path)
    save("empty", pd.DataFrame({"x": [1.0], "y": [2.0], "system": ["U235"]}), root=tmp_path)
    return tmp_path


def plans(text, root, medium="paper", fid=None):
    spec, diags = parse(text, "t.figs")
    assert not errors(diags), [d.format() for d in diags]
    figure = spec.figure(fid) if fid else spec.figures[0]
    got, ds = resolve(spec, figure, medium, root)
    return got, ds


SPEC = '''style: 2026.1   # pinned
venues: paper = article(margin=1.15in, size=11pt), talk = beamer, site
series:
  v3.0 = ours "model v3.0"
  v2.0.2 = prior "model v2.0.2" color=#E69F00
  * = measured
quantities:
  En = $E_n$ "incident neutron energy" (MeV) thermal < 1e-3
  rate = $\\dot{N}$ "count rate" (s$^{-1}$)

fig moments_vs_energy [wide, tall]:
  xy moments: En -> D2, D3     # comment after a head
    cols: system
    by: series
    ylim: D2 = 0.94..1.10; D3 = 0.80..1.40
    ylim[slides]: 0..2
    note[paper]: lower right "measured {m:.2f} $\\pm$ {dm:.2f} s # not a comment"
      "FREYA {pct(f/m-1)}"
    logx
  slides: split system
  caption: "Moments against energy."

fig chain_demo [col]:
  chain:
    node rb = Rb94 "2.7 s" at 1,0 ghost
    rb -> sr93 beta-n "10.5%" emit n "t = 5.4 s"
    y.0 ~> y.1 side right
    stage formation:
      color: #33307A
'''


def test_parse_tree_and_spans():
    spec, diags = parse(SPEC, "t.figs")
    assert not diags, [d.format() for d in diags]
    assert spec.style == "2026.1"
    assert spec.venues["paper"] == "article(margin=1.15in, size=11pt)"
    assert spec.venues["site"] == "site"
    assert [(s.key, s.role, s.label) for s in spec.series] == [
        ("v3.0", "ours", "model v3.0"), ("v2.0.2", "prior", "model v2.0.2"), ("*", "measured", None)]
    assert spec.series[1].options["color"] == "#E69F00"
    q = spec.quantities[0]
    assert (q.name, q.symbol, q.label, q.unit, q.extra) == ("En", "$E_n$", "incident neutron energy", "MeV",
                                                          "thermal < 1e-3")
    assert spec.quantities[1].unit == "s$^{-1}$"
    fg = spec.figure("moments_vs_energy")
    assert fg.flags == ["wide", "tall"]
    assert fg.span.line == 11 and fg.span.end_line == 21
    p = fg.panels[0]
    assert (p.kind, p.name, p.head) == ("xy", "moments", "En -> D2, D3")
    assert p.span.line == 12 and p.span.col == 2
    note = p.get("note")[0]
    assert note.qualifier == "paper"
    assert "# not a comment" in note.raw and note.raw.endswith('"FREYA {pct(f/m-1)}"')
    assert note.span.line == 17 and note.span.end_line == 18
    assert p.get("ylim")[1].qualifier == "slides"
    assert p.flags() == {"logx"}
    assert fg.get("caption")[0].raw == '"Moments against energy."'


def test_statements_and_bodies():
    spec, _ = parse(SPEC, "t.figs")
    chain = spec.figure("chain_demo").panels[0]
    assert chain.kind == "chain" and chain.name is None
    st = chain.statements
    assert st[0].words == ["node", "rb", "=", "Rb94", '"2.7 s"', "at", "1", ",", "0", "ghost"]
    assert st[1].words[:3] == ["rb", "->", "sr93"] and st[1].words[-1] == '"t = 5.4 s"'
    assert st[2].words == ["y.0", "~>", "y.1", "side", "right"]
    assert st[3].words == ["stage", "formation"]
    body = st[3].body[0]
    assert isinstance(body, Field) and body.key == "color" and body.raw == "#33307A"
    assert st[0].span.line == 25 and st[0].span.col == 4


def test_comments_quotes_and_math():
    assert V.unquote(r'"a \"b\" $\bar\nu$ c\nd"') == 'a "b" $\\bar\\nu$ c\nd'
    spec, diags = parse('fig a:\n  xy d: x -> y\n    label: "50# of $x # y$" # gone\n', "t.figs")
    assert not diags
    assert spec.figures[0].panels[0].fields[0].raw == '"50# of $x # y$"'
    assert V.tokens('a = "x, y" $p, q$ .. 1..2') == ["a", "=", '"x, y"', "$p, q$", "..", "1..2"]


def test_multiline_and_block_fields():
    text = "fig a:\n  xy d: x -> y\n    ylim:\n      D2 = 0..1\n      D3 = 1..2\n  layout:\n    \"a b\"\n"
    spec, diags = parse(text, "t.figs")
    assert not errors(diags)
    f = spec.figures[0].panels[0].get("ylim")[0]
    assert f.raw == "D2 = 0..1; D3 = 1..2" and f.lines == ["D2 = 0..1", "D3 = 1..2"]
    assert V.keyed(f, V.parse_range) == {"D2": (0.0, 1.0), "D3": (1.0, 2.0)}


def test_mixed_indentation_is_tolerated():
    text = "fig a:\n    xy d: x -> y\n          by: series\n        logx\n"
    spec, diags = parse(text, "t.figs")
    assert not errors(diags)
    p = spec.figures[0].panels[0]
    assert p.get("by") and p.flags() == {"logx"}
    assert any("indentation" in d.message for d in diags)


@pytest.mark.parametrize("text, needle, hint", [
    ("figure a:\n  xy d: x -> y\n", "top-level", "fig"),
    ("fig a\n  xy d: x -> y\n", "bad figure header", "fig <id>"),
    ("fig a:\n  xy d: x -> y\nfig a:\n  xy d: x -> y\n", "duplicate", None),
    ("fig a:\n  caption: x\n", "no panels", None),
    ('fig a:\n  xy d: x -> y\n    label: "open\n', "unterminated string", None),
    ("fig a:\n  xy d: x -> y\n    label: $x\n", "unterminated $", None),
    ("fig a:\n  xy d x -> y\n", "cannot read line", "':'"),
    ("series:\n  v3 ours\n", "series line", None),
])
def test_errors_with_hints(text, needle, hint):
    _, diags = parse(text, "t.figs")
    hit = [d for d in diags if needle in d.message]
    assert hit, [d.format() for d in diags]
    assert hit[0].span is not None and hit[0].span.line >= 1
    if hint:
        assert hint in (hit[0].hint or "")


def test_warnings_with_suggestions():
    _, diags = parse("styel: 2026.1\nseries:\n  a = ours\n  b = prir\n", "t.figs")
    assert any("styel" in d.message and "style" in (d.hint or "") for d in diags)
    assert any("prir" in d.message and "prior" in (d.hint or "") for d in diags)


@pytest.mark.parametrize("junk", ["", "\n\n", ":::", "fig", "fig :\n", "\t\tx", '"""', "$$$", "fig a:\n  :\n",
                                  "fig a:\n  xy: \n    ->\n", "\x00\x01", "fig a [:\n"])
def test_never_crashes(junk):
    spec, diags = parse(junk, "t.figs")
    assert spec is not None
    assert all(d.span is None or d.span.line >= 1 for d in diags)


def test_parse_file_missing(tmp_path):
    _, diags = parse_file(tmp_path / "nope.figs")
    assert errors(diags)


def test_facets_keyed_maps_and_quantities(root):
    got, ds = plans(SPEC, root, fid="moments_vs_energy")
    assert len(got) == 1
    plan = got[0]
    assert plan.grid == (2, 3) and plan.size == "wide" and plan.options["shape"] == "tall"
    a = plan.panels[0]
    assert (a.row, a.col, a.keys) == (0, 0, {"y": "D2", "system": "U235"})
    assert a.options["ylim"] == (0.94, 1.10)
    d = next(p for p in plan.panels if p.row == 1 and p.col == 0)
    assert d.keys["y"] == "D3" and d.options["ylim"] == (0.80, 1.40)
    assert set(d.data["main"].frame["system"]) == {"U235"}
    assert plan.panels[0].options["note"][0].startswith("lower right")
    q = a.data["main"].quantity("En")
    assert q.axis_label() == "incident neutron energy $E_n$ (MeV)"
    assert a.data["main"].meta["En"].extra["quantity"]["thermal"] == {"op": "<", "value": 1e-3}
    assert plan.caption == "Moments against energy."
    assert plan.share_x == "col" and plan.share_y == "row"


def test_medium_qualifier_and_split(root):
    got, _ = plans(SPEC, root, "slides", fid="moments_vs_energy")
    assert [p.variant for p in got] == ["u235", "pu239", "u238"]
    for p in got:
        assert p.grid == (1, 2)
        assert [(x.row, x.col, x.keys["y"]) for x in p.panels] == [(0, 0, "D2"), (0, 1, "D3")]
        assert all(x.options["ylim"] == (0.0, 2.0) for x in p.panels)
        assert "note" not in p.panels[0].options


def test_split_variant_honours_medium_share(root):
    base = "fig a:\n  xy moments: En -> D2\n    rows: system\n    cols: series\n  share: both\n  slides: split series\n"
    got, _ = plans(base + "  share[slides]: x\n", root, "slides")
    assert got and all(p.share_y == "none" and p.share_x == "row" for p in got)
    got, _ = plans(base, root, "slides")
    assert all(p.share_y == "row" for p in got)
    got, _ = plans(base + "  share[slides]: none\n", root, "slides")
    assert all(p.share_x == "none" and p.share_y == "none" for p in got)


def test_keyed_qualifier_and_unknown_key_warning(root):
    text = ("fig a:\n  xy moments: En -> D2, D3\n    cols: system = U235, Pu239\n    ylim: 0..9\n"
            "    ylim[D3]: 1..2\n    ystep: D4 = 0.1\n")
    got, ds = plans(text, root)
    plan = got[0]
    assert plan.grid == (2, 2)
    assert [p.keys["system"] for p in plan.panels[:2]] == ["U235", "Pu239"]
    assert plan.panels[0].options["ylim"] == (0.0, 9.0)
    assert plan.panels[2].options["ylim"] == (1.0, 2.0)
    assert any("D4" in d.message and "D2" in (d.hint or "") + "D3" for d in ds)


def test_facet_placement_rules(root):
    rows_only = plans("fig a:\n  xy moments: En -> D2, D3\n    rows: system\n", root)[0][0]
    assert rows_only.grid == (3, 2)
    assert rows_only.panels[1].keys == {"system": "U235", "y": "D3"}
    ys_only = plans("fig a:\n  xy moments: En -> D2, D3\n", root)[0][0]
    assert ys_only.grid == (1, 2)
    explicit = plans("fig a:\n  xy moments: En -> D2, D3\n    cols: y\n    rows: system\n", root)[0][0]
    assert explicit.grid == (3, 2) and explicit.panels[0].keys["y"] == "D2"
    overlay = plans("fig a:\n  xy moments: En -> D2, D3\n    overlay\n", root)[0][0]
    assert len(overlay.panels) == 1


def test_block_stacking_and_pooling(root):
    text = ("fig a:\n  xy moments: En -> D2\n    cols: system\n  xy moments: En -> D3\n"
            "  xy moments: En -> D2\n")
    plan = plans(text, root)[0][0]
    assert plan.grid == (2, 3)
    assert [(p.row, p.col, p.block) for p in plan.panels] == [(0, 0, 0), (0, 1, 0), (0, 2, 0), (1, 0, 1),
                                                              (1, 1, 2)]


def test_when_drops_empty_panels(root):
    text = ("fig a:\n  xy moments: En -> D2\n    cols: system\n    where: x\n"
            "  xy empty: x -> y\n    cols: system = U235\n    when: data\n")
    plan = plans(text, root)[0][0]
    assert len(plan.panels) == 4
    text2 = "fig a:\n  xy moments: En -> D2\n    cols: system\n    when: missing_col\n"
    plan2, ds = plans(text2, root)
    assert plan2[0].panels == [] or all(p.data["main"] is not None for p in plan2[0].panels)


def test_when_with_filtered_level(root):
    save("partial", pd.DataFrame({"system": ["U235", "U235", "Pu239"], "x": [1.0, 2.0, 3.0],
                                  "y": [1.0, None, None]}), root=root)
    plan = plans("fig a:\n  xy partial: x -> y\n    cols: system\n    when: y\n", root)[0][0]
    assert [p.keys["system"] for p in plan.panels] == ["U235"]
    assert plan.grid == (1, 1)


def test_reveal_steps(root):
    text = "fig a:\n  xy moments: En -> D2\n  reveal: none, v2.0.2, v3.0\n"
    assert plans(text, root, "paper")[0][0].steps == []
    steps = plans(text, root, "slides")[0][0].steps
    assert steps == [frozenset(), frozenset({"v2.0.2"}), frozenset({"v2.0.2", "v3.0"})]
    flow = "fig b:\n  flow: formation, scission, deexcite\n    reveal: cumulative\n"
    spec, _ = parse(flow, "t.figs")
    from figgleton.spec.resolve import Resolver
    r = Resolver(spec, "slides", root)
    assert r.steps(spec.figures[0]) == [frozenset({"formation"}), frozenset({"formation", "scission"}),
                                        frozenset({"formation", "scission", "deexcite"})]


def test_slides_panels_and_skip_and_media(root):
    text = ("fig a:\n  xy moments: En -> D2, D3\n    cols: system\n  slides: panels a, d\n"
            "fig b:\n  xy moments: En -> D2\n  slides: skip\n"
            "fig c:\n  xy moments: En -> D2\n  media: slides, site\n")
    got = plans(text, root, "slides", "a")[0]
    assert got[0].grid == (1, 2) and [p.keys for p in got[0].panels] == [
        {"y": "D2", "system": "U235"}, {"y": "D3", "system": "U235"}]
    assert plans(text, root, "slides", "b")[0] == []
    assert plans(text, root, "paper", "c")[0] == []
    assert len(plans(text, root, "site", "c")[0]) == 1
    assert len(plans(text, root, "web", "c")[0]) == 1


def test_figure_fields(root):
    text = ('fig a [col]:\n  xy moments: En -> D2\n  xy moments: En -> D3\n  xy moments: En -> D2\n'
            '  layout: "a a b / c c b"\n  letters: lower left merge\n  legend: below ncol = 2\n'
            '  share: y all\n  height: 3in\n  row-labels: "(a) top", "(b) bottom"\n  widths: 1, 1, 2\n')
    plan, ds = plans(text, root)
    plan = plan[0]
    assert plan.grid == (2, 3)
    a, b, c = plan.panels
    assert (a.row, a.col, a.rowspan, a.colspan) == (0, 0, 1, 2)
    assert (b.row, b.col, b.rowspan, b.colspan) == (0, 2, 2, 1)
    assert (c.row, c.col, c.colspan) == (1, 0, 2)
    assert plan.letters == {"show": True, "corner": "lower left", "merge": True}
    assert plan.legend == {"where": "below", "ncol": 2}
    assert plan.share_y == "all" and plan.share_x == "none"
    assert plan.height == pytest.approx(3.0)
    assert plan.options["row-labels"] == ["(a) top", "(b) bottom"]
    assert plan.width_ratios == [1.0, 1.0, 2.0]
    grid = plans("fig a:\n  xy moments: En -> D2\n  xy moments: En -> D3\n  layout: 2x1\n", root)[0][0]
    assert grid.grid == (2, 1) and grid.panels[1].row == 1


def test_resolver_diagnostics(root):
    text = ("fig a [wdie]:\n  xyy moments: En -> D2\n  xy moments: En -> D2\n    colz: system\n    lgox\n"
            "  slides: splt system\n  letters: upper lefty\n")
    spec, diags = parse(text, "t.figs")
    _, ds = resolve(spec, spec.figures[0], "slides", root)
    msgs = {d.message: d.hint or "" for d in ds}
    assert not errors(ds)
    assert any("wdie" in m and "wide" in h for m, h in msgs.items())
    assert any("xyy" in m and "xy" in h for m, h in msgs.items())
    assert any("colz" in m and "cols" in h for m, h in msgs.items())
    assert any("lgox" in m and "logx" in h for m, h in msgs.items())
    assert any("splt" in m and "split" in h for m, h in msgs.items())
    _, ds2 = resolve(spec, spec.figures[0], "paper", root / "nowhere")
    assert any("no dataset" in d.message for d in ds2)


def test_parity_specs_parse_without_errors():
    for name in ("freya", "saddle", "rbdsm"):
        path = PARITY / name / "figs" / "project.figs"
        if not path.exists():
            continue
        spec, diags = parse_file(path)
        assert not errors(diags), [d.format() for d in errors(diags)]
        assert spec.figures
        assert all(isinstance(s, Statement) for f in spec.figures for p in f.panels for s in p.statements)


def test_where_filters_before_facets(root):
    plan = plans("fig a:\n  xy moments: En -> D2\n    cols: system\n    where: (En > 1) & (series != \"measured\")\n",
                 root)[0][0]
    assert len(plan.panels) == 3
    frame = plan.panels[0].data["main"].frame
    assert set(frame["En"]) == {5.0, 10.0} and "measured" not in set(frame["series"])
    _, ds = plans("fig a:\n  xy moments: En -> D2\n    where: nope > 1\n", root)
    assert any("names no column" in d.message for d in ds)


def test_series_roles_from_tokens():
    from figgleton.style import tokens
    lines = "\n".join(f"    k{i} = {r}" for i, r in enumerate(
        [*tokens.ROLES, "ramp", "categorical", "second", "excluded"]))
    spec, diags = parse("series:\n" + lines + "\n")
    assert not [d for d in diags if "role" in d.message]
    assert spec.series[0].role == "ours"
    _, diags = parse("series:\n    k = bogus\n")
    hint = [d for d in diags if "unknown series role" in d.message][0].hint
    assert "theory" in hint and "valid roles" in hint


def test_series_modifiers_reach_theme():
    from figgleton.style.theme import theme
    spec, diags = parse('series:\n    fast = reference dashed "fast" color=accent2\n'
                        '    slow = theory hollow mode.S1\n    thin = ours dotted\n')
    assert not diags
    assert spec.series[0].options["mods"] == "dashed"
    th = theme(series=spec.series)
    fast = th.series("fast")
    assert fast.ls == "--" and fast.label == "fast" and fast.color == th.color("accent2")
    slow = th.series("slow", "point")
    assert slow.color == th.mode("S1") and slow.mfc == th.color("paper")
    assert th.series("thin").ls == ":"
    assert th.series("thin", "point").ls == "-"


def test_multiline_quoted_string():
    spec, diags = parse('fig a:\n    xy d: x -> y\n        note: "one two\n          three" corner top left\n'
                        '    caption: "first line\n      second line"\n')
    assert not diags
    figure = spec.figures[0]
    assert figure.fields[0].raw == '"first line second line"'
    assert figure.panels[0].fields[0].raw == '"one two three" corner top left'
    assert figure.fields[0].span.end_line == 6
    _, diags = parse('fig a:\n    xy d: x -> y\n    caption: "never closed\nfig b:\n    xy d: x -> y\n')
    assert [d for d in diags if "unterminated" in d.message]
