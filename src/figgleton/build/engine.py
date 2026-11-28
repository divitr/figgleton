from __future__ import annotations

import json
import multiprocessing
import os
import shutil
import subprocess
import traceback
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from ..types import MEDIA, Diagnostic, Span, error, media_list, warning
from . import provenance as P
from .output import FORMATS, emit, write_index
from .project import Project, open_project

LEVELS = {"error": 0, "warning": 1, "info": 2}
HOOKS: list[Callable[["Result"], None]] = []


@dataclass
class Job:
    figure: str
    medium: str
    dark: bool
    hash: str
    spec_hash: str
    data: dict[str, str]
    sources: dict[str, str]

    @property
    def key(self) -> str:
        return f"{self.figure}/{self.medium}" + ("/dark" if self.dark else "")


@dataclass
class Result:
    written: list[Path] = field(default_factory=list)
    diagnostics: list[Diagnostic] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    built: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    files: dict[str, list[Path]] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not any(d.level == "error" for d in self.diagnostics)


def on_build(fn: Callable[[Result], None]) -> Callable[[Result], None]:
    if fn not in HOOKS:
        HOOKS.append(fn)
    return fn


CODE_HASH: list[str] = []


def code_hash() -> str:
    if not CODE_HASH:
        import hashlib
        root = Path(__file__).resolve().parents[1]
        h = hashlib.sha256()
        for p in sorted(root.rglob("*.py")):
            h.update(str(p.relative_to(root)).encode())
            h.update(p.read_bytes())
        CODE_HASH.append(h.hexdigest()[:12])
    return CODE_HASH[0]


def version() -> str:
    from .. import __version__
    return f"{__version__}+{code_hash()}"


def span_key(d: Diagnostic):
    s = d.span
    if s is None:
        return (1, "", 0, 0, LEVELS.get(d.level, 3), d.message)
    return (0, s.file, s.line, s.col, LEVELS.get(d.level, 3), d.message)


def tidy(diags: list[Diagnostic]) -> list[Diagnostic]:
    seen, out = set(), []
    for d in diags:
        k = (d.level, d.message, d.span, d.hint)
        if k not in seen:
            seen.add(k)
            out.append(d)
    return sorted(out, key=span_key)


def diag_to_dict(d: Diagnostic) -> dict:
    return d.as_dict()


def diag_from_dict(d: dict) -> Diagnostic:
    span = None
    if d.get("file") is not None:
        span = Span(d["file"], d.get("line", 0), d.get("col", 0), d.get("end_line", 0), d.get("end_col", 0))
    return Diagnostic(d.get("level", "warning"), d.get("message", ""), span, d.get("hint"))


def owners(project: Project) -> list[tuple[int, int, str]]:
    starts = sorted((f.span.line, f.id) for f in project.spec.figures)
    out = []
    for i, (line, fid) in enumerate(starts):
        end = starts[i + 1][0] - 1 if i + 1 < len(starts) else 10 ** 9
        out.append((line, end, fid))
    return out


def owner_of(d: Diagnostic, ranges: list[tuple[int, int, str]], spec_path: Path) -> str | None:
    if d.span is None or Path(d.span.file).resolve() != spec_path.resolve():
        return None
    for a, b, fid in ranges:
        if a <= d.span.line <= b:
            return fid
    return None


def split_quantities(header: str, text: str, project: Project) -> tuple[str, dict[str, str]]:
    rows = header.split("\n")
    out, inside = [], False
    for row in rows:
        if row and not row[0].isspace():
            inside = row.split(":", 1)[0].strip() == "quantities"
            if inside:
                continue
        elif inside and row.strip():
            continue
        out.append(row)
    lines = text.splitlines()
    qlines = {}
    for d in project.spec.quantities:
        if 0 < d.span.line <= len(lines):
            qlines.setdefault(d.name, []).append(lines[d.span.line - 1].split("#", 1)[0].strip())
    return "\n".join(out), {k: "\n".join(v) for k, v in qlines.items()}


