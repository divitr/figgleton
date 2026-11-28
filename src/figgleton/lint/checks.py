from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

from . import text as T
from .core import Finding, Rec, Spec, majority, names_list


def legend_keys(r: Rec) -> list[list[dict]]:
    out = []
    for leg in r.get("legends", []):
        seq = [e for e in leg.get("entries", []) if e.get("key") and e.get("group") != "flag"
               and not str(e.get("key")).startswith("flag:")]
        if len(seq) > 1:
            out.append(seq)
    return out


def quote_key(k: str) -> str:
    return f'"{k}"' if re.search(r"[\s,;\"=:]", k) else k


def canonical(keys: list[str], direction: dict[tuple[str, str], str], spec: Spec) -> list[str]:
    out: list[str] = []
    for k in keys:
        pos = len(out)
        for j in range(len(out) - 1, -1, -1):
            first = direction.get(tuple(sorted((k, out[j]))))
            if first == k:
                pos = j
        out.insert(pos, k)
    return out


def explicit_in(r: Rec, pair: tuple[str, str]) -> bool:
    return any(e.get("explicit") and e.get("key") in pair for seq in legend_keys(r) for e in seq)


def legend_order(spec: Spec, recs: list[Rec], medium: str) -> list[Finding]:
    obs: dict[tuple[str, str], dict[str, list[Rec]]] = defaultdict(lambda: defaultdict(list))
    seqs: dict[str, list[list[dict]]] = {}
    for r in recs:
        seqs[r.name] = legend_keys(r)
        seen = set()
        for seq in seqs[r.name]:
            keys = [e["key"] for e in seq]
            for i in range(len(keys)):
                for j in range(i + 1, len(keys)):
                    a, b = keys[i], keys[j]
                    if a == b:
                        continue
                    pair = tuple(sorted((a, b)))
                    if (pair, r.name) in seen:
                        continue
                    seen.add((pair, r.name))
                    obs[pair][a].append(r)
    direction: dict[tuple[str, str], str] = {}
    bad: dict[str, list[tuple[str, str, list[Rec]]]] = defaultdict(list)
    for pair, sides in obs.items():
        counts = Counter({k: len(v) for k, v in sides.items()})

        def prefer(k, pair=pair, sides=sides):
            other = pair[1] if k == pair[0] else pair[0]
            ra, rb = spec.rank(k), spec.rank(other)
            forced = sum(1 for r in sides.get(k, []) if explicit_in(r, pair))
            decl = (0 if ra < rb else 1) if ra is not None and rb is not None else 0
            seen_first = 0 if k == min(sides, key=lambda x: min(recs.index(r) for r in sides[x])) else 1
            return (forced, decl, seen_first)
        win = majority(counts, prefer)
        direction[pair] = win
        if len(sides) < 2:
            continue
        lose = pair[1] if win == pair[0] else pair[0]
        for r in sides[lose]:
            bad[r.name].append((lose, win, sides[win]))
    out = []
    byname = {r.name: r for r in recs}
    for name, items in bad.items():
        r = byname[name]
        keys = []
        for seq in seqs[name]:
            for e in seq:
                if e["key"] not in keys:
                    keys.append(e["key"])
        want = canonical(keys, direction, spec)
        a, b, others = items[0]
        more = f" (+{len(items) - 1} more pairs)" if len(items) > 1 else ""
        explicit = any(e.get("explicit") for seq in seqs[name] for e in seq)
        msg = (f"legend order in {r.title} ({medium}) puts {a!r} before {b!r}{more}, but "
               f"{names_list([o.title for o in others])} put {b!r} before {a!r}")
        fix = []
        span = spec.span(r.figure)
        if explicit:
            span = spec.field_span(r.figure, "order") or span
            hint = (f"its explicit order: sets this; reorder it to {', '.join(want)} or keep it if the order is "
                    f"deliberate")
        else:
            hint = f"add `order: {', '.join(quote_key(k) for k in want)}` (series declaration order)"
            panels = sorted({e["panel"] for seq in seqs[name] for e in seq if e.get("panel") is not None})
            rows = [a for a in r.get("axes", []) if a.get("panel") in panels]
            lines = sorted({a.get("line") for a in rows if a.get("line")})
            if rows and all(a.get("builtin", True) for a in rows) and lines:
                fix = [{"type": "order", "figure": r.figure, "line": ln, "keys": want} for ln in lines]
            elif rows:
                hint = (f"this panel's kind ({rows[0].get('kind')}) does not read order:; emit its legend entries "
                        f"as {', '.join(want)} in the kind's draw code")
        out.append(Finding("legend-order", msg, span, hint, [r.title] + [o.title for o in others], fix))
    return out


