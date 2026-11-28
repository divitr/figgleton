from __future__ import annotations

import re
from pathlib import Path

from ..style.tokens import ROLES as STYLE_ROLES
from ..types import Diagnostic, Span, error, warning
from .ast import FIGURE_FIELDS, Field, FigureSpec, PanelSpec, ProjectSpec, QuantityDecl, SeriesDecl, Statement
from .diagnostics import suggest
from .values import split_top, tokens, unquote

KEY = r"[A-Za-z_][\w\-]*!?"
FIELD = re.compile(rf"^({KEY})(?:\[([^\]]*)\])?:(?:\s+(.*)|\s*)$")
FIGURE = re.compile(r"^fig\s+([A-Za-z_][\w\-]*)\s*(?:\[([^\]]*)\])?\s*:\s*$")
FIGURE_LOOSE = re.compile(r"^fig\b")
PANEL = re.compile(r"^([A-Za-z_][\w\-]*)(?:\s+([A-Za-z_][\w\-.]*))?\s*:(?:\s+(.*)|\s*)$")
HEX = re.compile(r"#[0-9A-Fa-f]{3,8}(?=$|[\s,;)\]])")
ROLES = tuple(dict.fromkeys((*STYLE_ROLES, "ramp", "categorical", "second", "excluded", "accent", "muted", "ghost")))


def roles() -> tuple[str, ...]:
    return tuple(dict.fromkeys((*ROLES, *STYLE_ROLES)))


TOP = ("stylesheet", "style", "venues", "series", "quantities", "names", "engine", "data", "title", "defaults", "glyphs",
       "media", "version", "palette")


class Line:
    __slots__ = ("indent", "text", "span")

    def __init__(self, indent: int, text: str, span: Span) -> None:
        self.indent, self.text, self.span = indent, text, span


def scan(line: str) -> tuple[str, str | None, int]:
    quote = math = False
    i = 0
    while i < len(line):
        c = line[i]
        if c == "\\":
            i += 2
            continue
        if c == '"' and not math:
            quote = not quote
        elif c == "$" and not quote:
            math = not math
        elif c == "$" and quote:
            pass
        elif c == "#" and not quote and not math and (i == 0 or line[i - 1].isspace()) \
                and not HEX.match(line, i):
            return line[:i].rstrip(), None, -1
        i += 1
    if quote:
        return line.rstrip(), "unterminated string", line.rfind('"')
    if math:
        return line.rstrip(), "unterminated $...$ math", line.rfind("$")
    return line.rstrip(), None, -1


def strip_comment(line: str) -> str:
    return scan(line)[0]


def continues(raw: str, indent: int) -> bool:
    if not raw.strip():
        return False
    deeper = len(raw) - len(raw.lstrip(" "))
    return deeper > indent or (deeper == indent and scan('"' + raw.strip())[1] is None)


def lines_of(text: str, file: str, diags: list[Diagnostic] | None = None) -> list[Line]:
    out = []
    raws = [r.replace("\t", "    ") for r in text.splitlines()]
    k = 0
    while k < len(raws):
        raw = raws[k]
        k += 1
        n = k
        if raw.lstrip().startswith("#"):
            continue
        body, problem, at = scan(raw)
        if not body.strip():
            continue
        indent = len(body) - len(body.lstrip(" "))
        while problem == "unterminated string" and k < len(raws) and continues(raws[k], indent):
            raw = raw.rstrip() + " " + raws[k].strip()
            k += 1
            body, problem, at = scan(raw)
        if problem and diags is not None:
            diags.append(error(problem, Span(file, n, max(at, indent), k, len(body)),
                               "close it on the same line or continue it on a deeper-indented line; "
                               "use \\\" for a literal quote"))
        last = len(raws[k - 1].rstrip()) if k > n else len(body)
        out.append(Line(indent, body.strip(), Span(file, n, indent, k, last)))
    return out


def tree(lines: list[Line], start: int, indent: int,
         diags: list[Diagnostic] | None = None) -> tuple[list[tuple[Line, list]], int]:
    nodes: list[tuple[Line, list]] = []
    i = start
    while i < len(lines) and lines[i].indent >= indent:
        line = lines[i]
        if line.indent > indent:
            if not nodes:
                if diags is not None:
                    diags.append(warning("unexpected indentation", line.span,
                                         "indent only lines that belong to a block"))
                nodes.append((line, []))
                i += 1
                continue
            kids, i = tree(lines, i, line.indent, diags)
            if nodes[-1][1] and diags is not None:
                diags.append(warning(f"inconsistent indentation ({line.indent} spaces) does not line up "
                                     f"with the block above", line.span, "line up with the block it belongs to"))
            nodes[-1][1].extend(kids)
            continue
        nodes.append((line, []))
        i += 1
    return nodes, i


def flatten(nodes: list) -> list:
    out = []
    for line, kids in nodes:
        out.append((line, kids))
        out.extend(flatten(kids))
    return out


