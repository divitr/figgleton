from __future__ import annotations

import re
from typing import Any, Callable

from ..types import CORNERS, SpecError, error
from .ast import Field

TRUE = {"true", "yes", "on", "1", ""}
FALSE = {"false", "no", "off", "0", "none"}


def unescape(s: str) -> str:
    out, i, math = [], 0, False
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s):
            nxt = s[i + 1]
            if nxt == '"':
                out.append('"')
            elif nxt == "$":
                out.append("\\$" if math else "$")
            elif math:
                out.append(c + nxt)
            elif nxt == "n":
                out.append("\n")
            elif nxt == "t":
                out.append("\t")
            elif nxt == "\\":
                out.append("\\")
            else:
                out.append(c + nxt)
            i += 2
            continue
        if c == "$":
            math = not math
        out.append(c)
        i += 1
    return "".join(out)


def unquote(s: str) -> str:
    s = s.strip()
    if len(s) >= 2 and s[0] == s[-1] == '"':
        return unescape(s[1:-1])
    return s


def split_top(s: str, sep: str = ",") -> list[str]:
    out, buf, quote, math, depth = [], [], False, False, 0
    i = 0
    while i < len(s):
        c = s[i]
        if c == "\\" and i + 1 < len(s):
            buf.append(s[i:i + 2])
            i += 2
            continue
        if c == '"' and not math:
            quote = not quote
        elif c == "$" and not quote:
            math = not math
        elif c in "([{" and not quote and not math:
            depth += 1
        elif c in ")]}" and not quote and not math:
            depth -= 1
        if s.startswith(sep, i) and not quote and not math and depth == 0:
            out.append("".join(buf).strip())
            buf = []
            i += len(sep)
            continue
        buf.append(c)
        i += 1
    tail = "".join(buf).strip()
    if tail or out:
        out.append(tail)
    return out


OPS = ("->", "~>", "<-", "..", "|", "=", ",", ";")


def tokens(s: str) -> list[str]:
    out, i = [], 0
    while i < len(s):
        c = s[i]
        if c.isspace():
            i += 1
            continue
        if c == '"':
            j = i + 1
            while j < len(s) and s[j] != '"':
                j += 2 if s[j] == "\\" else 1
            out.append(s[i:min(j, len(s) - 1) + 1] if j < len(s) else s[i:] + '"')
            i = j + 1
            continue
        if c == "$":
            j = i + 1
            while j < len(s) and s[j] != "$":
                j += 2 if s[j] == "\\" else 1
            out.append(s[i:j + 1] if j < len(s) else s[i:] + "$")
            i = j + 1
            continue
        for op in OPS:
            if s.startswith(op, i) and not (op == ".." and i > 0 and not s[i - 1].isspace()):
                out.append(op)
                i += len(op)
                break
        else:
            j = i
            while j < len(s) and not s[j].isspace() and s[j] not in '"|=,;' and not s.startswith("->", j) \
                    and not s.startswith("~>", j):
                if s[j] == "$":
                    k = s.find("$", j + 1)
                    j = len(s) if k < 0 else k + 1
                    continue
                j += 1
            out.append(s[i:j])
            i = j
    return out


def fail(f: Field, message: str, hint: str | None = None):
    raise SpecError([error(message, f.span, hint)])


def text(f: Field) -> str:
    return unquote(f.raw)


def number(f: Field) -> float:
    try:
        return float(f.raw.strip())
    except ValueError:
        fail(f, f"{f.key}: expected a number, got {f.raw!r}")


def flag(f: Field) -> bool:
    v = f.raw.strip().lower()
    if v in TRUE:
        return True
    if v in FALSE:
        return False
    fail(f, f"{f.key}: expected yes/no, got {f.raw!r}")


def words(f: Field) -> list[str]:
    return [unquote(w) for w in tokens(f.raw)]


def items(f: Field) -> list[str]:
    return [unquote(x) for x in split_top(f.raw, ",") if x != ""]


def parse_range(s: str) -> tuple[float, float]:
    m = re.fullmatch(r"\s*([-+0-9.eE]+)\s*\.\.\s*([-+0-9.eE]+)\s*", s)
    if not m:
        raise ValueError(s)
    return float(m.group(1)), float(m.group(2))


def span_range(f: Field) -> tuple[float, float]:
    try:
        return parse_range(f.raw)
    except ValueError:
        fail(f, f"{f.key}: expected a range like 0.9..1.1, got {f.raw!r}")


def keyed(f: Field, inner: Callable[[str], Any]) -> dict[str, Any]:
    out = {}
    parts = split_top(f.raw, ";")
    if len(parts) == 1 and ("=" not in parts[0] or len(split_top(parts[0], "=")) == 1):
        return {"*": inner(parts[0].strip())}
    for part in parts:
        if not part:
            continue
        if "=" not in part:
            fail(f, f"{f.key}: expected 'key = value' pairs separated by ';'")
        k, v = part.split("=", 1)
        out[k.strip()] = inner(v.strip())
    return out


def corner(f: Field) -> str:
    v = " ".join(f.raw.split()).lower()
    if v not in CORNERS:
        fail(f, f"{f.key}: unknown corner {f.raw!r}", "one of " + ", ".join(CORNERS))
    return v


def scalar(s: str) -> Any:
    s = s.strip()
    if s.startswith('"'):
        return unquote(s)
    try:
        return int(s)
    except ValueError:
        pass
    try:
        return float(s)
    except ValueError:
        return s


def areas(s: str) -> list[list[str]] | None:
    rows = [r for r in re.split(r"\s*[/;\n]\s*", unquote(s.strip())) if r.strip()]
    grid = [r.split() for r in rows]
    if not grid or len({len(r) for r in grid}) != 1:
        return None
    return grid


def grid_shape(s: str) -> tuple[int, int] | None:
    m = re.fullmatch(r"\s*(\d+)\s*[xX\u00d7]\s*(\d+)\s*", s)
    return (int(m.group(1)), int(m.group(2))) if m else None
