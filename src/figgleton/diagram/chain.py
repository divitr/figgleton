from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import numpy as np

from .. import nuclear
from ..kinds.base import FieldSpec, Kind, Needs
from ..spec import values as V
from . import ink
from .kinds import lengths, natural, numbers, pt, quoted, unquote
from .scene import Scene

UNIT = 24.6
BOX = (1.6, 1.0)
SPLIT_H = 1.3
PITCH = 2.7
GAP = 0.8
NAME_SIZE = 8.5
SPLIT_SIZE = 8.0
LIFE_SIZE = 7.0
NOTE_SIZE = 6.5
STAMP_SIZE = 7.0
PARTICLE_SIZE = 8.0
PHOTON = {"lw": 0.8, "amp": 1.4, "taper": 0.3, "head": (5.0, 1.8)}
GHOST_LS = (0, (3, 2))


def nuclide_label(word: str) -> str:
    try:
        sym, a, meta, _ = nuclear.parse(word)
    except (ValueError, KeyError):
        return word
    m = meta.replace("m", r"{\rm m}") if meta else ""
    return rf"$^{{{a}{m}}}${sym}"


@dataclass
class Part:
    name: str
    life: str


@dataclass
class ChainNode:
    key: str
    parts: list[Part]
    col: float
    row: float
    ghost: bool = False
    above: str | None = None
    x: float = 0.0
    y: float = 0.0
    w: float = BOX[0]
    h: float = BOX[1]

    def part_y(self, i: int) -> float:
        n = len(self.parts)
        return self.y + self.h / 2 - (i + 0.5) * self.h / n


@dataclass
class Emit:
    particle: str
    count: int = 1
    label: str | None = None


@dataclass
class Edge:
    a: str
    b: str
    curved: bool = False
    beta_n: bool = False
    branch: str | None = None
    ghost: bool = False
    side: str = "right"
    emits: list[Emit] = field(default_factory=list)


def take_point(ws: list[str], i: int) -> tuple[tuple[float, float], int]:
    x = float(ws[i])
    j = i + 1
    if j < len(ws) and ws[j] == ",":
        j += 1
    return (x, float(ws[j])), j + 1


def parse_node(ws: list[str]) -> ChainNode:
    key = ws[1]
    i = 3 if len(ws) > 2 and ws[2] == "=" else 2
    parts: list[Part] = []
    ghost, above, at = False, None, (0.0, 0.0)
    while i < len(ws):
        w = ws[i]
        if w == "|":
            i += 1
            continue
        if w == "at":
            at, i = take_point(ws, i + 1)
            continue
        if w == "ghost":
            ghost = True
            i += 1
            continue
        if w == "above":
            above = unquote(ws[i + 1])
            i += 2
            continue
        has_life = i + 1 < len(ws) and quoted(ws[i + 1])
        parts.append(Part(nuclide_label(w), unquote(ws[i + 1]) if has_life else ""))
        i += 2 if has_life else 1
    return ChainNode(key, parts, at[0], at[1], ghost, above)


def parse_edge(ws: list[str]) -> Edge:
    e = Edge(ws[0], ws[2], curved=ws[1] == "~>")
    i = 3
    while i < len(ws):
        w = ws[i]
        if w == "beta-n":
            e.beta_n = True
        elif w == "ghost":
            e.ghost = True
        elif w == "side":
            e.side = ws[i + 1]
            i += 1
        elif w == "emit":
            em = Emit(ws[i + 1])
            i += 1
            if i + 1 < len(ws) and ws[i + 1].isdigit():
                em.count = int(ws[i + 1])
                i += 1
            if i + 1 < len(ws) and quoted(ws[i + 1]):
                em.label = unquote(ws[i + 1])
                i += 1
            e.emits.append(em)
        elif quoted(w):
            e.branch = unquote(w)
        i += 1
    return e


@dataclass
class Chain:
    nodes: dict[str, ChainNode]
    edges: list[Edge]


def parse(statements: list) -> Chain:
    nodes: dict[str, ChainNode] = {}
    edges: list[Edge] = []
    for s in statements:
        ws = list(s.words)
        if not ws:
            continue
        if ws[0] == "node":
            n = parse_node(ws)
            nodes[n.key] = n
        elif len(ws) >= 3 and ws[1] in ("->", "~>"):
            edges.append(parse_edge(ws))
    return Chain(nodes, edges)


def arrange(chain: Chain, box=BOX, split_h: float = SPLIT_H, pitch: float = PITCH, gap: float = GAP) -> None:
    for n in chain.nodes.values():
        n.w = box[0]
        n.h = split_h if len(n.parts) > 1 else box[1]
    rows = sorted({n.row for n in chain.nodes.values()})
    heights = {r: max(n.h for n in chain.nodes.values() if n.row == r) for r in rows}
    y, centers = 0.0, {}
    for k, r in enumerate(rows):
        if k:
            y -= heights[rows[k - 1]] / 2 + gap + heights[r] / 2
        centers[r] = y
    for n in chain.nodes.values():
        n.x = n.col * pitch
        n.y = centers[n.row]


