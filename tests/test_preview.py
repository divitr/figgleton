import http.client
import json
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

import pytest

from figgleton.build.engine import build
from figgleton.build.project import open_project
from figgleton.preview.server import Preview, start

FIX = Path(__file__).parent / "fixture"


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    root = tmp_path_factory.mktemp("preview") / "fx"
    shutil.copytree(FIX, root, ignore=shutil.ignore_patterns("out"))
    subprocess.run([sys.executable, str(root / "make.py")], check=True)
    res = build(open_project(root), ("paper", "slides", "web"), jobs=1, hooks=False)
    assert res.ok
    return root


@pytest.fixture
def server(built):
    pv = Preview(built)
    srv = start(pv, "127.0.0.1", 0)
    yield pv, srv
    srv.shutdown()


def get(srv, path):
    with urllib.request.urlopen(srv.url.rstrip("/") + path, timeout=5) as r:
        return r.status, r.headers.get("Content-Type"), r.read()


def test_pages(server):
    pv, srv = server
    code, ctype, body = get(srv, "/")
    assert code == 200 and "text/html" in ctype
    assert b"EventSource" in body and b'"mode": "full"' in body
    code, _, body = get(srv, "/panel?fig=nubar")
    assert b'"fig": "nubar"' in body and b'"mode": "panel"' in body


def test_state(server):
    pv, srv = server
    _, ctype, body = get(srv, "/api/state")
    state = json.loads(body)
    assert state["venues"]["paper"]["width"] == pytest.approx(6.2)
    assert state["venues"]["slides"]["canvas"] == [6.4, 3.6]
    assert set(state["media"]) >= {"paper", "slides", "web"}
    nubar = next(f for f in state["figures"] if f["id"] == "nubar")
    assert nubar["caption"] == "Mean multiplicity against incident energy."
    paper = nubar["outputs"]["paper"][0]
    assert paper["size"][0] == pytest.approx(6.2)
    assert paper["image"].startswith("/out/paper/nubar.png")
    slides = nubar["outputs"]["slides"][0]
    assert len(slides["steps"]) == 3
    assert nubar["outputs"]["web"][0]["dark"].startswith("/out/web/nubar_dark.svg")
    code, ctype, png = get(srv, paper["image"])
    assert code == 200 and ctype == "image/png" and png[:4] == b"\x89PNG"


def test_no_escape(server):
    pv, srv = server
    host, port = srv.server_address[:2]
    conn = http.client.HTTPConnection(host, port, timeout=5)
    conn.request("GET", "/out/../figs/project.figs")
    assert conn.getresponse().status == 404
    conn.close()


def test_diagnostics_grouped(built):
    from figgleton.types import Span, error, warning
    pv = Preview(built)
    spec = str(pv.project.spec_path)
    res = type("R", (), {})()
    res.diagnostics = [warning("odd tick", Span(spec, 11)), error("nubar_pair (paper) failed: boom"),
                       error("no venue", None)]
    pv.notify(res)
    state = pv.state()
    figs = {f["id"]: f for f in state["figures"]}
    assert [d["message"] for d in figs["nubar"]["diagnostics"]] == ["odd tick"]
    assert figs["nubar_pair"]["diagnostics"][0]["level"] == "error"
    assert [d["message"] for d in state["diagnostics"]] == ["no venue"]


def read_events(srv, got, ready):
    host, port = srv.server_address[:2]
    conn = http.client.HTTPConnection(host, port, timeout=20)
    conn.request("GET", "/events")
    r = conn.getresponse()
    assert r.getheader("Content-Type") == "text/event-stream"
    event = None
    while True:
        line = r.fp.readline().decode()
        if not line:
            break
        line = line.strip()
        if line.startswith("event:"):
            event = line.split(":", 1)[1].strip()
            if event == "hello":
                ready.set()
        elif line.startswith("data:") and event == "build":
            got.append(int(line.split(":", 1)[1]))
            break
    conn.close()


def test_sse_after_rebuild(server, built):
    pv, srv = server
    got, ready = [], threading.Event()
    t = threading.Thread(target=read_events, args=(srv, got, ready), daemon=True)
    t.start()
    assert ready.wait(5)
    res = build(open_project(built), ("paper",), only=["nubar"], force=True, jobs=1, hooks=False)
    pv.notify(res)
    t.join(10)
    assert got == [pv.version]


def test_sse_via_hook_and_manifest_poll(server, built):
    from figgleton.build import engine
    pv, srv = server
    before = pv.version
    engine.on_build(pv.notify)
    try:
        build(open_project(built), ("paper",), only=["nubar"], force=True, jobs=1)
    finally:
        engine.HOOKS.remove(pv.notify)
    assert pv.version > before
    mid = pv.version
    manifest = built / "figs" / "out" / "manifest.json"
    manifest.write_text(manifest.read_text(encoding="utf-8"), encoding="utf-8")
    deadline = time.time() + 5
    while pv.version == mid and time.time() < deadline:
        time.sleep(0.1)
    assert pv.version > mid


def test_mentioned():
    from figgleton.preview.server import mentioned
    ids = ["delayed", "delayed_nud", "nubar"]
    assert mentioned("delayed_nud: overlap", ids) == "delayed_nud"
    assert mentioned("delayed (paper) failed", ids) == "delayed"
    assert mentioned("nubarx odd", ids) is None
