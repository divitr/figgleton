from __future__ import annotations

import os
import signal
import subprocess
import sys
import threading
from pathlib import Path
from typing import Callable


class Busy(Exception):
    pass


def figgleton_path() -> str:
    import figgleton
    return str(Path(figgleton.__file__).resolve().parents[1])


def environment() -> dict[str, str]:
    env = dict(os.environ)
    src = figgleton_path()
    old = env.get("PYTHONPATH")
    env["PYTHONPATH"] = src + (os.pathsep + old if old else "")
    env["PYTHONUNBUFFERED"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env["MPLBACKEND"] = "Agg"
    return env


class Runner:
    def __init__(self, publish: Callable[[str, dict], None], done: Callable[[str, int, dict], None]) -> None:
        self.publish = publish
        self.done = done
        self.lock = threading.Lock()
        self.proc: subprocess.Popen | None = None
        self.script: str | None = None
        self.stopping = False

    @property
    def active(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def start(self, path: Path, label: str, cwd: Path, args: list[str] | None = None, before: dict | None = None) -> None:
        with self.lock:
            if self.active:
                raise Busy(f"{self.script} is still running")
            cmd = [sys.executable, "-u", str(path), *[str(a) for a in (args or [])]]
            kw = {"start_new_session": True} if os.name == "posix" else {}
            self.proc = subprocess.Popen(cmd, cwd=str(cwd), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                         stdin=subprocess.DEVNULL, env=environment(), **kw)
            self.script = label
            self.stopping = False
            proc = self.proc
        readers = [threading.Thread(target=self.pump, args=(getattr(proc, name), label, name), daemon=True,
                                    name=f"studio-run-{name}")
                   for name in ("stdout", "stderr")]
        for t in readers:
            t.start()
        threading.Thread(target=self.wait, args=(proc, label, readers, before or {}), daemon=True,
                         name="studio-run-wait").start()

    def pump(self, stream, label: str, name: str) -> None:
        try:
            for raw in iter(stream.readline, b""):
                line = raw.decode("utf-8", "replace").rstrip("\r\n")
                self.publish("run", {"script": label, "line": line, "stream": name})
        except (OSError, ValueError):
            pass
        finally:
            try:
                stream.close()
            except OSError:
                pass

    def wait(self, proc: subprocess.Popen, label: str, readers: list[threading.Thread], before: dict) -> None:
        code = proc.wait()
        for t in readers:
            t.join(5)
        stopped = self.stopping
        self.publish("runend", {"script": label, "code": code, "stopped": stopped})
        with self.lock:
            if self.proc is proc:
                self.proc = None
        try:
            self.done(label, code, before)
        except Exception as exc:
            print(f"studio: after run: {type(exc).__name__}: {exc}", file=sys.stderr)

    def stop(self, grace: float = 3.0) -> bool:
        with self.lock:
            proc = self.proc
            if proc is None or proc.poll() is not None:
                return False
            self.stopping = True
        self.signal(proc, signal.SIGTERM)
        try:
            proc.wait(grace)
        except subprocess.TimeoutExpired:
            self.signal(proc, signal.SIGKILL if hasattr(signal, "SIGKILL") else signal.SIGTERM)
            try:
                proc.wait(grace)
            except subprocess.TimeoutExpired:
                pass
        return True

    def signal(self, proc: subprocess.Popen, sig) -> None:
        try:
            if os.name == "posix":
                os.killpg(proc.pid, sig)
            else:
                proc.send_signal(sig)
        except (ProcessLookupError, PermissionError, OSError):
            try:
                proc.kill()
            except OSError:
                pass
