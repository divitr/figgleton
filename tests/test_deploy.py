import shutil
import signal
import subprocess
import sys
import time
import tomllib
import urllib.request
from pathlib import Path

import figgleton
from figgleton.build.engine import build
from figgleton.build.project import init, open_project
from figgleton.cli import free_port

ROOT = Path(__file__).resolve().parents[1]
FIX = Path(__file__).parent / "fixture"


def test_version():
    assert figgleton.__version__ == "1.0.0"
    meta = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert meta["version"] == figgleton.__version__
    assert meta["scripts"]["fig"] == meta["scripts"]["figgleton"] == "figgleton.cli:main"


def test_install_dry_run():
    res = subprocess.run(["/bin/bash", str(ROOT / "scripts" / "install.sh"), "--dry-run"],
                         capture_output=True, text=True, timeout=60)
    assert res.returncode == 0, res.stderr
    out = res.stdout
    assert "dry run" in out
    assert f"+ uv tool install --force --python 3.12 --editable {ROOT}[full]" in out
    assert "/fig --help" in out
    res = subprocess.run(["/bin/bash", str(ROOT / "scripts" / "install.sh"), "--dry-run", "--uninstall"],
                         capture_output=True, text=True, timeout=60)
    assert res.returncode == 0 and "+ uv tool uninstall figgleton" in res.stdout


def test_scripts_parse():
    for name in ("install.sh", "fig-dev.sh", "new-project-check.sh"):
        res = subprocess.run(["/bin/bash", "-n", str(ROOT / "scripts" / name)], capture_output=True, text=True)
        assert res.returncode == 0, (name, res.stderr)


def test_init_scaffold_builds(tmp_path):
    made = {p.relative_to(tmp_path / "figs").as_posix() for p in init(tmp_path)}
    assert made == {"project.figs", "figgleton.toml", "style.py", "make_data.py", ".gitignore", "data/.gitkeep"}
    figs = tmp_path / "figs"
    assert "out/" in (figs / ".gitignore").read_text()
    for name in ("style.py", "make_data.py"):
        compile((figs / name).read_text(), name, "exec")
    from figgleton.style.house import CURRENT
    assert f"style: {CURRENT}" in (figs / "project.figs").read_text()
    subprocess.run([sys.executable, str(figs / "make_data.py")], check=True)
    project = open_project(tmp_path)
    assert not [d for d in project.diagnostics if d.level == "error"]
    assert project.stylesheet is not None
    res = build(project, ("paper", "slides"), jobs=1)
    assert not [d.format() for d in res.diagnostics if d.level == "error"]
    assert (figs / "out" / "paper" / "example.pdf").exists()
    assert (figs / "out" / "slides" / "example.png").exists()
    assert init(tmp_path) == []


def test_dev_live_reload(tmp_path):
    subprocess.run([sys.executable, str(FIX / "make.py")], check=True)
    shutil.copytree(FIX / "figs", tmp_path / "figs", ignore=shutil.ignore_patterns("out"))
    port = free_port("127.0.0.1", 18900)
    code = "import sys; from figgleton.cli import main; sys.exit(main())"
    proc = subprocess.Popen([sys.executable, "-c", code, "dev", str(tmp_path), "--no-open", "--poll",
                             "--port", str(port), "--media", "paper"],
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    try:
        png = tmp_path / "figs" / "out" / "paper" / "nubar.png"
        deadline = time.time() + 60
        while not (png.exists() and (tmp_path / "figs" / "out" / "manifest.json").exists()) and time.time() < deadline:
            time.sleep(0.2)
        assert png.exists()
        before = png.stat().st_mtime_ns
        stream = urllib.request.urlopen(f"http://127.0.0.1:{port}/events", timeout=30)
        assert stream.readline().startswith(b"retry")
        time.sleep(1.0)
        spec = tmp_path / "figs" / "project.figs"
        spec.write_text(spec.read_text().replace("Mean multiplicity against", "Mean neutron multiplicity against"))
        events = []
        deadline = time.time() + 30
        while time.time() < deadline:
            line = stream.readline()
            events.append(line)
            if line.strip() == b"event: build":
                break
        stream.close()
        assert b"event: build\n" in events
        deadline = time.time() + 30
        while png.stat().st_mtime_ns <= before and time.time() < deadline:
            time.sleep(0.2)
        assert png.stat().st_mtime_ns > before
    finally:
        proc.send_signal(signal.SIGINT)
        try:
            out, _ = proc.communicate(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            raise
    assert proc.returncode == 0, out
    assert "changed: project.figs" in out