def end_of(line: Line, kids: list) -> Span:
    last = flatten(kids)[-1][0] if kids else line
    return Span(line.span.file, line.span.line, line.span.col, last.span.line, last.span.end_col)


def as_field(line: Line) -> Field | None:
    m = FIELD.match(line.text)
    if not m:
        return None
    return Field(m.group(1), (m.group(2) or "").strip() or None, (m.group(3) or "").strip(), line.span)


def structured(kids: list) -> bool:
    return any(as_field(k) is not None or g for k, g in kids)


def with_body(f: Field, line: Line, kids: list) -> Field:
    if not kids:
        return f
    flat = [k.text for k, _ in flatten(kids)]
    f.lines = flat
    f.raw = (f.raw + " " + " ".join(flat)).strip() if f.raw else "; ".join(flat)
    f.span = end_of(line, kids)
    return f


def as_statement(line: Line, kids: list) -> Statement:
    text = line.text[:-1].rstrip() if line.text.endswith(":") and not line.text.endswith('":') else line.text
    st = Statement(tokens(text), end_of(line, kids), raw=line.text)
    for kid, grand in kids:
        st.body.append(body_item(kid, grand))
    return st


def body_item(line: Line, kids: list) -> Field | Statement:
    f = as_field(line)
    if f is not None and not structured(kids):
        return with_body(f, line, kids)
    return as_statement(line, kids)


def parse_panel(line: Line, kids: list, diags: list[Diagnostic]) -> PanelSpec:
    m = PANEL.match(line.text)
    panel = PanelSpec(m.group(1), m.group(2), (m.group(3) or "").strip(), [], [], end_of(line, kids))
    seen: dict[tuple[str, str | None], Field] = {}
    for kid, grand in kids:
        item = body_item(kid, grand)
        if isinstance(item, Field):
            panel.fields.append(item)
            seen[(item.key, item.qualifier)] = item
        else:
            panel.statements.append(item)
    return panel


def figure_flags(raw: str | None) -> list[str]:
    return [x for x in re.split(r"[,\s]+", raw or "") if x]


def parse_figure(line: Line, kids: list, diags: list[Diagnostic]) -> FigureSpec:
    m = FIGURE.match(line.text)
    figure = FigureSpec(m.group(1), figure_flags(m.group(2)), [], [], end_of(line, kids))
    for kid, grand in kids:
        f = as_field(kid)
        if f is not None and f.key in FIGURE_FIELDS:
            figure.fields.append(with_body(f, kid, grand) if not structured(grand) else f)
            if structured(grand):
                f.lines = [k.text for k, _ in flatten(grand)]
                f.span = end_of(kid, grand)
            continue
        if PANEL.match(kid.text):
            figure.panels.append(parse_panel(kid, grand, diags))
            continue
        head = tokens(kid.text)[:1]
        hint = "expected 'kind dataset: head' or 'key: value'"
        if f is None and head and ":" not in kid.text:
            hint = "panel lines end the head with ':' as in 'xy data: x -> y'"
        diags.append(error(f"cannot read line in fig {figure.id}: {kid.text!r}", kid.span, hint))
    if not figure.panels:
        diags.append(error(f"fig {figure.id} has no panels", line.span,
                           "add an indented panel line such as 'xy data: x -> y'"))
    return figure


def series_line(text: str, span: Span, diags: list[Diagnostic]) -> SeriesDecl | None:
    ws = tokens(text)
    if len(ws) < 3 or ws[1] != "=":
        diags.append(error(f"series line should be 'key = role \"label\"': {text!r}", span))
        return None
    label = None
    options: dict[str, str] = {}
    rest = [w for w in ws[3:] if w != ","]
    j = 0
    while j < len(rest):
        w = rest[j]
        if w.startswith('"'):
            label = unquote(w)
        elif j + 2 < len(rest) and rest[j + 1] == "=":
            options[w] = unquote(rest[j + 2])
            j += 3
            continue
        else:
            options["mods"] = (options.get("mods", "") + " " + w).strip()
        j += 1
    role = ws[2]
    known = roles()
    if role not in known:
        near = suggest(role, known)
        diags.append(warning(f"unknown series role {role!r}", span,
                             ((near + " ") if near else "") + "valid roles: " + ", ".join(known)))
    return SeriesDecl(unquote(ws[0]), role, label, span, options)


def parse_series(f: Field, kids: list, diags: list[Diagnostic]) -> list[SeriesDecl]:
    out = []
    items = [(k.text, k.span) for k, _ in flatten(kids)]
    if f.raw:
        items = [(p, f.span) for p in split_top(f.raw, ";") if p] + items
    for text, span in items:
        d = series_line(text, span, diags)
        if d:
            out.append(d)
    return out


