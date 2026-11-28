from __future__ import annotations

import functools
import os
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from ..types import Diagnostic, error

QUICK: ContextVar[bool] = ContextVar("figgleton_quick", default=False)
DPI = 110
FOLDER = ".preview"
CACHE_SIZE = 4096
TUNED: list[bool] = []


def quick() -> bool:
    return QUICK.get()


@contextmanager
def quick_mode(on: bool = True):
    token = QUICK.set(on)
    try:
        yield
    finally:
        QUICK.reset(token)


def math_rc() -> tuple:
    import matplotlib as mpl
    rc = mpl.rcParams
    return tuple((k, str(rc[k])) for k in MATH_KEYS)


MATH_KEYS = ("mathtext.fontset", "mathtext.rm", "mathtext.it", "mathtext.bf", "mathtext.bfit", "mathtext.sf",
             "mathtext.tt", "mathtext.cal", "mathtext.fallback", "mathtext.default", "text.hinting",
             "text.hinting_factor")


def tune() -> None:
    if TUNED:
        return
    TUNED.append(True)
    from matplotlib import mathtext
    raw = getattr(mathtext.MathTextParser._parse_cached, "__wrapped__", None)
    if raw is None:
        return

    @functools.lru_cache(CACHE_SIZE)
    def shared(output_type, s, dpi, prop, antialiased, flags, rc, parser):
        return raw(parser.obj, s, dpi, prop, antialiased, flags)

    def parse_cached(self, s, dpi, prop, antialiased, load_glyph_flags):
        try:
            rc = math_rc()
        except Exception:
            return raw(self, s, dpi, prop, antialiased, load_glyph_flags)
        return shared(self._output_type, s, dpi, prop, antialiased, load_glyph_flags, rc, Keyless(self))

    parse_cached.cache_clear = shared.cache_clear
    parse_cached.cache_info = shared.cache_info
    mathtext.MathTextParser._parse_cached = parse_cached


class Keyless:
    __slots__ = ("obj",)

    def __init__(self, obj) -> None:
        self.obj = obj

    def __hash__(self) -> int:
        return 0

    def __eq__(self, other) -> bool:
        return isinstance(other, Keyless)

    def __getattr__(self, name):
        return getattr(self.obj, name)


def preview_stem(out: Path, medium: str, name: str, dark: bool) -> Path:
    return Path(out) / FOLDER / medium / (name + ("_dark" if dark else ""))


def preview(spec_path: str, fid: str, medium: str, dark: bool, dpi: int = DPI) -> dict:
    from . import engine
    try:
        project = engine.cached_project(spec_path)
    except Exception as exc:
        return {"files": [], "outputs": [], "diagnostics": [error(f"{fid}: cannot open project: {exc}")]}
    with project.using():
        return preview_scoped(project, fid, medium, dark, dpi)


def preview_scoped(project, fid: str, medium: str, dark: bool, dpi: int) -> dict:
    import traceback

    from ..kinds import load_all
    from ..render import close, render
    from ..spec.resolve import resolve
    from ..style.theme import theme
    from .reveal import write_steps
    load_all()
    tune()
    diags: list[Diagnostic] = []
    files: list[Path] = []
    outputs: list[dict] = []
    spec = project.spec.figure(fid)
    if spec is None:
        return {"files": [], "outputs": [], "diagnostics": [error(f"no figure {fid!r}")]}
    try:
        plans, ds = resolve(project.spec, spec, medium, project.data)
        diags.extend(ds)
        if any(d.level == "error" for d in ds):
            return {"files": [], "outputs": [], "diagnostics": diags}
        th = theme(version=project.style, venue_spec=project.venue(medium), medium=medium, dark=dark,
                   series=project.spec.series)
        for plan in plans:
            r = None
            try:
                with quick_mode():
                    r = render(plan, th)
                diags.extend(r.diagnostics)
                name = project.output_name(plan.id, medium, plan.variant)
                stem = preview_stem(project.out, medium, name, dark)
                tmp = stem.with_name(f"{stem.name}.{os.getpid()}.tmp")
                r.steps = []
                r.rc = dict(r.rc, **{"savefig.dpi": dpi})
                got = write_steps(r, tmp, ("png",))
                final = stem.with_suffix(".png")
                os.replace(got[0], final)
                w, h = r.figure.get_size_inches()
                files.append(final)
                outputs.append({"name": name, "variant": plan.variant, "png": str(final),
                                "size": [round(float(w), 4), round(float(h), 4)]})
            except Exception as exc:
                tb = traceback.format_exc(limit=6).strip().splitlines()
                diags.append(error(f"{plan.name} ({medium}) preview failed: {type(exc).__name__}: {exc}", spec.span,
                                   tb[-3].strip() if len(tb) >= 3 else None))
            finally:
                if r is not None:
                    close(r)
    except Exception as exc:
        diags.append(error(f"{fid} ({medium}) preview failed: {type(exc).__name__}: {exc}", spec.span))
    return {"files": files, "outputs": outputs, "diagnostics": diags}
