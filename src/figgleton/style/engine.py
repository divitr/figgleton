from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Iterable, Iterator

from .scope import active

ENGINES = ("mathtext", "tex")
PREAMBLE = (r"\usepackage{amsmath}", r"\usepackage{amssymb}", r"\usepackage{bm}", r"\usepackage{mathtools}")
TEX_SERIF = ["Computer Modern Roman"]
CURRENT: ContextVar[Any] = ContextVar("figgleton_text_engine", default=None)


def normal(engine: Any) -> str | None:
    if engine is None:
        return None
    e = str(engine).strip().strip('"').lower()
    if e in ("latex", "usetex"):
        e = "tex"
    if e not in ENGINES:
        raise ValueError(f"unknown text engine {engine!r}; use {', '.join(ENGINES)}")
    return e


def lines(preamble: Any) -> tuple[str, ...]:
    if preamble is None:
        return PREAMBLE
    if isinstance(preamble, str):
        return tuple(p for p in preamble.splitlines() if p.strip())
    return tuple(str(p) for p in preamble)


def sheet_engine(sheet: Any) -> tuple[str, tuple[str, ...]] | None:
    got = None
    for s in getattr(sheet, "chain", ()) or ():
        e = getattr(s, "text_engine", None)
        if e is not None:
            got = e
    return got


def current() -> tuple[str, tuple[str, ...]]:
    got = sheet_engine(active())
    if got is None:
        got = CURRENT.get()
    return got or ("mathtext", ())


def is_tex() -> bool:
    return current()[0] == "tex"


@contextmanager
def using(engine: Any = None, preamble: Iterable[str] | str | None = None) -> Iterator[None]:
    e = normal(engine)
    token = CURRENT.set((e, lines(preamble)) if e else None)
    try:
        yield
    finally:
        CURRENT.reset(token)


def declared(spec: Any = None, config: dict | None = None) -> str | None:
    if config and config.get("engine"):
        return normal(config["engine"])
    if spec is not None and hasattr(spec, "get"):
        got = spec.get("engine")
        if got:
            word = got[-1].raw.strip().split()
            return normal(word[0]) if word else None
    return None


def rc() -> dict:
    name, pre = current()
    if name != "tex":
        return {}
    return {"text.usetex": True, "text.latex.preamble": "\n".join(pre), "font.family": "serif",
            "font.serif": TEX_SERIF, "axes.unicode_minus": True, "axes.formatter.use_mathtext": False}


def keyed(raw: Any) -> dict:
    if isinstance(raw, dict):
        return dict(raw)
    out: dict = {}
    for part in str(raw or "").replace(",", ";").split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            v = v.strip().strip('"')
            try:
                out[k.strip()] = float(v)
            except ValueError:
                out[k.strip()] = {"true": True, "false": False}.get(v.lower(), v)
    return out


@contextmanager
def figure_scope(plan: Any) -> Iterator[None]:
    opts = getattr(plan, "options", None) or {}
    sizes, rcs = keyed(opts.get("sizes")), keyed(opts.get("rc"))
    if not sizes and not rcs:
        yield
        return
    from ..stylesheet import Stylesheet
    from .scope import using as scope_using
    parent = active()
    child = Stylesheet(str(getattr(plan, "id", "figure")), getattr(parent, "base", "2026.1"))
    if parent is not None:
        child.parents.append(parent)
    child.sizes(**sizes)
    child.rc(rcs)
    with scope_using(child):
        yield


def pick(plain: Any, tex: Any) -> Any:
    return tex if is_tex() and tex is not None and tex == tex else plain


__all__ = ["ENGINES", "PREAMBLE", "current", "is_tex", "using", "declared", "rc", "pick", "normal", "figure_scope", "keyed"]
