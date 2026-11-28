from __future__ import annotations

import hashlib
import json
import subprocess
from functools import lru_cache
from pathlib import Path

from ..data.store import digest_file, find
from ..spec.ast import FigureSpec
from ..spec.parser import lines_of
from ..spec.values import split_top, unquote

MANIFEST = "manifest.json"
SCHEMA = 1


def sha(*parts: str) -> str:
    h = hashlib.sha256()
    for p in parts:
        h.update(p.encode("utf-8"))
        h.update(b"\0")
    return h.hexdigest()[:16]


def blocks(text: str, file: str, figures: list[FigureSpec]) -> tuple[str, dict[str, str]]:
    starts = {f.span.line: f.id for f in figures}
    header: list[str] = []
    out: dict[str, list[str]] = {fid: [] for fid in starts.values()}
    owner = None
    for ln in lines_of(text, file):
        if ln.indent == 0:
            owner = starts.get(ln.span.line)
        row = " " * ln.indent + ln.text
        (out[owner] if owner is not None else header).append(row)
    return "\n".join(header), {k: "\n".join(v) for k, v in out.items()}


def raw_block(text: str, figure: FigureSpec, figures: list[FigureSpec]) -> list[tuple[int, str]]:
    starts = sorted(f.span.line for f in figures)
    nxt = [s for s in starts if s > figure.span.line]
    end = nxt[0] - 1 if nxt else None
    rows = text.splitlines()
    picked = list(enumerate(rows, 1))[figure.span.line - 1:end]
    while picked and not picked[-1][1].strip():
        picked.pop()
    return picked


def field_values(figure: FigureSpec) -> list[tuple[str, str]]:
    out = [(f.key, f.raw) for f in figure.fields]
    for p in figure.panels:
        out.extend((f.key, f.raw) for f in p.fields)
    return out


def datasets(figure: FigureSpec) -> list[str]:
    names: list[str] = []
    for p in figure.panels:
        if p.name and p.name not in names:
            names.append(p.name)
    for key, raw in field_values(figure):
        if key == "data":
            for item in split_top(raw, ","):
                n = unquote(item.strip())
                if n and n not in names:
                    names.append(n)
    return names


def modules(figure: FigureSpec, header_fields: list[tuple[str, str]], base: Path) -> list[Path]:
    out: list[Path] = []
    for _, raw in field_values(figure) + header_fields:
        for word in raw.replace(",", " ").split():
            w = unquote(word)
            if w.endswith(".py"):
                p = (base / w).resolve()
                if p.exists() and p not in out:
                    out.append(p)
    return out


def data_digests(names: list[str], root: Path) -> dict[str, str]:
    out = {}
    for n in names:
        p = find(n, root)
        if p is None:
            out[n] = "missing"
            continue
        side = p.parent / (p.name[: -len(p.suffix)] + ".meta.json")
        d = digest_file(p)
        if side.exists():
            d = sha(d, digest_file(side))
        out[n] = d
    return out


def source_digests(paths: list[Path]) -> dict[str, str]:
    return {p.name: digest_file(p) for p in paths}


@lru_cache(maxsize=8)
def git_commit(path: str) -> str | None:
    try:
        r = subprocess.run(["git", "-C", path, "rev-parse", "HEAD"], capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None


def keywords(spec_hash: str, data: dict[str, str], style: str, version: str) -> str:
    parts = [f"figgleton {version}", f"style {style}", f"spec {spec_hash}"]
    parts += [f"data {k}={v}" for k, v in sorted(data.items())]
    return "; ".join(parts)


def load_manifest(out: Path) -> dict:
    p = out / MANIFEST
    if not p.exists():
        return {"schema": SCHEMA, "entries": {}}
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {"schema": SCHEMA, "entries": {}}
    if d.get("schema") != SCHEMA:
        return {"schema": SCHEMA, "entries": {}}
    d.setdefault("entries", {})
    return d


def save_manifest(out: Path, manifest: dict) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    p = out / MANIFEST
    manifest["entries"] = dict(sorted(manifest["entries"].items()))
    text = json.dumps(manifest, indent=1, sort_keys=True) + "\n"
    if not p.exists() or p.read_text(encoding="utf-8") != text:
        p.write_text(text, encoding="utf-8")
    return p
