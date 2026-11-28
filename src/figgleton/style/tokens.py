from __future__ import annotations

from . import palette
from .scope import Layered, Picked

INK = "#000000"
MUTED = "#555555"
FAINT = "#888888"
SECOND = "#666666"
GRID = "#d9d9d9"
PAPER = "#ffffff"

OURS = "#0072B2"
PRIOR = "#E69F00"
REFERENCE = "#7f7f7f"
MEASURED = "#000000"
ACCENT = "#009E73"

CATEGORICAL = Picked(palette.SEQ, "categorical")
RANKED = Picked(palette.SEQ, "ranked")
RAMP = palette.ramp(7)
DIVERGING = "diverging"
SEQUENTIAL = "sequential"

STAGES = Layered("stages", {
    "formation": ("#33307A", "#E9E8F4"),
    "scission": ("#8E2F52", "#F5E6EC"),
    "deexcitation": ("#1D6F63", "#E2F1EE"),
    "delayed": ("#7A6418", "#F6EFD9"),
})

MODES = Layered("modes", {"S1": "#882B4E", "S2": "#CA5675", "SL": "#EC99A3"})
MODE_EDGES = Layered("mode_edges", {"S1": "#882B4E", "S2": "#CA5675", "SL": "#D9707F"})

COLORS = Layered("colors", {
    "ink": INK, "muted": MUTED, "faint": FAINT, "second": SECOND, "grid": GRID, "paper": PAPER,
    "ours": OURS, "prior": PRIOR, "reference": REFERENCE, "measured": MEASURED, "accent": ACCENT,
    "accent1": palette.RANKED[0], "accent2": palette.RANKED[1], "accent3": palette.RANKED[2],
    "accent4": palette.RANKED[3],
    "band": REFERENCE, "excluded": FAINT, "theory": "#2c3e50", "refline": INK,
})

SITE = Layered("web", {"paper": "#fafafa", "ink": "#2b2b2e", "muted": "#5a5a5f", "measured": "#1d1d20", "refline": "#2b2b2e"})

ROLES = Layered("roles", {
    "ours": {"color": "ours", "ls": "-", "marker": "^", "z": 4.0},
    "prior": {"color": "prior", "ls": "--", "marker": "s", "z": 3.0},
    "reference": {"color": "reference", "ls": ":", "marker": "D", "mfc": "none", "z": 2.5},
    "measured": {"color": "measured", "ls": "none", "marker": "o", "z": 5.0},
    "second": {"color": "second", "ls": "none", "marker": "s", "mfc": "none", "z": 4.0},
    "theory": {"color": "theory", "ls": "-", "marker": None, "z": 3.0},
    "other": {"color": "accent", "ls": "-.", "marker": "o", "z": 3.0},
    "excluded": {"color": "excluded", "ls": "none", "marker": "o", "mfc": "none", "z": 2.0},
})

SIZES = Layered("sizes", {
    "label": 10.5, "tick": 9.5, "legend": 8.5, "key": 7.5, "header": 8.5, "letter": 10.0,
    "note": 6.8, "offscale": 8.0, "small": 6.5, "title": 12.0, "cell": 6.5, "axis": 8.5,
})

MEDIUM_SIZES = {"slides": {"offscale": 7.5}}

WEIGHTS = Layered("weights", {"line": 1.6, "axis": 0.8, "tick": 0.8, "minor": 0.5, "rule": 0.8, "reference": 0.9, "errorbar": 0.9,
                             "cap": 2.5})

TICKS = {"major": 4.0, "minor": 2.0}

MARKS = Layered("marks", {"point": 6.5, "measured": 3.0, "small": 3.6, "edge": 0.5, "linepoint": 5.5})

