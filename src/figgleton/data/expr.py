from __future__ import annotations

import ast
import difflib
import math
import re
from typing import Any

import numpy as np

MINUS = "\u2212"
NUMERIC_MINUS = re.compile(r"-(?=[\d.]|inf|nan)")


def minus(s: Any) -> str:
    return NUMERIC_MINUS.sub(MINUS, str(s))


def sig(x: Any, n: int = 3, plus: bool = False) -> str:
    v = float(x)
    if not math.isfinite(v):
        return minus(str(v))
    if v == 0:
        out = f"{0:.{max(n - 1, 0)}f}"
    else:
        exp = math.floor(math.log10(abs(v)))
        rounded = float(f"{v:.{n - 1}e}")
        exp = math.floor(math.log10(abs(rounded))) if rounded else exp
        if -5 <= exp < 6:
            out = f"{rounded:.{max(n - 1 - exp, 0)}f}"
        else:
            out = f"{rounded:.{n - 1}e}"
    if plus and v >= 0:
        out = "+" + out
    return minus(out)


def pct(x: Any, digits: int = 0, sign: bool = True) -> str:
    v = 100.0 * float(x)
    s = f"{v:+.{digits}f}%" if sign else f"{v:.{digits}f}%"
    return minus(s)


def fmt(value: Any, spec: str | None = None) -> str:
    if isinstance(value, np.ndarray) and value.size == 1:
        value = value.item()
    if isinstance(value, np.generic):
        value = value.item()
    numeric = isinstance(value, (int, float)) and not isinstance(value, bool)
    if spec:
        m = re.fullmatch(r"(\+?)sig(\d*)", spec)
        if m and numeric:
            return sig(value, int(m.group(2) or 3), plus=bool(m.group(1)))
        m = re.fullmatch(r"(\+?)pct(\d*)", spec)
        if m and numeric:
            return pct(value, int(m.group(2) or 0), sign=bool(m.group(1)))
        try:
            out = format(value, spec)
        except (ValueError, TypeError) as e:
            raise ExprError(f"cannot format {value!r} with {spec!r}: {e}") from None
    elif isinstance(value, float):
        out = f"{value:g}"
    else:
        out = str(value)
    return minus(out) if numeric else out


FUNCS = {
    "abs": np.abs, "sqrt": np.sqrt, "log": np.log, "log10": np.log10, "log2": np.log2, "exp": np.exp,
    "min": np.minimum, "max": np.maximum, "pct": pct, "minus": minus, "sig": sig, "fmt": fmt, "round": np.round,
    "where": np.where, "cos": np.cos, "sin": np.sin, "tan": np.tan, "tanh": np.tanh, "arctan2": np.arctan2,
    "pi": math.pi, "e": math.e, "inf": math.inf, "nan": math.nan, "isfinite": np.isfinite, "isnan": np.isnan,
    "mean": np.nanmean, "median": np.nanmedian, "sum": np.nansum, "std": np.nanstd, "nanmin": np.nanmin,
    "nanmax": np.nanmax, "clip": np.clip, "floor": np.floor, "ceil": np.ceil, "hypot": np.hypot,
    "str": str, "len": len, "int": int, "float": float, "bool": bool, "True": True, "False": False, "None": None,
}

ALLOWED = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare, ast.Call, ast.Name, ast.Load,
           ast.Constant, ast.Attribute, ast.Subscript, ast.IfExp, ast.Tuple, ast.List, ast.keyword,
           ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.Mod, ast.FloorDiv, ast.USub, ast.UAdd, ast.Not,
           ast.And, ast.Or, ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.In, ast.NotIn, ast.BitAnd,
           ast.BitOr, ast.Invert, ast.Slice)


class ExprError(ValueError):
    pass


def parse(text: str) -> ast.Expression:
    src = str(text).strip()
    if not src:
        raise ExprError("empty expression")
    try:
        tree = ast.parse(src, mode="eval")
    except SyntaxError as e:
        raise ExprError(f"bad expression {src!r}: {e.msg}") from None
    for node in ast.walk(tree):
        if not isinstance(node, ALLOWED):
            raise ExprError(f"expression {src!r} uses unsupported syntax ({type(node).__name__})")
        if isinstance(node, ast.Attribute) and node.attr.startswith("_"):
            raise ExprError(f"expression {src!r} uses a private attribute {node.attr!r}")
        if isinstance(node, ast.Name) and node.id.startswith("__"):
            raise ExprError(f"expression {src!r} uses a private name {node.id!r}")
    return tree


def compile_expr(text: str):
    return compile(parse(text), "<expr>", "eval")


def names_in(text: str) -> set[str]:
    try:
        tree = ast.parse(str(text).strip(), mode="eval")
    except SyntaxError:
        return set()
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} - set(FUNCS)