IDENTITY = (("label", "legend label", False), ("color", "color", False), ("marker", "marker", True),
            ("linestyle", "line style", True), ("filled", "marker fill", True))


def series_identity(spec: Spec, recs: list[Rec], medium: str) -> list[Finding]:
    seen: dict[tuple, dict] = defaultdict(lambda: defaultdict(list))
    for r in recs:
        for e in r.get("series", []):
            k = e.get("key")
            if not k or ":" in str(k) or e.get("group") == "flag":
                continue
            for attr, _, per_form in IDENTITY:
                if per_form and not e.get("marker") and attr in ("marker", "filled"):
                    continue
                if attr == "linestyle" and e.get("form") not in ("line", "linepoint"):
                    continue
                key = (k, attr, e.get("form") if per_form else None)
                if r not in seen[key][e.get(attr)]:
                    seen[key][e.get(attr)].append(r)
    out = []
    for (k, attr, form), vals in seen.items():
        if len(vals) < 2:
            continue
        counts = Counter({v: len(rs) for v, rs in vals.items()})
        decl = spec.decl(k)
        win = majority(counts, lambda v: 0 if (attr == "label" and decl is not None and v == decl.label) else 1)
        parts = [f"{fmt(v)} in {names_list([r.title for r in rs])}" for v, rs in
                 sorted(vals.items(), key=lambda kv: (kv[0] != win, str(kv[0])))]
        losers = [r for v, rs in vals.items() if v != win for r in rs]
        what = dict((a, n) for a, n, _ in IDENTITY)[attr]
        form_s = f" ({form} form)" if form else ""
        msg = f"series {k!r}{form_s} has different {what}s in {medium}: " + "; ".join(parts)
        span = spec.span(losers[0].figure)
        if attr == "label":
            span = spec.field_span(losers[0].figure, "labels") or span
            hint = f"use {fmt(win)} everywhere: set it once in the series declaration and drop per-figure labels:"
        elif attr == "color":
            span = spec.field_span(losers[0].figure, "color!") or span
            hint = f"drop the color override so {k!r} keeps its role color {fmt(win)}"
        else:
            hint = f"draw {k!r} with the same {what} ({fmt(win)}) in every figure, or give it its own series key"
        out.append(Finding("series-identity", msg, span, hint, [r.title for rs in vals.values() for r in rs]))
    return out


def fmt(v) -> str:
    if v is True:
        return "filled"
    if v is False:
        return "open"
    if v == "":
        return "none"
    return repr(v)


def axis_items(recs: list[Rec]):
    for r in recs:
        for a in r.get("axes", []):
            for ax in ("x", "y"):
                d = a.get(ax) or {}
                yield r, a, ax, d