def quantity_parts(rest: str) -> tuple[str | None, str | None, str | None, str]:
    sym = lab = unit = None
    extra: list[str] = []
    i = 0
    while i < len(rest):
        c = rest[i]
        if c.isspace():
            i += 1
            continue
        if c == "$" and sym is None:
            j = rest.find("$", i + 1)
            j = len(rest) - 1 if j < 0 else j
            sym = rest[i:j + 1]
            i = j + 1
            continue
        if c == '"' and lab is None:
            j = i + 1
            while j < len(rest) and rest[j] != '"':
                j += 2 if rest[j] == "\\" else 1
            lab = unquote(rest[i:j + 1])
            i = j + 1
            continue
        if c == "(" and unit is None:
            depth, j = 0, i
            while j < len(rest):
                if rest[j] == "(":
                    depth += 1
                elif rest[j] == ")":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            unit = rest[i + 1:j]
            i = j + 1
            continue
        j = i
        while j < len(rest) and not rest[j].isspace():
            j += 1
        extra.append(rest[i:j])
        i = j
    return sym, lab, unit, " ".join(extra)


def parse_quantity(line: Line, diags: list[Diagnostic]) -> QuantityDecl | None:
    m = re.match(r"^([A-Za-z_][\w\-]*)\s*=\s*(.*)$", line.text)
    if not m:
        diags.append(error(f"quantity line should be 'name = $sym$ \"label\" (unit)': {line.text!r}", line.span))
        return None
    sym, lab, unit, extra = quantity_parts(m.group(2))
    return QuantityDecl(m.group(1), sym, lab, unit, line.span, extra)


def parse_venues(f: Field, kids: list, project: ProjectSpec) -> None:
    parts = [p for p in split_top(f.raw, ",") if p] if f.raw else []
    parts += [k.text for k, _ in flatten(kids)]
    for part in parts:
        if "=" in part.split("(", 1)[0]:
            k, v = part.split("=", 1)
            project.venues[k.strip()] = v.strip()
        else:
            project.venues[part.strip()] = part.strip()


def parse_body(text: str, file: str, diags: list[Diagnostic]) -> ProjectSpec:
    lines = lines_of(text, file, diags)
    nodes, _ = tree(lines, 0, 0, diags) if lines else ([], 0)
    project = ProjectSpec("2026.1", {}, [], [], [], [], Path(file))
    for line, kids in nodes:
        if FIGURE.match(line.text):
            fg = parse_figure(line, kids, diags)
            if project.figure(fg.id):
                diags.append(error(f"duplicate figure id {fg.id!r}", line.span))
            project.figures.append(fg)
            continue
        if FIGURE_LOOSE.match(line.text):
            diags.append(error(f"bad figure header: {line.text!r}", line.span,
                               "write 'fig <id> [flags]:' with an id of letters, digits, _ or -"))
            continue
        f = as_field(line)
        if f is None:
            head = tokens(line.text)[:1]
            hint = suggest(head[0], ["fig"]) if head else None
            diags.append(error(f"cannot read top-level line: {line.text!r}", line.span,
                               hint or "top level holds 'key: value' settings, series:, quantities: and fig blocks"))
            continue
        if f.key == "series":
            project.series.extend(parse_series(f, kids, diags))
        elif f.key == "quantities":
            for kid, _ in flatten(kids):
                q = parse_quantity(kid, diags)
                if q:
                    project.quantities.append(q)
        elif f.key == "style":
            project.style = unquote(f.raw)
        elif f.key == "venues":
            parse_venues(f, kids, project)
        else:
            if f.key not in TOP:
                diags.append(warning(f"unknown top-level setting {f.key!r}", f.span, suggest(f.key, TOP)))
            if f.key == "palette":
                diags.extend(palette_check(f))
            project.fields.append(with_body(f, line, kids))
    return project


def palette_check(f: Field) -> list[Diagnostic]:
    from ..style.palettes import PALETTES
    name = unquote(f.raw).strip()
    if name in PALETTES:
        return []
    known = f"known palettes: {', '.join(PALETTES)}"
    hint = suggest(name, PALETTES) if name else None
    what = f"unknown palette {name!r}" if name else "palette: needs a name"
    return [error(what, f.span, f"{hint} {known}" if hint else known)]


def parse(text: str, file: str = "<spec>") -> tuple[ProjectSpec, list[Diagnostic]]:
    diags: list[Diagnostic] = []
    try:
        project = parse_body(text, file, diags)
    except Exception as e:
        diags.append(error(f"internal parser error: {type(e).__name__}: {e}", Span(file, 1)))
        project = ProjectSpec("2026.1", {}, [], [], [], [], Path(file))
    return project, diags


def parse_file(path: str | Path) -> tuple[ProjectSpec, list[Diagnostic]]:
    p = Path(path)
    try:
        text = p.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        return ProjectSpec("2026.1", {}, [], [], [], [], p), [error(f"cannot read spec: {e}", Span(str(p), 1))]
    spec, diags = parse(text, str(p))
    spec.path = p
    return spec, diags
