from __future__ import annotations

import zlib
from typing import Any

import numpy as np
from matplotlib.transforms import ScaledTranslation, blended_transform_factory

from ..style import tokens
from ..style.theme import Mark

GOLDEN = 0.6180339887498949


def tag(artists: Any, layer_ctx: Any = None) -> Any:
    if layer_ctx is None:
        return artists
    if isinstance(layer_ctx, tuple) and len(layer_ctx) == 2:
        ctx, layer = layer_ctx
        if ctx is not None:
            ctx.add(artists, layer)
        return artists
    if hasattr(layer_ctx, "add"):
        layer_ctx.add(artists, None)
    elif callable(layer_ctx):
        layer_ctx(artists)
    return artists


def arr(v: Any) -> np.ndarray:
    return np.atleast_1d(np.asarray(v, dtype=float))


def err(e: Any, n: int) -> np.ndarray | None:
    if e is None:
        return None
    if isinstance(e, (tuple, list)) and len(e) == 2 and np.ndim(e[0]) >= 1 and np.ndim(e[1]) >= 1 and n != 2:
        return np.vstack([arr(e[0]), arr(e[1])])
    a = np.asarray(e, dtype=float)
    if a.ndim == 2 and a.shape[0] == 2:
        return a
    if a.ndim == 0:
        return np.full(n, float(a))
    return a


def shift(ax, dx: float = 0.0, dy: float = 0.0, base=None):
    base = ax.transData if base is None else base
    if not dx and not dy:
        return base
    return base + ScaledTranslation(dx / 72.0, dy / 72.0, ax.figure.dpi_scale_trans)


def edge_transform(ax, axis: str = "y"):
    if axis == "y":
        return blended_transform_factory(ax.transData, ax.transAxes)
    return blended_transform_factory(ax.transAxes, ax.transData)


class Scale:
    def __init__(self, ax, axis: str = "y") -> None:
        self.t = (ax.yaxis if axis == "y" else ax.xaxis).get_transform()

    def fwd(self, v: float) -> float:
        return float(self.t.transform(np.array([[v]], dtype=float))[0, 0])

    def inv(self, v: float) -> float:
        return float(self.t.inverted().transform(np.array([[v]], dtype=float))[0, 0])


def jitter(n: int, width: float = 0.25, key: Any = None) -> np.ndarray:
    phase = (zlib.crc32(str(key).encode()) % 10007) / 10007.0 if key is not None else 0.5
    u = (phase + GOLDEN * np.arange(1, n + 1)) % 1.0
    return (u - 0.5) * width


def dodge(i: int, n: int, step: float) -> float:
    return (i - (n - 1) / 2.0) * step


def default_ref() -> Mark:
    r = tokens.REFLINE
    return Mark(color=tokens.COLORS[r["color"]], ls=r["ls"], lw=r["lw"], alpha=r["alpha"], z=r["z"], role="refline",
                form="line")


def default_span() -> Mark:
    s = tokens.SPAN
    return Mark(color=tokens.COLORS[s["color"]], lw=0.0, alpha=s["alpha"], band=s["alpha"], z=s["z"] + 1.0,
                role="span", form="band")


def hollow(mark: Mark, fill: str | None = None) -> Mark:
    return mark.hollow(fill)


def muted(mark: Mark, color: str | None = None) -> Mark:
    return mark.muted(color)


def ghost(mark: Mark) -> Mark:
    return mark.ghost()
