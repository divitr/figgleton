import http.client
import json
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from figgleton.studio import files as F
from figgleton.studio.server import Studio, start

FIX = Path(__file__).parent / "fixture"


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    root = tmp_path_factory.mktemp("studio_src") / "fx"
    shutil.copytree(FIX, root, ignore=shutil.ignore_patterns("out", "__pycache__"))
    subprocess.run([sys.executable, str(root / "make.py")], check=True)
    return root


class Client:
    def __init__(self, st, srv):
        self.st = st
        self.srv = srv
        self.base = srv.url.rstrip("/")
        self.events = []
        self.ready = threading.Event()
        threading.Thread(target=self.listen, daemon=True).start()
        assert self.ready.wait(5)

    def call(self, method, path, body=None, token=True):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["X-Fig-Token"] = self.st.token
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def listen(self):
        host, port = self.srv.server_address[:2]
        conn = http.client.HTTPConnection(host, port, timeout=60)
        conn.request("GET", "/events")
        r = conn.getresponse()
        event = None
        while True:
            line = r.fp.readline().decode()
            if not line:
                break
            line = line.rstrip("\n")
            if line.startswith("event:"):
                event = line.split(":", 1)[1].strip()
            elif line.startswith("data:"):
                if event == "hello":
                    self.ready.set()
                else:
                    self.events.append((event, json.loads(line.split(":", 1)[1])))

    def wait_for(self, pred, timeout=60):
        deadline = time.time() + timeout
        while time.time() < deadline:
            for ev in list(self.events):
                if pred(ev):
                    return ev
            time.sleep(0.05)
        raise AssertionError(f"no matching event in {self.events}")


def settle(st, timeout=90):
    deadline = time.time() + timeout
    time.sleep(0.1)
    while time.time() < deadline:
        if st.builder.idle():
            return
        time.sleep(0.05)
    raise AssertionError("build did not finish")


@pytest.fixture
def studio(made, tmp_path):
    root = tmp_path / "fx"
    shutil.copytree(made, root, ignore=shutil.ignore_patterns("out", "__pycache__"))
    st = Studio(root, media="paper", jobs=1)
    srv = start(st, 0)
    settle(st)
    client = Client(st, srv)
    yield client
    srv.shutdown()


def spec_path(c):
    return c.st.project.spec_path


def test_token_and_page(studio):
    code, body = studio.call("GET", "/api/project", token=False)
    assert code == 403
    req = urllib.request.Request(studio.base + "/api/project", headers={"X-Fig-Token": "nope"})
    with pytest.raises(urllib.error.HTTPError) as err:
        urllib.request.urlopen(req, timeout=5)
    assert err.value.code == 403
    with urllib.request.urlopen(studio.base + "/", timeout=5) as r:
        html = r.read().decode()
    assert f'window.FIG_TOKEN = "{studio.st.token}"' in html
    host, port = studio.srv.server_address[:2]
    conn = http.client.HTTPConnection(host, port, timeout=5)
    conn.request("GET", "/api/project", headers={"Host": "evil.example:80", "X-Fig-Token": studio.st.token})
    assert conn.getresponse().status == 403
    conn.close()
    assert studio.srv.server_address[0] == "127.0.0.1"


def test_project_and_figure_payloads(studio):
    code, p = studio.call("GET", "/api/project")
    assert code == 200
    assert [f["id"] for f in p["figures"]] == ["nubar", "nubar_pair"]
    nubar = p["figures"][0]
    assert nubar["kinds"] == ["xy"] and nubar["datasets"] == ["nubar"] and nubar["line"] == 9
    assert nubar["caption"] == "Mean multiplicity against incident energy."
    assert p["datasets"] == [{"name": "nubar", "rows": 38, "columns": 4}]
    assert p["files"]["spec"] == "figs/project.figs" and "make.py" in p["files"]["scripts"]
    assert p["media"] == ["paper"]
    code, f = studio.call("GET", "/api/figure/nubar")
    assert code == 200
    assert f["text"].startswith("fig nubar [wide]:") and f["text"].endswith("incident energy.")
    assert (f["start_line"], f["end_line"]) == (9, 13)
    assert f["outputs"]["paper"]["png"] == "/out/paper/nubar.png"
    assert f["outputs"]["paper"]["width_in"] == pytest.approx(6.2)
    assert f["layout"]["figure"] == "nubar" and f["provenance"]["data"]["nubar"]
    with urllib.request.urlopen(studio.base + f["outputs"]["paper"]["png"], timeout=5) as r:
        assert r.read()[:4] == b"\x89PNG"
    assert studio.call("GET", "/api/figure/nope")[0] == 404
    code, kinds = studio.call("GET", "/api/kinds")
    assert any(k["name"] == "xy" and "hist" in k["aliases"] for k in kinds)


