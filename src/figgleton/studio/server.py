from __future__ import annotations

import json
import mimetypes
import queue
import secrets
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

from ..build import engine
from ..build import provenance as P
from ..build.project import Project, open_project
from ..preview.server import mentioned
from ..types import MEDIA, Diagnostic, canonical, error as error_diag
from . import api, files as F
from .runner import Runner

STATIC = Path(__file__).parent / "static"
HEARTBEAT = 5.0
IDLE = 10.0
SETTLE = 1.0
MISSING = ("no dataset named", "cannot load dataset")
MAX_BODY = 32 * 1024 * 1024
QUICK_HEAD = 5.0
SKIP_DIRS = {"__pycache__", ".git", ".venv", "node_modules", ".ipynb_checkpoints", ".pytest_cache"}


def internal(m: str) -> str:
    return canonical(m)


def external(m: str) -> str:
    return canonical(m)


def media_list(raw) -> tuple[str, ...] | None:
    if raw is None:
        return None
    items = raw.split(",") if isinstance(raw, str) else list(raw)
    out = []
    for m in items:
        m = internal(str(m).strip())
        if m in MEDIA and m not in out:
            out.append(m)
    return tuple(out) or None


class Bus:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.queues: list[queue.Queue] = []

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=10000)
        with self.lock:
            self.queues.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self.lock:
            if q in self.queues:
                self.queues.remove(q)

    def publish(self, event: str, data) -> None:
        with self.lock:
            qs = list(self.queues)
        for q in qs:
            try:
                q.put_nowait((event, data))
            except queue.Full:
                pass

    def close(self) -> None:
        with self.lock:
            qs = list(self.queues)
        for q in qs:
            try:
                q.put_nowait(None)
            except queue.Full:
                pass


class Builder:
    def __init__(self, studio: "Studio") -> None:
        self.studio = studio
        self.cond = threading.Condition()
        self.pending: dict | None = None
        self.waiters: list[threading.Event] = []
        self.absorbed: list[threading.Event] = []
        self.stopped = False
        self.busy = False
        self.thread = threading.Thread(target=self.loop, daemon=True, name="studio-build")

    def start(self) -> None:
        self.thread.start()

    def request(self, only=None, media=None) -> threading.Event:
        ev = threading.Event()
        with self.cond:
            if self.stopped:
                ev.set()
                return ev
            if self.pending is None:
                self.pending = {"all": False, "only": set(), "media": set()}
            if only is None:
                self.pending["all"] = True
            else:
                self.pending["only"].update(only)
            self.pending["media"].update(media or self.studio.media)
            self.waiters.append(ev)
            self.cond.notify_all()
        return ev

    def take(self) -> dict | None:
        with self.cond:
            job, self.pending = self.pending, None
            self.absorbed.extend(self.waiters)
            self.waiters = []
            return job

    def idle(self) -> bool:
        with self.cond:
            return self.pending is None and not self.busy

    def loop(self) -> None:
        while True:
            with self.cond:
                while self.pending is None and not self.stopped:
                    self.cond.wait()
                if self.stopped:
                    waiters, self.waiters = self.waiters, []
                    for ev in waiters:
                        ev.set()
                    return
                job, waiters = self.pending, self.waiters
                self.pending, self.waiters = None, []
                self.busy = True
            try:
                self.studio.run_build(job)
            except Exception as exc:
                print(f"studio: build failed: {type(exc).__name__}: {exc}", file=sys.stderr)
            finally:
                with self.cond:
                    self.busy = False
                    waiters = waiters + self.absorbed
                    self.absorbed = []
                for ev in waiters:
                    ev.set()

    def stop(self) -> None:
        with self.cond:
            self.stopped = True
            self.cond.notify_all()


class Canned:
    def __init__(self, done: dict, rest) -> None:
        self.done = done
        self.rest = rest

    def run(self, spec_path: str, sheet_hash: str, todo: list) -> dict:
        out, rest = {}, []
        for job, kw in todo:
            got = self.done.get(job.key)
            if got is not None and got[0] == job.hash:
                out[job.key] = got[1]
            else:
                rest.append((job, kw))
        if rest:
            out.update(self.rest(rest))
        return out


def keywords(project: Project, job) -> str:
    kw = P.keywords(job.spec_hash, job.data, project.style, engine.version())
    if project.stylesheet is not None:
        kw += f"; stylesheet {project.stylesheet.name}={project.stylesheet_hash}"
    return kw


def fresh(project: Project, entries: dict, job) -> bool:
    old = entries.get(job.key)
    return bool(old) and old.get("hash") == job.hash and all((project.out / f).exists() for f in old["files"])


