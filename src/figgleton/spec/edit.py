from __future__ import annotations

import re
from dataclasses import dataclass

from .ast import ProjectSpec, QuantityDecl

NAME = re.compile(r"^[A-Za-z_][\w\-]*$")
TOP = re.compile(r"^([A-Za-z_][\w\-]*)\s*:")


@dataclass
class QuantityEdit:
    name: str
    symbol: str | None
    label: str | None
    unit: str | None
    extra: str = ""

    def empty(self) -> bool:
        return not (self.symbol or self.label or self.unit or self.extra)


def symbol_text(sym: str | None) -> str | None:
    if sym is None or not str(sym).strip():
        return None
    s = str(sym).strip()
    if "$" not in s:
        s = f"${s}$"
    return s


def label_text(label: str) -> str:
    return '"' + label.replace("\\", "\\\\").replace('"', '\\"') + '"'


def line_for(q: QuantityEdit) -> str:
    parts = [f"{q.name} ="]
    if q.symbol:
        parts.append(q.symbol)
    if q.label:
        parts.append(label_text(q.label))
    if q.unit:
        parts.append(f"({q.unit})")
    if q.extra:
        parts.append(q.extra)
    return " ".join(parts)


def expressible(q: QuantityEdit) -> bool:
    if not NAME.match(q.name):
        return False
    if q.symbol and (q.symbol.count("$") != 2 or not (q.symbol.startswith("$") and q.symbol.endswith("$"))):
        return False
    if q.unit and q.unit.count("(") != q.unit.count(")"):
        return False
    return all("\n" not in (v or "") for v in (q.symbol, q.label, q.unit))


def block_end(lines: list[str], start: int) -> int:
    end = start
    for i in range(start + 1, len(lines)):
        raw = lines[i]
        if not raw.strip():
            continue
        if raw[0] in " \t":
            end = i
            continue
        if raw.lstrip().startswith("#"):
            continue
        break
    return end


def top_line(lines: list[str], key: str) -> int | None:
    for i, raw in enumerate(lines):
        m = TOP.match(raw)
        if m and m.group(1) == key:
            return i
    return None


def indent_of(lines: list[str], decls: list[QuantityDecl]) -> str:
    for d in decls:
        raw = lines[d.span.line - 1]
        return raw[:len(raw) - len(raw.lstrip())]
    return "  "


def first_figure(lines: list[str]) -> int | None:
    for i, raw in enumerate(lines):
        if raw.startswith("fig ") or raw.startswith("fig\t"):
            return i
    return None


def set_quantities(text: str, spec: ProjectSpec, edits: list[QuantityEdit]) -> str:
    keep_nl = text.endswith("\n")
    lines = text.split("\n")
    if keep_nl:
        lines = lines[:-1]
    decls = {d.name: d for d in spec.quantities}
    replace: dict[int, str | None] = {}
    new: list[str] = []
    indent = indent_of(lines, list(spec.quantities))
    for q in edits:
        d = decls.get(q.name)
        if d is not None and 0 < d.span.line <= len(lines):
            raw = lines[d.span.line - 1]
            lead = raw[:len(raw) - len(raw.lstrip())]
            tail = ""
            m = re.search(r"\s+#[^\"$]*$", raw)
            if m:
                tail = m.group(0)
            replace[d.span.line - 1] = None if q.empty() else lead + line_for(q) + tail
        elif not q.empty():
            new.append(indent + line_for(q))
    out: list[str] = []
    for i, raw in enumerate(lines):
        if i in replace:
            if replace[i] is not None:
                out.append(replace[i])
        else:
            out.append(raw)
    if new:
        qline = top_line(out, "quantities")
        if qline is not None:
            at = qline + 1
            last = [i for i in range(qline + 1, block_end(out, qline) + 1) if out[i].strip()
                    and not out[i].lstrip().startswith("#")]
            if last:
                at = last[-1] + 1
            out[at:at] = new
        else:
            block = ["quantities:"] + new
            sline = top_line(out, "series")
            if sline is not None:
                at = block_end(out, sline) + 1
                out[at:at] = [""] + block
            else:
                fl = first_figure(out)
                if fl is None:
                    out.extend(([""] if out and out[-1].strip() else []) + block)
                else:
                    out[fl:fl] = block + [""]
    result = "\n".join(out)
    return result + "\n" if keep_nl or not text else result
