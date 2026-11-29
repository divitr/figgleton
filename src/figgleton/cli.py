from __future__ import annotations

import argparse
import json
import sys

from .types import MEDIA, media_list

NAME = "figglesticks"


def fail(message: str, code: int = 1) -> int:
    print(f"{NAME}: {message}", file=sys.stderr)
    return code


def headline(diags, stream=None) -> None:
    first = next((d for d in diags if d.level == "error"), None)
    if first is not None:
        print(f"{NAME}: {first.message}", file=stream or sys.stderr)


def emit(diags, as_json: bool = False) -> None:
    if as_json:
        headline(diags)
        print(json.dumps([d.as_dict() for d in diags], indent=1))
        return
    headline(diags)
    for d in diags:
        print(d.format(), file=sys.stderr)


def media_arg(args, project) -> tuple[str, ...]:
    return media_list(getattr(args, "media", None)) or project.media


def shown(path) -> str:
    import os
    try:
        rel = os.path.relpath(path)
    except ValueError:
        rel = str(path)
    if rel.startswith(".." + os.sep + ".."):
        rel = str(path)
    return rel.rstrip("/") + "/"


def cmd_init(args) -> int:
    from .build.project import init
    made = init(args.path)
    for p in made:
        print(f"created {p}")
    if not made:
        print("already scaffolded")
    return 0


def cmd_build(args) -> int:
    from .build.engine import build, final
    from .build.project import open_project
    project = open_project(args.path)
    only = [x.strip() for x in args.only.split(",")] if args.only else None
    res = build(project, media_arg(args, project), only, force=args.force, jobs=args.jobs)
    diags = list(res.diagnostics)
    if args.final:
        diags.extend(final(project))
    emit(diags)
    print(f"built {len(res.built)}, cached {len(res.skipped)}, failed {len(res.failed)} -> {shown(project.out)}",
          file=sys.stderr)
    return 0 if not any(d.level == "error" for d in diags) else 1


def cmd_watch(args) -> int:
    media = media_list(args.media) or None
    if getattr(args, "serve", False):
        from .preview.server import serve
        return serve(args.path, args.host, args.port, media, watch=True, jobs=args.jobs, polling=args.poll,
                     open_browser=args.open)
    from .build.watch import watch
    watch(args.path, media, jobs=args.jobs, polling=args.poll)
    return 0


def cmd_preview(args) -> int:
    from .preview.server import serve
    media = media_list(args.media) or None
    return serve(args.path, args.host, args.port, media, build_first=not args.no_build, watch=args.watch,
                 jobs=args.jobs, polling=args.poll, open_browser=args.open)


def free_port(host: str, start: int, tries: int = 20) -> int:
    import socket
    for port in range(start, start + tries):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind((host, port))
            except OSError:
                continue
            return port
    return start


def cmd_dev(args) -> int:
    return cmd_studio(args)


def cmd_studio(args) -> int:
    from .studio.server import serve
    return serve(args.path, args.port, args.media, open_browser=not args.no_open, jobs=args.jobs,
                 polling=args.poll)


def cmd_compare(args) -> int:
    import importlib.util
    from pathlib import Path
    base = Path(args.path).resolve()
    cands = [base.parent / "compare.py", base / "compare.py", Path.cwd() / "parity" / "compare.py"]
    script = next((c for c in cands if c.exists()), None)
    if script is None:
        return fail(f"no parity/compare.py near {base}", 2)
    spec = importlib.util.spec_from_file_location("figgleton_parity_compare", script)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    argv = [str(base)] + (["--build"] if args.build else []) + (["--no-sheets"] if args.no_sheets else [])
    argv += ["--no-squash"] if getattr(args, "no_squash", False) else []
    if args.only:
        argv += ["--only", args.only]
    return mod.main(argv)


def cmd_data(args) -> int:
    from .build.project import open_project
    from .data.store import catalog
    project = open_project(args.path)
    cat = catalog(project.data)
    if args.json:
        print(json.dumps(cat, indent=1))
    else:
        for name, d in cat.items():
            print(f"{name} ({d['rows']} rows)")
            for c, m in d["columns"].items():
                print(f"  {c}: {m.get('role', 'value')} {m.get('dtype', '')}")
    return 0