def test_put_spec_valid_rebuilds(studio):
    _, f = studio.call("GET", "/api/figure/nubar")
    png = spec_path(studio).parent / "out" / "paper" / "nubar.png"
    before = png.stat().st_mtime_ns
    text = f["text"].replace("Mean multiplicity", "Mean neutron multiplicity")
    code, got = studio.call("PUT", "/api/figure/nubar?media=paper", {"text": text, "mtime": f["mtime"]})
    assert code == 200 and got["ok"] is True
    assert "Mean neutron multiplicity" in spec_path(studio).read_text()
    assert got["caption"] == "Mean neutron multiplicity against incident energy."
    assert png.stat().st_mtime_ns > before
    assert got["layout"]["caption"] == "Mean neutron multiplicity against incident energy."
    studio.wait_for(lambda e: e[0] == "build" and "nubar" in e[1]["figures"])


def test_put_spec_rename(studio):
    _, f = studio.call("GET", "/api/figure/nubar_pair")
    code, got = studio.call("PUT", "/api/figure/nubar_pair", {"text": f["text"].replace("nubar_pair", "pair2")})
    assert code == 200 and got["ok"] and got["id"] == "pair2" and got["renamed"]
    assert "fig pair2 [wide]:" in spec_path(studio).read_text()


def test_put_spec_invalid_not_written(studio):
    before = spec_path(studio).read_bytes()
    bad = "fig nubar [wide]:\n  xy nubar: En -> nubar\n    caption: \"unterminated\n  wat"
    code, got = studio.call("PUT", "/api/figure/nubar", {"text": bad})
    assert code == 200 and got["ok"] is False
    assert spec_path(studio).read_bytes() == before
    lines = {d["line"] for d in got["diagnostics"]}
    assert 11 in lines or 12 in lines
    assert all(d["level"] == "error" for d in got["diagnostics"])
    assert any(d.get("block_line") in (3, 4) for d in got["diagnostics"])
    code, got = studio.call("PUT", "/api/figure/nubar", {"text": "fig nubar_pair [wide]:\n  xy nubar: En -> nubar"})
    assert got["ok"] is False and "duplicate" in got["diagnostics"][0]["message"]
    code, got = studio.call("PUT", "/api/figure/nubar", {"text": "fig a:\n  xy nubar: En -> nubar\nfig b:\n  xy nubar: En -> nubar"})
    assert got["ok"] is False
    assert spec_path(studio).read_bytes() == before


def test_put_spec_preserves_other_bytes(studio):
    p = spec_path(studio)
    raw = p.read_bytes().decode()
    crlf = ("# head comment\r\n" + raw.replace("\n", "\r\n").rstrip("\r\n")).replace(
        "fig nubar_pair", "# between  blocks  \r\n\r\nfig nubar_pair")
    p.write_bytes(crlf.encode())
    studio.st.reload()
    _, f = studio.call("GET", "/api/figure/nubar_pair")
    new = f["text"] + "\n  caption: Pair."
    code, got = studio.call("PUT", "/api/figure/nubar_pair", {"text": new})
    assert code == 200 and got["ok"]
    after = p.read_bytes().decode()
    head = crlf[:crlf.index("fig nubar_pair")]
    assert after.startswith(head)
    assert after == head + f["text"].replace("\n", "\r\n") + "\r\n  caption: Pair."
    _, f2 = studio.call("GET", "/api/figure/nubar")
    code, got = studio.call("PUT", "/api/figure/nubar", {"text": f2["text"].replace("by: series", "by: series\n    logy")})
    assert got["ok"]
    final = p.read_bytes().decode()
    assert final.replace("\r\n    logy", "", 1) == after


