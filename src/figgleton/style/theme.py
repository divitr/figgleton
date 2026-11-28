from __future__ import annotations

import fnmatch
from dataclasses import dataclass, field, replace
from typing import Iterable, Literal

from . import tokens
from .scope import active, defined
from .venues import Venue, venue

Form = Literal["line", "point", "bar", "errorbar", "band"]

MEDIUM_VENUE = {"paper": "article", "slides": "beamer", "web": "web", "poster": "poster", "png": "png"}


@dataclass(frozen=True)
class Mark:
    color: str
    ls: str = "-"
    lw: float = 1.6
    marker: str | None = None
    ms: float = 5.5
    mfc: str | None = None
    mec: str | None = None
    mew: float = 0.5
    alpha: float = 1.0
    z: float = 3.0
    capsize: float = 2.5
    elw: float = 0.9
    label: str | None = None
    ecolor: str | None = None
    arrow: float = 4.5
    band: float = 0.15
    text: float = 8.0
    fill: str = "white"
    faint: str = "#888888"
    role: str | None = None
    form: str | None = None

    def scaled(self, k: float) -> "Mark":
        return replace(self, lw=self.lw * k, ms=self.ms * k, mew=self.mew * k, capsize=self.capsize * k,
                       elw=self.elw * k, arrow=self.arrow * k, text=self.text * k)

    def with_(self, **kw) -> "Mark":
        return replace(self, **kw)

    def line_kw(self) -> dict:
        return {"color": self.color, "ls": self.ls if self.ls != "none" else "-", "lw": self.lw,
                "alpha": self.alpha, "zorder": self.z, "solid_capstyle": "butt"}

    def point_kw(self) -> dict:
        return {"color": self.color, "ls": "none", "marker": self.marker or "o", "ms": self.ms,
                "mfc": self.mfc or self.color, "mec": self.mec or self.color, "mew": self.mew,
                "alpha": self.alpha, "zorder": self.z}

    def errorbar_kw(self) -> dict:
        return {"fmt": self.marker or "o", "color": self.color, "ms": self.ms, "mfc": self.mfc or self.color,
                "mec": self.mec or self.color, "mew": self.mew, "elinewidth": self.elw, "capsize": self.capsize,
                "capthick": self.elw, "alpha": self.alpha, "zorder": self.z, "ls": "none",
                **({"ecolor": self.ecolor} if self.ecolor else {})}

    def band_kw(self, alpha: float | None = None) -> dict:
        return {"color": self.color, "alpha": self.band if alpha is None else alpha, "lw": 0, "zorder": self.z - 1}

    def linepoint_kw(self) -> dict:
        return {**self.line_kw(), "marker": self.marker or "o", "ms": self.ms, "mfc": self.mfc or self.color,
                "mec": self.mec or self.color, "mew": self.mew}

    def hollow(self, fill: str | None = None) -> "Mark":
        return replace(self, mfc=fill or self.fill, mec=self.color, mew=max(self.mew, 0.9))

    def muted(self, color: str | None = None) -> "Mark":
        c = color or self.faint
        filled = self.mfc is None or self.mfc == self.color
        return replace(self, color=c, mec=c if self.mec != self.fill else self.mec, mfc=None if filled else self.mfc,
                       ecolor=None, alpha=min(self.alpha, 0.7))

    def ghost(self) -> "Mark":
        return replace(self, alpha=tokens.GHOST_ALPHA)


