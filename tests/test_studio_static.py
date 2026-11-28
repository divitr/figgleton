import json
import re
import shutil
import subprocess
import threading
import urllib.error
import urllib.request
from html.parser import HTMLParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[1] / "src" / "figgleton" / "studio" / "static"
TOKEN = "test-token-123"

KEY_IDS = [
    "figure-list", "figure-filter", "new-figure", "spec-editor", "spec-save", "spec-dirty", "spec-diagnostics",
    "dataset-tabs", "data-table", "data-filter", "columns-table", "meta-save", "attrs-list", "used-by",
    "qp-kind", "qp-x", "qp-y", "qp-by", "qp-preview", "qp-copy", "qp-add", "render-img", "media-toggle",
    "fit-toggle", "stepper", "downloads", "render-diagnostics", "provenance", "caption", "file-list",
    "run-btn", "stop-btn", "console", "wizard", "wz-kind", "wz-dataset", "rebuilt-note", "conflict",
    "oops", "project-diags", "delete-figure",
]

FIGURE = {
    "id": "demo", "text": "fig demo:\n  xy data: x -> y\n", "start_line": 3, "end_line": 4,
    "datasets": ["data"], "caption": "a demo",
    "outputs": {"paper": {"png": "/out/paper/demo.png", "pdf": "/out/paper/demo.pdf", "width_in": 3.0,
                          "height_in": 2.0, "steps": []}},
    "layout": {}, "diagnostics": [{"level": "warning", "message": "w", "line": 4, "col": 2, "hint": None}],
    "provenance": {"spec_hash": "abc", "data": {"data": "d1"}, "figgleton": "1", "style": "2026.2", "git": None},
}

PROJECT = {
    "name": "demo", "root": "/tmp/demo", "style": "2026.2", "styles": ["2026.2"], "venues": {},
    "media": ["paper"], "stamp": 1,
    "figures": [{"id": "demo", "flags": [], "kinds": ["xy"], "datasets": ["data"], "ok": True, "warnings": 1,
                 "errors": 0, "caption": "a demo", "line": 3}],
    "datasets": [{"name": "data", "rows": 2, "columns": 2}],
    "files": {"spec": "figs/project.figs", "style": None, "toml": None, "scripts": ["make.py"]},
}

DATA = {
    "name": "data", "rows_total": 2, "rows": [{"x": 1, "y": 2.5}, {"x": 2, "y": None}],
    "columns": [{"name": "x", "dtype": "int64", "role": "key"}, {"name": "y", "dtype": "float64", "role": "value",
                                                               "symbol": "$y$", "unit": "MeV"}],
    "attrs": {"note": "hi"}, "source": "make.py", "digest": "d1", "used_by": ["demo"],
}


class Stub(BaseHTTPRequestHandler):
    def log_message(self, *args):
        return None

    def reply(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def api(self, method):
        if self.headers.get("X-Fig-Token") != TOKEN:
            return self.reply(403, b'{"error": "bad token"}', "application/json")
        route = self.path.split("?")[0]
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}") if n else {}
        table = {
            ("GET", "/api/project"): PROJECT,
            ("GET", "/api/kinds"): [{"name": "xy", "aliases": ["line"], "fields": [{"name": "x", "keyed": False,
                                                                                  "multi": False, "doc": ""}]}],
            ("GET", "/api/figure/demo"): FIGURE,
            ("PUT", "/api/figure/demo"): dict(FIGURE, ok=True, text=body.get("text", "")),
            ("GET", "/api/data/data"): DATA,
            ("GET", "/api/file"): {"path": "figs/project.figs", "text": "style: 2026.2\n", "mtime": 1.0},
            ("PUT", "/api/file"): {"ok": True, "diagnostics": []},
            ("POST", "/api/run"): {"started": True},
            ("POST", "/api/quickplot"): {"png": "data:image/png;base64,", "spec_text": "fig q:\n", "diagnostics": []},
        }
        got = table.get((method, route))
        if got is None:
            return self.reply(404, b'{"error": "no route"}', "application/json")
        return self.reply(200, json.dumps(got).encode(), "application/json")

    def do_GET(self):
        route = self.path.split("?")[0]
        if route.startswith("/api/"):
            return self.api("GET")
        if route == "/":
            html = (STATIC / "index.html").read_text()
            tag = "<script>window.FIG_TOKEN = %s;</script>" % json.dumps(TOKEN)
            html = html.replace("<head>", "<head>" + tag, 1)
            return self.reply(200, html.encode(), "text/html; charset=utf-8")
        if route.startswith("/static/"):
            p = STATIC / route[len("/static/"):]
            if p.is_file():
                ctype = {".js": "text/javascript", ".css": "text/css"}.get(p.suffix, "text/plain")
                return self.reply(200, p.read_bytes(), ctype)
        return self.reply(404, b"not found", "text/plain")

    def do_PUT(self):
        self.api("PUT")

    def do_POST(self):
        self.api("POST")


