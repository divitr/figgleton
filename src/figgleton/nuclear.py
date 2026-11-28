from __future__ import annotations

import re

ELEMENTS = (
    "H", "He", "Li", "Be", "B", "C", "N", "O", "F", "Ne", "Na", "Mg", "Al", "Si", "P", "S", "Cl", "Ar", "K", "Ca",
    "Sc", "Ti", "V", "Cr", "Mn", "Fe", "Co", "Ni", "Cu", "Zn", "Ga", "Ge", "As", "Se", "Br", "Kr", "Rb", "Sr", "Y", "Zr",
    "Nb", "Mo", "Tc", "Ru", "Rh", "Pd", "Ag", "Cd", "In", "Sn", "Sb", "Te", "I", "Xe", "Cs", "Ba", "La", "Ce", "Pr", "Nd",
    "Pm", "Sm", "Eu", "Gd", "Tb", "Dy", "Ho", "Er", "Tm", "Yb", "Lu", "Hf", "Ta", "W", "Re", "Os", "Ir", "Pt", "Au", "Hg",
    "Tl", "Pb", "Bi", "Po", "At", "Rn", "Fr", "Ra", "Ac", "Th", "Pa", "U", "Np", "Pu", "Am", "Cm", "Bk", "Cf", "Es", "Fm",
    "Md", "No", "Lr", "Rf", "Db", "Sg", "Bh", "Hs", "Mt", "Ds", "Rg", "Cn", "Nh", "Fl", "Mc", "Lv", "Ts", "Og",
)
SYMBOLS = {z: s for z, s in enumerate(ELEMENTS, start=1)}
NUMBERS = {s.lower(): z for z, s in SYMBOLS.items()}
THERMAL = 1.0e-3

SYSTEM = re.compile(r"([A-Za-z]+?)(\d+)(m\d?)?(sf|_induced|_sf)?")
LOOSE = re.compile(r"(?:(\d+)\s*-?\s*([A-Za-z]{1,2})|([A-Za-z]{1,2})\s*-?\s*(\d+))(m\d?)?(?:\s*\(?(sf|n,f)\)?|_induced|_sf)?")


def symbol(z: int | str) -> str:
    if isinstance(z, str):
        if z.isdigit():
            return SYMBOLS[int(z)]
        return SYMBOLS[NUMBERS[z.lower()]]
    return SYMBOLS[int(z)]


def charge(sym: str | int) -> int:
    if isinstance(sym, int) or (isinstance(sym, str) and sym.isdigit()):
        return int(sym)
    return NUMBERS[sym.lower()]


def nuclide(sym: str | int, a: int | str, meta: str = "") -> str:
    return rf"$^{{{a}{meta}}}${symbol(sym)}"


def parse(sid: str) -> tuple[str, str, str, bool]:
    text = sid.strip()
    m = SYSTEM.fullmatch(text)
    if m and m.group(1).lower() in NUMBERS:
        sym, a, meta, kind = m.groups()
        return symbol(sym), a, meta or "", kind in ("sf", "_sf")
    m = LOOSE.fullmatch(text)
    if m:
        a1, s1, s2, a2, meta, kind = m.groups()
        sym, a = (s1, a1) if s1 else (s2, a2)
        if sym.lower() in NUMBERS:
            return symbol(sym), a, meta or "", kind in ("sf", "_sf") or text.endswith("_sf")
    raise ValueError(f"unknown system id {sid}")


def system(sid: str, energy: float | None = None) -> str:
    sym, a, meta, sf = parse(sid)
    if sf:
        return nuclide(sym, a, meta) + "(sf)"
    if energy is not None and energy < THERMAL:
        return nuclide(sym, a, meta) + r"($n_\mathrm{th}$,f)"
    return nuclide(sym, a, meta) + "(n,f)"


def target(sid: str) -> str:
    sym, a, meta, sf = parse(sid)
    return nuclide(sym, a, meta) + ("(sf)" if sf else "")


def isotope(sid: str) -> str:
    sym, a, meta, _ = parse(sid)
    return nuclide(sym, a, meta)


def system_id(za_: int, spontaneous: bool) -> str:
    sym, a = SYMBOLS[za_ // 1000], za_ % 1000
    return f"{sym}{a}sf" if spontaneous else f"{sym.lower()}{a}_induced"


def energy(e: float) -> str:
    return "thermal" if e < THERMAL else f"{e:g}"


def za(sid: str) -> int:
    sym, a, _, _ = parse(sid)
    return 1000 * charge(sym) + int(a)


def compound_a(sid: str) -> int:
    _, a, _, sf = parse(sid)
    return int(a) if sf else int(a) + 1


def cite(source: str) -> str:
    head = source.split(",")[0]
    if " et al" in head:
        author = head.split(" et al")[0].split(" ")[0]
    elif " and " in head:
        author = " & ".join(part.strip().split(" ")[-1] for part in head.split(" and "))
    else:
        author = head.split(" ")[0]
    years = re.findall(r"(?:19|20)[0-9][0-9]", source)
    return f"{author} {years[-1]}" if years else author
