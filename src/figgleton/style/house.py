from __future__ import annotations

from cycler import cycler

from . import tokens
from .engine import rc as text_rc
from .fonts import font_rc
from .scope import active, defined

VERSIONS = ("2026.1", "2026.2", "2026.3")
CURRENT = "2026.3"


def table(version: str) -> dict:
    return tokens.HOUSE.get(str(version), tokens.HOUSE[VERSIONS[0]])


def fixed(theme, name: str) -> bool:
    return name in table(getattr(theme, "version", VERSIONS[0])).get("fixes", ())


def tier_of(theme, tiers: dict) -> str:
    t = theme.tier
    return t if t in tiers else "paper"


def compact(theme) -> dict:
    return table(theme.version)["compact"]


def pick(theme, name: str, key: str, layered=None):
    tiers = table(theme.version)[name]
    own = tiers[tier_of(theme, tiers)]
    paper = tiers["paper"]
    if layered is not None and defined(layered.layer, key):
        v = layered[key]
        if key in own and paper.get(key):
            return v * own[key] / paper[key]
        return v
    if key in own:
        return own[key]
    if layered is not None and key in layered:
        return layered[key]
    raise KeyError(key)


def size(theme, role: str) -> float:
    h = table(theme.version)
    if theme.compact:
        c = h["compact"]["sizes"]
        return c.get(role, c["tick"])
    if h.get("legacy"):
        base = tokens.MEDIUM_SIZES.get(theme.medium, {}).get(role, tokens.SIZES.get(role, tokens.SIZES["tick"]))
        return base * theme.venue.base / 10.0
    own = h["sizes"][tier_of(theme, h["sizes"])]
    known = role in own or defined("sizes", role)
    return pick(theme, "sizes", role if known else "tick", tokens.SIZES) * theme.venue.base / 10.0


def weight(theme, key: str) -> float:
    return pick(theme, "weights", key, tokens.WEIGHTS)


def marks(theme, key: str) -> float:
    return pick(theme, "marks", key, tokens.MARKS)


def ticks(theme, key: str) -> float:
    return pick(theme, "ticks", key)


def scale(theme) -> float:
    if theme.medium == "poster":
        return theme.venue.scale
    if theme.compact:
        return compact(theme)["scale"]
    s = table(theme.version)["scale"]
    return s[tier_of(theme, s)]


def rc(theme) -> dict:
    size = theme.size
    k = theme.stretch
    fg = theme.color("ink")
    bg = theme.color("paper")
    lines = table(theme.version)["forms"]["line"]
    line = lines[tier_of(theme, lines)]["lw"] * k

    def w(key: str) -> float:
        return weight(theme, key) * k
    out = {
        "font.size": size("tick"),
        "axes.labelsize": size("label"),
        "axes.titlesize": size("title"),
        "axes.titleweight": "bold",
        "figure.titlesize": size("title"),
        "figure.titleweight": "bold",
        "xtick.labelsize": size("tick"),
        "ytick.labelsize": size("tick"),
        "legend.fontsize": size("legend"),
        "legend.title_fontsize": size("legend"),
        "lines.linewidth": line,
        "lines.markersize": marks(theme, "linepoint") * k,
        "lines.markeredgewidth": marks(theme, "edge") * k,
        "lines.solid_capstyle": "butt",
        "lines.dash_capstyle": "butt",
        "patch.linewidth": 0.6 * k,
        "hatch.linewidth": 0.6 * k,
        "axes.linewidth": w("axis"),
        "axes.spines.top": False,
        "axes.spines.right": False,
        "axes.grid": False,
        "axes.axisbelow": True,
        "axes.edgecolor": fg,
        "axes.labelcolor": fg,
        "axes.titlecolor": fg,
        "axes.facecolor": bg,
        "axes.prop_cycle": cycler(color=[theme.categorical(i) for i in range(6)]),
        "figure.facecolor": bg,
        "figure.edgecolor": bg,
        "savefig.facecolor": bg,
        "savefig.edgecolor": bg,
        "text.color": fg,
        "xtick.color": fg,
        "ytick.color": fg,
        "xtick.labelcolor": fg,
        "ytick.labelcolor": fg,
        "xtick.direction": "out",
        "ytick.direction": "out",
        "xtick.major.width": w("tick"),
        "ytick.major.width": w("tick"),
        "xtick.minor.width": w("minor"),
        "ytick.minor.width": w("minor"),
        "xtick.major.size": ticks(theme, "major") * k,
        "ytick.major.size": ticks(theme, "major") * k,
        "xtick.minor.size": ticks(theme, "minor") * k,
        "ytick.minor.size": ticks(theme, "minor") * k,
        "grid.color": theme.color("grid"),
        "grid.linewidth": 0.5 * k,
        "grid.alpha": 1.0,
        "legend.frameon": False,
        "legend.fancybox": False,
        "legend.labelcolor": theme.color("ink" if fixed(theme, "legend-ink") else "muted"),
        "legend.handlelength": tokens.HEADLINE["handlelength"],
        "legend.handletextpad": tokens.HEADLINE["handletextpad"],
        "legend.columnspacing": tokens.HEADLINE["columnspacing"],
        "legend.borderpad": 0.0,
        "legend.borderaxespad": 0.5,
        "legend.labelspacing": 0.3,
        "legend.numpoints": 1,
        "legend.scatterpoints": 1,
        "errorbar.capsize": w("cap"),
        "savefig.dpi": 300,
        "figure.dpi": 100,
        "savefig.bbox": None,
        "savefig.pad_inches": 0.04,
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
        "svg.fonttype": "none" if theme.medium == "web" else "path",
        "svg.hashsalt": "figgleton",
        "axes.formatter.use_mathtext": True,
        "axes.unicode_minus": True,
        "text.usetex": False,
    }
    out.update(font_rc(theme.venue.font, theme.venue.mathtext))
    out.update(text_rc())
    if str(theme.version) != VERSIONS[0]:
        out["text.hinting"] = "no_hinting"
    sheet = active()
    if sheet is not None:
        out.update(sheet.rc_overrides())
    return out
