from __future__ import annotations

import json
import math
import subprocess
import sys
import tomllib
from pathlib import Path

import numpy as np
import pandas as pd

from ..build import provenance as P
from ..types import MEDIA, Diagnostic, Span, canonical, error
from . import files as F


class ApiError(Exception):
    def __init__(self, code: int, message: str, **extra) -> None:
        from ..types import ascii_text
        message = ascii_text(message)
        super().__init__(message)
        self.code = code
        self.message = message
        self.extra = extra


def external(m: str) -> str:
    return canonical(m)


def internal(m: str) -> str:
    return canonical(m)


def diag_json(d: Diagnostic, project=None, start: int | None = None, end: int | None = None) -> dict:
    out = {"level": d.level, "message": d.message, "hint": d.hint, "line": None, "col": None}
    if d.span is not None:
        out.update(line=d.span.line, col=d.span.col, end_line=d.span.end_line, end_col=d.span.end_col)
        p = Path(d.span.file)
        out["file"] = F.rel(project, p) if project is not None and p.is_absolute() else d.span.file
        if start is not None and start <= d.span.line <= (end if end is not None else d.span.line):
            out["block_line"] = d.span.line - start + 1
    return out


def jsonable(v):
    if isinstance(v, dict):
        return {str(k): jsonable(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [jsonable(x) for x in v]
    if isinstance(v, (np.bool_, bool)):
        return bool(v)
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating, float)):
        f = float(v)
        return f if math.isfinite(f) else None
    if v is None or isinstance(v, (str, int)):
        return v
    if v is pd.NaT:
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(v, np.ndarray):
        return [jsonable(x) for x in v.tolist()]
    return str(v)


def caption_of(spec) -> str | None:
    from ..spec.values import unquote
    fields = [f for f in spec.get("caption") if not f.qualifier]
    if not fields:
        return None
    try:
        return unquote(fields[0].raw.strip())
    except Exception:
        return fields[0].raw.strip()


def dataset(st, name: str):
    from ..data.store import find, load
    project = st.project
    path = find(name, project.data)
    if path is None:
        raise ApiError(404, f"no dataset {name!r} in {F.rel(project, project.data)}")
    side = path.with_name(name + ".meta.json")
    key = (str(path), F.mtime(path), F.mtime(side), F.mtime(project.spec_path))
    hit = st.cache.get(name)
    if hit is not None and hit[0] == key:
        return hit[1]
    ds = load(name, project.data)
    try:
        from ..spec.resolve import Resolver
        ds = Resolver(project.spec, "paper", project.data).apply_quantities(ds)
    except Exception:
        pass
    st.cache[name] = (key, ds)
    return ds


def project_payload(st) -> dict:
    from ..data.store import names
    from ..style.house import VERSIONS
    project = st.project
    figures = []
    for f in project.spec.figures:
        ds = st.figure_diagnostics(f.id)
        errors = sum(1 for d in ds if d.level == "error")
        figures.append({"id": f.id, "flags": list(f.flags), "kinds": [p.kind for p in f.panels],
                        "datasets": P.datasets(f), "ok": errors == 0,
                        "warnings": sum(1 for d in ds if d.level == "warning"), "errors": errors,
                        "caption": caption_of(f), "line": f.span.line})
    datasets = []
    for n in names(project.data):
        try:
            d = dataset(st, n)
            datasets.append({"name": n, "rows": len(d), "columns": len(d.columns)})
        except Exception as exc:
            datasets.append({"name": n, "rows": 0, "columns": 0, "error": f"{type(exc).__name__}: {exc}"})
    style = F.style_path(project)
    toml = project.figs / "figgleton.toml"
    scripts, run = F.scripts(project)
    loose = [diag_json(d, project) for d in st.loose]
    from ..build.engine import owner_of, owners
    ranges = owners(project)
    for d in project.diagnostics:
        if owner_of(d, ranges, project.spec_path) is None and d.level != "info":
            loose.append(diag_json(d, project))
    return {"name": project.root.name, "root": str(project.root), "style": project.style,
            "styles": list(VERSIONS),
            "venues": {external(m): project.venue(m) for m in MEDIA},
            "media": [external(m) for m in st.media],
            "all_media": [external(m) for m in MEDIA],
            "figures": figures, "datasets": datasets,
            "files": {"spec": F.rel(project, project.spec_path),
                      "style": F.rel(project, style) if style.is_file() else None,
                      "toml": F.rel(project, toml) if toml.is_file() else None,
                      "scripts": scripts, "run": run},
            "diagnostics": loose, "stamp": st.stamp,
            "running": st.runner.script if st.runner.active else None,
            "building": not st.builder.idle(), "progress": dict(getattr(st, "progress", {}) or {}),
            "stale": {f.id: st.stale_media(f.id) for f in project.spec.figures if f.id in getattr(st, "stale", {})}}


