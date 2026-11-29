from __future__ import annotations

import re
import tomllib
from contextlib import ExitStack
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..spec.ast import ProjectSpec
from ..spec.parser import parse_file
from ..types import MEDIA, Diagnostic, Span, canonical, error, media_list

SPEC = "project.figs"
CONFIG = "figgleton.toml"
VENUE_KEYS = {"paper": ("paper",), "slides": ("talk", "slides"), "web": ("web", "site"), "poster": ("poster",),
              "png": ("png",)}


@dataclass
class Project:
    root: Path
    figs: Path
    spec_path: Path
    spec: ProjectSpec
    diagnostics: list[Diagnostic]
    config: dict = field(default_factory=dict)
    stylesheet: Any = None
    stylesheet_path: Path | None = None

    def using(self):
        from ..style.scope import using
        from ..style.engine import declared, using as engine_using
        stack = ExitStack()
        e = declared(self.spec, self.config)
        if e is not None:
            stack.enter_context(engine_using(e))
        if self.stylesheet is not None:
            stack.enter_context(using(self.stylesheet))
        pick = self.palette_layers()
        if pick is not None:
            from ..style.scope import choosing
            stack.enter_context(choosing(pick))
        return stack

    @property
    def palette_choice(self) -> tuple[str, str]:
        from ..style.palettes import DEFAULT
        if self.stylesheet is not None and self.stylesheet.chosen_palette:
            return self.stylesheet.chosen_palette, "stylesheet"
        got = self.spec.get("palette")
        if got:
            return unquote(got[-1].raw), "spec"
        if self.config.get("palette"):
            return unquote(str(self.config["palette"])), CONFIG
        return DEFAULT, "default"

    @property
    def palette(self) -> str:
        return self.palette_choice[0]

    def palette_layers(self) -> dict | None:
        from ..style.palettes import DEFAULT, PALETTES, layers
        name = self.palette
        if name == DEFAULT or name not in PALETTES:
            return None
        return layers(name)

    @property
    def stylesheet_hash(self) -> str:
        return self.stylesheet.hash if self.stylesheet is not None else ""

    @property
    def data(self) -> Path:
        d = self.config.get("data")
        return (self.figs / d) if d else self.figs / "data"

    @property
    def out(self) -> Path:
        d = self.config.get("out")
        return (self.figs / d) if d else self.figs / "out"

    @property
    def media(self) -> tuple[str, ...]:
        return media_list(self.config.get("media")) or ("paper",)

    @property
    def style(self) -> str:
        return str(self.config.get("style") or self.spec.style)

    def venue(self, medium: str) -> str | None:
        v = dict(self.spec.venues)
        v.update({str(k): str(x) for k, x in self.config.get("venues", {}).items()})
        medium = canonical(medium)
        for key in VENUE_KEYS.get(medium, (medium,)):
            if key in v:
                return v[key]
        return None

    def output_name(self, fid: str, medium: str | None = None, variant: str | None = None) -> str:
        names = self.config.get("names", {})
        full = f"{fid}_{variant}" if variant else fid
        table = names.get(medium) if medium else None
        for t in ((table if isinstance(table, dict) else {}), names):
            got = t.get(full)
            if isinstance(got, str):
                return got
            got = t.get(fid)
            if isinstance(got, str):
                return f"{got}_{variant}" if variant else got
        return full

    def name_table(self, fid: str, medium: str) -> dict[str, str]:
        out = {}
        for t in (self.config.get("names", {}), self.config.get("names", {}).get(medium)):
            if isinstance(t, dict):
                out.update({k: v for k, v in t.items() if isinstance(v, str) and k.startswith(fid)})
        return dict(sorted(out.items()))

    def final_documents(self) -> list[Path]:
        docs = self.config.get("final", {}).get("documents", [])
        return [(self.root / d) for d in docs]


