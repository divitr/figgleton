(function () {
  "use strict";

  function esc(s) {
    return s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }

  function span(cls, text) {
    return text ? '<span class="t-' + cls + '">' + esc(text) + "</span>" : "";
  }

  var HEX = /^#[0-9A-Fa-f]{3,8}(?=$|[\s,;)\]])/;
  var HEX_IN = /#(?:[0-9A-Fa-f]{8}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{3,4})(?![0-9A-Za-z_])/g;

  function hexSpan(h, spaced) {
    var ok = /^#(?:[0-9A-Fa-f]{3,4}|[0-9A-Fa-f]{6}|[0-9A-Fa-f]{8})$/.test(h);
    if (!ok) return '<span class="t-hex">' + esc(h) + "</span>";
    if (spaced) return '<span class="t-hex sw" style="--sw:' + h + '">' + esc(h) + "</span>";
    return '<span class="t-hex sw over" style="--sw:' + h + '"><span class="hash">#</span>' + esc(h.slice(1)) + "</span>";
  }

  function stringSpan(text) {
    if (!text) return "";
    var out = "";
    var at = 0;
    var m;
    HEX_IN.lastIndex = 0;
    while ((m = HEX_IN.exec(text)) !== null) {
      out += esc(text.slice(at, m.index)) + hexSpan(m[0], m.index > 0 && /\s/.test(text[m.index - 1]));
      at = m.index + m[0].length;
    }
    if (!at) return span("s", text);
    return '<span class="t-s">' + out + esc(text.slice(at)) + "</span>";
  }

  function scanMath(text, i) {
    var j = text.indexOf("$", i + 1);
    return j < 0 ? text.length : j + 1;
  }

  function stringHtml(s) {
    var out = "";
    var i = 0;
    var buf = "";
    while (i < s.length) {
      if (s[i] === "$") {
        var j = scanMath(s, i);
        if (j <= s.length && s.slice(i, j).length > 1 && s[j - 1] === "$") {
          out += stringSpan(buf);
          buf = "";
          out += span("m", s.slice(i, j));
          i = j;
          continue;
        }
      }
      if (s[i] === "{") {
        var k = s.indexOf("}", i);
        if (k > i) {
          out += stringSpan(buf);
          buf = "";
          out += span("tpl", s.slice(i, k + 1));
          i = k + 1;
          continue;
        }
      }
      buf += s[i];
      i += 1;
    }
    return out + stringSpan(buf);
  }

  function figsRest(text, lead) {
    var out = "";
    var i = 0;
    var plain = "";
    function flush() {
      if (plain) {
        out += plainFigs(plain);
        plain = "";
      }
    }
    while (i < text.length) {
      var c = text[i];
      if (c === "#") {
        var hm = HEX.exec(text.slice(i));
        if (hm) {
          flush();
          out += hexSpan(hm[0], i > 0 && /\s/.test(text[i - 1]));
          i += hm[0].length;
          continue;
        }
        if (i === 0 ? lead : /\s/.test(text[i - 1])) {
          flush();
          out += span("c", text.slice(i));
          return out;
        }
      }
      if (c === '"') {
        flush();
        var j = text.indexOf('"', i + 1);
        j = j < 0 ? text.length : j + 1;
        out += stringHtml(text.slice(i, j));
        i = j;
        continue;
      }
      if (c === "$") {
        var k = text.indexOf("$", i + 1);
        if (k > i) {
          flush();
          out += span("m", text.slice(i, k + 1));
          i = k + 1;
          continue;
        }
      }
      if (c === "-" && text[i + 1] === ">") {
        flush();
        out += span("a", "->");
        i += 2;
        continue;
      }
      plain += c;
      i += 1;
    }
    flush();
    return out;
  }

  function plainFigs(s) {
    return esc(s)
      .replace(/(^|[\s,;(=])(-?\d+(?:\.\d+)?(?:e[+-]?\d+)?(?:in|pt|cm|mm|%)?)(?=$|[\s,;)]|\.\.)/gi, function (_, a, b) {
        return a + '<span class="t-n">' + b + "</span>";
      })
      .replace(/(^|[\s;])([A-Za-z_][\w.\-]*)(\s*=\s)/g, function (_, a, b, c) {
        return a + '<span class="t-mk">' + b + "</span>" + c;
      })
      .replace(/(\.\.)/g, '<span class="t-a">$1</span>');
  }

  function highlightFigs(lines, kinds) {
    var out = [];
    var inFig = false;
    for (var n = 0; n < lines.length; n++) {
      var line = lines[n];
      var m;
      var html;
      if ((m = /^(fig)(\s+)([^\s\[:#]+)(\s*)(\[[^\]]*\])?(\s*:)(.*)$/.exec(line))) {
        inFig = true;
        html = span("kw", m[1]) + m[2] + span("id", m[3]) + m[4] + span("q", m[5] || "") + span("p", m[6]) + figsRest(m[7]);
      } else if (/^\S/.test(line)) {
        inFig = false;
        if ((m = /^([A-Za-z_][\w\-]*)(\[[^\]]*\])?(\s*:)(.*)$/.exec(line))) {
          html = span("f", m[1]) + span("q", m[2] || "") + span("p", m[3]) + figsRest(m[4]);
        } else {
          html = figsRest(line, true);
        }
      } else if ((m = /^(\s+)([A-Za-z_][\w\-]*)(\s+)([^\s:#]+)?(\s*:)(.*)$/.exec(line)) && inFig && (kinds.has(m[2]) || (!kinds.size && m[1].length === 2))) {
        html = m[1] + span("k", m[2]) + m[3] + span("id", m[4] || "") + span("p", m[5]) + figsRest(m[6]);
      } else if ((m = /^(\s+)([A-Za-z_][\w\-]*)(:)(.*)$/.exec(line)) && inFig && kinds.has(m[2])) {
        html = m[1] + span("k", m[2]) + span("p", m[3]) + figsRest(m[4]);
      } else if ((m = /^(\s+)([A-Za-z_][\w\-]*)(\[[^\]]*\])?(\s*:)(.*)$/.exec(line))) {
        html = m[1] + span("f", m[2]) + span("q", m[3] || "") + span("p", m[4]) + figsRest(m[5]);
      } else if ((m = /^(\s+)("[^"]*"|\*|[^\s=#"]+)(\s*=\s)(.*)$/.exec(line))) {
        html = m[1] + (m[2][0] === '"' ? span("dk", m[2]) : span("dk", m[2])) + m[3] + figsRest(m[4], true);
      } else if ((m = /^(\s+)([A-Za-z_][\w\-]*)(\s*)(#(?![0-9A-Fa-f]{3,8}(?:$|[\s,;)\]])).*)?$/.exec(line))) {
        html = m[1] + span("fl", m[2]) + m[3] + span("c", m[4] || "");
      } else {
        html = figsRest(line, true);
      }
      out.push(html);
    }
    return out;
  }

  var PY_KW = new Set(("False None True and as assert async await break class continue def del elif else except " +
    "finally for from global if import in is lambda nonlocal not or pass raise return try while with yield match case").split(" "));
  var PY_BI = new Set("self print len range dict list tuple set str int float bool open super isinstance zip enumerate".split(" "));

  function highlightPy(lines) {
    var out = [];
    var triple = null;
    for (var n = 0; n < lines.length; n++) {
      var line = lines[n];
      var html = "";
      var i = 0;
      if (triple) {
        var e = line.indexOf(triple);
        if (e < 0) {
          out.push(span("s", line));
          continue;
        }
        html += span("s", line.slice(0, e + 3));
        i = e + 3;
        triple = null;
      }
      var word = "";
      var flushWord = function () {
        if (!word) return;
        if (PY_KW.has(word)) html += span("kw", word);
        else if (PY_BI.has(word)) html += span("bi", word);
        else if (/^\d/.test(word)) html += span("n", word);
        else html += esc(word);
        word = "";
      };
      var prevKw = "";
      while (i < line.length) {
        var c = line[i];
        if (/[\w.]/.test(c) && !(c === "." && !/^\d/.test(word))) {
          word += c;
          i += 1;
          continue;
        }
        if (word) {
          var w = word;
          if (prevKw === "def" || prevKw === "class") {
            html += span("id", w);
            word = "";
          } else {
            flushWord();
          }
          prevKw = PY_KW.has(w) ? w : "";
        }
        if (c === "#") {
          html += span("c", line.slice(i));
          i = line.length;
          break;
        }
        if (c === '"' || c === "'") {
          var q3 = line.substr(i, 3);
          if (q3 === '"""' || q3 === "'''") {
            var end = line.indexOf(q3, i + 3);
            if (end < 0) {
              html += span("s", line.slice(i));
              triple = q3;
              i = line.length;
              break;
            }
            html += span("s", line.slice(i, end + 3));
            i = end + 3;
            continue;
          }
          var j = i + 1;
          while (j < line.length && line[j] !== c) {
            if (line[j] === "\\") j += 1;
            j += 1;
          }
          html += stringHtml(line.slice(i, j + 1));
          i = j + 1;
          continue;
        }
        if (c === "@" && /^\s*$/.test(line.slice(0, i))) {
          var mm = /^@[\w.]+/.exec(line.slice(i));
          if (mm) {
            html += span("q", mm[0]);
            i += mm[0].length;
            continue;
          }
        }
        html += esc(c);
        i += 1;
      }
      if (word) {
        if (prevKw === "def" || prevKw === "class") {
          html += span("id", word);
          word = "";
        } else flushWord();
      }
      out.push(html);
    }
    return out;
  }

  function highlightToml(lines) {
    return lines.map(function (line) {
      var m;
      if ((m = /^(\s*)(\[\[?[^\]]*\]\]?)(\s*)(#.*)?$/.exec(line))) return m[1] + span("kw", m[2]) + m[3] + span("c", m[4] || "");
      if ((m = /^(\s*)([\w.\-"]+)(\s*=\s*)(.*)$/.exec(line))) return m[1] + span("f", m[2]) + m[3] + tomlValue(m[4]);
      return tomlValue(line);
    });
  }

  function tomlValue(text) {
    var out = "";
    var i = 0;
    var plain = "";
    while (i < text.length) {
      var c = text[i];
      if (c === "#") {
        out += plainToml(plain) + span("c", text.slice(i));
        return out;
      }
      if (c === '"' || c === "'") {
        var j = text.indexOf(c, i + 1);
        j = j < 0 ? text.length : j + 1;
        out += plainToml(plain) + stringSpan(text.slice(i, j));
        plain = "";
        i = j;
        continue;
      }
      plain += c;
      i += 1;
    }
    return out + plainToml(plain);
  }

  function plainToml(s) {
    return esc(s).replace(/\b(true|false|-?\d[\d_.e+\-]*)\b/g, '<span class="t-n">$1</span>');
  }

  function highlight(lang, lines, kinds) {
    if (lang === "figs") return highlightFigs(lines, kinds);
    if (lang === "py") return highlightPy(lines);
    if (lang === "toml") return highlightToml(lines);
    return lines.map(esc);
  }

  function langOf(path) {
    if (/\.figs$/.test(path)) return "figs";
    if (/\.py$/.test(path)) return "py";
    if (/\.toml$/.test(path)) return "toml";
    return "text";
  }

  function Editor(host, opts) {
    this.opts = opts || {};
    this.lang = this.opts.lang || "figs";
    this.kinds = this.opts.kinds || new Set();
    this.firstLine = 1;
    this.diags = [];
    this.root = document.createElement("div");
    this.root.className = "ed";
    this.root.innerHTML =
      '<div class="ed-gutter"><div class="ed-gutter-inner"></div></div>' +
      '<div class="ed-body"><pre class="ed-hl" aria-hidden="true"></pre>' +
      '<textarea class="ed-ta" spellcheck="false" autocapitalize="off" autocomplete="off" wrap="off"></textarea>' +
      '<div class="ed-link" hidden style="position:absolute;pointer-events:none"></div>' +
      '<span class="ed-measure" aria-hidden="true" style="position:absolute;visibility:hidden;left:0;top:0;white-space:pre;pointer-events:none">0000000000</span></div>';
    host.appendChild(this.root);
    this.gutter = this.root.querySelector(".ed-gutter-inner");
    this.hl = this.root.querySelector(".ed-hl");
    this.ta = this.root.querySelector(".ed-ta");
    this.link = this.root.querySelector(".ed-link");
    this.measure = this.root.querySelector(".ed-measure");
    this.pending = false;
    this.version = 0;
    this.hits = {};
    this.hot = null;
    this.mouse = null;
    this.flashLine = 0;
    var self = this;
    this.ta.addEventListener("input", function () {
      self.version += 1;
      self.hits = {};
      self.unlink();
      self.schedule();
      if (self.opts.onChange) self.opts.onChange(self.ta.value);
    });
    this.ta.addEventListener("scroll", function () { self.sync(); });
    this.ta.addEventListener("keydown", function (ev) { self.key(ev); });
    this.ta.addEventListener("mousemove", function (ev) {
      self.mouse = { x: ev.clientX, y: ev.clientY };
      if (isMod(ev)) self.probe();
      else self.unlink();
    });
    this.ta.addEventListener("mouseleave", function () { self.mouse = null; self.unlink(); });
    this.ta.addEventListener("blur", function () { self.unlink(); });
    this.ta.addEventListener("mousedown", function (ev) {
      if (!isMod(ev) || !self.opts.resolve || ev.button) return;
      ev.preventDefault();
      self.mouse = { x: ev.clientX, y: ev.clientY };
      var at = self.posAt(ev.clientX, ev.clientY);
      if (!at) return;
      self.lookup(at.line, at.col).then(function (r) {
        if (r && r.kind && self.opts.onGoto) {
          self.unlink();
          self.opts.onGoto(r);
        }
      });
    });
    this.render();
  }

  var MAC = /Mac|iPhone|iPad/.test((typeof navigator !== "undefined" && (navigator.platform || navigator.userAgent)) || "");

  function isMod(ev) { return MAC ? !!ev.metaKey && !ev.ctrlKey : !!ev.ctrlKey && !ev.metaKey; }

  var WORD = /[\w.!\-]/;

  function wordAt(line, col) {
    var q = [];
    for (var i = 0; i < line.length; i++) if (line[i] === '"' && (i === 0 || line[i - 1] !== "\\")) q.push(i);
    for (var k = 0; k + 1 < q.length; k += 2) {
      if (q[k] < col && col <= q[k + 1]) return { word: line.slice(q[k] + 1, q[k + 1]), start: q[k], end: q[k + 1] + 1 };
    }
    var s = Math.min(col, line.length);
    var e = s;
    while (s > 0 && WORD.test(line[s - 1])) s -= 1;
    while (e < line.length && WORD.test(line[e])) e += 1;
    var w = line.slice(s, e).replace(/\.+$/, "");
    if (!w) return null;
    return { word: w, start: s, end: s + w.length };
  }

  Editor.prototype.metrics = function () {
    var cs = typeof getComputedStyle === "function" ? getComputedStyle(this.ta) : {};
    var lh = parseFloat(cs.lineHeight) || 19;
    var r = this.measure.getBoundingClientRect ? this.measure.getBoundingClientRect() : { width: 0 };
    var cw = r.width > 0 && r.width < 200 ? r.width / 10 : 7.5;
    return { lh: lh, cw: cw, padL: parseFloat(cs.paddingLeft) || 12, padT: parseFloat(cs.paddingTop) || 8 };
  };

  Editor.prototype.posAt = function (x, y) {
    var r = this.ta.getBoundingClientRect();
    var m = this.metrics();
    var line = Math.floor((y - r.top + this.ta.scrollTop - m.padT) / m.lh);
    var col = Math.floor((x - r.left + this.ta.scrollLeft - m.padL) / m.cw);
    var lines = this.ta.value.split("\n");
    if (line < 0 || line >= lines.length || col < 0 || col >= lines[line].length) return null;
    return { line: line + 1, col: col };
  };

  Editor.prototype.lookup = function (line, col) {
    var text = this.ta.value.split("\n")[line - 1] || "";
    var w = wordAt(text, col);
    if (!w || !this.opts.resolve || !/[A-Za-z_]/.test(w.word)) return Promise.resolve(null);
    var key = this.version + ":" + line + ":" + w.start;
    if (!this.hits[key]) {
      this.hits[key] = Promise.resolve(this.opts.resolve(this.ta.value, line, col)).then(function (r) {
        return r && r.kind ? r : null;
      }, function () { return null; });
    }
    return this.hits[key];
  };

  Editor.prototype.probe = function () {
    if (!this.mouse || !this.opts.resolve) return;
    var at = this.posAt(this.mouse.x, this.mouse.y);
    if (!at) { this.unlink(); return; }
    var self = this;
    var v = this.version;
    this.lookup(at.line, at.col).then(function (r) {
      if (v !== self.version || !self.mouse) return;
      var now = self.posAt(self.mouse.x, self.mouse.y);
      if (!r || !now || now.line !== at.line) { self.unlink(); return; }
      self.showLink(at.line, r.start, r.end);
    });
  };

  Editor.prototype.showLink = function (line, start, end) {
    var m = this.metrics();
    var el = this.link;
    el.style.top = (m.padT + (line - 1) * m.lh - this.ta.scrollTop) + "px";
    el.style.left = (m.padL + start * m.cw - this.ta.scrollLeft) + "px";
    el.style.width = Math.max(1, (end - start) * m.cw) + "px";
    el.style.height = m.lh + "px";
    el.hidden = false;
    this.hot = { line: line, start: start, end: end };
    this.root.classList.add("linking");
  };

  Editor.prototype.unlink = function () {
    if (!this.hot && this.link.hidden) return;
    this.link.hidden = true;
    this.hot = null;
    this.root.classList.remove("linking");
  };

  Editor.prototype.modKey = function (down) {
    if (down) this.probe();
    else this.unlink();
  };

  Editor.prototype.caretLine = function () {
    var v = this.ta.value.slice(0, this.ta.selectionStart || 0);
    return v.split("\n").length + this.firstLine - 1;
  };

  Editor.prototype.flash = function (line) {
    var self = this;
    this.flashLine = line - this.firstLine + 1;
    this.render();
    clearTimeout(this.flashTimer);
    this.flashTimer = setTimeout(function () { self.flashLine = 0; self.render(); }, 1600);
  };

  Editor.prototype.setReadOnly = function (on) {
    this.ta.readOnly = !!on;
    this.root.classList.toggle("ro", !!on);
  };

  Editor.prototype.schedule = function () {
    var self = this;
    if (this.pending) return;
    this.pending = true;
    requestAnimationFrame(function () {
      self.pending = false;
      self.render();
    });
  };

  Editor.prototype.render = function () {
    var lines = this.ta.value.split("\n");
    var html = highlight(this.lang, lines, this.kinds);
    var marks = {};
    var tips = {};
    var rank = { error: 3, warning: 2, info: 1 };
    this.diags.forEach(function (d) {
      if (d.local >= 1 && d.local <= lines.length) {
        var prev = marks[d.local];
        if (!prev || rank[lvl(d.level)] > rank[lvl(prev)]) marks[d.local] = d.level;
        var m = String(d.message || "").split("\n")[0];
        tips[d.local] = tips[d.local] ? tips[d.local] + " | " + m : m;
      }
    });
    var body = [];
    var gut = [];
    for (var i = 0; i < html.length; i++) {
      var lv = marks[i + 1];
      var cls = (lv ? " d-" + lvl(lv) : "") + (this.flashLine === i + 1 ? " flash" : "");
      body.push('<div class="l' + cls + '">' + (html[i] || "") + "</div>");
      var tip = tips[i + 1] ? ' title="' + esc(tips[i + 1]).replace(/"/g, "&quot;") + '"' : "";
      gut.push('<div class="g' + cls + '" data-line="' + (i + 1) + '"' + tip + ">" + (i + this.firstLine) + "</div>");
    }
    this.hl.innerHTML = body.join("");
    this.gutter.innerHTML = gut.join("");
    this.root.style.setProperty("--gd", String(Math.max(2, String(lines.length + this.firstLine - 1).length)));
    this.sync();
  };

  function lvl(level) {
    level = String(level || "").toLowerCase();
    if (level.indexOf("err") === 0) return "error";
    if (level.indexOf("warn") === 0) return "warning";
    return "info";
  }

  Editor.prototype.sync = function () {
    var x = this.ta.scrollLeft;
    var y = this.ta.scrollTop;
    this.hl.style.transform = "translate(" + -x + "px," + -y + "px)";
    if (this.hot) this.unlink();
    this.gutter.style.transform = "translateY(" + -y + "px)";
  };

  Editor.prototype.insert = function (text) {
    this.ta.focus();
    var ok = false;
    try {
      ok = document.execCommand("insertText", false, text);
    } catch (e) {
      ok = false;
    }
    if (!ok) {
      this.ta.setRangeText(text, this.ta.selectionStart, this.ta.selectionEnd, "end");
      this.ta.dispatchEvent(new Event("input"));
    }
  };

  Editor.prototype.lineRange = function () {
    var v = this.ta.value;
    var s = this.ta.selectionStart;
    var e = this.ta.selectionEnd;
    var ls = v.lastIndexOf("\n", s - 1) + 1;
    var le = v.indexOf("\n", e > s && v[e - 1] === "\n" ? e - 1 : e);
    if (le < 0) le = v.length;
    return [ls, le];
  };

  Editor.prototype.mapLines = function (fn) {
    var r = this.lineRange();
    var v = this.ta.value;
    var block = v.slice(r[0], r[1]);
    var next = block.split("\n").map(fn).join("\n");
    if (next === block) return;
    this.ta.setSelectionRange(r[0], r[1]);
    this.insert(next);
    this.ta.setSelectionRange(r[0], r[0] + next.length);
  };

  Editor.prototype.key = function (ev) {
    var mod = ev.metaKey || ev.ctrlKey;
    if (mod && (ev.key === "s" || ev.key === "S")) {
      ev.preventDefault();
      if (this.opts.onSave) this.opts.onSave();
      return;
    }
    if (mod && ev.key === "/") {
      ev.preventDefault();
      var lead = this.lang === "text" ? "" : "# ";
      if (!lead) return;
      var r = this.lineRange();
      var lines = this.ta.value.slice(r[0], r[1]).split("\n");
      var all = lines.every(function (l) { return /^\s*#/.test(l) || !l.trim(); });
      this.mapLines(function (l) {
        if (!l.trim()) return l;
        return all ? l.replace(/^(\s*)# ?/, "$1") : l.replace(/^(\s*)/, "$1# ");
      });
      return;
    }
    if (ev.key === "Tab" && !mod && !ev.altKey) {
      ev.preventDefault();
      var multi = this.ta.value.slice(this.ta.selectionStart, this.ta.selectionEnd).indexOf("\n") >= 0;
      if (ev.shiftKey) {
        this.mapLines(function (l) { return l.replace(/^ {1,2}/, ""); });
      } else if (multi) {
        this.mapLines(function (l) { return l ? "  " + l : l; });
      } else {
        this.insert("  ");
      }
      return;
    }
    if (ev.key === "Enter" && !mod && !ev.shiftKey && !ev.altKey && !ev.isComposing) {
      var v = this.ta.value;
      var s = this.ta.selectionStart;
      var ls = v.lastIndexOf("\n", s - 1) + 1;
      var cur = v.slice(ls, s);
      var ind = /^\s*/.exec(cur)[0];
      var code = cur.replace(/\s+#.*$/, "").replace(/\s+$/, "");
      if (/:$/.test(code) && (this.lang === "figs" || this.lang === "py")) ind += this.lang === "py" ? "    " : "  ";
      ev.preventDefault();
      this.insert("\n" + ind);
    }
  };

  Editor.prototype.setText = function (text, firstLine) {
    this.firstLine = firstLine || 1;
    this.ta.value = text;
    this.version += 1;
    this.hits = {};
    this.unlink();
    this.ta.scrollTop = 0;
    this.ta.scrollLeft = 0;
    this.render();
  };

  Editor.prototype.getText = function () { return this.ta.value; };

  Editor.prototype.setLang = function (lang) {
    this.lang = lang;
    this.render();
  };

  Editor.prototype.setKinds = function (kinds) {
    this.kinds = kinds;
    this.render();
  };

  Editor.prototype.setDiagnostics = function (diags) {
    var first = this.firstLine;
    this.diags = (diags || []).map(function (d) {
      return { level: d.level, message: d.message, local: d.line ? d.line - first + 1 : 0 };
    });
    this.render();
  };

  Editor.prototype.gotoLine = function (line, col) {
    var local = line - this.firstLine + 1;
    var lines = this.ta.value.split("\n");
    if (local < 1 || local > lines.length) return;
    var pos = 0;
    for (var i = 0; i < local - 1; i++) pos += lines[i].length + 1;
    pos += Math.max(0, Math.min((col || 1) - 1, lines[local - 1].length));
    this.ta.focus();
    this.ta.setSelectionRange(pos, pos);
    var lh = parseFloat(getComputedStyle(this.ta).lineHeight) || 18;
    this.ta.scrollTop = Math.max(0, (local - 4) * lh);
    this.sync();
  };

  Editor.prototype.show = function (on) { this.root.hidden = !on; };
  Editor.prototype.focus = function () { this.ta.focus(); };

  window.FigEditor = { Editor: Editor, highlight: highlight, langOf: langOf, esc: esc, wordAt: wordAt, isMod: isMod };
})();