def cmd_kinds(args) -> int:
    from contextlib import nullcontext
    from .kinds import load_all, names
    load_all()
    scope = nullcontext()
    if getattr(args, "path", None) is not None or project_here():
        from .build.project import open_project
        scope = open_project(getattr(args, "path", None)).using()
    with scope:
        for n in names():
            print(n)
    return 0


def project_here() -> bool:
    from .build.project import locate
    try:
        locate(None)
        return True
    except FileNotFoundError:
        return False


def cmd_help(args) -> int:
    from .kinds import load_all
    from .kinds.base import lookup, names
    from .spec.diagnostics import suggest
    load_all()
    from contextlib import nullcontext
    scope = nullcontext()
    if project_here():
        from .build.project import open_project
        scope = open_project(None).using()
    with scope:
        return show_kind(args, lookup, names, suggest)


def show_kind(args, lookup, names, suggest) -> int:
    kind, defaults = lookup(args.kind)
    if kind is None:
        hint = suggest(args.kind, names())
        return fail(f"unknown kind {args.kind!r}" + (f" ({hint})" if hint else ""))
    title = kind.name if kind.name == args.kind else f"{args.kind} (alias of {kind.name} {defaults})"
    print(title)
    own = {f.name for f in kind.fields}
    for name, f in sorted(kind.field_specs().items(), key=lambda kv: (kv[0] not in own, kv[0])):
        tags = [t for t, on in (("keyed", f.keyed), ("multi", f.multi), ("kind", name in own)) if on]
        parse = getattr(f.parse, "__name__", "text")
        default = "" if f.default is None else f" = {f.default!r}"
        print(f"  {name}: {parse}{default}" + (f"  [{', '.join(tags)}]" if tags else ""))
    return 0


def cmd_check(args) -> int:
    from .build.project import open_project
    from .kinds import load_all
    from .spec.resolve import resolve
    from .build.engine import tidy
    load_all()
    project = open_project(args.path)
    diags = list(project.diagnostics)
    with project.using():
        check_media(project, args, diags, resolve)
    diags = tidy(diags)
    if args.json:
        emit(diags, True)
    else:
        headline(diags, sys.stdout)
        for d in diags:
            print(d.format())
    return 1 if any(d.level == "error" for d in diags) else 0


def cmd_lint(args) -> int:
    from .build.project import open_project
    from .lint import lint_project
    project = open_project(args.path)
    media = media_arg(args, project)
    built = [m for m in media if any((project.out / m).glob("*.json"))]
    if not built:
        return fail(f"nothing built under {shown(project.out)}; run `fig build` first", 2)
    findings = lint_project(project, tuple(built))
    if args.fix:
        from .lint.fix import fix
        patch, applied = fix(project.spec_path, findings)
        if patch:
            print(patch)
            print(f"fixed {len(applied)}; backup {project.spec_path}.bak", file=sys.stderr)
        else:
            print("no safe fixes", file=sys.stderr)
    if args.json:
        print(json.dumps([f.as_dict() for f in findings], indent=1))
    else:
        for f in findings:
            print(f.diagnostic().format())
        fixable = sum(1 for f in findings if f.fix)
        print(f"{len(findings)} findings ({', '.join(built)})"
              + (f", {fixable} fixable with --fix" if fixable and not args.fix else ""), file=sys.stderr)
    return 0


def check_media(project, args, diags, resolve) -> None:
    for medium in media_arg(args, project):
        for spec in project.spec.figures:
            try:
                _, ds = resolve(project.spec, spec, medium, project.data)
            except Exception as exc:
                from .types import error
                ds = [error(f"{spec.id} ({medium}): {type(exc).__name__}: {exc}", spec.span)]
            diags.extend(ds)