def locate(path: str | Path | None = None) -> Path:
    p = Path(path or ".").resolve()
    if p.is_file():
        return p
    for cand in (p / SPEC, p / "figs" / SPEC):
        if cand.exists():
            return cand
    for parent in p.parents:
        for cand in (parent / SPEC, parent / "figs" / SPEC):
            if cand.exists():
                return cand
    raise FileNotFoundError(f"no {SPEC} found at or above {p}")


def unquote(raw: str) -> str:
    return str(raw).strip().strip('"').strip("'").strip()


def palette_diagnostics(project: "Project") -> list[Diagnostic]:
    from ..spec.diagnostics import suggest
    from ..style.palettes import PALETTES
    name = unquote(str(project.config.get("palette") or ""))
    if not name or name in PALETTES:
        return []
    hint = suggest(name, PALETTES)
    known = f"known palettes: {', '.join(PALETTES)}"
    return [error(f"{CONFIG}: unknown palette {name!r}", Span(str(project.figs / CONFIG), 1),
                  f"{hint} {known}" if hint else known)]


def style_diagnostics(style: str, spec_path: Path, spec: ProjectSpec) -> list[Diagnostic]:
    from ..style.house import VERSIONS
    if style in VERSIONS:
        return []
    line = 1
    for n, raw in enumerate(spec_path.read_text(encoding="utf-8").splitlines(), 1):
        if raw.startswith("style:"):
            line = n
            break
    return [error(f"unknown house style version {style!r}", Span(str(spec_path), line),
                  f"known versions: {', '.join(VERSIONS)}; run 'fig upgrade' to pin {VERSIONS[-1]}")]


def load_stylesheet(figs: Path, config: dict, spec: ProjectSpec) -> tuple[Any, Path | None, list[Diagnostic]]:
    from ..stylesheet import error_line, load, locate
    path = locate(figs, config, spec)
    if path is None:
        return None, None, []
    if not path.is_file():
        return None, path, [error(f"stylesheet {path} not found", Span(str(figs / CONFIG), 1))]
    try:
        return load(path), path, []
    except Exception as exc:
        return None, path, [error(f"stylesheet {path.name}: {type(exc).__name__}: {exc}",
                                  Span(str(path), error_line(exc, path)))]


def open_project(path: str | Path | None = None) -> Project:
    spec_path = locate(path)
    figs = spec_path.parent
    root = figs.parent if figs.name == "figs" else figs
    spec, diags = parse_file(spec_path)
    cfg_path = figs / CONFIG
    config: dict = {}
    if cfg_path.exists():
        try:
            config = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError as exc:
            diags.append(error(f"cannot read {CONFIG}: {exc}", Span(str(cfg_path), 1)))
    sheet, sheet_path, more = load_stylesheet(figs, config, spec)
    diags.extend(more)
    if sheet is not None:
        from ..style.scope import using
        with using(sheet):
            spec, parsed = parse_file(spec_path)
        diags = [d for d in diags if d.span is None or d.span.file != str(spec_path)] + parsed
    project = Project(root, figs, spec_path, spec, diags, config, sheet, sheet_path)
    for m in project.media:
        if m not in MEDIA:
            diags.append(error(f"{CONFIG}: unknown medium {m!r}", Span(str(cfg_path), 1), ", ".join(MEDIA)))
    diags.extend(style_diagnostics(project.style, spec_path, spec))
    diags.extend(palette_diagnostics(project))
    return project


TEMPLATE_FIGS = """# figgleton project spec: one `fig` block per figure, rendered in every medium.
# Workflow: run figs/make_data.py (fig.save) -> fig dev (live page) -> fig build.

# House style pin. `fig upgrade` repins to a newer version when you choose to.
style: {style}

# Where each medium lands (paper width, beamer canvas, web page).
venues: paper = article(margin=1.15in), talk = beamer, web

# series key = role "legend label". Roles: ours, prior, reference, measured, theory, other.
series:
  model = ours "model"
  baseline = prior "baseline"
  * = measured

# Dataset `example` is written by figs/make_data.py with fig.save.
fig example [wide]:
  xy example: x -> y
    by: series
  caption: Example figure; replace with your own.
"""