@dataclass
class Theme:
    medium: str
    venue: Venue
    version: str = "2026.1"
    dark: bool = False
    roles: dict[str, str] = field(default_factory=dict)
    labels: dict[str, str] = field(default_factory=dict)
    order: list[str] = field(default_factory=list)
    assigned: dict[str, int] = field(default_factory=dict)
    styles: dict[str, dict] = field(default_factory=dict)
    compact: bool = False

    @property
    def scale(self) -> float:
        from .house import scale
        return scale(self)

    def width(self, size: str = "wide") -> float:
        if self.venue.canvas:
            return self.venue.canvas[0]
        return self.venue.col if size == "col" else self.venue.wide

    def rc(self) -> dict:
        from .house import rc
        return rc(self)

    @property
    def tier(self) -> str:
        return "slides" if self.medium == "slides" and not self.compact else "paper"

    @property
    def stretch(self) -> float:
        if self.compact:
            from .house import compact
            return compact(self)["stretch"]
        return self.venue.scale if self.medium == "poster" else 1.0

    def size(self, role: str) -> float:
        from .house import size
        return size(self, role)

    def color(self, token: str) -> str:
        if token.startswith("#"):
            if self.dark:
                from .dark import LIGHT_TO_DARK
                return LIGHT_TO_DARK.get(token.upper(), token)
            return token
        if self.dark:
            from .dark import color as dark_color
            return dark_color(token)
        if self.medium == "web" and token in tokens.SITE and not defined("colors", token):
            return tokens.SITE[token]
        if defined("stages", token) and token in tokens.STAGES:
            return tokens.STAGES[token][0]
        if token in tokens.COLORS:
            return tokens.COLORS[token]
        if token in tokens.STAGES:
            return tokens.STAGES[token][0]
        if token in tokens.MODES:
            return tokens.MODES[token]
        return token

    def stage(self, name: str) -> tuple[str, str]:
        if self.dark:
            from .dark import stage
            return stage(name)
        return tokens.STAGES[name]

    def mode(self, name: str) -> str:
        if self.dark:
            from .dark import mode
            return mode(name)
        return tokens.MODES[name]

    def cmap(self, name: str = "sequential"):
        from .house import fixed
        from .palette import cmap
        return cmap(name, self.dark, neutral=fixed(self, "neutral-maps"))

    def legible(self, color: str, ratio: float = 4.5) -> str:
        from .house import fixed
        if not fixed(self, "legible-text"):
            return color
        from .palette import legible
        return legible(color, self.color("paper"), ratio)

    def mark(self, role: str, form: str = "line", mods: Iterable[str] = (), label: str | None = None) -> Mark:
        from .presets import build
        return build(self, role, form, mods, label)

    def refline(self) -> Mark:
        from .presets import reference
        return reference(self, tokens.REFLINE)

    def role_of(self, key: str | None) -> str:
        if key is None:
            return "ours"
        k = str(key)
        if k in self.roles:
            return self.roles[k]
        for pat, role in self.roles.items():
            if pat != "*" and any(ch in pat for ch in "*?[") and fnmatch.fnmatch(k, pat):
                return role
        return self.roles.get("*", "")

    def label_of(self, key: str | None) -> str | None:
        if key is None:
            return None
        return self.labels.get(str(key), str(key))

    def categorical(self, i: int) -> str:
        if self.dark:
            from . import dark
            palette = dark.RANKED if self.roles else dark.CATEGORICAL
        else:
            palette = tokens.RANKED if self.roles else tokens.CATEGORICAL
        from .house import fixed
        if fixed(self, "line-cycle"):
            from .palette import line_cycle
            palette = line_cycle(tuple(palette), self.color("paper"))
        return palette[i % len(palette)]

    def ramp(self, i: int, n: int) -> str:
        from .palette import ramp
        r = ramp(max(1, n), self.dark)
        return r[min(max(i, 0), len(r) - 1)]

    def series(self, key: str | None, form: str = "line", mods: Iterable[str] = ()) -> Mark:
        from .presets import build
        role = self.role_of(key)
        if role not in tokens.ROLES:
            k = str(key)
            if k not in self.assigned:
                self.assigned[k] = len(self.assigned)
            role = self.categorical(self.assigned[k])
        decl = self.styles.get(str(key), {}) if key is not None else {}
        extra = tuple(decl.get("mods", ()))
        mark = build(self, role, form, (*extra, *(mods or ())), self.label_of(key))
        return self.restyle(self.form_tune(role, mark), decl)

    def form_tune(self, role: str, mark: Mark) -> Mark:
        spec = tokens.ROLES[role] if role in tokens.ROLES else {}
        own = dict((spec.get("forms") or {}).get(mark.form) or {})
        if not own:
            return mark
        for k in ("mec", "mfc", "ecolor"):
            if isinstance(own.get(k), str) and own[k] != "none":
                own[k] = self.color(own[k])
        if "ls" in own:
            own["ls"] = LINESTYLES.get(str(own["ls"]), own["ls"])
        return mark.with_(**own)

    def resolve_color(self, token: str) -> str:
        t = str(token)
        if t.startswith("mode.") and t[5:] in tokens.MODES:
            return self.mode(t[5:])
        if t.startswith("stage.") and t[6:] in tokens.STAGES:
            return self.stage(t[6:])[0]
        if t.startswith(("mode.", "stage.")) and t.split(".", 1)[1] in tokens.COLORS:
            return self.color(t.split(".", 1)[1])
        if t in tokens.MODES:
            return self.mode(t)
        return self.color(t)

    def restyle(self, mark: Mark, decl: dict) -> Mark:
        if not decl:
            return mark
        if decl.get("ls") and mark.form not in ("point", "errorbar", "whisker", "bar"):
            mark = mark.with_(ls=decl["ls"])
        if decl.get("color"):
            c = self.resolve_color(decl["color"])
            old = mark.color
            mark = mark.with_(color=c, mec=c if mark.mec in (None, old) else mark.mec,
                              mfc=c if mark.mfc == old else mark.mfc)
            if mark.ecolor is not None:
                from .palette import mix
                mark = mark.with_(ecolor=mix(c, mark.fill, 0.5))
        return mark


