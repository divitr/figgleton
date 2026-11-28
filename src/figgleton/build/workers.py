from __future__ import annotations

import atexit
import hashlib
import multiprocessing
import os
import queue
import threading
import time
import traceback
from pathlib import Path

from ..types import error

LIVE: list["Pool"] = []


def fingerprint() -> str:
    root = Path(__file__).resolve().parents[1]
    h = hashlib.sha1()
    for p in sorted(root.rglob("*.py")):
        try:
            st = p.stat()
        except OSError:
            continue
        h.update(f"{p.relative_to(root)}:{st.st_mtime_ns}:{st.st_size}".encode())
    return h.hexdigest()[:16]


def warm() -> None:
    import logging
    logging.getLogger("fontTools").setLevel(logging.ERROR)
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from . import engine, fast, output, reveal
    from ..kinds import load_all
    from .. import render
    load_all()
    fast.tune()
    try:
        figure = plt.figure(figsize=(1, 1))
        figure.text(0.1, 0.1, r"$x_{1}^{2}\,\sigma$ (a)")
        figure.draw_without_rendering()
        plt.close(figure)
    except Exception:
        pass
    del engine, output, reveal, render


def handle(kind: str, args: tuple) -> dict:
    from . import engine, fast
    if kind == "job":
        return engine.work(*args)
    if kind == "preview":
        return fast.preview(*args)
    if kind == "ping":
        return {"pid": os.getpid(), "files": [], "diagnostics": []}
    return {"files": [], "diagnostics": [error(f"worker: unknown request {kind!r}")]}


def serve(conn, nice: int) -> None:
    if nice:
        try:
            os.nice(nice)
        except OSError:
            pass
    try:
        warm()
    except Exception:
        pass
    try:
        conn.send(("ready", os.getpid()))
    except (OSError, EOFError):
        return
    while True:
        try:
            msg = conn.recv()
        except (EOFError, OSError, KeyboardInterrupt):
            return
        if msg is None:
            return
        kind, args = msg
        t0, w0 = time.process_time(), time.perf_counter()
        try:
            out = handle(kind, args)
        except Exception as exc:
            tb = traceback.format_exc(limit=4).strip().splitlines()
            out = {"files": [], "diagnostics": [error(f"worker {kind} crashed: {type(exc).__name__}: {exc}", None,
                                                      tb[-1] if tb else None)]}
        if isinstance(out, dict):
            out["cpu"] = time.process_time() - t0
            out["wall"] = time.perf_counter() - w0
            out["pid"] = os.getpid()
        try:
            conn.send(out)
        except (OSError, EOFError, KeyboardInterrupt):
            return


class Dead(Exception):
    pass


class Worker:
    def __init__(self, nice: int = 0, gen: int = 0) -> None:
        ctx = multiprocessing.get_context("spawn")
        self.conn, child = ctx.Pipe()
        self.proc = ctx.Process(target=serve, args=(child, nice), daemon=True, name="figgleton-worker")
        self.proc.start()
        child.close()
        self.gen = gen
        self.pid = self.proc.pid
        self.ready = False
        self.lock = threading.Lock()

    @property
    def alive(self) -> bool:
        return self.proc.is_alive()

    def wait_ready(self) -> None:
        if self.ready:
            return
        try:
            got = self.conn.recv()
        except (EOFError, OSError) as exc:
            raise Dead(f"worker {self.pid} died while starting") from exc
        self.ready = got[0] == "ready"

    def call(self, kind: str, *args) -> dict:
        with self.lock:
            try:
                self.wait_ready()
                self.conn.send((kind, args))
                return self.conn.recv()
            except (EOFError, OSError, BrokenPipeError) as exc:
                raise Dead(f"worker {self.pid} died: {exc}") from exc

    def stop(self) -> None:
        try:
            self.conn.send(None)
        except (OSError, EOFError, BrokenPipeError):
            pass
        self.proc.join(0.5)
        if self.proc.is_alive():
            self.proc.terminate()
            self.proc.join(1.0)
        try:
            self.conn.close()
        except OSError:
            pass