def quantities(spec: Spec, recs: list[Rec], medium: str) -> list[Finding]:
    groups: dict[str, dict[str, list[tuple[Rec, int]]]] = defaultdict(lambda: defaultdict(list))
    styles: dict[str, list[tuple[Rec, str, str, int]]] = defaultdict(list)
    for r, a, ax, d in axis_items(recs):
        label = " ".join((d.get("label") or "").split())
        if not label:
            continue
        st = T.unit_style(label)
        if st:
            styles[st[0]].append((r, label, st[1], a.get("line") or 0))
        q = d.get("quantity") or {}
        if not (q.get("label") or q.get("symbol")):
            continue
        name = (q.get("name") or d.get("column"), q.get("symbol"), q.get("label"), q.get("unit"))
        if r not in [x for x, _ in groups[name][label]]:
            groups[name][label].append((r, a.get("line") or 0))
    out = []
    for (name, *_), raw in groups.items():
        labels = distinct_figures(raw)
        if len(labels) < 2:
            continue
        counts = Counter({lab: len(v) for lab, v in labels.items()})
        win = majority(counts)
        parts = [f"{lab!r} in {names_list([r.title for r, _ in v])}" for lab, v in
                 sorted(labels.items(), key=lambda kv: (kv[0] != win, kv[0]))]
        losers = [(r, ln) for lab, v in labels.items() if lab != win for r, ln in v]
        syms = {tuple(T.symbols(lab)) for lab in labels}
        extra = " (symbols differ too)" if len(syms) > 1 else ""
        r0, ln0 = losers[0]
        loser_label = next(lab for lab, v in labels.items() if lab != win)
        line = spec.find(loser_label, r0.figure) or ln0
        out.append(Finding("quantity-label", f"quantity {name!r} is labeled differently across {medium} figures"
                           f"{extra}: " + "; ".join(parts), spec.span(r0.figure, line),
                           f"use {win!r} (or drop the per-figure xlabel:/ylabel: so the quantity declaration "
                           f"supplies it)", [r.title for v in labels.values() for r, _ in v]))
    if len(styles) > 1:
        counts = Counter({k: len({r.name for r, *_ in v}) for k, v in styles.items()})
        win = majority(counts, lambda k: 0 if k == "(unit)" else 1)
        for st, items in styles.items():
            if st == win:
                continue
            by_label: dict[str, list] = defaultdict(list)
            for r, label, unit, ln in items:
                by_label[label].append((r, unit, ln))
            for label, rs in by_label.items():
                r0, unit, ln = rs[0]
                line = spec.find(label, r0.figure)
                fix = []
                new = None
                if st == "[unit]" and win == "(unit)":
                    new = label[:label.rfind("[")] + "(" + unit + ")"
                if new and line:
                    fix = [{"type": "replace", "line": line, "old": f'"{label}"', "new": f'"{new}"'}]
                out.append(Finding("unit-style", f"axis label {label!r} in {names_list([r.title for r, *_ in rs])} "
                                   f"writes its unit as {st} but {counts[win]} {medium} figures use {win}",
                                   spec.span(r0.figure, line or ln),
                                   f"write {('(' + unit + ')') if win == '(unit)' else win.replace('unit', unit)}",
                                   [r.title for r, *_ in rs], fix))
    return out


def distinct_figures(labels: dict) -> dict:
    per: dict[str, set] = defaultdict(set)
    for lab, v in labels.items():
        for r, _ in v:
            per[r.figure].add(lab)
    torn = {f for f, labs in per.items() if len(labs) > 1}
    out = {}
    for lab, v in labels.items():
        keep = []
        for r, ln in v:
            if r.figure not in torn and r.figure not in [x.figure for x, _ in keep]:
                keep.append((r, ln))
        if keep:
            out[lab] = keep
    if len({r.figure for v in out.values() for r, _ in v}) < 2:
        return {}
    return out


def text_items(r: Rec):
    for leg in r.get("legends", []):
        for e in leg.get("entries", []):
            if e.get("label"):
                yield "legend label", e["label"], e
    for a in r.get("axes", []):
        for ax in ("x", "y"):
            lab = (a.get(ax) or {}).get("label")
            if lab:
                yield "axis label", lab, a
    for h in r.get("headers", []):
        if h.get("text"):
            yield "header", h["text"], h
    for n in r.get("notes", []):
        for line in n.get("lines", []):
            if line:
                yield "note", line, n


