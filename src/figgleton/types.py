from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from typing import Literal

Medium = Literal["paper", "slides", "web", "poster", "png"]
Corner = Literal["upper left", "upper right", "lower left", "lower right"]
Level = Literal["error", "warning", "info"]

MEDIA = ("paper", "slides", "web", "poster", "png")
MEDIUM_ALIASES = {"site": "web"}
MEDIUM_WORDS = MEDIA + tuple(MEDIUM_ALIASES)
CORNERS = ("upper left", "upper right", "lower left", "lower right")


def canonical(medium: str) -> str:
    m = str(medium).strip()
    return MEDIUM_ALIASES.get(m, m)


def media_list(media) -> tuple[str, ...]:
    if media is None:
        return ()
    if isinstance(media, str):
        media = media.split(",")
    return tuple(dict.fromkeys(canonical(m) for m in media if str(m).strip()))


ASCII = {
    "\u2212": "-", "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "--", "\u2014": "---",
    "\u00d7": "x", "\u2192": "->", "\u2190": "<-", "\u2194": "<->", "\u21d2": "=>", "\u27f6": "->",
    "\u00b7": "*", "\u22c5": "*", "\u2022": "*", "\u2026": "...", "\u2018": "'", "\u2019": "'",
    "\u201c": '"', "\u201d": '"', "\u00ab": '"', "\u00bb": '"', "\u2032": "'", "\u2033": "''",
    "\u00b1": "$\\pm$", "\u2213": "$\\mp$", "\u2264": "<=", "\u2265": ">=", "\u2248": "~", "\u2243": "~",
    "\u223c": "~", "\u2260": "!=", "\u2261": "==", "\u00b0": "$^\\circ$", "\u00a0": " ", "\u2009": " ",
    "\u202f": " ", "\u2002": " ", "\u2003": " ", "\u200b": "", "\u221e": "$\\infty$",
    "\u00b5": "$\\mu$", "\u00b2": "^2", "\u00b3": "^3", "\u00b9": "^1", "\u221a": "$\\sqrt{}$",
    "\u2211": "$\\sum$", "\u220f": "$\\prod$", "\u222b": "$\\int$", "\u210f": "$\\hbar$",
    "\u2202": "$\\partial$", "\u2207": "$\\nabla$", "\u2208": "$\\in$", "\u221d": "$\\propto$",
    "\u2713": "ok", "\u2717": "x", "\u2714": "ok", "\u00c5": "$\\AA$", "\u2030": "$\\permil$",
}
GREEK_CAPS = {"GAMMA", "DELTA", "THETA", "LAMDA", "XI", "PI", "SIGMA", "UPSILON", "PHI", "PSI", "OMEGA"}
GREEK_LATIN = {"ALPHA": "A", "BETA": "B", "EPSILON": "E", "ZETA": "Z", "ETA": "H", "IOTA": "I", "KAPPA": "K",
               "MU": "M", "NU": "N", "OMICRON": "O", "RHO": "P", "TAU": "T", "CHI": "X"}


def ascii_char(c: str) -> str:
    if c in ASCII:
        return ASCII[c]
    name = unicodedata.name(c, "")
    if name.startswith("GREEK ") and " LETTER " in name and " WITH " not in name:
        small = " SMALL " in name
        word = name.rsplit(" ", 1)[-1]
        if word == "SIGMA" or name.endswith("FINAL SIGMA"):
            word = "SIGMA"
        if small:
            return "$\\" + ("lambda" if word == "LAMDA" else word.lower()) + "$"
        if word in GREEK_CAPS:
            return "$\\" + ("Lambda" if word == "LAMDA" else word.capitalize()) + "$"
        if word in GREEK_LATIN:
            return GREEK_LATIN[word]
    base = "".join(x for x in unicodedata.normalize("NFKD", c) if not unicodedata.combining(x))
    if base and base.isascii():
        return base
    return f"<U+{ord(c):04X}>"


def ascii_text(text):
    if text is None or not isinstance(text, str) or text.isascii():
        return text
    return "".join(c if c.isascii() else ascii_char(c) for c in text)


@dataclass(frozen=True)
class Span:
    file: str
    line: int
    col: int = 0
    end_line: int = 0
    end_col: int = 0

    def __str__(self) -> str:
        return f"{self.file}:{self.line}:{self.col + 1}"


@dataclass(frozen=True)
class Diagnostic:
    level: Level
    message: str
    span: Span | None = None
    hint: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "message", ascii_text(self.message))
        object.__setattr__(self, "hint", ascii_text(self.hint))

    def format(self) -> str:
        where = f"{self.span}: " if self.span else ""
        tail = f" ({self.hint})" if self.hint else ""
        return f"{where}{self.level}: {self.message}{tail}"

    def as_dict(self) -> dict:
        out = {"level": self.level, "message": self.message, "hint": self.hint}
        if self.span:
            out.update(file=self.span.file, line=self.span.line, col=self.span.col,
                       end_line=self.span.end_line, end_col=self.span.end_col)
        return out


class SpecError(Exception):
    def __init__(self, diagnostics: list[Diagnostic]) -> None:
        self.diagnostics = list(diagnostics)
        super().__init__("\n".join(d.format() for d in self.diagnostics))


def error(message: str, span: Span | None = None, hint: str | None = None) -> Diagnostic:
    return Diagnostic("error", message, span, hint)


def warning(message: str, span: Span | None = None, hint: str | None = None) -> Diagnostic:
    return Diagnostic("warning", message, span, hint)