TEMPLATE_TOML = """data = "data"
out = "out"
media = ["paper"]

[names]

[venues]

[final]
documents = []
"""

TEMPLATE_STYLE = """import figgleton as fig

style = fig.stylesheet("project")

# Start from a pack: learning, nuclear, statmech.
# style = fig.stylesheet("project", extends=["statmech"])

# Named colors usable anywhere a color is accepted.
# style.tokens(accent="#CC79A7")

# A new role, then series that use it.
# style.role("seed", color="accent", ls="dashed", marker=None, alpha=0.35)
# style.series("seed*", role="seed")

# A venue of your own, referenced from `venues:` in project.figs.
# style.venue("thesis", like="article", col="5.5in", wide="5.5in")

# Fonts per medium.
# style.fonts(text="Charter", math="stix", media="web")
"""

TEMPLATE_DATA = """from pathlib import Path

import numpy as np
import pandas as pd

import figgleton as fig

DATA = Path(__file__).resolve().parent / "data"


def main() -> None:
    x = np.linspace(0.0, 10.0, 41)
    frame = pd.concat([
        pd.DataFrame({{"series": "model", "x": x, "y": np.sqrt(x), "err": 0.0}}),
        pd.DataFrame({{"series": "baseline", "x": x, "y": 0.3 * x, "err": 0.0}}),
        pd.DataFrame({{"series": "measured", "x": x[::8], "y": np.sqrt(x[::8]) + 0.05, "err": 0.1}}),
    ])
    # Column meaning: (symbol, words, unit), fig.series(), fig.err(of), fig.flag(label), fig.key().
    fig.save("example", frame, root=DATA, series=fig.series(), x=("$x$", "control parameter"),
             y=("$y$", "response", "a.u."), err=fig.err("y"))


if __name__ == "__main__":
    main()
"""


def init(path: str | Path | None = None) -> list[Path]:
    from ..style.house import CURRENT
    base = Path(path or ".").resolve()
    figs = base if base.name == "figs" else base / "figs"
    figs.mkdir(parents=True, exist_ok=True)
    (figs / "data").mkdir(exist_ok=True)
    made = []
    files = ((SPEC, TEMPLATE_FIGS.format(style=CURRENT)), (CONFIG, TEMPLATE_TOML),
             ("style.py", TEMPLATE_STYLE), ("make_data.py", TEMPLATE_DATA.format()),
             (".gitignore", "out/\n__pycache__/\n"), ("data/.gitkeep", ""))
    for name, text in files:
        p = figs / name
        if not p.exists():
            p.write_text(text, encoding="utf-8")
            made.append(p)
    return made


SHEET_BASE = re.compile(r"""(\bstylesheet\([^)]*?\bbase\s*=\s*)(["'])[^"']*\2""")


def repin(project: Project, version: str) -> list[Path]:
    changed = []
    text = project.spec_path.read_text(encoding="utf-8")
    if re.search(r"^style:.*$", text, flags=re.M):
        new = re.sub(r"^style:.*$", f"style: {version}", text, count=1, flags=re.M)
    else:
        new = f"style: {version}\n" + text
    if new != text:
        project.spec_path.write_text(new, encoding="utf-8")
        changed.append(project.spec_path)
    cfg = project.figs / CONFIG
    if "style" in project.config and cfg.exists():
        t = cfg.read_text(encoding="utf-8")
        t2 = re.sub(r"^style\s*=.*$", f'style = "{version}"', t, count=1, flags=re.M)
        if t2 != t:
            cfg.write_text(t2, encoding="utf-8")
            changed.append(cfg)
    sheet = project.stylesheet_path
    if sheet is not None and sheet.is_file() and sheet.resolve().is_relative_to(project.root.resolve()):
        t = sheet.read_text(encoding="utf-8")
        t2 = SHEET_BASE.sub(lambda m: f"{m.group(1)}{m.group(2)}{version}{m.group(2)}", t, count=1)
        if t2 != t:
            sheet.write_text(t2, encoding="utf-8")
            changed.append(sheet)
    return changed
