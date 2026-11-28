from __future__ import annotations

import json
import os
import sys
import threading
import time
import traceback
from typing import Any, BinaryIO

from .analysis import Analyzer, from_utf16, split_lines, uri_to_path

DEFAULT_PORT = 4747
PREVIEW_COMMAND = "figgleton.previewUrl"


def read_message(stream: BinaryIO) -> dict | None:
    length = None
    while True:
        line = stream.readline()
        if not line:
            return None
        line = line.strip()
        if not line:
            if length is None:
                continue
            break
        name, _, value = line.decode("ascii", "replace").partition(":")
        if name.strip().lower() == "content-length":
            length = int(value.strip())
    body = stream.read(length)
    if len(body) < length:
        return None
    return json.loads(body.decode("utf-8"))


def frame(msg: dict) -> bytes:
    body = json.dumps(msg, ensure_ascii=False).encode("utf-8")
    return b"Content-Length: " + str(len(body)).encode("ascii") + b"\r\n\r\n" + body


class Server:
    def __init__(self, rin: BinaryIO, wout: BinaryIO) -> None:
        self.rin, self.wout = rin, wout
        self.write_lock = threading.Lock()
        self.docs: dict[str, tuple[int, str]] = {}
        self.analyzer = Analyzer()
        self.port = int(os.environ.get("FIGGLETON_PREVIEW_PORT", DEFAULT_PORT))
        self.host = "localhost"
        self.media: tuple[str, ...] = ("paper", "slides")
        self.debounce = 0.3
        self.cond = threading.Condition()
        self.pending: dict[str, float] = {}
        self.running = True
        self.shutdown_requested = False
        self.worker = threading.Thread(target=self.work, daemon=True)

    def send(self, msg: dict) -> None:
        data = frame(msg)
        with self.write_lock:
            self.wout.write(data)
            self.wout.flush()

    def notify(self, method: str, params: Any) -> None:
        self.send({"jsonrpc": "2.0", "method": method, "params": params})

    def log(self, text: str) -> None:
        self.notify("window/logMessage", {"type": 3, "message": text})

    def serve(self) -> int:
        self.worker.start()
        while self.running:
            try:
                msg = read_message(self.rin)
            except (ValueError, json.JSONDecodeError) as exc:
                self.log(f"figgleton lsp: bad message: {exc}")
                continue
            if msg is None:
                break
            self.dispatch(msg)
        with self.cond:
            self.running = False
            self.cond.notify_all()
        return 0 if self.shutdown_requested else 1

    def dispatch(self, msg: dict) -> None:
        method = msg.get("method")
        mid = msg.get("id")
        params = msg.get("params") or {}
        if method is None:
            return
        handler = getattr(self, "on_" + method.replace("/", "_").replace("$", "S"), None)
        if handler is None:
            if mid is not None:
                self.send({"jsonrpc": "2.0", "id": mid,
                           "error": {"code": -32601, "message": f"method not found: {method}"}})
            return
        try:
            result = handler(params)
        except Exception as exc:
            if mid is not None:
                self.send({"jsonrpc": "2.0", "id": mid, "error": {
                    "code": -32603, "message": f"{type(exc).__name__}: {exc}",
                    "data": traceback.format_exc()}})
            else:
                self.log(f"figgleton lsp: {method}: {type(exc).__name__}: {exc}")
            return
        if mid is not None:
            self.send({"jsonrpc": "2.0", "id": mid, "result": result})

    def configure(self, opts: dict | None) -> None:
        if not isinstance(opts, dict):
            return
        if opts.get("previewPort"):
            self.port = int(opts["previewPort"])
        if opts.get("previewHost"):
            self.host = str(opts["previewHost"])
        if opts.get("media"):
            m = opts["media"]
            self.media = tuple(m.split(",") if isinstance(m, str) else m)
        if opts.get("debounce") is not None:
            self.debounce = float(opts["debounce"])

    def on_initialize(self, params: dict) -> dict:
        self.configure(params.get("initializationOptions"))
        return {
            "capabilities": {
                "textDocumentSync": {"openClose": True, "change": 1, "save": {"includeText": False}},
                "completionProvider": {"triggerCharacters": [" ", ":", "[", ",", ">", "="],
                                       "resolveProvider": False},
                "hoverProvider": True,
                "documentSymbolProvider": True,
                "executeCommandProvider": {"commands": [PREVIEW_COMMAND]},
            },
            "serverInfo": {"name": "figgleton", "version": "0.1.0"},
        }

    def on_initialized(self, params: dict) -> None:
        return None

    def on_shutdown(self, params: dict) -> None:
        self.shutdown_requested = True
        return None

    def on_exit(self, params: dict) -> None:
        self.running = False

    def on_SCancelRequest(self, params: dict) -> None:
        return None

    def on_SsetTrace(self, params: dict) -> None:
        return None

    def on_workspace_didChangeConfiguration(self, params: dict) -> None:
        settings = params.get("settings") or {}
        self.configure(settings.get("figgleton", settings) if isinstance(settings, dict) else None)
        for uri in list(self.docs):
            self.schedule(uri, 0.0)

    def on_workspace_didChangeWatchedFiles(self, params: dict) -> None:
        for uri in list(self.docs):
            self.schedule(uri, 0.0)

    def on_textDocument_didOpen(self, params: dict) -> None:
        td = params["textDocument"]
        self.docs[td["uri"]] = (td.get("version", 0), td.get("text", ""))
        self.schedule(td["uri"], 0.0)

    def on_textDocument_didChange(self, params: dict) -> None:
        td = params["textDocument"]
        uri = td["uri"]
        _, text = self.docs.get(uri, (0, ""))
        for ch in params.get("contentChanges", []):
            text = apply_change(text, ch)
        self.docs[uri] = (td.get("version", 0), text)
        self.schedule(uri, self.debounce)

    def on_textDocument_didSave(self, params: dict) -> None:
        uri = params["textDocument"]["uri"]
        if params.get("text") is not None:
            v, _ = self.docs.get(uri, (0, ""))
            self.docs[uri] = (v, params["text"])
        self.schedule(uri, 0.0)

    def on_textDocument_didClose(self, params: dict) -> None:
        uri = params["textDocument"]["uri"]
        self.docs.pop(uri, None)
        with self.cond:
            self.pending.pop(uri, None)
        self.notify("textDocument/publishDiagnostics", {"uri": uri, "diagnostics": []})

    def position(self, params: dict) -> tuple[str, str, int, int]:
        uri = params["textDocument"]["uri"]
        text = self.docs.get(uri, (0, ""))[1]
        pos = params.get("position") or {"line": 0, "character": 0}
        lines = split_lines(text)
        n = int(pos.get("line", 0))
        line = lines[n] if 0 <= n < len(lines) else ""
        return uri, text, n, from_utf16(line, int(pos.get("character", 0)))

    def on_textDocument_completion(self, params: dict) -> dict:
        uri, text, n, char = self.position(params)
        items = self.analyzer.complete(text, uri_to_path(uri), n, char)
        return {"isIncomplete": False, "items": items}

    def on_textDocument_hover(self, params: dict) -> dict | None:
        uri, text, n, char = self.position(params)
        return self.analyzer.hover(text, uri_to_path(uri), n, char)

    def on_textDocument_documentSymbol(self, params: dict) -> list:
        uri = params["textDocument"]["uri"]
        return self.analyzer.symbols(self.docs.get(uri, (0, ""))[1], uri_to_path(uri))

    def preview(self, params: dict) -> dict:
        uri, text, n, _ = self.position(params)
        figure = self.analyzer.figure_at(text, n)
        base = f"http://{self.host}:{self.port}"
        url = f"{base}/panel?fig={figure}" if figure else f"{base}/"
        path = uri_to_path(uri)
        return {"figure": figure, "url": url, "base": base, "port": self.port,
                "spec": str(path) if path else None}

    def on_figgleton_preview(self, params: dict) -> dict:
        return self.preview(params)

    def on_workspace_executeCommand(self, params: dict) -> Any:
        if params.get("command") != PREVIEW_COMMAND:
            raise ValueError(f"unknown command {params.get('command')!r}")
        args = params.get("arguments") or []
        uri = args[0] if args else ""
        pos = args[1] if len(args) > 1 else {"line": 0, "character": 0}
        if isinstance(uri, dict):
            return self.preview(uri)
        return self.preview({"textDocument": {"uri": uri}, "position": pos})

    def schedule(self, uri: str, delay: float) -> None:
        with self.cond:
            self.pending[uri] = time.monotonic() + delay
            self.cond.notify_all()

    def work(self) -> None:
        while True:
            with self.cond:
                while self.running:
                    now = time.monotonic()
                    due = [u for u, t in self.pending.items() if t <= now]
                    if due:
                        uri = due[0]
                        self.pending.pop(uri)
                        break
                    timeout = min(self.pending.values()) - now if self.pending else None
                    self.cond.wait(timeout)
                if not self.running:
                    return
            entry = self.docs.get(uri)
            if entry is None:
                continue
            version, text = entry
            try:
                diags = self.analyzer.diagnostics(text, uri_to_path(uri), self.media)
            except Exception as exc:
                self.log(f"figgleton lsp: diagnostics failed: {type(exc).__name__}: {exc}")
                continue
            current = self.docs.get(uri)
            if current is None or current[0] != version or uri in self.pending:
                continue
            self.notify("textDocument/publishDiagnostics", {"uri": uri, "version": version, "diagnostics": diags})


def apply_change(text: str, ch: dict) -> str:
    rng = ch.get("range")
    if not rng:
        return ch.get("text", "")
    lines = text.split("\n")

    def offset(pos: dict) -> int:
        n = min(int(pos["line"]), len(lines))
        before = sum(len(x) + 1 for x in lines[:n])
        line = lines[n] if n < len(lines) else ""
        return before + from_utf16(line, int(pos["character"]))

    a, b = offset(rng["start"]), offset(rng["end"])
    return text[:a] + ch.get("text", "") + text[b:]


def main() -> int:
    server = Server(sys.stdin.buffer, sys.stdout.buffer)
    sys.stdout = sys.stderr
    return server.serve()
