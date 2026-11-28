import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from figgleton.build import engine, fast
from figgleton.build.project import open_project
from figgleton.build.workers import Pool, fingerprint

FIX = Path(__file__).parent / "fixture"
STATIC = Path(__file__).parents[1] / "src" / "figgleton" / "studio" / "static"


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    root = tmp_path_factory.mktemp("speed_src") / "fx"
    shutil.copytree(FIX, root, ignore=shutil.ignore_patterns("out", "__pycache__"))
    subprocess.run([sys.executable, str(root / "make.py")], check=True)
    return root


def copy(made, dest):
    shutil.copytree(made, dest, ignore=shutil.ignore_patterns("out", "__pycache__"))
    return open_project(dest)


def paper_job(project, fid="nubar"):
    return [j for j in engine.plan_jobs(project, ("paper",), [fid]) if not j.dark][0]


def test_worker_reused_and_warm(made, tmp_path):
    project = copy(made, tmp_path / "a")
    job = paper_job(project)
    with Pool(1) as pool:
        code = fingerprint()
        first = pool.call("", "job", str(project.spec_path), job, None)
        second = pool.call("", "job", str(project.spec_path), job, None)
        assert not [d for d in first["diagnostics"] if d.level == "error"]
        if fingerprint() == code:
            assert first["pid"] == second["pid"]
            assert pool.spawned == 1
            assert second["cpu"] < first["cpu"]
        third = pool.call("other-sheet", "job", str(project.spec_path), job, None)
        assert third["pid"] != second["pid"]


def test_pool_outputs_match_in_process_build(made, tmp_path):
    a = copy(made, tmp_path / "a")
    b = copy(made, tmp_path / "b")
    media = ("paper", "slides", "web")
    ra = engine.build(a, media, force=True, jobs=1, hooks=False, lint=False)
    with Pool(2) as pool:
        rb = engine.build(b, media, force=True, hooks=False, lint=False, pool=pool)
    assert ra.ok and rb.ok and sorted(ra.built) == sorted(rb.built)
    names = sorted(p.relative_to(a.out) for p in a.out.rglob("*") if p.suffix in (".pdf", ".png", ".svg"))
    assert names
    for rel in names:
        assert (a.out / rel).read_bytes() == (b.out / rel).read_bytes(), rel


def test_preview_is_small_png_and_skips_checks(made, tmp_path):
    project = copy(made, tmp_path / "a")
    got = fast.preview(str(project.spec_path), "nubar", "paper", False, 110)
    assert not [d for d in got["diagnostics"] if d.level == "error"]
    png = Path(got["outputs"][0]["png"])
    assert png.exists() and png.parent == project.out / ".preview" / "paper"
    data = png.read_bytes()
    w = int.from_bytes(data[16:20], "big")
    assert abs(w - round(got["outputs"][0]["size"][0] * 110)) <= 2
    assert not (project.out / "paper").exists()
    dark = fast.preview(str(project.spec_path), "nubar", "web", True, 110)
    assert Path(dark["outputs"][0]["png"]).name == "nubar_dark.png"


def test_mathtext_cache_shared_across_parsers():
    from matplotlib import mathtext
    fast.tune()
    info = mathtext.MathTextParser._parse_cached.cache_info
    s = r"$\alpha_{%d}^{2}$" % int(time.time() * 1000 % 100000)
    mathtext.MathTextParser("agg").parse(s, 72)
    before = info().hits
    mathtext.MathTextParser("agg").parse(s, 72)
    assert info().hits == before + 1


def test_studio_fast_path_previews_before_full_build(made, tmp_path):
    sys.path.insert(0, str(Path(__file__).parent))
    try:
        from test_studio import Client
    finally:
        sys.path.pop(0)
    from figgleton.studio.server import Studio, start
    root = tmp_path / "fx"
    shutil.copytree(made, root, ignore=shutil.ignore_patterns("out", "__pycache__"))
    st = Studio(root, media="paper,web", jobs=1)
    srv = start(st, 0)
    try:
        c = Client(st, srv)
        c.wait_for(lambda e: e[0] == "build", timeout=180)
        deadline = time.time() + 120
        while not st.builder.idle() and time.time() < deadline:
            time.sleep(0.05)
        _, f = c.call("GET", "/api/figure/nubar")
        full = st.project.out / "paper" / "nubar.png"
        before = full.stat().st_mtime_ns
        pids = sorted(st.pool.pids() + st.quick.pids())
        code_before = fingerprint()
        c.events.clear()
        text = f["text"].replace("Mean multiplicity", "Mean neutron multiplicity")
        code, got = c.call("PUT", "/api/figure/nubar?media=paper,web&preview=paper", {"text": text})
        assert code == 200 and got["ok"] and got["fast"]
        assert got["preview"]["paper"]["outputs"][0]["png"].startswith("/out/.preview/paper/nubar")
        c.wait_for(lambda e: e[0] == "build" and "nubar" in e[1]["figures"], timeout=180)
        kinds = [e[0] for e in c.events]
        assert kinds.index("preview") < kinds.index("build")
        c.wait_for(lambda e: e[0] == "diagnostics" and e[1]["figure"] == "nubar", timeout=30)
        assert full.stat().st_mtime_ns > before
        _, after = c.call("GET", "/api/figure/nubar")
        assert after["preview"] == {}
        if fingerprint() == code_before:
            assert sorted(st.pool.pids() + st.quick.pids()) == pids
        text = text.replace("Mean neutron", "Mean prompt neutron")
        code, dark = c.call("PUT", "/api/figure/nubar?preview=web-dark", {"text": text})
        assert dark["preview"]["web-dark"]["outputs"][0]["png"].endswith("nubar_dark.png")
    finally:
        srv.shutdown()


def test_no_filter_on_renders_in_css():
    css = (STATIC / "studio.css").read_text()
    for rule in re.findall(r"([^{}]*\.render-frame[^{}]*)\{([^}]*)\}", css):
        body = rule[1]
        for word in ("filter", "opacity", "invert", "mix-blend", "grayscale", "brightness"):
            assert word not in body, (rule[0].strip(), word)
    js = (STATIC / "studio.js").read_text()
    assert "style.filter" not in js and "style.opacity" not in js
    assert "preview=" in js
