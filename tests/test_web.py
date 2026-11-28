import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from figgleton.build.project import open_project
from figgleton.cli import main
from figgleton.spec.edit import QuantityEdit, set_quantities
from figgleton.spec.parser import parse
from figgleton.style.theme import theme
from figgleton.style.venues import venue
from figgleton.types import MEDIA, Diagnostic, ascii_text, canonical, media_list

FIX = Path(__file__).parent / "fixture"


@pytest.fixture(scope="module")
def data_dir(tmp_path_factory):
    root = tmp_path_factory.mktemp("webdata")
    shutil.copytree(FIX, root / "fx", ignore=shutil.ignore_patterns("out", "__pycache__"))
    subprocess.run([sys.executable, str(root / "fx" / "make.py")], check=True)
    return root / "fx"


@pytest.fixture
def proj(tmp_path, data_dir):
    dst = tmp_path / "fx"
    shutil.copytree(data_dir, dst, ignore=shutil.ignore_patterns("out"))
    return dst


def test_media_names_and_alias():
    assert "web" in MEDIA and "site" not in MEDIA
    assert canonical("site") == "web" and canonical("paper") == "paper"
    assert media_list("paper, site,web") == ("paper", "web")
    assert venue("site") == venue("web") and venue("web").font == "charter"
    assert theme(medium="site").medium == "web"


def test_site_key_still_finds_web_venue(proj):
    spec = proj / "figs" / "project.figs"
    spec.write_text(spec.read_text().replace("talk = beamer, web", "talk = beamer, site = web(width=5in)"))
    project = open_project(proj)
    assert project.venue("web") == "web(width=5in)" and project.venue("site") == "web(width=5in)"


def test_cli_media_site_writes_web(proj, capsys):
    spec = proj / "figs" / "project.figs"
    spec.write_text(spec.read_text() + "  caption[site]: Web caption.\n")
    code = main(["build", str(proj), "--media", "site", "--only", "nubar_pair", "--jobs", "1"])
    err = capsys.readouterr().err
    out = proj / "figs" / "out"
    assert code == 0, err
    assert (out / "web" / "nubar_pair.svg").exists() and (out / "web" / "nubar_pair_dark.svg").exists()
    assert not (out / "site").exists()
    assert err.strip().splitlines()[-1].startswith("built 2, cached 0, failed 0 -> ")
    assert err.strip().endswith("out/")


def test_cli_error_headline_and_ascii(proj, capsys):
    spec = proj / "figs" / "project.figs"
    spec.write_text(spec.read_text() + "\nfig broken [wide]:\n  xy nubar: En \u2192 nubar\n    xlim: banana \u00d7 2\n"
                    "  nosuchkind nubar: En -> nubar\n")
    code = main(["build", str(proj), "--media", "paper", "--jobs", "1"])
    cap = capsys.readouterr()
    text = cap.out + cap.err
    assert code == 1
    lines = cap.err.splitlines()
    assert lines[0].startswith("figglesticks: ") and len(lines[0]) < 200
    assert text.isascii(), [ln for ln in text.splitlines() if not ln.isascii()]
    code = main(["check", str(proj), "--media", "paper"])
    cap = capsys.readouterr()
    assert code == 1 and cap.out.splitlines()[0].startswith("figglesticks: ")
    assert (cap.out + cap.err).isascii()


def test_cli_missing_project_headline(tmp_path, capsys):
    assert main(["build", str(tmp_path / "nowhere")]) == 2
    assert capsys.readouterr().err.startswith("figglesticks: ")


def test_diagnostics_are_ascii():
    d = Diagnostic("warning", "label '\u22121' uses \u03c3 \u2014 see \u201cx\u201d\u2026", None, "a \u00b1 b")
    assert d.message == "label '-1' uses $\\sigma$ --- see \"x\"..." and d.hint == "a $\\pm$ b"
    assert ascii_text("6.20 \u00d7 3.35 in") == "6.20 x 3.35 in"


SPEC = """style: 2026.1
venues: paper = article, talk = beamer, site

series:
  a = ours "A"
  * = measured

fig one:
  xy d: x -> y
"""


def test_set_quantities_creates_block_after_series():
    spec, _ = parse(SPEC, "t.figs")
    new = set_quantities(SPEC, spec, [QuantityEdit("x", "$x$", "time", "s")])
    assert new == SPEC.replace("  * = measured\n", '  * = measured\n\nquantities:\n  x = $x$ "time" (s)\n')
    got, diags = parse(new, "t.figs")
    assert not diags and (got.quantities[0].symbol, got.quantities[0].label, got.quantities[0].unit) == (
        "$x$", "time", "s")


def test_set_quantities_updates_in_place_and_keeps_bytes():
    text = SPEC.replace("series:", 'quantities:\n  x = $x$ "old" (s) thermal < 1   # keep me\n  y = $y$\n\nseries:')
    spec, _ = parse(text, "t.figs")
    new = set_quantities(text, spec, [QuantityEdit("x", "$x$", 'new "q"', "ms", "thermal < 1"),
                                      QuantityEdit("z", None, "zed", None)])
    assert new == text.replace('x = $x$ "old" (s) thermal < 1', 'x = $x$ "new \\"q\\"" (ms) thermal < 1').replace(
        "  y = $y$\n", '  y = $y$\n  z = "zed"\n')
    got, _ = parse(new, "t.figs")
    q = {d.name: d for d in got.quantities}
    assert q["x"].label == 'new "q"' and q["x"].extra == "thermal < 1" and q["z"].label == "zed"