def out_url(project, path: Path) -> str:
    return "/out/" + path.resolve().relative_to(project.out.resolve()).as_posix()


def output_entry(project, medium: str, d: dict) -> dict:
    folder = project.out / medium
    name = d.get("name") or d["figure"]
    size = d.get("size") or [None, None]
    entry: dict = {"name": name, "variant": d.get("variant"), "width_in": size[0], "height_in": size[1]}
    exts = ("svg",) if medium == "web" else ("png", "pdf", "svg")
    for ext in exts:
        p = folder / f"{name}.{ext}"
        if p.exists():
            entry[ext] = out_url(project, p)
    if medium == "web":
        p = folder / f"{name}_dark.svg"
        entry["svg_dark"] = out_url(project, p) if p.exists() else None
        p = folder / f"{name}.png"
        if p.exists():
            entry["png"] = out_url(project, p)
    else:
        steps = d.get("steps") or []
        n = len(steps) if len(steps) > 1 else 0
        entry["steps"] = [out_url(project, folder / f"{name}_{k}.png") for k in range(1, n + 1)
                          if (folder / f"{name}_{k}.png").exists()]
    return entry


def outputs(project, fid: str) -> tuple[dict, dict]:
    got: dict = {}
    layout: dict = {}
    for medium in MEDIA:
        folder = project.out / medium
        if not folder.is_dir():
            continue
        entries = []
        for p in sorted(folder.glob("*.json")):
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(d, dict) and d.get("figure") == fid and "size" in d:
                entries.append(d)
        if not entries:
            continue
        primary = project.output_name(fid, medium)
        entries.sort(key=lambda d: (d.get("name") != primary, d.get("variant") or "", d.get("name") or ""))
        main = output_entry(project, medium, entries[0])
        if len(entries) > 1:
            main["variants"] = [output_entry(project, medium, d) for d in entries]
        got[external(medium)] = main
        if not layout or medium == "paper":
            layout = entries[0] if medium == "paper" or not layout else layout
    return got, layout


def provenance(st, fid: str) -> dict:
    project = st.project
    entries = P.load_manifest(project.out).get("entries", {})
    for m in (*st.media, *MEDIA):
        e = entries.get(f"{fid}/{m}")
        if e:
            return {"spec_hash": e.get("spec_hash"), "data": e.get("data", {}), "figgleton": e.get("figgleton"),
                    "style": e.get("style"), "git": e.get("git"), "medium": external(m)}
    return {}


def figure_payload(st, fid: str) -> dict:
    project = st.project
    spec = project.spec.figure(fid)
    if spec is None:
        raise ApiError(404, f"no figure {fid!r}")
    text = F.read_text(project.spec_path)
    start, end = F.block_range(project.spec, fid)
    outs, layout = outputs(project, fid)
    return {"id": fid, "text": F.block_text(text, start, end), "start_line": start, "end_line": end,
            "flags": list(spec.flags), "kinds": [p.kind for p in spec.panels],
            "datasets": P.datasets(spec), "caption": caption_of(spec), "outputs": outs, "layout": layout,
            "diagnostics": [diag_json(d, project, start, end) for d in st.figure_diagnostics(fid)],
            "provenance": provenance(st, fid), "stamp": st.stamp, "mtime": F.mtime(project.spec_path),
            "preview": dict(getattr(st, "previews", {}).get(fid) or {}),
            "stale": st.stale_media(fid) if hasattr(st, "stale_media") else []}


