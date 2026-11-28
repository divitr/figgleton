from __future__ import annotations

import itertools
import math

import numpy as np

from . import palette

MACHADO = {
    "protan": np.array([[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216],
                        [-0.003882, -0.048116, 1.051998]]),
    "deutan": np.array([[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413],
                        [-0.011820, 0.042940, 0.968881]]),
    "tritan": np.array([[1.255528, -0.076749, -0.178779], [-0.078411, 0.930809, 0.147602],
                        [0.004733, 0.691367, 0.303900]]),
}
KINDS = ("normal", "deutan", "protan", "tritan", "gray")


def simulate(color: str, kind: str) -> str:
    if kind == "normal":
        return palette.hex_of(palette.rgb_of(color))
    lin = palette._lin(palette.rgb_of(color))
    if kind == "gray":
        y = float(0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2])
        return palette.hex_of(palette._gamma(np.array([y, y, y])))
    return palette.hex_of(palette._gamma(MACHADO[kind] @ lin))


def de2000(c1: str, c2: str) -> float:
    L1, a1, b1 = palette.lab(c1)
    L2, a2, b2 = palette.lab(c2)
    C1, C2 = math.hypot(a1, b1), math.hypot(a2, b2)
    Cm = (C1 + C2) / 2
    G = 0.5 * (1 - math.sqrt(Cm ** 7 / (Cm ** 7 + 25 ** 7)))
    a1p, a2p = (1 + G) * a1, (1 + G) * a2
    C1p, C2p = math.hypot(a1p, b1), math.hypot(a2p, b2)
    h1p = math.degrees(math.atan2(b1, a1p)) % 360
    h2p = math.degrees(math.atan2(b2, a2p)) % 360
    dLp, dCp = L2 - L1, C2p - C1p
    dh = h2p - h1p
    if C1p * C2p == 0:
        dh = 0.0
    elif dh > 180:
        dh -= 360
    elif dh < -180:
        dh += 360
    dHp = 2 * math.sqrt(C1p * C2p) * math.sin(math.radians(dh / 2))
    Lm, Cmp = (L1 + L2) / 2, (C1p + C2p) / 2
    if C1p * C2p == 0:
        hm = h1p + h2p
    elif abs(h1p - h2p) <= 180:
        hm = (h1p + h2p) / 2
    else:
        hm = (h1p + h2p + 360) / 2 if h1p + h2p < 360 else (h1p + h2p - 360) / 2
    T = (1 - 0.17 * math.cos(math.radians(hm - 30)) + 0.24 * math.cos(math.radians(2 * hm))
         + 0.32 * math.cos(math.radians(3 * hm + 6)) - 0.20 * math.cos(math.radians(4 * hm - 63)))
    dtheta = 30 * math.exp(-(((hm - 275) / 25) ** 2))
    Rc = 2 * math.sqrt(Cmp ** 7 / (Cmp ** 7 + 25 ** 7))
    Sl = 1 + 0.015 * (Lm - 50) ** 2 / math.sqrt(20 + (Lm - 50) ** 2)
    Sc = 1 + 0.045 * Cmp
    Sh = 1 + 0.015 * Cmp * T
    Rt = -math.sin(math.radians(2 * dtheta)) * Rc
    return math.sqrt((dLp / Sl) ** 2 + (dCp / Sc) ** 2 + (dHp / Sh) ** 2 + Rt * (dCp / Sc) * (dHp / Sh))


def distance(c1: str, c2: str, kind: str = "normal") -> float:
    return de2000(simulate(c1, kind), simulate(c2, kind))


def worst(colors, kind: str = "normal") -> tuple[float, str, str]:
    best = (math.inf, "", "")
    for a, b in itertools.combinations(colors, 2):
        d = distance(a, b, kind)
        if d < best[0]:
            best = (d, a, b)
    return best


def report(colors, kinds=KINDS) -> dict[str, float]:
    return {k: round(worst(colors, k)[0], 1) for k in kinds}


def gray_gap(c1: str, c2: str) -> float:
    return abs(palette.lightness(c1) - palette.lightness(c2))


def set_distance(a, b) -> float:
    def one(x, y):
        return sum(min(de2000(c, d) for d in y) for c in x) / len(x)
    return (one(a, b) + one(b, a)) / 2


def separation(a: dict, b: dict) -> dict[str, float]:
    from . import palette as P
    out = {}
    for tag, key, cats, ramp in (("light", "colors", "categorical", "ramp"), ("dark", "dark", "dark_categorical", "ramp_dark")):
        out[tag + " ours"] = de2000(a[key]["ours"], b[key]["ours"])
        out[tag + " prior"] = de2000(a[key]["prior"], b[key]["prior"])
        out[tag + " categorical"] = set_distance(a["seq"][cats], b["seq"][cats])
        out[tag + " ramp"] = set_distance(P.ramp_of(a["seq"][ramp], 5), P.ramp_of(b["seq"][ramp], 5))
    return out


__all__ = ["set_distance", "separation", "simulate", "de2000", "distance", "worst", "report", "gray_gap", "KINDS", "MACHADO"]