@pytest.fixture(scope="module")
def server():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield "http://127.0.0.1:%d" % srv.server_address[1]
    srv.shutdown()
    srv.server_close()


def get(url, token=None, method="GET", body=None):
    headers = {"X-Fig-Token": token} if token else {}
    data = json.dumps(body).encode() if body is not None else None
    if data:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=5) as r:
        return r.status, r.headers.get("Content-Type"), r.read()


class Ids(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = []
        self.srcs = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "id" in a:
            self.ids.append(a["id"])
        for k in ("src", "href"):
            if tag in ("script", "link") and a.get(k):
                self.srcs.append(a[k])


def parsed():
    p = Ids()
    p.feed((STATIC / "index.html").read_text())
    return p


def test_static_files_present_and_ascii():
    for name in ("index.html", "studio.css", "studio.js", "editor.js"):
        p = STATIC / name
        assert p.is_file(), name
        assert all(b < 128 for b in p.read_bytes()), name


def test_served_text_is_plain_ascii():
    for name in ("index.html", "studio.css", "studio.js", "editor.js"):
        text = (STATIC / name).read_text()
        ents = set(re.findall(r"&(#?\w+);", text)) - {"lt", "gt", "amp", "quot", "apos", "#39"}
        assert not ents, (name, ents)
        big = [m for m in re.findall(r"\\u([0-9a-fA-F]{4})", text) if int(m, 16) > 0x7E]
        assert not big, (name, big)
        css = [m for m in re.findall(r'content:\s*"\\([0-9a-fA-F]+)', text) if int(m, 16) > 0x7E]
        assert not css, (name, css)


def test_copy_is_terse():
    html = (STATIC / "index.html").read_text()
    assert "class=\"note\">" not in html.replace('id="size-note" class="note">', "").replace(
        'id="wz-kind-doc" class="note">', "")
    for label in re.findall(r"<button[^>]*>([^<]*)</button>", html):
        assert len(label.split()) <= 1, label
    assert ">web light<" not in html and ">site<" not in html
    js = (STATIC / "studio.js").read_text()
    assert '"figglesticks"' in js
    assert "ruler" not in js and "css inches" not in js


def test_no_external_resources():
    p = parsed()
    assert p.srcs and all(s.startswith("/static/") for s in p.srcs), p.srcs
    for s in p.srcs:
        assert (STATIC / s[len("/static/"):]).is_file(), s
    for name in ("index.html", "studio.css", "studio.js", "editor.js"):
        text = (STATIC / name).read_text()
        assert not re.search(r"https?://(?!127\.0\.0\.1)", text.replace("http://www.w3.org", "")), name


def test_key_ids_unique_and_present():
    ids = parsed().ids
    assert len(ids) == len(set(ids)), [i for i in ids if ids.count(i) > 1]
    missing = [i for i in KEY_IDS if i not in ids]
    assert not missing, missing


def test_js_ids_exist_in_html():
    ids = set(parsed().ids)
    used = set(re.findall(r'byId\("([\w-]+)"\)', (STATIC / "studio.js").read_text()))
    assert used, "no byId calls found"
    assert not (used - ids), sorted(used - ids)


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_js_syntax():
    for name in ("editor.js", "studio.js"):
        r = subprocess.run(["node", "--check", str(STATIC / name)], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr


def test_page_and_assets_served(server):
    status, ctype, body = get(server + "/")
    assert status == 200 and "text/html" in ctype
    html = body.decode()
    assert "window.FIG_TOKEN" in html and 'id="spec-editor"' in html
    for path in ("/static/studio.js", "/static/editor.js", "/static/studio.css"):
        status, _, body = get(server + path)
        assert status == 200 and body


def test_stub_api_contract(server):
    with pytest.raises(urllib.error.HTTPError) as exc:
        get(server + "/api/project")
    assert exc.value.code == 403
    _, _, body = get(server + "/api/project", TOKEN)
    proj = json.loads(body)
    assert proj["figures"][0]["id"] == "demo"
    _, _, body = get(server + "/api/figure/demo", TOKEN, "PUT", {"text": "fig demo:\n"})
    assert json.loads(body)["ok"] is True
    _, _, body = get(server + "/api/data/data?offset=0&limit=100", TOKEN)
    assert json.loads(body)["rows_total"] == 2


def test_js_uses_token_header_and_contract_routes():
    js = (STATIC / "studio.js").read_text()
    assert '"X-Fig-Token"' in js and "window.FIG_TOKEN" in js
    for route in ("/api/project", "/api/kinds", "/api/figure", "/api/file?path=", "/api/data/", "/meta",
                  "/api/run", "/api/run/stop", "/api/quickplot", "/events"):
        assert route in js, route
    for event in ('"build"', '"run"', '"runend"', '"files"'):
        assert "addEventListener(" + event in js, event


DOM_HARNESS = r"""
const fs = require("fs");
const path = require("path");
const vm = require("vm");
const staticDir = process.argv[2];
const VOID = new Set(["meta", "link", "input", "br", "img", "hr"]);
const all = [];
class CL {
  constructor(el) { this.el = el; }
  get set() { return new Set((this.el.className || "").split(/\s+/).filter(Boolean)); }
  add(c) { const s = this.set; s.add(c); this.el.className = [...s].join(" "); }
  remove(c) { const s = this.set; s.delete(c); this.el.className = [...s].join(" "); }
  toggle(c, on) { if (on === undefined) on = !this.set.has(c); if (on) this.add(c); else this.remove(c); return on; }
  contains(c) { return this.set.has(c); }
}
class St { setProperty(k, v) { this[k] = v; } getPropertyValue(k) { return this[k] || ""; } }
class El {
  constructor(tag) {
    this.tag = tag; this.tagName = tag.toUpperCase(); this.attrs = {}; this.childNodes = []; this.className = "";
    this.style = new St(); this.classList = new CL(this); this.listeners = {}; this.hidden = false; this.value = "";
    this.checked = false; this.disabled = false; this.scrollTop = 0; this.scrollLeft = 0; this.parentNode = null;
    all.push(this);
  }
  setAttribute(k, v) {
    this.attrs[k] = String(v);
    if (k === "class") this.className = v;
    if (k === "hidden") this.hidden = true;
    if (k === "value") this.value = v;
    if (k === "style") String(v).split(";").forEach(d => { const i = d.indexOf(":"); if (i > 0) this.style[d.slice(0, i).trim()] = d.slice(i + 1).trim(); });
  }
  getAttribute(k) { return k === "class" ? this.className : (k in this.attrs ? this.attrs[k] : null); }
  removeAttribute(k) { delete this.attrs[k]; }
  addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); }
  dispatchEvent(ev) { (this.listeners[ev.type] || []).forEach(f => f(ev)); return true; }
  fire(t, extra) {
    const ev = Object.assign({ type: t, target: this, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; } }, extra || {});
    let el = this;
    while (el) { (el.listeners[t] || []).forEach(f => f(ev)); el = el.parentNode; }
    return ev;
  }
  appendChild(c) { if (c.parentNode) c.parentNode.removeChild(c); this.childNodes.push(c); c.parentNode = this; return c; }
  removeChild(c) { this.childNodes = this.childNodes.filter(x => x !== c); c.parentNode = null; return c; }
  get firstChild() { return this.childNodes[0] || null; }
  get children() { return this.childNodes.filter(c => c instanceof El); }
  set textContent(t) { this.childNodes = [new Tx(String(t))]; }
  get textContent() { return this.childNodes.map(c => c.textContent).join(""); }
  set innerHTML(h) { this._html = h; this.childNodes = []; if (/class="ed-/.test(h)) parse(this, h); }
  get innerHTML() { return this._html || ""; }
  set title(v) { this.attrs.title = v; }
  get title() { return this.attrs.title || ""; }
  set src(v) { this.attrs.src = v; }
  get src() { return this.attrs.src || ""; }
  set alt(v) { this.attrs.alt = v; }
  get alt() { return this.attrs.alt || ""; }
  focus() {} select() {} close() { this.open = false; } showModal() { this.open = true; }
  setSelectionRange() {} setRangeText() {}
  getBoundingClientRect() { return { top: 0, left: 0, height: 800, width: 600 }; }
  *walk() { for (const c of this.children) { yield c; yield* c.walk(); } }
  matches(sel) {
    const m = /^([a-z]*)((?:\.[\w-]+)*)(?:\[([\w-]+)\])?$/.exec(sel);
    if (m[1] && this.tag !== m[1]) return false;
    for (const c of (m[2] || "").split(".").filter(Boolean)) if (!this.classList.contains(c)) return false;
    if (m[3] && !(m[3] in this.attrs)) return false;
    return true;
  }
  querySelectorAll(sel) { return [...this.walk()].filter(e => e.matches(sel)); }
  querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
}
class Tx { constructor(t) { this.textContent = t; } }
function parse(root, html) {
  const re = /<!--[\s\S]*?-->|<!doctype[^>]*>|<\/([a-z0-9]+)\s*>|<([a-z0-9]+)((?:\s+[^\s=>]+(?:="[^"]*")?)*)\s*\/?>|([^<]+)/gi;
  const stack = [root];
  let m;
  while ((m = re.exec(html))) {
    if (m[1]) { while (stack.length > 1 && stack.pop().tag !== m[1].toLowerCase()); }
    else if (m[2]) {
      const el = new El(m[2].toLowerCase());
      const ar = /([^\s=]+)(?:="([^"]*)")?/g;
      let a;
      while ((a = ar.exec(m[3] || ""))) el.setAttribute(a[1], a[2] === undefined ? "" : a[2].replace(/&amp;/g, "&"));
      stack[stack.length - 1].appendChild(el);
      if (!VOID.has(el.tag) && !/\/>$/.test(m[0])) stack.push(el);
    } else if (m[4] && m[4].trim()) stack[stack.length - 1].appendChild(new Tx(m[4]));
  }
}
const docRoot = new El("html");
parse(docRoot, fs.readFileSync(path.join(staticDir, "index.html"), "utf8"));
const body = docRoot.querySelector("body");
function attached(e) { while (e) { if (e === docRoot) return true; e = e.parentNode; } return false; }
global.document = {
  body, documentElement: docRoot, title: "",
  getElementById(id) { return all.find(e => e.attrs.id === id && attached(e)) || null; },
  createElement(t) { return new El(t); }, createTextNode(t) { return new Tx(t); },
  querySelector(s) { return docRoot.querySelector(s); },
  addEventListener(t, f) { body.addEventListener(t, f); }, execCommand() { return false; }
};
global.window = global;
global.FIG_TOKEN = "tok";
global.location = { hash: "", href: "http://127.0.0.1/" };
global.history = { replaceState() {} };
global.localStorage = { getItem() { return null; }, setItem() {} };
global.getComputedStyle = () => ({ lineHeight: "19px", paddingLeft: "12px", paddingTop: "8px" });
global.requestAnimationFrame = f => setTimeout(f, 0);
global.Image = class { set src(v) { setTimeout(() => this.onload && this.onload(), 1); } };
global.Event = class { constructor(t) { this.type = t; } };
global.confirm = () => true;
Object.defineProperty(global, "navigator", { value: { platform: "MacIntel" }, configurable: true });
global.EventSource = class { addEventListener() {} };
global.addEventListener = () => {};
global.innerWidth = 1500;
const FIGURE = { id: "demo", text: "fig demo:\n  xy data: x -> y\n    glyph: g_S1 at 0.5, 0.5\n", start_line: 3, end_line: 5,
  datasets: ["data"], outputs: {}, layout: {}, diagnostics: [], provenance: {} };
const PROJECT = { name: "demo", figures: [{ id: "demo", kinds: ["xy"], datasets: ["data"], flags: [] }],
  datasets: [{ name: "data" }, { name: "other" }], files: { spec: "figs/project.figs", scripts: [] }, media: ["paper"] };
const COLS = [{ name: "x", dtype: "int64", role: "key" }, { name: "y", dtype: "float64", role: "value" }];
const TARGETS = {
  data: { kind: "dataset", dataset: "other" },
  y: { kind: "column", dataset: "data", column: "y" },
  x: { kind: "series", path: "figs/project.figs", line: 7 },
  g_S1: { kind: "glyph", path: "/src/packs/nuclear.py", line: 2, readonly: true, label: "figgleton/packs/nuclear.py", text: "a\nb\nc\n" }
};
const calls = [];
global.fetch = async (u, o) => {
  const method = (o && o.method) || "GET";
  calls.push(method + " " + u);
  const route = u.split("?")[0];
  let out = { error: "no route" };
  let code = 200;
  if (route === "/api/project") out = PROJECT;
  else if (route === "/api/kinds") out = [{ name: "xy", aliases: [], fields: [] }];
  else if (route === "/api/figure/demo") out = FIGURE;
  else if (route.indexOf("/api/data/") === 0) { const n = route.slice(10); out = { name: n, rows_total: 1, rows: [{ x: 1, y: 2 }], columns: COLS, attrs: {}, used_by: [] }; }
  else if (route === "/api/file") out = { path: "figs/project.figs", text: "style: 2026.2\n\n\n\n\n\nseries:\n  x = ours\n", mtime: 1 };
  else if (route === "/api/resolve") {
    const b = JSON.parse(o.body);
    const line = b.text.split("\n")[b.line - 1] || "";
    let s = b.col, e = b.col;
    while (s > 0 && /[\w.]/.test(line[s - 1])) s--;
    while (e < line.length && /[\w.]/.test(line[e])) e++;
    const w = line.slice(s, e);
    out = TARGETS[w] ? Object.assign({ word: w, start: s, end: e }, TARGETS[w]) : { kind: null };
  } else code = 404;
  const txt = JSON.stringify(out);
  return { ok: code < 400, status: code, text: async () => txt, json: async () => JSON.parse(txt) };
};
const errors = [];
process.on("unhandledRejection", e => errors.push(String(e && e.stack || e)));
for (const f of ["editor.js", "studio.js"]) vm.runInThisContext(fs.readFileSync(path.join(staticDir, f), "utf8"), { filename: f });
const byId = id => document.getElementById(id);
const wait = ms => new Promise(r => setTimeout(r, ms));
const out = {};
function at(line, col) { return { clientX: 12 + col * 7.5 + 1, clientY: 8 + (line - 1) * 19 + 2 }; }
(async () => {
  await wait(80);
  const FS = window.FigStudio;
  const S = FS.state;
  const ed = FS.editors.spec;
  const ta = byId("spec-editor").querySelector("textarea");
  const probe = byId("spec-editor").querySelector("span.ed-measure");
  const link = byId("spec-editor").querySelector("div.ed-link");
  out.probe = { visibility: probe.style.visibility, position: probe.style.position, linkHidden: link.hidden };
  ta.fire("mousemove", Object.assign({ metaKey: true }, at(2, 6)));
  await wait(30);
  out.hover = { shown: !link.hidden, top: link.style.top, left: link.style.left, width: link.style.width };
  ta.scrollTop = 19;
  ed.showLink(3, 4, 9);
  out.scrolled = { top: link.style.top, row: 8 + 2 * 19 - ta.scrollTop };
  ta.scrollTop = 0;
  ta.fire("mousemove", Object.assign({ metaKey: false }, at(2, 6)));
  out.unhover = link.hidden;
  ta.fire("mousedown", Object.assign({ metaKey: true, button: 0 }, at(2, 6)));
  await wait(40);
  out.dataset = { ds: S.ds, view: S.view, nav: FS.nav.length, back: byId("nav-back").hidden,
    tabs: byId("dataset-tabs").querySelectorAll("a").map(a => a.textContent + (a.classList.contains("on") ? "*" : "")) };
  ta.fire("mousedown", Object.assign({ metaKey: true, button: 0 }, at(2, 16)));
  await wait(40);
  const hit = byId("columns-table").querySelectorAll("tr").filter(t => t.classList.contains("hit"));
  out.column = { ds: S.ds, view: S.view, hit: hit.map(t => t.querySelector("td").textContent) };
  const before = calls.length;
  ta.fire("mousedown", Object.assign({ metaKey: true, button: 0 }, at(2, 14)));
  await wait(30);
  out.nothing = { nav: FS.nav.length, calls: calls.length - before, oops: byId("oops").children.length, view: S.view };
  const kd = body.fire("keydown", { key: "[", metaKey: true, target: body });
  await wait(40);
  out.back1 = { prevented: kd.defaultPrevented, ds: S.ds, view: S.view, nav: FS.nav.length };
  body.fire("keydown", { key: "[", metaKey: true, target: body });
  await wait(40);
  out.back2 = { ds: S.ds, view: S.view, nav: FS.nav.length, back: byId("nav-back").hidden };
  ta.fire("mousedown", Object.assign({ metaKey: true, button: 0 }, at(2, 11)));
  await wait(60);
  out.series = { mode: S.mode, file: S.file && S.file.path, flash: FS.editors.file.flashLine, title: byId("spec-title").textContent };
  ta.fire("mousedown", Object.assign({ metaKey: true, button: 0 }, at(3, 12)));
  await wait(60);
  out.glyph = { mode: S.mode, ro: S.file && S.file.readonly, badge: byId("spec-ro").hidden, save: byId("spec-save").hidden,
    title: byId("spec-title").textContent, readOnly: FS.editors.file.ta.readOnly, flash: FS.editors.file.flashLine };
  await FS.back();
  await wait(60);
  out.back3 = { mode: S.mode, file: S.file && S.file.path, ro: !!(S.file && S.file.readonly), readOnly: FS.editors.file.ta.readOnly };
  await FS.back();
  await wait(60);
  out.back4 = { mode: S.mode, fig: S.figId, nav: FS.nav.length };
  out.errors = errors;
  console.log(JSON.stringify(out));
  process.exit(0);
})();
"""


@pytest.mark.skipif(shutil.which("node") is None, reason="node not installed")
def test_cmd_click_navigation_dom(tmp_path):
    script = tmp_path / "harness.js"
    script.write_text(DOM_HARNESS)
    r = subprocess.run(["node", str(script), str(STATIC)], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr + r.stdout
    out = json.loads(r.stdout.strip().splitlines()[-1])
    assert out["errors"] == []
    assert out["probe"] == {"visibility": "hidden", "position": "absolute", "linkHidden": True}
    assert out["hover"]["shown"] and out["hover"]["top"] == "27px" and out["hover"]["left"] == "49.5px"
    assert out["hover"]["width"] == "30px"
    assert out["scrolled"]["top"] == "%dpx" % out["scrolled"]["row"]
    assert out["unhover"] is True
    assert out["dataset"] == {"ds": "other", "view": "table", "nav": 1, "back": False, "tabs": ["data", "other*"]}
    assert out["column"] == {"ds": "data", "view": "columns", "hit": ["y"]}
    assert out["nothing"] == {"nav": 2, "calls": 0, "oops": 0, "view": "columns"}
    assert out["back1"] == {"prevented": True, "ds": "other", "view": "table", "nav": 1}
    assert out["back2"] == {"ds": "data", "view": "table", "nav": 0, "back": True}
    assert out["series"]["mode"] == "files" and out["series"]["file"] == "figs/project.figs"
    assert out["series"]["flash"] == 7
    assert out["glyph"] == {"mode": "files", "ro": True, "badge": False, "save": True,
                            "title": "figgleton/packs/nuclear.py", "readOnly": True, "flash": 2}
    assert out["back3"] == {"mode": "files", "file": "figs/project.figs", "ro": False, "readOnly": False}
    assert out["back4"]["mode"] == "figures" and out["back4"]["fig"] == "demo" and out["back4"]["nav"] == 0


def test_selection_language_is_one_style():
    css = (STATIC / "studio.css").read_text()
    html = (STATIC / "index.html").read_text()
    assert ".seg" not in css and 'class="seg' not in html and "quiet-btn" not in css
    for sel in ("#media-toggle", "#step-pills", "#data-views", "#dataset-tabs", "#variants"):
        assert re.search(r'id="%s" class="tabs[ "]' % sel[1:], html), sel
    block = css[css.index(".modes a, .tabs > a, .tabs > button {"):]
    block = block[:block.index("}")]
    assert "background: none" in block and "font-size: 13px" in block and "text-underline-offset" in block
    assert re.search(r"\.ed-hl, \.ed-ta \{[^}]*padding", css)
    assert 'class="link-btn strong"' not in html
