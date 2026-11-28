import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from matplotlib.colors import to_hex

import figgleton as fig
from figgleton.style.house import CURRENT
from figgleton.build.engine import build, plan_jobs
from figgleton.build.project import open_project
from figgleton.diagram.glyphs import GLYPHS
from figgleton.kinds.base import lookup
from figgleton.style import dark, tokens
from figgleton.style.scope import active
from figgleton.style.theme import theme
from figgleton.stylesheet import load_pack

FIX = Path(__file__).parent / "fixture"

STYLE_A = '''
import figgleton as fig
from figgleton.diagram.glyphs import Extent

style = fig.stylesheet("alpha", extends=["nuclear"])
style.tokens(brand="#123456", hue=("#224466", "#DDEEFF"))
style.role("ours", marker="s")
style.role("fresh", color="brand", ls="dotted", marker="D")
style.series("v2.0.2", role="fresh", label="previous (style)")
style.sizes(note=6.0)


@style.glyph("only_a")
def only_a(g, **_):
    fig.ink.dot(g.ax, (0.0, 0.0), 3.0, "brand")
    return Extent(-1.0, 1.0, -1.0, 1.0)


@style.kind("akind", aliases=["akind-too"])
class AKind(fig.Kind):
    def draw(self, ctx):
        ctx.ax.plot([0, 1], [0, 1], color=ctx.theme.color("brand"))
'''

STYLE_B = '''
import figgleton as fig

style = fig.stylesheet("beta")
style.tokens(brand="#AA0000")
'''

SPEC_A = """
fig tokens [wide]:
  xy nubar: En -> nubar
    by: series
    color!: v3.0 = brand; "Data 2020" = stage.hue

fig custom [col]:
  akind nubar:
"""


@pytest.fixture(scope="module")
def data_dir(tmp_path_factory):
    root = tmp_path_factory.mktemp("styledata")
    shutil.copytree(FIX, root / "fx", ignore=shutil.ignore_patterns("out"))
    subprocess.run([sys.executable, str(root / "fx" / "make.py")], check=True)
    return root / "fx"


def make(tmp_path, data_dir, name, style=None, spec_extra=""):
    dst = tmp_path / name
    shutil.copytree(data_dir, dst, ignore=shutil.ignore_patterns("out"))
    spec = dst / "figs" / "project.figs"
    spec.write_text(spec.read_text() + spec_extra)
    if style is not None:
        (dst / "figs" / "style.py").write_text(style)
    return dst


@pytest.fixture
def pair(tmp_path, data_dir):
    return make(tmp_path, data_dir, "a", STYLE_A, SPEC_A), make(tmp_path, data_dir, "b", STYLE_B)


def test_scoping_between_projects(pair):
    a, b = (open_project(p) for p in pair)
    assert a.stylesheet.name == "alpha" and b.stylesheet.name == "beta"
    assert "only_a" not in GLYPHS and lookup("akind")[0] is None
    with a.using():
        assert "only_a" in GLYPHS and "vertex" in GLYPHS
        assert lookup("akind")[0] is not None and lookup("akind-too")[0].name == "akind"
        assert tokens.COLORS["brand"] == "#123456"
    with b.using():
        assert "only_a" not in GLYPHS and "vertex" not in GLYPHS
        assert lookup("akind")[0] is None
        assert tokens.COLORS["brand"] == "#AA0000"
    assert active() is None and "brand" not in tokens.COLORS and "hue" not in tokens.STAGES


def test_tokens_in_spec(pair):
    from figgleton.kinds import load_all
    from figgleton.render import close, render
    from figgleton.spec.resolve import resolve
    load_all()
    project = open_project(pair[0])
    assert not [d for d in project.diagnostics if d.level == "error"]
    with project.using():
        spec = project.spec.figure("tokens")
        plans, diags = resolve(project.spec, spec, "paper", project.data)
        assert not [d for d in diags if d.level == "error"], diags
        th = theme(project.style, project.venue("paper"), "paper", False, project.spec.series)
        r = render(plans[0], th)
        colors = {to_hex(line.get_color()).upper() for ax in r.figure.axes for line in ax.get_lines()}
        close(r)
        assert "#123456" in colors and "#224466" in colors
        assert th.resolve_color("stage.hue") == "#224466" and th.resolve_color("mode.brand") == "#123456"
        night = theme(project.style, "web", "web", True)
        assert night.stage("hue") == dark.stage("hue") and night.stage("hue")[0] != "#224466"
        assert night.color("brand") != "#123456"
        assert th.size("note") == pytest.approx(6.0)


