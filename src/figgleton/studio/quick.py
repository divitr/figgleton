from __future__ import annotations

import shutil
from pathlib import Path

from ..types import Diagnostic, error
from . import wizard

KINDS = ("xy", "hist", "strip", "parity")
QUICK = "_quick"


def head_rows(kind: str, name: str, x: str, y: str | None, by: str | None, logx: bool, logy: bool) -> list[str]:
    rows = [f"  {kind} {name}: {x} -> {y}"]
    if by:
        rows.append(f"    by: {by}")
    if logx:
        rows.append("    logx")
    if logy:
        rows.append("    logy")
    return rows


def plan(ds, req: dict, taken) -> dict:
    kind = str(req.get("kind") or "xy").strip()
    if kind not in KINDS:
        raise ValueError(f"quickplot kind must be one of {', '.join(KINDS)}")
    gx, gys, gby = wizard.guess(ds)
    x = str(req.get("x") or "").strip() or gx
    y = str(req.get("y") or "").strip() or None
    by = req.get("by")
    by = gby if by is None else (str(by).strip() or None)
    if kind != "hist" and y is None:
        y = gys[0] if gys else None
    missing = [c for c in (x, y, by) if c and not ds.has(c)]
    if missing:
        raise ValueError(f"dataset {ds.name!r} has no column {missing[0]!r}")
    if not x or (kind != "hist" and not y):
        raise ValueError("quickplot needs x and y columns")
    by_line = by
    bins = int(req.get("bins") or max(5, min(40, round(len(ds) ** 0.5))))
    fid = wizard.unique(f"{ds.name}_{x}_{kind}" if kind == "hist" else f"{ds.name}_{y}_{kind}", taken)
    flags = "col" if kind in ("parity",) else "wide"
    note = []
    if kind == "hist":
        name = f"{ds.name}_{x}_hist"
        value = "density" if req.get("density") else "count"
        rows = head_rows("hist", name, x, value, by_line, bool(req.get("logx")), bool(req.get("logy")))
        rows.append("    draw: * = step")
        note = [f"  # needs dataset {name}: fig.save(\"{name}\", fig.transforms.hist(fig.load(\"{ds.name}\", DATA), "
                f"\"{x}\", bins={bins}" + (", density=True" if value == "density" else "") +
                (f", by=\"{by}\"" if by else "") + "), root=DATA)"]
        source = {"name": name, "x": x, "bins": bins, "by": by, "density": value == "density"}
    else:
        rows = head_rows(kind, ds.name, x, y, by_line, bool(req.get("logx")), bool(req.get("logy")))
        source = None
    cap = wizard.caption(ds, x, [y]) if y and kind != "hist" else None
    text = [f"fig {fid} [{flags}]:", *note, *rows]
    if cap:
        text.append(f"  caption: {wizard.quote(cap)}")
    return {"id": fid, "kind": kind, "text": "\n".join(text), "hist": source}


def hist_root(ds, source: dict, out: Path) -> Path:
    from ..data import transforms
    from ..data.store import save
    root = out / QUICK / "data"
    if root.exists():
        shutil.rmtree(root)
    root.mkdir(parents=True, exist_ok=True)
    h = transforms.hist(ds, source["x"], bins=source["bins"], density=source["density"], by=source["by"])
    save(source["name"], h, root=root)
    return root


def render(project, spec_text: str, fid: str, medium: str, data_root: Path, stem: Path) -> tuple[list[Path], list[Diagnostic]]:
    from ..kinds import load_all
    from ..render import close, render as draw, write
    from ..spec.parser import parse
    from ..spec.resolve import resolve
    from ..style.theme import theme
    load_all()
    diags: list[Diagnostic] = []
    files: list[Path] = []
    with project.using():
        spec, ds = parse(spec_text, str(project.spec_path))
        figure = spec.figure(fid)
        if figure is None:
            return [], [error("quickplot block did not parse")] + [d for d in ds if d.level == "error"]
        plans, more = resolve(spec, figure, medium, data_root)
        diags.extend(more)
        if not plans or any(d.level == "error" for d in more):
            return [], diags
        th = theme(version=project.style, venue_spec=project.venue(medium), medium=medium, dark=False,
                   series=spec.series)
        r = None
        try:
            r = draw(plans[0], th)
            diags.extend(r.diagnostics)
            files = list(write(r, stem, ("png",)))
        finally:
            if r is not None:
                close(r)
    return files, diags