def typography(spec: Spec, recs: list[Rec], medium: str) -> list[Finding]:
    names = spec.names()
    issues: dict[tuple, list[Rec]] = defaultdict(list)
    cites: dict[str, list[tuple[Rec, str]]] = defaultdict(list)
    nucs: dict[str, list[tuple[Rec, str]]] = defaultdict(list)
    for r in recs:
        for role, s, _ in text_items(r):
            if role != "note":
                caps = T.title_words(s, names)
                if caps:
                    issues[("caps", role, s, tuple(caps))].append(r)
            for m in T.hyphen_minus(s):
                issues[("minus", role, s, m)].append(r)
            for m in T.hyphen_ranges(s):
                issues[("range", role, s, m)].append(r)
            for m in T.et_al(s):
                issues[("etal", role, s, m)].append(r)
            for c, st in T.citations(s):
                cites[st].append((r, c))
            for nuc, st in T.nuclides(s):
                nucs[st].append((r, nuc))
        for a in r.get("axes", []):
            for ax in ("x", "y"):
                for t in (a.get(ax) or {}).get("ticks", []):
                    tt = T.tick_text(t)
                    if re.match(r"^\$?-\d", tt.replace("$", "")) and not tt.startswith("$"):
                        issues[("tickminus", "tick label", ax, tt)].append(r)
    out = []
    for (rule, role, s, extra), rs in issues.items():
        rs = list(dict.fromkeys(rs))
        r0 = rs[0]
        line = spec.find(s, r0.figure) if rule != "tickminus" else None
        span = spec.span(r0.figure, line)
        figs = names_list([r.title for r in rs])
        fix = []
        if rule == "caps":
            new = T.lowered(s, list(extra))
            msg = f"{role} {s!r} in {figs} capitalizes generic word(s) {', '.join(extra)}"
            hint = f"write {new!r} (lowercase except names and proper nouns)"
            if role == "legend label" and line:
                fix = [{"type": "replace", "line": line, "old": f'"{s}"', "new": f'"{new}"'}]
        elif rule == "minus":
            msg = f"{role} {s!r} in {figs} uses a hyphen as minus sign in {extra!r}"
            hint = f"put the number in math, {'$' + extra.strip() + '$'!r}, or use a true minus sign (U+2212)"
        elif rule == "range":
            msg = f"{role} {s!r} in {figs} writes the range {extra!r} with a hyphen"
            hint = f"use an en dash (U+2013, LaTeX --): {re.sub(r'\s?-\s?', '--', extra)!r}"
        elif rule == "etal":
            msg = f"{role} {s!r} in {figs} writes {extra!r}"
            hint = "write 'et al.' (no period after et, one after al)"
        else:
            msg = f"{s}-axis tick label {extra!r} in {figs} uses a hyphen-minus"
            hint = "keep axes.unicode_minus on (house rc) or format ticks with the unicode minus"
        out.append(Finding("typography", msg, span, hint, [r.title for r in rs], fix))
    out.extend(minority("citation", "citation", cites, spec, medium))
    out.extend(minority("nuclide", "nuclide notation", nucs, spec, medium))
    out.extend(tick_decimals(spec, recs, medium))
    return out


def minority(check: str, what: str, styles: dict[str, list[tuple[Rec, str]]], spec: Spec, medium: str):
    if len(styles) < 2:
        return []
    counts = Counter({k: len(v) for k, v in styles.items()})
    win = majority(counts)
    example = styles[win][0][1]
    out = []
    for st, items in styles.items():
        if st == win:
            continue
        texts = list(dict.fromkeys(t for _, t in items))
        rs = list(dict.fromkeys(r for r, _ in items))
        line = spec.find(texts[0], rs[0].figure, quoted=False)
        out.append(Finding(check, f"{what} {', '.join(repr(t) for t in texts[:3])} in {names_list([r.title for r in rs])}"
                           f" uses {st} but most {medium} figures use {win} (e.g. {example!r})",
                           spec.span(rs[0].figure, line), f"write every {what} as {win}", [r.title for r in rs]))
    return out


def tick_decimals(spec: Spec, recs: list[Rec], medium: str) -> list[Finding]:
    groups: dict[tuple, dict[int, list[Rec]]] = defaultdict(lambda: defaultdict(list))
    for r, a, ax, d in axis_items(recs):
        q = d.get("quantity") or {}
        if not (q.get("label") or q.get("symbol")) or d.get("scale") != "linear":
            continue
        ticks = d.get("ticks") or []
        vals = [T.number_of(t) for t in ticks]
        decs = [T.decimals(t) for t in ticks]
        if len(ticks) < 2 or any(v is None for v in vals):
            continue
        steps = [abs(b - a2) for a2, b in zip(vals, vals[1:]) if b != a2]
        if not steps:
            continue
        mag = math.floor(math.log10(min(steps)) + 1e-9)
        key = (q.get("name") or d.get("column"), mag)
        dec = max(decs)
        if r not in groups[key][dec]:
            groups[key][dec].append(r)
    out = []
    for (name, mag), by in groups.items():
        if len(by) < 2:
            continue
        per = Counter(r.name for v in by.values() for r in v)
        if any(n > 1 for n in per.values()):
            continue
        counts = Counter({k: len(v) for k, v in by.items()})
        win = majority(counts, lambda k: k)
        parts = [f"{k} in {names_list([r.title for r in v])}" for k, v in sorted(by.items())]
        losers = [r for k, v in by.items() if k != win for r in v]
        out.append(Finding("tick-decimals", f"tick labels of {name!r} (step ~1e{mag}) use different decimals across "
                           f"{medium} figures: " + "; ".join(parts), spec.span(losers[0].figure),
                           f"format the {name!r} ticks with {win} decimal(s) everywhere",
                           [r.title for v in by.values() for r in v]))
    return out


