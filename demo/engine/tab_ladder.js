/* tab_ladder.js — 页签 ② 三层可玩性梯次 × 体验缺陷七红线。
 * 七红线阈值一律读 window.PLAYTEST_RULES.experience_defects；第一层 7 条玩法不变量用萤火回廊无头实跑判定。
 * 零依赖 / file:// 可用：普通 <script src> 加载，通过 PlaytestTabs.register('ladder', …) 挂载。
 */
(function (global) {
  "use strict";

  if (!global.PlaytestTabs || !global.LabUI || !global.LabState) return;
  var UI = global.LabUI;
  var LS = global.LabState;
  var doc = global.document;
  var R = global.PLAYTEST_RULES || {};

  var CARRIERS = ["background", "border", "::before", "::after", "box-shadow"];
  var MODES = ["title", "play", "result"];
  var BALL_D = 12;
  var BULLET_R = 2;
  var SIGNAL_NAMES = { swallow: "吞键", unfair: "预警过短", errors: "正常负载报错", settlement: "结算页被跳过", spike: "帧时间尖峰" };

  function defect(id) {
    var list = R.experience_defects || [];
    for (var i = 0; i < list.length; i += 1) if (list[i].id === id) return list[i];
    return {};
  }
  function el(tag, attrs, kids) { return UI.el(tag, attrs, kids); }
  function fmt(v, d) { return UI.fmt(v, d === undefined ? 2 : d); }
  function clone(v) { return JSON.parse(JSON.stringify(v)); }

  /* ---------- 颜色：WCAG sRGB 线性化 ---------- */
  function hexToRgb(h) {
    var m = /^#?([0-9a-f]{6})$/i.exec(String(h || ""));
    if (!m) return [0, 0, 0];
    return [parseInt(m[1].slice(0, 2), 16), parseInt(m[1].slice(2, 4), 16), parseInt(m[1].slice(4, 6), 16)];
  }
  function rgbToHex(c) { return "#" + c.map(function (v) { var s = Math.round(Math.max(0, Math.min(255, v))).toString(16); return s.length < 2 ? "0" + s : s; }).join(""); }
  function lum(hex) {
    var c = hexToRgb(hex).map(function (v) { var x = v / 255; return x <= 0.04045 ? x / 12.92 : Math.pow((x + 0.055) / 1.055, 2.4); });
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
  }
  function ratio(a, b) { var la = lum(a), lb = lum(b); return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05); }
  function hslToHex(h, s, l) {
    var a = s * Math.min(l, 1 - l);
    function f(n) { var k = (n + h / 30) % 12; return l - a * Math.max(-1, Math.min(k - 3, 9 - k, 1)); }
    return rgbToHex([f(0) * 255, f(8) * 255, f(4) * 255]);
  }
  function grayHex(hex) { var v = Math.round(Math.pow(lum(hex), 1 / 2.2) * 255); return rgbToHex([v, v, v]); }

  /* ---------- 状态 ---------- */
  function defaults() {
    return {
      fg: "#f5cc6a", bg: "#151a2e", carrier: "background",
      grayMode: "ladder", hue: 0,
      speed: 4, wall: 12,
      dpr: 2, listen: true,
      overflow: false, lowText: false, consoleErrors: 0, steps: 2,
      parser: MODES.slice(), renderer: MODES.slice()
    };
  }
  var S = defaults();
  var V = null;
  var frame = 0;
  var cache = { seed: null, layer1: null, batch: null };

  function save() { LS.set("tabs.ladder", clone(S)); }
  function restore() {
    var s = LS.get("tabs.ladder");
    if (s && typeof s === "object") Object.keys(defaults()).forEach(function (k) { if (s[k] !== undefined) S[k] = clone(s[k]); });
  }

  /* ---------- 七红线判定 ---------- */
  function tierColors() {
    var out = [];
    for (var i = 0; i < 5; i += 1) {
      if (S.grayMode === "hsl") out.push(hslToHex((S.hue + i * 72) % 360, 0.7, 0.52));
      else out.push(hslToHex((S.hue + 200) % 360, 0.55, 0.16 + i * 0.16));
    }
    return out;
  }
  function judge() {
    var out = {};
    var gc = defect("graphic_contrast");
    var r1 = ratio(S.fg, S.bg);
    out[1] = { status: r1 + 1e-9 >= gc.min ? "pass" : "fail", value: r1, trap: Math.abs(r1 - 1) < 0.005,
      detail: "对比度 " + fmt(r1) + ":1（图形对象要求 ≥ " + gc.min + ":1）" };

    var gg = defect("gray_luminance_gap");
    var cols = tierColors();
    var ls = cols.map(lum);
    var mono = true, minGap = Infinity;
    for (var i = 1; i < ls.length; i += 1) { if (ls[i] <= ls[i - 1]) mono = false; }
    for (var a = 0; a < ls.length; a += 1) for (var b = a + 1; b < ls.length; b += 1) minGap = Math.min(minGap, Math.abs(ls[a] - ls[b]));
    var spread = Math.max.apply(null, ls) / Math.max(1e-6, Math.min.apply(null, ls));
    out[2] = { status: mono && minGap + 1e-9 >= gg.min ? "pass" : "fail", cols: cols, lums: ls, minGap: minGap, mono: mono, spread: spread,
      detail: (mono ? "亮度单调" : "亮度不单调") + "，两两最小差 " + fmt(minGap, 3) + "（要求 ≥ " + gg.min + "）" };

    var mf = defect("motion_frame");
    var r3 = S.speed / BALL_D;
    out[3] = { status: r3 < mf.smooth_below ? "pass" : (r3 < mf.warn_at ? "warning" : "fail"), value: r3,
      detail: "每帧位移 / 直径 = " + fmt(r3) + "（< " + mf.smooth_below + " 流畅；≥ " + mf.warn_at + " 预警并出残影）" };

    var cm = defect("collision_margin");
    var r4 = S.wall / Math.max(0.001, S.speed);
    out[4] = { status: r4 + 1e-9 >= cm.min ? "pass" : "fail", value: r4,
      detail: "碰撞体厚度 / 每帧位移 = " + fmt(r4) + "（要求 ≥ " + cm.min + "，否则会穿模）" };

    var dr = defect("dpr_resize");
    var ok5 = !dr.required || S.listen;
    out[5] = { status: ok5 ? "pass" : "fail", detail: S.listen ? "监听 resize / devicePixelRatio，画布后备缓冲 = CSS 尺寸 × DPR" : "未监听：DPR " + S.dpr + " 下画布按 1× 缓冲拉伸发糊" };

    var ib = defect("input_bounds_console_and_state_chain");
    var bad6 = [];
    if (S.overflow) bad6.push("UI 越界 1 处（允许 " + ib.ui_overflow_max + "）");
    if (S.lowText) bad6.push("关键文字不可读");
    if (S.consoleErrors > ib.console_errors_max) bad6.push("console error " + S.consoleErrors + " 条（允许 " + ib.console_errors_max + "）");
    out[6] = { status: bad6.length ? "fail" : "pass", detail: bad6.length ? bad6.join("；") : "再来一局 " + S.steps + " 步可达，无越界、关键文字可读、0 报错" };

    var eq = S.parser.length === S.renderer.length && S.parser.every(function (s, k) { return S.renderer[k] === s; });
    out[7] = { status: !ib.parser_state_count_equals_renderer || eq ? "pass" : "fail",
      detail: "解析器 " + S.parser.length + " 态 vs 渲染器 " + S.renderer.length + " 态" + (eq ? "，逐一对齐" : "，状态链断裂") };
    return out;
  }
  function combine(list) {
    if (list.indexOf("fail") >= 0) return "fail";
    if (list.indexOf("untested") >= 0) return "untested";
    if (list.indexOf("warning") >= 0) return "warning";
    return "pass";
  }

  /* ---------- 第一层：萤火回廊无头实跑 7 条玩法不变量 ---------- */
  function runLayer1(seed) {
    var FC = global.FireflyCorridor, PS = global.Personas;
    var res = [];
    function add(id, label, ok, detail) { res.push({ id: id, label: label, status: ok === null ? "untested" : (ok ? "pass" : "fail"), detail: detail }); }
    if (!FC || !PS) { add("boot", "能启动", null, "游戏引擎未加载"); return res; }
    var g = FC.create({ seed: seed, activate: false });
    var t0 = JSON.parse(g.renderGameToText());
    add("boot", "能启动", t0.mode === "play", "创建后进入 " + t0.mode);
    var idle = 0;
    while (!g.snapshot().gameOver && idle < 4000) { g.step(); idle += 1; }
    var idleText = JSON.parse(g.renderGameToText());
    var m0 = g.metrics();
    add("loop", "跑通核心循环", m0.result !== null, "无输入局 " + fmt(m0.survivalSec, 1) + "s 结束：" + m0.result);
    var canvasOk = null;
    if (doc && doc.createElement) {
      var c = doc.createElement("canvas");
      c.width = 320; c.height = 180;
      var ctx = c.getContext("2d");
      g.render(ctx, 1);
      var d = ctx.getImageData(0, 0, 320, 180).data, seen = {};
      for (var i = 0; i < d.length; i += 4 * 53) seen[(d[i] << 16) | (d[i + 1] << 8) | d[i + 2]] = 1;
      canvasOk = Object.keys(seen).length >= 8;
    }
    add("shot", "截图断言", canvasOk, canvasOk === null ? "无画布环境" : "结算画面像素非空，色数 ≥ 8");

    var gm = FC.create({ seed: seed, activate: false });
    var dm = PS.createDriver({ persona: "medium", game: gm, seed: seed });
    var asym = true, lastScore = 0, lastIds = null, lat = [];
    for (var f = 0; f < 1200 && !gm.snapshot().gameOver; f += 1) {
      dm.tick();
      gm.step();
      var ts = JSON.parse(gm.renderGameToText());
      var ids = ts.entities.filter(function (e) { return e.type === "firefly"; }).map(function (e) { return e.id; });
      if (lastIds) {
        var gone = lastIds.filter(function (id) { return ids.indexOf(id) < 0; }).length;
        if (gone !== ts.score - lastScore) asym = false;
      }
      lastIds = ids;
      lastScore = ts.score;
    }
    var mm = gm.metrics();
    lat = mm.inputLatencyFrames;
    var latP95 = mm.inputLatencyP95;
    add("feel", "手感不崩", latP95 !== null && latP95 <= 2, "输入→首帧反馈 P95 " + latP95 + " 帧");
    add("inv1", "能得 ≥1 分", mm.score >= 1, "中档画像 " + fmt(mm.survivalSec, 1) + "s 内得 " + mm.score + " 分");
    add("inv2", "无输入必败", m0.result === "lose", "零输入结局：" + m0.result);
    var btn = idleText.ui && idleText.ui.button;
    add("inv3", "结算按钮有可见文字", !!(btn && btn.label && btn.w > 0 && btn.h > 0), btn ? "按钮「" + btn.label + "」" + btn.w + "×" + btn.h : "结算页无按钮");
    var keys = ["mode", "score", "hp", "t", "seed", "entities", "warnings"];
    var okText = keys.every(function (k) { return Object.prototype.hasOwnProperty.call(t0, k); }) && Array.isArray(t0.entities);
    add("inv4", "render_game_to_text() 合法", okText, "JSON 可解析，含 " + keys.join(" / "));
    var gs = FC.create({ seed: seed, activate: false });
    var ds = PS.createDriver({ persona: "serious", game: gs, seed: seed });
    for (var w = 0; w < 3700 && !gs.snapshot().gameOver; w += 1) { ds.tick(); gs.step(); }
    add("inv5", "主动输入可胜", gs.metrics().result === "win", "认真打画像结局：" + gs.metrics().result);
    add("inv6", "实体交互不对称审计", asym, asym ? "萤火只在被提灯者收集时消失，危险物不影响萤火" : "萤火消失与得分不一致");
    var gq = FC.create({ seed: seed, activate: false });
    var KE = global.KeyboardEvent;
    function mk(type) { return typeof KE === "function" ? new KE(type, { key: "m", code: "KeyM" }) : { type: type, key: "m", code: "KeyM" }; }
    gq.input.push(mk("keydown")); gq.input.push(mk("keyup")); gq.step();
    var m1 = gq.snapshot().isMuted;
    gq.input.push(mk("keydown")); gq.input.push(mk("keyup")); gq.step();
    var m2 = gq.snapshot().isMuted;
    add("inv7", "静音切换可复原", m1 === true && m2 === false, "M 键两次：" + m1 + " → " + m2);
    return res;
  }
  function ensureCache() {
    var seed = LS.get("seed") >>> 0;
    if (cache.seed === seed && cache.layer1) return;
    cache.seed = seed;
    cache.layer1 = runLayer1(seed);
    cache.batch = global.Personas ? global.Personas.runBatch({ tier: "L0", personas: ["newbie", "medium", "serious"], seed: seed }) : null;
  }

  /* ---------- 样式 ---------- */
  function injectStyle() {
    if (doc.getElementById("tab-ladder-style")) return;
    var css = [
      ".ld-banner{font-size:16px;justify-content:center;border-color:var(--warn)}",
      ".ld-steps{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;align-items:end}",
      ".ld-step{border:2px solid var(--line);border-radius:10px;padding:12px;background:var(--panel2);min-width:0}",
      ".ld-step[data-layer='1']{min-height:120px}.ld-step[data-layer='2']{min-height:160px}.ld-step[data-layer='3']{min-height:200px}",
      ".ld-step h3{display:flex;gap:6px;align-items:center;margin:0 0 6px;color:var(--text)}.ld-step ul{margin:6px 0 0;padding-left:0;list-style:none;font-size:12px}",
      ".ld-step li{display:flex;gap:6px;align-items:flex-start;margin:3px 0;overflow-wrap:break-word;min-width:0}.ld-step li .badge{flex:none}.ld-step h3{overflow-wrap:break-word}",
      "@media (max-width:760px){.ld-steps{grid-template-columns:1fr}.ld-step{min-height:0!important}}",
      ".ld-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:16px}",
      ".ld-card .seg{display:flex;flex-wrap:wrap;max-width:100%}.ld-card .seg button{flex:1 1 auto}.ld-card .card-head{align-items:center}.ld-row{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:6px 0}",
      ".ld-sw{width:72px;height:40px;border-radius:6px;border:2px solid var(--line)}.ld-sw span{display:block;margin:10px auto;width:28px;height:16px;border-radius:3px}",
      ".ld-tiers{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:4px;font:12px var(--font-mono);font-variant-numeric:tabular-nums}",
      ".ld-tiers div{height:22px;border-radius:4px}.ld-tiers small{text-align:center;color:var(--muted)}",
      ".ld-canvas{display:block;width:100%;max-width:360px;height:auto;border:2px solid var(--line);border-radius:6px;background:#07080f}",
      ".ld-trap{font-size:13px;font-weight:700;color:var(--fail-ink);background:var(--fail);border-radius:6px;padding:6px 8px;margin-top:6px}",
      ".ld-detail{font-size:12px;color:var(--muted);margin:6px 0 0}",
      ".ld-mock{position:relative;width:220px;max-width:100%;height:120px;border:2px solid var(--line);border-radius:8px;background:#151a2e;color:#f3f6ff;padding:10px;overflow:visible;font-size:13px}",
      ".ld-mock button{position:absolute;left:60px;top:76px;width:100px;font:inherit;font-weight:700;border-radius:6px;border:2px solid #5ce1e6;background:#1d4f5a;color:#f3f6ff;padding:4px}",
      ".ld-mock[data-overflow=true] button{left:170px}.ld-mock .ld-oob{outline:3px solid var(--fail);outline-offset:2px}",
      ".ld-mock[data-low=true] b{color:#2a3150}",
      ".ld-chain{display:grid;grid-template-columns:1fr 1fr;gap:6px;font:12px var(--font-mono)}.ld-chain div{padding:3px 6px;border-radius:4px;background:var(--panel)}",
      ".ld-chain div[data-miss=true]{background:var(--fail);color:var(--fail-ink)}",
      ".ld-weak{position:relative;overflow:hidden}",
      ".ld-mark{display:inline-flex;font-weight:800;color:var(--warn-ink);background:var(--warn);border-radius:6px;padding:2px 8px;font-size:12px}"
    ].join("\n");
    doc.head.appendChild(el("style", { id: "tab-ladder-style" }, css));
  }

  /* ---------- DOM ---------- */
  function redCard(n, title, body) {
    var badge = UI.statusBadge("untested");
    var detail = el("p", { class: "ld-detail" }, "");
    var card = el("section", { class: "card ld-card", "data-test": "redline-" + n, "data-status": "untested" },
      [el("div", { class: "card-head" }, [el("h2", null, n + ". " + title), badge])].concat(Array.isArray(body) ? body : [body], [detail]));
    V.red[n] = { card: card, badge: badge, detail: detail };
    return card;
  }
  function colorInput(id, key) {
    var i = el("input", { type: "color", id: id, value: S[key], "data-test": id });
    i.addEventListener("input", function () { S[key] = i.value; save(); renderAll(); });
    return i;
  }
  function buildStage(host) {
    host.appendChild(el("div", { class: "tabpanel-head" }, [el("h2", null, "② 三层可玩性梯次 × 体验缺陷七红线"),
      el("p", null, "技术硬线 → 七红线与弱机器信号 → 真人留存校准，层层上锁；七红线阈值全部来自规则包。")]));
    host.appendChild(el("div", { class: "banner ld-banner", "data-test": "ladder-banner" }, [UI.icon("warn"), "全绿 ≠ 好玩；未测 ≠ 通过"]));

    V.steps = {};
    var steps = el("div", { class: "ld-steps", "data-test": "ladder-steps" });
    [[1, "技术硬线"], [2, "七红线与弱信号"], [3, "真人校准"]].forEach(function (s) {
      var badge = UI.statusBadge("untested");
      var lock = UI.icon("lock", "ic-sm");
      var list = el("ul");
      var box = el("div", { class: "ld-step", "data-layer": String(s[0]), "data-test": "ladder-layer-" + s[0], "data-status": "untested" },
        [el("h3", null, [lock, "第 " + s[0] + " 层 · " + s[1]]), badge, list]);
      V.steps[s[0]] = { box: box, badge: badge, lock: lock, list: list };
      steps.appendChild(box);
    });
    var jump = el("button", { type: "button", class: "btn", "data-test": "ladder-to-human" }, [UI.icon("human"), "去页签 ⑧ 真人校准"]);
    jump.addEventListener("click", function () { global.__PLAYTEST_LAB__.setTab("human"); });
    V.steps[3].list.appendChild(el("li", null, "AI 没有不耐烦、没有手、带先验污染：留存与主观维只能由真人校准。"));
    V.steps[3].box.appendChild(jump);
    host.appendChild(UI.card({ title: "三层梯次", subtitle: "下一层只有在上一层全部通过后才解锁；第三层永远需要真人。", body: steps }));

    V.red = {};
    var g = el("div", { class: "ld-grid" });
    V.fg = colorInput("ld-fg", "fg");
    V.bg = colorInput("ld-bg", "bg");
    V.carrier = UI.seg({ label: "取色载体", options: CARRIERS, value: S.carrier, onChange: function (v) { S.carrier = v; save(); renderAll(); } });
    V.sw = el("div", { class: "ld-sw" }, el("span"));
    V.ratio = el("b", { class: "num", "data-test": "redline-1-ratio" }, "—");
    V.trap = el("div", { class: "ld-trap", "data-test": "redline-1-trap", hidden: true }, "");
    g.appendChild(redCard(1, "对比度", [el("div", { class: "ld-row" }, [el("label", { for: "ld-fg" }, "前景"), V.fg, el("label", { for: "ld-bg" }, "背景"), V.bg, V.sw, V.ratio]),
      V.carrier, el("p", { class: "ld-detail" }, "取色五载体：background / border / ::before / ::after / box-shadow，只取 background 常会取空。"), V.trap]));

    V.gray = UI.seg({ options: [{ value: "ladder", label: "显式亮度阶梯" }, { value: "hsl", label: "HSL 同 L=52%（陷阱）" }], value: S.grayMode, testId: "redline-2-mode",
      onChange: function (v) { S.grayMode = v; save(); renderAll(); } });
    V.hue = UI.slider({ label: "色相起点", min: 0, max: 359, step: 1, value: S.hue, decimals: 0, onInput: function (v) { S.hue = v; save(); renderAll(); } });
    V.tiers = el("div", { class: "ld-tiers" });
    g.appendChild(redCard(2, "灰度可分", [V.gray, V.hue, V.tiers]));

    V.speed = UI.slider({ label: "每帧位移（px）", min: 1, max: 20, step: 1, value: S.speed, decimals: 0, testId: "redline-3-speed", onInput: function (v) { S.speed = v; save(); renderAll(); } });
    V.motion = el("canvas", { class: "ld-canvas", width: "360", height: "60", "data-test": "redline-3-canvas" });
    g.appendChild(redCard(3, "每帧位移 / 直径", [V.speed, V.motion]));

    V.wall = UI.slider({ label: "碰撞体厚度（px）", min: 2, max: 40, step: 1, value: S.wall, decimals: 0, testId: "redline-4-wall", onInput: function (v) { S.wall = v; save(); renderAll(); } });
    V.coll = el("canvas", { class: "ld-canvas", width: "360", height: "60", "data-test": "redline-4-canvas" });
    V.tunnel = el("p", { class: "ld-detail", "data-test": "redline-4-tunnel" }, "");
    g.appendChild(redCard(4, "碰撞余量", [V.wall, V.coll, V.tunnel]));

    V.dpr = UI.seg({ label: "设备像素比", options: [{ value: 1, label: "DPR 1" }, { value: 2, label: "DPR 2" }], value: S.dpr, onChange: function (v) { S.dpr = v; save(); renderAll(); } });
    V.listen = UI.toggle({ label: "监听 resize / DPR", checked: S.listen, testId: "redline-5-listen", onChange: function (v) { S.listen = v; save(); renderAll(); } });
    V.dprCanvas = el("canvas", { class: "ld-canvas", "data-test": "redline-5-canvas", style: "width:180px;height:60px" });
    g.appendChild(redCard(5, "DPR / resize", [el("div", { class: "ld-row" }, [V.dpr, V.listen]), V.dprCanvas]));

    V.mock = el("div", { class: "ld-mock", "data-test": "redline-6-mock" }, [el("div", null, "本局结算"), el("b", null, "萤火 7 / 15 · 存活 31 秒"), el("button", { type: "button", tabindex: "-1" }, "再来一局")]);
    V.overflow = UI.toggle({ label: "按钮越界", checked: S.overflow, testId: "redline-6-overflow", onChange: function (v) { S.overflow = v; save(); renderAll(); } });
    V.low = UI.toggle({ label: "关键文字不可读", checked: S.lowText, onChange: function (v) { S.lowText = v; save(); renderAll(); } });
    V.cerr = UI.slider({ label: "模拟 console error 条数", min: 0, max: 5, step: 1, value: S.consoleErrors, decimals: 0, onInput: function (v) { S.consoleErrors = v; save(); renderAll(); } });
    g.appendChild(redCard(6, "步数 / 越界 / 可读 / 报错", [V.mock, el("div", { class: "ld-row" }, [V.overflow, V.low]), V.cerr]));

    V.chain = el("div", { class: "ld-chain", "data-test": "redline-7-chain" });
    g.appendChild(redCard(7, "状态链断裂", [el("p", { class: "ld-detail" }, "左：解析器能产出的状态；右：渲染器能画出的状态。"), V.chain]));
    host.appendChild(g);

    V.heat = el("div", { "data-test": "ladder-heatmap" });
    V.loops = el("div", { "data-test": "ladder-loops" });
    V.found = el("div", { "data-test": "ladder-found" });
    host.appendChild(UI.card({ className: "ld-weak", testId: "ladder-weak", title: "弱机器信号", badge: el("span", { class: "ld-mark", "data-test": "ladder-watermark" }, "侧写，不锚定乐趣"),
      subtitle: "核心循环时长、死亡热点、机制使用频次与发现 / 错过清单，只用来找疑点，不能换算成「好玩」。", body: [V.loops, V.heat, V.found] }));
    host.appendChild(UI.card({ body: UI.copyBox({ label: "等价 CLI 命令", text: "python -B tools/playtest_eval_cli.py probe <web-dir> --out probe.json --repo-health", testId: "ladder-cli" }) }));
  }
  function buildControls(host) {
    var thr = (R.experience_defects || []).map(function (d) {
      var parts = Object.keys(d).filter(function (k) { return k !== "id" && k !== "note" && k !== "metric"; }).map(function (k) { return k + "=" + d[k]; });
      return el("li", null, [el("b", null, d.id), " " + parts.join("，")]);
    });
    host.appendChild(UI.card({ title: "七红线阈值（规则包）", subtitle: "以下数值读取自 PLAYTEST_RULES.experience_defects，页面内没有硬编码阈值。",
      body: el("ul", { class: "ld-detail", "data-test": "ladder-thresholds", style: "padding-left:16px" }, thr) }));
  }

  /* ---------- 渲染 ---------- */
  function drawMotion(r3) {
    var c = V.motion, g = c.getContext("2d"), mf = defect("motion_frame");
    g.fillStyle = "#07080f"; g.fillRect(0, 0, c.width, c.height);
    var span = c.width - BALL_D;
    var x = (frame * S.speed) % span;
    if (r3 >= mf.warn_at) {
      for (var k = 3; k >= 1; k -= 1) {
        g.globalAlpha = 0.12 * (4 - k);
        g.fillStyle = "#ff6b7a";
        g.beginPath(); g.arc(((x - k * S.speed) % span + span) % span + BALL_D / 2, 30, BALL_D / 2, 0, 6.283); g.fill();
      }
      g.globalAlpha = 1;
    }
    g.fillStyle = r3 < mf.smooth_below ? "#7ef29d" : (r3 < mf.warn_at ? "#ffb454" : "#ff6b7a");
    g.beginPath(); g.arc(x + BALL_D / 2, 30, BALL_D / 2, 0, 6.283); g.fill();
  }
  function drawCollision() {
    var c = V.coll, g = c.getContext("2d");
    g.fillStyle = "#07080f"; g.fillRect(0, 0, c.width, c.height);
    var w0 = 220, t = S.wall, v = S.speed;
    g.fillStyle = "#b794ff"; g.fillRect(w0, 6, t, 48);
    var phase = (frame * 3) % Math.max(1, v);
    var hit = null, tunneled = false, prev = null;
    for (var x = 10 + phase; x < c.width; x += v) {
      var overlap = x + BULLET_R >= w0 && x - BULLET_R <= w0 + t;
      if (overlap) { hit = x; break; }
      if (prev !== null && prev + BULLET_R < w0 && x - BULLET_R > w0 + t) { tunneled = true; }
      g.fillStyle = tunneled ? "#ff6b7a" : "#5ce1e6";
      g.fillRect(Math.round(x) - BULLET_R, 28, BULLET_R * 2, BULLET_R * 2);
      prev = x;
    }
    if (hit !== null) { g.fillStyle = "#7ef29d"; g.fillRect(Math.round(hit) - 3, 27, 6, 6); }
    V.tunnel.textContent = tunneled ? "本帧穿模：采样点直接跳过了墙体。" : (hit !== null ? "本帧命中墙体。" : "");
    V.tunnel.setAttribute("data-tunneled", String(tunneled));
  }
  function drawDpr() {
    var c = V.dprCanvas;
    var scale = S.listen ? S.dpr : 1;
    if (c.width !== 180 * scale) { c.width = 180 * scale; c.height = 60 * scale; }
    var g = c.getContext("2d");
    g.setTransform(scale, 0, 0, scale, 0, 0);
    g.fillStyle = "#07080f"; g.fillRect(0, 0, 180, 60);
    g.fillStyle = "#f5cc6a"; g.font = "700 14px sans-serif"; g.fillText("萤火 7 / 15", 10, 24);
    g.strokeStyle = "#5ce1e6"; g.lineWidth = 1; g.beginPath(); g.arc(140, 30, 16, 0, 6.283); g.stroke();
    g.setTransform(1, 0, 0, 1, 0, 0);
    c.style.imageRendering = S.listen ? "auto" : "pixelated";
  }
  function renderRedlines(j) {
    for (var n = 1; n <= 7; n += 1) {
      var r = V.red[n], st = j[n].status;
      r.card.setAttribute("data-status", st);
      UI.setBadge(r.badge, st);
      r.detail.textContent = j[n].detail;
    }
    V.sw.style.background = S.bg;
    V.sw.firstChild.style.background = S.carrier === "background" ? S.fg : "transparent";
    V.sw.firstChild.style.border = S.carrier === "border" ? "3px solid " + S.fg : "0";
    V.sw.firstChild.style.boxShadow = S.carrier === "box-shadow" ? "0 0 0 3px " + S.fg : "none";
    V.ratio.textContent = fmt(j[1].value) + ":1";
    if (j[1].trap) { V.trap.removeAttribute("hidden"); V.trap.textContent = "比值恰好 1.00：多半取色取空了——前景与背景取到同一个颜色，换个载体（border / 伪元素 / box-shadow）重新取。"; }
    else V.trap.setAttribute("hidden", "");
    V.fg.value = S.fg; V.bg.value = S.bg; V.carrier.setValue(S.carrier);
    V.gray.setValue(S.grayMode); V.hue.setValue(S.hue);
    V.tiers.textContent = "";
    j[2].cols.forEach(function (c) { V.tiers.appendChild(el("div", { style: "background:" + c, title: c })); });
    j[2].cols.forEach(function (c) { V.tiers.appendChild(el("div", { style: "background:" + grayHex(c), title: "灰度 " + grayHex(c) })); });
    j[2].lums.forEach(function (l) { V.tiers.appendChild(el("small", null, fmt(l, 3))); });
    if (S.grayMode === "hsl") V.red[2].detail.textContent += "；同 L=52% 下相对亮度最大 / 最小 ≈ " + fmt(j[2].spread, 1) + " 倍";
    V.speed.setValue(S.speed); V.wall.setValue(S.wall);
    V.dpr.setValue(S.dpr); V.listen.setChecked(S.listen);
    V.overflow.setChecked(S.overflow); V.low.setChecked(S.lowText); V.cerr.setValue(S.consoleErrors);
    V.mock.setAttribute("data-overflow", String(S.overflow));
    V.mock.setAttribute("data-low", String(S.lowText));
    var btn = V.mock.querySelector("button");
    var mr = V.mock.getBoundingClientRect(), br = btn.getBoundingClientRect();
    var oob = br.right > mr.right + 0.5 || br.bottom > mr.bottom + 0.5 || br.left < mr.left - 0.5;
    btn.classList.toggle("ld-oob", oob);
    V.chain.textContent = "";
    var n2 = Math.max(S.parser.length, S.renderer.length);
    for (var k = 0; k < n2; k += 1) {
      var a = S.parser[k], b = S.renderer[k];
      V.chain.appendChild(el("div", { "data-miss": String(S.renderer.indexOf(a) < 0) }, a || "—"));
      V.chain.appendChild(el("div", { "data-miss": String(b === undefined || S.parser.indexOf(b) < 0) }, b || "（缺）"));
    }
    drawMotion(j[3].value);
    drawCollision();
    drawDpr();
  }
  function renderLayers(j) {
    ensureCache();
    var l1 = cache.layer1 || [];
    var s1 = combine(l1.map(function (x) { return x.status; }));
    var s2 = s1 === "pass" ? combine([1, 2, 3, 4, 5, 6, 7].map(function (n) { return j[n].status; })) : "untested";
    var states = { 1: s1, 2: s2, 3: "untested" };
    [1, 2, 3].forEach(function (n) {
      var st = V.steps[n];
      st.box.setAttribute("data-status", states[n]);
      UI.setBadge(st.badge, states[n]);
      var unlocked = n === 1 || states[n - 1] === "pass";
      var use = st.lock.querySelector("use");
      if (use) use.setAttribute("href", unlocked ? "#i-unlock" : "#i-lock");
    });
    V.steps[1].list.textContent = "";
    l1.forEach(function (x) {
      var lbl = el("span");
      String(x.label).split("_").forEach(function (part, idx, arr) {
        lbl.appendChild(doc.createTextNode(idx < arr.length - 1 ? part + "_" : part));
        if (idx < arr.length - 1) lbl.appendChild(el("wbr"));
      });
      V.steps[1].list.appendChild(el("li", { "data-test": "ladder-inv-" + x.id, "data-status": x.status, title: x.detail }, [UI.statusBadge(x.status), lbl]));
    });
    V.steps[2].list.textContent = "";
    [1, 2, 3, 4, 5, 6, 7].forEach(function (n) {
      var names = { 1: "对比度", 2: "灰度可分", 3: "每帧位移", 4: "碰撞余量", 5: "DPR / resize", 6: "越界 / 可读 / 报错", 7: "状态链" };
      V.steps[2].list.appendChild(el("li", null, [UI.statusBadge(j[n].status), names[n]]));
    });
    if (s1 !== "pass") V.steps[2].list.appendChild(el("li", null, "第一层未全部通过：本层判定挂起（未测 ≠ 通过）。"));
  }
  function renderWeak() {
    var b = cache.batch;
    V.loops.textContent = "";
    V.heat.textContent = "";
    V.found.textContent = "";
    if (!b) { V.loops.appendChild(el("p", { class: "ld-detail" }, "画像引擎未加载。")); return; }
    var rows = Object.keys(b.perPersona).map(function (id) {
      var runs = b.runs.filter(function (r) { return r.persona === id; });
      var dashes = runs.reduce(function (a, r) { return a + (r.actions.steps || []).filter(function (s) { return s.buttons.indexOf("space") >= 0; }).length; }, 0);
      var moves = runs.reduce(function (a, r) { return a + (r.actions.steps || []).filter(function (s) { return s.buttons.length && s.buttons.indexOf("space") < 0; }).length; }, 0);
      return { who: b.perPersona[id].label, loop: runs.map(function (r) { return fmt(r.survivalSec, 1); }).join(" / "), deaths: String(runs.reduce(function (a, r) { return a + r.deaths.length; }, 0)),
        dash: String(dashes), move: String(moves) };
    });
    V.loops.appendChild(UI.table({ caption: "核心循环时长与机制使用频次（L0 样例批次 · 种子 " + b.seed + "）",
      columns: [{ key: "who", label: "画像" }, { key: "loop", label: "每局时长 s" }, { key: "deaths", label: "死亡", align: "right" },
        { key: "move", label: "移动段", align: "right" }, { key: "dash", label: "冲刺次", align: "right" }], rows: rows }));
    var pts = [];
    b.runs.forEach(function (r) { (r.deathHeat || []).forEach(function (p) { pts.push(p); }); });
    if (global.LabCharts) {
      if (V.heatChart) V.heatChart.destroy();
      V.heatChart = global.LabCharts.heatmap(V.heat, { points: pts, width: 320, height: 180, cols: 16, rows: 9, scale: "amber",
        legend: function (mx) { return "死亡热点（共 " + pts.length + " 次死亡，最多一格 " + mx + " 次；色越深越集中）"; } }, { label: "死亡热点热力图", cellHeight: 22 });
    }
    var arena = LS.get("tabs.arena");
    var foundKinds = arena && Array.isArray(arena.findings) ? arena.findings.map(function (f) { return f.signal; }) : [];
    var injected = arena && arena.injectors ? arena.injectors : {};
    var injKey = { swallow: "swallowInput", unfair: "shortTelegraph", errors: "errorUnderLoad", settlement: "skipSettlement", spike: "frameSpike" };
    var list = el("ul", { class: "ld-detail", style: "padding-left:16px" });
    Object.keys(SIGNAL_NAMES).forEach(function (k) {
      var st = foundKinds.indexOf(k) >= 0 ? "发现" : (injected[injKey[k]] ? "错过（已注入但未登记）" : "未注入，无从判断");
      list.appendChild(el("li", { "data-signal": k }, SIGNAL_NAMES[k] + "：" + st));
    });
    V.found.appendChild(el("h3", null, "发现 vs 错过（来自页签 ① 沙盘）"));
    V.found.appendChild(list);
  }
  function renderAll() {
    if (!V) return;
    var j = judge();
    renderRedlines(j);
    renderLayers(j);
  }

  /* ---------- 预设 ---------- */
  function preset(label, patch) {
    return { label: label, apply: function () { S = Object.assign(defaults(), clone(patch || {})); save(); renderAll(); } };
  }
  var PRESETS = {
    tunneling: preset("高速穿模", { speed: 14, wall: 8 }),
    "hsl-trap": preset("HSL 灰度陷阱", { grayMode: "hsl" }),
    "contrast-empty-sample": preset("取色取空", { fg: "#151a2e", bg: "#151a2e", carrier: "::before" }),
    "state-chain-break": preset("状态链断裂", { parser: ["title", "play", "paused", "result"], renderer: MODES.slice() })
  };

  global.PlaytestTabs.register("ladder", {
    presets: PRESETS,
    mount: function (ctx) {
      injectStyle();
      restore();
      V = {};
      buildControls(ctx.controls);
      buildStage(ctx.stage);
      ensureCache();
      renderAll();
      renderWeak();
    },
    unmount: function () {
      if (V && V.heatChart) V.heatChart.destroy();
      V = null;
    },
    onState: function (state, changed) {
      if (!V) return;
      if (changed.indexOf("seed") >= 0) { ensureCache(); renderAll(); renderWeak(); }
    },
    step: function (n) {
      frame += n || 1;
    },
    render: function () {
      if (!V) return;
      var j = judge();
      drawMotion(j[3].value);
      drawCollision();
    }
  });
  global.PlaytestLadderTab = { judge: judge, runLayer1: runLayer1 };
})(typeof window !== "undefined" ? window : globalThis);
