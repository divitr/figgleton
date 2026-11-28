from __future__ import annotations

import difflib
import re
from pathlib import Path

from .checks import quote_key
from .core import Finding


def indent_of(line: str) -> int:
    return len(line) - len(line.lstrip(" "))


def panel_body(lines: list[str], head: int) -> tuple[int, int, bool]:
    base = indent_of(lines[head - 1])
    end = head
    child = None
    has_order = False
    n = head
    while n < len(lines):
        ln = lines[n]
        if ln.strip() and not ln.lstrip().startswith("#"):
            if indent_of(ln) <= base:
                break
            if child is None:
                child = indent_of(ln)
            if indent_of(ln) == child and re.match(r"order\s*(\[[^\]]*\])?\s*:", ln.strip()):
                has_order = True
            end = n + 1
        n += 1
    return end, child if child is not None else base + 2, has_order


def apply(text: str, findings: list[Finding]) -> tuple[str, list[str]]:
    lines = text.split("\n")
    inserts: dict[int, str] = {}
    applied = []
    done_order = set()
    for f in findings:
        for fx in f.fix:
            if fx["type"] == "replace":
                n = fx["line"]
                if 1 <= n <= len(lines) and fx["old"] in lines[n - 1]:
                    lines[n - 1] = lines[n - 1].replace(fx["old"], fx["new"], 1)
                    applied.append(f.check)
            elif fx["type"] == "order":
                n = fx["line"]
                if n in done_order or not (1 <= n <= len(lines)):
                    continue
                end, child, has_order = panel_body(lines, n)
                if has_order:
                    continue
                done_order.add(n)
                inserts[n] = " " * child + "order: " + ", ".join(quote_key(k) for k in fx["keys"])
                applied.append(f.check)
    for n in sorted(inserts, reverse=True):
        lines.insert(n, inserts[n])
    return "\n".join(lines), applied


def diff(old: str, new: str, path: Path) -> str:
    return "".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), str(path), str(path) + " (fixed)"))


def fix(path: Path, findings: list[Finding], write: bool = True) -> tuple[str, list[str]]:
    path = Path(path)
    old = path.read_text(encoding="utf-8")
    new, applied = apply(old, [f for f in findings if f.fix])
    if new == old:
        return "", []
    patch = diff(old, new, path)
    if write:
        path.with_suffix(path.suffix + ".bak").write_text(old, encoding="utf-8")
        path.write_text(new, encoding="utf-8")
    return patch, applied