def test_splice_unit():
    text = "style: 2026.1\n\nfig a:\n  xy d: x -> y\n  # inner\n  caption: A\n# gap\n\nfig b:\n  xy d: x -> y"
    from figgleton.spec.parser import parse
    spec, _ = parse(text)
    s, e = F.block_range(spec, "a")
    assert (s, e) == (3, 6)
    assert F.block_text(text, s, e).endswith("caption: A")
    out = F.splice(text, s, e, ["fig a:", "  xy d: x -> z"])
    assert out == "style: 2026.1\n\nfig a:\n  xy d: x -> z\n# gap\n\nfig b:\n  xy d: x -> y"
    s, e = F.block_range(spec, "b")
    assert F.splice(text, s, e, ["fig b:", "  xy d: x -> w"]).endswith("fig b:\n  xy d: x -> w")
    appended, start = F.append(text, ["fig c:", "  xy d: x -> y"])
    assert appended.startswith(text + "\n\n") and appended.splitlines()[start - 1] == "fig c:"


def test_file_get_put_conflict(studio):
    code, got = studio.call("GET", "/api/file?path=figs/project.figs")
    assert code == 200 and got["text"].startswith("style:")
    code, _ = studio.call("GET", "/api/file?path=../etc/passwd")
    assert code == 403
    code, _ = studio.call("GET", "/api/file?path=figs/data/nubar.parquet")
    assert code == 403
    p = spec_path(studio)
    time.sleep(0.02)
    p.write_text(got["text"] + "\n# touched\n")
    code, err = studio.call("PUT", "/api/file?path=figs/project.figs", {"text": got["text"], "mtime": got["mtime"]})
    assert code == 409 and "changed on disk" in err["error"]
    _, cur = studio.call("GET", "/api/file?path=figs/project.figs")
    code, res = studio.call("PUT", "/api/file?path=figs/project.figs",
                            {"text": cur["text"] + "fig broken\n", "mtime": cur["mtime"]})
    assert code == 200 and res["ok"] is False and res["written"] is False
    assert res["diagnostics"][0]["line"] >= 17
    code, res = studio.call("PUT", "/api/file?path=figs/project.figs",
                            {"text": cur["text"].replace("Mean multiplicity", "Mean nu"), "mtime": cur["mtime"]})
    assert code == 200 and res["ok"] and res["mtime"] != cur["mtime"]
    assert "Mean nu" in p.read_text()


def test_data_paging_sort_filter(studio):
    code, d = studio.call("GET", "/api/data/nubar?offset=0&limit=5")
    assert code == 200 and d["rows_total"] == 38 and len(d["rows"]) == 5
    cols = {c["name"]: c for c in d["columns"]}
    assert cols["En"]["symbol"] == "$E_n$" and cols["En"]["unit"] == "MeV"
    assert cols["err"]["role"] == "err" and cols["err"]["err_of"] == "nubar"
    assert cols["series"]["levels"] == ["v3.0", "v2.0.2", "Data 2020"]
    assert d["used_by"] == ["nubar", "nubar_pair"]
    q = urllib.request.quote('series == "v3.0" & En < 5', safe="")
    code, d = studio.call("GET", f"/api/data/nubar?q={q}&sort=En&desc=1&limit=2&offset=1")
    assert d["rows_total"] == 5 and [r["En"] for r in d["rows"]] == [3.0, 2.0]
    code, d = studio.call("GET", "/api/data/nubar?q=bogus%20%3E%201")
    assert code == 400 and "bogus" in d["error"]
    assert studio.call("GET", "/api/data/nope")[0] == 404


