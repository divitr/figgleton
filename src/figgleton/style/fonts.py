from __future__ import annotations

from functools import lru_cache

FAMILIES = {
    "times": ["Times New Roman", "STIXGeneral", "DejaVu Serif"],
    "cm": ["cmr10", "CMU Serif", "DejaVu Serif"],
    "charter": ["Charter", "STIXGeneral", "DejaVu Serif"],
    "stix": ["STIXGeneral", "DejaVu Serif"],
}

VARIANTS = (("normal", "normal"), ("italic", "normal"), ("normal", "bold"))


def _find(family: str, style: str, weight: str):
    from matplotlib import font_manager as fm
    try:
        return fm.findfont(fm.FontProperties(family=family, style=style, weight=weight), fallback_to_default=False)
    except Exception:
        return None


def _face(path) -> tuple[str, int]:
    return str(getattr(path, "path", path)), int(getattr(path, "face_index", 0) or 0)


@lru_cache(maxsize=None)
def available(family: str, styled: bool = True) -> bool:
    from matplotlib import font_manager as fm
    found = [_find(family, s, w) for s, w in (VARIANTS if styled else VARIANTS[:1])]
    if any(p is None for p in found):
        return False
    try:
        names = {fm.get_font(p).family_name for p in found}
    except Exception:
        return False
    if family.lower() not in {n.lower() for n in names}:
        return False
    return len({_face(p) for p in found}) == len(found)


@lru_cache(maxsize=None)
def resolve(font: str) -> str:
    if font == "charter":
        return "charter" if available("Charter") else "stix"
    if font == "times":
        return "times" if available("Times New Roman") else "stix"
    if font == "cm":
        return "cm" if available("cmr10", styled=False) else "stix"
    return font if font in FAMILIES else "stix"


def math_for(font: str, mathtext: str) -> str:
    if mathtext == "times" and resolve("times") != "times":
        return "stix"
    return mathtext


def font_rc(font: str, mathtext: str) -> dict:
    name = resolve(font)
    math = math_for(font, mathtext)
    out = {"font.family": "serif", "font.serif": FAMILIES[name], "font.cursive": ["STIXGeneral", "DejaVu Serif"]}
    if math == "times":
        out.update({"mathtext.fontset": "custom", "mathtext.rm": "Times New Roman",
                    "mathtext.it": "Times New Roman:italic", "mathtext.bf": "Times New Roman:bold",
                    "mathtext.bfit": "Times New Roman:italic:bold", "mathtext.sf": "Times New Roman",
                    "mathtext.cal": "cmsy10", "mathtext.fallback": "cm"})
    elif math == "cm":
        out.update({"mathtext.fontset": "cm", "axes.unicode_minus": False})
    else:
        out["mathtext.fontset"] = "stix"
    return out