def stale_units(project: Project, media: tuple[str, ...], only) -> dict[tuple[str, str], list]:
    try:
        fatal, broken, _ = engine.gate(project)
        if fatal:
            return {}
        entries = P.load_manifest(project.out).get("entries", {})
        jobs = engine.plan_jobs(project, media, only)
    except Exception as exc:
        print(f"studio: planning failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        return {}
    units: dict[tuple[str, str], list] = {}
    for job in jobs:
        if job.figure in broken or fresh(project, entries, job):
            continue
        units.setdefault((job.figure, job.medium), []).append(job)
    return units


def shown_medium(shown: str | None) -> str | None:
    if not shown:
        return None
    return "web" if shown == "web-dark" else internal(shown)


class Studio:
    def __init__(self, path=None, media=None, jobs: int | None = None, token: str | None = None,
                 watch: bool = True, polling: bool = False, warm: bool = True) -> None:
        self.project: Project = open_project(path)
        self.lock = threading.RLock()
        self.render_lock = threading.Lock()
        self.token = token or secrets.token_urlsafe(24)
        self.chosen = media_list(media)
        self.jobs = jobs
        self.bus = Bus()
        self.builder = Builder(self)
        self.runner = Runner(self.bus.publish, self.after_run)
        self.closed = threading.Event()
        self.own: dict[str, int] = {}
        self.stamp = int(time.time())
        self.last_build: dict = {}
        self.diags: dict[str, list[Diagnostic]] = {}
        self.loose: list[Diagnostic] = []
        self.cache: dict[str, tuple] = {}
        self.known: dict[str, int] = {}
        self.quick_n = 0
        self.watching = watch
        self.polling = polling
        self.pending_data: set[Path] = set()
        self.data_seen = 0.0
        self.settler: threading.Thread | None = None
        self.retrying: set[str] = set()
        self.previews: dict[str, dict] = {}
        self.pool = None
        self.quick = None
        self.warm = warm
        self.focus: tuple[str | None, str | None] = (None, None)
        self.stale: dict[str, set[str]] = {}
        self.progress = {"done": 0, "total": 0, "current": None}
        self.previewing: set[tuple[str, str]] = set()
        self.quick_ready = threading.Event()
        self.seed_diagnostics()

    @property
    def media(self) -> tuple[str, ...]:
        return self.chosen or self.project.media

    @property
    def root(self) -> Path:
        return self.project.root

    def reload(self) -> Project:
        with self.lock:
            try:
                self.project = open_project(self.project.spec_path)
            except Exception as exc:
                print(f"studio: reload failed: {type(exc).__name__}: {exc}", file=sys.stderr)
            return self.project

    def remember(self, path: Path, mtime_ns: int | None = None) -> None:
        p = Path(path).resolve()
        try:
            self.own[str(p)] = mtime_ns if mtime_ns is not None else p.stat().st_mtime_ns
        except OSError:
            pass

    def is_own(self, path: Path) -> bool:
        p = Path(path).resolve()
        got = self.own.get(str(p))
        if got is None:
            return False
        try:
            return p.stat().st_mtime_ns == got
        except OSError:
            return False

    def seed_diagnostics(self) -> None:
        from ..build.provenance import load_manifest
        from ..build.engine import diag_from_dict
        entries = load_manifest(self.project.out).get("entries", {})
        diags = []
        for key in sorted(entries):
            diags.extend(diag_from_dict(d) for d in entries[key].get("diagnostics", []))
        self.absorb(diags, None, self.project)

    def absorb(self, diags: list[Diagnostic], only: list[str] | None, project: Project) -> None:
        ranges = engine.owners(project)
        ids = [f.id for f in project.spec.figures]
        by: dict[str, list[Diagnostic]] = {}
        loose: list[Diagnostic] = []
        seen = set()
        for d in diags:
            k = (d.level, d.message, d.span)
            if k in seen or d.level == "info":
                continue
            seen.add(k)
            fid = engine.owner_of(d, ranges, project.spec_path) or mentioned(d.message, ids)
            if fid is None:
                loose.append(d)
            else:
                by.setdefault(fid, []).append(d)
        with self.lock:
            if only is None:
                self.diags = by
                self.loose = loose
            else:
                for fid in only:
                    self.diags[fid] = by.pop(fid, [])
                for fid, ds in by.items():
                    self.diags[fid] = ds
                self.loose = loose
            for fid in [k for k in self.diags if k not in ids]:
                self.diags.pop(fid)

    def figure_diagnostics(self, fid: str) -> list[Diagnostic]:
        project = self.project
        ranges = engine.owners(project)
        out = list(self.diags.get(fid, []))
        for d in project.diagnostics:
            if engine.owner_of(d, ranges, project.spec_path) == fid and d not in out:
                out.append(d)
        return engine.tidy(out)

    def owner(self, d: Diagnostic, ranges, ids: list[str], project: Project) -> str | None:
        return engine.owner_of(d, ranges, project.spec_path) or mentioned(d.message, ids)

    def missing_data(self, res, ranges, ids: list[str], project: Project) -> set[str]:
        errs: dict[str, list[Diagnostic]] = {}
        for d in res.diagnostics:
            if d.level == "error":
                fid = self.owner(d, ranges, ids, project)
                if fid is not None:
                    errs.setdefault(fid, []).append(d)
        return {fid for fid, ds in errs.items() if all(any(m in d.message for m in MISSING) for d in ds)}

    def run_build(self, job: dict) -> None:
        with self.lock:
            started = self.stamp
        with self.render_lock:
            project = self.reload()
            ids = [f.id for f in project.spec.figures]
            only = None if job["all"] else [i for i in ids if i in job["only"]]
            media = tuple(m for m in MEDIA if m in job["media"]) or self.media
            if only == []:
                res = engine.Result()
            else:
                res, project, only, media = self.scheduled(project, only, media, job["all"])
            ids = [f.id for f in project.spec.figures]
        ranges = engine.owners(project)
        with self.lock:
            done = self.retrying & set(ids if only is None else only)
            self.retrying -= done
        held = self.missing_data(res, ranges, ids, project) - done
        kept = {fid: list(self.diags.get(fid, [])) for fid in held}
        self.absorb(list(res.diagnostics), only, project)
        if held:
            with self.lock:
                self.diags.update(kept)
                self.retrying |= held
            self.retry_later(sorted(held))
        diags = [d for d in res.diagnostics if d.level != "info" and self.owner(d, ranges, ids, project) not in held]
        failed = [k for k in res.failed if k.split("/", 1)[0] not in held]
        with self.lock:
            self.stamp += 1
            stamp = self.stamp
            self.last_build = {"ok": not failed, "built": list(res.built), "failed": failed}
        figures = ids if only is None else only
        with self.lock:
            for fid in figures:
                kept = {m: v for m, v in (self.previews.get(fid) or {}).items() if v.get("stamp", 0) > started}
                if kept:
                    self.previews[fid] = kept
                else:
                    self.previews.pop(fid, None)
        self.bus.publish("build", {"figures": figures, "stamp": stamp, "ok": not failed,
                                   "media": [external(m) for m in media],
                                   "built": list(res.built), "failed": failed,
                                   "diagnostics": [api.diag_json(d, project) for d in diags]})
        if only is not None:
            for fid in figures:
                self.bus.publish("diagnostics", {"figure": fid, "stamp": stamp, "diagnostics": [
                    api.diag_json(d, project) for d in self.figure_diagnostics(fid)]})

    def rank(self, key: tuple[str, str], order: dict[str, int], urgent: set[str]) -> tuple:
        fid, medium = key
        ff, shown = self.focus
        fm = shown_medium(shown) or (self.media[0] if self.media else None)
        if fid in urgent:
            tier = 0
        elif fid == ff and medium == fm:
            tier = 1
        elif fid == ff:
            tier = 2
        elif medium == fm:
            tier = 3
        else:
            tier = 4
        return (tier, order.get(fid, len(order)), MEDIA.index(medium) if medium in MEDIA else len(MEDIA))

    def note_stale(self, units: dict, running: set) -> None:
        stale: dict[str, set[str]] = {}
        for fid, medium in list(units) + list(running):
            stale.setdefault(fid, set()).add(medium)
        with self.lock:
            self.stale = stale

    def stale_media(self, fid: str) -> list[str]:
        with self.lock:
            got = set(self.stale.get(fid, ()))
        out = [external(m) for m in MEDIA if m in got]
        if "web" in got:
            out.append("web-dark")
        return out

    def report(self, done: int, total: int, current: str | None) -> None:
        with self.lock:
            self.progress = {"done": done, "total": total, "current": current}
            stale = {fid: self.stale_media(fid) for fid in self.stale}
        self.bus.publish("progress", {"done": done, "total": total, "current": current, "stale": stale})

    def set_focus(self, fid: str | None, shown: str | None) -> dict:
        if shown is not None and shown != "web-dark":
            shown = internal(str(shown))
            if shown not in MEDIA:
                shown = None
        project = self.project
        if fid is not None and project.spec.figure(fid) is None:
            fid = None
        with self.lock:
            self.focus = (fid, shown)
            medium = shown_medium(shown)
            want = fid is not None and medium is not None and medium in self.stale.get(fid, ())
            key = (fid, shown)
            fresh_preview = bool((self.previews.get(fid) or {}).get(shown)) if fid else False
            go = want and not fresh_preview and key not in self.previewing and self.warm
            if go:
                self.previewing.add(key)
        if go:
            threading.Thread(target=self.focus_preview, args=key, daemon=True, name="studio-focus").start()
        return {"figure": fid, "medium": shown, "stale": self.stale_media(fid) if fid else []}

    def focus_preview(self, fid: str, shown: str) -> None:
        try:
            self.quick_ready.wait(QUICK_HEAD * 4)
            with self.lock:
                still = shown_medium(shown) in self.stale.get(fid, ())
            if still and not self.closed.is_set():
                self.preview(fid, shown)
        except Exception as exc:
            print(f"studio: focus preview failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        finally:
            with self.lock:
                self.previewing.discard((fid, shown))

    def scheduled(self, project: Project, only, media: tuple[str, ...], everything: bool):
        pool, _ = self.pools()
        state = {"project": project, "only": None if only is None else set(only), "media": set(media),
                 "units": stale_units(project, media, only), "running": set(), "urgent": set(),
                 "done": 0, "built": []}
        loud = everything or sum(len(v) for v in state["units"].values()) > 4
        state["loud"] = loud
        lock = threading.Lock()
        commit = threading.Lock()
        results: dict[str, tuple[str, dict]] = {}

        def total() -> int:
            return state["done"] + sum(len(v) for v in state["units"].values()) + sum(
                state["sizes"].get(k, 0) for k in state["running"])

        state["sizes"] = {}

        def absorb_requests() -> None:
            got = self.builder.take()
            if got is None:
                return
            fresh_project = self.reload()
            state["project"] = fresh_project
            state["media"] |= set(got["media"] or ())
            meds = tuple(m for m in MEDIA if m in state["media"])
            if got["all"]:
                state["only"] = None
                scope = None
            else:
                state["urgent"] |= set(got["only"])
                if state["only"] is not None:
                    state["only"] |= set(got["only"])
                scope = None if state["only"] is None else sorted(state["only"])
            units = stale_units(fresh_project, meds, scope)
            state["units"] = {k: v for k, v in units.items() if k not in state["running"]}
            state["loud"] = state["loud"] or got["all"]

        def pick():
            with lock:
                absorb_requests()
                if not state["units"] or self.closed.is_set():
                    return None
                order = {f.id: i for i, f in enumerate(state["project"].spec.figures)}
                key = min(state["units"], key=lambda k: self.rank(k, order, state["urgent"]))
                jobs = state["units"].pop(key)
                state["running"].add(key)
                state["sizes"][key] = len(jobs)
                self.note_stale(state["units"], state["running"])
                n = total()
            if state["loud"]:
                self.report(state["done"], n, f"{key[0]}/{external(key[1])}")
            return key, jobs, state["project"]

        def render(w, proj: Project, jobs: list) -> tuple[dict, object]:
            got = {}
            for job in jobs:
                kw = keywords(proj, job)
                if pool is None:
                    try:
                        got[job.key] = engine.run(proj, job, kw)
                    except Exception as exc:
                        got[job.key] = {"files": [], "diagnostics": [error_diag(f"{job.key} crashed: {exc}")]}
                    continue
                if w is not None:
                    try:
                        got[job.key] = w.call("job", str(proj.spec_path), job, kw)
                        continue
                    except Exception:
                        pool.retire(w)
                        w = None
                got[job.key] = pool.call(proj.stylesheet_hash, "job", str(proj.spec_path), job, kw)
            return got, w

        def rest_for(proj: Project):
            if pool is None:
                return lambda todo: engine.execute(proj, todo, 1, None)
            return lambda todo: pool.run(str(proj.spec_path), proj.stylesheet_hash, todo)

        def finish(key, jobs, proj: Project, got: dict, began: int) -> None:
            fid, medium = key
            rec = {job.key: (job.hash, got[job.key]) for job in jobs if job.key in got}
            with commit:
                try:
                    r = engine.build(proj, (medium,), [fid], hooks=False, lint=False,
                                     pool=Canned(rec, rest_for(proj)))
                except Exception as exc:
                    print(f"studio: commit {fid}/{medium} failed: {type(exc).__name__}: {exc}", file=sys.stderr)
                    r = engine.Result(failed=[j.key for j in jobs])
            with lock:
                results.update(rec)
                state["built"].extend(r.built)
                state["running"].discard(key)
                state["done"] += state["sizes"].pop(key, len(jobs))
                self.note_stale(state["units"], state["running"])
                n = total()
                done = state["done"]
            with self.lock:
                self.stamp += 1
                stamp = self.stamp
                pv = self.previews.get(fid) or {}
                for shown in [k for k in pv if shown_medium(k) == medium and pv[k].get("stamp", 0) <= began]:
                    pv.pop(shown)
                if not pv:
                    self.previews.pop(fid, None)
            diags = [api.diag_json(d, proj) for d in r.diagnostics if d.level == "error"]
            self.bus.publish("build", {"figures": [fid], "stamp": stamp, "ok": not r.failed,
                                       "media": [external(medium)], "built": list(r.built),
                                       "failed": list(r.failed), "diagnostics": diags, "partial": True})
            if state["loud"]:
                self.report(done, n, None)

        def drain() -> None:
            from ..build.workers import Dead
            while not self.closed.is_set():
                w = None
                if pool is not None:
                    try:
                        w = pool.acquire(project.stylesheet_hash)
                        w.wait_ready()
                    except Dead:
                        if w is not None:
                            pool.retire(w)
                        w = None
                        if pool.closed:
                            return
                picked = pick()
                if picked is None:
                    if w is not None:
                        pool.release(w)
                    return
                key, jobs, proj = picked
                with self.lock:
                    began = self.stamp
                try:
                    got, w = render(w, proj, jobs)
                finally:
                    if w is not None:
                        pool.release(w)
                finish(key, jobs, proj, got, began)

        if state["units"]:
            self.note_stale(state["units"], set())
            if loud:
                self.report(0, total(), None)
            if pool is not None:
                self.quick_ready.wait(QUICK_HEAD)
            n = pool.size if pool is not None else 1
            threads = [threading.Thread(target=drain, daemon=True, name=f"studio-job-{i}") for i in range(n)]
            for t in threads:
                t.start()
            for t in threads:
                t.join()
        with lock:
            absorb_requests()
        proj = state["project"]
        meds = tuple(m for m in MEDIA if m in state["media"])
        scope = None if state["only"] is None else [f.id for f in proj.spec.figures if f.id in state["only"]]
        if self.closed.is_set():
            res = engine.Result()
        else:
            with commit:
                res = engine.build(proj, meds, scope, jobs=1, hooks=False, pool=Canned(results, rest_for(proj)))
        res.built = list(dict.fromkeys(state["built"] + list(res.built)))
        with self.lock:
            self.stale = {}
        if state["loud"] or state["done"]:
            self.report(state["done"], state["done"], None)
        return res, proj, scope, meds

    def pools(self):
        if not self.warm:
            return None, None
        with self.lock:
            if self.pool is None:
                from ..build.workers import Pool, size_for
                self.pool = Pool(size_for(self.jobs), nice=10)
                self.quick = Pool(1)
            return self.pool, self.quick

    def prewarm(self) -> None:
        pool, quick = self.pools()
        if pool is None:
            self.quick_ready.set()
            return
        sheet = self.project.stylesheet_hash
        try:
            quick.start(sheet)
            quick.call(sheet, "ping")
        except Exception as exc:
            print(f"studio: worker start failed: {type(exc).__name__}: {exc}", file=sys.stderr)
        finally:
            self.quick_ready.set()
        try:
            pool.start(sheet)
        except Exception as exc:
            print(f"studio: worker start failed: {type(exc).__name__}: {exc}", file=sys.stderr)

    def preview(self, fid: str, shown: str) -> dict:
        from ..build import fast
        dark = shown == "web-dark"
        medium = "web" if dark else internal(shown)
        if medium not in MEDIA:
            return {"files": [], "outputs": [], "diagnostics": []}
        project = self.project
        _, quick = self.pools()
        args = (str(project.spec_path), fid, medium, dark, fast.DPI)
        if quick is None:
            got = fast.preview(*args)
        else:
            got = quick.call(project.stylesheet_hash, "preview", *args)
        outs = []
        for o in got.get("outputs") or []:
            p = Path(o["png"])
            try:
                url = api.out_url(project, p)
            except ValueError:
                continue
            size = o.get("size") or [None, None]
            outs.append({"name": o.get("name"), "variant": o.get("variant"), "png": url,
                         "width_in": size[0], "height_in": size[1]})
        with self.lock:
            self.stamp += 1
            stamp = self.stamp
            if outs:
                self.previews.setdefault(fid, {})[shown] = {"outputs": outs, "stamp": stamp}
        diags = [api.diag_json(d, project) for d in got.get("diagnostics") or [] if d.level != "info"]
        self.bus.publish("preview", {"figure": fid, "medium": shown, "stamp": stamp, "outputs": outs,
                                     "ok": bool(outs) and not any(d["level"] == "error" for d in diags),
                                     "diagnostics": diags, "cpu": got.get("cpu"), "wall": got.get("wall")})
        got["urls"] = outs
        got["stamp"] = stamp
        return got

    def data_busy(self) -> bool:
        return self.runner.active or time.monotonic() - self.data_seen < SETTLE

    def retry_later(self, figures: list[str]) -> None:
        def go() -> None:
            self.closed.wait(SETTLE)
            while not self.closed.is_set() and (self.data_busy() or self.settler is not None):
                self.closed.wait(0.2)
            if not self.closed.is_set():
                self.request_build(figures)
        threading.Thread(target=go, daemon=True, name="studio-retry").start()

    def defer_data(self, paths: list[Path]) -> None:
        with self.lock:
            self.pending_data.update(paths)
            self.data_seen = time.monotonic()
            if self.settler is not None:
                return
            self.settler = threading.Thread(target=self.settle, daemon=True, name="studio-settle")
            self.settler.start()

    def settle(self) -> None:
        prev = data_snapshot(self.project)
        while not self.closed.wait(0.2):
            cur = data_snapshot(self.project)
            if cur != prev:
                prev = cur
                self.data_seen = time.monotonic()
                continue
            if self.data_busy():
                continue
            with self.lock:
                paths, self.pending_data = sorted(self.pending_data), set()
                self.settler = None
            self.flush_data(paths)
            return
        with self.lock:
            self.settler = None

    def flush_data(self, paths: list[Path]) -> None:
        if not paths:
            return
        with self.lock:
            self.cache.clear()
        project = self.reload()
        only = engine.affected(project, paths)
        if only is None or only:
            self.request_build(only)

    def request_build(self, only=None, media=None) -> threading.Event:
        return self.builder.request(only, media)

    def after_run(self, label: str, code: int, before: dict) -> None:
        project = self.reload()
        after = data_snapshot(project)
        changed = [Path(p) for p in set(before) | set(after) if before.get(p) != after.get(p)]
        with self.lock:
            changed = sorted(set(changed) | self.pending_data)
            self.pending_data = set()
        with self.lock:
            self.cache.clear()
        if not changed:
            return
        only = engine.affected(project, changed)
        if only is None or only:
            self.request_build(only)

    def really_changed(self, changed: list[Path]) -> list[Path]:
        out = []
        for p in changed:
            key = str(Path(p).resolve())
            try:
                cur = None if Path(p).is_dir() else Path(p).stat().st_mtime_ns
            except OSError:
                cur = None
            if Path(p).is_dir():
                continue
            if key in self.known and self.known[key] == cur:
                continue
            if cur is None and key not in self.known:
                continue
            if cur is None:
                self.known.pop(key, None)
            else:
                self.known[key] = cur
            out.append(Path(p))
        return out

    def on_changes(self, changed: list[Path]) -> None:
        changed = self.really_changed(changed)
        foreign = [p for p in changed if not self.is_own(p)]
        if not foreign:
            return
        project = self.project
        print(f"changed: {', '.join(p.name for p in foreign[:4])}", file=sys.stderr, flush=True)
        self.bus.publish("files", {"paths": sorted({F.rel(project, p) for p in foreign})})
        data_root = project.data.resolve()
        data = [p for p in foreign if Path(p).resolve().is_relative_to(data_root)]
        if data:
            self.defer_data(data)
            foreign = [p for p in foreign if p not in data]
            if not foreign:
                return
        with self.lock:
            self.cache.clear()
        project = self.reload()
        try:
            only = engine.affected(project, foreign)
        except Exception as exc:
            print(f"studio: {exc}", file=sys.stderr)
            return
        if only is None or only:
            self.request_build(only)

    def relevant(self, path: Path) -> bool:
        p = Path(path).resolve()
        project = self.project
        out = project.out.resolve()
        if p.is_relative_to(out) or any(part in SKIP_DIRS for part in p.parts):
            return False
        if p.name.startswith(".") or p.name.endswith((".tmp", ".bak", ".studio-tmp")):
            return False
        figs = project.figs.resolve()
        if p.is_relative_to(figs):
            return True
        return p.parent == project.root.resolve() and p.suffix == ".py"

    def snapshot(self) -> dict[str, int]:
        project = self.project
        got = {}
        cands = list(project.figs.rglob("*")) + list(project.root.glob("*.py"))
        for p in cands:
            try:
                if p.is_file() and self.relevant(p):
                    got[str(p.resolve())] = p.stat().st_mtime_ns
            except OSError:
                pass
        return got

    def watch_loop(self) -> None:
        self.known = self.snapshot()
        try:
            import watchfiles
        except ImportError:
            watchfiles = None
        if watchfiles is not None and not self.polling:
            try:
                root = self.project.root.resolve()
                figs = self.project.figs.resolve()
                paths = [root] if figs.is_relative_to(root) else [root, figs]
                for batch in watchfiles.watch(*paths, stop_event=self.closed, debounce=250, step=50,
                                              watch_filter=lambda _c, p: self.relevant(Path(p)),
                                              raise_interrupt=False):
                    if self.closed.is_set():
                        return
                    self.safe_changes(sorted({Path(p).resolve() for _, p in batch}))
                return
            except Exception as exc:
                print(f"studio: native watcher failed ({exc}); polling", file=sys.stderr)
        prev = dict(self.known)
        while not self.closed.wait(0.5):
            cur = self.snapshot()
            changed = sorted(Path(k) for k in set(prev) | set(cur) if prev.get(k) != cur.get(k))
            prev = cur
            if changed:
                self.safe_changes(changed)

    def safe_changes(self, changed: list[Path]) -> None:
        try:
            self.on_changes(changed)
        except Exception as exc:
            print(f"studio: change handling failed: {type(exc).__name__}: {exc}", file=sys.stderr)

    def start(self, build_first: bool = True) -> None:
        if self.warm:
            threading.Thread(target=self.prewarm, daemon=True, name="studio-warm").start()
        else:
            self.quick_ready.set()
        self.builder.start()
        if self.watching:
            threading.Thread(target=self.watch_loop, daemon=True, name="studio-watch").start()
        if build_first:
            self.request_build(None)

    def close(self) -> None:
        self.closed.set()
        try:
            self.runner.stop(1.0)
        except Exception:
            pass
        self.builder.stop()
        self.bus.close()
        for p in (self.pool, self.quick):
            if p is not None:
                threading.Thread(target=p.close, daemon=True).start()


def data_snapshot(project: Project) -> dict[str, int]:
    got = {}
    root = project.data
    if root.is_dir():
        for p in root.iterdir():
            try:
                if p.is_file() and not p.name.startswith("."):
                    got[str(p.resolve())] = p.stat().st_mtime_ns
            except OSError:
                pass
    return got


class Handler(BaseHTTPRequestHandler):
    server_version = "figgleton-studio"
    protocol_version = "HTTP/1.1"
    timeout = IDLE

    def log_message(self, fmt, *args) -> None:
        pass

    @property
    def studio(self) -> Studio:
        return self.server.studio

    def send(self, code: int, body: bytes, ctype: str, extra: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def json(self, code: int, data) -> None:
        body = json.dumps(data, default=str, allow_nan=False).encode("utf-8")
        self.send(code, body, "application/json; charset=utf-8")

    def host_ok(self) -> bool:
        host = (self.headers.get("Host") or "").strip().lower()
        port = self.server.server_address[1]
        return host in (f"127.0.0.1:{port}", f"localhost:{port}", "127.0.0.1", "localhost")

    def body(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if n > MAX_BODY:
            raise api.ApiError(413, "request too large")
        raw = self.rfile.read(n) if n else b""
        if not raw:
            return {}
        try:
            got = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError) as exc:
            raise api.ApiError(400, f"bad JSON: {exc}")
        if not isinstance(got, dict):
            raise api.ApiError(400, "expected a JSON object")
        return got

    def dispatch(self, method: str) -> None:
        url = urlparse(self.path)
        route = url.path
        query = {k: v[-1] for k, v in parse_qs(url.query, keep_blank_values=True).items()}
        try:
            if not self.host_ok():
                return self.send(403, b"bad host", "text/plain; charset=utf-8")
            if route.startswith("/api/"):
                if not secrets.compare_digest(self.headers.get("X-Fig-Token") or "", self.studio.token):
                    return self.json(403, {"error": "missing or bad X-Fig-Token"})
                data = self.body() if method in ("PUT", "POST", "DELETE") else {}
                code, payload = api.route(self.studio, method, route, query, data)
                return self.json(code, payload)
            if method not in ("GET", "HEAD"):
                return self.send(405, b"method not allowed", "text/plain; charset=utf-8")
            if route in ("/", "/index.html"):
                return self.page()
            if route == "/events":
                got = query.get("token")
                if got is not None and not secrets.compare_digest(got, self.studio.token):
                    return self.send(403, b"stale page", "text/plain; charset=utf-8", {"Connection": "close"})
                return self.events()
            if route.startswith("/out/"):
                return self.file(self.studio.project.out, unquote(route[len("/out/"):]))
            if route.startswith("/static/"):
                return self.file(STATIC, unquote(route[len("/static/"):]))
            if route == "/favicon.ico":
                return self.send(204, b"", "image/x-icon")
            self.send(404, b"not found", "text/plain; charset=utf-8")
        except api.ApiError as exc:
            self.json(exc.code, {"error": exc.message, **exc.extra})
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:
            import traceback
            traceback.print_exc()
            try:
                self.json(500, {"error": f"{type(exc).__name__}: {exc}"})
            except (BrokenPipeError, ConnectionResetError):
                pass

    def do_GET(self) -> None:
        self.dispatch("GET")

    def do_HEAD(self) -> None:
        self.dispatch("HEAD")

    def do_PUT(self) -> None:
        self.dispatch("PUT")

    def do_POST(self) -> None:
        self.dispatch("POST")

    def do_DELETE(self) -> None:
        self.dispatch("DELETE")

    def page(self) -> None:
        p = STATIC / "index.html"
        if p.is_file():
            html = p.read_text(encoding="utf-8")
        else:
            html = ("<!doctype html><html><head><meta charset=\"utf-8\"><title>figgleton studio</title></head>"
                    "<body><p>figgleton studio: static/index.html is missing.</p></body></html>")
        tag = f"<script>window.FIG_TOKEN = {json.dumps(self.studio.token)};</script>"
        low = html.lower()
        at = low.find("<head>")
        if at >= 0:
            html = html[:at + 6] + tag + html[at + 6:]
        else:
            html = tag + html
        self.send(200, html.encode("utf-8"), "text/html; charset=utf-8")

    def file(self, root: Path, rel: str) -> None:
        root = Path(root).resolve()
        p = (root / rel).resolve()
        if not p.is_relative_to(root) or not p.is_file():
            return self.send(404, b"not found", "text/plain; charset=utf-8")
        ctype = mimetypes.guess_type(p.name)[0] or "application/octet-stream"
        if p.suffix in (".js", ".mjs"):
            ctype = "text/javascript; charset=utf-8"
        elif p.suffix == ".css":
            ctype = "text/css; charset=utf-8"
        self.send(200, p.read_bytes(), ctype)

    def events(self) -> None:
        st = self.studio
        q = st.bus.subscribe()
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            hello = json.dumps({"stamp": st.stamp, "running": st.runner.script if st.runner.active else None,
                                "progress": st.progress})
            self.wfile.write(f"retry: 1000\nevent: hello\ndata: {hello}\n\n".encode("utf-8"))
            self.wfile.flush()
            while not st.closed.is_set():
                try:
                    item = q.get(timeout=HEARTBEAT)
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")
                    self.wfile.flush()
                    continue
                if item is None:
                    break
                event, data = item
                payload = json.dumps(data, default=str)
                self.wfile.write(f"event: {event}\ndata: {payload}\n\n".encode("utf-8"))
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            st.bus.unsubscribe(q)
            self.close_connection = True


class Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    block_on_close = False

    def __init__(self, addr, studio: Studio) -> None:
        super().__init__(addr, Handler)
        self.studio = studio

    def handle_error(self, request, client_address) -> None:
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionResetError, BrokenPipeError, TimeoutError)):
            return
        super().handle_error(request, client_address)

    def shutdown(self) -> None:
        self.studio.close()
        super().shutdown()
        self.server_close()

    @property
    def url(self) -> str:
        port = self.server_address[1]
        return f"http://127.0.0.1:{port}/"


def start(studio: Studio, port: int = 8765, build_first: bool = True) -> Server:
    srv = Server(("127.0.0.1", port), studio)
    threading.Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.2}, daemon=True,
                     name="studio-http").start()
    studio.start(build_first)
    return srv


def free_port(start_at: int, tries: int = 30) -> int:
    import socket
    for port in range(start_at, start_at + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", port))
            except OSError:
                continue
            return port
    return 0


def interrupt(signum, frame) -> None:
    raise KeyboardInterrupt


def interrupts() -> None:
    import signal
    if threading.current_thread() is not threading.main_thread():
        return
    signal.signal(signal.SIGINT, signal.default_int_handler)
    if hasattr(signal, "SIGTERM"):
        signal.signal(signal.SIGTERM, interrupt)


def serve(path=None, port: int = 8765, media=None, open_browser: bool = True, jobs: int | None = None,
          polling: bool = False) -> int:
    studio = Studio(path, media=media, jobs=jobs, polling=polling)
    interrupts()
    srv = start(studio, free_port(port))
    print(f"studio {srv.url} (Ctrl-C stops)", file=sys.stderr)
    if open_browser:
        import webbrowser
        webbrowser.open(srv.url)
    try:
        while not studio.closed.wait(0.5):
            pass
    except KeyboardInterrupt:
        print("", file=sys.stderr)
    finally:
        srv.shutdown()
    return 0