def style_minority(check: str, what: str, by: dict, spec: Spec, medium: str, hint_of, min_share: float = 0.0):
    if len(by) < 2:
        return []
    counts = Counter({k: len(v) for k, v in by.items()})
    win = majority(counts)
    total = sum(counts.values())
    if counts[win] / total < min_share:
        return []
    out = []
    for k, rs in by.items():
        if k == win:
            continue
        out.append(Finding(check, f"{what} in {names_list([r.title for r in rs])} is {describe(k)} but "
                           f"{names_list([r.title for r in by[win]])} use {describe(win)} ({medium})",
                           spec.span(rs[0].figure), hint_of(win, k), [r.title for r in rs]))
    return out


def describe(k) -> str:
    if isinstance(k, tuple):
        return "/".join(str(x) for x in k)
    return str(k)


def layout(spec: Spec, recs: list[Rec], medium: str) -> list[Finding]:
    out = []
    letter_style: dict[tuple, list[Rec]] = defaultdict(list)
    corner: dict[str, list[Rec]] = defaultdict(list)
    for r in recs:
        lets = [x for x in r.get("letters", []) if not x.get("merged")]
        if lets:
            styles = {(x["format"], x["weight"], x["size"]) for x in lets}
            st = sorted(styles)[0] if len(styles) == 1 else ("mixed",)
            letter_style[st].append(r)
        if len(lets) >= 2:
            cs = {x["corner"] for x in lets}
            corner[cs.pop() if len(cs) == 1 else "mixed corners"].append(r)
    out.extend(style_minority("letters", "panel letter style (format/weight/size)", letter_style, spec, medium,
                              lambda w, k: f"draw letters as {describe(w)}: drop per-figure letter overrides and "
                                           f"set the style once in the project stylesheet"))
    out.extend(style_minority("letters", "panel letter corner policy", corner, spec, medium,
                              lambda w, k: f"put letters in the {w} corner (letters: {w}) unless data sits there",
                              min_share=0.6))
    place: dict[tuple, dict[str, list[Rec]]] = defaultdict(lambda: defaultdict(list))
    for r in recs:
        kinds = tuple(sorted(set(r.get("kinds", []))))
        where = None
        for leg in r.get("legends", []):
            if any(e.get("scope") == "figure" for e in leg.get("entries", [])):
                where = leg.get("placement")
                break
        if where and where != "unknown":
            place[kinds][where].append(r)
    for kinds, by in place.items():
        out.extend(style_minority("legend-placement", f"headline legend placement of {'+'.join(kinds)} figures",
                                  by, spec, medium,
                                  lambda w, k: f"place the legend {w} like the other figures of this kind "
                                               f"(legend: {w if w in ('above', 'below') else 'inside'})"))
    size_groups: dict[bool, list[Rec]] = defaultdict(list)
    for r in recs:
        size_groups[bool(r.get("compact"))].append(r)
    for compact, rs in size_groups.items():
        roles = sorted({k for r in rs for k in (r.get("sizes") or {})})
        for role in roles:
            by: dict[float, list[Rec]] = defaultdict(list)
            for r in rs:
                v = (r.get("sizes") or {}).get(role)
                if v is not None:
                    by[v].append(r)
            if len(by) < 2:
                continue
            counts = Counter({k: len(v) for k, v in by.items()})
            win = majority(counts)
            for v, losers in by.items():
                if v == win:
                    continue
                r0 = losers[0]
                own = spec.field_span(r0.figure, "sizes", medium)
                tag = " (compact)" if compact else ""
                declared = all(spec.declares(r.figure, "sizes", role, medium) for r in losers)
                hint = (f"remove the per-figure sizes: or move it into a project stylesheet rule" if own else
                        f"use {win}pt for {role} text like the other {medium} figures")
                if declared:
                    hint = ("declared in the spec (sizes:), so treated as intentional; move it into a project "
                            "stylesheet rule if every figure should use it")
                out.append(Finding("font-size", f"{role} text is {v}pt in {names_list([r.title for r in losers])} "
                                   f"but {win}pt in {names_list([r.title for r in by[win]])} ({medium}{tag})",
                                   own or spec.span(r0.figure), hint, [r.title for r in losers],
                                   level="info" if declared else "warning"))
    head: dict[tuple, dict[tuple, list[Rec]]] = defaultdict(lambda: defaultdict(list))
    for r in recs:
        if spec.declares(r.figure, "sizes", "header", medium):
            continue
        per: dict[int, set] = defaultdict(set)
        for h in r.get("headers", []):
            per[h.get("level", 0)].add((h.get("size"), "rule" if h.get("rule") else "no rule"))
        for level, sts in per.items():
            st = sorted(sts, key=str)[0] if len(sts) == 1 else ("mixed",)
            head[(level, bool(r.get("compact")))][st].append(r)
    for (level, compact), by in head.items():
        tag = " (compact)" if compact else ""
        out.extend(style_minority("header", f"level-{level} header style (size/rule){tag}", by, spec, medium,
                                  lambda w, k: f"draw headers as {describe(w)} like the other figures"))
    return out


