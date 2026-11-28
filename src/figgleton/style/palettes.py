from __future__ import annotations

OKABE_2026 = {
    "name": "okabe",
    "character": "the house default: Okabe-Ito blue for this work, orange for the prior, and neutral grays",
    "colors": {"ink": "#000000", "muted": "#555555", "faint": "#888888", "second": "#666666", "grid": "#d9d9d9",
               "paper": "#ffffff", "ours": "#0072B2", "prior": "#E69F00", "reference": "#7f7f7f",
               "measured": "#000000", "accent": "#009E73", "accent1": "#009E73", "accent2": "#CC79A7",
               "accent3": "#56B4E9", "accent4": "#D55E00", "band": "#7f7f7f", "excluded": "#888888",
               "theory": "#2c3e50", "refline": "#000000"},
    "web": {"paper": "#fafafa", "ink": "#2b2b2e", "muted": "#5a5a5f", "measured": "#1d1d20", "refline": "#2b2b2e"},
    "dark": {"ink": "#ceced2", "muted": "#9a9aa0", "faint": "#6e6e74", "second": "#a4a4aa", "grid": "#2c2c2f",
             "paper": "#151516", "ours": "#56A8E0", "prior": "#F0B13C", "reference": "#9a9aa0", "measured": "#ececec",
             "accent": "#2FC497", "theory": "#c9d3dc", "band": "#9a9aa0", "excluded": "#6e6e74", "refline": "#ceced2",
             "accent1": "#2FC497", "accent2": "#E297C0", "accent3": "#8FD0F5", "accent4": "#F07A2E"},
    "seq": {
        "categorical": ("#0072B2", "#E69F00", "#009E73", "#CC79A7", "#56B4E9", "#D55E00", "#F0E442", "#000000"),
        "ranked": ("#009E73", "#CC79A7", "#56B4E9", "#D55E00", "#F0E442", "#000000"),
        "dark_categorical": ("#56A8E0", "#F0B13C", "#2FC497", "#E297C0", "#8FD0F5", "#F07A2E", "#F0E442", "#ececec"),
        "dark_ranked": ("#2FC497", "#E297C0", "#8FD0F5", "#F07A2E", "#F0E442", "#ececec"),
        "ramp": ((80.0, 28.0, 235.0), (46.0, 41.5, 266.2), (18.0, 40.0, 300.0)),
        "ramp_dark": ((88.0, 24.0, 235.0), (66.0, 40.0, 258.0), (42.0, 44.0, 292.0)),
        "sequential": ((97.0, 5.0, 230.0), (80.0, 28.0, 235.0), (46.0, 41.5, 266.2), (18.0, 40.0, 300.0)),
        "sequential_dark": ((14.0, 6.0, 270.0), (42.0, 44.0, 292.0), (66.0, 40.0, 258.0), (90.0, 20.0, 235.0)),
        "diverging": ((30.0, 40.0, 275.0), (46.0, 41.5, 266.2), (96.0, 2.0, 80.0), (54.2, 76.7, 55.6),
                      (36.0, 58.0, 45.0)),
        "diverging_dark": ((72.0, 34.0, 250.0), (55.0, 42.0, 262.0), (20.0, 3.0, 280.0), (60.0, 72.0, 55.0),
                           (76.0, 50.0, 60.0)),
    },
}


def candidate(name: str, character: str, light: dict, dark: dict, ranked: tuple, dark_ranked: tuple,
              seq: dict, web: dict, modes: tuple) -> dict:
    colors = {**light, "accent": ranked[0], "accent1": ranked[0], "accent2": ranked[1], "accent3": ranked[2],
              "accent4": ranked[3], "band": light["reference"], "faint": light["excluded"]}
    night = {**dark, "accent": dark_ranked[0], "accent1": dark_ranked[0], "accent2": dark_ranked[1],
             "accent3": dark_ranked[2], "accent4": dark_ranked[3], "band": dark["reference"],
             "faint": dark["excluded"]}
    tones = dict(zip(("S1", "S2", "SL"), modes))
    return {"name": name, "character": character, "colors": colors, "web": web, "dark": night,
            "modes": tones, "mode_edges": tones,
            "seq": {"categorical": (light["ours"], light["prior"], *ranked), "ranked": tuple(ranked),
                    "dark_categorical": (dark["ours"], dark["prior"], *dark_ranked), "dark_ranked": tuple(dark_ranked),
                    **seq}}


