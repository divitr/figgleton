from __future__ import annotations

import hashlib
import importlib.util
import sys
import traceback
from dataclasses import fields as dc_fields
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable, Iterable

from .kinds.base import Kind
from .style import scope as S
from .style.theme import Mark

LAYERS = ("colors", "stages", "modes", "mode_edges", "web", "roles", "sizes", "weights", "marks", "glyphs",
          "kinds", "aliases", "venues", "cells", "letters", "dark", "seq", "palette")
HOUSE_LAYERS = ("colors", "web", "dark", "seq", "stages", "modes", "mode_edges")
PALETTE_INFO = ("name", "character")
PACKS = Path(__file__).resolve().parent / "packs"
FILES = ("style.py",)
ROLE_FIELDS = ("color", "ls", "marker", "mfc", "z", "lw", "ms", "mew", "mec", "alpha", "capsize", "elw", "band", "forms")
LINESTYLES = {"solid": "-", "dashed": "--", "dotted": ":", "dashdot": "-.", "dash-dot": "-.", "none": "none"}
CACHE: dict[str, "Stylesheet"] = {}


def digest_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()[:16]


def file_digest(path: Path) -> str:
    return digest_bytes(Path(path).read_bytes())


class Stylesheet:
    def __init__(self, name: str = "stylesheet", base: str | None = None, extends: Any = (),
                 path: str | Path | None = None) -> None:
        self.name = name
        self.base = base
        self.path = Path(path).resolve() if path else None
        self.digest = file_digest(self.path) if self.path and self.path.is_file() else ""
        self.layers: dict[str, dict] = {k: {} for k in LAYERS}
        self.decls: dict[str, Any] = {}
        self.rc_params: dict[str, Any] = {}
        self.font_table: dict[str, tuple[str | None, str | None]] = {}
        self.parents: list[Stylesheet] = []
        self.configured = False
        self.cached: dict[str, tuple] = {}
        self.module: Any = None
        self.text_engine: tuple | None = None
        self.palette_name: str | None = None
        self.configure(name, base, extends, mark=False)

    def configure(self, name: str | None, base: str | None = None, extends: Any = (), mark: bool = True) -> "Stylesheet":
        from .style.house import CURRENT, VERSIONS
        if name:
            self.name = name
        base = base or CURRENT
        if base not in VERSIONS:
            raise ValueError(f"stylesheet {self.name}: unknown house style {base!r}; known: {', '.join(VERSIONS)}")
        self.base = base
        if isinstance(extends, (str, Path, Stylesheet)):
            extends = [extends]
        for e in extends or ():
            self.parents.append(e if isinstance(e, Stylesheet) else load_pack(e, self.path))
        self.cached.clear()
        self.configured = self.configured or mark
        return self

    @property
    def chain(self) -> list["Stylesheet"]:
        out: list[Stylesheet] = []
        for p in self.parents:
            for s in p.chain:
                if all(s is not o for o in out):
                    out.append(s)
        out.append(self)
        return out

    def maps(self, layer: str) -> tuple:
        got = self.cached.get(layer)
        if got is None:
            got = self.cached[layer] = tuple(s.layers[layer] for s in reversed(self.chain))
        return got

    def house(self, layer: str) -> tuple:
        key = "palette:" + layer
        got = self.cached.get(key)
        if got is None:
            got = self.cached[key] = tuple(m[layer] for m in self.maps("palette") if layer in m)
        return got

    def palette(self, spec: Any = None, **layers: Any) -> "Stylesheet":
        if isinstance(spec, str):
            from .style.palettes import get
            named = get(spec)
            self.palette_name = named["name"]
            spec = named
        elif isinstance(spec, dict) and spec.get("name") and not layers:
            from .style.palettes import PALETTES
            if PALETTES.get(spec["name"]) is spec:
                self.palette_name = spec["name"]
        spec = dict(spec or {})
        for k, v in layers.items():
            spec[k] = {**dict(spec[k]), **dict(v)} if isinstance(spec.get(k), dict) else v
        table = self.layers["palette"]
        for layer, values in spec.items():
            if layer in PALETTE_INFO:
                continue
            if layer not in HOUSE_LAYERS:
                raise ValueError(f"palette: unknown layer {layer!r}; use {', '.join(HOUSE_LAYERS)}")
            table.setdefault(layer, {}).update({k: frozen(v) for k, v in dict(values).items()})
        self.cached.clear()
        return self

    @property
    def chosen_palette(self) -> str | None:
        got = None
        for s in self.chain:
            if s.palette_name:
                got = s.palette_name
        return got

    @property
    def palette_overrides(self) -> tuple[str, ...]:
        return tuple(sorted({k for s in self.chain for k in s.layers["palette"]}))

    @property
    def hash(self) -> str:
        return digest_bytes("|".join(f"{s.name}:{s.digest}" for s in self.chain).encode())

    def files(self) -> dict[str, str]:
        return {str(s.path): s.digest for s in self.chain if s.path is not None}

    def fresh(self) -> bool:
        for s in self.chain:
            if s.path is not None and (not s.path.is_file() or file_digest(s.path) != s.digest):
                return False
        return True

    def use(self):
        return S.using(self)

    def resolve(self, value: Any) -> Any:
        from .style import tokens
        if isinstance(value, str) and not value.startswith("#"):
            with S.using(self):
                if value in tokens.COLORS:
                    return tokens.COLORS[value]
                if value in tokens.STAGES:
                    return tokens.STAGES[value][0]
        return value

    def tokens(self, **colors: Any) -> "Stylesheet":
        for name, value in colors.items():
            if isinstance(value, (tuple, list)):
                if len(value) != 2:
                    raise ValueError(f"token {name}: give a color or an (ink, tint) pair")
                self.layers["stages"][name] = (self.resolve(value[0]), self.resolve(value[1]))
            else:
                self.layers["colors"][name] = self.resolve(value)
        return self

    def modes(self, **colors: Any) -> "Stylesheet":
        for name, value in colors.items():
            fill, edge = (value[0], value[1]) if isinstance(value, (tuple, list)) else (value, value)
            self.layers["modes"][name] = self.resolve(fill)
            self.layers["mode_edges"][name] = self.resolve(edge)
        return self

    def web(self, **colors: Any) -> "Stylesheet":
        self.layers["web"].update({k: self.resolve(v) for k, v in colors.items()})
        return self

    def site(self, **colors: Any) -> "Stylesheet":
        return self.web(**colors)

    def role(self, name: str, **mark: Any) -> "Stylesheet":
        from .style import tokens
        bad = [k for k in mark if k not in ROLE_FIELDS]
        if bad:
            raise ValueError(f"role {name}: unknown mark field(s) {', '.join(bad)}; use {', '.join(ROLE_FIELDS)}")
        with S.using(self):
            if name in tokens.ROLES:
                spec = dict(tokens.ROLES[name])
            else:
                known = name in tokens.COLORS or name in tokens.STAGES
                spec = {"color": name if known else "accent", "ls": "-", "marker": "o", "z": 3.0}
        if "ls" in mark:
            mark["ls"] = LINESTYLES.get(str(mark["ls"]), mark["ls"])
        spec.update(mark)
        self.layers["roles"][name] = spec
        return self

    def series(self, key: str, role: str = "ours", label: str | None = None, **mods: Any) -> "Stylesheet":
        from .spec.ast import SeriesDecl
        from .types import Span
        options = {k: (" ".join(v) if isinstance(v, (list, tuple)) else str(v)) for k, v in mods.items()}
        self.decls[str(key)] = SeriesDecl(str(key), role, label, Span(str(self.path or "<stylesheet>"), 1), options)
        return self

    def sizes(self, **sizes: float) -> "Stylesheet":
        self.layers["sizes"].update({k: float(v) for k, v in sizes.items()})
        return self

    def weights(self, **weights: float) -> "Stylesheet":
        self.layers["weights"].update({k: float(v) for k, v in weights.items()})
        return self

    def marks(self, **sizes: float) -> "Stylesheet":
        self.layers["marks"].update({k: float(v) for k, v in sizes.items()})
        return self

    def venue(self, name: str, like: str | None = None, **values: Any) -> "Stylesheet":
        from .style.venues import VENUES, Venue, length
        with S.using(self):
            start = VENUES.get(like or name) or Venue(name, 6.2, 6.2)
        known = {f.name for f in dc_fields(Venue)}
        bad = [k for k in values if k not in known]
        if bad:
            raise ValueError(f"venue {name}: unknown field(s) {', '.join(bad)}; use {', '.join(sorted(known))}")
        for k in ("col", "wide", "height"):
            if isinstance(values.get(k), str):
                values[k] = length(values[k])
        if isinstance(values.get("canvas"), (tuple, list)):
            values["canvas"] = tuple(length(v) if isinstance(v, str) else float(v) for v in values["canvas"])
        self.layers["venues"][name] = replace(start, name=name, **values)
        return self

    def fonts(self, text: str | None = None, math: str | None = None, media: Iterable[str] | str | None = None,
              engine: str | None = None, preamble: Iterable[str] | str | None = None) -> "Stylesheet":
        if engine is not None or preamble is not None:
            from .style.engine import lines, normal
            self.text_engine = (normal(engine or "tex"), lines(preamble))
        if text is None and math is None and (engine is not None or preamble is not None):
            return self
        from .types import canonical
        for m in ([media] if isinstance(media, str) else (media or ["*"])):
            self.font_table[canonical(m)] = (text, math)
        return self

    def letters(self, weight: str | None = None, size: float | None = None, at: tuple | None = None,
                ha: str | None = None, va: str | None = None, inside: bool = True, fmt: str = "({})",
                color: str | None = None, rotation: float = 0.0) -> "Stylesheet":
        if not inside and at is None:
            raise ValueError("letters: inside=False needs at=(x, y) in axes fraction")
        spec = {"weight": weight, "size": None if size is None else float(size), "ha": ha, "va": va,
                "inside": bool(inside), "fmt": fmt, "color": color, "rotation": float(rotation),
                "at": None if at is None else (float(at[0]), float(at[1]))}
        self.layers["letters"].update({k: v for k, v in spec.items() if v is not None})
        return self

    def rc(self, params: dict | None = None, **kw: Any) -> "Stylesheet":
        self.rc_params.update(dict(params or {}))
        self.rc_params.update({k.replace("__", "."): v for k, v in kw.items()})
        return self

    def glyph(self, name: str) -> Callable:
        def deco(fn: Callable) -> Callable:
            self.layers["glyphs"][name] = fn
            return fn
        return deco

    def stage(self, name: str) -> Callable:
        def deco(fn: Callable) -> Callable:
            self.layers["cells"][name] = fn
            return fn
        return deco

    def kind(self, name: str | None = None, aliases: Any = None) -> Callable:
        def deco(target: Any) -> Any:
            obj = target() if isinstance(target, type) else target
            obj.name = name or obj.name or getattr(target, "__name__", "kind").lower()
            if aliases is not None:
                obj.aliases = dict(aliases) if isinstance(aliases, dict) else {a: {} for a in aliases}
            self.layers["kinds"][obj.name] = obj
            for a, d in dict(getattr(obj, "aliases", {}) or {}).items():
                self.layers["aliases"][a] = (obj.name, dict(d))
            return target
        return deco

    def alias(self, name: str, kind: str, **defaults: Any) -> "Stylesheet":
        self.layers["aliases"][name] = (kind, dict(defaults))
        return self

    def series_for(self, declared: Iterable) -> list:
        declared = list(declared or ())
        have = {d.key for d in declared}
        merged: dict[str, Any] = {}
        for s in self.chain:
            merged.update(s.decls)
        return declared + [d for k, d in merged.items() if k not in have]

    def venue_fonts(self, v: Any, medium: str) -> Any:
        from .types import canonical
        got = None
        for s in self.chain:
            for key in ("*", canonical(medium)):
                if key in s.font_table:
                    got = s.font_table[key]
        if got is None:
            return v
        text, math = got
        return replace(v, font=text or v.font, mathtext=math or v.mathtext)

    def rc_overrides(self) -> dict:
        out: dict = {}
        for s in self.chain:
            out.update(s.rc_params)
        return out

    def raw(self) -> list[tuple[str, str]]:
        return [(s.name, k) for s in self.chain for k in s.rc_params]

    def own(self, layer: str) -> dict:
        out: dict = {}
        for s in self.chain:
            out.update(s.layers[layer])
        return out

    def describe(self) -> dict:
        chain = ["house " + self.base] + [s.name + (f" ({s.path})" if s.path else "") for s in self.chain]
        return {
            "chain": chain,
            "hash": self.hash,
            "palette": self.chosen_palette,
            "palette_layers": list(self.palette_overrides),
            "tokens": {**self.own("colors"), **{k: " / ".join(v) for k, v in self.own("stages").items()},
                       **{"mode." + k: v for k, v in self.own("modes").items()}},
            "roles": self.own("roles"),
            "series": {k: {"role": d.role, "label": d.label, **d.options}
                       for k, d in {k: d for s in self.chain for k, d in s.decls.items()}.items()},
            "sizes": self.own("sizes"),
            "weights": self.own("weights"),
            "venues": sorted(self.own("venues")),
            "glyphs": sorted(self.own("glyphs")),
            "stages": sorted(self.own("cells")),
            "kinds": sorted(set(self.own("kinds")) | set(self.own("aliases"))),
            "raw": [f"{n}: rc {k}" for n, k in self.raw()],
        }

    def __repr__(self) -> str:
        return f"Stylesheet({self.name!r}, chain={[s.name for s in self.chain]})"


