from __future__ import annotations

import json
import mimetypes
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from ..build.engine import Result, diag_from_dict, owner_of, owners
from ..build.project import Project, open_project
from ..spec.values import unquote as unquote_value
from ..style.venues import venue

STATIC = Path(__file__).parent / "static"
DEFAULT_VENUES = {"paper": "article", "slides": "beamer", "web": "web", "poster": "poster", "png": "png"}
IMAGE = {"paper": ("png", "svg"), "slides": ("png", "svg"), "web": ("svg", "png"), "poster": ("png", "pdf"),
         "png": ("png",)}
HEARTBEAT = 15.0


def diag_json(d) -> dict:
    out = {"level": d.level, "message": d.message, "hint": d.hint}
    if d.span is not None:
        out["line"] = d.span.line
        out["file"] = Path(d.span.file).name
    return out


def mentioned(message: str, ids: list[str]) -> str | None:
    for fid in sorted(ids, key=len, reverse=True):
        if message.startswith(fid) and message[len(fid):len(fid) + 1] in (" ", ":", "/", ""):
            return fid
    return None


class Preview:
    def __init__(self, path=None, project: Project | None = None) -> None:
        self.path = path
        self.project = project or open_project(path)
        self.version = 0
        self.diagnostics: list | None = None
        self.cond = threading.Condition()
        self.closed = threading.Event()
        self.stamp = self.manifest_stamp()

    @property
    def out(self) -> Path:
        return self.project.out

    def manifest_stamp(self) -> int:
        try:
            return (self.out / "manifest.json").stat().st_mtime_ns
        except OSError:
            return 0

    def notify(self, res: Result | None = None) -> None:
        try:
            self.project = open_project(self.project.spec_path)
        except Exception as exc:
            print(f"preview: {exc}", file=sys.stderr)
        with self.cond:
            if res is not None:
                self.diagnostics = list(res.diagnostics)
            self.stamp = self.manifest_stamp()
            self.version += 1
            self.cond.notify_all()

    def poll(self, interval: float = 0.5) -> None:
        while not self.closed.wait(interval):
            if self.manifest_stamp() != self.stamp:
                self.notify(None)

    def wait(self, seen: int, timeout: float) -> int:
        with self.cond:
            if self.version == seen and not self.closed.is_set():
                self.cond.wait(timeout)
            return self.version

    def close(self) -> None:
        self.closed.set()
        with self.cond:
            self.cond.notify_all()

    def venues(self) -> dict:
        out = {}
        for m, default in DEFAULT_VENUES.items():
            spec = self.project.venue(m) or default
            try:
                v = venue(spec)
            except ValueError:
                v = venue(default)
            out[m] = {"spec": spec, "name": v.name, "width": round(v.wide, 4), "col": round(v.col, 4),
                      "canvas": list(v.canvas) if v.canvas else None}
        return out

    def stored_diagnostics(self) -> list:
        try:
            entries = json.loads((self.out / "manifest.json").read_text(encoding="utf-8")).get("entries", {})
        except (OSError, ValueError):
            return []
        out = []
        for key in sorted(entries):
            out.extend(diag_from_dict(d) for d in entries[key].get("diagnostics", []))
        return out

    def grouped(self) -> tuple[dict[str, list[dict]], list[dict]]:
        diags = self.diagnostics if self.diagnostics is not None else self.stored_diagnostics()
        diags = list(diags) + [d for d in self.project.diagnostics if d not in diags]
        ranges = owners(self.project)
        by: dict[str, list[dict]] = {}
        loose = []
        seen = set()
        for d in diags:
            k = (d.level, d.message, d.span)
            if k in seen or d.level == "info":
                continue
            seen.add(k)
            fid = owner_of(d, ranges, self.project.spec_path)
            if fid is None:
                fid = mentioned(d.message, [f.id for f in self.project.spec.figures])
            if fid is None:
                loose.append(diag_json(d))
            else:
                by.setdefault(fid, []).append(diag_json(d))
        return by, loose

    def outputs(self, medium: str) -> dict[str, list[dict]]:
        folder = self.out / medium
        got: dict[str, list[dict]] = {}
        if not folder.is_dir():
            return got
        for p in sorted(folder.glob("*.json")):
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if not isinstance(d, dict) or "figure" not in d:
                continue
            got.setdefault(d["figure"], []).append(self.entry(d, medium))
        return got

    def url(self, medium: str, name: str) -> str | None:
        for ext in IMAGE.get(medium, ("png",)):
            if (self.out / medium / f"{name}.{ext}").exists():
                return f"/out/{medium}/{name}.{ext}?v={self.version}"
        return None

    def entry(self, d: dict, medium: str) -> dict:
        name = d.get("name") or d["figure"]
        steps = d.get("steps") or []
        n = len(steps) if len(steps) > 1 else 0
        out = {"name": name, "variant": d.get("variant"), "size": d.get("size"), "grid": d.get("grid"),
               "panels": len(d.get("panels") or []), "caption": d.get("caption"), "image": self.url(medium, name),
               "steps": [self.url(medium, f"{name}_{k}") for k in range(1, n + 1)]}
        if medium == "web":
            out["dark"] = self.url(medium, f"{name}_dark")
        return out

    def caption(self, spec) -> str | None:
        fields = [f for f in spec.get("caption") if not f.qualifier]
        if not fields:
            return None
        try:
            return unquote_value(fields[0].raw.strip())
        except Exception:
            return fields[0].raw.strip()

    def state(self) -> dict:
        with self.cond:
            version = self.version
        by, loose = self.grouped()
        media = {m: self.outputs(m) for m in ("paper", "slides", "web", "poster", "png")}
        figures = []
        for spec in self.project.spec.figures:
            outs = {m: media[m].get(spec.id, []) for m in media}
            cap = next((o["caption"] for m in outs for o in outs[m] if o.get("caption")), None)
            figures.append({"id": spec.id, "line": spec.span.line, "flags": list(spec.flags),
                            "caption": cap or self.caption(spec), "outputs": outs,
                            "diagnostics": by.get(spec.id, [])})
        return {"project": self.project.root.name, "spec": str(self.project.spec_path), "version": version,
                "venues": self.venues(), "media": [m for m in media if any(media[m].values())],
                "figures": figures, "diagnostics": loose}


