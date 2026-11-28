(function () {
  "use strict";

  var FE = window.FigEditor;
  var ROLES = ["value", "key", "series", "err", "flag", "text"];
  var META_FIELDS = ["symbol", "label", "unit", "flag_label"];

  function byId(id) { return document.getElementById(id); }

  function h(tag, attrs, kids) {
    var el = document.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        var v = attrs[k];
        if (v === null || v === undefined || v === false) return;
        if (k === "class") el.className = v;
        else if (k === "text") el.textContent = v;
        else if (k.slice(0, 2) === "on") el.addEventListener(k.slice(2), v);
        else el.setAttribute(k, v === true ? "" : v);
      });
    }
    (kids || []).forEach(function (c) {
      if (c === null || c === undefined || c === false) return;
      el.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
    });
    return el;
  }

  function clear(el) { while (el.firstChild) el.removeChild(el.firstChild); return el; }

  var MATH = /\$((?:\\.|[^$\\])+?)\$/g;

  function hasMath(s) {
    MATH.lastIndex = 0;
    return typeof s === "string" && MATH.test(s);
  }

  function texInto(el, src) {
    var s = src === null || src === undefined ? "" : String(src);
    var kx = window.katex;
    if (!kx || !hasMath(s)) {
      el.appendChild(document.createTextNode(s));
      return el;
    }
    var at = 0;
    var m;
    MATH.lastIndex = 0;
    while ((m = MATH.exec(s)) !== null) {
      if (m.index > at) el.appendChild(document.createTextNode(s.slice(at, m.index)));
      var span = document.createElement("span");
      span.className = "tex";
      try {
        kx.render(m[1], span, { throwOnError: false, displayMode: false, output: "html", strict: "ignore" });
        if (span.querySelector(".katex-error")) throw new Error("tex");
      } catch (e) {
        clear(span);
        span.className = "tex-src";
        span.textContent = m[0];
      }
      el.appendChild(span);
      at = m.index + m[0].length;
    }
    if (at < s.length) el.appendChild(document.createTextNode(s.slice(at)));
    return el;
  }

  function tex(tag, attrs, src) { return texInto(h(tag, attrs), src); }

  function pref(key, dflt) {
    try {
      var v = localStorage.getItem("figstudio." + key);
      return v === null ? dflt : v;
    } catch (e) {
      return dflt;
    }
  }

  function setPref(key, v) {
    try { localStorage.setItem("figstudio." + key, String(v)); } catch (e) { return; }
  }

  function token() {
    if (window.FIG_TOKEN) return window.FIG_TOKEN;
    var m = document.querySelector('meta[name="fig-token"]');
    return m ? m.getAttribute("content") : "";
  }

  function api(method, path, body) {
    var opts = { method: method, headers: { "X-Fig-Token": token() }, cache: "no-store" };
    if (body !== undefined) {
      opts.headers["Content-Type"] = "application/json";
      opts.body = JSON.stringify(body);
    }
    return fetch(path, opts).catch(function () {
      var err = new Error("offline");
      err.network = true;
      err.shown = true;
      oops("offline");
      throw err;
    }).then(function (r) {
      return r.text().then(function (t) {
        var data = null;
        try { data = t ? JSON.parse(t) : null; } catch (e) { data = { error: t }; }
        if (!r.ok) {
          var msg = data && (data.error || data.message || data.detail);
          var err = new Error(msg || "HTTP " + r.status);
          err.status = r.status;
          err.data = data;
          throw err;
        }
        return data;
      });
    });
  }

  function enc(s) { return encodeURIComponent(s); }

  var toastTimer = null;
  function toast(msg, ms) {
    var t = byId("toast");
    t.textContent = msg;
    t.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { t.hidden = true; }, ms || 2000);
  }

  var OOPS_MS = 8000;
  function oops(msg, line) {
    var box = byId("oops");
    var text = String(msg || "error").split("\n")[0].trim() || "error";
    if (line) text = "line " + line + ": " + text;
    var same = Array.prototype.filter.call(box.childNodes, function (c) { return c.oopsText === text; })[0];
    if (same) { same.arm(); return same; }
    var timer = null;
    var hover = false;
    var card;
    function close() { clearTimeout(timer); if (card.parentNode) card.parentNode.removeChild(card); }
    card = h("div", {
      class: "oops", role: "alert",
      onmouseenter: function () { hover = true; clearTimeout(timer); },
      onmouseleave: function () { hover = false; card.arm(); }
    }, [
      h("div", { class: "oops-head" }, [
        h("span", { class: "oops-title", text: "figglesticks" }),
        h("button", { class: "oops-x", type: "button", title: "dismiss", "aria-label": "dismiss", onclick: close })
      ]),
      tex("div", { class: "oops-msg" }, text)
    ]);
    card.oopsText = text;
    card.arm = function () { clearTimeout(timer); if (!hover) timer = setTimeout(close, OOPS_MS); };
    box.appendChild(card);
    while (box.childNodes.length > 4) box.removeChild(box.firstChild);
    card.arm();
    return card;
  }

  function oopsErr(e, what) {
    if (e && e.shown) return;
    var ds = (e && e.data && e.data.diagnostics) || [];
    if (ds.length) return oopsDiags(ds);
    oops((what ? what + ": " : "") + ((e && e.message) || "error"));
  }

  function oopsDiags(diags) {
    var errs = (diags || []).filter(function (d) { return levelOf(d) === "error"; });
    var d = errs[0] || (diags || [])[0];
    if (!d) return oops("error");
    var more = errs.length > 1 ? " (+" + (errs.length - 1) + ")" : "";
    var where = d.line ? (d.file && d.file !== specPath() ? d.file + ":" + d.line : d.line) : null;
    return oops((d.message || String(d)).split("\n")[0] + more, where);
  }

  function levelOf(d) {
    var l = String((d && d.level) || "").toLowerCase();
    if (l.indexOf("err") === 0) return "error";
    if (l.indexOf("warn") === 0) return "warning";
    return "info";
  }

  function fmtNum(v) {
    if (typeof v !== "number") return v;
    if (!isFinite(v)) return String(v);
    if (Number.isInteger(v) && Math.abs(v) < 1e15) return String(v);
    var a = Math.abs(v);
    if (a < 1e-3 || a >= 1e6) {
      var parts = v.toExponential(5).split("e");
      return parts[0].replace(/\.?0+$/, "") + "e" + parseInt(parts[1], 10);
    }
    return String(parseFloat(v.toPrecision(6)));
  }

  function ago(ms) {
    var s = ms / 1000;
    if (s < 10) return s.toFixed(1) + "s";
    if (s < 60) return Math.round(s) + "s";
    if (s < 3600) return Math.round(s / 60) + " min";
    return Math.round(s / 3600) + " h";
  }

  var S = {
    project: null,
    kinds: [],
    kindSet: new Set(),
    mode: "figures",
    figId: null,
    fig: null,
    figBase: "",
    figDirty: false,
    saving: false,
    medium: pref("medium", "paper"),
    fit: pref("fit", "0") === "1",
    step: 0,
    variant: 0,
    stamp: "",
    lastBuildAt: 0,
    lastBuildOk: true,
    building: false,
    ds: null,
    dsData: null,
    view: "table",
    offset: 0,
    limit: 100,
    sort: null,
    desc: false,
    q: "",
    metaEdits: {},
    file: null,
    fileBase: "",
    fileDirty: false,
    running: null,
    quick: null,
    shown: { figId: null, src: null },
    progress: { done: 0, total: 0 },
    stale: {},
    focusSent: null
  };

  var specEd = new FE.Editor(byId("spec-editor"), {
    lang: "figs",
    onChange: function (text) { setFigDirty(text !== S.figBase); },
    onSave: function () { saveActive(); },
    resolve: function (text, line, col) { return resolveAt(text, line, col, specPath()); },
    onGoto: function (r) { goTo(r); }
  });
  var fileEd = new FE.Editor(byId("spec-editor"), {
    lang: "text",
    onChange: function (text) { setFileDirty(text !== S.fileBase); },
    onSave: function () { saveActive(); },
    resolve: function (text, line, col) {
      if (!S.file || S.file.readonly || !/\.figs$/.test(S.file.path)) return null;
      return resolveAt(text, line, col, S.file.path);
    },
    onGoto: function (r) { goTo(r); }
  });
  fileEd.show(false);

  function setFigDirty(on) {
    S.figDirty = on;
    if (S.mode === "figures") byId("spec-dirty").hidden = !on;
    syncSave();
  }

  function setFileDirty(on) {
    S.fileDirty = on;
    if (S.mode === "files") byId("spec-dirty").hidden = !on;
    syncSave();
  }

  function syncSave() {
    byId("spec-save").classList.toggle("armed", S.mode === "files" ? S.fileDirty : S.figDirty);
  }

  function resolveAt(text, line, col, path) {
    var opts = {
      method: "POST", cache: "no-store",
      headers: { "X-Fig-Token": token(), "Content-Type": "application/json" },
      body: JSON.stringify({ text: text, line: line, col: col, path: path || null })
    };
    return fetch("/api/resolve", opts).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; });
  }

  var NAV = [];

  function here() {
    if (S.mode === "files") {
      var f = S.file || {};
      return { mode: "files", file: f.path || null, ro: f.readonly ? f : null, line: fileEd.caretLine() };
    }
    return { mode: "figures", figId: S.figId, line: specEd.caretLine(), ds: S.ds, view: S.view };
  }

  function syncBack() { byId("nav-back").hidden = !NAV.length; }

  function goTo(r) {
    if (!r || !r.kind) return Promise.resolve();
    NAV.push(here());
    if (NAV.length > 50) NAV.shift();
    syncBack();
    return jump(r);
  }

  function jump(r) {
    if (r.kind === "figure") return selectFigure(r.figure);
    if (r.kind === "dataset") return showDataset(r.dataset, "table");
    if (r.kind === "column") return showDataset(r.dataset, "columns").then(function () { hitColumn(r.column); });
    if (r.path) return showSource(r);
    return Promise.resolve();
  }

  function showDataset(name, view) {
    if (S.mode !== "figures") setMode("figures", true);
    S.dsPinned = name;
    var p = selectDataset(name);
    setView(view);
    renderDatasetTabs();
    return p;
  }

  function hitColumn(col) {
    var rows = byId("columns-table").querySelectorAll("tr");
    for (var i = 0; i < rows.length; i++) {
      var td = rows[i].querySelector("td");
      if (td && td.textContent === col) {
        var tr = rows[i];
        tr.classList.add("hit");
        if (tr.scrollIntoView) tr.scrollIntoView({ block: "center" });
        setTimeout(function () { tr.classList.remove("hit"); }, 1800);
        return tr;
      }
    }
    return null;
  }

  function showSource(r) {
    if (S.mode !== "files") setMode("files", true);
    if (r.readonly) return Promise.resolve(openReadonly(r));
    return openFile(r.path).then(function () {
      if (!S.file || S.file.path !== r.path) return;
      fileEd.gotoLine(r.line || 1, 1);
      fileEd.flash(r.line || 1);
    });
  }

  function openReadonly(r) {
    if (S.fileDirty && !confirmDiscard(S.file.path)) return;
    S.file = { path: r.path, mtime: null, readonly: true, label: r.label || r.path, text: r.text || "" };
    S.fileBase = S.file.text;
    fileEd.setLang(FE.langOf(r.path));
    fileEd.setText(S.fileBase, 1);
    fileEd.setReadOnly(true);
    fileEd.setDiagnostics([]);
    setFileDirty(false);
    byId("conflict").hidden = true;
    clear(byId("spec-diagnostics"));
    specState("");
    syncFilesChrome();
    renderFileList();
    if (r.line) {
      fileEd.gotoLine(r.line, 1);
      fileEd.flash(r.line);
    }
  }

  function goBack() {
    var loc = NAV.pop();
    syncBack();
    if (!loc) return Promise.resolve();
    if (loc.mode === "figures") {
      if (S.mode !== "figures") setMode("figures", true);
      var p = loc.figId && loc.figId !== S.figId ? selectFigure(loc.figId) : Promise.resolve();
      return p.then(function () {
        if (loc.ds && loc.ds !== S.ds) {
          S.dsPinned = loc.ds;
          selectDataset(loc.ds);
          renderDatasetTabs();
        }
        if (loc.view && loc.view !== S.view) setView(loc.view);
        if (loc.line) specEd.gotoLine(loc.line, 1);
      });
    }
    if (S.mode !== "files") setMode("files", true);
    if (loc.ro) {
      openReadonly({ path: loc.ro.path, label: loc.ro.label, text: loc.ro.text, readonly: true, line: loc.line });
      return Promise.resolve();
    }
    if (!loc.file) return Promise.resolve();
    return openFile(loc.file).then(function () { if (loc.line) fileEd.gotoLine(loc.line, 1); });
  }

  function specState(msg) { byId("spec-state").textContent = msg || ""; }

  function loadProject() {
    return api("GET", "/api/project").then(function (p) {
      S.project = p;
      if (p.stamp) S.stamp = String(p.stamp);
      var pn = byId("project-name");
      clear(pn);
      pn.appendChild(document.createTextNode(p.name || ""));
      if (p.style) pn.appendChild(h("span", { class: "sep-style", text: p.style }));
      pn.title = p.root || "";
      document.title = (p.name ? p.name + " - " : "") + "figgleton studio";
      renderFigList();
      renderFileList();
      renderProjectDiags();
      return p;
    });
  }

  var projTimer = null;
  function refreshProjectSoon() {
    clearTimeout(projTimer);
    projTimer = setTimeout(function () { loadProject().catch(function () { return null; }); }, 250);
  }

  function renderProjectDiags() {
    var ul = clear(byId("project-diags"));
    var diags = ((S.project && S.project.diagnostics) || []).filter(function (d) { return levelOf(d) !== "info"; });
    diags.forEach(function (d) {
      var where = d.file ? d.file.split("/").pop() + (d.line ? ":" + d.line : "") : (d.line ? "line " + d.line : "");
      var li = h("li", { class: levelOf(d), title: [d.message, d.file, d.hint].filter(Boolean).join(" | ") || null }, [
        where ? h("span", { class: "where", text: where }) : null,
        tex("span", { class: "msg" }, String(d.message || d).split("\n")[0])
      ]);
      if (d.file && d.line) {
        li.setAttribute("data-line", d.line);
        li.addEventListener("click", function () {
          setMode("files");
          openFile(d.file).then(function () { fileEd.gotoLine(d.line, d.col); });
        });
      }
      ul.appendChild(li);
    });
  }

  function figStatus(f) {
    if (f.errors > 0 || f.ok === false) return "error";
    if (f.warnings > 0) return "warn";
    return "ok";
  }

  function renderFigList() {
    var list = clear(byId("figure-list"));
    var figs = (S.project && S.project.figures) || [];
    var terms = byId("figure-filter").value.trim().toLowerCase().split(/\s+/).filter(Boolean);
    var shown = figs.filter(function (f) {
      var hay = [f.id].concat(f.kinds || [], f.datasets || [], f.flags || []).join(" ").toLowerCase();
      return terms.every(function (t) { return hay.indexOf(t) >= 0; });
    });
    byId("figure-count").textContent = terms.length ? shown.length + "/" + figs.length : String(figs.length);
    if (!shown.length) {
      list.appendChild(h("li", { class: "empty", text: figs.length ? "no match" : "none" }));
      return;
    }
    shown.forEach(function (f) {
      var st = figStatus(f);
      var meta = [];
      uniq(f.kinds || []).forEach(function (k) { meta.push(h("span", { class: "badge", text: k })); });
      (f.flags || []).forEach(function (k) { meta.push(h("span", { class: "count flag", text: k })); });
      if (f.errors) meta.push(h("span", { class: "count e", text: f.errors + " err" }));
      if (f.warnings) meta.push(h("span", { class: "count w", text: f.warnings + " warn" }));
      var li = h("li", {
        class: f.id === S.figId ? "on" : "",
        title: f.caption || f.id,
        "data-id": f.id,
        onclick: function () { selectFigure(f.id); }
      }, [
        h("div", { class: "fid" }, [h("span", { class: "dot " + st }), h("span", { class: "name", text: f.id })]),
        h("div", { class: "meta" }, meta)
      ]);
      list.appendChild(li);
      if (f.id === S.figId && li.scrollIntoView) li.scrollIntoView({ block: "nearest" });
    });
  }

  function uniq(a) {
    var seen = new Set();
    return a.filter(function (x) { if (seen.has(x)) return false; seen.add(x); return true; });
  }

  function confirmDiscard(what) {
    return window.confirm("discard " + what + "?");
  }

  function selectFigure(id, force) {
    if (S.mode !== "figures") setMode("figures");
    if (!force && id === S.figId) return Promise.resolve();
    if (S.figDirty && !force && !confirmDiscard(S.figId)) return Promise.resolve();
    S.figId = id;
    S.step = 0;
    S.variant = 0;
    S.dsPinned = null;
    renderFigList();
    try { history.replaceState(null, "", "#fig=" + enc(id)); } catch (e) { location.hash = "fig=" + enc(id); }
    return loadFigure(id, true);
  }

  function loadFigure(id, resetEditor) {
    return api("GET", "/api/figure/" + enc(id)).then(function (payload) {
      if (id !== S.figId) return;
      applyFigure(payload, resetEditor);
    }).catch(function (e) {
      if (e.status === 404) {
        specState("gone");
        return;
      }
      oopsErr(e, id);
    });
  }

  function blockOf(p) {
    var lines = String(p.text || "").split("\n");
    var start = p.start_line || 1;
    var head = new RegExp("^fig\\s+" + String(p.id || "").replace(/[.*+?^${}()|[\]\\]/g, "\\$&") + "(?=[\\s\\[:])");
    var at = -1;
    for (var i = 0; i < lines.length; i++) if (head.test(lines[i])) { at = i; break; }
    if (at < 0) for (var j = 0; j < lines.length; j++) if (/^fig\s/.test(lines[j])) { at = j; break; }
    if (at > 0) { lines = lines.slice(at); start += at; }
    var end = lines.length;
    while (end > 1 && !lines[end - 1].trim()) end--;
    lines = lines.slice(0, end);
    for (var k = 1; k < lines.length; k++) {
      if (/^fig\s/.test(lines[k])) { lines = lines.slice(0, k); while (lines.length > 1 && !lines[lines.length - 1].trim()) lines.pop(); break; }
    }
    p.text = lines.join("\n");
    p.start_line = start;
    return p;
  }

  function applyFigure(p, resetEditor) {
    if (p && typeof p.text === "string") blockOf(p);
    if (p && p.id && p.stale) {
      if (p.stale.length) S.stale[p.id] = p.stale;
      else delete S.stale[p.id];
    }
    var prevText = S.fig ? S.fig.text : null;
    S.fig = p;
    if (p.id && p.id !== S.figId) {
      S.figId = p.id;
      try { history.replaceState(null, "", "#fig=" + enc(p.id)); } catch (e) { return; }
    }
    byId("spec-title").textContent = p.id || "";
    if (resetEditor || !S.figDirty) {
      S.figBase = p.text || "";
      specEd.setText(S.figBase, p.start_line || 1);
      setFigDirty(false);
    } else if (prevText !== null && p.text !== prevText) {
      specState("changed on disk");
    }
    specEd.setDiagnostics(specDiags(p.diagnostics));
    clear(byId("spec-diagnostics"));
    renderRender();
    renderDatasetTabs();
    renderFigList();
    noteFigErrors(p);
  }

  var figErrSeen = {};
  function noteFigErrors(p) {
    var errs = (p.diagnostics || []).filter(function (d) { return levelOf(d) === "error"; });
    var key = errs.map(function (d) { return d.line + ":" + d.message; }).join("|");
    var was = figErrSeen[p.id] || "";
    figErrSeen[p.id] = key;
    if (key && key !== was) oopsDiags(errs);
  }

  function specDiags(diags) {
    var spec = specPath();
    return (diags || []).filter(function (d) {
      return !d.file || !spec || d.file === spec || /\.figs$/.test(d.file);
    });
  }

  function saveActive() {
    if (S.mode === "files") return saveFile(false);
    return saveFigure();
  }

  function mediaQuery() {
    var m = (S.project && S.project.media) || [];
    var q = [];
    if (m.length) q.push("media=" + enc(m.join(",")));
    if (S.fig) q.push("preview=" + enc(effectiveMedium()));
    return q.length ? "?" + q.join("&") : "";
  }

  function saveFigure() {
    if (!S.fig || S.saving) return Promise.resolve();
    var text = specEd.getText();
    var sentId = S.figId;
    S.saving = true;
    setBuilding(true);
    specState("saving");
    var t0 = performance.now();
    return api("PUT", "/api/figure/" + enc(sentId) + mediaQuery(), { text: text }).then(function (res) {
      if (res && res.ok === false) {
        rejected(res.diagnostics || []);
        return;
      }
      var still = specEd.getText() === text;
      S.lastBuildAt = Date.now();
      S.lastBuildOk = true;
      if (res.fast) S.fullPending = true;
      applyFigure(res, still);
      specState("saved");
      S.lastBuildSecs = (performance.now() - t0) / 1000;
      updateBuildState();
      refreshProjectSoon();
    }).catch(function (e) {
      if (e.data && e.data.diagnostics) {
        rejected(e.data.diagnostics);
        return;
      }
      specState("not saved");
      oopsErr(e);
      markFailed(true);
    }).then(function () {
      S.saving = false;
      setBuilding(!!S.fullPending);
    });
  }

  function rejected(diags) {
    specEd.setDiagnostics(specDiags(diags));
    renderDiagList(byId("spec-diagnostics"), diags, specEd);
    specState("not saved");
    oopsDiags(diags);
    markFailed(true);
  }

  function renderDiagList(ul, diags, editor, okText) {
    clear(ul);
    if (!diags.length) {
      if (okText) ul.appendChild(h("li", { class: "ok-line", text: okText }));
      return;
    }
    diags.forEach(function (d) {
      var lv = levelOf(d);
      var foreign = d.file && d.file !== specPath() && editor === specEd;
      var where = d.line ? (foreign ? d.file + ":" : "") + d.line + (d.col ? ":" + d.col : "") : (d.file || "");
      var li = h("li", { class: lv, "data-line": d.line || null, title: d.hint || null }, [
        where ? h("span", { class: "where", text: where }) : null,
        tex("span", { class: "msg" }, d.message || String(d))
      ]);
      if (d.line && editor && !foreign) {
        li.addEventListener("click", function () {
          if (editor === specEd && S.mode !== "figures") setMode("figures");
          editor.gotoLine(d.line, d.col);
        });
      }
      ul.appendChild(li);
    });
  }

  function setBuilding(on) {
    S.building = on;
    syncStale();
    updateBuildState();
  }

  function isStale() {
    var st = S.figId && S.stale[S.figId];
    return !!(st && st.length && st.indexOf(effectiveMedium()) >= 0);
  }

  function syncStale() {
    byId("render-frame").classList.toggle("stale", !!S.building || isStale());
  }

  function renderProgress() {
    var el = byId("progress");
    var p = S.progress || {};
    var on = p.total > 0 && p.done < p.total;
    el.hidden = !on;
    el.textContent = on ? "rebuilding " + p.done + "/" + p.total : "";
    el.title = on && p.current ? p.current : "";
  }

  function onProgress(d) {
    S.progress = { done: d.done || 0, total: d.total || 0, current: d.current || null };
    if (d.stale) S.stale = d.stale;
    if (!(S.progress.total > S.progress.done)) S.stale = {};
    renderProgress();
    syncStale();
  }

  function sendFocus(force) {
    if (!S.figId) return;
    var med = effectiveMedium();
    var key = S.figId + "|" + med;
    if (!force && S.focusSent === key) return;
    S.focusSent = key;
    api("POST", "/api/focus", { figure: S.figId, medium: med }).then(function (r) {
      if (r && r.figure === S.figId && r.stale) {
        S.stale[S.figId] = r.stale;
        syncStale();
      }
    }).catch(function () { S.focusSent = null; });
  }

  function markFailed(on) {
    byId("render-frame").classList.toggle("failed", on);
    S.lastBuildOk = !on;
    updateBuildState();
  }

  function updateBuildState() {
    var el = byId("build-state");
    if (S.building) el.textContent = "building";
    else if (!S.lastBuildOk) el.textContent = "failed";
    else if (S.lastBuildSecs) el.textContent = "built " + S.lastBuildSecs.toFixed(1) + "s";
    else el.textContent = "";
    var dot = byId("sse-dot");
    if (S.building || S.running) dot.classList.add("busy");
    else dot.classList.remove("busy");
  }

  function tick() {
    var el = byId("rebuilt-note");
    if (!S.lastBuildAt) { el.textContent = sse.live ? "live" : "offline"; return; }
    var txt = (S.lastBuildOk ? "" : "failed ") + ago(Date.now() - S.lastBuildAt) + " ago";
    el.textContent = sse.live ? txt : txt + " | offline";
  }

  var MEDIA = ["paper", "slides", "web", "web-dark"];

  function webOut(o) { return o.web || o.site || null; }

  function previewFor(medium) {
    var p = S.fig && S.fig.preview && S.fig.preview[medium];
    if (!p || !p.outputs || !p.outputs.length) return null;
    var o = p.outputs[Math.min(S.variant, p.outputs.length - 1)];
    if (!o || !o.png) return null;
    return { dir: medium, src: o.png + "?p=" + enc(String(p.stamp || "")), steps: [], width_in: o.width_in,
             height_in: o.height_in, rec: {}, dark: medium === "web-dark", preview: true };
  }

  function outFor(medium) {
    var pv = previewFor(medium);
    if (pv) return pv;
    var o = (S.fig && S.fig.outputs) || {};
    if (medium === "web" || medium === "web-dark") {
      var w = webOut(o);
      if (!w) return null;
      var dir = o.web ? "web" : "site";
      var src = medium === "web-dark" ? (w.svg_dark || w.png_dark) : (w.svg || w.png);
      if (!src) return null;
      return { dir: dir, src: src, steps: [], width_in: w.width_in, height_in: w.height_in, rec: w, dark: medium === "web-dark" };
    }
    var m = o[medium];
    if (m && m.variants && m.variants.length > 1) m = m.variants[Math.min(S.variant, m.variants.length - 1)];
    if (!m || !(m.png || m.svg)) return null;
    return { dir: medium, src: m.png || m.svg, steps: m.steps || [], width_in: m.width_in, height_in: m.height_in, rec: m, dark: false };
  }

  function outUrl(dir, v) {
    if (!v) return null;
    if (/^data:/.test(v)) return v;
    var url = /^(\/|https?:)/.test(v) ? v : "/out/" + dir + "/" + v;
    var stamp = (S.fig && (S.fig.stamp || (S.fig.provenance && S.fig.provenance.spec_hash))) || S.stamp || "";
    return url + (url.indexOf("?") >= 0 ? "&" : "?") + "v=" + enc(String(stamp) + "." + (S.lastBuildAt || 0));
  }

  function effectiveMedium() {
    if (outFor(S.medium)) return S.medium;
    for (var i = 0; i < MEDIA.length; i++) if (outFor(MEDIA[i])) return MEDIA[i];
    return S.medium;
  }

  function renderRender() {
    var fig = S.fig;
    var med = effectiveMedium();
    Array.prototype.forEach.call(byId("media-toggle").querySelectorAll("a"), function (a) {
      var m = a.getAttribute("data-medium");
      a.classList.toggle("on", m === med);
      a.classList.toggle("na", !outFor(m));
      a.title = outFor(m) ? "" : "not built";
    });
    var out = outFor(med);
    var frame = byId("render-frame");
    var img = byId("render-img");
    var steps = out ? out.steps : [];
    if (S.step > steps.length) S.step = 0;
    renderVariants(med);
    byId("stepper").hidden = !steps.length;
    renderSteps(steps.length);
    if (!out) {
      if (S.shown.figId !== S.figId) {
        frame.hidden = true;
        S.shown = { figId: S.figId, src: null };
      }
      byId("render-empty").hidden = !frame.hidden;
      byId("render-empty").textContent = fig ? "no render" : "";
    } else {
      var src = outUrl(out.dir, S.step ? steps[S.step - 1] : out.src);
      showImage(src, out);
    }
    frame.classList.toggle("dark", !!(out && out.dark));
    frame.classList.toggle("fit", S.fit);
    byId("fit-toggle").checked = S.fit;
    renderSizeNote(med, out);
    texInto(clear(byId("caption")), (fig && fig.caption) || "");
    renderDownloads(out);
    var diags = (fig && fig.diagnostics) || [];
    renderDiagList(byId("render-diagnostics"), diags, specEd, fig ? "clean" : "");
    renderProvenance();
    var bad = diags.some(function (d) { return levelOf(d) === "error"; });
    if (!S.building) markFailed(bad && !!fig);
    syncStale();
    sendFocus(false);
  }

  function renderSteps(n) {
    var box = clear(byId("step-pills"));
    if (!n) return;
    for (var i = 1; i <= n + 1; i++) {
      (function (k) {
        var on = k > n ? S.step === 0 : S.step === k;
        box.appendChild(h("button", {
          type: "button",
          class: on ? "on" : "",
          text: k > n ? "all" : String(k),
          "aria-pressed": on ? "true" : "false",
          onclick: function () { S.step = k > n ? 0 : k; renderRender(); }
        }));
      })(i);
    }
  }

  function stepBy(delta) {
    var out = outFor(effectiveMedium());
    var n = out ? out.steps.length : 0;
    if (!n) return false;
    var pos = S.step === 0 ? n + 1 : S.step;
    pos = Math.max(1, Math.min(n + 1, pos + delta));
    S.step = pos > n ? 0 : pos;
    renderRender();
    return true;
  }

  function renderVariants(med) {
    var box = clear(byId("variants"));
    var o = (S.fig && S.fig.outputs) || {};
    var vs = (o[med] && o[med].variants) || [];
    byId("variants-row").hidden = vs.length < 2;
    if (vs.length < 2) return;
    vs.forEach(function (v, i) {
      box.appendChild(h("a", {
        href: "#",
        class: i === S.variant ? "on" : "",
        text: v.variant || v.name || String(i + 1),
        title: v.name || "",
        onclick: function (ev) { ev.preventDefault(); S.variant = i; S.step = 0; renderRender(); }
      }));
    });
  }

  function sizeImg(img, out) {
    S.lastOut = out || null;
    var aspect = 0;
    if (out && out.width_in && out.height_in) {
      aspect = out.width_in / out.height_in;
    } else if (img.naturalWidth && img.naturalHeight) {
      aspect = img.naturalWidth / img.naturalHeight;
    }
    if (S.fit && aspect) {
      var stage = byId("render-stage");
      var availW = Math.max(40, stage.clientWidth - 2);
      var top = stage.getBoundingClientRect().top;
      var availH = Math.max(40, window.innerHeight - top - 24);
      var w = Math.min(availW, availH * aspect);
      img.style.width = Math.floor(w) + "px";
      img.style.height = Math.floor(w / aspect) + "px";
      return;
    }
    if (out && out.width_in) {
      img.style.width = out.width_in + "in";
      img.style.height = out.height_in ? out.height_in + "in" : "auto";
    } else {
      img.style.width = "";
      img.style.height = "";
    }
  }

  window.addEventListener("resize", function () {
    if (S.fit) sizeImg(byId("render-img"), S.lastOut);
  });
  if (window.ResizeObserver) {
    var stageWatch = new ResizeObserver(function () {
      if (S.fit) sizeImg(byId("render-img"), S.lastOut);
    });
    var watchStage = function () {
      var st = document.getElementById("render-stage");
      if (st) stageWatch.observe(st);
    };
    if (document.readyState === "loading") {
      window.addEventListener("DOMContentLoaded", watchStage);
    } else {
      watchStage();
    }
  }

  function showImage(src, out) {
    var frame = byId("render-frame");
    var img = byId("render-img");
    if (S.shown.src === src && S.shown.figId === S.figId) {
      sizeImg(img, out);
      return;
    }
    var probe = new Image();
    var figAt = S.figId;
    probe.onload = function () {
      if (figAt !== S.figId) return;
      img.src = src;
      img.alt = S.figId + " (" + effectiveMedium() + ")";
      sizeImg(img, out);
      frame.hidden = false;
      byId("render-empty").hidden = true;
      S.shown = { figId: figAt, src: src };
    };
    probe.onerror = function () {
      if (figAt !== S.figId) return;
      if (S.shown.figId !== figAt) {
        frame.hidden = true;
        byId("render-empty").hidden = false;
        byId("render-empty").textContent = "load failed";
      }
      markFailed(true);
    };
    probe.src = src;
  }

  function renderSizeNote(med, out) {
    var el = byId("size-note");
    if (!out) { el.textContent = ""; return; }
    var dims = out.width_in ? Number(out.width_in).toFixed(2) + " x " + Number(out.height_in || 0).toFixed(2) + " in" : "";
    el.textContent = dims + (S.fit && dims ? " (fit)" : "");
  }

  function renderDownloads(out) {
    var el = clear(byId("downloads"));
    if (!out) return;
    var rec = out.rec || {};
    var links = [];
    ["pdf", "png", "svg", "svg_dark"].forEach(function (k) {
      if (rec[k] && typeof rec[k] === "string" && !/^data:/.test(rec[k])) {
        var u = outUrl(out.dir, rec[k]);
        links.push(h("a", { href: u, download: "", target: "_blank", text: k.replace("_", " ") }));
      }
    });
    if (!links.length) return;
    links.forEach(function (a) { el.appendChild(a); });
  }

  function short(s, n) {
    s = String(s || "");
    return s.length > n ? s.slice(0, n) : s;
  }

  function renderProvenance() {
    var el = clear(byId("provenance"));
    var p = S.fig && S.fig.provenance;
    if (!p) return;
    var parts = [];
    if (p.spec_hash) parts.push("spec " + short(p.spec_hash, 12));
    Object.keys(p.data || {}).forEach(function (k) { parts.push(k + " " + short(p.data[k], 8)); });
    if (p.style) parts.push("style " + p.style);
    if (p.figgleton) parts.push("figgleton " + p.figgleton);
    if (p.git) parts.push("git " + short(p.git, 10));
    parts.forEach(function (t) { el.appendChild(h("span", { text: t })); el.appendChild(document.createTextNode(" ")); });
  }

  function renderDatasetTabs() {
    var tabs = clear(byId("dataset-tabs"));
    var names = ((S.fig && S.fig.datasets) || []).slice();
    if (S.dsPinned && names.indexOf(S.dsPinned) < 0) names.push(S.dsPinned);
    if (!names.length) {
      tabs.appendChild(h("span", { class: "tiny muted", text: S.fig ? "no data" : "" }));
      if (!S.ds) clearData();
      return;
    }
    if (names.indexOf(S.ds) < 0) {
      selectDataset(names[0]);
    }
    names.forEach(function (n) {
      tabs.appendChild(h("a", {
        href: "#",
        class: n === S.ds ? "on" : "",
        text: n,
        onclick: function (ev) { ev.preventDefault(); selectDataset(n); }
      }));
    });
  }

  function clearData() {
    S.dsData = null;
    clear(byId("data-table"));
    clear(byId("columns-table"));
    byId("page-info").textContent = "";
    byId("pager").hidden = true;
  }

  function selectDataset(name) {
    if (name === S.ds && S.dsData) return Promise.resolve();
    if (Object.keys(S.metaEdits).length && !confirmDiscard("column edits")) return Promise.resolve();
    S.ds = name;
    S.offset = 0;
    S.sort = null;
    S.desc = false;
    S.q = "";
    S.metaEdits = {};
    byId("data-filter").value = "";
    Array.prototype.forEach.call(byId("dataset-tabs").querySelectorAll("a"), function (a) {
      a.classList.toggle("on", a.textContent === name);
    });
    return loadData();
  }

  function loadData() {
    if (!S.ds) return Promise.resolve();
    var name = S.ds;
    var qs = "?offset=" + S.offset + "&limit=" + S.limit;
    if (S.sort) qs += "&sort=" + enc(S.sort) + "&desc=" + (S.desc ? 1 : 0);
    if (S.q) qs += "&q=" + enc(S.q);
    return api("GET", "/api/data/" + enc(name) + qs).then(function (d) {
      if (name !== S.ds) return;
      byId("data-error").hidden = true;
      S.dsData = d;
      renderData();
    }).catch(function (e) {
      if (name !== S.ds) return;
      var de = byId("data-error");
      de.hidden = false;
      de.textContent = e.message;
    });
  }

  function setView(v) {
    S.view = v;
    Array.prototype.forEach.call(byId("data-views").querySelectorAll("a"), function (a) {
      a.classList.toggle("on", a.getAttribute("data-view") === v);
    });
    ["table", "columns", "about", "quick"].forEach(function (k) {
      byId("view-" + k).hidden = S.mode !== "figures" || k !== v;
    });
    renderData();
  }

  function renderData() {
    if (!S.dsData) return;
    if (S.view === "table") renderTable();
    else if (S.view === "columns") renderColumns();
    else if (S.view === "about") renderAbout();
    else if (S.view === "quick") renderQuickControls();
  }

  function isNumeric(c) { return /int|float|double|number|decimal/i.test(c.dtype || ""); }

  function colSub(c) {
    var bits = [];
    if (c.symbol) bits.push(c.symbol);
    if (c.unit) bits.push("(" + c.unit + ")");
    if (!bits.length && c.role && c.role !== "value") bits.push(c.role);
    return bits.join(" ");
  }

  function renderTable() {
    var d = S.dsData;
    var t = clear(byId("data-table"));
    var cols = d.columns || [];
    var head = h("tr", null, cols.map(function (c) {
      var arrow = S.sort === c.name ? (S.desc ? "desc" : "asc") : "";
      return h("th", {
        class: "role-" + (c.role || "value") + (isNumeric(c) ? " num" : ""),
        title: [c.label, c.dtype, c.role].filter(Boolean).join(" | "),
        onclick: function () { sortBy(c.name); }
      }, [c.name, arrow ? h("span", { class: "arrow " + arrow, "aria-label": arrow }) : null, tex("span", { class: "sub" }, colSub(c) || " ")]);
    }));
    t.appendChild(h("thead", null, [head]));
    var body = h("tbody");
    (d.rows || []).forEach(function (r) {
      body.appendChild(h("tr", null, cols.map(function (c) {
        var v = r[c.name];
        var miss = v === null || v === undefined || (typeof v === "number" && isNaN(v));
        var cls = (isNumeric(c) ? "num" : "") + (miss ? " nan" : "");
        if (miss) return h("td", { class: cls, text: "nan" });
        if (typeof v === "string") return tex("td", { class: cls }, v);
        return h("td", { class: cls, text: String(fmtNum(v)) });
      })));
    });
    t.appendChild(body);
    var total = d.rows_total || 0;
    var n = (d.rows || []).length;
    byId("page-info").textContent = total
      ? (S.offset + 1) + "-" + (S.offset + n) + " / " + total
      : "no rows";
    byId("page-prev").disabled = S.offset <= 0;
    byId("page-next").disabled = S.offset + n >= total;
    byId("pager").hidden = S.offset <= 0 && S.offset + n >= total;
  }

  function sortBy(name) {
    if (S.sort !== name) { S.sort = name; S.desc = false; }
    else if (!S.desc) S.desc = true;
    else { S.sort = null; S.desc = false; }
    S.offset = 0;
    loadData();
  }

  function renderColumns() {
    var d = S.dsData;
    var t = clear(byId("columns-table"));
    t.appendChild(h("thead", null, [h("tr", null, ["column", "dtype", "role", "symbol", "label", "unit", "flag", "range"].map(function (x) {
      return h("th", { text: x });
    }))]));
    var body = h("tbody");
    (d.columns || []).forEach(function (c) {
      var edits = S.metaEdits[c.name] || {};
      function cur(k) { return k in edits ? edits[k] : (c[k] || ""); }
      function mark(el, k) { el.classList.toggle("changed", k in edits); }
      var role = h("select", { "data-col": c.name }, ROLES.map(function (r) {
        return h("option", { value: r, text: r });
      }));
      role.value = cur("role") || "value";
      mark(role, "role");
      role.addEventListener("change", function () { editMeta(c, "role", role.value, role); });
      var cells = [h("td", { class: "ro", text: c.name }), h("td", { class: "ro", text: c.dtype || "" }), h("td", null, [role])];
      META_FIELDS.forEach(function (k) {
        var inp = h("input", { class: "mono", spellcheck: "false", value: cur(k), placeholder: k === "symbol" ? "$x$" : "" });
        inp.value = cur(k);
        mark(inp, k);
        inp.addEventListener("input", function () { editMeta(c, k, inp.value, inp); });
        var view = h("span", { class: "tex-view", title: "edit" });
        var td = h("td", { class: "tex-cell" }, [inp, view]);
        var show = function () {
          var on = hasMath(inp.value) && !!window.katex;
          td.classList.toggle("rendered", on);
          clear(view);
          if (on) texInto(view, inp.value);
        };
        view.addEventListener("click", function () { td.classList.remove("rendered"); inp.focus(); });
        inp.addEventListener("blur", show);
        show();
        cells.push(td);
      });
      var rng = "";
      if (c.levels && c.levels.length) rng = c.levels.slice(0, 8).join(", ") + (c.levels.length > 8 ? ", ... (" + c.levels.length + ")" : "");
      else if (c.min !== undefined && c.min !== null) rng = fmtNum(c.min) + " .. " + fmtNum(c.max);
      if (c.err_of) rng = "err of " + c.err_of + (rng ? "; " + rng : "");
      cells.push(tex("td", { class: "ro", title: rng }, rng));
      body.appendChild(h("tr", null, cells));
    });
    t.appendChild(body);
    syncMetaButtons();
  }

  function editMeta(c, k, v, el) {
    var orig = c[k] || (k === "role" ? "value" : "");
    var e = S.metaEdits[c.name] || {};
    if (v === orig) delete e[k];
    else e[k] = v;
    if (Object.keys(e).length) S.metaEdits[c.name] = e;
    else delete S.metaEdits[c.name];
    el.classList.toggle("changed", k in e);
    syncMetaButtons();
  }

  function syncMetaButtons() {
    var n = Object.keys(S.metaEdits).length;
    byId("meta-save").disabled = !n;
    byId("meta-save").classList.toggle("armed", !!n);
    byId("meta-revert").disabled = !n;
    byId("meta-state").textContent = n ? n + " changed" : "";
  }

  function saveMeta() {
    var name = S.ds;
    var edits = S.metaEdits;
    if (!name || !Object.keys(edits).length) return;
    byId("meta-state").textContent = "saving";
    setBuilding(true);
    api("PUT", "/api/data/" + enc(name) + "/meta", { columns: edits }).then(function (d) {
      S.metaEdits = {};
      if (d && d.columns) {
        S.dsData = d;
        renderData();
      } else {
        loadData();
      }
      byId("meta-state").textContent = "saved";
      refreshProjectSoon();
      if (S.figId) loadFigure(S.figId, false);
    }).catch(function (e) {
      byId("meta-state").textContent = "not saved";
      oopsErr(e);
    }).then(function () { setBuilding(false); });
  }

  function renderAbout() {
    var d = S.dsData;
    var dl = clear(byId("attrs-list"));
    var attrs = d.attrs || {};
    var keys = Object.keys(attrs);
    if (!keys.length) dl.appendChild(h("dd", { class: "muted", text: "none" }));
    keys.forEach(function (k) {
      var v = attrs[k];
      dl.appendChild(h("dt", { text: k }));
      dl.appendChild(tex("dd", null, typeof v === "string" ? v : JSON.stringify(v)));
    });
    var ul = clear(byId("used-by"));
    var used = d.used_by || [];
    if (!used.length) ul.appendChild(h("li", { class: "muted", text: "none" }));
    used.forEach(function (id) {
      ul.appendChild(h("li", null, [h("a", { href: "#fig=" + enc(id), text: id, onclick: function (ev) { ev.preventDefault(); selectFigure(id); } })]));
    });
    byId("data-source").textContent = d.source || "none";
    byId("data-digest").textContent = d.digest || "none";
  }

  function fillSelect(sel, cols, opts) {
    var prev = sel.value;
    clear(sel);
    if (opts && opts.none) sel.appendChild(h("option", { value: "", text: opts.none }));
    cols.forEach(function (c) { sel.appendChild(h("option", { value: c.name, text: c.name })); });
    if (prev && cols.some(function (c) { return c.name === prev; })) sel.value = prev;
    else if (opts && opts.pick) sel.value = opts.pick;
    else if (!(opts && opts.none) && cols.length) sel.value = cols[0].name;
  }

  function guessXY(cols) {
    var vals = cols.filter(function (c) { return (c.role || "value") === "value" && isNumeric(c); });
    var keys = cols.filter(function (c) { return c.role === "key"; });
    var series = cols.filter(function (c) { return c.role === "series"; });
    var x = (vals[0] || keys[0] || cols[0] || {}).name || "";
    var y = (vals.filter(function (c) { return c.name !== x; })[0] || {}).name || "";
    var by = (series[0] || {}).name || "";
    return { x: x, y: y, by: by };
  }

  function renderQuickControls() {
    var cols = (S.dsData && S.dsData.columns) || [];
    var g = guessXY(cols);
    var sameDs = S.quick && S.quick.ds === S.ds;
    if (!sameDs) {
      byId("qp-x").value = "";
      byId("qp-y").value = "";
      byId("qp-by").value = "";
    }
    fillSelect(byId("qp-x"), cols, { pick: g.x });
    fillSelect(byId("qp-y"), cols, { none: "-", pick: g.y });
    fillSelect(byId("qp-by"), cols, { none: "-", pick: g.by });
    if (!sameDs) {
      S.quick = { ds: S.ds, spec: "" };
      clear(byId("qp-preview"));
      byId("qp-spec").textContent = "";
      clear(byId("qp-diagnostics"));
      byId("qp-copy").disabled = true;
      byId("qp-add").disabled = true;
    }
  }

  function quickPlot() {
    if (!S.ds) return;
    var body = {
      dataset: S.ds,
      kind: byId("qp-kind").value,
      x: byId("qp-x").value,
      y: byId("qp-y").value || null,
      by: byId("qp-by").value || null,
      logx: byId("qp-logx").checked,
      logy: byId("qp-logy").checked,
      medium: "paper"
    };
    var prev = byId("qp-preview");
    prev.classList.add("busy");
    api("POST", "/api/quickplot", body).then(function (r) {
      prev.classList.remove("busy");
      clear(prev);
      if (r.png) {
        var src = /^(data:|\/|https?:)/.test(r.png) ? r.png : "/out/_quick/" + r.png;
        if (!/^data:/.test(src)) src += (src.indexOf("?") >= 0 ? "&" : "?") + "t=" + Date.now();
        prev.appendChild(h("img", { src: src, alt: S.ds }));
      } else {
        prev.appendChild(h("span", { class: "tiny muted", text: "no preview" }));
      }
      S.quick = { ds: S.ds, spec: r.spec_text || "" };
      byId("qp-spec").innerHTML = FE.highlight("figs", S.quick.spec.split("\n"), S.kindSet).join("\n");
      byId("qp-copy").disabled = !S.quick.spec;
      byId("qp-add").disabled = !S.quick.spec;
      renderDiagList(byId("qp-diagnostics"), r.diagnostics || [], null);
    }).catch(function (e) {
      prev.classList.remove("busy");
      clear(prev).appendChild(h("span", { class: "error-line", text: e.message }));
      if (e.data && e.data.diagnostics) renderDiagList(byId("qp-diagnostics"), e.data.diagnostics, null);
    });
  }

  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text).then(function () { toast("copied"); }, function () { fallbackCopy(text); });
    }
    fallbackCopy(text);
    return Promise.resolve();
  }

  function fallbackCopy(text) {
    var ta = h("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand("copy"); toast("copied"); } catch (e) { toast("copy failed"); }
    document.body.removeChild(ta);
  }

  function specPath() { return S.project && S.project.files && S.project.files.spec; }

  function uniqueId(base) {
    var ids = new Set(((S.project && S.project.figures) || []).map(function (f) { return f.id; }));
    if (!ids.has(base)) return base;
    for (var i = 2; ; i++) if (!ids.has(base + "_" + i)) return base + "_" + i;
  }

  function addQuickAsFigure() {
    var spec = (S.quick && S.quick.spec) || "";
    var path = specPath();
    if (!spec || !path) return;
    var m = /^fig\s+([^\s\[:]+)/m.exec(spec);
    var id = m ? uniqueId(m[1]) : null;
    if (m && id !== m[1]) spec = spec.replace(/^(fig\s+)([^\s\[:]+)/m, "$1" + id);
    if (S.mode === "files" && S.file && S.file.path === path && S.fileDirty) {
      oops("project.figs unsaved");
      return;
    }
    api("GET", "/api/file?path=" + enc(path)).then(function (f) {
      var text = f.text.replace(/\s*$/, "") + "\n\n" + spec.replace(/\s*$/, "") + "\n";
      return api("PUT", "/api/file?path=" + enc(path), { text: text, mtime: f.mtime });
    }).then(function (res) {
      toast("added");
      return loadProject().then(function () { if (id) selectFigure(id, true); });
    }).catch(function (e) {
      if (e.status === 409) oops("project.figs changed on disk");
      else oopsErr(e);
    });
  }

  function openWizard() {
    var dlg = byId("wizard");
    var kinds = S.kinds.length ? S.kinds : [{ name: "xy" }];
    fillSelect(byId("wz-kind"), kinds.map(function (k) { return { name: k.name }; }));
    var dss = ((S.project && S.project.datasets) || []).map(function (d) { return { name: d.name }; });
    fillSelect(byId("wz-dataset"), dss, { pick: S.ds || (dss[0] && dss[0].name) });
    byId("wz-error").hidden = true;
    byId("wz-id").value = "";
    wizardKind();
    wizardDataset();
    if (dlg.showModal) dlg.showModal();
    else dlg.setAttribute("open", "");
    byId("wz-id").focus();
  }

  function wizardKind() {
    var name = byId("wz-kind").value;
    var k = S.kinds.filter(function (x) { return x.name === name; })[0];
    var doc = byId("wz-kind-doc");
    if (!k) { doc.textContent = ""; return; }
    var own = (k.fields || []).filter(function (f) { return f.own; });
    var fields = (own.length ? own : k.fields || []).map(function (f) { return f.name; });
    doc.textContent = fields.slice(0, 24).join(", ") + (fields.length > 24 ? ", ..." : "");
    doc.title = k.aliases && k.aliases.length ? k.aliases.join(", ") : "";
  }

  function wizardDataset() {
    var name = byId("wz-dataset").value;
    if (!name) return;
    api("GET", "/api/data/" + enc(name) + "?offset=0&limit=1").then(function (d) {
      var cols = d.columns || [];
      var g = guessXY(cols);
      ["wz-x", "wz-y", "wz-by", "wz-cols", "wz-rows"].forEach(function (id) { clear(byId(id)); });
      fillSelect(byId("wz-x"), cols, { pick: g.x });
      fillSelect(byId("wz-y"), cols, { none: "-", pick: g.y });
      fillSelect(byId("wz-by"), cols, { none: "-", pick: g.by });
      var keys = cols.filter(function (c) { return c.role === "key" || c.role === "series" || !isNumeric(c); });
      fillSelect(byId("wz-cols"), keys, { none: "-" });
      fillSelect(byId("wz-rows"), keys, { none: "-" });
      if (!byId("wz-id").value) byId("wz-id").value = uniqueId(name.replace(/[^\w]/g, "_"));
    }).catch(function (e) {
      byId("wz-error").hidden = false;
      byId("wz-error").textContent = e.message;
    });
  }

  function createFromWizard(ev) {
    ev.preventDefault();
    var body = {
      id: byId("wz-id").value.trim(),
      kind: byId("wz-kind").value,
      dataset: byId("wz-dataset").value,
      x: byId("wz-x").value || null,
      y: byId("wz-y").value || null,
      by: byId("wz-by").value || null,
      cols: byId("wz-cols").value || null,
      rows: byId("wz-rows").value || null,
      size: byId("wz-size").value.trim() || null
    };
    if (!body.id) { byId("wz-id").focus(); return; }
    byId("wz-create").disabled = true;
    api("POST", "/api/figure", body).then(function (res) {
      byId("wizard").close();
      return loadProject().then(function () {
        S.figDirty = false;
        S.figId = null;
        return selectFigure((res && res.id) || body.id, true);
      });
    }).catch(function (e) {
      var err = byId("wz-error");
      err.hidden = false;
      var ds = (e.data && e.data.diagnostics) || [];
      err.textContent = ds.length ? ds.map(function (d) { return d.message; }).join("\n") : e.message;
    }).then(function () { byId("wz-create").disabled = false; });
  }

  function deleteFigure() {
    if (!S.figId) return;
    if (!window.confirm("delete " + S.figId + "?")) return;
    var id = S.figId;
    api("DELETE", "/api/figure/" + enc(id)).then(function () {
      toast("deleted");
      S.figDirty = false;
      S.figId = null;
      S.fig = null;
      return loadProject().then(function () {
        var first = (S.project.figures || [])[0];
        if (first) selectFigure(first.id, true);
      });
    }).catch(function (e) { oopsErr(e); });
  }

  function projectFiles() {
    var f = (S.project && S.project.files) || {};
    var groups = [];
    var proj = [f.spec, f.style, f.toml].filter(Boolean);
    if (proj.length) groups.push(["project", proj]);
    if (f.scripts && f.scripts.length) groups.push(["scripts", f.scripts]);
    return groups;
  }

  function renderFileList() {
    var ul = clear(byId("file-list"));
    var groups = projectFiles();
    if (!groups.length) { ul.appendChild(h("li", { class: "empty", text: "none" })); return; }
    groups.forEach(function (g) {
      ul.appendChild(h("li", { class: "group", text: g[0] }));
      g[1].forEach(function (p) {
        ul.appendChild(h("li", {
          class: S.file && S.file.path === p ? "on" : "",
          title: p,
          text: p,
          onclick: function () { openFile(p); }
        }));
      });
    });
  }

  function isScript(path) {
    var f = (S.project && S.project.files) || {};
    return (f.scripts || []).indexOf(path) >= 0;
  }

  function isRunnable(path) {
    var f = (S.project && S.project.files) || {};
    var run = Array.isArray(f.run) ? f.run : f.scripts || [];
    return run.indexOf(path) >= 0;
  }

  function openFile(path, force) {
    if (!force && S.file && S.file.path === path) return Promise.resolve();
    if (!force && S.fileDirty && !confirmDiscard(S.file.path)) return Promise.resolve();
    return api("GET", "/api/file?path=" + enc(path)).then(function (f) {
      S.file = { path: f.path || path, mtime: f.mtime };
      S.fileBase = f.text || "";
      fileEd.setLang(FE.langOf(path));
      fileEd.setText(S.fileBase, 1);
      fileEd.setReadOnly(false);
      fileEd.setDiagnostics([]);
      setFileDirty(false);
      byId("conflict").hidden = true;
      clear(byId("spec-diagnostics"));
      specState("");
      try { setPref("file", path); } catch (e) { return; }
      syncFilesChrome();
      renderFileList();
    }).catch(function (e) { oopsErr(e, path); });
  }

  function syncFilesChrome() {
    var files = S.mode === "files";
    var path = S.file && S.file.path;
    var ro = !!(files && S.file && S.file.readonly);
    byId("spec-label").textContent = files ? "file" : "spec";
    byId("spec-title").textContent = files ? ((ro ? S.file.label : path) || "") : (S.figId || "");
    byId("spec-ro").hidden = !ro;
    byId("spec-save").hidden = ro;
    byId("spec-revert").hidden = ro;
    byId("run-btn").hidden = !(files && path && isRunnable(path));
    byId("stop-btn").hidden = !(files && S.running);
    byId("run-btn").disabled = !!S.running;
  }

  function saveFile(overwrite) {
    if (!S.file || S.saving || S.file.readonly) return Promise.resolve();
    var path = S.file.path;
    var text = fileEd.getText();
    S.saving = true;
    specState("saving");
    var needsBuild = !isScript(path);
    if (needsBuild) setBuilding(true);
    var pre = overwrite ? api("GET", "/api/file?path=" + enc(path)).then(function (f) { return f.mtime; }) : Promise.resolve(S.file.mtime);
    return pre.then(function (mtime) {
      return api("PUT", "/api/file?path=" + enc(path), { text: text, mtime: mtime });
    }).then(function (res) {
      byId("conflict").hidden = true;
      var diags = (res && res.diagnostics) || [];
      fileEd.setDiagnostics(diags);
      renderDiagList(byId("spec-diagnostics"), diags, fileEd);
      if (fileEd.getText() === text) {
        S.fileBase = text;
        setFileDirty(false);
      }
      if (res && res.ok === false) {
        specState("not saved");
        oopsDiags(diags);
      } else {
        specState("saved");
      }
      if (res && res.mtime !== undefined) {
        S.file.mtime = res.mtime;
        return null;
      }
      return api("GET", "/api/file?path=" + enc(path)).then(function (f) {
        if (S.file && S.file.path === path) S.file.mtime = f.mtime;
      });
    }).catch(function (e) {
      if (e.status === 409) {
        byId("conflict").hidden = false;
        specState("conflict");
        oops(path + " changed on disk");
      } else {
        specState("not saved");
        oopsErr(e);
        if (e.data && e.data.diagnostics) {
          fileEd.setDiagnostics(e.data.diagnostics);
          renderDiagList(byId("spec-diagnostics"), e.data.diagnostics, fileEd);
        }
      }
    }).then(function () {
      S.saving = false;
      if (needsBuild) setBuilding(false);
      refreshProjectSoon();
      if (S.figId && !S.figDirty) loadFigure(S.figId, true);
    });
  }

  function consoleLine(text, cls) {
    var c = byId("console");
    var near = c.scrollHeight - c.scrollTop - c.clientHeight < 40;
    c.appendChild(h("div", { class: cls || "", text: text }));
    while (c.childNodes.length > 5000) c.removeChild(c.firstChild);
    if (near) c.scrollTop = c.scrollHeight;
  }

  function runScript() {
    if (!S.file || !isRunnable(S.file.path)) return;
    var go = function () {
      return api("POST", "/api/run", { path: S.file.path }).then(function () {
        S.running = S.file.path;
        byId("run-state").textContent = "running";
        S.lastErr = "";
        consoleLine("$ python " + S.running, "sys");
        syncFilesChrome();
        updateBuildState();
      }).catch(function (e) {
        var msg = e.status === 409 ? "already running" : e.message;
        consoleLine(msg, "bad");
        if (!e.shown) oops(msg);
      });
    };
    if (S.fileDirty) {
      if (!window.confirm("save first?")) return go();
      return saveFile(false).then(go);
    }
    return go();
  }

  function stopScript() {
    api("POST", "/api/run/stop", {}).then(function () {
      consoleLine("stopping", "sys");
    }).catch(function (e) { consoleLine(e.message, "bad"); oopsErr(e); });
  }

  function setMode(mode, quiet) {
    if (mode === S.mode) return;
    S.mode = mode;
    document.body.classList.toggle("files-mode", mode === "files");
    byId("mode-figures").classList.toggle("on", mode === "figures");
    byId("mode-files").classList.toggle("on", mode === "files");
    byId("figures-list-pane").hidden = mode !== "figures";
    byId("files-list-pane").hidden = mode !== "files";
    specEd.show(mode === "figures");
    fileEd.show(mode === "files");
    byId("console-pane").hidden = mode !== "files";
    byId("delete-figure").hidden = mode !== "figures";
    byId("spec-dirty").hidden = !(mode === "files" ? S.fileDirty : S.figDirty);
    byId("conflict").hidden = true;
    clear(byId("spec-diagnostics"));
    specState("");
    setView(S.view);
    syncFilesChrome();
    syncSave();
    if (mode === "files" && !S.file && !quiet) {
      var groups = projectFiles();
      var want = pref("file", "");
      var all = [].concat.apply([], groups.map(function (g) { return g[1]; }));
      var p = all.indexOf(want) >= 0 ? want : all[0];
      if (p) openFile(p, true);
    }
  }

  function revert() {
    if (S.mode === "files") {
      if (S.file && !S.file.readonly) openFile(S.file.path, true);
      return;
    }
    if (!S.fig) return;
    specEd.setText(S.figBase, S.fig.start_line || 1);
    specEd.setDiagnostics(specDiags(S.fig.diagnostics));
    clear(byId("spec-diagnostics"));
    setFigDirty(false);
    specState("");
  }

  var sse = { live: false, es: null };
  function disconnect() {
    if (sse.es) {
      try { sse.es.close(); } catch (e) { sse.es = null; }
    }
    sse.es = null;
    sse.live = false;
  }

  function wake() {
    if (sse.es) return;
    connect();
    refreshProjectSoon();
    if (S.figId && !S.saving && !S.figDirty) loadFigure(S.figId, false);
  }

  function connect() {
    var url = "/events" + (token() ? "?token=" + enc(token()) : "");
    var es;
    try { es = new EventSource(url); } catch (e) { return; }
    sse.es = es;
    es.onopen = function () {
      sse.live = true;
      byId("sse-dot").className = "dot live";
      byId("sse-dot").title = "live";
      updateBuildState();
    };
    es.onerror = function () {
      sse.live = false;
      byId("sse-dot").className = "dot off";
      byId("sse-dot").title = "offline";
    };
    es.addEventListener("hello", function (ev) {
      var d = parse(ev.data);
      if (d.progress) onProgress(d.progress);
      S.focusSent = null;
      sendFocus(true);
    });
    es.addEventListener("progress", function (ev) { onProgress(parse(ev.data)); });
    es.addEventListener("build", function (ev) { onBuild(parse(ev.data)); });
    es.addEventListener("preview", function (ev) { onPreview(parse(ev.data)); });
    es.addEventListener("diagnostics", function (ev) { onDiagnostics(parse(ev.data)); });
    es.addEventListener("files", function (ev) { onFiles(parse(ev.data)); });
    es.addEventListener("run", function (ev) {
      var d = parse(ev.data);
      if (!S.running && d.script) S.running = d.script;
      var line = d.line === undefined ? "" : String(d.line).replace(/\n$/, "");
      if (d.stream === "stderr" && line.trim()) S.lastErr = line.trim();
      consoleLine(line, d.stream === "stderr" ? "err" : "");
    });
    es.addEventListener("runend", function (ev) {
      var d = parse(ev.data);
      consoleLine("exit " + d.code, d.code === 0 ? "sys" : "bad");
      byId("run-state").textContent = "exit " + d.code;
      if (d.code !== 0 && !d.stopped) oops((d.script || S.running || "script").split("/").pop() + " exit " + d.code + (S.lastErr ? ": " + S.lastErr : ""));
      S.running = null;
      syncFilesChrome();
      updateBuildState();
      refreshProjectSoon();
      if (S.ds) loadData();
    });
  }

  function parse(s) {
    try { return JSON.parse(s) || {}; } catch (e) { return {}; }
  }

  function onPreview(d) {
    if (!S.fig || d.figure !== S.figId || !d.outputs || !d.outputs.length) return;
    S.fig.preview = S.fig.preview || {};
    S.fig.preview[d.medium] = { outputs: d.outputs, stamp: d.stamp };
    renderRender();
  }

  function onDiagnostics(d) {
    if (!S.fig || d.figure !== S.figId || S.saving) return;
    S.fig.diagnostics = d.diagnostics || [];
    specEd.setDiagnostics(specDiags(S.fig.diagnostics));
    renderRender();
  }

  function onBuild(d) {
    if (d.stamp) S.stamp = String(d.stamp);
    S.lastBuildAt = Date.now();
    S.lastBuildOk = d.ok !== false;
    if (S.figId && (d.figures || []).indexOf(S.figId) >= 0) S.fullPending = false;
    if (!S.saving) setBuilding(!!S.fullPending);
    tick();
    updateBuildState();
    refreshProjectSoon();
    var figs = d.figures || [];
    if (S.figId && (d.failed || []).indexOf(S.figId) >= 0 && !S.saving) {
      var mine = (d.diagnostics || []).filter(function (x) { return levelOf(x) === "error" && (!x.figure || x.figure === S.figId); });
      if (mine.length) {
        figErrSeen[S.figId] = mine.map(function (x) { return x.line + ":" + x.message; }).join("|");
        oopsDiags(mine);
      }
    }
    if (S.figId && !S.saving && (!figs.length || figs.indexOf(S.figId) >= 0)) loadFigure(S.figId, false);
  }

  function onFiles(d) {
    var paths = d.paths || [];
    refreshProjectSoon();
    if (S.file && paths.indexOf(S.file.path) >= 0 && !S.saving) {
      if (S.fileDirty) byId("conflict").hidden = false;
      else openFile(S.file.path, true);
    }
    var spec = specPath();
    if (spec && paths.indexOf(spec) >= 0 && S.figId && !S.saving) loadFigure(S.figId, false);
    if (S.ds && paths.some(function (p) { return p.indexOf("/" + S.ds + ".") >= 0 || p.indexOf(S.ds + ".") === 0; })) loadData();
  }

  function dragSplit(handle, onMove, onEnd) {
    handle.addEventListener("mousedown", function (ev) {
      ev.preventDefault();
      document.body.style.userSelect = "none";
      var move = function (e) { onMove(e); };
      var up = function () {
        document.removeEventListener("mousemove", move);
        document.removeEventListener("mouseup", up);
        document.body.style.userSelect = "";
        if (onEnd) onEnd();
      };
      document.addEventListener("mousemove", move);
      document.addEventListener("mouseup", up);
    });
  }

  function wire() {
    var root = document.documentElement;
    var specH = pref("specH", "");
    if (specH) byId("middle").style.setProperty("--spec-h", specH);
    var rightW = pref("rightW", "");
    if (rightW) root.style.setProperty("--right-w", rightW);
    dragSplit(byId("splitter"), function (e) {
      var r = byId("middle").getBoundingClientRect();
      var px = Math.max(120, Math.min(r.height - 140, e.clientY - r.top - 14));
      byId("middle").style.setProperty("--spec-h", px + "px");
    }, function () { setPref("specH", byId("middle").style.getPropertyValue("--spec-h")); });
    dragSplit(byId("col-splitter"), function (e) {
      var w = Math.max(360, Math.min(window.innerWidth - 640, window.innerWidth - e.clientX));
      root.style.setProperty("--right-w", w + "px");
    }, function () { setPref("rightW", root.style.getPropertyValue("--right-w")); });

    Array.prototype.forEach.call(byId("modes").querySelectorAll("a"), function (a) {
      a.addEventListener("click", function (ev) { ev.preventDefault(); setMode(a.getAttribute("data-mode")); });
    });
    byId("figure-filter").addEventListener("input", renderFigList);
    byId("figure-filter").addEventListener("keydown", function (ev) {
      if (ev.key === "Enter") {
        var first = byId("figure-list").querySelector("li[data-id]");
        if (first) selectFigure(first.getAttribute("data-id"));
      }
    });
    byId("new-figure").addEventListener("click", openWizard);
    byId("delete-figure").addEventListener("click", deleteFigure);
    byId("spec-save").addEventListener("click", saveActive);
    byId("spec-revert").addEventListener("click", revert);
    byId("run-btn").addEventListener("click", runScript);
    byId("stop-btn").addEventListener("click", stopScript);
    byId("run-clear").addEventListener("click", function () { clear(byId("console")); });
    byId("conflict-reload").addEventListener("click", function () { if (S.file) openFile(S.file.path, true); });
    byId("conflict-overwrite").addEventListener("click", function () { saveFile(true); });
    byId("nav-back").addEventListener("click", function () { goBack(); });

    Array.prototype.forEach.call(byId("data-views").querySelectorAll("a"), function (a) {
      a.addEventListener("click", function (ev) { ev.preventDefault(); setView(a.getAttribute("data-view")); });
    });
    byId("data-filter").addEventListener("keydown", function (ev) {
      if (ev.key === "Enter") {
        S.q = byId("data-filter").value.trim();
        S.offset = 0;
        loadData();
      }
    });
    byId("data-filter").addEventListener("search", function () {
      if (!byId("data-filter").value && S.q) {
        S.q = "";
        S.offset = 0;
        loadData();
      }
    });
    byId("page-prev").addEventListener("click", function () { S.offset = Math.max(0, S.offset - S.limit); loadData(); });
    byId("page-next").addEventListener("click", function () { S.offset += S.limit; loadData(); });
    byId("meta-save").addEventListener("click", saveMeta);
    byId("meta-revert").addEventListener("click", function () { S.metaEdits = {}; renderColumns(); });
    byId("qp-go").addEventListener("click", quickPlot);
    ["qp-kind", "qp-x", "qp-y", "qp-by", "qp-logx", "qp-logy"].forEach(function (id) {
      byId(id).addEventListener("change", function () { if (S.quick && S.quick.spec) quickPlot(); });
    });
    byId("qp-copy").addEventListener("click", function () { if (S.quick) copyText(S.quick.spec); });
    byId("qp-add").addEventListener("click", addQuickAsFigure);

    Array.prototype.forEach.call(byId("media-toggle").querySelectorAll("a"), function (a) {
      a.addEventListener("click", function (ev) {
        ev.preventDefault();
        S.medium = a.getAttribute("data-medium");
        S.step = 0;
        S.variant = 0;
        setPref("medium", S.medium);
        renderRender();
      });
    });
    byId("fit-toggle").addEventListener("change", function () {
      S.fit = byId("fit-toggle").checked;
      setPref("fit", S.fit ? "1" : "0");
      renderRender();
    });

    byId("wz-kind").addEventListener("change", wizardKind);
    byId("wz-dataset").addEventListener("change", wizardDataset);
    byId("wizard-form").addEventListener("submit", createFromWizard);
    byId("wz-cancel").addEventListener("click", function () { byId("wizard").close(); });

    document.addEventListener("keydown", function (ev) {
      if (ev.key === "Meta" || ev.key === "Control") {
        var on = FE.isMod(ev);
        specEd.modKey(on);
        fileEd.modKey(on);
      }
      if (ev.defaultPrevented) return;
      var mod = ev.metaKey || ev.ctrlKey;
      if (mod && ev.key === "[" && !ev.shiftKey && !ev.altKey) {
        ev.preventDefault();
        goBack();
        return;
      }
      if (mod && (ev.key === "s" || ev.key === "S")) {
        ev.preventDefault();
        saveActive();
        return;
      }
      if (ev.key === "Escape") {
        var box = byId("oops");
        if (box.childNodes.length) { clear(box); ev.preventDefault(); }
        return;
      }
      var tag = ((ev.target && ev.target.tagName) || "").toLowerCase();
      if ((ev.key === "ArrowLeft" || ev.key === "ArrowRight") && !mod && S.mode === "figures" &&
          tag !== "input" && tag !== "textarea" && tag !== "select") {
        if (stepBy(ev.key === "ArrowRight" ? 1 : -1)) ev.preventDefault();
        return;
      }
      if ((ev.key === "ArrowDown" || ev.key === "ArrowUp") && !mod && S.mode === "figures" &&
          tag !== "input" && tag !== "textarea" && tag !== "select") {
        var ids = Array.prototype.map.call(byId("figure-list").querySelectorAll("li[data-id]"), function (li) { return li.getAttribute("data-id"); });
        if (!ids.length) return;
        var at = ids.indexOf(S.figId);
        var next = ev.key === "ArrowDown" ? Math.min(ids.length - 1, at + 1) : Math.max(0, at - 1);
        if (at < 0) next = 0;
        if (ids[next] !== S.figId) { ev.preventDefault(); selectFigure(ids[next]); }
      }
    });
    document.addEventListener("keyup", function (ev) {
      if (ev.key === "Meta" || ev.key === "Control") {
        specEd.modKey(false);
        fileEd.modKey(false);
      }
    });
    window.addEventListener("blur", function () {
      specEd.modKey(false);
      fileEd.modKey(false);
    });
    window.addEventListener("beforeunload", function (ev) {
      if (S.figDirty || S.fileDirty) {
        ev.preventDefault();
        ev.returnValue = "";
      }
    });
    window.addEventListener("pagehide", disconnect);
    window.addEventListener("pageshow", function (ev) { if (ev && ev.persisted) wake(); });
    document.addEventListener("visibilitychange", function () {
      if (document.hidden) disconnect();
      else wake();
    });
    window.addEventListener("hashchange", function () {
      var id = hashFig();
      if (id && id !== S.figId) selectFigure(id);
    });
    setInterval(tick, 500);
  }

  function hashFig() {
    var m = /fig=([^&]+)/.exec(location.hash || "");
    return m ? decodeURIComponent(m[1]) : null;
  }

  function boot() {
    wire();
    byId("fit-toggle").checked = S.fit;
    setView("table");
    syncFilesChrome();
    api("GET", "/api/kinds").then(function (ks) {
      S.kinds = Array.isArray(ks) ? ks : (ks && ks.kinds) || [];
      var set = new Set();
      S.kinds.forEach(function (k) { set.add(k.name); (k.aliases || []).forEach(function (a) { set.add(a); }); });
      S.kindSet = set;
      specEd.setKinds(set);
      fileEd.setKinds(set);
    }).catch(function () { return null; });
    loadProject().then(function (p) {
      if (p.running) {
        S.running = p.running;
        byId("run-state").textContent = "running";
      }
      if (p.building) setBuilding(true);
      if (p.stale) S.stale = p.stale;
      if (p.progress) onProgress({ done: p.progress.done, total: p.progress.total, current: p.progress.current, stale: p.stale });
      var want = hashFig();
      var ids = (p.figures || []).map(function (f) { return f.id; });
      var id = ids.indexOf(want) >= 0 ? want : ids[0];
      if (id) selectFigure(id, true);
      else renderRender();
    }).catch(function (e) {
      byId("project-name").textContent = e.status === 403 || e.status === 401 ? "bad token" : "offline";
    });
    connect();
    tick();
  }

  window.FigStudio = { state: S, api: api, select: selectFigure, oops: oops, goTo: goTo, back: goBack, nav: NAV, editors: { spec: specEd, file: fileEd } };
  boot();
})();
