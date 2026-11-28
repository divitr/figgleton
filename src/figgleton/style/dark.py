from __future__ import annotations

from . import palette, tokens
from .scope import Layered, Picked, defined

PAPER = "#151516"

DARK = Layered("dark", {
    "ink": "#ceced2", "muted": "#9a9aa0", "faint": "#6e6e74", "second": "#a4a4aa", "grid": "#2c2c2f",
    "paper": PAPER, "ours": "#56A8E0", "prior": "#F0B13C", "reference": "#9a9aa0", "measured": "#ececec",
    "accent": "#2FC497", "theory": "#c9d3dc", "band": "#9a9aa0", "excluded": "#6e6e74", "refline": "#ceced2",
    "accent1": "#2FC497", "accent2": "#E297C0", "accent3": "#8FD0F5", "accent4": "#F07A2E",
})

CATEGORICAL = Picked(palette.SEQ, "dark_categorical")
RANKED = Picked(palette.SEQ, "dark_ranked")


class Paired:
    def get(self, key: str, default=None):
        return {str(a).upper(): b for a, b in zip(tokens.CATEGORICAL, CATEGORICAL)}.get(str(key).upper(), default)

    def __contains__(self, key: object) -> bool:
        return self.get(str(key)) is not None

    def __getitem__(self, key: str) -> str:
        got = self.get(key)
        if got is None:
            raise KeyError(key)
        return got


LIGHT_TO_DARK = Paired()


def stage(name: str) -> tuple[str, str]:
    stroke, _ = tokens.STAGES[name]
    return palette.mix(stroke, "#ffffff", 0.55), palette.mix(stroke, PAPER, 0.78)


def mode(name: str) -> str:
    return palette.mix(tokens.MODES[name], "#ffffff", 0.25)


def color(token: str) -> str:
    if defined("colors", token):
        return palette.mix(tokens.COLORS[token], "#ffffff", 0.25)
    if token in DARK:
        return DARK[token]
    if token in tokens.STAGES:
        return stage(token)[0]
    if token.upper() in LIGHT_TO_DARK:
        return LIGHT_TO_DARK[token.upper()]
    if token in tokens.COLORS:
        return tokens.COLORS[token]
    return token