def endpoint(chain: Chain, ref: str) -> tuple[ChainNode, int | None]:
    key, _, part = ref.partition(".")
    return chain.nodes[key], (int(part) if part else None)


class Painter:
    def __init__(self, ax, hue_ink: str, hue_tint: str, text: str = ink.TEXT, life: str = ink.GRAY) -> None:
        self.ax = ax
        self.ink = hue_ink
        self.tint = hue_tint
        self.text = text
        self.life = life
        self.artists: list = []

    def add(self, arts: list) -> list:
        self.artists.extend(arts)
        return arts

    def node(self, n: ChainNode) -> None:
        ax = self.ax
        if len(n.parts) > 1:
            self.add(ink.split_box(ax, (n.x, n.y), n.w, n.h, [(p.name, p.life) for p in n.parts], self.ink, self.tint,
                                   size=SPLIT_SIZE, life_size=LIFE_SIZE, text=self.text, life_color=self.life))
        else:
            p = n.parts[0] if n.parts else Part("", "")
            self.add(ink.box(ax, (n.x, n.y), n.w, n.h, self.ink, self.tint, ghost=n.ghost, name=p.name,
                             life=p.life or None, size=NAME_SIZE, life_size=LIFE_SIZE, text=self.text,
                             life_color=self.life))
        if n.above:
            fg = ink.paint(ax, "ink") if ink.theme_of(ax) is not None and getattr(ink.theme_of(ax), "dark", False) \
                else self.text
            self.add(ink.label(ax, (n.x, n.y + n.h / 2), n.above, fg, NOTE_SIZE, dy=2.5, va="bottom"))

    def photons(self, origin, count: int, spread: float = 0.3, reach: float = 0.95, inset=(0.06, 0.05),
                waves: int = 3) -> np.ndarray:
        o = np.asarray(origin, float)
        if count <= 1:
            offs = [0.0]
        else:
            offs = list(np.linspace(1.0, -1.0, count))
        for f in offs:
            a = o + (inset[0], inset[1] * f)
            b = o + (reach, spread * f)
            self.add(ink.photon(self.ax, tuple(a), tuple(b), self.ink, waves=waves, z=5, **PHOTON))
        return o + (reach + 0.1, 0.0)

    def stamp(self, at, text: str | None) -> None:
        if text:
            self.add(ink.label(self.ax, tuple(at), text, self.ink, STAMP_SIZE, ha="left", va="center"))

    def straight(self, chain: Chain, e: Edge) -> None:
        ax = self.ax
        na, _ = endpoint(chain, e.a)
        nb, _ = endpoint(chain, e.b)
        ghost = e.ghost or nb.ghost
        color = ink.GHOST if ghost else self.ink
        if abs(na.x - nb.x) < 1e-9:
            sgn = -1.0 if nb.y < na.y else 1.0
            a = np.array([na.x, na.y + sgn * na.h / 2])
            b = np.array([nb.x, nb.y - sgn * nb.h / 2])
            vertical = True
        else:
            sx = 1.0 if nb.x > na.x else -1.0
            sy = -1.0 if nb.y < na.y else 1.0
            a = np.array([na.x + sx * (na.w / 2 - 0.06), na.y + sy * na.h / 2])
            b = np.array([nb.x - sx * (nb.w / 2 - 0.06), nb.y - sy * nb.h / 2])
            vertical = False
        self.add(ink.arrow(ax, tuple(a), tuple(b), color, lw=0.8 if ghost else 0.9, ls=GHOST_LS if ghost else "-"))
        m = 0.5 * (a + b)
        d = ink.unit(b - a)
        p = ink.perp(d)
        if p[1] < 0:
            p = -p
        if e.branch:
            if vertical:
                self.add(ink.label(ax, (a[0] - 0.1, m[1]), e.branch, color, NOTE_SIZE, ha="right", va="center"))
            else:
                q = m - p * 0.16
                self.add(ink.label(ax, tuple(q), e.branch, color, NOTE_SIZE, ha="right", va="top"))
        emits = list(e.emits)
        if e.beta_n:
            tip = m + p * 0.85
            self.add(ink.arrow(ax, tuple(m + p * 0.05), tuple(tip), self.ink, lw=0.9))
            self.add(ink.label(ax, tuple(tip + (0.08, 0.04)), r"$n$", self.ink, PARTICLE_SIZE, ha="left", va="bottom"))
            ns = [em for em in emits if em.particle == "n"]
            if ns:
                self.stamp(tip + (0.12, -0.28), ns[0].label)
                emits.remove(ns[0])
        for em in emits:
            if em.particle in ("gamma", "g", "photon"):
                end = self.photons(m, em.count, 0.3 if em.count > 1 else 0.0)
                self.stamp(end, em.label)
            else:
                tip = m + np.array([0.95, 0.0])
                self.add(ink.arrow(ax, tuple(m + (0.06, 0.0)), tuple(tip), self.ink, lw=0.9))
                self.add(ink.label(ax, tuple(tip), r"$n$", self.ink, PARTICLE_SIZE, dx=2.0, ha="left", va="bottom"))
                self.stamp(tip + (0.1, -0.2), em.label)

    def curved(self, chain: Chain, e: Edge) -> None:
        na, ia = endpoint(chain, e.a)
        nb, ib = endpoint(chain, e.b)
        sx = 1.0 if e.side == "right" else -1.0
        ya = na.part_y(ia) if ia is not None else na.y + na.h / 4
        yb = nb.part_y(ib) if ib is not None else nb.y - nb.h / 4
        xs = na.x + sx * (na.w / 2 + 0.02)
        rad = -0.8 * sx if yb < ya else 0.8 * sx
        self.add(ink.arrow(self.ax, (xs, ya), (xs, yb), self.ink, lw=0.9, rad=rad))
        apex = np.array([xs + sx * 0.27, 0.5 * (ya + yb)])
        for em in e.emits:
            if em.particle in ("gamma", "g", "photon"):
                end = self.photons(apex, em.count, 0.3 if em.count > 1 else 0.0, reach=0.75, inset=(0.03, 0.04),
                                   waves=2)
                self.stamp(end - (0.02, 0.0), em.label)

    def edge(self, chain: Chain, e: Edge) -> None:
        if e.curved:
            self.curved(chain, e)
        else:
            self.straight(chain, e)


