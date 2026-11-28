from __future__ import annotations

import sys
import threading
from pathlib import Path
from typing import Callable, Iterator

from .engine import Result, affected, build
from .project import open_project

SKIP_DIRS = {"__pycache__", ".git", ".ipynb_checkpoints"}


def report(res: Result, stream=None) -> None:
    stream = stream or sys.stderr
    first = next((d for d in res.diagnostics if d.level == "error"), None)
    if first is not None:
        print(f"figglesticks: {first.message}", file=stream)
    for d in res.diagnostics:
        print(d.format(), file=stream)
    print(f"built {len(res.built)}, cached {len(res.skipped)}, failed {len(res.failed)}", file=stream)


def relevant(path: Path, figs: Path, out: Path) -> bool:
    p = Path(path).resolve()
    if p.is_relative_to(out.resolve()):
        return False
    if any(part in SKIP_DIRS for part in p.parts):
        return False
    return p.is_relative_to(figs.resolve()) and not p.name.startswith(".")


def snapshot(figs: Path, out: Path) -> dict[Path, int]:
    got = {}
    for p in figs.rglob("*"):
        if p.is_file() and relevant(p, figs, out):
            try:
                got[p.resolve()] = p.stat().st_mtime_ns
            except OSError:
                pass
    return got


def poll(figs: Path, out: Path, stop: threading.Event, interval: float,
         prev: dict[Path, int] | None = None) -> Iterator[list[Path]]:
    prev = snapshot(figs, out) if prev is None else prev
    while not stop.is_set():
        stop.wait(interval)
        cur = snapshot(figs, out)
        changed = sorted(k for k in set(prev) | set(cur) if prev.get(k) != cur.get(k))
        prev = cur
        if changed:
            yield changed


def native(figs: Path, out: Path, stop: threading.Event) -> Iterator[list[Path]] | None:
    try:
        import watchfiles
    except ImportError:
        return None

    def gen():
        for batch in watchfiles.watch(figs, stop_event=stop, debounce=200, step=50,
                                      watch_filter=lambda _c, p: relevant(Path(p), figs, out)):
            yield sorted({Path(p).resolve() for _, p in batch})
    return gen()


def watch(path: str | Path | None = None, media: tuple[str, ...] | None = None,
          on_build: Callable[[Result], None] | None = None, jobs: int | None = None,
          stop: threading.Event | None = None, polling: bool = False, interval: float = 0.4,
          quiet: bool = False) -> None:
    from .workers import Pool, size_for
    stop = stop or threading.Event()
    project = open_project(path)
    pool = Pool(size_for(jobs))

    def once(only):
        nonlocal project
        project = open_project(project.spec_path)
        res = build(project, media, only, jobs=jobs, pool=pool)
        if not quiet:
            report(res)
        if on_build is not None:
            on_build(res)
        return res

    figs, out = project.figs, project.out
    changes = None if polling else native(figs, out, stop)
    if changes is None:
        changes = poll(figs, out, stop, interval, snapshot(figs, out))
    once(None)
    try:
        for changed in changes:
            if stop.is_set():
                break
            try:
                fresh = open_project(project.spec_path)
                only = affected(fresh, changed)
            except Exception as exc:
                print(f"watch: {exc}", file=sys.stderr)
                continue
            if only == []:
                continue
            if not quiet:
                names = ", ".join(p.name for p in changed[:4])
                print(f"changed: {names}", file=sys.stderr)
            once(only)
    except KeyboardInterrupt:
        pass
    finally:
        pool.close()


def start(path=None, media=None, on_build=None, jobs=None, polling=False) -> tuple[threading.Thread, threading.Event]:
    stop = threading.Event()
    t = threading.Thread(target=watch, args=(path, media, on_build, jobs, stop, polling), daemon=True)
    t.start()
    return t, stop
