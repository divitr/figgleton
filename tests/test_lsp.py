import json
import queue
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from figgleton.data.store import save
from figgleton.lsp.server import frame, read_message

ROOT = Path(__file__).resolve().parents[1]
FREYA = ROOT / "parity" / "freya" / "figs" / "project.figs"
EDITORS = ROOT / "editors"


class Client:
    def __init__(self) -> None:
        self.proc = subprocess.Popen([sys.executable, "-m", "figgleton.cli", "lsp"], cwd=ROOT,
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.inbox: queue.Queue = queue.Queue()
        self.notes: list[dict] = []
        self.next_id = 0
        threading.Thread(target=self.pump, daemon=True).start()

    def pump(self) -> None:
        while True:
            msg = read_message(self.proc.stdout)
            if msg is None:
                return
            self.inbox.put(msg)

    def send(self, msg: dict) -> None:
        self.proc.stdin.write(frame(dict(jsonrpc="2.0", **msg)))
        self.proc.stdin.flush()

    def notify(self, method: str, params: dict) -> None:
        self.send({"method": method, "params": params})

    def take(self, pred, timeout: float = 60.0) -> dict:
        for m in self.notes:
            if pred(m):
                self.notes.remove(m)
                return m
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                m = self.inbox.get(timeout=end - time.monotonic())
            except queue.Empty:
                break
            if pred(m):
                return m
            self.notes.append(m)
        raise AssertionError("timed out waiting for message")

    def request(self, method: str, params: dict):
        self.next_id += 1
        mid = self.next_id
        self.send({"id": mid, "method": method, "params": params})
        msg = self.take(lambda m: m.get("id") == mid and "method" not in m)
        assert "error" not in msg, msg.get("error")
        return msg["result"]

    def diagnostics(self, uri: str) -> list[dict]:
        m = self.take(lambda m: m.get("method") == "textDocument/publishDiagnostics"
                      and m["params"]["uri"] == uri)
        return m["params"]["diagnostics"]

    def open(self, path: Path, text: str | None = None) -> str:
        uri = path.resolve().as_uri()
        self.notify("textDocument/didOpen", {"textDocument": {
            "uri": uri, "languageId": "figs", "version": 1,
            "text": path.read_text(encoding="utf-8") if text is None else text}})
        return uri

    def close(self) -> int:
        self.request("shutdown", {})
        self.notify("exit", {})
        return self.proc.wait(timeout=20)


@pytest.fixture(scope="module")
def client():
    c = Client()
    res = c.request("initialize", {"processId": None, "rootUri": ROOT.as_uri(), "capabilities": {},
                                   "initializationOptions": {"debounce": 0, "previewPort": 5151}})
    assert res["capabilities"]["hoverProvider"] is True
    assert "[" in res["capabilities"]["completionProvider"]["triggerCharacters"]
    c.notify("initialized", {})
    yield c
    if c.proc.poll() is None:
        c.proc.kill()


def labels(client, uri: str, line: int, char: int) -> list[str]:
    res = client.request("textDocument/completion", {"textDocument": {"uri": uri},
                                                     "position": {"line": line, "character": char}})
    return [i["label"] for i in res["items"]]


def find_line(text: str, needle: str) -> int:
    for i, line in enumerate(text.split("\n")):
        if line.startswith(needle):
            return i
    raise AssertionError(needle)


def test_parity_spec_diagnostics(client):
    text = FREYA.read_text(encoding="utf-8")
    uri = client.open(FREYA)
    diags = client.diagnostics(uri)
    parse_errors = [d for d in diags if d["severity"] == 1 and ("cannot read" in d["message"] or
                                                               "unterminated" in d["message"])]
    assert not parse_errors, parse_errors
    n = find_line(text, "    by: series")
    edited = text.replace("    by: series\n", "    by: series\n    bogusfield: 1\n", 1)
    client.notify("textDocument/didChange", {"textDocument": {"uri": uri, "version": 2},
                                             "contentChanges": [{"text": edited}]})
    diags = client.diagnostics(uri)
    hit = [d for d in diags if "bogusfield" in d["message"]]
    assert hit and hit[0]["range"]["start"]["line"] == n + 1
    assert hit[0]["severity"] == 2
    client.notify("textDocument/didChange", {"textDocument": {"uri": uri, "version": 3},
                                             "contentChanges": [{"text": text}]})
    client.diagnostics(uri)


def test_broken_spec_diagnostics(client, tmp_path):
    figs = tmp_path / "figs"
    save("pts", {"x": [1.0, 2.0, 3.0], "y": [2.0, 4.0, 9.0]}, root=figs / "data")
    spec = figs / "project.figs"
    spec.write_text("\n".join([
        "style: 2026.1",
        "",
        "fig good [wide]:",
        "  xy pts: x -> y",
        "",
        "fig bad:",
        "  xy pts x -> y",
        "  xy nope: x -> y",
        "    label: \"unterminated",
        "",
    ]), encoding="utf-8")
    uri = client.open(spec)
    diags = client.diagnostics(uri)
    by_line = {}
    for d in diags:
        by_line.setdefault(d["range"]["start"]["line"], []).append(d)
    assert any("cannot read line" in d["message"] and d["severity"] == 1 for d in by_line[6])
    assert any("no dataset named 'nope'" in d["message"] for d in by_line[7])
    assert any("unterminated" in d["message"] for d in by_line[8])
    assert 2 not in by_line and 3 not in by_line
    first = by_line[6][0]["range"]
    assert first["start"]["character"] == 2 and first["end"]["character"] == len("  xy pts x -> y")


def test_completion_positions(client):
    text = FREYA.read_text(encoding="utf-8")
    uri = client.open(FREYA)
    client.diagnostics(uri)
    head = find_line(text, "  strip nubar_ratio: system -> ratio")
    top = labels(client, uri, head - 1, 0)
    assert "fig" in top and "series" in top and "quantities" in top
    kinds = labels(client, uri, head, 2)
    assert "xy" in kinds and "share" in kinds
    assert "nubar_ratio" in labels(client, uri, head, len("  strip "))
    cols = labels(client, uri, head, len("  strip nubar_ratio: s"))
    assert "system" in cols and "ratio" in cols
    after = labels(client, uri, head, len("  strip nubar_ratio: system -> ratio"))
    assert "logy" in after
    fields = labels(client, uri, head + 1, 4)
    assert "by" in fields and "ylim" in fields and "logx" in fields
    assert "series" in labels(client, uri, head + 1, len("    by: "))
    typed = text.replace("    by: series\n", "    by: series\n    ylim[\n", 1)
    scratch = client.open(FREYA.with_name("typing.figs"), typed)
    client.diagnostics(scratch)
    qual = labels(client, scratch, head + 2, len("    ylim["))
    assert "slides" in qual and "paper" in qual
    ref = find_line(text, "    reference: y = 1")
    assert "identity" in labels(client, uri, ref, len("    reference: "))
    cols_line = find_line(text, "    cols: system = u235_induced")
    lv = labels(client, uri, cols_line, len("    cols: system = "))
    assert "u238_induced" in lv
    data_line = find_line(text, "    data: mean_energy_model, mean_energy_measured")
    assert "tke_model" in labels(client, uri, data_line, len("    data: "))
    key_line = find_line(text, "    key: upper left")
    assert "upper right" in labels(client, uri, key_line, len("    key: "))
    reveal = find_line(text, "  reveal: none, v2.0.2, v3.0")
    rv = labels(client, uri, reveal, len("  reveal: "))
    assert "v3.0" in rv and "none" in rv
    role = find_line(text, "  v3.0 = ours")
    assert "prior" in labels(client, uri, role, len("  v3.0 = "))


def test_hover_symbols_preview(client):
    text = FREYA.read_text(encoding="utf-8")
    uri = client.open(FREYA)
    client.diagnostics(uri)
    head = find_line(text, "  strip nubar_ratio: system -> ratio")

    def hover(line: int, char: int) -> str:
        res = client.request("textDocument/hover", {"textDocument": {"uri": uri},
                                                    "position": {"line": line, "character": char}})
        return res["contents"]["value"] if res else ""

    h = hover(head, len("  strip nubar_ratio: sy"))
    assert "column" in h and "nubar_ratio" in h and "role: key" in h and "levels:" in h
    energy = find_line(text, "  xy mean_energy_model: energy -> mean_energy")
    h = hover(energy, len("  xy mean_energy_model: en"))
    assert "incident neutron energy" in h and "MeV" in h
    assert "series" in hover(head + 1, 5).lower()
    v3 = find_line(text, "  v3.0 = ours")
    assert "role: ours" in hover(v3, 3)
    syms = client.request("textDocument/documentSymbol", {"textDocument": {"uri": uri}})
    names = {s["name"]: s for s in syms}
    assert "nubar_overview" in names and "energy_overview" in names
    assert names["nubar_overview"]["range"]["start"]["line"] == head - 1
    assert [c["name"] for c in names["energy_overview"]["children"]] == ["xy mean_energy_model", "xy tke_model"]
    res = client.request("figgleton/preview", {"textDocument": {"uri": uri},
                                               "position": {"line": energy + 3, "character": 4}})
    assert res["figure"] == "energy_overview"
    assert res["url"] == "http://localhost:5151/panel?fig=energy_overview"
    res = client.request("workspace/executeCommand", {"command": "figgleton.previewUrl",
                                                      "arguments": [uri, {"line": head, "character": 0}]})
    assert res["figure"] == "nubar_overview"


def test_shutdown_exit():
    c = Client()
    c.request("initialize", {"processId": None, "capabilities": {}})
    assert c.close() == 0


def scopes(node, out: set) -> set:
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "name" and isinstance(v, str):
                out.add(v)
            elif k in ("match", "begin", "end"):
                re.compile(v.replace("\\h", "[0-9A-Fa-f]"))
            scopes(v, out)
    elif isinstance(node, list):
        for v in node:
            scopes(v, out)
    return out


def test_editor_packages_valid():
    vs = EDITORS / "vscode"
    pkg = json.loads((vs / "package.json").read_text())
    assert pkg["contributes"]["languages"][0]["id"] == "figs"
    assert ".figs" in pkg["contributes"]["languages"][0]["extensions"]
    json.loads((vs / "language-configuration.json").read_text())
    grammar = json.loads((vs / "syntaxes" / "figs.tmLanguage.json").read_text())
    assert grammar["scopeName"] == "source.figs"
    a = scopes(grammar, set())
    pulsar = EDITORS / "pulsar"
    json.loads((pulsar / "package.json").read_text())
    cson = json.loads((pulsar / "grammars" / "figs.cson").read_text())
    assert cson["scopeName"] == "source.figs" and "figs" in cson["fileTypes"]
    b = scopes(cson, set())
    assert a == b
    assert {"comment.line.number-sign.figs", "keyword.operator.arrow.figs", "string.quoted.double.figs"} <= a
    assert (vs / "extension.js").exists() and (pulsar / "lib" / "main.js").exists()