def evaluate(text: str, env: dict[str, Any]) -> Any:
    code = compile_expr(text)
    scope = dict(FUNCS)
    scope.update(env)
    missing = sorted(n for n in names_in(text) if n not in scope)
    if missing:
        known = [k for k in env if isinstance(k, str)]
        hint = difflib.get_close_matches(missing[0], known, n=1)
        extra = f"; did you mean {hint[0]!r}?" if hint else (f"; known: {', '.join(sorted(known)[:12])}" if known else "")
        raise ExprError(f"expression {str(text).strip()!r}: unknown name {missing[0]!r}{extra}")
    try:
        with np.errstate(all="ignore"):
            return eval(code, {"__builtins__": {}}, scope)
    except ExprError:
        raise
    except ZeroDivisionError:
        raise ExprError(f"expression {str(text).strip()!r}: division by zero") from None
    except Exception as e:
        raise ExprError(f"expression {str(text).strip()!r} failed: {type(e).__name__}: {e}") from None


def frame_env(frame) -> dict[str, Any]:
    return {c: frame[c].to_numpy() for c in frame.columns if isinstance(c, str) and c.isidentifier()}


def evaluate_frame(text: str, frame) -> Any:
    out = evaluate(text, frame_env(frame))
    if np.ndim(out) == 0:
        return np.full(len(frame), out)
    return np.asarray(out)


def evaluate_rows(text: str, frame, env: dict[str, Any] | None = None) -> list[Any]:
    code_text = text
    compile_expr(code_text)
    base = dict(env or {})
    out = []
    for row in frame.to_dict("records"):
        scope = dict(base)
        scope.update({k: v for k, v in row.items() if isinstance(k, str)})
        out.append(evaluate(code_text, scope))
    return out


FIELD = re.compile(r"\{([^{}]+)\}")
MATH = re.compile(r"(?<!\\)\$[^$]*(?<!\\)\$")
MATH_FIELD = re.compile(r"\{([A-Za-z_]\w*)(?::([^{}]*))?\}")
COMMAND_BEFORE = re.compile(r"(\\[A-Za-z]+\*?|\})\s*$")
SPEC = re.compile(r"^[<>=^]?[+\- ]?#?0?\d*[,_]?(\.\d+)?[bcdeEfFgGnosxX%]?$|^\+?(sig|pct)\d*$")


def split_field(body: str) -> tuple[str, str | None]:
    depth = 0
    for i in range(len(body) - 1, -1, -1):
        ch = body[i]
        if ch in ")]":
            depth += 1
        elif ch in "([":
            depth -= 1
        elif ch == ":" and depth == 0:
            spec = body[i + 1:]
            if SPEC.match(spec.strip()):
                return body[:i], spec.strip()
    return body, None


def render_field(body: str, env: dict[str, Any], strict: bool) -> str | None:
    expr, spec = split_field(body)
    try:
        val = evaluate(expr, env)
    except ExprError:
        if strict:
            raise
        return None
    return fmt(val, spec)


def template(text: str, env: dict[str, Any], strict: bool = False) -> str:
    text = str(text)
    if "{" not in text:
        return text

    def plain(chunk: str) -> str:
        chunk = chunk.replace("{{", "\x00").replace("}}", "\x01")

        def repl(m: re.Match) -> str:
            out = render_field(m.group(1), env, strict)
            return m.group(0) if out is None else out
        return FIELD.sub(repl, chunk).replace("\x00", "{").replace("\x01", "}")

    def math(chunk: str) -> str:
        def repl(m: re.Match) -> str:
            if m.group(1) not in env or COMMAND_BEFORE.search(chunk[:m.start()]):
                return m.group(0)
            out = render_field(m.group(0)[1:-1], env, strict)
            return m.group(0) if out is None else out
        return MATH_FIELD.sub(repl, chunk)

    out = []
    i = 0
    for m in MATH.finditer(text):
        out.append(plain(text[i:m.start()]))
        out.append(math(m.group(0)))
        i = m.end()
    out.append(plain(text[i:]))
    return "".join(out)


def template_rows(text: str, frame, env: dict[str, Any] | None = None, strict: bool = False) -> list[str]:
    base = dict(env or {})
    out = []
    for row in frame.to_dict("records"):
        scope = dict(base)
        scope.update({k: v for k, v in row.items() if isinstance(k, str) and k.isidentifier()})
        out.append(template(text, scope, strict))
    return out


def fields_in(text: str) -> list[str]:
    out = []
    for m in FIELD.finditer(str(text)):
        expr, _ = split_field(m.group(1))
        out.extend(sorted(names_in(expr)))
    return out