def captions(spec: Spec, recs: list[Rec]) -> list[Finding]:
    out = []
    names = spec.names()
    abbr: dict[str, dict[str, list[Rec]]] = defaultdict(lambda: defaultdict(list))
    for r in recs:
        cap = (r.caption or "").strip()
        if not cap:
            continue
        line = spec.find(cap[:40], r.figure, quoted=False)
        span = spec.span(r.figure, line or (spec.field_span(r.figure, "caption").line
                                             if spec.field_span(r.figure, "caption") else None))
        body = T.plain(cap).strip()
        if body and body[0].isalpha() and body[0].islower():
            out.append(Finding("caption", f"caption of {r.figure} starts lowercase: {cap[:50]!r}", span,
                               "start the caption with a capital letter (sentence case)", [r.figure]))
        if not re.search(r"[.!?]\)?$", cap.rstrip("$ ")) and not cap.rstrip().endswith("$."):
            out.append(Finding("caption", f"caption of {r.figure} does not end with a period: ...{cap[-40:]!r}",
                               span, "end the caption with a period", [r.figure]))
        sentences = re.split(r"(?<=[.!?:;])\s+", cap)
        caps = []
        for s in sentences:
            words = T.title_words(s, names)
            body_s = T.plain(s).lstrip(" ($([")
            first = re.match(r"[A-Za-z]+", body_s)
            if first and words and words[0] == first.group(0):
                words = words[1:]
            caps.extend(words)
        if len(caps) >= 2:
            out.append(Finding("caption", f"caption of {r.figure} uses Title Case for generic words "
                               f"{', '.join(dict.fromkeys(caps))}", span,
                               "write captions in sentence case", [r.figure]))
        for group, form in T.abbreviations(cap):
            if r not in abbr[group][form]:
                abbr[group][form].append(r)
    for group, by in abbr.items():
        if len(by) < 2:
            continue
        counts = Counter({k: len(v) for k, v in by.items()})
        win = majority(counts)
        for form, rs in by.items():
            if form == win:
                continue
            out.append(Finding("caption", f"captions of {names_list([r.figure for r in rs])} write {group} as "
                               f"{form!r} but {names_list([r.figure for r in by[win]])} use {win!r}",
                               spec.span(rs[0].figure, spec.field_span(rs[0].figure, "caption").line
                                         if spec.field_span(rs[0].figure, "caption") else None),
                               f"write {win!r} in every caption", [r.figure for r in rs]))
    return out


PER_MEDIUM = (legend_order, series_identity, quantities, typography, layout)