def wait(ev, timeout: float = 600.0) -> None:
    ev.wait(timeout)


def media_query(st, query: dict):
    from .server import media_list
    return media_list(query.get("media")) or st.media


def write_spec(st, text: str) -> None:
    project = st.project
    with st.lock:
        st.remember(project.spec_path, F.write_text(project.spec_path, text))
    st.reload()


def put_figure(st, fid: str, data: dict, query: dict) -> tuple[int, dict]:
    with st.lock:
        project = st.reload()
        if project.spec.figure(fid) is None:
            raise ApiError(404, f"no figure {fid!r}")
        if "text" not in data:
            raise ApiError(400, "body needs {text}")
        if data.get("mtime") is not None and not F.same_mtime(data["mtime"], F.mtime(project.spec_path)):
            raise ApiError(409, "project.figs changed on disk since it was read", mtime=F.mtime(project.spec_path))
        old_text = F.read_text(project.spec_path)
        start, end = F.block_range(project.spec, fid)
        rows = F.normalize_block(str(data["text"]))
        if F.splice(old_text, start, end, rows) == old_text:
            out = figure_payload(st, fid)
            out.update(ok=True, renamed=False, old_id=fid, unchanged=True)
            return 200, out
        file = str(project.spec_path)
        bad = [Diagnostic(d.level, d.message, Span(file, d.span.line + start - 1, d.span.col, d.span.end_line + start - 1,
                                                   d.span.end_col) if d.span else None, d.hint)
               for d in F.check_block(rows, file)]
        new_text = F.splice(old_text, start, end, rows)
        hi = start + max(len(rows), 1) - 1
        spec, diags = F.parse_errors(new_text, file, project.using())
        bad += F.new_errors(project.diagnostics, diags, start, hi)
        if bad:
            return 200, {"ok": False, "id": fid, "diagnostics": [diag_json(d, project, start, hi) for d in bad],
                         "start_line": start}
        new_id = next((f.id for f in spec.figures if start <= f.span.line <= hi), fid)
        write_spec(st, new_text)
    shown = preview_query(query)
    if shown and hasattr(st, "preview"):
        got = st.preview(new_id, shown)
        st.request_build([new_id], media_query(st, query))
        out = figure_payload(st, new_id)
        extra = [diag_json(d, st.project) for d in got.get("diagnostics") or [] if d.level == "error"]
        out["diagnostics"] = list(out["diagnostics"]) + extra
        out.update(ok=True, renamed=new_id != fid, old_id=fid, fast=True, building=True)
        return 200, out
    wait(st.request_build([new_id], media_query(st, query)))
    out = figure_payload(st, new_id)
    out.update(ok=True, renamed=new_id != fid, old_id=fid)
    return 200, out


def preview_query(query: dict) -> str | None:
    raw = str(query.get("preview") or "").strip()
    if raw == "web-dark":
        return raw
    m = canonical(raw)
    return m if m in MEDIA else None


def new_figure(st, data: dict, query: dict) -> tuple[int, dict]:
    from . import wizard
    name = str(data.get("dataset") or "").strip()
    if not name:
        raise ApiError(400, "body needs {dataset}")
    ds = dataset(st, name)
    with st.lock:
        project = st.reload()
        taken = [f.id for f in project.spec.figures]
        text, problems = wizard.block(ds, data, taken)
        rows = text.split("\n")
        fid = rows[0].split()[1]
        if fid in taken:
            raise ApiError(409, f"figure {fid!r} already exists")
        if problems:
            return 400, {"ok": False, "error": problems[0], "diagnostics": [{"level": "error", "message": p,
                                                                             "line": None, "col": None, "hint": None}
                                                                            for p in problems]}
        old_text = F.read_text(project.spec_path)
        new_text, start = F.append(old_text, rows)
        file = str(project.spec_path)
        spec, diags = F.parse_errors(new_text, file, project.using())
        bad = F.new_errors(project.diagnostics, diags, start, start + len(rows) - 1)
        if bad:
            return 200, {"ok": False, "text": text,
                         "diagnostics": [diag_json(d, project, start, start + len(rows) - 1) for d in bad]}
        write_spec(st, new_text)
    wait(st.request_build([fid], media_query(st, query)))
    out = figure_payload(st, fid)
    out["ok"] = True
    return 200, out


