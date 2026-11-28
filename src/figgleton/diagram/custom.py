from __future__ import annotations

import importlib
import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from typing import Any, Callable

from ..kinds.base import FieldSpec, Kind
from .kinds import unquote

LOADED: dict[str, ModuleType] = {}
GLYPH_FILES = ("glyphs.py",)


def figs_dir(ctx) -> Path | None:
    span = getattr(ctx.plan.spec, "span", None)
    f = getattr(span, "file", None)
    if not f or f.startswith("<"):
        return None
    return Path(f).resolve().parent


def candidates(ctx, rel: str) -> list[Path]:
    p = Path(rel)
    if p.is_absolute():
        return [p]
    base = figs_dir(ctx)
    out = []
    if base is not None:
        out += [base / p, base.parent / p]
    out.append(Path.cwd() / p)
    return out


def load_file(path: Path) -> ModuleType:
    key = str(path.resolve())
    stamp = path.stat().st_mtime_ns
    got = LOADED.get(key)
    if got is not None and getattr(got, "_figgleton_stamp", None) == stamp:
        return got
    name = "figgleton_project_" + str(abs(hash(key)))
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    mod = importlib.util.module_from_spec(spec)
    folder = str(path.parent)
    added = folder not in sys.path
    if added:
        sys.path.insert(0, folder)
    try:
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
    finally:
        if added:
            sys.path.remove(folder)
    mod._figgleton_stamp = stamp
    LOADED[key] = mod
    return mod


def module(ctx, ref: str) -> ModuleType:
    ref = ref.strip()
    if ref.endswith(".py") or "/" in ref:
        for p in candidates(ctx, ref):
            if p.is_file():
                return load_file(p)
        raise FileNotFoundError(f"no module file {ref!r} near {figs_dir(ctx)}")
    return importlib.import_module(ref)


def resolve(ctx, ref: str, default: str = "draw") -> Callable[..., Any]:
    ref = unquote(str(ref).strip())
    path, func = ref, default
    if ":" in ref:
        path, func = ref.rsplit(":", 1)
    elif not ref.endswith(".py") and "." in ref:
        try:
            importlib.import_module(ref)
        except ImportError:
            path, func = ref.rsplit(".", 1)
    mod = module(ctx, path)
    fn = getattr(mod, func, None)
    if fn is None:
        raise AttributeError(f"{path} has no function {func!r}")
    return fn


def project_glyphs(ctx) -> list[ModuleType]:
    out = []
    for name in GLYPH_FILES:
        for p in candidates(ctx, name):
            if p.is_file():
                out.append(load_file(p))
                break
    return out


def resolve_glyphs(ctx, ref: Any) -> ModuleType | None:
    if ref:
        return module(ctx, unquote(str(ref).strip()))
    mods = project_glyphs(ctx)
    return mods[0] if mods else None


class CustomKind(Kind):
    name = "custom"
    statements = True
    fields = (FieldSpec("module"), FieldSpec("function"), FieldSpec("canvas"))

    def head(self, raw: str, span) -> dict[str, Any]:
        raw = (raw or "").strip()
        return {"module": raw} if raw else {}

    def draw(self, ctx) -> None:
        from .kinds import canvas
        ref = ctx.option("module")
        if not ref:
            ctx.warn("custom: needs `module: <file.py>[:function]` or `custom: module:function`")
            return
        fn = resolve(ctx, str(ref), str(ctx.option("function") or "draw"))
        canvas(ctx, ctx.option("canvas"))
        fn(ctx)


KIND = CustomKind()

__all__ = ["KIND", "CustomKind", "module", "resolve", "project_glyphs", "figs_dir", "load_file"]
