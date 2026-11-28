from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path

MINUS = "\u2212"
EN = "\u2013"

GENERIC = {
    "agreement", "exact", "model", "measured", "measurement", "measurements", "data", "energy", "ratio", "mean",
    "value", "values", "yield", "yields", "time", "number", "fraction", "rate", "mass", "charge", "spectrum",
    "distribution", "probability", "density", "neutron", "neutrons", "photon", "photons", "fission", "total",
    "average", "relative", "difference", "error", "uncertainty", "reference", "evaluation", "evaluated", "this",
    "work", "prior", "previous", "release", "new", "old", "fit", "theory", "prediction", "predicted",
    "observed", "simulation", "simulated", "experiment", "experimental", "result", "results", "count",
    "counts", "width", "depth", "scale", "size", "temperature", "stiffness", "trap", "score", "loss", "gap",
    "learning", "training", "test", "validation", "seed", "seeds", "median", "range", "band", "line",
    "points", "point", "curve", "curves", "baseline", "default", "optimal", "fast", "slow", "forward",
    "reverse", "reversed", "escape", "incident", "emission", "delayed", "prompt", "multiplicity", "cross",
    "section", "spectra", "angle", "angular", "kinetic", "fragment", "fragments", "light", "heavy", "group",
    "groups", "and", "the", "of", "in", "for", "with", "per", "over", "from", "not", "scored", "flagged",
    "excluded", "all", "other", "others", "recommended", "isomer", "isomers", "ground", "state", "states",
    "level", "levels", "low", "high", "upper", "lower", "left", "right", "first", "second", "third",
    "symmetric", "standard", "mode", "modes", "chance", "threshold", "calibration", "calibrated", "before",
    "after", "fixed", "free", "bound", "limit", "limits", "half", "life", "lifetime", "precursor",
    "precursors", "sum", "summed", "decay", "chain", "branch", "isotherm", "isotherms", "protocol", "cycle",
}

NAMES = {
    "Monte", "Carlo", "Gaussian", "Poisson", "Fermi", "Bose", "Einstein", "Maxwell", "Boltzmann", "Langevin",
    "Fokker", "Planck", "Kramers", "Arrhenius", "Bayes", "Bayesian", "Markov", "Brownian", "Carnot", "Crooks",
    "Jarzynski", "Hauser", "Feshbach", "Weisskopf", "Wigner", "Lorentz", "Schottky", "Coulomb", "Hamiltonian",
    "Lagrangian", "Fourier", "Laplace", "Lyapunov", "Kullback", "Leibler", "Euler", "Newton", "Adam", "Student",
}

ELEMENTS = set(
    "H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr Rb Sr Y Zr "
    "Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir "
    "Pt Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr".split())

WORDS_FILE = Path("/usr/share/dict/words")
PROPER_FILE = Path("/usr/share/dict/propernames")


@lru_cache(maxsize=1)
def dictionary() -> tuple[frozenset, frozenset]:
    lower, upper = set(), set()
    try:
        for w in WORDS_FILE.read_text(encoding="utf-8", errors="ignore").split():
            (upper if w[:1].isupper() else lower).add(w)
    except OSError:
        pass
    try:
        upper.update(PROPER_FILE.read_text(encoding="utf-8", errors="ignore").split())
    except OSError:
        pass
    return frozenset(lower), frozenset(upper)


MATH = re.compile(r"\$[^$]*\$")


def plain(s: str) -> str:
    return MATH.sub(" ", s or "")


def is_generic(word: str, names: set[str]) -> bool:
    if not re.fullmatch(r"[A-Z][a-z]+", word) or word in names or word in NAMES:
        return False
    low = word.lower()
    if low in GENERIC:
        return True
    lower, upper = dictionary()
    return len(word) > 2 and low in lower and word not in upper


def title_words(s: str, names: set[str], first_only: bool = False) -> list[str]:
    text = plain(s)
    toks = re.findall(r"[A-Za-z][A-Za-z'\-]*|\d+|[^\sA-Za-z\d]", text)
    out = []
    for i, tok in enumerate(toks):
        if not re.fullmatch(r"[A-Z][a-z]+", tok):
            continue
        prev = toks[i - 1] if i else ""
        nxt = toks[i + 1] if i + 1 < len(toks) else ""
        if re.fullmatch(r"(19|20)\d\d", nxt) or nxt == "et" or prev in (".", ":", "?", "!"):
            continue
        if prev == ")" and i >= 3 and toks[i - 3] == "(" and re.fullmatch(r"[a-z]", toks[i - 2]):
            continue
        neighbours = [t for t in (prev, nxt) if re.fullmatch(r"[A-Z][A-Za-z]+", t)]
        if any(not is_generic(t, names) for t in neighbours):
            continue
        if first_only and i:
            continue
        if is_generic(tok, names):
            out.append(tok)
    return out


def lowered(s: str, words: list[str]) -> str:
    out = []
    pos = 0
    for m in MATH.finditer(s):
        out.append(lower_words(s[pos:m.start()], words))
        out.append(m.group(0))
        pos = m.end()
    out.append(lower_words(s[pos:], words))
    return "".join(out)


def lower_words(s: str, words: list[str]) -> str:
    for w in set(words):
        s = re.sub(r"(?<![A-Za-z])" + re.escape(w) + r"(?![A-Za-z])", w.lower(), s)
    return s


def hyphen_minus(s: str) -> list[str]:
    return re.findall(r"(?:^|(?<=[\s(=<>,;/]))-\d[\d.]*", plain(s))