def delete_figure(st, fid: str) -> tuple[int, dict]:
    with st.lock:
        project = st.reload()
        if project.spec.figure(fid) is None:
            raise ApiError(404, f"no figure {fid!r}")
        text = F.read_text(project.spec_path)
        start, end = F.block_range(project.spec, fid)
        lines = text.splitlines(keepends=True)
        while end < len(lines) and not lines[end].strip():
            end += 1
        if end >= len(lines):
            while start > 1 and not lines[start - 2].strip():
                start -= 1
        bak = F.backup(project.spec_path)
        write_spec(st, F.splice(text, start, end, []))
    st.request_build([])
    return 200, {"ok": True, "id": fid, "backup": F.rel(st.project, bak)}


def get_file(st, query: dict) -> tuple[int, dict]:
    project = st.project
    path, kind = F.allowed(project, query.get("path", ""))
    if not path.is_file():
        return 200, {"path": F.rel(project, path), "kind": kind, "text": "", "mtime": None, "exists": False}
    try:
        text = F.read_text(path)
    except UnicodeDecodeError:
        raise ApiError(415, f"{query.get('path')} is not UTF-8 text")
    return 200, {"path": F.rel(project, path), "kind": kind, "text": text, "mtime": F.mtime(path), "exists": True}


def check_style(project, path: Path, text: str) -> list[Diagnostic]:
    tmp = path.with_name(".studio-check-" + path.name)
    tmp.write_bytes(text.encode("utf-8"))
    code = ("import json, sys\n"
            "from pathlib import Path\n"
            "from figgleton.stylesheet import default_name, error_line, load\n"
            "tmp, real = Path(sys.argv[1]), Path(sys.argv[2])\n"
            "try:\n"
            "    load(tmp, default_name(real))\n"
            "    print(json.dumps({'ok': True}))\n"
            "except BaseException as exc:\n"
            "    print(json.dumps({'ok': False, 'message': type(exc).__name__ + ': ' + str(exc),"
            " 'line': error_line(exc, tmp)}))\n")
    from .runner import environment
    try:
        r = subprocess.run([sys.executable, "-c", code, str(tmp), str(path)], cwd=str(project.root),
                           capture_output=True, text=True, timeout=120, env=environment())
    except subprocess.TimeoutExpired:
        return [error(f"{path.name}: import timed out", Span(str(path), 1))]
    finally:
        try:
            tmp.unlink()
        except OSError:
            pass
    lines = [ln for ln in r.stdout.splitlines() if ln.startswith("{")]
    if not lines:
        return [error(f"{path.name}: check failed: {(r.stderr or '').strip()[-400:]}", Span(str(path), 1))]
    got = json.loads(lines[-1])
    if got.get("ok"):
        return []
    return [error(got.get("message", "stylesheet failed"), Span(str(path), int(got.get("line") or 1)))]


def put_file(st, query: dict, data: dict) -> tuple[int, dict]:
    with st.lock:
        project = st.reload()
        path, kind = F.allowed(project, query.get("path", ""))
        if "text" not in data:
            raise ApiError(400, "body needs {text, mtime}")
        text = str(data["text"])
        current = F.mtime(path)
        if "mtime" in data and not F.same_mtime(data.get("mtime"), current):
            raise ApiError(409, f"{F.rel(project, path)} changed on disk since it was read", mtime=current)
        diags: list[Diagnostic] = []
        if kind == "spec":
            _, got = F.parse_errors(text, str(path), project.using())
            diags = F.new_errors(project.diagnostics, got, 0, -1)
        elif kind == "toml":
            try:
                tomllib.loads(text)
            except tomllib.TOMLDecodeError as exc:
                line = getattr(exc, "lineno", None) or 1
                diags = [error(f"figgleton.toml: {exc}", Span(str(path), int(line)))]
        elif kind == "meta":
            try:
                json.loads(text)
            except ValueError as exc:
                diags = [error(f"{path.name}: {exc}", Span(str(path), getattr(exc, "lineno", 1)))]
        elif kind == "style":
            diags = check_style(project, path, text)
        if any(d.level == "error" for d in diags):
            return 200, {"ok": False, "written": False, "path": F.rel(project, path), "mtime": current,
                         "diagnostics": [diag_json(d, project) for d in diags]}
        st.remember(path, F.write_text(path, text))
        st.cache.clear()
        project = st.reload()
    if kind in ("spec", "style", "toml"):
        st.request_build(None)
    elif kind == "meta":
        from ..build.engine import affected
        only = affected(project, [path])
        if only is None or only:
            st.request_build(only)
    return 200, {"ok": True, "written": True, "path": F.rel(project, path), "mtime": F.mtime(path),
                 "diagnostics": [diag_json(d, project) for d in diags]}