def test_role_override_and_series(pair):
    project = open_project(pair[0])
    with project.using():
        th = theme(project.style, None, "paper", False, project.spec.series)
        assert th.series("v3.0", "point").marker == "s"
        fresh = th.mark("fresh", "line")
        assert fresh.color == "#123456" and fresh.ls == ":" and th.mark("fresh", "point").marker == "D"
        assert th.role_of("v2.0.2") == "prior" and th.label_of("v2.0.2") == "model v2.0.2"
    plain = theme("2026.1", None, "paper")
    assert plain.mark("ours", "point").marker == "^"


def test_series_from_python_when_spec_silent(tmp_path, data_dir):
    style = 'import figgleton as fig\nstyle = fig.stylesheet("s")\nstyle.series("Data 2020", role="ours", label="lab")\n'
    p = open_project(make(tmp_path, data_dir, "s", style))
    with p.using():
        th = theme(p.style, None, "paper", False, p.spec.series)
        assert th.role_of("Data 2020") == "ours" and th.label_of("Data 2020") == "lab"


def test_extends_chain_order(tmp_path):
    base = tmp_path / "base.py"
    base.write_text('import figgleton as fig\nstyle = fig.stylesheet("base", extends=["statmech"])\n'
                    'style.tokens(kick="#010101", only_base="#020202")\n')
    top = tmp_path / "figs" / "style.py"
    top.parent.mkdir()
    top.write_text('import figgleton as fig\nstyle = fig.stylesheet("top", extends=["nuclear", "../base.py"])\n'
                   'style.tokens(only_base="#030303")\n')
    from figgleton.stylesheet import load
    sheet = load(top)
    assert [s.name for s in sheet.chain] == ["nuclear", "statmech", "base", "top"]
    with sheet.use():
        assert tokens.COLORS["kick"] == "#010101"
        assert tokens.COLORS["only_base"] == "#030303"
        assert "trap" in GLYPHS and "vertex" in GLYPHS
    info = sheet.describe()
    assert info["chain"][0].startswith("house") and info["chain"][-1].startswith("top")


def test_packs_load():
    for name in ("nuclear", "statmech", "learning"):
        assert load_pack(name).name == name
    with load_pack("nuclear").use():
        assert {"vertex", "nuclide"} <= set(GLYPHS)
        assert lookup("decay")[0].name == "chain"
    with pytest.raises(FileNotFoundError):
        load_pack("nope")


def test_pack_glyphs_draw():
    from matplotlib.figure import Figure
    from figgleton.diagram.glyphs import draw
    from figgleton.diagram.scene import Scene
    for pack, name, kw in (("nuclear", "vertex", {}), ("nuclear", "nuclide", {"A": 94, "Z": "Rb"}),
                           ("statmech", "trap", {}), ("statmech", "cycle", {"points": [(0, 0), (1, 0), (1, 1)]})):
        with load_pack(pack).use():
            ax = Figure().add_subplot()
            Scene(ax)
            ext = draw(name, ax, None, 72.0, **kw)
            assert ext.width > 0 and ext.height > 0, name


def test_worker_build_and_provenance(pair):
    project = open_project(pair[0])
    res = build(project, ("paper",), jobs=2, force=True)
    assert not [d.format() for d in res.diagnostics if d.level == "error"]
    assert (project.out / "paper" / "custom.png").exists() and len(res.built) == 4
    manifest = json.loads((project.out / "manifest.json").read_text())
    entry = manifest["entries"]["custom/paper"]
    assert entry["stylesheet"]["name"] == "alpha" and entry["stylesheet"]["chain"] == ["nuclear", "alpha"]
    assert entry["stylesheet"]["hash"] == project.stylesheet_hash