def cmd_why(args) -> int:
    from .build.engine import explain
    from .build.project import open_project
    from .spec.diagnostics import suggest
    project = open_project(args.path)
    media = media_list(args.media) or project.media
    info = explain(project, args.figure, media)
    if not info:
        hint = suggest(args.figure, [f.id for f in project.spec.figures])
        return fail(f"no figure {args.figure!r}" + (f" ({hint})" if hint else ""))
    if args.json:
        print(json.dumps(info, indent=1, default=str))
        return 0
    print(f"figure {info['figure']}  (figgleton {info['figgleton']}, style {info['style']})")
    print(f"spec {info['file']}  hash {info['spec_hash']}")
    for n, line in info["spec"]:
        print(f"  {n:4d} | {line}")
    print("data")
    for k, v in info["data"].items() or [("(none)", "")]:
        print(f"  {k}  {v}")
    if info["sources"]:
        print("sources")
        for k, v in info["sources"].items():
            print(f"  {k}  {v}")
    print("outputs")
    for row in info["outputs"]:
        print(f"  {row['key']}  {row['state']}  hash {row['hash']}" + (f"  git {row['git'][:10]}" if row["git"] else ""))
        for f in row["files"]:
            print(f"    {f}")
    return 0


def scaffold(ds, kind: str) -> str:
    skip = {"err", "flag", "text", "series"}
    cols = [c for c in ds.columns if ds.column_meta(c).role not in skip and c != ds.series_column()]
    keys = [c for c in cols if ds.column_meta(c).role == "key"]
    values = [c for c in cols if ds.column_meta(c).role == "value"]
    with_q = [c for c in values if ds.column_meta(c).quantity is not None] or values
    x = with_q[0] if with_q else (keys[0] if keys else "x")
    ys = [c for c in with_q if c != x][:3] or [c for c in values if c != x][:1] or ["y"]
    lines = [f"fig {ds.name} [wide]:", f"  {kind} {ds.name}: {x} -> {', '.join(ys)}"]
    by = ds.series_column()
    if by:
        lines.append(f"    by: {by}")
    return "\n".join(lines) + "\n"


def cmd_new(args) -> int:
    from .build.project import open_project
    from .data.store import find, load, names
    from .kinds import load_all
    from .kinds.base import lookup
    from .kinds.base import names as kind_names
    from .spec.diagnostics import suggest
    load_all()
    if lookup(args.kind)[0] is None:
        hint = suggest(args.kind, kind_names())
        return fail(f"unknown kind {args.kind!r}" + (f" ({hint})" if hint else ""))
    project = open_project(args.path)
    if find(args.data, project.data) is None:
        hint = suggest(args.data, names(project.data))
        return fail(f"no dataset {args.data!r} in {project.data}" + (f" ({hint})" if hint else ""))
    text = scaffold(load(args.data, project.data), args.kind)
    if args.append:
        with open(project.spec_path, "a", encoding="utf-8") as fh:
            fh.write("\n" + text)
        print(f"appended -> {project.spec_path}", file=sys.stderr)
    print(text, end="")
    return 0


def cmd_upgrade(args) -> int:
    from .build.engine import plan_jobs
    from .build.project import open_project, repin
    from .build.provenance import load_manifest
    from .style.house import VERSIONS
    project = open_project(args.path)
    target = args.to or VERSIONS[-1]
    if target not in VERSIONS:
        return fail(f"unknown house style {target!r} (known: {', '.join(VERSIONS)})")
    current = project.style
    entries = load_manifest(project.out)["entries"]
    if current == target:
        print(f"already pinned to {target}")
        for p in [] if args.dry_run else repin(project, target):
            print(f"rewrote {p}")
        return 0
    changed = sorted({j.figure for j in plan_jobs(project, project.media, style=target)
                      if entries.get(j.key, {}).get("hash") != j.hash})
    print(f"style {current} -> {target}; changes:")
    for fid in changed:
        print(f"  {fid}")
    if args.dry_run:
        return 0
    for p in repin(project, target):
        print(f"rewrote {p}")
    return 0