def column_info(ds, c: str) -> dict:
    s = ds.frame[c]
    m = ds.column_meta(c)
    q = m.quantity
    info = {"name": c, "dtype": str(s.dtype), "role": m.role, "symbol": q.symbol if q else None,
            "label": q.label if q else None, "unit": q.unit if q else None,
            "err_of": m.extra.get("of") if m.role == "err" else None, "flag_label": m.flag_label,
            "axis_label": ds.quantity(c).axis_label() if q else None}
    desc = ds.describe_column(c)
    for k in ("levels", "min", "max", "n_levels", "nan"):
        if k in desc:
            info[k] = jsonable(desc[k])
    return info


def grouped(q: str) -> str:
    parts, ops, buf, depth, quote = [], [], [], 0, None
    for c in q:
        if quote:
            buf.append(c)
            if c == quote:
                quote = None
            continue
        if c in "\"'":
            quote = c
        elif c in "([":
            depth += 1
        elif c in ")]":
            depth -= 1
        elif c in "&|" and depth == 0:
            parts.append("".join(buf).strip())
            ops.append(c)
            buf = []
            continue
        buf.append(c)
    parts.append("".join(buf).strip())
    if len(parts) == 1:
        return q
    out = f"({parts[0]})"
    for op, part in zip(ops, parts[1:]):
        out += f" {op} ({part})"
    return out


def data_payload(st, name: str, query: dict) -> dict:
    ds = dataset(st, name)
    frame = ds.frame
    q = (query.get("q") or "").strip()
    if q:
        from ..data.expr import evaluate_frame
        try:
            mask = np.asarray(evaluate_frame(q, frame), dtype=bool)
        except Exception as exc:
            loose = grouped(q)
            try:
                if loose == q:
                    raise exc
                mask = np.asarray(evaluate_frame(loose, frame), dtype=bool)
            except Exception:
                raise ApiError(400, f"filter: {exc}")
        if mask.shape != (len(frame),):
            raise ApiError(400, "filter must give one true/false per row")
        frame = frame[mask]
    sort = query.get("sort")
    if sort:
        if sort not in frame.columns:
            raise ApiError(400, f"no column {sort!r} to sort by")
        desc = str(query.get("desc", "0")).lower() in ("1", "true", "yes")
        frame = frame.sort_values(sort, ascending=not desc, kind="stable", na_position="last")
    try:
        offset = max(0, int(query.get("offset") or 0))
        limit = max(0, min(5000, int(query.get("limit") or 200)))
    except ValueError:
        raise ApiError(400, "offset and limit must be integers")
    page = frame.iloc[offset:offset + limit]
    rows = [{str(k): jsonable(v) for k, v in r.items()} for r in page.to_dict("records")]
    project = st.project
    used = [f.id for f in project.spec.figures if name in P.datasets(f)]
    return {"name": name, "rows_total": int(len(frame)), "rows_all": int(len(ds.frame)), "offset": offset,
            "limit": limit, "rows": rows, "columns": [column_info(ds, c) for c in ds.columns],
            "attrs": jsonable(ds.attrs), "source": F.rel(project, ds.source) if ds.source else None,
            "digest": ds.digest, "used_by": used}


ROLES = ("value", "key", "series", "err", "flag", "text")


QFIELDS = ("symbol", "label", "unit")


def blank(v) -> bool:
    return v is None or str(v).strip() == ""


