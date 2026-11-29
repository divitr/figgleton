import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from figgleton.build.engine import build, explain
from figgleton.build.project import init, open_project
from figgleton.cli import main

FIX = Path(__file__).parent / "fixture"
BROKEN = """
fig broken [wide]:
  xy nubar: En -> nubar
    by: series
    xlim: banana
  nosuchkind nubar: En -> nubar
"""


@pytest.fixture(scope="module")
def data_dir(tmp_path_factory):
    root = tmp_path_factory.mktemp("fixdata")
    shutil.copytree(FIX, root / "fx")
    make = (root / "fx" / "make.py")
    subprocess.run([sys.executable, str(make)], check=True)
    return root / "fx"


@pytest.fixture
def proj(tmp_path, data_dir):
    dst = tmp_path / "fx"
    shutil.copytree(data_dir, dst, ignore=shutil.ignore_patterns("out"))
    return dst


def errors(res):
    return [d.format() for d in res.diagnostics if d.level == "error"]


def test_incremental_noop(proj):
    first = build(open_project(proj), ("paper", "slides"), jobs=1)
    assert not errors(first), errors(first)
    assert set(first.built) == {"nubar/paper", "nubar/slides", "nubar_pair/paper", "nubar_pair/slides"}
    out = proj / "figs" / "out"
    assert (out / "paper" / "nubar.pdf").exists() and (out / "slides" / "nubar_3.png").exists()
    stamp = {p: p.stat().st_mtime_ns for p in out.rglob("*") if p.is_file()}
    second = build(open_project(proj), ("paper", "slides"), jobs=1)
    assert second.built == [] and second.written == []
    assert len(second.skipped) == 4
    assert stamp == {p: p.stat().st_mtime_ns for p in out.rglob("*") if p.is_file()}
    forced = build(open_project(proj), ("paper",), force=True, jobs=1)
    assert set(forced.built) == {"nubar/paper", "nubar_pair/paper"}


def test_layout_json_and_manifest(proj):
    res = build(open_project(proj), ("paper", "web"), only=["nubar_pair"], jobs=1)
    assert not errors(res), errors(res)
    out = proj / "figs" / "out"
    lay = json.loads((out / "paper" / "nubar_pair.json").read_text())
    assert len(lay["panels"]) == 2 and len(lay["size"]) == 2
    assert all(0 <= v <= 1.0001 for p in lay["panels"] for v in p["box"][:2])
    assert (out / "web" / "nubar_pair.svg").exists() and (out / "web" / "nubar_pair_dark.svg").exists()
    assert not (out / "site").exists()
    man = json.loads((out / "manifest.json").read_text())["entries"]
    e = man["nubar_pair/paper"]
    assert "nubar" in e["data"] and e["spec_hash"] and "paper/nubar_pair.pdf" in e["files"]
    pdf = (out / "paper" / "nubar_pair.pdf").read_bytes()
    assert e["spec_hash"].encode() in pdf
    assert b"CreationDate" not in pdf


def test_touching_data_rebuilds_dependents(proj):
    figs = proj / "figs"
    with open(figs / "project.figs", "a") as fh:
        fh.write("\nfig other [col]:\n  xy extra: a -> b\n")
    import figgleton as figlib
    figlib.save("extra", {"a": [0.0, 1.0, 2.0], "b": [1.0, 2.0, 1.5]}, root=figs / "data")
    first = build(open_project(proj), ("paper",), jobs=1)
    assert not errors(first), errors(first)
    figlib.save("extra", {"a": [0.0, 1.0, 2.0], "b": [1.0, 2.5, 1.5]}, root=figs / "data")
    second = build(open_project(proj), ("paper",), jobs=1)
    assert second.built == ["other/paper"]
    assert set(second.skipped) == {"nubar/paper", "nubar_pair/paper"}


def test_failure_isolation(proj):
    with open(proj / "figs" / "project.figs", "a") as fh:
        fh.write(BROKEN)
    res = build(open_project(proj), ("paper",), jobs=2)
    assert "broken/paper" in res.failed
    assert {"nubar/paper", "nubar_pair/paper"} <= set(res.built)
    assert errors(res)
    lines = [d.span.line for d in res.diagnostics if d.span]
    assert lines == sorted(lines)
    again = build(open_project(proj), ("paper",), jobs=1)
    assert again.failed == ["broken/paper"] and len(again.skipped) == 2
    assert main(["build", str(proj), "--media", "paper", "--jobs", "1"]) == 1


