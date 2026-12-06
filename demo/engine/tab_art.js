/* tab_art.js — 页签 ③ 美术先行闸门 × D11A 六子锚点 × 实机掉色。
 * 概念闸门与掉色比对只调 PlaytestArt.conceptGate / drift，实机 D11A 只经 LabState.payload 交给 PlaytestCore.evaluate 合成；
 * 两块原创像素板（暗夜回廊提灯者与萤火）由本文件程序化绘制，实机板受「实现掉色」滑杆实时压扁。
 * 零依赖 / file:// 可用：普通 <script src> 加载，通过 PlaytestTabs.register('art', …) 挂载。
 */
(function (global) {
  "use strict";

  if (!global.PlaytestTabs || !global.LabUI || !global.LabState) return;
  var UI = global.LabUI;
  var LS = global.LabState;
  var doc = global.document;
  var R = global.PLAYTEST_RULES || {};
  var AG = R.art_gate || {};
  var SUBS = ["A1", "A2", "A3", "A4", "A5", "A6"];
  var CONCEPT = AG.concept_items || ["A1", "A2", "A3", "A6"];
  var SUB_LABEL = { A1: "A1 色板统一", A2: "A2 原创辨识", A3: "A3 清晰可读", A4: "A4 动态质感", A5: "A5 界面设计", A6: "A6 缩略吸引" };
  var CAPS = [
    { key: "lookalike", label: "「一眼像」票数过半", hint: "A2 封顶 " + AG.lookalike_a2_cap + " + P0 + 否决", test: "art-cap-lookalike" },
    { key: "form", label: "网页表单式界面", hint: "A5 封顶 " + AG.form_ui_a5_cap, test: "art-cap-form" },
    { key: "static", label: "完全静止大块 > " + Math.round((AG.static_area_ratio_max || 0.4) * 100) + "%", hint: "A4 封顶 " + AG.static_area_a4_cap, test: "art-cap-static" },
    { key: "thumb", label: "128×128 缩略不可辨", hint: "A6 封顶 " + AG.thumb_128_a6_cap, test: "art-cap-thumb" }
  ];
  var W = 160, H = 90;

  /* ---------- 原创像素图（3 阶定向明暗 + 1px 轮廓） ---------- */
  var SPR = {
    player: ["....oooo....", "...oLLLMo...", "..oLLMMMDo..", "..oLMssSDo..", "..oMsseSDo..", "..oMMsSSDo..", ".oLMMMMMDDo.", ".oLMMMMMMDo.",
      "oLMMMMMMMDo.", "oLMMMMMMMDo.", "oMMMMMMMDDo.", "oMMMMMMDDDo.", ".oMMMMMDDDo.", ".oDDDDDDDo..", "..oSo..oSo..", "..oo....oo.."],
    lantern: ["..o..", ".ooo.", "oYYGo", "oYGGo", "oGGgo", ".ooo."],
    firefly: ["..o..", ".oLo.", "oLMDo", ".oDo.", "..o.."],
    flame: ["....o....", "...oWo...", "...oLo...", "..oLWLo..", "..oLMLo..", ".oLMMMLo.", ".oMMDMMo.", "oLMDDDMLo", "oMDDDDDMo", "oMDDDDDMo", ".oDDDDDo.", "..ooooo.."]
  };
  var PAL = {
    out: [7, 8, 15],
    player: { L: [104, 207, 201], M: [46, 133, 144], D: [29, 79, 90], s: [233, 201, 164], S: [185, 142, 108], e: [7, 8, 15] },
    lantern: { Y: [255, 243, 196], G: [245, 204, 106], g: [168, 116, 31] },
    firefly: { L: [255, 248, 214], M: [245, 204, 106], D: [168, 118, 31] },
    flame: { W: [255, 244, 208], L: [255, 210, 122], M: [255, 122, 61], D: [192, 57, 31] },
    wall: { D: [12, 14, 30], M: [20, 24, 50], L: [32, 38, 74] },
    floor: { D: [19, 23, 48], M: [27, 32, 64], L: [40, 47, 88] },
    warn: [255, 180, 84], dark: [5, 6, 16], silBg: [214, 218, 230], silInk: [12, 14, 26]
  };
  var TONE = { L: 2, M: 1, D: 0, s: 2, S: 0, Y: 2, G: 1, g: 0, W: 2 };
  var SAME = { L: "M", D: "M", s: "s", S: "s", Y: "G", g: "G", W: "L" };
  var BAYER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5];
  var ENTITIES = [
    { spr: "player", x: 50, y: 38, role: "主角" }, { spr: "lantern", x: 61, y: 47 },
    { spr: "flame", x: 104, y: 44, role: "危险物" }, { spr: "firefly", x: 94, y: 30, role: "道具" },
    { spr: "firefly", x: 122, y: 60 }, { spr: "firefly", x: 28, y: 62 }
  ];
  var LIGHTS = [[64, 50, 36], [96, 32, 11], [124, 62, 11], [30, 64, 11], [108, 54, 18]];

  function clamp(v, a, b) { return v < a ? a : (v > b ? b : v); }
  function hash2(x, y) { var h = Math.imul(x | 0, 374761393) + Math.imul(y | 0, 668265263); h = Math.imul(h ^ (h >>> 13), 1274126177); return ((h ^ (h >>> 16)) >>> 0) / 4294967296; }

  function makeBuf() { return new Uint8ClampedArray(W * H * 4); }
  function put(buf, x, y, c) {
    if (x < 0 || y < 0 || x >= W || y >= H) return;
    var o = (y * W + x) * 4;
    buf[o] = c[0]; buf[o + 1] = c[1]; buf[o + 2] = c[2]; buf[o + 3] = 255;
  }
  function liveColor(c, f) {
    var g = 0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2];
    var k = f * 0.75;
    return [c[0] + (g - c[0]) * k, c[1] + (g - c[1]) * k, c[2] + (g - c[2]) * k];
  }
  function toneKey(ch, f) {
    if (f >= 0.67 && SAME[ch]) return SAME[ch] === "L" ? "M" : SAME[ch];
    if (f >= 0.34 && TONE[ch] === 2 && SAME[ch]) return SAME[ch];
    return ch;
  }
  /** 画一块板：mode = concept | live；fade 0–1 只作用于实机板；silhouette 时实体涂黑、背景换浅灰。 */
  function drawBoard(mode, fade, silhouette) {
    var buf = makeBuf();
    var f = mode === "live" ? fade : 0;
    function col(c) { return f > 0 ? liveColor(c, f) : c; }
    var x, y;
    for (y = 0; y < H; y += 1) {
      for (x = 0; x < W; x += 1) {
        var c;
        if (silhouette) c = PAL.silBg;
        else if (y < 21) {
          var row = Math.floor(y / 4), off = row % 2 ? 4 : 0, bx = (x + off) % 8, by = y % 4;
          var pillar = [20, 84, 148].some(function (p) { return x >= p && x < p + 6; });
          if (pillar) c = x % 6 === 0 ? PAL.out : (x % 6 < 3 ? PAL.wall[toneKey("L", f)] : PAL.wall.M);
          else if (by === 3 || bx === 7) c = PAL.out;
          else c = by === 0 && f < 0.34 ? PAL.wall.L : (hash2(x >> 3, row) < 0.25 ? PAL.wall[toneKey("L", f)] : PAL.wall.M);
        } else if (y < 23) c = y === 21 ? PAL.floor[toneKey("L", f)] : PAL.out;
        else if (y < 84) {
          var tx = x % 8, ty = (y - 23) % 8;
          if (tx === 0 || ty === 0) c = PAL.floor[toneKey("L", f)];
          else if (tx === 7 || ty === 7) c = PAL.floor[toneKey("D", f)];
          else c = hash2(x >> 3, (y - 23) >> 3) < 0.15 ? PAL.floor[toneKey("D", f)] : PAL.floor.M;
        } else c = y === 84 ? PAL.out : PAL.wall.M;
        put(buf, x, y, silhouette ? c : col(c));
      }
    }
    if (!silhouette) {
      var rx = 112, ry = 60;
      for (var i = 0; i < 48; i += 1) {
        if (i % 4 >= 2 && f < 0.5) continue;
        var a = i / 48 * 6.283;
        put(buf, Math.round(rx + Math.cos(a) * 9), Math.round(ry + Math.sin(a) * 5), col(PAL.warn));
      }
    }
    ENTITIES.forEach(function (e) {
      var rows = SPR[e.spr], pal = PAL[e.spr];
      for (var yy = 0; yy < rows.length; yy += 1) {
        for (var xx = 0; xx < rows[yy].length; xx += 1) {
          var ch = rows[yy][xx];
          if (ch === ".") continue;
          if (silhouette) { put(buf, e.x + xx, e.y + yy, PAL.silInk); continue; }
          if (ch === "o") { if (f < 0.5) put(buf, e.x + xx, e.y + yy, PAL.out); else put(buf, e.x + xx, e.y + yy, col(pal.M || pal.G || pal.L)); continue; }
          var key = toneKey(ch, f);
          put(buf, e.x + xx, e.y + yy, col(pal[key] || pal[ch]));
        }
      }
    });
    if (!silhouette) {
      for (y = 0; y < H; y += 1) {
        for (x = 0; x < W; x += 1) {
          var best = 0;
          for (var l = 0; l < LIGHTS.length; l += 1) {
            var L = LIGHTS[l], dx = x - L[0], dy = (y - L[1]) * 1.2;
            best = Math.max(best, 1 - Math.sqrt(dx * dx + dy * dy) / L[2]);
          }
          var dark = 1 - clamp(best * 1.6, 0, 1);
          var alpha;
          if (f >= 0.5) alpha = dark * 0.45;
          else {
            var lvl = dark * 3 + BAYER[(y & 3) * 4 + (x & 3)] / 16 - 0.5;
            alpha = [0, 0.3, 0.55, 0.75][lvl < 0.5 ? 0 : (lvl < 1.5 ? 1 : (lvl < 2.5 ? 2 : 3))];
          }
          var o = (y * W + x) * 4;
          for (var ch2 = 0; ch2 < 3; ch2 += 1) buf[o + ch2] = buf[o + ch2] * (1 - alpha) + PAL.dark[ch2] * alpha;
        }
      }
    }
    return buf;
  }
  function blit(canvas, buf, scale) {
    var small = doc.createElement("canvas");
    small.width = W; small.height = H;
    var sctx = small.getContext("2d");
    var img = sctx.createImageData(W, H);
    img.data.set(buf);
    sctx.putImageData(img, 0, 0);
    var ctx = canvas.getContext("2d");
    ctx.imageSmoothingEnabled = false;
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(small, 0, 0, W * scale, H * scale);
  }
  /** 剪影可区分率：三类实体（主角 / 危险物 / 道具）掩码居中对齐后两两 IoU < 0.6 视为可区分。 */
  function silhouetteRate() {
    function mask(name) {
      var rows = SPR[name], m = [];
      var ox = Math.floor((16 - rows[0].length) / 2), oy = Math.floor((16 - rows.length) / 2);
      for (var i = 0; i < 256; i += 1) m.push(0);
      rows.forEach(function (r, y) { for (var x = 0; x < r.length; x += 1) if (r[x] !== ".") m[(y + oy) * 16 + x + ox] = 1; });
      return m;
    }
    var names = ["player", "flame", "firefly"], masks = names.map(mask), pairs = 0, ok = 0, worst = 0;
    for (var a = 0; a < 3; a += 1) for (var b = a + 1; b < 3; b += 1) {
      var inter = 0, uni = 0;
      for (var i = 0; i < 256; i += 1) { inter += masks[a][i] & masks[b][i]; uni += masks[a][i] | masks[b][i]; }
      var iou = uni ? inter / uni : 1;
      worst = Math.max(worst, iou);
      pairs += 1;
      if (iou < 0.6) ok += 1;
    }
    return { rate: ok / pairs, ok: ok, pairs: pairs, worstIoU: worst };
  }

  /* ---------- 状态 ---------- */
  function clone(v) { return JSON.parse(JSON.stringify(v)); }
  function el(tag, attrs, kids) { return UI.el(tag, attrs, kids); }
  function fmt(v, d) { return UI.fmt(v, d === undefined ? 2 : d); }
  function defaults() { return { concept: { A1: 4, A2: 4, A3: 4, A6: 4 }, approved: true, fade: 0, silhouette: false }; }
  var T = defaults();
  var V = null;

  function saveTab() { LS.set("tabs.art", clone(T)); }
  function restoreTab() {
    var s = LS.get("tabs.art");
    if (s && typeof s === "object") T = Object.assign(defaults(), clone(s));
  }
  function conceptInput() {
    var items = {};
    CONCEPT.forEach(function (k) { items[k] = { score: T.concept[k], reason: "概念稿评审", reference: "concept/" + k.toLowerCase() + ".png" }; });
    return { items: items, approved_by: T.approved ? "美术负责人" : "", approved_at: T.approved ? "概念评审 R1" : "" };
  }
  function hasRef(e) { return !!(e && typeof e.reference === "string" && e.reference.trim() && typeof e.reason === "string" && e.reason.trim()); }
  function liveSub(p, k) { var d = p.dims && p.dims.D11A; return d && d.subanchors ? d.subanchors[k] : null; }
  function mutate(fn) {
    var p = clone(LS.get("payload") || {});
    p.dims = p.dims || {};
    var d = p.dims.D11A && typeof p.dims.D11A === "object" ? p.dims.D11A : { evidence: "E2" };
    if (!d.evidence) d.evidence = "E2";
    d.subanchors = d.subanchors || {};
    SUBS.forEach(function (k) {
      if (!d.subanchors[k] || typeof d.subanchors[k] !== "object") {
        d.subanchors[k] = { score: typeof d.score === "number" ? d.score : 4, evidence: d.evidence, reference: "shots/live-" + k.toLowerCase() + ".png", reason: "实机截图逐项取证" };
      }
    });
    p.dims.D11A = d;
    p.require_evidence_refs = true;
    fn(p, d);
    LS.set({ payload: p });
  }
  function capOn(p, key) {
    var m = p.art_metrics || {};
    if (key === "lookalike") return m.lookalike_majority === true;
    if (key === "form") return m.ui_form_like === true;
    if (key === "static") return typeof m.static_area_ratio === "number" && m.static_area_ratio > (AG.static_area_ratio_max || 0.4);
    return m.thumb_128_ok === false;
  }
  function setCap(p, key, on) {
    var m = Object.assign({}, p.art_metrics || {});
    if (key === "lookalike") { if (on) m.lookalike_majority = true; else delete m.lookalike_majority; }
    else if (key === "form") { if (on) m.ui_form_like = true; else delete m.ui_form_like; }
    else if (key === "static") { if (on) m.static_area_ratio = Math.min(1, (AG.static_area_ratio_max || 0.4) + 0.15); else delete m.static_area_ratio; }
    else { if (on) m.thumb_128_ok = false; else delete m.thumb_128_ok; }
    if (Object.keys(m).length) p.art_metrics = m; else delete p.art_metrics;
  }

  /* ---------- 样式 ---------- */
  function injectStyle() {
    if (doc.getElementById("tab-art-style")) return;
    var css = [
      ".at-boards{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:16px}",
      ".at-board canvas{display:block;width:100%;max-width:480px;height:auto;image-rendering:pixelated;border:2px solid var(--line);border-radius:6px}",
      ".at-board .card-sub{min-height:3.2em}.at-sils{display:flex;flex-wrap:wrap;gap:16px}.at-sils figure{margin:0;text-align:center}",
      ".at-sils canvas{display:block;width:72px;height:72px;image-rendering:pixelated;border:2px solid var(--line);border-radius:6px;background:#d6dae6}.at-sils figcaption{font-size:12px;color:var(--muted);margin-top:4px}",
      ".at-sub{padding:6px 0;border-bottom:1px solid var(--line)}.at-sub:last-child{border-bottom:0}.at-sub .ctl{margin:0}",
      ".at-sub .at-row{display:flex;justify-content:space-between;align-items:center;gap:8px;font-size:12px;color:var(--muted)}",
      ".at-sub b{color:var(--text);font-variant-numeric:tabular-nums}.at-sub .switch{font-size:12px}",
      ".at-flags{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0}",
      ".at-card{border:2px solid var(--line);border-radius:10px;padding:10px 12px;margin-top:8px;font-size:13px;background:var(--panel2)}",
      ".at-card header{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-bottom:4px}",
      ".at-thumbs{display:flex;flex-wrap:wrap;gap:16px;align-items:flex-end}.at-thumbs figure{margin:0}.at-thumbs figcaption{font-size:12px;color:var(--muted);margin-top:4px}",
      ".at-thumbs canvas{display:block;border:2px solid var(--line);border-radius:4px}",
      ".at-grid{display:grid;grid-template-columns:minmax(0,1fr);gap:16px}",
      ".at-big{font:800 28px/1.1 var(--font-mono);font-variant-numeric:tabular-nums}"
    ].join("\n");
    doc.head.appendChild(el("style", { id: "tab-art-style" }, css));
  }

  /* ---------- DOM ---------- */
  function buildControls(host) {
    V.concept = {};
    var cbody = CONCEPT.map(function (k) {
      var s = UI.slider({ label: "概念 " + SUB_LABEL[k], min: 0, max: 5, step: 0.5, value: T.concept[k], testId: "art-concept-" + k,
        onInput: function (v) { T.concept[k] = v; saveTab(); renderAll(); } });
      V.concept[k] = s;
      return s;
    });
    V.approved = UI.toggle({ label: "负责人书面批准", checked: T.approved, testId: "art-approved", onChange: function (v) { T.approved = v; saveTab(); renderAll(); } });
    host.appendChild(UI.card({ title: "概念先行闸门", subtitle: "A1 / A2 / A3 / A6 均 ≥ " + AG.concept_min + " 且有负责人批准才开闸；权重 20:20:20:15 归一为概念基线。",
      body: cbody.concat([V.approved]), testId: "art-concept" }));

    V.live = {};
    var lbody = SUBS.map(function (k) {
      var row = {};
      row.slider = UI.slider({ label: "实机 " + SUB_LABEL[k], min: 0, max: 5, step: 0.5, value: 4, testId: "art-live-" + k,
        onInput: function (v) { mutate(function (p, d) { d.subanchors[k].score = v; }); } });
      row.eff = el("b", { "data-test": "art-live-" + k + "-eff" }, "—");
      row.ref = UI.toggle({ label: "证据引用与理由", testId: "art-ref-" + k, onChange: function (v) {
        mutate(function (p, d) {
          var e = d.subanchors[k];
          if (v) { e.reference = "shots/live-" + k.toLowerCase() + ".png"; e.reason = "实机截图逐项取证"; } else { delete e.reference; delete e.reason; }
        });
      } });
      row.caps = el("div", { class: "ld-detail", style: "font-size:12px;color:var(--muted)" }, "");
      V.live[k] = row;
      return el("div", { class: "at-sub", "data-sub": k }, [row.slider, el("div", { class: "at-row" }, [el("span", null, ["有效分 ", row.eff]), row.ref]), row.caps]);
    });
    host.appendChild(UI.card({ title: "实机 D11A 六子锚点", subtitle: "改动即写回算分负载；缺引用或理由的子项按未测处理，D11A 按已测权重归一并封顶 " + (R.missing_submetric_caps || {}).D11A + "。",
      body: lbody, testId: "art-live" }));

    V.caps = {};
    var cbox = CAPS.map(function (c) {
      var t = UI.toggle({ label: c.label, testId: c.test, onChange: function (v) { mutate(function (p) { setCap(p, c.key, v); }); } });
      V.caps[c.key] = t;
      return el("div", { class: "ctl" }, [t, el("span", { class: "card-sub", style: "margin:0" }, c.hint)]);
    });
    host.appendChild(UI.card({ title: "硬封顶开关", body: cbox, testId: "art-caps" }));
  }
  function buildStage(host) {
    host.appendChild(el("div", { class: "tabpanel-head" }, [el("h2", null, "③ 美术先行闸门"),
      el("p", null, "概念板过闸并经负责人批准才进实机；实机 D11A 六子锚点逐项取证；任一项比概念掉 ≥ " + AG.live_drop_max + " 即生成 P1「实现掉色」草稿。")]));
    V.cCanvas = el("canvas", { width: String(W * 2), height: String(H * 2), "data-test": "art-concept-canvas", "aria-label": "概念板：暗夜回廊提灯者与萤火" });
    V.lCanvas = el("canvas", { width: String(W * 2), height: String(H * 2), "data-test": "art-live-canvas", "aria-label": "实机板：同构图的实机画面" });
    V.fade = UI.slider({ label: "实现掉色", min: 0, max: 100, step: 5, value: Math.round(T.fade * 100), decimals: 0, testId: "art-fade",
      format: function (v) { return Math.round(v) + "%"; }, onInput: function (v) { T.fade = v / 100; saveTab(); drawBoards(); } });
    V.silBtn = el("button", { type: "button", class: "btn", "data-test": "art-silhouette", "aria-pressed": String(T.silhouette) }, "剪影测试：涂黑主角 / 危险物 / 道具");
    V.silBtn.addEventListener("click", function () { T.silhouette = !T.silhouette; saveTab(); renderAll(); });
    V.silRate = el("span", { class: "card-sub", "data-test": "art-silhouette-rate" }, "");
    host.appendChild(el("div", { class: "at-boards" }, [
      UI.card({ className: "at-board", title: "概念板", subtitle: "3 阶定向明暗 + 1px 轮廓 + Bayer 抖动光照。", body: V.cCanvas }),
      UI.card({ className: "at-board", title: "实机板", subtitle: "同一构图；掉色越多，明暗阶数越少、轮廓丢失、饱和度越低。", body: [V.lCanvas, V.fade] })
    ]));
    V.sils = el("div", { class: "at-sils", "data-test": "art-silhouettes" }, [["player", "主角"], ["flame", "危险物"], ["firefly", "道具"]].map(function (e) {
      var c = el("canvas", { width: "72", height: "72", "data-sil": e[0], "aria-label": e[1] + "剪影" });
      return el("figure", null, [c, el("figcaption", null, e[1])]);
    }));
    host.appendChild(UI.card({ title: "剪影测试", subtitle: "三类实体涂黑后并排对比：轮廓彼此一眼可分，才说明剪影可读。", body: [V.sils,
      el("div", { style: "display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-top:8px" }, [V.silBtn, V.silRate])] }));

    V.gate = UI.statusBadge("untested");
    V.gate.setAttribute("data-test", "art-gate-status");
    V.baseline = el("b", { class: "at-big", "data-test": "art-baseline" }, "—");
    V.compare = el("div", { "data-test": "art-compare" });
    V.radar = el("div", { "data-test": "art-radar" });
    V.drafts = el("div", { "data-test": "art-drafts" });
    host.appendChild(el("div", { class: "at-grid" }, [
      UI.card({ title: "闸门与掉色比对", badge: V.gate, body: [el("div", null, ["概念基线 ", V.baseline]), V.compare, V.drafts] }),
      UI.card({ title: "概念 vs 实机（雷达）", body: V.radar })
    ]));

    V.d11a = el("b", { class: "at-big", "data-test": "art-d11a-eff" }, "—");
    V.d11aMeta = el("p", { class: "card-sub" }, "");
    V.insuff = el("span", { class: "badge", "data-status": "warning", "data-test": "art-sample-insufficient", hidden: true }, "样本不足：D11A 封顶 " + (R.missing_submetric_caps || {}).D11A);
    V.veto = el("span", { class: "badge", "data-status": "fail", "data-test": "art-lookalike-veto", hidden: true }, "一票否决：一眼像过半（P0）");
    V.p0 = el("div", { "data-test": "art-p0" });
    host.appendChild(UI.card({ title: "实机 D11A 合成", body: [el("div", null, ["D11A 有效分 ", V.d11a]), V.d11aMeta, el("div", { class: "at-flags" }, [V.insuff, V.veto]), V.p0] }));

    V.thumb = el("canvas", { width: "128", height: "128", "data-test": "art-thumb-128", style: "width:128px;height:128px" });
    V.capsule = el("canvas", { width: "120", height: "45", "data-test": "art-capsule", style: "width:120px;height:45px" });
    host.appendChild(UI.card({ title: "真实尺寸缩略预览", subtitle: "按 1:1 像素显示：128×128 缩略图与 Steam 小胶囊 120×45；看不清就打开「128×128 缩略不可辨」封顶。",
      body: el("div", { class: "at-thumbs" }, [el("figure", null, [V.thumb, el("figcaption", null, "128 × 128")]), el("figure", null, [V.capsule, el("figcaption", null, "120 × 45 小胶囊")])]) }));
    host.appendChild(UI.card({ body: UI.copyBox({ label: "等价 CLI 命令", text: "python -B tools/playtest_eval_cli.py art-gate concept.json art-gate.json --live merged.json", testId: "art-cli" }) }));
  }

  /* ---------- 渲染 ---------- */
  function drawBoards() {
    if (!V) return;
    blit(V.cCanvas, drawBoard("concept", 0, T.silhouette), 2);
    blit(V.lCanvas, drawBoard("live", T.fade, T.silhouette), 2);
    var t = V.thumb.getContext("2d");
    t.imageSmoothingEnabled = true;
    t.clearRect(0, 0, 128, 128);
    t.drawImage(V.lCanvas, 70, 0, 180, 180, 0, 0, 128, 128);
    var c = V.capsule.getContext("2d");
    c.imageSmoothingEnabled = true;
    c.clearRect(0, 0, 120, 45);
    c.drawImage(V.lCanvas, 0, 30, 320, 120, 0, 0, 120, 45);
    c.font = "800 12px \"PingFang SC\",\"Microsoft YaHei\",sans-serif";
    c.lineWidth = 3;
    c.strokeStyle = "#07080f";
    c.fillStyle = "#f5cc6a";
    c.strokeText("萤火回廊", 6, 38);
    c.fillText("萤火回廊", 6, 38);
    drawSils();
    var sr = silhouetteRate();
    V.silRate.textContent = (T.silhouette ? "剪影模式中 · " : "") + "剪影可区分率 " + Math.round(sr.rate * 100) + "%（" + sr.ok + "/" + sr.pairs + " 对，最大重叠 IoU " + fmt(sr.worstIoU) + "）";
    V.silBtn.setAttribute("aria-pressed", String(T.silhouette));
  }
  function fadeBadge() { var b = UI.statusBadge("warning"); b.lastChild.textContent = "掉色"; return b; }
  function dropText(v) {
    if (v === null || v === undefined) return "—";
    return v < -1e-9 ? "+" + fmt(-v) + " 提升" : fmt(v);
  }
  function drawSils() {
    if (!V || !V.sils) return;
    Array.prototype.forEach.call(V.sils.querySelectorAll("canvas"), function (c) {
      var rows = SPR[c.getAttribute("data-sil")], ctx = c.getContext("2d");
      var u = Math.floor(56 / Math.max(rows.length, rows[0].length));
      var ox = Math.floor((72 - rows[0].length * u) / 2), oy = Math.floor((72 - rows.length * u) / 2);
      ctx.clearRect(0, 0, 72, 72);
      ctx.fillStyle = "#0c0e1a";
      rows.forEach(function (r, y) { for (var x = 0; x < r.length; x += 1) if (r[x] !== ".") ctx.fillRect(ox + x * u, oy + y * u, u, u); });
    });
  }
  function liveForDrift(res) {
    var d = res && res.dims ? res.dims.D11A : null;
    return { dims: { D11A: { effective_score: d ? d.effective_score : null, subanchors: d && d.subanchors ? d.subanchors : {} } } };
  }
  function renderScores() {
    var p = LS.get("payload") || {};
    var res = LS.get("result");
    var PA = global.PlaytestArt;
    var dres = res && res.dims ? res.dims.D11A : null;
    var syn = res ? res.d11a : null;
    SUBS.forEach(function (k) {
      var row = V.live[k];
      var e = liveSub(p, k);
      row.slider.setValue(e && typeof e.score === "number" ? e.score : (e && typeof e === "number" ? e : 4));
      row.ref.setChecked(hasRef(e));
      var se = dres && dres.subanchors ? dres.subanchors[k] : null;
      row.eff.textContent = se && se.effective_score !== null && se.effective_score !== undefined ? fmt(se.effective_score) : "未测";
      row.caps.textContent = se && se.cap_reasons && se.cap_reasons.length ? "封顶：" + se.cap_reasons.join("；") : (se && se.deduction_note ? se.deduction_note : "");
    });
    CAPS.forEach(function (c) { V.caps[c.key].setChecked(capOn(p, c.key)); });
    CONCEPT.forEach(function (k) { V.concept[k].setValue(T.concept[k]); });
    V.approved.setChecked(T.approved);
    V.fade.setValue(Math.round(T.fade * 100));

    V.d11a.textContent = dres && dres.effective_score !== null && dres.effective_score !== undefined ? fmt(dres.effective_score) : "未测";
    V.d11aMeta.textContent = syn ? "合成原始分 " + fmt(syn.raw_score) + " · 已测权重 " + syn.measured_weight + "/100" + (syn.cap_reasons.length ? " · " + syn.cap_reasons.join("；") : "") : "当前负载没有 A1–A6 子锚点，拖动任一实机滑杆即生成。";
    if (syn && syn.sample_insufficient) V.insuff.removeAttribute("hidden"); else V.insuff.setAttribute("hidden", "");
    if (syn && syn.lookalike_veto) V.veto.removeAttribute("hidden"); else V.veto.setAttribute("hidden", "");
    V.p0.textContent = "";
    (syn && syn.p0_drafts ? syn.p0_drafts : []).forEach(function (d) {
      V.p0.appendChild(el("article", { class: "at-card", "data-test": "art-p0-card" }, [el("header", null, [el("span", { class: "badge", "data-status": "fail" }, d.type), el("b", null, d.title)]), el("div", null, d.reason)]));
    });

    if (!PA) return;
    var gate = PA.conceptGate(conceptInput(), R);
    UI.setBadge(V.gate, gate.status, gate.passed ? "闸门开" : "闸门关");
    V.gate.setAttribute("data-status", gate.status);
    V.baseline.textContent = fmt(gate.concept_baseline);
    var dr = PA.drift(conceptInput(), liveForDrift(res), R);
    var rows = CONCEPT.map(function (k) {
      var it = dr.items[k];
      return { item: k, concept: fmt(it.concept_score), live: fmt(it.live_score), drop: dropText(it.drop), st: it.fade ? fadeBadge() : UI.statusBadge(it.status) };
    });
    rows.push({ item: "D11A 基线", concept: fmt(dr.concept_baseline), live: fmt(dr.live_d11a), drop: dropText(dr.d11a_drop),
      st: dr.d11a_fade ? fadeBadge() : UI.statusBadge(dr.live_d11a === null ? "untested" : "pass") });
    V.compare.textContent = "";
    V.compare.appendChild(UI.table({ columns: [{ key: "item", label: "项" }, { key: "concept", label: "概念", align: "right" }, { key: "live", label: "实机", align: "right" },
      { key: "drop", label: "掉分 / 提升", align: "right" }, { key: "st", label: "状态" }], rows: rows, testId: "art-compare-table" }));
    V.drafts.textContent = "";
    dr.implementation_fade_p1_drafts.forEach(function (d) {
      V.drafts.appendChild(el("article", { class: "at-card", "data-test": "art-fade-p1", "data-item": d.item }, [
        el("header", null, [el("span", { class: "badge", "data-status": "fail" }, "P1"), el("b", null, "实现掉色 · " + d.item), el("span", null, "掉 " + fmt(d.drop) + " ≥ " + fmt(d.threshold))]),
        el("div", null, d.reason), el("div", { class: "card-sub", style: "margin:4px 0 0" }, "影响维度 D11A · 子指标 " + d.submetrics.join("、") + " · 状态 " + d.status)]));
    });
    if (global.LabCharts) {
      var axes = CONCEPT.map(function (k) { return { key: k, label: k }; });
      var live = {};
      CONCEPT.forEach(function (k) { live[k] = dr.items[k].live_score; });
      var data = { axes: axes, max: 5, series: [{ label: "概念", token: "art", values: T.concept }, { label: "实机", token: "play", values: live, dashed: true }] };
      if (V.radarChart) V.radarChart.update(data); else V.radarChart = global.LabCharts.radar(V.radar, data, { label: "概念与实机子锚点雷达" });
    }
  }
  function renderAll() {
    if (!V) return;
    renderScores();
    drawBoards();
  }

  /* ---------- 预设 ---------- */
  function preset(label, tab, live, caps) {
    return {
      label: label,
      apply: function () {
        T = Object.assign(defaults(), tab || {});
        saveTab();
        mutate(function (p, d) {
          SUBS.forEach(function (k) {
            d.subanchors[k] = { score: live[k], evidence: "E3", reference: "shots/live-" + k.toLowerCase() + ".png", reason: "实机截图逐项取证" };
          });
          d.evidence = "E3";
          delete p.art_metrics;
          (caps || []).forEach(function (c) { setCap(p, c, true); });
        });
        renderAll();
      }
    };
  }
  var FLAT4 = { A1: 4, A2: 4, A3: 4, A4: 4, A5: 4, A6: 4 };
  var PRESETS = {
    "concept-pass-live-drift": preset("概念过闸 · 实机掉色", { fade: 0.65, concept: { A1: 4.5, A2: 4.5, A3: 4.5, A6: 4.5 } }, { A1: 3.5, A2: 4, A3: 3.5, A4: 3.5, A5: 4, A6: 3.5 }),
    "lookalike-veto": preset("一眼像否决", { fade: 0.2 }, FLAT4, ["lookalike"]),
    "thumb-128-fail": preset("128 缩略不可辨", { fade: 0.4 }, FLAT4, ["thumb"])
  };

  global.PlaytestTabs.register("art", {
    presets: PRESETS,
    mount: function (ctx) {
      injectStyle();
      restoreTab();
      V = {};
      buildControls(ctx.controls);
      buildStage(ctx.stage);
      renderAll();
    },
    unmount: function () {
      if (V && V.radarChart) V.radarChart.destroy();
      V = null;
    },
    onState: function (state, changed) {
      if (!V) return;
      if (changed.indexOf("payload") >= 0 || changed.indexOf("result") >= 0) renderAll();
    }
  });
  global.PlaytestArtTab = { drawBoard: drawBoard, silhouetteRate: silhouetteRate };
})(typeof window !== "undefined" ? window : globalThis);