def spec_quantity(project, ds, c: str):
    decls = {d.name: d for d in project.spec.quantities}
    if c in decls:
        return decls[c]
    m = ds.meta.get(c)
    if m is not None and m.quantity is not None and m.quantity.name in decls:
        return decls[m.quantity.name]
    return None


def quantity_edits(project, ds, raw_meta: dict, cols: dict) -> tuple[list, dict]:
    from ..spec.edit import QuantityEdit, expressible, symbol_text
    edits, rest = [], {}
    for c, change in cols.items():
        keys = [k for k in QFIELDS if k in change]
        if not keys:
            continue
        decl = spec_quantity(project, ds, c)
        side = raw_meta.get(c)
        side_q = side.quantity if side is not None else None
        cur = {"symbol": decl.symbol if decl else None, "label": decl.label if decl else None,
               "unit": decl.unit if decl else None}
        if decl is None and side_q is not None:
            cur = {"symbol": side_q.symbol, "label": side_q.label, "unit": side_q.unit}
        for k in keys:
            cur[k] = None if blank(change[k]) else str(change[k]).strip()
        q = QuantityEdit(decl.name if decl else c, symbol_text(cur["symbol"]), cur["label"], cur["unit"],
                         decl.extra if decl else "")
        if not expressible(q):
            rest[c] = {k: change[k] for k in keys}
            continue
        edits.append(q)
        cleared = {k: None for k in keys if cur[k] is None and side_q is not None and getattr(side_q, k)}
        if cleared:
            rest[c] = cleared
    return edits, rest


def write_quantities(st, edits: list) -> bool:
    from ..spec.edit import set_quantities
    from ..spec.parser import parse
    project = st.project
    path = project.spec_path
    text = F.read_text(path)
    new = set_quantities(text, project.spec, edits)
    if new == text:
        return False
    got, diags = parse(new, str(path))
    decls = {d.name: d for d in got.quantities}
    for q in edits:
        d = decls.get(q.name)
        if q.empty():
            continue
        if d is None or (d.symbol, d.label, d.unit) != (q.symbol, q.label, q.unit):
            raise ApiError(400, f"cannot write quantity {q.name!r} into {path.name}")
    before = {(d.message, d.span.line if d.span else None) for d in parse(text, str(path))[1]}
    if any(d.level == "error" for d in diags if (d.message, d.span.line if d.span else None) not in before):
        raise ApiError(400, f"quantity edit would break {path.name}")
    st.remember(path, F.write_text(path, new))
    return True


def write_sidecar(st, ds, name: str, raw: dict, side, cols: dict) -> None:
    from ..data.meta import ColumnMeta
    from ..data.store import sidecar_dict
    meta = {c: ColumnMeta.from_dict(c, m) for c, m in (raw.get("columns") or {}).items()}
    for c in ds.columns:
        if c not in meta and c in ds.meta:
            meta[c] = ds.meta[c]
    for c, change in cols.items():
        m = meta.get(c, ColumnMeta())
        d = m.as_dict()
        if change.get("role"):
            d["role"] = change["role"]
        q = dict(d.get("quantity") or {})
        for k in QFIELDS:
            if k in change:
                if blank(change[k]):
                    q.pop(k, None)
                else:
                    q[k] = str(change[k])
        q.pop("name", None)
        if q:
            d["quantity"] = q
        else:
            d.pop("quantity", None)
        if "flag_label" in change:
            if blank(change["flag_label"]):
                d.pop("flag_label", None)
            else:
                d["flag_label"] = str(change["flag_label"])
        if "err_of" in change and d.get("role") == "err":
            extra = dict(d.get("extra") or {})
            extra["of"] = change["err_of"] or None
            d["extra"] = extra
        meta[c] = ColumnMeta.from_dict(c, d)
    order = raw.get("order") or list(ds.columns)
    order = [c for c in order if c in ds.columns] + [c for c in ds.columns if c not in order]
    attrs = raw.get("attrs") if "attrs" in raw else ds.attrs
    out = sidecar_dict(name, meta, attrs, order)
    for k, v in raw.items():
        if k not in out:
            out[k] = v
    st.remember(side, F.write_text(side, json.dumps(out, indent=1, sort_keys=True) + "\n"))


