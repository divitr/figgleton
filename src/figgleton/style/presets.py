from __future__ import annotations

from typing import Iterable

from . import house, palette, tokens
from .theme import Mark

FORM_ALIASES = {"curve": "line", "scatter": "point", "strip": "point", "measured": "errorbar", "spread": "whisker",
                "patch": "bar", "step": "line"}

ROLE_MARK = ("lw", "ms", "mew", "mec", "alpha", "capsize", "elw", "band")


def forms(theme, form: str) -> dict:
    h = house.table(theme.version)
    table = h["forms"].get(form, h["forms"]["line"])
    return table[house.tier_of(theme, table)]


def form_preset(theme, role: str, form: str) -> dict:
    form = FORM_ALIASES.get(form, form)
    out = dict(forms(theme, form))
    own = house.table(theme.version)["role_forms"].get((role, form), {})
    if own:
        out.update(own[house.tier_of(theme, own)])
    return out


def role_spec(role: str) -> dict:
    if role in tokens.ROLES:
        return dict(tokens.ROLES[role])
    return {"color": role, "ls": "-", "marker": "o", "z": 3.0}


def build(theme, role: str, form: str = "line", mods: Iterable[str] = (), label: str | None = None) -> Mark:
    spec = role_spec(role)
    p = form_preset(theme, role, form)
    paper = theme.color("paper")
    faint = theme.color("faint")
    color = theme.color(spec["color"])
    hollow = spec.get("mfc") == "none"
    mec = p.get("mec")
    mec = paper if mec == "paper" else color
    if hollow:
        mec = color
    mfc = paper if hollow else None
    mew = p.get("mew", 0.5)
    if hollow:
        mew = max(mew, 0.8)
    ls = spec.get("ls", "-")
    fkey = FORM_ALIASES.get(form, form)
    if fkey in ("line", "linepoint", "band") and ls == "none":
        ls = "-"
    mark = Mark(color=color, ls=ls, lw=p.get("lw", house.weight(theme, "line")), marker=spec.get("marker"),
                ms=p.get("ms", house.marks(theme, "point")), mfc=mfc, mec=mec, mew=mew, alpha=p.get("alpha", 1.0),
                z=spec.get("z", 3.0), capsize=p.get("capsize", house.weight(theme, "cap")),
                elw=p.get("elw", house.weight(theme, "errorbar")), label=label, arrow=p.get("arrow", 4.5),
                band=p.get("band", tokens.BAND_ALPHA), text=theme.size("offscale"), fill=paper, faint=faint,
                role=role, form=fkey)
    if fkey == "whisker":
        mark = mark.with_(ecolor=palette.mix(color, paper, 0.5))
    if fkey in ("errorbar", "refbar") and role not in ("measured", "second", "excluded"):
        e = house.table(theme.version)["errpoint"]
        mark = mark.with_(ms=e[house.tier_of(theme, e)])
    extra = {f: spec[f] for f in ROLE_MARK if f in spec}
    if extra:
        if "mec" in extra:
            extra["mec"] = theme.color(extra["mec"])
        mark = mark.with_(**extra)
    k = theme.stretch
    if k != 1.0:
        mark = mark.scaled(k).with_(text=theme.size("offscale"))
    return modify(theme, mark, mods)


def modify(theme, mark: Mark, mods: Iterable[str]) -> Mark:
    mods = set(mods or ())
    if "hollow" in mods:
        mark = mark.hollow(theme.color("paper"))
    if "muted" in mods:
        mark = mark.muted(theme.color("faint"))
    if "ghost" in mods:
        mark = mark.ghost()
    if "dense" in mods:
        p = forms(theme, "dense")
        mark = mark.with_(ms=p["ms"] * theme.stretch, elw=p["elw"] * theme.stretch, capsize=0.0)
    if "capless" in mods:
        mark = mark.with_(capsize=0.0)
    return mark


def reference(theme, spec: dict) -> Mark:
    k = theme.stretch
    lw = spec["lw"] * k
    h = house.table(theme.version)
    if not h.get("legacy") and (spec is tokens.REFLINE or spec is tokens.IDENTITY):
        lw = h["refline"][house.tier_of(theme, h["refline"])] * k
    return Mark(color=theme.color(spec["color"]), ls=spec["ls"], lw=lw, alpha=spec["alpha"], z=spec["z"],
                fill=theme.color("paper"), faint=theme.color("faint"), role="refline", form="line",
                text=theme.size("offscale"))


def span(theme) -> Mark:
    s = tokens.SPAN
    return Mark(color=theme.color(s["color"]), lw=0.0, alpha=s["alpha"], band=s["alpha"], z=s["z"] + 1.0,
                fill=theme.color("paper"), faint=theme.color("faint"), role="span", form="band")