class Handler(BaseHTTPRequestHandler):
    server_version = "figgleton"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args) -> None:
        pass

    @property
    def preview(self) -> Preview:
        return self.server.preview

    def send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_HEAD(self) -> None:
        self.do_GET()

    def do_GET(self) -> None:
        url = urlparse(self.path)
        route = url.path
        try:
            if route in ("/", "/index.html"):
                return self.page("full", None)
            if route == "/panel":
                fid = parse_qs(url.query).get("fig", [None])[0]
                return self.page("panel", fid)
            if route == "/api/state":
                body = json.dumps(self.preview.state(), default=str).encode("utf-8")
                return self.send(200, body, "application/json; charset=utf-8")
            if route == "/events":
                return self.events()
            if route.startswith("/out/"):
                return self.file(unquote(route[len("/out/"):]))
            if route.startswith("/static/"):
                return self.static(unquote(route[len("/static/"):]))
            self.send(404, b"not found", "text/plain; charset=utf-8")
        except (BrokenPipeError, ConnectionResetError):
            pass

    def page(self, mode: str, fid: str | None) -> None:
        html = (STATIC / "index.html").read_text(encoding="utf-8")
        cfg = json.dumps({"mode": mode, "fig": fid})
        html = html.replace("/*CONFIG*/null", cfg)
        self.send(200, html.encode("utf-8"), "text/html; charset=utf-8")

    def safe(self, root: Path, rel: str) -> Path | None:
        root = root.resolve()
        p = (root / rel).resolve()
        if not p.is_relative_to(root) or not p.is_file():
            return None
        return p

    def file(self, rel: str) -> None:
        p = self.safe(self.preview.out, rel)
        if p is None:
            return self.send(404, b"no such output", "text/plain; charset=utf-8")
        ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        self.send(200, p.read_bytes(), ctype)

    def static(self, rel: str) -> None:
        p = self.safe(STATIC, rel)
        if p is None:
            return self.send(404, b"not found", "text/plain; charset=utf-8")
        self.send(200, p.read_bytes(), mimetypes.guess_type(p.name)[0] or "application/octet-stream")

    def events(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "keep-alive")
        self.end_headers()
        pv = self.preview
        seen = pv.version
        self.wfile.write(f"retry: 1000\nevent: hello\ndata: {seen}\n\n".encode())
        self.wfile.flush()
        while not pv.closed.is_set():
            got = pv.wait(seen, HEARTBEAT)
            if pv.closed.is_set():
                break
            if got != seen:
                seen = got
                self.wfile.write(f"event: build\ndata: {got}\n\n".encode())
            else:
                self.wfile.write(b": ping\n\n")
            self.wfile.flush()
        self.close_connection = True


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, addr, preview: Preview) -> None:
        super().__init__(addr, Handler)
        self.preview = preview

    def shutdown(self) -> None:
        self.preview.close()
        super().shutdown()
        self.server_close()

    @property
    def url(self) -> str:
        host, port = self.server_address[:2]
        return f"http://{'localhost' if host in ('127.0.0.1', '0.0.0.0') else host}:{port}/"


def start(preview: Preview, host: str = "127.0.0.1", port: int = 8765, poll: bool = True) -> Server:
    srv = Server((host, port), preview)
    threading.Thread(target=srv.serve_forever, daemon=True, name="figgleton-preview").start()
    if poll:
        threading.Thread(target=preview.poll, daemon=True, name="figgleton-preview-poll").start()
    return srv


def serve(path=None, host: str = "127.0.0.1", port: int = 8765, media=None, build_first: bool = True,
          watch: bool = False, jobs: int | None = None, polling: bool = False, open_browser: bool = False) -> int:
    from ..build import engine
    preview = Preview(path)
    srv = start(preview, host, port)
    print(f"preview {srv.url}", file=sys.stderr)
    if open_browser:
        import webbrowser
        webbrowser.open(srv.url)
    try:
        if watch:
            from ..build.watch import watch as run_watch
            run_watch(preview.project.spec_path, media, on_build=preview.notify, jobs=jobs, polling=polling)
        else:
            if build_first:
                res = engine.build(preview.project, media, jobs=jobs, hooks=False)
                preview.notify(res)
            engine.on_build(preview.notify)
            threading.Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        srv.shutdown()
    return 0