class Pool:
    def __init__(self, size: int = 1, nice: int = 0) -> None:
        self.size = max(1, int(size))
        self.nice = nice
        self.lock = threading.Lock()
        self.idle: queue.Queue = queue.Queue()
        self.key = None
        self.gen = 0
        self.count = 0
        self.spawned = 0
        self.closed = False
        self.log: list[tuple[str, float, float]] = []
        LIVE.append(self)

    def rekey(self, key) -> None:
        if key == self.key:
            return
        self.key = key
        self.gen += 1
        self.count = 0
        while True:
            try:
                w = self.idle.get_nowait()
            except queue.Empty:
                break
            threading.Thread(target=w.stop, daemon=True).start()

    def spawn(self) -> Worker:
        self.count += 1
        self.spawned += 1
        return Worker(self.nice, self.gen)

    def start(self, sheet_hash: str = "") -> None:
        with self.lock:
            self.rekey((fingerprint(), sheet_hash))
            while self.count < self.size:
                self.idle.put(self.spawn())

    def acquire(self, sheet_hash: str = "") -> Worker:
        key = (fingerprint(), sheet_hash)
        while True:
            with self.lock:
                if self.closed:
                    raise Dead("pool closed")
                self.rekey(key)
                if self.idle.empty() and self.count < self.size:
                    return self.spawn()
            try:
                w = self.idle.get(timeout=0.5)
            except queue.Empty:
                continue
            if w.gen == self.gen and w.alive:
                return w
            self.retire(w)

    def retire(self, w: Worker) -> None:
        with self.lock:
            if w.gen == self.gen:
                self.count -= 1
        threading.Thread(target=w.stop, daemon=True).start()

    def release(self, w: Worker) -> None:
        if self.closed or w.gen != self.gen or not w.alive:
            self.retire(w)
            return
        self.idle.put(w)

    def call(self, sheet_hash: str, kind: str, *args) -> dict:
        for attempt in range(2):
            try:
                w = self.acquire(sheet_hash)
            except Dead as exc:
                return {"files": [], "diagnostics": [error(str(exc))]}
            try:
                out = w.call(kind, *args)
            except Dead as exc:
                self.retire(w)
                if attempt:
                    return {"files": [], "diagnostics": [error(str(exc))]}
                continue
            self.release(w)
            if isinstance(out, dict):
                self.log.append((kind, out.get("cpu") or 0.0, out.get("wall") or 0.0))
                del self.log[:-200]
            return out
        return {"files": [], "diagnostics": [error("worker failed")]}

    def run(self, spec_path: str, sheet_hash: str, todo: list) -> dict[str, dict]:
        results: dict[str, dict] = {}
        q: queue.Queue = queue.Queue()
        for item in todo:
            q.put(item)

        def drain() -> None:
            while True:
                try:
                    job, kw = q.get_nowait()
                except queue.Empty:
                    return
                results[job.key] = self.call(sheet_hash, "job", spec_path, job, kw)

        threads = [threading.Thread(target=drain, daemon=True) for _ in range(min(self.size, len(todo)))]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return results

    def pids(self) -> list[int]:
        out = []
        for w in list(self.idle.queue):
            out.append(w.pid)
        return out

    def close(self) -> None:
        with self.lock:
            self.closed = True
            idle = []
            while True:
                try:
                    idle.append(self.idle.get_nowait())
                except queue.Empty:
                    break
        for w in idle:
            w.stop()
        if self in LIVE:
            LIVE.remove(self)

    def __enter__(self) -> "Pool":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


def size_for(jobs: int | None) -> int:
    if jobs is not None:
        return max(1, jobs)
    return max(1, min((os.cpu_count() or 2) // 2, 4))


@atexit.register
def shutdown() -> None:
    for pool in list(LIVE):
        try:
            pool.close()
        except Exception:
            pass