def test_meta_edit_writes_spec_quantities_and_rebuilds(studio):
    n = len(studio.events)
    path = spec_path(studio)
    before = path.read_text()
    side_path = path.parent / "data" / "nubar.meta.json"
    side_before = side_path.read_text()
    code, d = studio.call("PUT", "/api/data/nubar/meta", {"columns": {"En": {"label": "neutron energy", "unit": "keV"}}})
    assert code == 200 and d["volatile"] is False
    cols = {c["name"]: c for c in d["columns"]}
    assert cols["En"]["label"] == "neutron energy" and cols["En"]["unit"] == "keV" and cols["En"]["symbol"] == "$E_n$"
    after = path.read_text()
    assert after == before.replace("  * = measured\n", '  * = measured\n\nquantities:\n  En = $E_n$ "neutron energy" (keV)\n', 1)
    assert side_path.read_text() == side_before
    code, d = studio.call("PUT", "/api/data/nubar/meta", {"columns": {"En": {"label": "incident energy"}}})
    again = path.read_text()
    assert again.count("En = ") == 1 and '"incident energy" (keV)' in again
    assert again.replace('"incident energy"', '"neutron energy"') == after
    code, d = studio.call("PUT", "/api/data/nubar/meta", {"columns": {"err": {"role": "err", "flag_label": "x"}}})
    assert code == 200 and d["volatile"] is True and d["volatile_columns"] == ["err"]
    side = json.loads(side_path.read_text())
    assert side["columns"]["err"]["role"] == "err" and side["columns"]["err"]["flag_label"] == "x"
    assert path.read_text() == again
    studio.wait_for(lambda e: e[0] == "build" and "nubar" in e[1]["figures"] and studio.events.index(e) >= n)
    settle(studio.st)
    layout = json.loads((spec_path(studio).parent / "out" / "paper" / "nubar.json").read_text())
    assert layout["figure"] == "nubar"
    code, bad = studio.call("PUT", "/api/data/nubar/meta", {"columns": {"nope": {"label": "x"}}})
    assert code == 400


SCRIPT = '''import sys
from pathlib import Path

import pandas as pd

import figgleton as fig


def main():
    for k in range(3):
        print(f"step {k}", flush=True)
    print("warn", file=sys.stderr, flush=True)
    data = Path(__file__).resolve().parent / "figs" / "data"
    frame = pd.DataFrame({"series": ["v3.0"] * 4, "En": [0.0, 1.0, 2.0, 3.0], "nubar": [2.4, 2.5, 2.7, 2.8],
                          "err": [0.0] * 4})
    fig.save("nubar", frame, root=data, series=fig.series(), En=("$E_n$", "incident neutron energy", "MeV"),
             nubar=("$\\\\bar\\\\nu$", "mean multiplicity"), err=fig.err("nubar"))


if __name__ == "__main__":
    main()
'''


def test_run_script_streams_and_rebuilds(studio):
    root = spec_path(studio).parent.parent
    (root / "gen.py").write_text(SCRIPT)
    code, p = studio.call("GET", "/api/project")
    assert "gen.py" in p["files"]["run"]
    code, got = studio.call("POST", "/api/run", {"path": "gen.py"})
    assert code == 200 and got["started"]
    end = studio.wait_for(lambda e: e[0] == "runend", 60)
    assert end[1] == {"script": "gen.py", "code": 0, "stopped": False}
    lines = [e[1]["line"] for e in studio.events if e[0] == "run"]
    assert lines[:3] == ["step 0", "step 1", "step 2"] and "warn" in lines
    studio.wait_for(lambda e: e[0] == "build" and "nubar" in e[1]["figures"] and
                    studio.events.index(e) > studio.events.index(end), 60)
    _, d = studio.call("GET", "/api/data/nubar")
    assert d["rows_total"] == 4
    assert studio.call("POST", "/api/run", {"path": "figs/project.figs"})[0] == 403