LINESTYLES = {"solid": "-", "dashed": "--", "dotted": ":", "dashdot": "-.", "dash-dot": "-."}
MOD_WORDS = {"hollow": "hollow", "open": "hollow", "muted": "muted", "ghost": "ghost", "capless": "capless",
             "dense": "dense"}


def is_color_token(w: str) -> bool:
    if w.startswith("#"):
        return True
    if w.startswith("mode.") or w.startswith("stage."):
        return True
    return w in tokens.COLORS or w in tokens.MODES or w in tokens.STAGES


def declared_style(options: dict | None) -> dict:
    options = dict(options or {})
    out: dict = {}
    mods: list[str] = []
    words = str(options.pop("mods", "") or "").split()
    for k in ("ls", "linestyle", "style"):
        if options.get(k):
            words.append(str(options[k]))
    for w in words:
        lw = w.lower()
        if lw in LINESTYLES:
            out["ls"] = LINESTYLES[lw]
        elif lw in MOD_WORDS:
            mods.append(MOD_WORDS[lw])
        elif is_color_token(w):
            out["color"] = w
    for k in ("color", "colour"):
        if options.get(k):
            out["color"] = str(options[k])
    if mods:
        out["mods"] = tuple(dict.fromkeys(mods))
    return out


def theme(version: str | None = None, venue_spec: str | None = None, medium: str = "paper", dark: bool = False,
          series: Iterable = ()) -> Theme:
    from ..types import canonical
    if version is None:
        from .house import CURRENT
        version = CURRENT
    medium = canonical(medium)
    v = venue(venue_spec or MEDIUM_VENUE.get(medium, "article"))
    sheet = active()
    if sheet is not None:
        v = sheet.venue_fonts(v, medium)
        series = sheet.series_for(series)
    t = Theme(medium, v, version, dark)
    for decl in series:
        t.roles[decl.key] = decl.role
        if decl.label:
            t.labels[decl.key] = decl.label
        t.order.append(decl.key)
        style = declared_style(getattr(decl, "options", None))
        if style:
            t.styles[decl.key] = style
    return t