def test_cache_invalidates_when_style_changes(pair):
    path = pair[0]
    project = open_project(path)
    build(project, ("paper",), jobs=1)
    again = build(open_project(path), ("paper",), jobs=1)
    assert not again.built and len(again.skipped) == 4
    before = {j.key: j.hash for j in plan_jobs(open_project(path), ("paper",))}
    style = path / "figs" / "style.py"
    style.write_text(style.read_text().replace("#123456", "#123457"))
    fresh = open_project(path)
    with fresh.using():
        assert tokens.COLORS["brand"] == "#123457"
    after = {j.key: j.hash for j in plan_jobs(fresh, ("paper",))}
    assert all(before[k] != after[k] for k in before)
    third = build(fresh, ("paper",), jobs=1)
    assert len(third.built) == 4


def test_stylesheet_error_is_reported(tmp_path, data_dir):
    p = open_project(make(tmp_path, data_dir, "bad", 'import figgleton as fig\nstyle = fig.stylesheet("x")\n1 / 0\n'))
    errs = [d for d in p.diagnostics if d.level == "error"]
    assert errs and errs[0].span.line == 3 and "ZeroDivisionError" in errs[0].message


def test_stylesheet_path_in_toml(tmp_path, data_dir):
    dst = make(tmp_path, data_dir, "toml")
    (dst / "figs" / "house.py").write_text(STYLE_B)
    (dst / "figs" / "figgleton.toml").write_text('stylesheet = "house.py"\n')
    assert open_project(dst).stylesheet.name == "beta"


def test_rc_raw_override_warns(tmp_path, data_dir):
    style = ('import figgleton as fig\nstyle = fig.stylesheet("raw")\n'
             'style.rc({"axes.linewidth": 1.7})\n')
    project = open_project(make(tmp_path, data_dir, "raw", style))
    res = build(project, ("paper",), only=["nubar"], jobs=1, force=True)
    assert any("raw rc override axes.linewidth" in d.message for d in res.diagnostics)


def test_standalone_stylesheet():
    style = fig.stylesheet("loose")
    style.tokens(loose="#0A0B0C")
    style.venue("thesis", like="article", col=5.5, wide=5.5)
    with style.use():
        assert theme("2026.1", "thesis", "paper").venue.col == 5.5
        assert tokens.COLORS["loose"] == "#0A0B0C"
    assert "loose" not in tokens.COLORS
    with pytest.raises(ValueError):
        style.role("ours", wiggle=3)


def test_lsp_sees_stylesheet(pair):
    from figgleton.lsp.analysis import Analyzer
    spec = pair[0] / "figs" / "project.figs"
    text = spec.read_text()
    lines = text.splitlines()
    n = next(i for i, ln in enumerate(lines) if ln.startswith("  akind"))
    an = Analyzer()
    labels = [i["label"] for i in an.complete(text, spec, n, 2)]
    assert "akind" in labels and "feynman" not in labels
    hover = an.hover(text, spec, n, 3)
    assert "stylesheet alpha" in hover["contents"]["value"]
    probe = text + "\nfig g:\n  xy nubar: En -> nubar\n    glyph: \n"
    gl = len(probe.splitlines()) - 1
    assert "only_a" in [i["label"] for i in an.complete(probe, spec, gl, 11)]
    assert not [d for d in an.diagnostics(text, spec) if "akind" in d["message"]]
    other = pair[1] / "figs" / "project.figs"
    assert "akind" not in [i["label"] for i in an.complete(other.read_text() + "\nfig q:\n  ", other, 25, 2)]


def test_cli_style(pair):
    r = subprocess.run([sys.executable, "-m", "figgleton.cli", "style", str(pair[0])], capture_output=True,
                       text=True)
    assert r.returncode == 0, r.stderr
    assert f"house {CURRENT} -> nuclear" in r.stdout and "alpha" in r.stdout
    assert "only_a" in r.stdout and "akind" in r.stdout and "brand = #123456" in r.stdout


def test_project_token_beats_house_name():
    import figgleton as figmod
    from figgleton.style import scope
    from figgleton.style.theme import theme
    sheet = figmod.stylesheet("tokclash")
    sheet.tokens(accent=("#123456", "#abcdef"))
    with scope.using(sheet):
        assert theme(medium="paper").color("accent") == "#123456"
    assert theme(medium="paper").color("accent") != "#123456"


def test_chain_accepts_plain_node_names():
    from figgleton.diagram.chain import nuclide_label
    assert nuclide_label("A") == "A"
    assert "Rb" in nuclide_label("Rb94")
