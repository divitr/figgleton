from __future__ import annotations

import inspect
import json
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from ..data.store import jsonable

FORMATS = {"paper": ("pdf", "png"), "slides": ("pdf", "png"), "web": ("svg",), "poster": ("pdf",), "png": ("png",)}
DPI = {"png": 200}


def stem_for(out: Path, medium: str, name: str, dark: bool = False) -> Path:
    return out / medium / (name + ("_dark" if dark else ""))


@contextmanager
def pdf_keywords(text: str | None):
    from . import reveal
    meta = getattr(reveal, "META", None)
    if not text or not isinstance(meta, dict):
        yield
        return
    saved = meta.get("pdf")
    meta["pdf"] = dict(saved or {}, Keywords=text)
    try:
        yield
    finally:
        if saved is None:
            meta.pop("pdf", None)
        else:
            meta["pdf"] = saved


def write_files(r, stem: Path, medium: str, kw: str | None) -> list[Path]:
    from ..render import write
    formats = FORMATS.get(medium, ("pdf",))
    if medium in DPI:
        r.rc = dict(r.rc, **{"savefig.dpi": DPI[medium]})
    from . import reveal
    params = inspect.signature(reveal.write_steps).parameters
    if "metadata" in params and kw:
        return list(reveal.write_steps(r, Path(stem), formats, metadata={"pdf": {"Keywords": kw}}))
    with pdf_keywords(kw):
        return list(write(r, stem, formats))


def box(ax, figure) -> list[float]:
    pos = ax.get_position()
    return [round(float(v), 5) for v in (pos.x0, pos.y0, pos.width, pos.height)]


def layout(r, plan, name: str, medium: str, files: list[Path]) -> dict[str, Any]:
    figure = r.figure
    w, h = figure.get_size_inches()
    panels = []
    for pc in r.context.panels:
        p = pc.plan
        panels.append({"index": p.index, "kind": p.kind, "letter": p.letter, "row": p.row, "col": p.col,
                       "keys": jsonable({k: v for k, v in p.keys.items()}), "box": box(pc.ax, figure)})
    return {
        "figure": plan.id,
        "name": name,
        "medium": medium,
        "variant": plan.variant,
        "size": [round(float(w), 4), round(float(h), 4)],
        "grid": list(plan.grid),
        "caption": plan.caption,
        "panels": panels,
        "steps": [sorted(s) for s in r.steps],
        "files": sorted(p.name for p in files),
        "meta": jsonable(r.context.meta),
        "lint": lint_record(r, plan),
    }


def lint_record(r, plan) -> dict[str, Any]:
    try:
        from ..lint.record import record
        return jsonable(record(r, plan))
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}


def write_layout(r, plan, stem: Path, medium: str, files: list[Path]) -> Path:
    p = stem.with_suffix(".json")
    p.parent.mkdir(parents=True, exist_ok=True)
    data = layout(r, plan, stem.name, medium, files)
    p.write_text(json.dumps(data, indent=1, sort_keys=True, default=str) + "\n", encoding="utf-8")
    return p


def describe_svg(path: Path, title: str | None, desc: str | None) -> None:
    import re
    from xml.sax.saxutils import escape
    if not (title or desc) or path.suffix != ".svg" or not path.is_file():
        return
    text = path.read_text(encoding="utf-8")
    m = re.search(r"<svg\b[^>]*>", text)
    if not m or "<title>" in text[m.end():m.end() + 400]:
        return
    head = text[:m.end()]
    if "role=" not in head:
        head = head[:-1] + ' role="img">'
    parts = (f"\n <title>{escape(title)}</title>" if title else "") + (f"\n <desc>{escape(desc)}</desc>" if desc else "")
    path.write_text(head + parts + text[m.end():], encoding="utf-8")


def plain(text: str | None) -> str | None:
    if not text:
        return None
    import re
    t = re.sub(r"\$([^$]*)\$", lambda m: re.sub(r"[\\{}^_]", "", m.group(1)), str(text))
    return " ".join(t.split()) or None


def emit(r, plan, out: Path, medium: str, name: str, dark: bool, kw: str | None) -> list[Path]:
    stem = stem_for(out, medium, name, dark)
    files = write_files(r, stem, medium, kw)
    opts = plan.options if isinstance(plan.options, dict) else {}
    for f in files:
        describe_svg(Path(f), plain(opts.get("title")) or plan.id, plain(plan.caption))
    if not dark:
        files.extend(write_extras(r, stem))
        files.append(write_layout(r, plan, stem, medium, files))
    return files


def write_extras(r, stem: Path) -> list[Path]:
    out = []
    for name, fn in getattr(r, "extras", None) or []:
        try:
            text = fn(r.context)
        except TypeError:
            text = fn()
        if hasattr(text, "savefig"):
            out.extend(write_figure_extra(r, text, stem, name, getattr(fn, "transparent", False)))
            continue
        if not isinstance(text, (str, bytes)):
            continue
        p = stem.parent / (stem.name + name) if name.startswith(".") else stem.parent / name
        p.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(text, bytes):
            p.write_bytes(text)
        else:
            p.write_text(text, encoding="utf-8")
        out.append(p)
    return out


def write_figure_extra(r, figure, stem: Path, name: str, transparent: bool) -> list[Path]:
    import matplotlib as mpl
    import matplotlib.pyplot as plt

    from .reveal import save
    out = []
    target = stem.parent / f"{stem.name}_{name}"
    with mpl.rc_context(getattr(r, "rc", {}) or {}):
        for fmt in ("pdf", "png"):
            out.append(save(figure, target.with_suffix("." + fmt), fmt, None, transparent))
    plt.close(figure)
    return out


INDEX = "index.tex"


def index_entries(folder: Path) -> list[dict[str, Any]]:
    out = []
    for p in sorted(folder.glob("*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(d, dict) or "figure" not in d or "size" not in d:
            continue
        out.append(d)
    return out


def index_text(folder: Path, medium: str) -> str:
    lines = ["% figgleton index: generated by fig build, do not edit"]
    seen = set()
    for d in index_entries(folder):
        name = d.get("name") or d["figure"]
        steps = len(d.get("steps") or [])
        steps = steps if steps > 1 else 0
        w, h = (float(v) for v in d["size"][:2])
        keys = [name]
        if d.get("variant"):
            keys.append(f"{d['figure']}_{d['variant']}")
        else:
            keys.append(d["figure"])
        for key in keys:
            if key in seen:
                continue
            seen.add(key)
            lines.append(f"\\figgleton@entry{{{medium}}}{{{key}}}{{{name}}}{{{steps}}}{{{w:.4f}in}}{{{h:.4f}in}}")
            for k, panel in enumerate(sorted(d.get("panels") or [], key=lambda q: q.get("index", 0)), 1):
                box = panel.get("box") or [0, 0, 0, 0]
                lines.append(f"\\figgleton@panel{{{medium}}}{{{key}}}{{{k}}}{{{float(box[2]) * w:.4f}in}}")
    return "\n".join(lines) + "\n"


def write_index(out: Path, medium: str) -> Path | None:
    folder = Path(out) / medium
    if not folder.is_dir():
        return None
    p = folder / INDEX
    text = index_text(folder, medium)
    if not p.exists() or p.read_text(encoding="utf-8") != text:
        p.write_text(text, encoding="utf-8")
    return p