def test_run_stop(studio):
    root = spec_path(studio).parent.parent
    (root / "slow.py").write_text("import time\n\nif __name__ == \"__main__\":\n    print(\"go\", flush=True)\n"
                                  "    time.sleep(60)\n")
    assert studio.call("POST", "/api/run", {"path": "slow.py"})[0] == 200
    studio.wait_for(lambda e: e[0] == "run" and e[1]["line"] == "go", 30)
    assert studio.call("POST", "/api/run", {"path": "slow.py"})[0] == 409
    code, got = studio.call("POST", "/api/run/stop", {})
    assert got["stopped"]
    end = studio.wait_for(lambda e: e[0] == "runend", 30)
    assert end[1]["stopped"] and end[1]["code"] != 0


def test_quickplot(studio):
    before = spec_path(studio).read_bytes()
    code, q = studio.call("POST", "/api/quickplot", {"dataset": "nubar", "kind": "xy", "x": "En", "y": "nubar",
                                                     "by": "series", "logy": True, "medium": "paper"})
    assert code == 200 and q["ok"], q
    assert q["png"].startswith("/out/_quick/") and q["spec_text"].startswith("fig nubar_nubar_xy [wide]:")
    assert "  xy nubar: En -> nubar" in q["spec_text"] and "    logy" in q["spec_text"]
    with urllib.request.urlopen(studio.base + q["png"], timeout=5) as r:
        assert r.read()[:4] == b"\x89PNG"
    assert spec_path(studio).read_bytes() == before
    from figgleton.spec.parser import parse
    _, diags = parse(q["spec_text"])
    assert not [d for d in diags if d.level == "error"]
    code, h = studio.call("POST", "/api/quickplot", {"dataset": "nubar", "kind": "hist", "x": "nubar"})
    assert h["ok"] and "hist nubar_nubar_hist" in h["spec_text"]
    code, bad = studio.call("POST", "/api/quickplot", {"dataset": "nubar", "kind": "xy", "x": "zzz", "y": "nubar"})
    assert code == 400


def test_wizard_appends_block(studio):
    before = spec_path(studio).read_text()
    code, f = studio.call("POST", "/api/figure", {"dataset": "nubar", "kind": "xy", "size": "col"})
    assert code == 200 and f["ok"], f
    assert f["id"] == "nubar_nubar"
    after = spec_path(studio).read_text()
    assert after.startswith(before)
    assert f["text"] == ("fig nubar_nubar [col]:\n  xy nubar: En -> nubar\n    by: series\n"
                         "  caption: Mean multiplicity against incident neutron energy.")
    assert f["outputs"]["paper"]["png"].endswith("nubar_nubar.png")
    code, f2 = studio.call("POST", "/api/figure", {"id": "nubar", "dataset": "nubar"})
    assert code == 409
    code, gone = studio.call("DELETE", "/api/figure/nubar_nubar")
    assert code == 200 and gone["ok"]
    assert spec_path(studio).read_text() == before
    assert (spec_path(studio).parent / "project.figs.bak").exists()


def test_external_change_pushes_files_and_build(studio):
    p = spec_path(studio)
    time.sleep(0.3)
    p.write_text(p.read_text().replace("Mean multiplicity", "Mean outside multiplicity"))
    studio.wait_for(lambda e: e[0] == "files" and "figs/project.figs" in e[1]["paths"], 30)
    ev = studio.wait_for(lambda e: e[0] == "build", 60)
    assert {"figures", "stamp", "ok", "diagnostics"} <= set(ev[1])


def test_data_wipe_and_regenerate_settles(studio):
    data = spec_path(studio).parent / "data"
    saved = {p.name: p.read_bytes() for p in data.iterdir() if p.is_file()}
    pdf = spec_path(studio).parent / "out" / "paper" / "nubar.pdf"
    assert pdf.exists()
    n = len(studio.events)
    time.sleep(0.3)
    shutil.rmtree(data)
    time.sleep(0.6)
    data.mkdir()
    for name, raw in saved.items():
        (data / name).write_bytes(raw)
        time.sleep(0.1)
    ev = studio.wait_for(lambda e: e[0] == "build" and studio.events.index(e) >= n, 60)
    settle(studio.st)
    time.sleep(1.5)
    settle(studio.st)
    builds = [e for e in studio.events[n:] if e[0] == "build"]
    assert builds and ev in builds
    for _, b in builds:
        assert not [d for d in b["diagnostics"] if "no dataset" in d["message"]], b
        assert not b["failed"]
    assert pdf.exists()
    code, d = studio.call("GET", "/api/figure/nubar")
    assert not [x for x in d.get("diagnostics", []) if "no dataset" in x["message"]]