def put_meta(st, name: str, data: dict) -> tuple[int, dict]:
    from ..data.meta import ColumnMeta
    cols = data.get("columns")
    if not isinstance(cols, dict):
        raise ApiError(400, "body needs {columns: {col: {...}}}")
    with st.lock:
        project = st.reload()
        ds = dataset(st, name)
        side = ds.source.with_name(name + ".meta.json") if ds.source else project.data / f"{name}.meta.json"
        F.allowed(project, F.rel(project, side))
        for c, change in cols.items():
            if c not in ds.columns:
                raise ApiError(400, f"dataset {name!r} has no column {c!r}")
            if not isinstance(change, dict):
                raise ApiError(400, f"column {c!r}: expected an object")
            if change.get("role") and change["role"] not in ROLES:
                raise ApiError(400, f"role must be one of {', '.join(ROLES)}")
        raw: dict = {}
        if side.is_file():
            try:
                raw = json.loads(F.read_text(side))
            except ValueError:
                raw = {}
        raw_meta = {c: ColumnMeta.from_dict(c, m) for c, m in (raw.get("columns") or {}).items()}
        edits, rest = quantity_edits(project, ds, raw_meta, cols)
        for c, change in cols.items():
            other = {k: v for k, v in change.items() if k in ("role", "flag_label", "err_of")}
            if other:
                rest[c] = dict(rest.get(c, {}), **other)
        spec_written = write_quantities(st, edits) if edits else False
        if rest:
            write_sidecar(st, ds, name, raw, side, rest)
        st.cache.clear()
        project = st.reload()
    written = ([F.rel(project, project.spec_path)] if spec_written else []) + ([F.rel(project, side)] if rest else [])
    if spec_written:
        st.request_build(None)
    elif rest:
        from ..build.engine import affected
        only = affected(project, [side])
        if only is None or only:
            st.request_build(only)
    out = data_payload(st, name, {})
    out.update(volatile=bool(rest), written=written, spec_mtime=F.mtime(project.spec_path),
               volatile_columns=sorted(rest))
    return 200, out


def run_script(st, data: dict) -> tuple[int, dict]:
    from .runner import Busy
    from .server import data_snapshot
    project = st.reload()
    path, kind = F.allowed(project, str(data.get("path") or ""))
    if kind != "script":
        raise ApiError(403, f"{data.get('path')} is not a data script")
    if not path.is_file():
        raise ApiError(404, f"{data.get('path')} does not exist")
    args = data.get("args") or []
    if not isinstance(args, list):
        raise ApiError(400, "args must be a list of strings")
    try:
        st.runner.start(path, F.rel(project, path), project.root, [str(a) for a in args], data_snapshot(project))
    except Busy as exc:
        raise ApiError(409, str(exc))
    return 200, {"started": True, "script": F.rel(project, path)}


def stop_script(st) -> tuple[int, dict]:
    script = st.runner.script if st.runner.active else None
    return 200, {"stopped": st.runner.stop(), "script": script}


def quickplot(st, data: dict) -> tuple[int, dict]:
    from . import quick
    from .server import internal
    name = str(data.get("dataset") or "").strip()
    if not name:
        raise ApiError(400, "body needs {dataset}")
    ds = dataset(st, name)
    project = st.project
    medium = internal(str(data.get("medium") or "paper"))
    if medium not in MEDIA:
        raise ApiError(400, f"unknown medium {data.get('medium')!r}")
    try:
        plan = quick.plan(ds, data, [f.id for f in project.spec.figures])
    except ValueError as exc:
        raise ApiError(400, str(exc))
    text = F.read_text(project.spec_path).replace("\r\n", "\n")
    full = text.rstrip("\n") + "\n\n" + plan["text"] + "\n"
    with st.render_lock:
        st.quick_n += 1
        n = st.quick_n
        out = project.out / quick.QUICK
        out.mkdir(parents=True, exist_ok=True)
        for old in out.glob("quick*.png"):
            try:
                old.unlink()
            except OSError:
                pass
        root = project.data
        try:
            if plan["hist"]:
                root = quick.hist_root(ds, plan["hist"], project.out)
            files, diags = quick.render(project, full, plan["id"], medium, root, out / f"quick{n}")
        except Exception as exc:
            files, diags = [], [error(f"quickplot failed: {type(exc).__name__}: {exc}")]
    pngs = [p for p in files if p.suffix == ".png"]
    ok = bool(pngs) and not any(d.level == "error" for d in diags)
    return 200, {"ok": ok, "png": out_url(project, pngs[0]) if pngs else None, "spec_text": plan["text"],
                 "id": plan["id"], "kind": plan["kind"], "medium": external(medium),
                 "diagnostics": [{"level": d.level, "message": d.message, "hint": d.hint, "line": None,
                                  "col": None} for d in diags if d.level != "info"]}