RUBRIC = candidate(
    "rubric", "red ink in the margin: madder-brick for this work over slate blue-gray, earth accents, and warm grays",
    {"ours": "#A33A2A", "prior": "#7D97AD", "reference": "#8A847E", "measured": "#1F1C1B", "theory": "#3B4550",
     "excluded": "#9C958F", "second": "#6B645E"},
    {"ours": "#F4A08A", "prior": "#7891A6", "reference": "#9A948E", "measured": "#ECE9E6", "theory": "#BAC4CE",
     "excluded": "#706B66", "second": "#A9A39D"},
    ("#005D54", "#A4804A", "#39456C", "#C6A2A7", "#A9B075", "#462F2A"),
    ("#4C867B", "#FFC880", "#A3A0D7", "#CAA8B1", "#8F884F", "#8E6A5D"),
    {"ramp": ((88.0, 16.0, 78.0), (54.0, 46.0, 38.0), (24.0, 30.0, 28.0)),
     "ramp_dark": ((90.0, 16.0, 78.0), (70.0, 40.0, 40.0), (48.0, 42.0, 32.0)),
     "sequential": ((97.0, 3.0, 80.0), (84.0, 18.0, 75.0), (54.0, 46.0, 38.0), (24.0, 30.0, 28.0)),
     "sequential_dark": ((14.0, 4.0, 40.0), (40.0, 34.0, 32.0), (66.0, 40.0, 40.0), (90.0, 16.0, 78.0)),
     "diverging": ((32.0, 26.0, 245.0), (58.0, 20.0, 245.0), (96.0, 0.0, 245.0), (96.0, 0.0, 40.0), (56.0, 44.0, 38.0),
                   (34.0, 46.0, 32.0)),
     "diverging_dark": ((70.0, 20.0, 245.0), (52.0, 22.0, 245.0), (20.0, 0.0, 245.0), (20.0, 0.0, 38.0), (58.0, 44.0, 38.0),
                        (76.0, 34.0, 40.0))},
    {"measured": "#1F1C1B"},
    ("#8A3524", "#C4644A", "#E2B08F"),
)

SLOE = candidate(
    "sloe", "blackthorn hedge: damson violet for this work over moss and sage, cool hedgerow accents, and cool grays",
    {"ours": "#6A4291", "prior": "#7FA068", "reference": "#868A92", "measured": "#1A1C21", "theory": "#2B4A55",
     "excluded": "#999DA4", "second": "#62666E"},
    {"ours": "#C8A1EA", "prior": "#668A50", "reference": "#989CA4", "measured": "#E9EBEF", "theory": "#B1CAD2",
     "excluded": "#6C7078", "second": "#A3A7AF"},
    ("#1E6772", "#946F9D", "#2B8DCA", "#85AAC8", "#30482E", "#8E3651"),
    ("#458785", "#AA86A4", "#5B96C4", "#9BB5BD", "#77A58D", "#A15E73"),
    {"ramp": ((88.0, 12.0, 316.0), (50.0, 42.0, 312.0), (20.0, 34.0, 306.0)),
     "ramp_dark": ((90.0, 12.0, 316.0), (70.0, 36.0, 312.0), (46.0, 42.0, 308.0)),
     "sequential": ((97.0, 3.0, 316.0), (86.0, 12.0, 316.0), (50.0, 42.0, 312.0), (20.0, 34.0, 306.0)),
     "sequential_dark": ((14.0, 4.0, 306.0), (40.0, 38.0, 308.0), (66.0, 36.0, 312.0), (90.0, 12.0, 316.0)),
     "diverging": ((36.0, 32.0, 130.0), (62.0, 34.0, 128.0), (96.0, 0.0, 128.0), (96.0, 0.0, 312.0), (56.0, 38.0, 312.0),
                   (26.0, 44.0, 308.0)),
     "diverging_dark": ((74.0, 36.0, 128.0), (54.0, 32.0, 130.0), (20.0, 0.0, 130.0), (20.0, 0.0, 312.0), (52.0, 38.0, 312.0),
                        (76.0, 30.0, 314.0))},
    {"measured": "#1A1C21"},
    ("#452E63", "#815EA1", "#C5AED3"),
)

