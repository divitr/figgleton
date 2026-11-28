import shutil
import subprocess
import sys
from pathlib import Path

from figgleton.build.engine import build
from figgleton.build.project import open_project

FIX = Path(__file__).parent / "fixture"


def setup_module():
    subprocess.run([sys.executable, str(FIX / "make.py")], check=True)
    shutil.rmtree(FIX / "figs" / "out", ignore_errors=True)


def test_build_paper_and_slides():
    project = open_project(FIX)
    res = build(project, ("paper", "slides", "web"))
    errors = [d.format() for d in res.diagnostics if d.level == "error"]
    assert not errors, errors
    names = {p.name for p in res.written}
    assert "nubar.pdf" in names
    assert "nubar_3.png" in names
    assert "nubar.svg" in names and "nubar_dark.svg" in names
    assert "nubar_pair.pdf" in names


def test_unknown_dataset_is_diagnosed():
    from figgleton.kinds import load_all
    from figgleton.spec.parser import parse
    from figgleton.spec.resolve import resolve
    load_all()
    spec, diags = parse("fig a:\n  xy nubr: En -> nubar\n", "t.figs")
    assert not diags
    _, ds = resolve(spec, spec.figures[0], "paper", FIX / "figs" / "data")
    assert any("nubr" in d.message and d.hint and "nubar" in d.hint for d in ds)