def test_missing_dataset_keeps_last_render_then_reports(studio):
    data = spec_path(studio).parent / "data"
    pdf = spec_path(studio).parent / "out" / "paper" / "nubar.pdf"
    n = len(studio.events)
    time.sleep(0.3)
    for p in data.glob("nubar.*"):
        p.unlink()
    deadline = time.time() + 60
    while time.time() < deadline:
        code, d = studio.call("GET", "/api/figure/nubar")
        if any("no dataset" in x["message"] for x in d.get("diagnostics", [])):
            break
        time.sleep(0.2)
    else:
        raise AssertionError(studio.events[n:])
    assert pdf.exists()


FREYA = Path(__file__).resolve().parents[1] / "parity" / "freya"


@pytest.fixture(scope="module")
def freya():
    if not (FREYA / "figs" / "data" / "event_10383_fragments.parquet").exists():
        pytest.skip("freya parity data not generated")
    return Studio(FREYA, token="t", watch=False)


def resolve_at(st, needle, word, method="GET"):
    from figgleton.studio import api
    lines = st.project.spec_path.read_text().split("\n")
    n = next(i for i, line in enumerate(lines) if needle in line)
    m = re.compile(r"(?<![\w.])" + re.escape(word) + r"(?![\w])").search(lines[n], lines[n].index(needle))
    col = m.start() + 1
    if method == "POST":
        code, got = api.route(st, "POST", "/api/resolve", {}, {"text": "\n".join(lines), "line": n + 1, "col": col})
    else:
        code, got = api.route(st, "GET", "/api/resolve", {"path": "figs/project.figs", "line": str(n + 1),
                                                         "col": str(col)}, {})
    assert code == 200
    return got


def style_line(needle):
    lines = (FREYA / "figs" / "style.py").read_text().split("\n")
    return next(i for i, line in enumerate(lines) if needle in line) + 1


def test_resolve_dataset_column_figure(freya):
    got = resolve_at(freya, "data: event_10383_fragments", "event_10383_fragments")
    assert got["kind"] == "dataset" and got["dataset"] == "event_10383_fragments"
    assert got["start"] < got["end"]
    got = resolve_at(freya, "strip nubar_ratio: system -> ratio", "ratio", "POST")
    assert got == dict(got, kind="column", dataset="nubar_ratio", column="ratio")
    got = resolve_at(freya, "strip nubar_ratio: system -> ratio", "nubar_ratio")
    assert got["kind"] == "dataset" and got["dataset"] == "nubar_ratio"
    assert resolve_at(freya, "fig event_strip", "event_strip")["figure"] == "event_strip"


def test_resolve_series_quantity_token(freya):
    lines = freya.project.spec_path.read_text().split("\n")
    got = resolve_at(freya, "  v3.0 = ours", "v3.0")
    assert got["kind"] == "series" and got["path"] == "figs/project.figs"
    assert lines[got["line"] - 1].strip().startswith("v3.0 =")
    got = resolve_at(freya, "energy = $E_n$", "energy")
    assert got["kind"] == "quantity" and lines[got["line"] - 1].strip().startswith("energy =")
    got = resolve_at(freya, "color=tkemean", "tkemean")
    assert got == dict(got, kind="token", path="figs/style.py", line=style_line("tokens(tkemean="))
    assert "readonly" not in got


def test_resolve_glyph_stage_kind(freya):
    got = resolve_at(freya, "glyph: g_S1 at", "g_S1")
    assert got == dict(got, kind="glyph", path="figs/style.py", line=style_line('"g_S1"'))
    got = resolve_at(freya, "flow: formation", "deexcite")
    assert got == dict(got, kind="stage", path="figs/style.py", line=style_line('stage("deexcite")'))
    got = resolve_at(freya, "flow: formation", "flow")
    assert got["kind"] == "kind" and got["readonly"] is True and got["label"] == "figgleton/diagram/flow.py"
    assert "class FlowKind" in got["text"].split("\n")[got["line"] - 1]
    got = resolve_at(freya, "    by: series", "series")
    assert got["kind"] == "column" and got["column"] == "series"