def cmd_style(args) -> int:
    from .build.project import open_project
    from .style import tokens
    from .style.house import CURRENT
    from .style.palettes import PALETTES
    project = open_project(args.path)
    errs = [d for d in project.diagnostics if d.level == "error" and d.span and d.span.file.endswith(".py")]
    emit(errs)
    sheet = project.stylesheet
    pal, source = project.palette_choice
    line = f"palette {pal} (from {source}; built in: {', '.join(PALETTES)})"
    if sheet is None:
        if args.json:
            print(json.dumps({"house": project.style, "palette": pal, "palette_source": source}, indent=1))
            return 1 if errs else 0
        print(f"house {project.style} (no stylesheet; add figs/style.py to customise)")
        print(line)
        return 1 if errs else 0
    info = sheet.describe()
    info.update({"palette": pal, "palette_source": source})
    if args.json:
        print(json.dumps(info, indent=1, default=str))
        return 0
    print(" -> ".join(info["chain"]))
    print(f"hash {info['hash']}  base {sheet.base}  (house current {CURRENT})")
    if info["palette_layers"]:
        line += f"; stylesheet pins {', '.join(info['palette_layers'])}"
    print(line)
    with project.using():
        rows = [("tokens", [f"{k} = {v}" for k, v in info["tokens"].items()]),
                ("roles", [f"{k}: " + ", ".join(f"{a}={b}" for a, b in v.items()) for k, v in info["roles"].items()]),
                ("series", [f"{k} = {v['role']}" + (f" {v['label']!r}" if v.get("label") else "")
                            for k, v in info["series"].items()]),
                ("sizes", [f"{k} = {v}" for k, v in info["sizes"].items()]),
                ("weights", [f"{k} = {v}" for k, v in info["weights"].items()]),
                ("venues", info["venues"]),
                ("glyphs", info["glyphs"]),
                ("stages", info["stages"]),
                ("kinds", info["kinds"]),
                ("raw overrides", info["raw"])]
        stages = sorted(tokens.STAGES)
    for title, items in rows:
        if items:
            print(f"{title}:")
            for it in items:
                print(f"  {it}")
    print(f"stage hues in scope: {', '.join(stages)}")
    return 1 if errs else 0


