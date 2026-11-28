from __future__ import annotations

from pathlib import Path

import matplotlib as mpl

META = {"pdf": {"CreationDate": None, "ModDate": None, "Creator": "figgleton", "Producer": "figgleton"},
        "svg": {"Date": None, "Creator": "figgleton"}, "png": {"Software": "figgleton"}}
GHOST = 0.15
TRUTHY = ("1", "true", "yes", "on", "ghost")


def save(figure, path: Path, fmt: str, bbox=None, transparent: bool = False, metadata: dict | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    meta = dict(META.get(fmt, {}))
    if metadata and metadata.get(fmt):
        meta.update(metadata[fmt])
    kw = {"format": fmt, "metadata": meta, "transparent": transparent, "bbox_inches": bbox}
    figure.savefig(path, **kw)
    return path


def freeze(figure) -> None:
    for ax in figure.axes:
        if getattr(ax, "name", "") == "3d":
            continue
        ax.set_xlim(ax.get_xlim())
        ax.set_ylim(ax.get_ylim())
        ax.set_autoscale_on(False)


def flag(plan, name: str) -> bool:
    opts = getattr(plan, "options", None) or {}
    v = opts.get(name)
    if v is None:
        return False
    if isinstance(v, bool):
        return v
    return str(v).strip().lower() in TRUTHY or str(v).strip() == ""


def ghost_mode(r) -> bool:
    plan = r.context.plan
    if flag(plan, "ghost"):
        return True
    raw = str((getattr(plan, "options", None) or {}).get("reveal") or "")
    return "ghost" in raw.split()


class Visibility:
    def __init__(self, r, ghost: bool) -> None:
        self.r = r
        self.ghost = ghost
        self.saved = {}
        for artists in r.context.layers.values():
            for a in artists:
                if id(a) not in self.saved:
                    self.saved[id(a)] = (a, a.get_visible(), a.get_alpha())

    def show(self, shown: frozenset[str]) -> None:
        self.reset()
        for layer, artists in self.r.context.layers.items():
            if layer in shown:
                continue
            for a in artists:
                if self.ghost:
                    base = self.saved[id(a)][2]
                    a.set_alpha(GHOST if base is None else base * GHOST)
                else:
                    a.set_visible(False)
        for layer, artists in self.r.context.layers.items():
            if layer in shown:
                for a in artists:
                    _, vis, alpha = self.saved[id(a)]
                    a.set_visible(vis)
                    a.set_alpha(alpha)

    def reset(self) -> None:
        for a, vis, alpha in self.saved.values():
            a.set_visible(vis)
            a.set_alpha(alpha)


def step_path(stem: Path, k: int, fmt: str) -> Path:
    return stem.with_name(f"{stem.name}_{k}.{fmt}")


def write_steps(r, stem: Path, formats: tuple[str, ...], metadata: dict | None = None, ghost: bool | None = None,
                transparent: bool | None = None) -> list[Path]:
    out = []
    stem = Path(stem)
    plan = r.context.plan
    if ghost is None:
        ghost = ghost_mode(r)
    if transparent is None:
        transparent = flag(plan, "transparent")
    rc = dict(r.rc)
    rc["savefig.bbox"] = None
    with mpl.rc_context(rc):
        figure = r.figure
        freeze(figure)
        vis = Visibility(r, ghost)
        vis.reset()
        for fmt in formats:
            out.append(save(figure, stem.with_suffix("." + fmt), fmt, None, transparent, metadata))
        if r.steps and len(r.steps) > 1:
            for k, shown in enumerate(r.steps, 1):
                vis.show(frozenset(shown))
                for fmt in formats:
                    out.append(save(figure, step_path(stem, k, fmt), fmt, None, transparent, metadata))
            vis.reset()
    return out