GALL = candidate(
    "gall", "iron-gall ink, fresh and aged: blue-black indigo for this work, the sepia it fades to for the prior",
    {"ours": "#2E3A87", "prior": "#B08455", "reference": "#898A8E", "measured": "#1A1C24", "theory": "#3D4452",
     "excluded": "#999A9E", "second": "#66676C"},
    {"ours": "#B0B7FA", "prior": "#AC8456", "reference": "#9A9BA0", "measured": "#EBECF0", "theory": "#C2C8D4",
     "excluded": "#6D6E73", "second": "#A5A6AB"},
    ("#964544", "#007475", "#7F7230", "#AD93AE", "#4687B3", "#7C9E7F"),
    ("#E28883", "#339A8F", "#CCBC75", "#D3B8DC", "#749FC8", "#94BDA0"),
    {"ramp": ((84.0, 18.0, 270.0), (50.0, 40.0, 285.0), (20.0, 42.0, 292.0)),
     "ramp_dark": ((90.0, 14.0, 270.0), (70.0, 38.0, 285.0), (48.0, 44.0, 292.0)),
     "sequential": ((97.0, 3.0, 270.0), (84.0, 18.0, 270.0), (50.0, 40.0, 285.0), (20.0, 42.0, 292.0)),
     "sequential_dark": ((14.0, 4.0, 290.0), (40.0, 40.0, 292.0), (66.0, 38.0, 285.0), (90.0, 14.0, 270.0)),
     "diverging": ((28.0, 46.0, 290.0), (52.0, 36.0, 285.0), (96.0, 0.0, 285.0), (96.0, 0.0, 72.0), (62.0, 34.0, 72.0),
                   (38.0, 34.0, 62.0)),
     "diverging_dark": ((74.0, 34.0, 285.0), (54.0, 40.0, 288.0), (20.0, 0.0, 288.0), (20.0, 0.0, 70.0), (58.0, 34.0, 70.0),
                        (78.0, 28.0, 75.0))},
    {"measured": "#1A1C24"},
    ("#2E4384", "#5C75B9", "#9BB3E0"),
)

DEFAULT = "okabe"
PALETTES = {"okabe": OKABE_2026, "rubric": RUBRIC, "sloe": SLOE, "gall": GALL}
LAYERS = ("colors", "web", "dark", "seq", "modes", "mode_edges")


def names() -> tuple[str, ...]:
    return tuple(PALETTES)


def unknown(name: str) -> str:
    from ..spec.diagnostics import suggest
    hint = suggest(name, PALETTES)
    return f"unknown palette {name!r}; " + (hint + " " if hint else "") + "known: " + ", ".join(PALETTES)


def get(name: str) -> dict:
    key = str(name).strip().strip('"').strip("'").lower()
    if key not in PALETTES:
        raise ValueError(unknown(str(name)))
    return PALETTES[key]


def layers(name: str) -> dict:
    spec = get(name)
    return {k: spec[k] for k in LAYERS if k in spec}


CANDIDATES = {"rubric": RUBRIC, "sloe": SLOE, "gall": GALL}

__all__ = ["OKABE_2026", "RUBRIC", "SLOE", "GALL", "PALETTES", "DEFAULT", "LAYERS", "CANDIDATES", "candidate", "names",
           "get", "layers", "unknown"]