REFLINE = {"color": "refline", "ls": "--", "lw": 0.9, "alpha": 0.55, "z": 1.0}
IDENTITY = {"color": "refline", "ls": "--", "lw": 0.9, "alpha": 0.55, "z": 1.0}
SPAN = {"color": "band", "alpha": 0.15, "z": 0.0}
BAND_ALPHA = 0.15
GHOST_ALPHA = 0.18
EMPHASIS_ALPHA = 0.45
OFFSCALE_EDGE = 0.03
REFBAR_PAD = 0.035
HEADER = {"line": 5.0, "step": 3.5, "text": 3.0, "rule": 0.8}
KEY = {"frameon": False, "handletextpad": 0.1, "borderpad": 0.0, "borderaxespad": 0.5, "labelspacing": 0.3,
       "handlelength": 1.3}
HEADLINE = {"frameon": False, "borderpad": 0.0, "borderaxespad": 0.0, "handletextpad": 0.4, "columnspacing": 1.6,
            "handlelength": 1.8}

FORMS = {
    "line": {
        "paper": {"lw": 1.6, "alpha": 0.9},
        "slides": {"lw": 2.0, "alpha": 0.9},
    },
    "linepoint": {
        "paper": {"lw": 1.6, "ms": 5.5, "alpha": 0.9, "mew": 0.5},
        "slides": {"lw": 2.0, "ms": 7.0, "alpha": 0.9, "mew": 0.5},
    },
    "point": {
        "paper": {"ms": 6.5, "alpha": 0.85, "mec": "paper", "mew": 0.5},
        "slides": {"ms": 7.0, "alpha": 0.85, "mec": "paper", "mew": 0.5},
    },
    "errorbar": {
        "paper": {"ms": 3.0, "elw": 0.9, "capsize": 2.0, "alpha": 1.0, "mew": 0.0},
        "slides": {"ms": 3.9, "elw": 1.0, "capsize": 2.5, "alpha": 1.0, "mew": 0.0},
    },
    "refbar": {
        "paper": {"ms": 3.0, "elw": 1.0, "capsize": 2.5, "alpha": 1.0, "mew": 0.0, "arrow": 4.5},
        "slides": {"ms": 3.9, "elw": 1.0, "capsize": 2.5, "alpha": 1.0, "mew": 0.0, "arrow": 5.5},
    },
    "whisker": {
        "paper": {"ms": 6.5, "elw": 1.0, "capsize": 0.0, "alpha": 0.85, "mec": "paper", "mew": 0.5},
        "slides": {"ms": 7.0, "elw": 1.2, "capsize": 0.0, "alpha": 0.85, "mec": "paper", "mew": 0.5},
    },
    "dense": {
        "paper": {"ms": 2.6, "elw": 0.7, "capsize": 0.0, "alpha": 1.0, "mew": 0.0},
        "slides": {"ms": 3.4, "elw": 0.9, "capsize": 0.0, "alpha": 1.0, "mew": 0.0},
    },
    "band": {
        "paper": {"lw": 1.6, "alpha": 0.9, "band": 0.15},
        "slides": {"lw": 2.0, "alpha": 0.9, "band": 0.15},
    },
    "bar": {
        "paper": {"lw": 0.0, "alpha": 0.9},
        "slides": {"lw": 0.0, "alpha": 0.9},
    },
}

ROLE_FORMS = {
    ("reference", "line"): {"paper": {"lw": 1.4, "alpha": 1.0}, "slides": {"lw": 1.8, "alpha": 1.0}},
    ("reference", "point"): {"paper": {"ms": 4.0, "mew": 0.9, "alpha": 1.0}, "slides": {"ms": 5.2, "mew": 1.1, "alpha": 1.0}},
    ("reference", "linepoint"): {"paper": {"lw": 1.4, "ms": 4.0, "mew": 0.9}, "slides": {"lw": 1.8, "ms": 5.2, "mew": 1.1}},
    ("measured", "point"): {"paper": {"ms": 3.6, "alpha": 1.0, "mew": 0.0}, "slides": {"ms": 4.7, "alpha": 1.0, "mew": 0.0}},
    ("measured", "line"): {"paper": {"lw": 1.2, "alpha": 1.0}, "slides": {"lw": 1.6, "alpha": 1.0}},
    ("second", "errorbar"): {"paper": {"ms": 3.2, "mew": 0.9}, "slides": {"ms": 4.2, "mew": 1.0}},
    ("second", "point"): {"paper": {"ms": 3.2, "mew": 0.9, "alpha": 1.0}, "slides": {"ms": 4.2, "mew": 1.0, "alpha": 1.0}},
    ("excluded", "point"): {"paper": {"ms": 3.2, "mew": 0.8, "alpha": 1.0}, "slides": {"ms": 4.2, "mew": 1.0, "alpha": 1.0}},
    ("excluded", "errorbar"): {"paper": {"ms": 3.2, "mew": 0.8}, "slides": {"ms": 4.2, "mew": 1.0}},
}