def kinds_payload(st) -> list[dict]:
    from ..kinds import load_all
    from ..kinds.base import lookup, names
    load_all()
    out: dict[str, dict] = {}
    with st.project.using():
        for n in names():
            kind, _ = lookup(n)
            if kind is None:
                continue
            entry = out.get(kind.name)
            if entry is None:
                own = {f.name for f in kind.fields}
                fields = []
                for fname, f in sorted(kind.field_specs().items(), key=lambda kv: (kv[0] not in own, kv[0])):
                    parse = getattr(f.parse, "__name__", "text")
                    doc = parse + ("" if f.default is None else f" = {f.default!r}")
                    fields.append({"name": fname, "keyed": f.keyed, "multi": f.multi, "own": fname in own,
                                   "doc": doc})
                entry = out[kind.name] = {"name": kind.name, "aliases": [], "fields": fields}
            if n != kind.name and n not in entry["aliases"]:
                entry["aliases"].append(n)
    return [out[k] for k in sorted(out)]


def build_now(st, data: dict) -> tuple[int, dict]:
    from .server import media_list
    figs = data.get("figures")
    only = None if not figs else [str(f) for f in figs]
    ev = st.request_build(only, media_list(data.get("media")))
    if data.get("wait"):
        wait(ev)
    return 200, {"queued": True, "stamp": st.stamp}


def route(st, method: str, path: str, query: dict, data: dict) -> tuple[int, object]:
    from urllib.parse import unquote
    parts = [unquote(p) for p in path.split("/") if p][1:]
    try:
        if parts == ["project"] and method in ("GET", "HEAD"):
            return 200, project_payload(st)
        if parts == ["kinds"] and method in ("GET", "HEAD"):
            return 200, kinds_payload(st)
        if parts == ["figure"] and method == "POST":
            return new_figure(st, data, query)
        if len(parts) == 2 and parts[0] == "figure":
            if method in ("GET", "HEAD"):
                return 200, figure_payload(st, parts[1])
            if method == "PUT":
                return put_figure(st, parts[1], data, query)
            if method == "DELETE":
                return delete_figure(st, parts[1])
        if parts == ["file"]:
            if method in ("GET", "HEAD"):
                return get_file(st, query)
            if method == "PUT":
                return put_file(st, query, data)
        if len(parts) == 2 and parts[0] == "data" and method in ("GET", "HEAD"):
            return 200, data_payload(st, parts[1], query)
        if len(parts) == 3 and parts[0] == "data" and parts[2] == "meta" and method == "PUT":
            return put_meta(st, parts[1], data)
        if parts == ["run"] and method == "POST":
            return run_script(st, data)
        if parts == ["run", "stop"] and method == "POST":
            return stop_script(st)
        if parts == ["quickplot"] and method == "POST":
            return quickplot(st, data)
        if parts == ["focus"] and method == "POST":
            fid = data.get("figure")
            shown = data.get("medium")
            return 200, st.set_focus(str(fid) if fid else None, str(shown) if shown else None)
        if parts == ["build"] and method == "POST":
            return build_now(st, data)
        if parts == ["resolve"] and method in ("GET", "HEAD", "POST"):
            from .symbols import resolve
            return 200, resolve(st, query, data)
    except F.Forbidden as exc:
        raise ApiError(403, str(exc))
    except F.Conflict as exc:
        raise ApiError(409, str(exc))
    raise ApiError(404, f"no route {method} {path}")