def dataset_names(project: Project, names: list[str]) -> set[str] | None:
    got: set[str] = set()
    for n in names:
        side = project.data / f"{n}.meta.json"
        try:
            raw = json.loads(side.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        cols = raw.get("columns") or {}
        got.update(cols)
        got.update(raw.get("order") or [])
        for m in cols.values():
            q = (m or {}).get("quantity") or {}
            if q.get("name"):
                got.add(q["name"])
    return got


def quantities_for(project: Project, spec, block: str, qlines: dict[str, str]) -> list[str]:
    if not qlines:
        return []
    names = dataset_names(project, P.datasets(spec))
    if names is None:
        return [qlines[k] for k in sorted(qlines)]
    import re
    names |= set(re.findall(r"[A-Za-z_][\w\-]*", block))
    return [qlines[k] for k in sorted(qlines) if k in names]


def plan_jobs(project: Project, media: tuple[str, ...], only: list[str] | None = None,
              style: str | None = None) -> list[Job]:
    media = media_list(media)
    text = project.spec_path.read_text(encoding="utf-8")
    header, blocks = P.blocks(text, str(project.spec_path), project.spec.figures)
    header, qlines = split_quantities(header, text, project)
    header_fields = [(f.key, f.raw) for f in project.spec.fields]
    style = style or project.style
    jobs = []
    for spec in project.spec.figures:
        if only and spec.id not in only:
            continue
        data = P.data_digests(P.datasets(spec), project.data)
        sources = P.source_digests(P.modules(spec, header_fields, project.figs))
        block = blocks.get(spec.id, "")
        spec_hash = P.sha(header, block, *quantities_for(project, spec, block, qlines))
        for medium in media:
            cfg = json.dumps({"venue": project.venue(medium), "name": project.output_name(spec.id, medium),
                              "names": project.name_table(spec.id, medium), "out": str(project.out)},
                             sort_keys=True)
            for dark in ((False, True) if medium == "web" else (False,)):
                h = P.sha(version(), style, medium, str(dark), spec_hash, cfg,
                          json.dumps(data, sort_keys=True), json.dumps(sources, sort_keys=True),
                          project.stylesheet_hash, "palette " + project.palette)
                jobs.append(Job(spec.id, medium, dark, h, spec_hash, data, sources))
    return jobs


def run(project: Project, job: Job, kw: str | None) -> dict:
    import logging
    logging.getLogger("fontTools").setLevel(logging.ERROR)
    with project.using():
        return run_scoped(project, job, kw)


def run_scoped(project: Project, job: Job, kw: str | None) -> dict:
    from ..kinds import load_all
    from ..render import close, render
    from ..spec.resolve import resolve
    from ..style.theme import theme
    from .fast import tune
    load_all()
    tune()
    diags: list[Diagnostic] = []
    files: list[Path] = []
    spec = project.spec.figure(job.figure)
    if spec is None:
        return {"files": [], "diagnostics": [error(f"no figure {job.figure!r}")]}
    try:
        plans, ds = resolve(project.spec, spec, job.medium, project.data)
        diags.extend(ds)
        if any(d.level == "error" for d in ds):
            return {"files": [], "diagnostics": diags}
        th = theme(version=project.style, venue_spec=project.venue(job.medium), medium=job.medium,
                   dark=job.dark, series=project.spec.series)
        for plan in plans:
            r = None
            try:
                r = render(plan, th)
                diags.extend(r.diagnostics)
                name = project.output_name(plan.id, job.medium, plan.variant)
                files.extend(emit(r, plan, project.out, job.medium, name, job.dark, kw))
            except Exception as exc:
                tb = traceback.format_exc(limit=6).strip().splitlines()
                diags.append(error(f"{plan.name} ({job.medium}) failed: {type(exc).__name__}: {exc}", spec.span,
                                   tb[-3].strip() if len(tb) >= 3 else None))
            finally:
                if r is not None:
                    close(r)
    except Exception as exc:
        diags.append(error(f"{job.figure} ({job.medium}) failed: {type(exc).__name__}: {exc}", spec.span))
    return {"files": files, "diagnostics": diags}


CACHE: dict[tuple[str, int], Project] = {}


def cached_project(spec_path: str) -> Project:
    root = Path(spec_path).parent
    stamp = [Path(spec_path).stat().st_mtime_ns]
    for name in ("figgleton.toml",):
        p = root / name
        stamp.append(p.stat().st_mtime_ns if p.exists() else 0)
    key = (spec_path, tuple(stamp))
    project = CACHE.get(key)
    if project is None:
        CACHE.clear()
        project = CACHE[key] = open_project(spec_path)
    return project


def work(spec_path: str, job: Job, kw: str | None) -> dict:
    try:
        project = cached_project(spec_path)
        return run(project, job, kw)
    except Exception as exc:
        return {"files": [], "diagnostics": [error(f"{job.key} crashed: {type(exc).__name__}: {exc}")]}


def workers(jobs: int | None, n: int) -> int:
    if jobs is not None:
        return max(1, min(jobs, n))
    if n <= 2:
        return 1
    return max(1, min(os.cpu_count() or 1, n, 8))


def execute(project: Project, todo: list[tuple[Job, str]], nworkers: int, pool=None) -> dict[str, dict]:
    results: dict[str, dict] = {}
    if pool is not None and todo:
        return pool.run(str(project.spec_path), project.stylesheet_hash, todo)
    if nworkers <= 1:
        for job, kw in todo:
            try:
                results[job.key] = run(project, job, kw)
            except Exception as exc:
                results[job.key] = {"files": [], "diagnostics": [error(f"{job.key} crashed: {exc}")]}
        return results
    ctx = multiprocessing.get_context("spawn")
    with ProcessPoolExecutor(max_workers=nworkers, mp_context=ctx) as pool:
        futs = {job.key: pool.submit(work, str(project.spec_path), job, kw) for job, kw in todo}
        for key, fut in futs.items():
            try:
                results[key] = fut.result()
            except Exception as exc:
                results[key] = {"files": [], "diagnostics": [error(f"{key} crashed in worker: {exc}")]}
    return results


def gate(project: Project) -> tuple[bool, set[str], list[Diagnostic]]:
    ranges = owners(project)
    broken: set[str] = set()
    fatal = False
    for d in project.diagnostics:
        if d.level != "error":
            continue
        fid = owner_of(d, ranges, project.spec_path)
        if fid is None:
            fatal = True
        else:
            broken.add(fid)
    return fatal, broken, list(project.diagnostics)


def build(project: Project, media: tuple[str, ...] | None = None, only: list[str] | None = None,
          force: bool = False, jobs: int | None = None, hooks: bool = True, lint: bool = True,
          pool=None) -> Result:
    media = media_list(media) or project.media
    res = Result()
    fatal, broken, diags = gate(project)
    res.diagnostics.extend(diags)
    for m in media:
        if m not in MEDIA:
            res.diagnostics.append(error(f"unknown medium {m!r}", None, f"choose from {', '.join(MEDIA)}"))
            fatal = True
    if only:
        from ..spec.diagnostics import suggest
        ids = [f.id for f in project.spec.figures]
        for o in only:
            if o not in ids:
                res.diagnostics.append(error(f"no figure {o!r}", None, suggest(o, ids)))
    if fatal:
        res.diagnostics = tidy(res.diagnostics)
        return finish_hooks(res, hooks)
    manifest = P.load_manifest(project.out)
    entries = manifest["entries"]
    style = project.style
    todo = []
    for job in plan_jobs(project, media, only):
        if job.figure in broken:
            res.failed.append(job.key)
            continue
        old = entries.get(job.key)
        if not force and old and old.get("hash") == job.hash and all((project.out / f).exists() for f in old["files"]):
            res.skipped.append(job.key)
            res.files[job.key] = [project.out / f for f in old["files"]]
            res.diagnostics.extend(diag_from_dict(d) for d in old.get("diagnostics", []))
            continue
        kw = P.keywords(job.spec_hash, job.data, style, version()) + f"; palette {project.palette}"
        if project.stylesheet is not None:
            kw += f"; stylesheet {project.stylesheet.name}={project.stylesheet_hash}"
        todo.append((job, kw))
    results = execute(project, todo, workers(jobs, len(todo)), pool)
    commit = P.git_commit(str(project.root))
    for job, _ in todo:
        got = results.get(job.key, {"files": [], "diagnostics": [error(f"{job.key}: no result")]})
        files = [Path(f) for f in got["files"]]
        jd = list(got["diagnostics"])
        res.diagnostics.extend(jd)
        res.written.extend(files)
        res.files[job.key] = files
        old = entries.get(job.key)
        rel = sorted(str(f.relative_to(project.out)) if f.is_relative_to(project.out) else str(f) for f in files)
        if any(d.level == "error" for d in jd):
            res.failed.append(job.key)
            if old and all((project.out / f).exists() for f in old.get("files", [])):
                res.files[job.key] = [project.out / f for f in old["files"]]
            else:
                entries.pop(job.key, None)
            continue
        if old:
            for stale in set(old.get("files", [])) - set(rel):
                p = project.out / stale
                if p.exists() and p.is_file():
                    p.unlink()
        res.built.append(job.key)
        entries[job.key] = {"figure": job.figure, "medium": job.medium, "dark": job.dark, "files": rel,
                            "hash": job.hash, "spec_hash": job.spec_hash, "data": job.data,
                            "sources": job.sources, "git": commit, "figgleton": version(), "style": style,
                            "palette": project.palette,
                            "diagnostics": [diag_to_dict(d) for d in tidy(jd) if d.level != "error"]}
        if project.stylesheet is not None:
            entries[job.key]["stylesheet"] = stylesheet_record(project)
    ids = {f.id for f in project.spec.figures}
    for k in [k for k, e in entries.items() if e.get("figure") not in ids]:
        entries.pop(k)
    if todo or not (project.out / P.MANIFEST).exists():
        P.save_manifest(project.out, manifest)
    for m in media:
        write_index(project.out, m)
    if lint and not only:
        res.diagnostics.extend(consistency(project, media))
    res.diagnostics = tidy(res.diagnostics)
    return finish_hooks(res, hooks)


def consistency(project: Project, media: tuple[str, ...]) -> list[Diagnostic]:
    try:
        from ..lint import lint as run_lint
        return run_lint(project, media)
    except Exception as exc:
        return [warning(f"consistency: lint failed: {type(exc).__name__}: {exc}")]


def stylesheet_record(project: Project) -> dict:
    sheet = project.stylesheet
    root = project.root
    files = {}
    for path, digest in sheet.files().items():
        p = Path(path)
        files[str(p.relative_to(root)) if p.is_relative_to(root) else p.name] = digest
    return {"name": sheet.name, "hash": sheet.hash, "chain": [s.name for s in sheet.chain], "files": files}


def finish_hooks(res: Result, hooks: bool) -> Result:
    if hooks:
        for fn in list(HOOKS):
            try:
                fn(res)
            except Exception as exc:
                res.diagnostics.append(warning(f"on_build hook failed: {exc}"))
    return res


def final(project: Project) -> list[Diagnostic]:
    docs = project.final_documents()
    if not docs:
        return [Diagnostic("info", "no [final] documents in figgleton.toml; skipped latexmk")]
    exe = shutil.which("latexmk")
    if exe is None:
        return [warning("latexmk not found; skipped final documents")]
    out = []
    for doc in docs:
        if not doc.exists():
            out.append(error(f"final document {doc} not found", Span(str(project.figs / "figgleton.toml"), 1)))
            continue
        try:
            r = subprocess.run([exe, "-pdf", "-interaction=nonstopmode", "-halt-on-error", doc.name],
                               cwd=doc.parent, capture_output=True, text=True, timeout=600)
        except (OSError, subprocess.SubprocessError) as exc:
            out.append(error(f"latexmk {doc.name}: {exc}", Span(str(doc), 1)))
            continue
        if r.returncode != 0:
            lines = [ln for ln in (r.stdout + r.stderr).splitlines() if ln.startswith("!") or "Error" in ln]
            out.append(error(f"latexmk {doc.name} failed", Span(str(doc), 1), "; ".join(lines[:3]) or None))
        else:
            out.append(Diagnostic("info", f"latexmk {doc.name} ok"))
    return out


def explain(project: Project, fid: str, media: tuple[str, ...] | None = None) -> dict:
    spec = project.spec.figure(fid)
    if spec is None:
        return {}
    media = media_list(media) or tuple(MEDIA)
    text = project.spec_path.read_text(encoding="utf-8")
    manifest = P.load_manifest(project.out)["entries"]
    jobs = plan_jobs(project, media, [fid])
    rows = []
    for job in jobs:
        old = manifest.get(job.key)
        state = "never built" if old is None else ("up to date" if old.get("hash") == job.hash else "stale")
        rows.append({"key": job.key, "hash": job.hash, "state": state, "files": (old or {}).get("files", []),
                     "git": (old or {}).get("git")})
    first = jobs[0] if jobs else None
    return {"figure": fid, "spec": P.raw_block(text, spec, project.spec.figures),
            "stylesheet": stylesheet_record(project) if project.stylesheet is not None else None,
            "spec_hash": first.spec_hash if first else None, "data": first.data if first else {},
            "sources": first.sources if first else {}, "outputs": rows, "figgleton": version(),
            "style": project.style, "palette": project.palette, "file": str(project.spec_path)}


def affected(project: Project, changed: list[Path]) -> list[str] | None:
    style_files = set(project.stylesheet.files()) if project.stylesheet is not None else set()
    for p in changed:
        p = Path(p).resolve()
        if p == project.spec_path.resolve() or p.name == "figgleton.toml" or str(p) in style_files:
            return None
    out = []
    data_root = project.data.resolve()
    for spec in project.spec.figures:
        ds = P.datasets(spec)
        mods = {m.name for m in P.modules(spec, [(f.key, f.raw) for f in project.spec.fields], project.figs)}
        for p in changed:
            p = Path(p).resolve()
            stem = p.name.split(".")[0]
            if (p.parent == data_root and stem in ds) or p.name in mods:
                out.append(spec.id)
                break
    return out