def frozen(value: Any) -> Any:
    if isinstance(value, (list, tuple)):
        return tuple(frozen(v) for v in value)
    return value


def preload() -> None:
    from .diagram.glyphs import load as load_glyphs
    from .kinds import load_all
    load_all()
    load_glyphs()


def caller_file(depth: int = 2) -> Path | None:
    f = sys._getframe(depth).f_globals.get("__file__")
    try:
        return Path(f).resolve() if f else None
    except OSError:
        return None


def stylesheet(name: str | None = None, base: str | None = None, extends: Any = ()) -> Stylesheet:
    cur = S.loading()
    if cur is not None and not cur.configured and cur.path is not None and caller_file() == cur.path:
        return cur.configure(name, base, extends)
    sheet = Stylesheet(name or "stylesheet", base, extends)
    sheet.configured = True
    return sheet


def default_name(path: Path) -> str:
    if path.parent.name == "figs":
        return path.parent.parent.name
    if path.parent == PACKS:
        return path.stem
    return path.parent.name or path.stem


def load(path: str | Path, name: str | None = None) -> Stylesheet:
    path = Path(path).resolve()
    key = str(path)
    hit = CACHE.get(key)
    if hit is not None and hit.fresh():
        return hit
    preload()
    sheet = Stylesheet(name or default_name(path), path=path)
    mod_name = "figgleton_style_" + digest_bytes(f"{key}:{sheet.digest}".encode())
    spec = importlib.util.spec_from_file_location(mod_name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load stylesheet {path}")
    mod = importlib.util.module_from_spec(spec)
    folder = str(path.parent)
    added = folder not in sys.path
    if added:
        sys.path.insert(0, folder)
    try:
        sys.modules[mod_name] = mod
        with S.collecting(sheet):
            spec.loader.exec_module(mod)
    finally:
        if added:
            sys.path.remove(folder)
    sheet.configured = True
    sheet.module = mod
    sheet.cached.clear()
    CACHE[key] = sheet
    return sheet


def packs() -> list[str]:
    return sorted(p.stem for p in PACKS.glob("*.py") if not p.stem.startswith("_"))


def pack_path(ref: str | Path, origin: Path | None = None) -> Path:
    r = str(ref)
    if not r.endswith(".py") and "/" not in r:
        p = PACKS / f"{r}.py"
        if p.is_file():
            return p
        raise FileNotFoundError(f"unknown stylesheet pack {r!r}; known packs: {', '.join(packs())}")
    p = Path(r).expanduser()
    if not p.is_absolute():
        bases = ([origin.parent] if origin is not None else []) + [Path.cwd()]
        for b in bases:
            if (b / p).is_file():
                return (b / p).resolve()
    if p.is_file():
        return p.resolve()
    raise FileNotFoundError(f"no stylesheet file {r!r}")


def load_pack(ref: str | Path, origin: Path | None = None) -> Stylesheet:
    return load(pack_path(ref, origin))


def locate(figs: Path, config: dict | None = None, spec: Any = None) -> Path | None:
    ref = None
    if config and config.get("stylesheet"):
        ref = str(config["stylesheet"])
    elif spec is not None and hasattr(spec, "get"):
        got = spec.get("stylesheet")
        if got:
            ref = got[-1].raw.strip().strip('"')
    if ref:
        p = Path(ref).expanduser()
        if not p.is_absolute():
            p = figs / p
        return p.resolve()
    for name in FILES:
        p = figs / name
        if p.is_file():
            return p.resolve()
    return None


def error_line(exc: BaseException, path: Path) -> int:
    line = 1
    for fr in traceback.extract_tb(exc.__traceback__):
        try:
            if Path(fr.filename).resolve() == path:
                line = fr.lineno or 1
        except OSError:
            continue
    return line


def for_path(path: str | Path | None) -> Stylesheet | None:
    if path is None:
        return None
    p = Path(path).resolve()
    figs = p.parent if p.is_file() or p.suffix else p
    config: dict = {}
    cfg = figs / "figgleton.toml"
    if cfg.exists():
        import tomllib
        try:
            config = tomllib.loads(cfg.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError):
            config = {}
    spec = None
    if p.is_file() and p.suffix == ".figs":
        import re
        m = re.search(r"^stylesheet:\s*(\S+)", p.read_text(encoding="utf-8"), flags=re.M)
        if m:
            config = {**config, "stylesheet": config.get("stylesheet") or m.group(1).strip('"')}
    found = locate(figs, config, spec)
    if found is None or not found.is_file():
        return None
    return load(found)



__all__ = ["Stylesheet", "stylesheet", "load", "load_pack", "locate", "for_path", "packs", "Kind", "Mark",
           "preload", "CACHE", "PACKS"]
