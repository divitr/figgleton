from __future__ import annotations

import re
from dataclasses import dataclass, replace

from .scope import Layered


@dataclass(frozen=True)
class Venue:
    name: str
    col: float
    wide: float
    font: str = "times"
    mathtext: str = "times"
    base: float = 10.0
    canvas: tuple[float, float] | None = None
    scale: float = 1.0
    medium: str = "paper"
    height: float | None = None


VENUES = Layered("venues", {
    "article": Venue("article", 6.2, 6.2),
    "memo": Venue("memo", 6.2, 6.2),
    "aps": Venue("aps", 3.375, 7.0),
    "prl": Venue("prl", 3.375, 7.0),
    "prc": Venue("prc", 3.375, 7.0),
    "pre": Venue("pre", 3.375, 7.0),
    "elsevier": Venue("elsevier", 3.46, 7.05),
    "jmlr": Venue("jmlr", 6.0, 6.0, font="cm", mathtext="cm"),
    "icml": Venue("icml", 3.25, 6.75, font="cm", mathtext="cm"),
    "neurips": Venue("neurips", 5.5, 5.5, font="cm", mathtext="cm"),
    "beamer": Venue("beamer", 6.4, 6.4, canvas=(6.4, 3.6), medium="slides"),
    "poster": Venue("poster", 10.0, 22.0, base=24.0, scale=2.4, medium="poster"),
    "web": Venue("web", 6.5, 6.5, font="charter", mathtext="stix", medium="web"),
    "png": Venue("png", 6.4, 6.4, medium="png"),
})

ALIASES = {"site": "web"}

UNITS = {"in": 1.0, "cm": 1 / 2.54, "mm": 1 / 25.4, "pt": 1 / 72.27, "bp": 1 / 72.0}
PAPERS = {"letter": 8.5, "a4": 8.27, "a4paper": 8.27, "letterpaper": 8.5}


def length(s: str) -> float:
    m = re.fullmatch(r"\s*([0-9.]+)\s*(in|cm|mm|pt|bp)?\s*", s)
    if not m:
        raise ValueError(f"bad length {s!r}")
    v = float(m.group(1))
    return v * UNITS[m.group(2) or "in"]


def parse(spec: str) -> tuple[str, dict[str, str]]:
    m = re.fullmatch(r"\s*([A-Za-z_]+)\s*(?:\((.*)\))?\s*", spec or "article")
    if not m:
        raise ValueError(f"bad venue {spec!r}")
    args = {}
    for part in (m.group(2) or "").split(","):
        if "=" in part:
            k, val = part.split("=", 1)
            args[k.strip()] = val.strip()
    return m.group(1).lower(), args


def venue(spec: str) -> Venue:
    name, args = parse(spec)
    name = ALIASES.get(name, name)
    if name not in VENUES:
        raise ValueError(f"unknown venue {name!r}")
    v = VENUES[name]
    paper = args.get("paper", "8.5in")
    paper = PAPERS[paper.lower()] if paper.lower() in PAPERS else length(paper)
    if "margin" in args:
        w = paper - 2 * length(args["margin"])
        v = replace(v, col=w, wide=w)
    if "textwidth" in args:
        w = length(args["textwidth"])
        v = replace(v, col=w, wide=w)
    if "columnwidth" in args:
        v = replace(v, col=length(args["columnwidth"]))
    if "width" in args:
        w = length(args["width"])
        v = replace(v, col=w, wide=w, canvas=(w, v.canvas[1]) if v.canvas else None)
    if "height" in args:
        h = length(args["height"])
        v = replace(v, height=h, canvas=(v.canvas[0], h) if v.canvas else None)
    if "font" in args:
        v = replace(v, font=args["font"], mathtext=args.get("math", v.mathtext))
    elif "math" in args:
        v = replace(v, mathtext=args["math"])
    if "scale" in args:
        v = replace(v, scale=float(args["scale"]), base=10.0 * float(args["scale"]))
    return v


def names() -> list[str]:
    return list(VENUES)