def test_why(proj, capsys):
    build(open_project(proj), ("paper",), jobs=1)
    info = explain(open_project(proj), "nubar", ("paper", "slides"))
    assert info["data"]["nubar"]
    states = {r["key"]: r["state"] for r in info["outputs"]}
    assert states == {"nubar/paper": "up to date", "nubar/slides": "never built"}
    assert main(["why", "nubar", str(proj), "--media", "paper"]) == 0
    text = capsys.readouterr().out
    assert "fig nubar [wide]:" in text and "paper/nubar.pdf" in text and "up to date" in text
    assert main(["why", "nubarr", str(proj)]) == 1


def test_init_scaffold_builds(tmp_path):
    made = init(tmp_path / "proj")
    figs = tmp_path / "proj" / "figs"
    assert {"project.figs", "figgleton.toml", ".gitignore"} <= {p.name for p in made}
    assert (figs / "data").is_dir()
    import subprocess
    import sys
    subprocess.run([sys.executable, str(figs / "make_data.py")], check=True)
    import figgleton as figlib
    figlib.save("curve", {"t": [0.0, 1.0, 2.0, 3.0], "y": [0.0, 1.0, 4.0, 9.0]}, root=figs / "data",
                t=("$t$", "time", "s"), y=("$y$", "signal"))
    assert main(["new", "xy", "--data", "curve", "--path", str(tmp_path / "proj"), "--append"]) == 0
    project = open_project(tmp_path / "proj")
    assert [f.id for f in project.spec.figures] == ["example", "curve"]
    res = build(project, jobs=1)
    assert not errors(res), errors(res)
    assert (figs / "out" / "paper" / "curve.pdf").exists()


def test_style_pin(tmp_path):
    init(tmp_path)
    spec = tmp_path / "figs" / "project.figs"
    from figgleton.style.house import CURRENT
    spec.write_text(spec.read_text().replace(f"style: {CURRENT}", "style: 1999.9"))
    project = open_project(tmp_path)
    assert any("1999.9" in d.message and "upgrade" in (d.hint or "") for d in project.diagnostics)
    assert main(["upgrade", str(tmp_path)]) == 0
    assert not open_project(tmp_path).diagnostics


def test_upgrade_repins_stylesheet_base(tmp_path):
    from figgleton.style.house import CURRENT, VERSIONS
    old = VERSIONS[-2]
    init(tmp_path)
    figs = tmp_path / "figs"
    spec = figs / "project.figs"
    spec.write_text(spec.read_text().replace(f"style: {CURRENT}", f"style: {old}"))
    sheet = figs / "style.py"
    sheet.write_text(f'import figgleton as fig\n\nstyle = fig.stylesheet(\n    "project",\n    base=\'{old}\',\n)\n'
                     f'other = dict(base="{old}")\n')
    assert open_project(tmp_path).stylesheet.base == old
    assert main(["upgrade", str(tmp_path)]) == 0
    project = open_project(tmp_path)
    assert project.style == CURRENT
    assert project.stylesheet.base == CURRENT
    assert f'other = dict(base="{old}")' in sheet.read_text()
    sheet.write_text(sheet.read_text().replace(f"base='{CURRENT}'", f"base='{old}'"))
    assert main(["upgrade", str(tmp_path)]) == 0
    assert open_project(tmp_path).stylesheet.base == CURRENT


def test_final_skips_without_config(proj):
    from figgleton.build.engine import final
    diags = final(open_project(proj))
    assert all(d.level == "info" for d in diags)


def test_watch_rebuilds(proj):
    import threading
    from figgleton.build.watch import watch
    stop = threading.Event()
    seen = []

    def hook(res):
        seen.append(res)
        if len(seen) == 1:
            (proj / "figs" / "project.figs").write_text(
                (proj / "figs" / "project.figs").read_text().replace("logy", "logx"))
        else:
            stop.set()

    t = threading.Thread(target=watch, args=(proj, ("paper",)),
                         kwargs={"on_build": hook, "jobs": 1, "stop": stop, "polling": True, "interval": 0.1,
                                 "quiet": True})
    t.start()
    t.join(60)
    stop.set()
    assert len(seen) >= 2
    assert seen[1].built == ["nubar_pair/paper"]