SLIDES_2026_1 = {**SIZES.base, **MEDIUM_SIZES["slides"]}

COMPACT_SIZES = {"label": 8.0, "tick": 7.0, "legend": 6.5, "key": 7.5, "header": 7.0, "letter": 8.0, "note": 7.0,
                 "offscale": 6.5, "small": 6.0, "title": 9.0, "cell": 6.0, "axis": 7.0}

HOUSE_2026_1 = {
    "legacy": True,
    "sizes": {"paper": SIZES.base, "slides": SLIDES_2026_1},
    "weights": {"paper": WEIGHTS.base, "slides": WEIGHTS.base},
    "marks": {"paper": MARKS.base, "slides": MARKS.base},
    "ticks": {"paper": TICKS, "slides": TICKS},
    "forms": FORMS,
    "role_forms": ROLE_FORMS,
    "errpoint": {"paper": 5.0, "slides": 6.5},
    "refline": {"paper": 0.9, "slides": 0.9},
    "scale": {"paper": 1.0, "slides": 1.3},
    "compact": {"sizes": COMPACT_SIZES, "stretch": 0.75, "scale": 1.0},
}


def tiers(paper: dict, slides: dict) -> dict:
    return {"paper": paper, "slides": slides}


HOUSE_2026_2 = {
    "sizes": tiers(
        {"label": 10.5, "tick": 9.5, "legend": 8.5, "key": 7.5, "header": 8.5, "letter": 10.0, "note": 7.0,
         "offscale": 8.0, "small": 6.5, "title": 12.0, "cell": 6.5, "axis": 8.5},
        {"label": 14.0, "tick": 12.5, "legend": 11.5, "key": 10.0, "header": 11.5, "letter": 13.0, "note": 9.5,
         "offscale": 10.0, "small": 9.0, "title": 16.0, "cell": 9.0, "axis": 11.5}),
    "weights": tiers(
        {"line": 1.6, "axis": 0.8, "tick": 0.8, "minor": 0.5, "rule": 0.8, "reference": 1.0, "errorbar": 1.0,
         "cap": 2.5},
        {"line": 2.6, "axis": 1.0, "tick": 1.0, "minor": 0.65, "rule": 1.0, "reference": 1.3, "errorbar": 1.4,
         "cap": 3.4}),
    "marks": tiers(
        {"point": 6.5, "measured": 4.5, "small": 4.5, "edge": 0.5, "linepoint": 6.0},
        {"point": 9.0, "measured": 6.5, "small": 6.0, "edge": 0.6, "linepoint": 8.5}),
    "ticks": tiers({"major": 4.0, "minor": 2.0}, {"major": 5.0, "minor": 2.5}),
    "forms": {
        "line": tiers({"lw": 1.6, "alpha": 0.9}, {"lw": 2.6, "alpha": 0.9}),
        "linepoint": tiers({"lw": 1.6, "ms": 6.0, "alpha": 0.9, "mew": 0.5},
                           {"lw": 2.6, "ms": 8.5, "alpha": 0.9, "mew": 0.6}),
        "point": tiers({"ms": 6.5, "alpha": 0.85, "mec": "paper", "mew": 0.5},
                       {"ms": 9.0, "alpha": 0.85, "mec": "paper", "mew": 0.6}),
        "errorbar": tiers({"ms": 4.5, "elw": 1.0, "capsize": 2.5, "alpha": 1.0, "mew": 0.0},
                          {"ms": 6.5, "elw": 1.4, "capsize": 3.4, "alpha": 1.0, "mew": 0.0}),
        "refbar": tiers({"ms": 4.5, "elw": 1.0, "capsize": 2.5, "alpha": 1.0, "mew": 0.0, "arrow": 5.0},
                        {"ms": 6.5, "elw": 1.4, "capsize": 3.4, "alpha": 1.0, "mew": 0.0, "arrow": 7.0}),
        "whisker": tiers({"ms": 6.5, "elw": 1.0, "capsize": 0.0, "alpha": 0.85, "mec": "paper", "mew": 0.5},
                         {"ms": 9.0, "elw": 1.6, "capsize": 0.0, "alpha": 0.85, "mec": "paper", "mew": 0.6}),
        "dense": tiers({"ms": 3.6, "elw": 0.9, "capsize": 0.0, "alpha": 1.0, "mew": 0.0},
                       {"ms": 5.0, "elw": 1.2, "capsize": 0.0, "alpha": 1.0, "mew": 0.0}),
        "band": tiers({"lw": 1.6, "alpha": 0.9, "band": 0.15}, {"lw": 2.6, "alpha": 0.9, "band": 0.15}),
        "bar": tiers({"lw": 0.0, "alpha": 0.9}, {"lw": 0.0, "alpha": 0.9}),
    },
    "role_forms": {
        ("reference", "line"): tiers({"lw": 1.4, "alpha": 1.0}, {"lw": 2.3, "alpha": 1.0}),
        ("reference", "point"): tiers({"ms": 4.5, "mew": 0.9, "alpha": 1.0}, {"ms": 6.5, "mew": 1.4, "alpha": 1.0}),
        ("reference", "linepoint"): tiers({"lw": 1.4, "ms": 4.5, "mew": 0.9}, {"lw": 2.3, "ms": 6.5, "mew": 1.4}),
        ("measured", "point"): tiers({"ms": 4.5, "alpha": 1.0, "mew": 0.0}, {"ms": 6.5, "alpha": 1.0, "mew": 0.0}),
        ("measured", "line"): tiers({"lw": 1.2, "alpha": 1.0}, {"lw": 2.1, "alpha": 1.0}),
        ("second", "errorbar"): tiers({"ms": 4.5, "mew": 0.9}, {"ms": 6.5, "mew": 1.3}),
        ("second", "point"): tiers({"ms": 4.5, "mew": 0.9, "alpha": 1.0}, {"ms": 6.5, "mew": 1.3, "alpha": 1.0}),
        ("excluded", "point"): tiers({"ms": 4.5, "mew": 1.0, "alpha": 1.0}, {"ms": 6.5, "mew": 1.3, "alpha": 1.0}),
        ("excluded", "errorbar"): tiers({"ms": 4.5, "mew": 1.0}, {"ms": 6.5, "mew": 1.3}),
    },
    "errpoint": {"paper": 6.5, "slides": 9.0},
    "refline": {"paper": 1.0, "slides": 1.3},
    "scale": {"paper": 1.0, "slides": 1.4},
    "compact": {"sizes": {"label": 9.0, "tick": 8.0, "legend": 8.0, "key": 7.5, "header": 8.0, "letter": 9.0,
                          "note": 7.5, "offscale": 7.5, "small": 7.0, "title": 10.0, "cell": 6.5, "axis": 8.0},
                "stretch": 0.9, "scale": 0.9},
}

FIXES_2026_3 = frozenset({
    "neutral-maps",
    "line-cycle",
    "legible-text",
    "heatmap",
    "compact-by-width",
    "flush-labels",
    "emphasis-gray",
    "legend-ink",
    "shared-labels",
})

HOUSE_2026_3 = {**HOUSE_2026_2, "fixes": FIXES_2026_3}

HOUSE = {"2026.1": HOUSE_2026_1, "2026.2": HOUSE_2026_2, "2026.3": HOUSE_2026_3}