def test_resolve_pack_word_and_misses(freya):
    from figgleton.studio import api
    code, got = api.route(freya, "GET", "/api/resolve", {"word": "vertex", "field": "glyph"}, {})
    assert code == 200 and got["kind"] == "glyph" and got["readonly"] is True
    assert got["label"] == "figgleton/packs/nuclear.py"
    assert 'glyph("vertex")' in got["text"].split("\n")[got["line"] - 1]
    code, got = api.route(freya, "GET", "/api/resolve", {"word": "nuclides"}, {})
    assert got == dict(got, kind="kind", path="figs/style.py", line=style_line('kind("nuclides"'))
    code, got = api.route(freya, "GET", "/api/resolve", {"word": "ink", "field": "color"}, {})
    assert got["kind"] == "token" and got["readonly"] and got["label"] == "figgleton/style/tokens.py"
    assert resolve_at(freya, 'captions: "formation"', "formation")["kind"] is None
    assert resolve_at(freya, "widths: 1.75", "1.75")["kind"] is None
    assert resolve_at(freya, "    data: event_10383_fragments", "data")["kind"] is None


def test_resolve_route_over_http(studio):
    code, got = studio.call("GET", "/api/resolve?word=nubar")
    assert code == 200 and got["kind"] == "dataset"
    code, got = studio.call("POST", "/api/resolve", {"text": "fig x:\n  xy nubar: En -> nubar\n", "line": 2, "col": 13})
    assert code == 200 and got["kind"] == "column" and got["column"] == "En"
    code, got = studio.call("GET", "/api/resolve?word=nubar", token=False)
    assert code == 403


def drain_events(q, until, timeout=120):
    got = []
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            item = q.get(timeout=0.5)
        except Exception:
            continue
        if item is None:
            break
        got.append(item)
        if until(got):
            return got
    raise AssertionError(f"events never settled: {got}")


def test_startup_build_prioritizes_focus_and_reports_progress(made, tmp_path):
    root = tmp_path / "fx"
    shutil.copytree(made, root, ignore=shutil.ignore_patterns("out", "__pycache__"))
    st = Studio(root, media="paper,slides", jobs=1, watch=False, warm=False)
    srv = start(st, 0, build_first=False)
    try:
        assert st.set_focus("nubar_pair", "slides") == {"figure": "nubar_pair", "medium": "slides", "stale": []}
        q = st.bus.subscribe()
        st.request_build(None)
        got = drain_events(q, lambda evs: any(e == "build" and not d.get("partial") for e, d in evs))
        order = [(d["figures"][0], d["media"][0]) for e, d in got if e == "build" and d.get("partial")]
        assert order == [("nubar_pair", "slides"), ("nubar_pair", "paper"), ("nubar", "slides"), ("nubar", "paper")]
        prog = [d for e, d in got if e == "progress"]
        assert prog and prog[0]["total"] == 4 and prog[0]["done"] == 0
        assert [p["done"] for p in prog if p["current"] is None][-1] == 4 and prog[-1]["total"] == 4
        assert "nubar" in prog[0]["stale"] and prog[0]["stale"]["nubar"] == ["paper", "slides"]
        assert st.stale == {} and st.progress["done"] == st.progress["total"] == 4
        assert st.set_focus("nubar", "paper")["stale"] == []
        q2 = st.bus.subscribe()
        st.request_build(None)
        settle(st)
        quiet = []
        while not q2.empty():
            quiet.append(q2.get_nowait())
        assert not [d for e, d in quiet if e == "build" and d.get("partial")]
        assert not [d for e, d in quiet if e == "progress" and d["total"]]
    finally:
        srv.shutdown()