def draw_chain(ax, chain: Chain, hue_ink: str, hue_tint: str) -> Painter:
    painter = Painter(ax, hue_ink, hue_tint)
    for n in chain.nodes.values():
        painter.node(n)
    for e in chain.edges:
        painter.edge(chain, e)
    return painter


class ChainKind(Kind):
    name = "chain"
    statements = True
    fields = (
        FieldSpec("tint"),
        FieldSpec("unit"),
        FieldSpec("box"),
        FieldSpec("pitch", V.number),
        FieldSpec("gap", V.number),
        FieldSpec("split", V.number),
        FieldSpec("pad"),
        FieldSpec("canvas"),
        FieldSpec("frame"),
    )

    def head(self, raw: str, span) -> dict[str, Any]:
        return {}

    def needs(self, plan) -> Needs:
        return Needs(canvas=True)

    def draw(self, ctx) -> None:
        ax = ctx.ax
        scene = Scene(ax, theme=ctx.theme)
        token = str(ctx.option("color") or "delayed")
        hue = scene.stage(token) if ink.ALIAS.get(token, token) in _stages() else None
        c_ink = hue.ink if hue else ink.paint(ax, token)
        tint = ctx.option("tint")
        c_tint = ink.paint(ax, tint) if tint else (hue.tint if hue else "#F3F3F3")
        chain = parse(ctx.plan.spec.statements)
        box = lengths_units(ctx.option("box"))
        arrange(chain, box, float(ctx.option("split") or SPLIT_H), float(ctx.option("pitch") or PITCH),
                float(ctx.option("gap") or GAP))
        draw_chain(ax, chain, c_ink, c_tint)
        for n in chain.nodes.values():
            scene.include((n.x - n.w / 2, n.y - n.h / 2), (n.x + n.w / 2, n.y + n.h / 2))
        unit = pt(ctx.option("unit"), "pt") if ctx.option("unit") else UNIT
        pad = pt(ctx.option("pad"), "pt") if ctx.option("pad") else 2.88
        size = lengths(str(ctx.option("canvas"))) if ctx.option("canvas") else None
        fixed = tuple(numbers(str(ctx.option("frame")).replace("..", ","))) if ctx.option("frame") else None
        natural(ctx, unit, pad, fixed if fixed and len(fixed) == 4 else None, size)


def lengths_units(raw: Any) -> tuple[float, float]:
    if not raw:
        return BOX
    v = numbers(str(raw).replace("x", ","))
    return (v[0], v[1]) if len(v) >= 2 else BOX


def _stages() -> set[str]:
    from ..style import tokens
    return set(tokens.STAGES)


KIND = ChainKind()

__all__ = ["KIND", "ChainKind", "Chain", "ChainNode", "Edge", "Emit", "parse", "arrange", "draw_chain",
           "nuclide_label", "lengths"]