def cmd_lsp(args) -> int:
    from .lsp.server import main as lsp_main
    return lsp_main()


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="fig")
    sub = p.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("init", help="scaffold figs/ with project.figs, figgleton.toml, data/")
    i.add_argument("path", nargs="?")
    i.set_defaults(fn=cmd_init)
    b = sub.add_parser("build", help="render figures (incremental)")
    b.add_argument("path", nargs="?")
    b.add_argument("--media", default=None, help=",".join(MEDIA) + " (site = web)")
    b.add_argument("--only", default=None)
    b.add_argument("--final", action="store_true")
    b.add_argument("--force", action="store_true")
    b.add_argument("--jobs", "-j", type=int, default=None)
    b.set_defaults(fn=cmd_build)
    w = sub.add_parser("watch", help="rebuild affected figures on change")
    w.add_argument("path", nargs="?")
    w.add_argument("--media", default=None)
    w.add_argument("--jobs", "-j", type=int, default=None)
    w.add_argument("--poll", action="store_true")
    w.add_argument("--serve", action="store_true", help="also serve the live preview page")
    w.add_argument("--host", default="127.0.0.1")
    w.add_argument("--port", type=int, default=8765)
    w.add_argument("--open", action="store_true")
    w.set_defaults(fn=cmd_watch)
    v = sub.add_parser("preview", help="serve a live draft page of every figure at true size")
    v.add_argument("path", nargs="?")
    v.add_argument("--media", default=None)
    v.add_argument("--host", default="127.0.0.1")
    v.add_argument("--port", type=int, default=8765)
    v.add_argument("--jobs", "-j", type=int, default=None)
    v.add_argument("--no-build", action="store_true")
    v.add_argument("--watch", action="store_true", help="rebuild affected figures on change")
    v.add_argument("--poll", action="store_true")
    v.add_argument("--open", action="store_true")
    v.set_defaults(fn=cmd_preview)
    for name, text in (("studio", "browser studio: edit specs, data, scripts; live rebuild (Ctrl-C stops)"),
                       ("dev", "same as fig studio")):
        dv = sub.add_parser(name, help=text)
        dv.add_argument("path", nargs="?")
        dv.add_argument("--media", default=None, help="media to rebuild, e.g. paper,slides,web")
        dv.add_argument("--port", type=int, default=8765)
        dv.add_argument("--jobs", "-j", type=int, default=None)
        dv.add_argument("--poll", action="store_true")
        dv.add_argument("--no-open", action="store_true")
        dv.set_defaults(fn=cmd_studio)
    cm = sub.add_parser("compare", help="side-by-side parity sheets against the original figures")
    cm.add_argument("path")
    cm.add_argument("--build", action="store_true", help="build paper,slides first")
    cm.add_argument("--only", default=None)
    cm.add_argument("--no-sheets", action="store_true")
    cm.add_argument("--no-squash", action="store_true")
    cm.set_defaults(fn=cmd_compare)
    c = sub.add_parser("check", help="parse + resolve without rendering")
    c.add_argument("path", nargs="?")
    c.add_argument("--media", default=None)
    c.add_argument("--json", action="store_true")
    c.set_defaults(fn=cmd_check)
    lt = sub.add_parser("lint", help="cross-figure consistency checks over the built figures")
    lt.add_argument("path", nargs="?")
    lt.add_argument("--media", default=None)
    lt.add_argument("--json", action="store_true")
    lt.add_argument("--fix", action="store_true", help="apply safe fixes to the spec (diff shown, .bak written)")
    lt.set_defaults(fn=cmd_lint)
    y = sub.add_parser("why", help="show spec, data digests and outputs of one figure")
    y.add_argument("figure")
    y.add_argument("path", nargs="?")
    y.add_argument("--media", default=None)
    y.add_argument("--json", action="store_true")
    y.set_defaults(fn=cmd_why)
    d = sub.add_parser("data", help="list datasets")
    d.add_argument("path", nargs="?")
    d.add_argument("--json", action="store_true")
    d.set_defaults(fn=cmd_data)
    n = sub.add_parser("new", help="scaffold a figure block from a dataset")
    n.add_argument("kind")
    n.add_argument("--data", required=True)
    n.add_argument("--path", default=None)
    n.add_argument("--append", action="store_true")
    n.set_defaults(fn=cmd_new)
    k = sub.add_parser("kinds", help="list kinds")
    k.add_argument("path", nargs="?")
    k.set_defaults(fn=cmd_kinds)
    h = sub.add_parser("help", help="fields of a kind")
    h.add_argument("kind")
    h.set_defaults(fn=cmd_help)
    u = sub.add_parser("upgrade", help="repin the house style version")
    u.add_argument("path", nargs="?")
    u.add_argument("--to", default=None)
    u.add_argument("--dry-run", action="store_true")
    u.set_defaults(fn=cmd_upgrade)
    st = sub.add_parser("style", help="show the stylesheet chain, tokens, roles, glyphs and kinds")
    st.add_argument("path", nargs="?")
    st.add_argument("--json", action="store_true")
    st.set_defaults(fn=cmd_style)
    ls = sub.add_parser("lsp", help="language server on stdio (editor support)")
    ls.add_argument("--stdio", action="store_true")
    ls.set_defaults(fn=cmd_lsp)
    return p


class Ascii:
    def __init__(self, stream) -> None:
        self.stream = stream

    def write(self, text: str) -> int:
        from .types import ascii_text
        return self.stream.write(ascii_text(text))

    def __getattr__(self, name: str):
        return getattr(self.stream, name)


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    if args.fn is cmd_lsp:
        return args.fn(args)
    out, err = sys.stdout, sys.stderr
    sys.stdout, sys.stderr = Ascii(out), Ascii(err)
    try:
        return args.fn(args)
    except FileNotFoundError as exc:
        return fail(str(exc), 2)
    finally:
        sys.stdout, sys.stderr = out, err


if __name__ == "__main__":
    raise SystemExit(main())