def test_focus_route_and_stale_payload(studio):
    code, got = studio.call("POST", "/api/focus", {"figure": "nubar", "medium": "paper"})
    assert code == 200 and got == {"figure": "nubar", "medium": "paper", "stale": []}
    code, got = studio.call("POST", "/api/focus", {"figure": "nope", "medium": "paper"})
    assert code == 200 and got["figure"] is None
    code, f = studio.call("GET", "/api/figure/nubar")
    assert f["stale"] == []
    code, p = studio.call("GET", "/api/project")
    assert p["progress"]["done"] == p["progress"]["total"] and p["stale"] == {}


def test_page_progress_indicator_and_katex_vendored(studio):
    static = Path(__file__).resolve().parents[1] / "src" / "figgleton" / "studio" / "static"
    html = (static / "index.html").read_text()
    assert 'id="progress"' in html and "/static/vendor/katex/katex.min.js" in html
    js = (static / "studio.js").read_text()
    assert '"rebuilding "' in js and '"/api/focus"' in js and '"progress"' in js
    assert (static / "vendor" / "katex" / "LICENSE").is_file()
    for p in static.rglob("*"):
        if p.is_file() and "vendor" not in p.relative_to(static).parts and p.suffix in (".js", ".css", ".html"):
            assert all(b < 128 for b in p.read_bytes()), p
    with urllib.request.urlopen(studio.base + "/static/vendor/katex/fonts/KaTeX_Main-Regular.woff2", timeout=5) as r:
        assert r.status == 200 and r.headers["Content-Type"] == "font/woff2"


def test_put_unchanged_figure_is_noop(studio):
    code, f = studio.call("GET", "/api/figure/nubar")
    path = spec_path(studio)
    before = path.stat().st_mtime_ns
    stamp = studio.st.stamp
    n = len(studio.events)
    t0 = time.time()
    code, got = studio.call("PUT", "/api/figure/nubar?media=paper&preview=paper", {"text": f["text"]})
    assert code == 200 and got["ok"] and got.get("unchanged") is True and got["id"] == "nubar"
    assert time.time() - t0 < 1.0
    time.sleep(0.3)
    assert path.stat().st_mtime_ns == before and studio.st.stamp == stamp and studio.st.builder.idle()
    assert not [e for e, _ in studio.events[n:] if e in ("build", "preview")]


HEX_JS = r"""
global.window = global;
require("vm").runInThisContext(require("fs").readFileSync(process.argv[2], "utf8"));
const FE = window.FigEditor;
const figs = FE.highlight("figs", ["  tint: #EFECE3   # note", "  x: 1 # c", "# top", "  ink: #12345",
  "    color: \"#882B4E\""], new Set(["xy"]));
const py = FE.highlight("py", ["INK = \"#882B4E\"  # x"]);
console.log(JSON.stringify({ figs, py }));
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_editor_hex_colours_are_values_with_swatches(tmp_path):
    from figgleton.spec.parser import strip_comment
    script = tmp_path / "hex.js"
    script.write_text(HEX_JS)
    ed = Path(__file__).resolve().parents[1] / "src" / "figgleton" / "studio" / "static" / "editor.js"
    r = subprocess.run(["node", str(script), str(ed)], capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    got = json.loads(r.stdout)
    tint, num, top, bad, quoted = got["figs"]
    assert '<span class="t-hex sw" style="--sw:#EFECE3">#EFECE3</span>' in tint
    assert '<span class="t-c"># note</span>' in tint and "t-c\">#EFECE3" not in tint
    assert '<span class="t-c"># c</span>' in num and top == '<span class="t-c"># top</span>'
    assert '<span class="t-hex">#12345</span>' in bad and "t-c" not in bad
    assert 'class="t-hex sw over" style="--sw:#882B4E"' in quoted
    assert 'class="t-hex sw over" style="--sw:#882B4E"' in got["py"][0] and '<span class="t-c"># x</span>' in got["py"][0]
    assert strip_comment("  tint: #EFECE3   # note") == "  tint: #EFECE3"
    assert strip_comment("  ink: #12345") == "  ink: #12345"
