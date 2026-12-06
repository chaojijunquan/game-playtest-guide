/* charts.js — 纯 SVG 图表库 window.LabCharts（9 种图）。零依赖 / file:// 可用；颜色只取 CSS 变量，换主题或变宽自动重绘。
 * 签名 (el, data, opts) -> { svg, update, redraw, destroy }。 */
(function (global) {
  "use strict";

  var doc = global.document || null;
  var NS = "http://www.w3.org/2000/svg";
  var live = [];
  var defSeq = 0;
  var TOKENS = ["bg", "panel", "panel2", "line", "text", "muted", "art", "play", "tech", "art-ink", "play-ink", "tech-ink",
    "pass", "pass-ink", "fail", "fail-ink", "warn", "warn-ink", "untested", "untested-ink", "hatch", "na-ink", "track"];
  var FALLBACK = { bg: "#0c0e1a", panel: "#151a2e", text: "#f3f6ff", hatch: "rgba(243,246,255,0.14)" };
  var STATUS_LABEL = { pass: "通过", fail: "不通过", warning: "警告", untested: "未测", not_applicable: "不适用" };
  var GROUP_TOKEN = { art: "art", gameplay: "play", uxtech: "tech" };

  /* 调色板：只读 CSS 变量 */
  function palette() {
    var p = {};
    var cs = null;
    try { cs = doc ? global.getComputedStyle(doc.documentElement) : null; } catch (e) { cs = null; }
    TOKENS.forEach(function (t) {
      var v = cs ? String(cs.getPropertyValue("--" + t) || "").trim() : "";
      p[t] = v || FALLBACK[t] || "#9eb2d4";
    });
    p.mono = (cs && String(cs.getPropertyValue("--font-mono") || "").trim()) || "ui-monospace, Consolas, monospace";
    p.sans = (cs && String(cs.getPropertyValue("--font-sans") || "").trim()) || "system-ui, sans-serif";
    p.sig = TOKENS.map(function (t) { return p[t]; }).join("|");
    return p;
  }
  function tokenColor(p, item, fallback) {
    if (item && item.color) return item.color;
    var t = item && (item.token || GROUP_TOKEN[item.group]);
    if (t && p[t]) return p[t];
    return p[fallback || "play"];
  }

  /* 颜色与对比度 */
  function parseColor(c) {
    var s = String(c || "").trim();
    var m = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(s);
    if (m) {
      var h = m[1].length === 3 ? m[1].replace(/(.)/g, "$1$1") : m[1];
      return [parseInt(h.slice(0, 2), 16), parseInt(h.slice(2, 4), 16), parseInt(h.slice(4, 6), 16)];
    }
    m = /^rgba?\(\s*([\d.]+)[ ,]+([\d.]+)[ ,]+([\d.]+)/i.exec(s);
    if (m) return [Number(m[1]), Number(m[2]), Number(m[3])];
    return null;
  }
  function luminance(c) {
    var rgb = parseColor(c);
    if (!rgb) return 0;
    var ch = rgb.map(function (v) { var x = v / 255; return x <= 0.04045 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4); });
    return 0.2126 * ch[0] + 0.7152 * ch[1] + 0.0722 * ch[2];
  }
  function contrast(a, b) {
    var la = luminance(a), lb = luminance(b);
    return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
  }
  /* 填充色上的文字色：取对比度最高者 */
  function inkOn(fill, p) {
    var best = p.text, bc = 0;
    [p.text, p.bg, "#07080f", "#ffffff"].forEach(function (c) { var k = contrast(fill, c); if (k > bc) { bc = k; best = c; } });
    return best;
  }
  function statusFill(p, s) {
    return { pass: p.pass, fail: p.fail, warning: p.warn, untested: p.untested, not_applicable: "none" }[s] || p.untested;
  }
  function statusInk(p, s) {
    return { pass: p["pass-ink"], fail: p["fail-ink"], warning: p["warn-ink"], untested: p["untested-ink"], not_applicable: p["na-ink"] }[s] || p["untested-ink"];
  }

  /* SVG 基础 */
  function node(tag, attrs, parent) {
    var n = doc.createElementNS(NS, tag);
    if (attrs) Object.keys(attrs).forEach(function (k) { if (attrs[k] !== null && attrs[k] !== undefined) n.setAttribute(k, String(attrs[k])); });
    if (parent) parent.appendChild(n);
    return n;
  }
  function r1(v) { return Math.round(v * 10) / 10; }
  function fmt(v, d) { return v === null || v === undefined || !isFinite(Number(v)) ? "—" : Number(v).toFixed(d === undefined ? 2 : d); }
  function pct(v) { return v === null || v === undefined || !isFinite(Number(v)) ? "—" : Math.round(Number(v) * 100) + "%"; }

  function label(parent, x, y, str, o, p) {
    var opt = o || {};
    var mono = opt.mono && !/[⺀-鿿＀-￯]/.test(String(str));
    var t = node("text", {
      x: r1(x), y: r1(y), fill: opt.fill || p.text, "font-size": opt.size || 12, "font-weight": opt.weight || 600,
      "text-anchor": opt.anchor || "start", "dominant-baseline": opt.baseline || "middle"
    }, parent);
    t.setAttribute("style", "font-family:" + (mono ? p.mono : p.sans) + ";font-variant-numeric:tabular-nums");
    t.textContent = String(str);
    return t;
  }
  function widthOf(el, fallback) {
    var w = el && el.clientWidth ? el.clientWidth : 0;
    return Math.max(220, Math.round(w || fallback || 480));
  }
  function tip(parent, s) { node("title", null, parent).textContent = String(s); }
  function frame(el, w, h, title, p) {
    el.textContent = "";
    if (el.classList) el.classList.add("chart");
    var svg = node("svg", { viewBox: "0 0 " + w + " " + h, width: w, height: h, role: "img", "aria-label": title || "图表", preserveAspectRatio: "xMinYMin meet" });
    svg.setAttribute("style", "max-width:100%;height:auto;display:block;font-family:" + p.sans);
    tip(svg, title || "图表");
    el.appendChild(svg);
    return svg;
  }
  function hatchPattern(svg, p, base, ink) {
    defSeq += 1;
    var id = "lc-hatch-" + defSeq;
    var defs = svg.querySelector("defs") || node("defs", null, svg);
    var pat = node("pattern", { id: id, width: 6, height: 6, patternUnits: "userSpaceOnUse", patternTransform: "rotate(45)" }, defs);
    node("rect", { width: 6, height: 6, fill: base }, pat);
    node("rect", { width: 2, height: 6, fill: ink || p.hatch }, pat);
    return "url(#" + id + ")";
  }
  function statusIcon(parent, s, cx, cy, size, color) {
    var k = size / 16;
    var g = node("g", { transform: "translate(" + r1(cx - size / 2) + " " + r1(cy - size / 2) + ") scale(" + k + ")",
      fill: "none", stroke: color, "stroke-width": 2.4, "stroke-linecap": "round", "stroke-linejoin": "round" }, parent);
    if (s === "pass") node("path", { d: "M3 8.5 6.5 12 13 4.5" }, g);
    else if (s === "fail") node("path", { d: "M4 4l8 8M12 4l-8 8" }, g);
    else if (s === "warning") node("path", { d: "M8 3v6.5M8 12.8h.01" }, g);
    else if (s === "not_applicable") node("path", { d: "M3.5 8h9" }, g);
    else node("circle", { cx: 8, cy: 8, r: 5.5, "stroke-width": 2, "stroke-dasharray": "2.6 2.2" }, g);
    return g;
  }

  /* 实例与自动重绘 */
  var ro = null;
  var roQueue = [];
  function flushResize() {
    var q = roQueue;
    roQueue = [];
    live.forEach(function (it) { if (q.indexOf(it.el) >= 0) it.redraw(false); });
  }
  function observe(inst) {
    if (!global.ResizeObserver) return;
    if (!ro) {
      /* 推迟到下一帧，避免 ResizeObserver loop 报错 */
      ro = new global.ResizeObserver(function (entries) {
        var first = !roQueue.length;
        entries.forEach(function (en) { if (roQueue.indexOf(en.target) < 0) roQueue.push(en.target); });
        if (first) (global.requestAnimationFrame || setTimeout)(flushResize);
      });
    }
    try { ro.observe(inst.el); } catch (e) { /* 忽略 */ }
  }
  function make(kind, el, data, opts, draw) {
    var inst = { kind: kind, el: el, data: data || {}, opts: opts || {}, svg: null, sig: "" };
    if (!doc || !el) {
      inst.update = inst.redraw = inst.destroy = function () { return inst; };
      return inst;
    }
    inst.redraw = function (force) {
      var p = palette();
      var w = inst.opts.width || widthOf(el, inst.opts.defaultWidth);
      var sig = p.sig + "|" + w;
      if (!force && sig === inst.sig) return inst;
      inst.sig = sig;
      inst.svg = draw(el, inst.data, inst.opts, p, w);
      return inst;
    };
    inst.update = function (d, o) {
      if (d !== undefined && d !== null) inst.data = d;
      if (o) inst.opts = Object.assign({}, inst.opts, o);
      return inst.redraw(true);
    };
    inst.destroy = function () {
      var i = live.indexOf(inst);
      if (i >= 0) live.splice(i, 1);
      if (ro) { try { ro.unobserve(el); } catch (e) { /* 忽略 */ } }
      el.textContent = "";
    };
    live.push(inst);
    observe(inst);
    return inst.redraw(true);
  }
  function redrawAll(force) {
    for (var i = live.length - 1; i >= 0; i -= 1) {
      var it = live[i];
      if (doc && !doc.documentElement.contains(it.el)) { live.splice(i, 1); continue; }
      it.redraw(!!force);
    }
    return live.length;
  }

  /* 1. 堆叠条 */
  function stackedBar(el, data, opts) {
    return make("stackedBar", el, data, opts, function (host, d, o, p, W) {
      var rows = d.rows || [{ label: d.label || "", segments: d.segments || [] }];
      var labelW = o.labelWidth === undefined ? (rows.some(function (r) { return r.label; }) ? 96 : 0) : o.labelWidth;
      var rowH = o.rowHeight || 28;
      var legendH = o.legend === false ? 0 : 24;
      var H = rows.length * (rowH + 8) + legendH + 4;
      var maxV = d.max || Math.max.apply(null, rows.map(function (r) { return r.segments.reduce(function (s, g) { return s + Math.max(0, Number(g.value) || 0); }, 0); }).concat([1]));
      var barW = W - labelW - 56;
      var svg = frame(host, W, H, o.label || "堆叠条", p);
      rows.forEach(function (r, ri) {
        var y = ri * (rowH + 8) + 2, x = labelW, sum = 0, dec = o.decimals === undefined ? 1 : o.decimals;
        if (labelW) label(svg, 0, y + rowH / 2, r.label, { weight: 700 }, p);
        node("rect", { x: labelW, y: y, width: barW, height: rowH, rx: 4, fill: p.track }, svg);
        r.segments.forEach(function (g) {
          var v = Math.max(0, Number(g.value) || 0), w = barW * v / maxV;
          if (w <= 0) return;
          var fill = tokenColor(p, g), rect = node("rect", { x: r1(x), y: y, width: r1(Math.max(1, w - 1)), height: rowH, fill: fill }, svg);
          tip(rect, (g.label || "") + " " + fmt(v, dec));
          var segTxt = g.short || g.label;
          if (segTxt && textW(segTxt, 12) + 12 <= w) label(svg, x + 6, y + rowH / 2, segTxt, { fill: inkOn(fill, p), size: 12, weight: 700 }, p);
          x += w; sum += v;
        });
        label(svg, W, y + rowH / 2, fmt(d.totalOverride !== undefined ? d.totalOverride : sum, dec) + (o.unit || ""), { anchor: "end", mono: true, weight: 800 }, p);
      });
      if (legendH) {
        var lx = labelW, seen = {};
        rows.forEach(function (r) {
          r.segments.forEach(function (g) {
            if (!g.label || seen[g.label]) return;
            seen[g.label] = true;
            node("rect", { x: lx, y: H - 18, width: 12, height: 12, rx: 2, fill: tokenColor(p, g) }, svg);
            label(svg, lx + 16, H - 12, g.label, { size: 12, fill: p.muted }, p);
            lx += 32 + g.label.length * 12;
          });
        });
      }
      return svg;
    });
  }

  /* 2. 瀑布（含「封顶 +0」黄色段与标签防碰撞） */
  function waterfall(el, data, opts) {
    return make("waterfall", el, data, opts, function (host, d, o, p, W) {
      var steps = d.steps || [];
      var H = o.height || 240;
      var top = 34, bottom = 44, left = 40, right = 12;
      var vals = [Number(d.start) || 0], cur = vals[0];
      steps.forEach(function (s) { cur += s.capped ? 0 : Number(s.delta) || 0; vals.push(cur); });
      var hasT = d.threshold !== undefined && d.threshold !== null, tv = hasT ? Number(d.threshold) : null;
      var allV = hasT ? vals.concat([tv]) : vals;
      var lo = d.min !== undefined ? d.min : Math.max(0, Math.floor((Math.min.apply(null, allV) - 0.3) * 2) / 2);
      var hi = d.max !== undefined ? d.max : Math.min(5, Math.ceil((Math.max.apply(null, allV) + 0.25) * 2) / 2);
      if (hi <= lo) hi = lo + 1;
      var n = steps.length + 2, slot = (W - left - right) / n, bw = Math.max(10, Math.min(56, slot * 0.62));
      function Y(v) { return top + (H - top - bottom) * (1 - (v - lo) / (hi - lo)); }
      var svg = frame(host, W, H, o.label || "到门槛瀑布图", p);
      for (var gi = 0; gi <= 4; gi += 1) {
        var gv = lo + (hi - lo) * gi / 4;
        node("line", { x1: left, x2: W - right, y1: r1(Y(gv)), y2: r1(Y(gv)), stroke: p.line, "stroke-width": 1 }, svg);
        label(svg, left - 6, Y(gv), fmt(gv, 1), { anchor: "end", mono: true, fill: p.muted, size: 12 }, p);
      }
      var capFill = hatchPattern(svg, p, p.tech, p.panel), boxes = [], lbls = [], ty = hasT ? Y(tv) : null;
      function hit(x0, y0, x1, y1) { return boxes.some(function (b) { return x1 + 2 > b[0] && x0 - 2 < b[2] && y1 + 2 > b[1] && y0 - 2 < b[3]; }); }
      function bar(i, from, to, fill, txt, sub, solid) {
        var cx = left + slot * i + slot / 2, y1 = Y(Math.max(from, to)), y2 = Y(Math.min(from, to));
        node("rect", { x: r1(cx - bw / 2), y: r1(y1), width: r1(bw), height: r1(Math.max(2, y2 - y1)), rx: 2, fill: fill }, svg);
        lbls.push({ cx: cx, y1: y1, y2: y2, fill: fill, txt: txt, solid: solid });
        label(svg, cx, H - bottom + 14 + (slot < 38 && i % 2 ? 13 : 0), sub, { anchor: "middle", size: 12, fill: p.muted }, p);
      }
      bar(0, lo, vals[0], p.play, fmt(vals[0]), d.startLabel || "当前", true);
      steps.forEach(function (s, i) {
        var from = vals[i], to = vals[i + 1];
        if (s.capped) bar(i + 1, from, from, capFill, "封顶 +0", s.label || "改进 " + (i + 1), false);
        else {
          var dv = Number(s.delta) || 0;
          bar(i + 1, from, to, dv >= 0 ? p.pass : p.fail, (dv >= 0 ? "+" : "") + fmt(dv), s.label || "改进 " + (i + 1), true);
          node("line", { x1: r1(left + slot * (i + 0.5) + bw / 2), x2: r1(left + slot * (i + 1.5) - bw / 2), y1: r1(Y(from)), y2: r1(Y(from)), stroke: p.muted, "stroke-width": 1, "stroke-dasharray": "3 3" }, svg);
        }
      });
      var end = vals[vals.length - 1];
      bar(n - 1, lo, end, p.art, fmt(end), d.endLabel || "预计", true);
      if (hasT) {
        node("line", { x1: left, x2: W - right, y1: r1(ty), y2: r1(ty), stroke: p.text, "stroke-width": 2, "data-wf": "threshold" }, svg);
        var tTxt = (d.thresholdLabel || "门槛") + " " + fmt(tv), tY = ty >= 26 ? ty - 17 : ty + 17;
        label(svg, left + 4, tY, tTxt, { anchor: "start", weight: 800, size: 12 }, p).setAttribute("data-wf", "threshold-label");
        boxes.push([left + 4, tY - 8, left + 10 + textW(tTxt, 12), tY + 8]);
      }
      lbls.forEach(function (m) {
        var hw = textW(m.txt, 12) / 2 + 3, hh = 8, lx = Math.max(left + hw, Math.min(W - right - hw, m.cx));
        var cs = [m.y1 - 12];
        if (m.solid && m.y2 - m.y1 >= 18) cs.push((m.y1 + m.y2) / 2);
        cs.push(m.y2 + 12, m.y1 - 28, m.y2 + 28);
        if (hasT) cs.push(ty + 18, ty - 18, ty + 34, ty - 34);
        for (var sy = 10; sy <= H - bottom - 10; sy += 10) cs.push(sy);
        var py = cs[0];
        for (var ci = 0; ci < cs.length; ci += 1) {
          var cy = cs[ci];
          if (cy < 8 || cy > H - bottom - 8 || (hasT && Math.abs(cy - ty) < 17)) continue;
          if (!hit(lx - hw, cy - hh, lx + hw, cy + hh)) { py = cy; break; }
        }
        boxes.push([lx - hw, py - hh, lx + hw, py + hh]);
        var col = m.solid && py > m.y1 + 6 && py < m.y2 - 6 ? inkOn(m.fill, p) : p.text;
        label(svg, lx, py, m.txt, { anchor: "middle", mono: true, weight: 800, size: 12, fill: col }, p).setAttribute("data-wf", "val");
      });
      return svg;
    });
  }

  /* 3. Wilson 95% 区间带 */
  function wilsonCalc(k, n) {
    if (global.PlaytestFlow && typeof global.PlaytestFlow.wilson === "function") return global.PlaytestFlow.wilson(k, n);
    if (!n) return { lo: 0, hi: 1, rate: null };
    var z = 1.959964, ph = k / n, z2 = z * z, den = 1 + z2 / n;
    var c = (ph + z2 / (2 * n)) / den, m = z * Math.sqrt((ph * (1 - ph) + z2 / (4 * n)) / n) / den;
    return { lo: Math.max(0, c - m), hi: Math.min(1, c + m), rate: ph };
  }
  function wilsonBand(el, data, opts) {
    return make("wilsonBand", el, data, opts, function (host, d, o, p, W) {
      var rows = d.rows || [], labelW = 104, rowH = 30, top = 26, H = top + rows.length * rowH + 28, x0 = labelW, x1 = W - 112;
      function X(v) { return x0 + (x1 - x0) * Math.max(0, Math.min(1, v)); }
      var svg = frame(host, W, H, o.label || "Wilson 95% 胜率区间", p), band = d.band;
      if (band && band.length === 2) {
        node("rect", { x: r1(X(band[0])), y: top - 6, width: r1(X(band[1]) - X(band[0])), height: rows.length * rowH + 6, fill: p.play, "fill-opacity": 0.16 }, svg);
        [band[0], band[1]].forEach(function (b) {
          node("line", { x1: r1(X(b)), x2: r1(X(b)), y1: top - 6, y2: top + rows.length * rowH, stroke: p.play, "stroke-width": 1.5, "stroke-dasharray": "4 3" }, svg);
        });
        label(svg, X((band[0] + band[1]) / 2), 10, (d.bandLabel || "目标带") + " " + pct(band[0]) + "–" + pct(band[1]), { anchor: "middle", size: 12, fill: p["play-ink"], weight: 700 }, p);
      }
      (W < 420 ? [0, 0.5, 1] : [0, 0.25, 0.5, 0.75, 1]).forEach(function (t) {
        label(svg, X(t), H - 10, pct(t), { anchor: "middle", mono: true, size: 12, fill: p.muted }, p);
      });
      rows.forEach(function (r, i) {
        var y = top + i * rowH + rowH / 2, w = r.lo !== undefined && r.hi !== undefined ? r : wilsonCalc(r.k || 0, r.n || 0);
        var rate = r.rate !== undefined ? r.rate : w.rate, lo = r.lo !== undefined ? r.lo : w.lo, hi = r.hi !== undefined ? r.hi : w.hi, cls = "warning";
        if (band && band.length === 2) {
          if (lo >= band[0] - 1e-9 && hi <= band[1] + 1e-9) cls = "pass";
          else if (hi < band[0] - 1e-9 || lo > band[1] + 1e-9) cls = "fail";
        }
        if (!r.n) cls = "untested";
        label(svg, 0, y, r.label || "", { weight: 700 }, p);
        node("line", { x1: x0, x2: x1, y1: y, y2: y, stroke: p.line, "stroke-width": 2 }, svg);
        node("line", { x1: r1(X(lo)), x2: r1(X(hi)), y1: y, y2: y, stroke: statusFill(p, cls), "stroke-width": 8, "stroke-linecap": "round" }, svg);
        if (rate !== null && rate !== undefined) node("circle", { cx: r1(X(rate)), cy: y, r: 5, fill: p.panel, stroke: p.text, "stroke-width": 2 }, svg);
        label(svg, W, y, r.n ? (r.k || 0) + "/" + r.n + " " + pct(lo) + "–" + pct(hi) : "未测", { anchor: "end", mono: true, size: 12 }, p);
      });
      return svg;
    });
  }

  /* 4. 斜率图（上轮 → 本轮） */
  function textW(str, size) {
    var w = 0, t = String(str);
    for (var i = 0; i < t.length; i += 1) w += t.charCodeAt(i) > 0x2e80 ? size : size * 0.62;
    return w;
  }
  /* 标签防碰撞：贪心下推，越界回推，间距 ≥ gap */
  function placeLabels(items, minY, maxY, gap) {
    items.sort(function (a, b) { return a.y0 - b.y0; });
    items.forEach(function (it, i) { it.y = Math.max(it.y0, minY, i ? items[i - 1].y + gap : minY); });
    var n = items.length;
    if (n && items[n - 1].y > maxY) {
      items[n - 1].y = maxY;
      for (var j = n - 2; j >= 0; j -= 1) if (items[j].y > items[j + 1].y - gap) items[j].y = items[j + 1].y - gap;
    }
    return items;
  }
  function slope(el, data, opts) {
    return make("slope", el, data, opts, function (host, d, o, p, W) {
      var rows = (d.rows || []).filter(function (r) { return r && (isFinite(Number(r.prev)) || isFinite(Number(r.cur))); });
      var drop = d.alertDrop === undefined ? 0.5 : d.alertDrop;
      var gap = 17, top = 36, bottom = 14;
      var vals = [];
      rows.forEach(function (r) { [r.prev, r.cur].forEach(function (v) { if (v !== null && v !== undefined && isFinite(Number(v))) vals.push(Number(v)); }); });
      var lo = d.min !== undefined ? d.min : (vals.length ? Math.min.apply(null, vals) - 0.25 : 0);
      var hi = d.max !== undefined ? d.max : (vals.length ? Math.max.apply(null, vals) + 0.25 : 5);
      if (hi - lo < 0.5) { var mid = (hi + lo) / 2; lo = mid - 0.25; hi = mid + 0.25; }
      var H = Math.max(o.height || 0, 160, top + bottom + rows.length * gap + 8);
      function diffOf(r) { var a = Number(r.prev), b = Number(r.cur); return isFinite(a) && isFinite(b) && r.prev !== null && r.cur !== null ? b - a : null; }
      var leftT = rows.map(function (r) { return r.label + " " + fmt(r.prev, 1); });
      var rightT = rows.map(function (r) { var df = diffOf(r); return r.label + " " + fmt(r.cur, 1) + (df !== null && Math.abs(df) >= 0.05 ? " (" + (df > 0 ? "+" : "") + fmt(df, 1) + ")" : ""); });
      var lw = Math.max.apply(null, leftT.map(function (t) { return textW(t, 12); }).concat([28])) + 18;
      var rw = Math.max.apply(null, rightT.map(function (t) { return textW(t, 12); }).concat([28])) + 18;
      var lx = Math.round(lw), rx = Math.round(Math.max(lx + 60, W - rw));
      function Y(v) { return top + (H - top - bottom) * (1 - (v - lo) / (hi - lo)); }
      var svg = frame(host, Math.max(W, rx + rw), H, o.label || "轮次斜率图", p);
      node("line", { x1: lx, x2: lx, y1: top - 6, y2: H - bottom, stroke: p.line, "stroke-width": 2 }, svg);
      node("line", { x1: rx, x2: rx, y1: top - 6, y2: H - bottom, stroke: p.line, "stroke-width": 2 }, svg);
      label(svg, lx, 13, d.leftLabel || "上轮", { anchor: "middle", weight: 800 }, p);
      label(svg, rx, 13, d.rightLabel || "本轮", { anchor: "middle", weight: 800 }, p);
      var L = [], Rr = [];
      rows.forEach(function (r, i) {
        var df = diffOf(r);
        var a = Number(r.prev), b = Number(r.cur);
        var alert = df !== null && df <= -drop + 1e-9;
        var col = alert ? p.fail : p.muted;
        if (df !== null && Math.abs(df) >= 0.005) {
          node("line", { x1: lx, x2: rx, y1: r1(Y(a)), y2: r1(Y(b)), stroke: col, "stroke-width": alert ? 3.5 : 1.5, "data-drop": String(alert), "data-dim": r.label }, svg);
        }
        if (isFinite(a) && r.prev !== null) node("circle", { cx: lx, cy: r1(Y(a)), r: 3.5, fill: col }, svg);
        if (isFinite(b) && r.cur !== null) node("circle", { cx: rx, cy: r1(Y(b)), r: 3.5, fill: col }, svg);
        L.push({ y0: isFinite(a) && r.prev !== null ? Y(a) : H - bottom, t: leftT[i], alert: alert });
        Rr.push({ y0: isFinite(b) && r.cur !== null ? Y(b) : H - bottom, t: rightT[i], alert: alert });
      });
      placeLabels(L, top, H - bottom, gap).forEach(function (it) {
        if (Math.abs(it.y - it.y0) > 1) node("line", { x1: lx - 8, y1: r1(it.y), x2: lx, y2: r1(it.y0), stroke: it.alert ? p.fail : p.muted, "stroke-width": 1, "stroke-opacity": 0.8, "data-leader": "left" }, svg);
        label(svg, lx - 10, it.y, it.t, { anchor: "end", size: 12, mono: true, weight: it.alert ? 800 : 600, fill: it.alert ? p.fail : p.text }, p);
      });
      placeLabels(Rr, top, H - bottom, gap).forEach(function (it) {
        if (Math.abs(it.y - it.y0) > 1) node("line", { x1: rx, y1: r1(it.y0), x2: rx + 8, y2: r1(it.y), stroke: it.alert ? p.fail : p.muted, "stroke-width": 1, "stroke-opacity": 0.8, "data-leader": "right" }, svg);
        label(svg, rx + 10, it.y, it.t, { size: 12, mono: true, weight: it.alert ? 800 : 600, fill: it.alert ? p.fail : p.text }, p);
      });
      return svg;
    });
  }

  /* 5. 半圆仪表（纯 Bot 天花板虚线 + 门槛实线） */
  function gauge(el, data, opts) {
    return make("gauge", el, data, opts, function (host, d, o, p, W) {
      var w = Math.min(W, o.maxWidth || 360), H = Math.round(w * 0.62) + 28, cx = w / 2, cy = Math.round(w * 0.5) + 6, R = w * 0.4, th = Math.max(12, w * 0.06);
      var lo = d.min === undefined ? 0 : d.min, hi = d.max === undefined ? 5 : d.max;
      function ang(v) { return Math.PI * (1 - (Math.max(lo, Math.min(hi, v)) - lo) / (hi - lo)); }
      function pt(a, rr) { return [cx + rr * Math.cos(a), cy - rr * Math.sin(a)]; }
      function arc(v0, v1, rr) { var s = pt(ang(v0), rr), e = pt(ang(v1), rr); return "M" + r1(s[0]) + " " + r1(s[1]) + " A" + r1(rr) + " " + r1(rr) + " 0 0 1 " + r1(e[0]) + " " + r1(e[1]); }
      var svg = frame(host, w, H, o.label || ((d.label || "加权总分") + " " + fmt(d.value)), p);
      node("path", { d: arc(lo, hi, R), fill: "none", stroke: p.track, "stroke-width": th, "stroke-linecap": "butt" }, svg);
      var v = d.value, has = v !== null && v !== undefined && isFinite(Number(v));
      var st = d.status || (has ? (d.threshold !== undefined && Number(v) < d.threshold ? "fail" : "pass") : "untested");
      if (has && Number(v) > lo) node("path", { d: arc(lo, Number(v), R), fill: "none", stroke: statusFill(p, st), "stroke-width": th }, svg);
      function tick(val, dashed, col, txt, outer) {
        var a = ang(val), s = pt(a, R - th / 2 - 4), e = pt(a, R + th / 2 + 6), t = pt(a, R + th / 2 + (outer ? 22 : 14));
        node("line", { x1: r1(s[0]), y1: r1(s[1]), x2: r1(e[0]), y2: r1(e[1]), stroke: col, "stroke-width": dashed ? 2 : 3, "stroke-dasharray": dashed ? "4 3" : null }, svg);
        label(svg, t[0], t[1] - 2, txt, { anchor: t[0] < cx - 4 ? "end" : (t[0] > cx + 4 ? "start" : "middle"), size: 12, weight: 700, fill: col === p.tech ? p["tech-ink"] : p.text }, p);
      }
      if (d.threshold !== undefined && d.threshold !== null) tick(Number(d.threshold), false, p.text, (d.thresholdLabel || "门槛") + " " + fmt(d.threshold), false);
      if (d.ceiling !== undefined && d.ceiling !== null) tick(Number(d.ceiling), true, p.tech, d.ceilingLabel || "纯 Bot 天花板 " + fmt(d.ceiling), true);
      label(svg, cx, cy - R * 0.28, has ? fmt(v) : "未测", { anchor: "middle", mono: true, size: Math.max(24, Math.round(w * 0.1)), weight: 800, fill: has ? p.text : p.muted }, p);
      label(svg, cx, cy - 4, d.label || "加权总分", { anchor: "middle", size: 12, fill: p.muted }, p);
      label(svg, cx - R, cy + 16, fmt(lo, 1), { anchor: "middle", mono: true, size: 12, fill: p.muted }, p);
      label(svg, cx + R, cy + 16, fmt(hi, 1), { anchor: "middle", mono: true, size: 12, fill: p.muted }, p);
      return svg;
    });
  }

  /* 6. 热力图（矩阵或点位分箱） */
  function heatmap(el, data, opts) {
    return make("heatmap", el, data, opts, function (host, d, o, p, W) {
      var values = d.values, cols = d.cols || (values && values[0] ? values[0].length : 16), rows = d.rows || (values ? values.length : 9);
      if (!values) {
        values = [];
        for (var yy = 0; yy < rows; yy += 1) { values.push([]); for (var xx = 0; xx < cols; xx += 1) values[yy].push(0); }
        var sw = d.width || 320, sh = d.height || 180;
        (d.points || []).forEach(function (pt) {
          values[Math.max(0, Math.min(rows - 1, Math.floor(pt.y / sh * rows)))][Math.max(0, Math.min(cols - 1, Math.floor(pt.x / sw * cols)))] += pt.w === undefined ? 1 : Number(pt.w);
        });
      }
      var rl = d.rowLabels ? 72 : 0, ct = d.colLabels ? 22 : 0, cw = (W - rl) / cols, ch = o.cellHeight || Math.max(14, Math.min(40, cw * (d.aspect || 1))), H = ct + rows * ch + 26;
      var maxV = d.max || Math.max.apply(null, values.map(function (r) { return Math.max.apply(null, r.concat([0])); }).concat([1]));
      var svg = frame(host, W, H, o.label || "热力图", p), hot = d.token ? p[d.token] || p.fail : p.fail;
      var ramp = d.scale === "amber" ? ["#fde7b0", "#f9c56b", "#f29a3a", "#dc6a1c", "#a8470a"] : null;
      if (d.colLabels) d.colLabels.forEach(function (t, i) { label(svg, rl + cw * i + cw / 2, 10, t, { anchor: "middle", size: 12, fill: p.muted }, p); });
      for (var r = 0; r < rows; r += 1) {
        if (d.rowLabels) label(svg, 0, ct + r * ch + ch / 2, d.rowLabels[r] || "", { size: 12, fill: p.muted }, p);
        for (var c = 0; c < cols; c += 1) {
          var v = Number(values[r][c]) || 0, level = v <= 0 ? 0 : Math.max(1, Math.ceil(v / maxV * 5));
          var rect = node("rect", { x: r1(rl + c * cw + 1), y: r1(ct + r * ch + 1), width: r1(Math.max(1, cw - 2)), height: r1(Math.max(1, ch - 2)), rx: 2,
            fill: level ? (ramp ? ramp[level - 1] : hot) : p.panel2, "fill-opacity": level && !ramp ? (0.2 + level * 0.16).toFixed(2) : 1 }, svg);
          if (v > 0) {
            tip(rect, v);
            if (cw >= 22 && ch >= 16) label(svg, rl + c * cw + cw / 2, ct + r * ch + ch / 2, v, { anchor: "middle", mono: true, size: 12, fill: ramp ? inkOn(ramp[level - 1], p) : (level >= 4 ? inkOn(hot, p) : p.text) }, p);
          }
        }
      }
      label(svg, rl, H - 10, typeof d.legend === "function" ? d.legend(maxV) : (d.legend || ("最多 " + maxV + (d.unit || ""))), { size: 12, fill: p.muted }, p);
      return svg;
    });
  }

  /* 7. 雷达图 */
  function radar(el, data, opts) {
    return make("radar", el, data, opts, function (host, d, o, p, W) {
      var axes = d.axes || [], w = Math.min(W, o.maxWidth || 420), H = Math.round(w * 0.86), cx = w / 2, cy = H / 2 + 4, R = Math.min(w, H) * 0.34, rings = d.rings || 5;
      var svg = frame(host, w, H, o.label || "雷达图", p);
      function pt(i, f) { var a = -Math.PI / 2 + i * 2 * Math.PI / Math.max(1, axes.length); return [cx + R * f * Math.cos(a), cy + R * f * Math.sin(a)]; }
      for (var k = 1; k <= rings; k += 1) node("polygon", { points: axes.map(function (_, i) { var q = pt(i, k / rings); return r1(q[0]) + "," + r1(q[1]); }).join(" "), fill: "none", stroke: p.line, "stroke-width": 1 }, svg);
      axes.forEach(function (ax, i) {
        var e = pt(i, 1), t = pt(i, 1.18);
        node("line", { x1: cx, y1: cy, x2: r1(e[0]), y2: r1(e[1]), stroke: p.line, "stroke-width": 1 }, svg);
        label(svg, t[0], t[1], ax.label || ax.key, { anchor: Math.abs(t[0] - cx) < 6 ? "middle" : (t[0] < cx ? "end" : "start"), size: 12, weight: 700 }, p);
      });
      (d.series || []).forEach(function (s, si) {
        var col = tokenColor(p, s, ["play", "art", "tech"][si % 3]);
        var pts = axes.map(function (ax, i) {
          var raw = Array.isArray(s.values) ? s.values[i] : (s.values || {})[ax.key];
          var f = raw === null || raw === undefined ? 0 : Math.max(0, Math.min(1, Number(raw) / (ax.max || d.max || 5)));
          return pt(i, f);
        });
        node("polygon", { points: pts.map(function (q) { return r1(q[0]) + "," + r1(q[1]); }).join(" "), fill: col, "fill-opacity": 0.18, stroke: col, "stroke-width": 2, "stroke-dasharray": s.dashed ? "5 4" : null }, svg);
        pts.forEach(function (q) { node("circle", { cx: r1(q[0]), cy: r1(q[1]), r: 3, fill: col }, svg); });
        if (s.label) {
          node("rect", { x: 4, y: 6 + si * 18, width: 12, height: 12, rx: 2, fill: col }, svg);
          label(svg, 20, 12 + si * 18, s.label, { size: 12, fill: p.muted }, p);
        }
      });
      return svg;
    });
  }

  /* 8. 矩形树图（squarified） */
  function squarify(items, x, y, w, h) {
    var out = [];
    var rest = items.slice();
    var row = [];
    function worst(r, side) {
      if (!r.length) return Infinity;
      var s = 0, mx = 0, mn = Infinity;
      r.forEach(function (it) { s += it.area; mx = Math.max(mx, it.area); mn = Math.min(mn, it.area); });
      return Math.max(side * side * mx / (s * s), (s * s) / (side * side * mn));
    }
    function layout(r) {
      var s = r.reduce(function (a, it) { return a + it.area; }, 0);
      if (w >= h) {
        var cw = s / h, yy = y;
        r.forEach(function (it) { var hh = it.area / cw; out.push({ item: it, x: x, y: yy, w: cw, h: hh }); yy += hh; });
        x += cw; w -= cw;
      } else {
        var rh = s / w, xx = x;
        r.forEach(function (it) { var ww = it.area / rh; out.push({ item: it, x: xx, y: y, w: ww, h: rh }); xx += ww; });
        y += rh; h -= rh;
      }
    }
    while (rest.length) {
      var side = Math.min(w, h);
      if (!row.length || worst(row.concat([rest[0]]), side) <= worst(row, side)) row.push(rest.shift());
      else { layout(row); row = []; }
    }
    if (row.length) layout(row);
    return out;
  }
  function treemap(el, data, opts) {
    return make("treemap", el, data, opts, function (host, d, o, p, W) {
      var H = o.height || 220;
      var items = (d.items || []).filter(function (it) { return Number(it.value) > 0; })
        .map(function (it) { return Object.assign({}, it, { value: Number(it.value) }); })
        .sort(function (a, b) { return b.value - a.value; });
      var total = items.reduce(function (s, it) { return s + it.value; }, 0) || 1;
      items.forEach(function (it) { it.area = it.value / total * W * H; });
      var svg = frame(host, W, H, o.label || "权重树图", p);
      squarify(items, 0, 0, W, H).forEach(function (c) {
        var it = c.item, fill = tokenColor(p, it), g = node("g", null, svg);
        var rect = node("rect", { x: r1(c.x), y: r1(c.y), width: r1(Math.max(0, c.w)), height: r1(Math.max(0, c.h)), fill: fill, stroke: p.panel, "stroke-width": 2 }, g);
        tip(rect, (it.label || it.key) + " " + fmt(it.value / total * 100, 1) + "%");
        var ink = inkOn(fill, p), lab = String(it.label || it.key), val = it.display !== undefined ? String(it.display) : fmt(it.value / total * 100, 0) + "%";
        if (c.h > 40 && c.w >= Math.max(textW(lab, 12), textW(val, 12)) + 10) {
          label(g, c.x + 6, c.y + 13, lab, { fill: ink, size: 12, weight: 800 }, p);
          label(g, c.x + 6, c.y + 31, val, { fill: ink, size: 12, mono: true }, p);
        } else if (c.h > 18 && c.w >= textW(lab + " " + val, 12) + 10) label(g, c.x + 5, c.y + c.h / 2, lab + " " + val, { fill: ink, size: 12, weight: 700 }, p);
        else if (c.h > 18 && c.w >= textW(val, 12) + 8) label(g, c.x + 4, c.y + c.h / 2, val, { fill: ink, size: 12, weight: 700 }, p);
      });
      return svg;
    });
  }

  /* 9. 矩阵单元（五态：填充 + 图标 + 文字） */
  function matrixCell(el, data, opts) {
    return make("matrixCell", el, data, opts, function (host, d, o, p) {
      var s = STATUS_LABEL[d.status] ? d.status : "untested";
      var w = o.width || 96, h = o.height || 28;
      var text = d.label !== undefined ? String(d.label) : STATUS_LABEL[s];
      var svg = frame(host, w, h, (d.title || "") + STATUS_LABEL[s] + (d.detail ? "：" + d.detail : ""), p);
      svg.setAttribute("data-status", s);
      var fill = statusFill(p, s);
      if (s === "untested") fill = hatchPattern(svg, p, p.untested, p.hatch);
      node("rect", { x: 1, y: 1, width: w - 2, height: h - 2, rx: 6, fill: s === "not_applicable" ? "none" : fill,
        stroke: s === "not_applicable" ? p["na-ink"] : "none", "stroke-width": 2, "stroke-dasharray": s === "not_applicable" ? "4 3" : null }, svg);
      var ink = statusInk(p, s);
      statusIcon(svg, s, 14, h / 2, 12, ink);
      label(svg, 26, h / 2 + 1, text, { fill: ink, size: 12, weight: 700, mono: /^[\d.+\-−]/.test(text) }, p);
      if (d.detail) tip(svg, d.detail);
      return svg;
    });
  }

  /* 主题联动 */
  if (doc) {
    doc.addEventListener("lab:themechange", function () { redrawAll(false); });
    try {
      var mq = global.matchMedia ? global.matchMedia("(prefers-color-scheme: light)") : null;
      if (mq) {
        var onMq = function () { redrawAll(false); };
        if (typeof mq.addEventListener === "function") mq.addEventListener("change", onMq);
        else if (typeof mq.addListener === "function") mq.addListener(onMq);
      }
    } catch (e) { /* 忽略 */ }
    if (global.MutationObserver && doc.documentElement) {
      new global.MutationObserver(function () { redrawAll(false); })
        .observe(doc.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    }
  }

  global.LabCharts = {
    stackedBar: stackedBar, waterfall: waterfall, wilsonBand: wilsonBand, slope: slope, gauge: gauge,
    heatmap: heatmap, radar: radar, treemap: treemap, matrixCell: matrixCell,
    palette: palette, contrast: contrast, luminance: luminance, inkOn: inkOn, redrawAll: redrawAll,
    liveCount: function () { return live.length; }
  };
  if (typeof module !== "undefined" && module.exports) module.exports = global.LabCharts;
})(typeof window !== "undefined" ? window : globalThis);