def hyphen_ranges(s: str) -> list[str]:
    return re.findall(r"(?<![\w.])\d[\d.]*\s?-\s?\d[\d.]*(?![\w.])", plain(s))


def et_al(s: str) -> list[str]:
    t = plain(s)
    bad = re.findall(r"\bet\.\s*al\.?", t)
    bad += [m.group(0) for m in re.finditer(r"\bet\s+al\b(?!\.)", t)]
    return bad


CITE = re.compile(r"\b([A-Z][A-Za-z\-]+(?:\s+et\s+al\.?)?)(\s*,\s*|\s+\(|\s+)((?:19|20)\d\d)[a-z]?(\))?")


def citations(s: str) -> list[tuple[str, str]]:
    out = []
    for m in CITE.finditer(plain(s)):
        sep = m.group(2)
        if "(" in sep:
            style = "Author (YYYY)"
        elif "," in sep:
            style = "Author, YYYY"
        else:
            style = "Author YYYY"
        out.append((m.group(0).strip(), style))
    return out


NUCLIDE = [
    ("$^{A}$X", re.compile(r"\$\^\{?(\d{1,3})\}?\$?\s*(?:\\mathrm\{)?([A-Z][a-z]?)")),
    ("X-A", re.compile(r"(?<![A-Za-z/])([A-Z][a-z]?)-(\d{1,3})(?![\d.])")),
    ("AX", re.compile(r"(?<![\w.^{])(\d{1,3})([A-Z][a-z]?)(?![a-z])")),
    ("XA", re.compile(r"(?<![\w/])([A-Z][a-z]?)(\d{2,3})(?![\d.])")),
]


def nuclides(s: str) -> list[tuple[str, str]]:
    out = []
    text = s or ""
    taken: list[tuple[int, int]] = []
    for style, rx in NUCLIDE:
        src = text if style.startswith("$") else MATH.sub(lambda m: " " * len(m.group(0)), text)
        for m in rx.finditer(src):
            a, b = m.span()
            if any(a < y and x < b for x, y in taken):
                continue
            el = m.group(2) if style in ("$^{A}$X", "AX") else m.group(1)
            mass = m.group(1) if style in ("$^{A}$X", "AX") else m.group(2)
            if el not in ELEMENTS or not mass.isdigit() or int(mass) < 1:
                continue
            if style in ("AX", "XA") and int(mass) < 20:
                continue
            taken.append((a, b))
            out.append((m.group(0).strip(), style))
    return out


def number_of(tick: str) -> float | None:
    s = tick.replace("$", "").replace("\\mathdefault", "").replace("{", "").replace("}", "")
    s = s.replace(MINUS, "-").replace("\\minus", "-").strip()
    if not re.fullmatch(r"-?\d+(\.\d+)?", s):
        return None
    return float(s)


def decimals(tick: str) -> int | None:
    s = tick.replace("$", "").replace("\\mathdefault", "").replace("{", "").replace("}", "").strip()
    if number_of(tick) is None:
        return None
    return len(s.split(".", 1)[1]) if "." in s else 0


def tick_text(tick: str) -> str:
    return tick.replace("\\mathdefault{", "").replace("}", "") if "\\mathdefault" in tick else tick


def unit_style(label: str) -> tuple[str, str] | None:
    t = (label or "").strip()
    m = re.search(r"\[([^\[\]]+)\]$", t)
    if m and not MATH.fullmatch(t[m.start():]):
        return "[unit]", m.group(1)
    m = re.search(r"\(([^()]+)\)$", t)
    if m:
        inner = m.group(1)
        if re.search(r"[A-Za-z%$\\]", inner) and len(plain(inner).split()) <= 3:
            return "(unit)", inner
    m = re.search(r"\bin\s+(\S+)$", plain(t))
    if m and re.fullmatch(r"[a-zA-Z%]+(\^?-?\d)?", m.group(1)) and m.group(1) not in ("the", "a", "an"):
        return "in unit", m.group(1)
    return None


def symbols(label: str) -> list[str]:
    return MATH.findall(label or "")


ABBREVIATIONS = {
    "figure reference": [("Fig.", r"\bFig\.\s"), ("Figure", r"\bFigure\s+\d"), ("fig.", r"\bfig\.\s")],
    "equation reference": [("Eq.", r"\bEq\.\s"), ("Eqn.", r"\bEqn\.\s"), ("Equation", r"\bEquation\s+\d")],
    "versus": [("vs.", r"\bvs\.(?=\s)"), ("vs", r"\bvs\b(?!\.)"), ("versus", r"\bversus\b")],
    "e.g.": [("e.g.", r"\be\.g\.,?"), ("eg", r"\beg\b\.?"), ("for example", r"\bfor example\b")],
    "i.e.": [("i.e.", r"\bi\.e\.,?"), ("ie", r"\bie\b\.?")],
    "one sigma": [("$1\\sigma$", r"1\\sigma"), ("1 sigma", r"\b1\s*sigma\b"), ("one sigma", r"\bone sigma\b"),
                  ("1 s.d.", r"\b1\s*s\.?d\.?")],
    "percent": [("%", r"\d\s?\\?%"), ("percent", r"\bper\s?cent\b")],
}


def abbreviations(s: str) -> list[tuple[str, str]]:
    out = []
    for group, forms in ABBREVIATIONS.items():
        for name, rx in forms:
            if re.search(rx, s or ""):
                out.append((group, name))
    return out
