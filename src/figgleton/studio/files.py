from __future__ import annotations

import os
import re
import shutil
from collections import Counter
from pathlib import Path

from ..spec.parser import FIGURE, lines_of, parse
from ..types import Diagnostic, Span, error

ENDINGS = "\r\n\x0b\x0c\x1c\x1d\x1e\x85\u2028\u2029"
MAIN = re.compile(r"^if\s+__name__\s*==\s*['\"]__main__['\"]\s*:", re.M)
SKIP = {"__pycache__", ".git", ".venv", "node_modules"}


class Conflict(Exception):
    pass


class Forbidden(Exception):
    pass


def read_text(path: Path) -> str:
    return path.read_bytes().decode("utf-8")


def write_text(path: Path, text: str) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name("." + path.name + ".studio-tmp")
    tmp.write_bytes(text.encode("utf-8"))
    os.replace(tmp, path)
    return path.stat().st_mtime_ns


def mtime(path: Path) -> float | None:
    try:
        return path.stat().st_mtime
    except OSError:
        return None


def same_mtime(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    return abs(float(a) - float(b)) < 1e-6


def rel(project, path: Path) -> str:
    p = Path(path).resolve()
    root = project.root.resolve()
    return p.relative_to(root).as_posix() if p.is_relative_to(root) else str(p)


def style_path(project) -> Path:
    if project.stylesheet_path is not None:
        return Path(project.stylesheet_path).resolve()
    return (project.figs / "style.py").resolve()


def toml_scripts(project) -> list[Path]:
    got = project.config.get("scripts") or []
    if isinstance(got, str):
        got = [got]
    out = []
    for s in got:
        p = Path(str(s)).expanduser()
        if not p.is_absolute():
            cand = [project.root / p, project.figs / p]
            p = next((c for c in cand if c.exists()), cand[0])
        out.append(p.resolve())
    return out


def py_files(project) -> list[Path]:
    out: list[Path] = []
    sheet = style_path(project)
    for folder in dict.fromkeys((project.figs.resolve(), project.root.resolve())):
        if not folder.is_dir():
            continue
        for p in sorted(folder.glob("*.py")):
            p = p.resolve()
            if p.name.startswith(".") or p == sheet or p in out:
                continue
            out.append(p)
    return out


def runnable(project, path: Path) -> bool:
    path = Path(path).resolve()
    if path in toml_scripts(project):
        return True
    if path.name in ("make_data.py", "adapters.py"):
        return True
    try:
        text = read_text(path)
    except (OSError, UnicodeDecodeError):
        return False
    return bool(MAIN.search(text))


def scripts(project) -> tuple[list[str], list[str]]:
    files = list(dict.fromkeys(toml_scripts(project) + py_files(project)))
    files = [p for p in files if p.is_relative_to(project.root.resolve())]
    run = [p for p in files if runnable(project, p)]
    rest = [p for p in files if p not in run]
    return [rel(project, p) for p in run + rest], [rel(project, p) for p in run]


def kind_of(project, path: Path) -> str | None:
    p = Path(path).resolve()
    if p == project.spec_path.resolve():
        return "spec"
    if p == style_path(project):
        return "style"
    if p == (project.figs / "figgleton.toml").resolve():
        return "toml"
    if p.parent == project.data.resolve() and p.name.endswith(".meta.json") and not p.name.startswith("."):
        return "meta"
    if p.suffix == ".py":
        if p in toml_scripts(project) or p in py_files(project):
            return "script"
    return None


def resolve(project, relpath: str) -> Path:
    if not relpath or "\x00" in relpath:
        raise Forbidden("empty path")
    root = project.root.resolve()
    p = Path(relpath)
    p = (p if p.is_absolute() else root / p).resolve()
    if not p.is_relative_to(root):
        raise Forbidden(f"{relpath} is outside the project")
    return p


def allowed(project, relpath: str) -> tuple[Path, str]:
    p = resolve(project, relpath)
    kind = kind_of(project, p)
    if kind is None:
        raise Forbidden(f"{relpath} is not an editable project file")
    return p, kind


def newline_of(text: str) -> str:
    return "\r\n" if "\r\n" in text else "\n"


def ending_of(line: str) -> str:
    return line[len(line.rstrip(ENDINGS)):]


def block_range(spec, fid: str) -> tuple[int, int] | None:
    f = spec.figure(fid)
    if f is None:
        return None
    return f.span.line, max(f.span.line, f.span.end_line or f.span.line)


def block_text(text: str, start: int, end: int) -> str:
    rows = text.splitlines()
    return "\n".join(rows[start - 1:end])


def normalize_block(new: str) -> list[str]:
    body = new.replace("\r\n", "\n").replace("\r", "\n")
    rows = [r.rstrip() for r in body.split("\n")]
    while rows and not rows[0].strip():
        rows.pop(0)
    while rows and not rows[-1].strip():
        rows.pop()
    return rows


def splice(text: str, start: int, end: int, rows: list[str]) -> str:
    lines = text.splitlines(keepends=True)
    nl = newline_of(text)
    if not rows:
        return "".join(lines[:start - 1]) + "".join(lines[end:])
    ending = ending_of(lines[end - 1]) if end - 1 < len(lines) else nl
    if end >= len(lines) and not ending:
        ending = ""
    return "".join(lines[:start - 1]) + nl.join(rows) + ending + "".join(lines[end:])


def append(text: str, rows: list[str]) -> tuple[str, int]:
    nl = newline_of(text) if text else "\n"
    base = text
    if base and not base.endswith(("\n", "\r")):
        base += nl
    if base.strip() and not base.endswith(nl + nl):
        base += nl
    start = len(base.splitlines()) + 1
    return base + nl.join(rows) + nl, start


def check_block(rows: list[str], file: str) -> list[Diagnostic]:
    if not rows:
        return [error("the figure block is empty", Span(file, 1), "use delete to remove a figure")]
    out = []
    heads = [ln for ln in lines_of("\n".join(rows), file) if ln.indent == 0]
    figs = [ln for ln in heads if FIGURE.match(ln.text)]
    if len(figs) != 1:
        out.append(error(f"expected exactly one 'fig <id>:' block, found {len(figs)}", Span(file, 1),
                         "start the text with 'fig <id> [flags]:' and indent everything below it"))
    for ln in heads:
        if not FIGURE.match(ln.text):
            out.append(error(f"top-level line inside a figure block: {ln.text!r}", ln.span,
                             "indent it under the fig line, or edit the header in project.figs"))
    return out


def parse_errors(text: str, file: str, scope) -> tuple[object, list[Diagnostic]]:
    with scope:
        spec, diags = parse(text, file)
    return spec, diags


def new_errors(old: list[Diagnostic], new: list[Diagnostic], lo: int, hi: int) -> list[Diagnostic]:
    base = Counter(d.message for d in old if d.level == "error")
    out = []
    for d in new:
        if d.level != "error":
            continue
        inside = d.span is not None and lo <= d.span.line <= hi
        if not inside and base[d.message] > 0:
            base[d.message] -= 1
            continue
        out.append(d)
    return out


def backup(path: Path) -> Path:
    bak = path.with_name(path.name + ".bak")
    shutil.copyfile(path, bak)
    return bak
