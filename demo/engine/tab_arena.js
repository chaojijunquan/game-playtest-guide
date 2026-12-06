/* tab_arena.js — 页签 ① 全景试玩沙盘：原创像素游戏「萤火回廊」实时舞台、6 画像真实输入驱动、
 * L0 / L1 / L2 跑批、Wilson 95% 胜率带与序贯停指示、发现草稿（重放 2 次定置信）、导入算分台。
 * 铁律：画像只经输入队列派发真实 DOM 事件；作弊驱动整批作废；正常负载报错只记 metrics.errors，不写 console。
 * 零依赖 / file:// 可用：普通 <script src> 加载，通过 PlaytestTabs.register('arena', …) 挂载。
 */
(function (global) {
  "use strict";

  if (!global.PlaytestTabs || !global.LabUI || !global.LabState) return;
  var UI = global.LabUI;
  var LS = global.LabState;
  var doc = global.document;
  var R = global.PLAYTEST_RULES || {};

  var INJECTORS = [
    { key: "swallowInput", label: "吞键" }, { key: "shortTelegraph", label: "预警过短" },
    { key: "errorUnderLoad", label: "正常负载报错" }, { key: "skipSettlement", label: "结算页被跳过" },
    { key: "frameSpike", label: "帧时间尖峰" }
  ];
  var DEFAULT_PERSONAS = ["medium", "newbie", "serious", "touch-medium"];
  var CHEAT_TEXT = "取证无效：违反真实输入铁律（摆位 / 无敌 / 快进 / 直调玩法接口），本批指标不可导入算分台";
  /* 子指标锚点与 configs/anchors-default.yaml、tools/playtest_eval/scorer.py 同口径 */
  var ANCHOR = {
    firstSuccess: { 5: 10, 4: 15, 3: 30, 2: 60 }, noviceSurvival: { 5: 90, 4: 75, 3: 60, 2: 30 },
    latencyP95: { 5: 1, 4: 2, 3: 3, 2: 5 }, unfairRatio: { 5: 0, 4: 0.05, 3: 0.15, 2: 0.3 },
    maxCauseShare: { 5: 0.35, 4: 0.45, 3: 0.6, 2: 0.75 }, frameP95: { 5: 16.7, 4: 20, 3: 28, 2: 40 }
  };
  var FRAME_BUDGET = 1000 / 60;
  var SIGNALS = [
    { kind: "swallow", type: "P1", dims: ["D2"], title: "按键被吞：按下事件进了输入队列却没有任何反馈",
      test: function (m) { return m.swallowedInputs > 0; },
      fact: function (m) { return "吞键 " + m.swallowedInputs + " 次，收到输入 " + m.inputsReceived + " 个"; } },
    { kind: "unfair", type: "P1", dims: ["D4"], title: "预警过短：落焰 / 光束提前量小于反应 + 规避耗时",
      test: function (m) { return m.unfairDeaths > 0; },
      fact: function (m) { return "不公平死亡 " + m.unfairDeaths + " / " + m.deaths.length; } },
    { kind: "errors", type: "B", blocking: true, dims: ["D12"], title: "正常负载报错：同屏实体增多后持续抛错",
      test: function (m) { return m.errors > 0; },
      fact: function (m) { return "正常负载报错 " + m.errors + " 次：" + (m.errorMessages[0] || ""); } },
    { kind: "settlement", type: "P1", dims: ["D1"], title: "结算页被跳过：本局结果没有展示给玩家",
      test: function (m) { return m.result !== null && !m.settlementShown; },
      fact: function (m) { return "本局结果「" + m.result + "」未进入结算页"; } },
    { kind: "spike", type: "P1", dims: ["D12"], title: "帧时间尖峰：模拟帧时间 P95 超过 16.7ms，输入积压",
      test: function (m) { return m.frameTimeP95 !== null && m.frameTimeP95 > FRAME_BUDGET; },
      fact: function (m) { return "模拟帧时间 P95 " + m.frameTimeP95 + "ms，输入→反馈 P95 " + m.inputLatencyP95 + " 帧"; } }
  ];
  var RUN_SIGNAL = {
    swallow: function (r) { return r.swallowedInputs > 0; },
    unfair: function (r) { return r.unfairDeaths > 0; },
    errors: function (r) { return r.errors > 0; },
    settlement: function (r) { return r.result !== "unfinished" && !r.settlementShown; },
    spike: function (r) { return r.frameTimeP95 !== null && r.frameTimeP95 > FRAME_BUDGET; }
  };

  function clone(v) { return JSON.parse(JSON.stringify(v)); }
  function el(tag, attrs, kids) { return UI.el(tag, attrs, kids); }
  function fmt(v, d) { return UI.fmt(v, d === undefined ? 1 : d); }
  function badge(status, text) { var b = UI.statusBadge(status); b.lastChild.textContent = text; return b; }
  function pad(n, w) { var s = String(n); while (s.length < w) s = "0" + s; return s; }
  function FC() { return global.FireflyCorridor; }
  function PS() { return global.Personas; }
  function personaMeta(id) { return (PS() && PS().byId(id)) || { id: id, label: id }; }
  function personaIndex(id) {
    var list = PS() ? PS().list : [];
    for (var i = 0; i < list.length; i += 1) if (list[i].id === id) return i;
    return 0;
  }
  function median(a) {
    var s = a.filter(function (v) { return v !== null && v !== undefined && isFinite(v); }).sort(function (x, y) { return x - y; });
    if (!s.length) return null;
    var m = Math.floor(s.length / 2);
    return s.length % 2 ? s[m] : (s[m - 1] + s[m]) / 2;
  }
  function p95(a) {
    if (!a.length) return null;
    var s = a.slice().sort(function (x, y) { return x - y; });
    return s[Math.min(s.length - 1, Math.ceil(0.95 * s.length) - 1)];
  }
  function bandLower(v, t) { var ks = [5, 4, 3, 2]; for (var i = 0; i < 4; i += 1) if (v <= t[ks[i]] + 1e-9) return ks[i]; return 1; }
  function bandHigher(v, t) { var ks = [5, 4, 3, 2]; for (var i = 0; i < 4; i += 1) if (v >= t[ks[i]] - 1e-9) return ks[i]; return 1; }
  function roundHalf(v) { return Math.floor(v * 2 + 0.5 + 1e-9) / 2; }
  function unfairMax() {
    var wb = R.genres && R.genres.action && R.genres.action.win_band;
    return wb && isFinite(wb.unfair_death_max) ? Number(wb.unfair_death_max) : 0.05;
  }

  /* ---------- 配置与运行态 ---------- */
  function defaultCfg() {
    return { tier: "L0", personas: DEFAULT_PERSONAS.slice(), drive: "persona", view: "single", injectors: {}, cheat: false, playing: true };
  }
  var cfg = defaultCfg();
  var A = { live: [], frame: 0, findings: [], seen: {}, batch: null, batchKey: "", imported: null, lastPanel: -99 };
  var V = null;

  function batchKey() {
    return JSON.stringify({ tier: cfg.tier, personas: cfg.personas, seed: LS.get("seed"), injectors: cfg.injectors, cheat: cfg.cheat });
  }
  function summary() {
    return {
      tier: cfg.tier, personas: cfg.personas.slice(), drive: cfg.drive, view: cfg.view, injectors: clone(cfg.injectors),
      cheat: cfg.cheat, playing: cfg.playing,
      findings: A.findings.map(function (f) { return { id: f.id, type: f.type, confidence: f.confidence, replay: f.replay, signal: f.signal }; }),
      batch: A.batch ? { tier: A.batch.tier, runs: A.batch.runs.length, evidence: A.batch.evidenceLevel, invalid: A.batch.invalid } : null,
      imported: A.imported
    };
  }
  function save() { LS.set("tabs.arena", summary()); }
  function restore() {
    var s = LS.get("tabs.arena");
    if (!s || typeof s !== "object") return;
    ["tier", "drive", "view", "cheat", "playing"].forEach(function (k) { if (s[k] !== undefined) cfg[k] = s[k]; });
    if (Array.isArray(s.personas) && s.personas.length) cfg.personas = s.personas.slice();
    if (s.injectors && typeof s.injectors === "object") cfg.injectors = clone(s.injectors);
  }
  function resetEvidence() { A.findings = []; A.seen = {}; A.batch = null; A.batchKey = ""; A.imported = null; }

  /* ---------- 实时舞台 ---------- */
  function teardownLive() {
    A.live.forEach(function (st) { st.game.input.detach(); });
    A.live = [];
    if (FC()) FC().setActive(null);
  }
  function buildLive() {
    teardownLive();
    if (!FC() || !PS()) return;
    var seed = LS.get("seed") >>> 0;
    var ids = cfg.personas.length ? cfg.personas : ["medium"];
    var list = cfg.view === "multi" ? ids.slice(0, 4) : [ids[0]];
    list.forEach(function (pid, i) {
      var s = cfg.view === "multi" ? (seed + personaIndex(pid) * 1000 + 1) >>> 0 : seed;
      A.live.push({ persona: pid, seed: s, game: FC().create({ seed: s, injectors: cfg.injectors, activate: i === 0 }),
        canvas: null, ctx: null, scale: 0, driver: null, round: 1, ended: false, cheatInit: false });
    });
    A.frame = 0;
    A.lastPanel = -99;
  }
  function wireLive() {
    A.live.forEach(function (st) {
      if (!st.canvas) return;
      st.game.input.attach(st.canvas);
      st.driver = !cfg.cheat && cfg.drive === "persona" ? PS().createDriver({ persona: st.persona, game: st.game, target: st.canvas, seed: st.seed }) : null;
    });
  }
  function cheatTick(st) {
    if (!st.cheatInit) { st.game.debug.setInvincible(true); st.cheatInit = true; }
    if (A.frame % 20 === 10) {
      var s = JSON.parse(st.game.renderGameToText());
      var fly = (s.entities || []).filter(function (e) { return e.type === "firefly"; })[0];
      if (fly) st.game.debug.teleport(fly.x, fly.y);
    }
  }
  function advance(n) {
    for (var k = 0; k < n; k += 1) {
      for (var i = 0; i < A.live.length; i += 1) {
        var st = A.live[i];
        if (cfg.cheat) cheatTick(st); else if (st.driver) st.driver.tick();
        st.game.step();
        var over = st.game.snapshot().gameOver;
        if (over && !st.ended) { st.ended = true; inspect(st); }
        else if (!over && st.ended) { st.ended = false; st.round += 1; }
      }
      A.frame += 1;
      if (A.frame % 60 === 0) A.live.forEach(inspect);
    }
  }

  /* ---------- 发现草稿：检测 → 2 次重放定置信 ---------- */
  function replayHit(sig, persona, seed, frames) {
    var g = FC().create({ seed: seed, injectors: cfg.injectors, activate: false });
    var d = PS().createDriver({ persona: persona, game: g, seed: seed });
    for (var f = 0; f < frames; f += 1) {
      d.tick();
      g.step();
      if ((f % 30 === 29 || g.snapshot().gameOver) && sig.test(g.metrics())) return true;
    }
    return false;
  }
  function confidenceOf(k, n) {
    if (k >= 2) return "confirmed";
    return k === 1 ? "suspected" : "not-reproduced";
  }
  function addFinding(sig, data) {
    A.seen[sig.kind] = true;
    var conf = confidenceOf(data.hits, data.n);
    var id = "F" + pad(A.findings.length + 1, 3);
    A.findings.push({
      id: id, type: sig.type, signal: sig.kind, title: sig.title, fact: data.fact, dims: sig.dims.slice(),
      blocking: !!sig.blocking, status: conf === "not-reproduced" ? "not-reproduced" : "active", confidence: conf,
      replay: data.hits + "/" + data.n, location: data.runId + " · " + fmt(data.sec, 1) + "s",
      evidence: data.runId + " @" + fmt(data.sec, 1) + "s · " + id.toLowerCase() + "-" + data.runId + ".png", source: data.source
    });
  }
  function inspect(st) {
    if (cfg.cheat || !st.game) return;
    var m = st.game.metrics();
    SIGNALS.forEach(function (sig) {
      if (A.seen[sig.kind] || !sig.test(m)) return;
      var persona = cfg.drive === "persona" ? st.persona : "medium";
      var frames = Math.min(1800, Math.max(600, A.frame));
      var hits = (replayHit(sig, persona, st.seed, frames) ? 1 : 0) + (replayHit(sig, persona, (st.seed + 1) >>> 0, frames) ? 1 : 0);
      addFinding(sig, { hits: hits, n: 2, fact: sig.fact(m), runId: st.persona + "-l-" + pad(st.round, 2), sec: m.survivalSec, source: "live" });
      save();
    });
  }
  function batchFindings(batch) {
    SIGNALS.forEach(function (sig) {
      if (A.seen[sig.kind]) return;
      var hitRuns = batch.runs.filter(RUN_SIGNAL[sig.kind]);
      if (!hitRuns.length) return;
      var r0 = hitRuns[0];
      var fact = sig.kind === "errors" ? "正常负载报错 " + r0.errors + " 次：" + (r0.errorMessages[0] || "") :
        (sig.kind === "swallow" ? "吞键 " + r0.swallowedInputs + " 次" : (sig.kind === "unfair" ? "不公平死亡 " + r0.unfairDeaths + " / " + r0.deaths.length :
          (sig.kind === "spike" ? "模拟帧时间 P95 " + r0.frameTimeP95 + "ms" : "结算页未展示")));
      addFinding(sig, { hits: hitRuns.length, n: batch.runs.length, fact: fact + "（批次 " + hitRuns.length + "/" + batch.runs.length + " 局复现）",
        runId: r0.id, sec: r0.survivalSec, source: "batch" });
    });
  }

  /* ---------- 跑批与导入算分台 ---------- */
  function runBatch() {
    if (!PS()) return null;
    var ids = cfg.personas.length ? cfg.personas : ["medium"];
    A.batch = PS().runBatch({ tier: cfg.tier, personas: ids, seed: LS.get("seed"), injectors: cfg.injectors, cheatDriver: cfg.cheat });
    A.batchKey = batchKey();
    if (!A.batch.invalid) batchFindings(A.batch);
    save();
    return A.batch;
  }
  function importDims(batch) {
    var runs = batch.runs;
    var lat = [], deaths = 0, unfair = 0, causes = {}, errors = 0, ftMax = null;
    runs.forEach(function (r) {
      lat = lat.concat(r.latencyFrames || []);
      deaths += r.deaths.length;
      unfair += r.unfairDeaths;
      errors += r.errors;
      r.deaths.forEach(function (d) { causes[d.cause] = (causes[d.cause] || 0) + 1; });
      if (r.frameTimeP95 !== null && (ftMax === null || r.frameTimeP95 > ftMax)) ftMax = r.frameTimeP95;
    });
    var ev = batch.evidenceLevel;
    var fs50 = median(runs.map(function (r) { return r.firstAchievementSec; }));
    var novice = runs.filter(function (r) { return r.persona === "newbie"; });
    var ns50 = median(novice.map(function (r) { return r.survivalSec; }));
    var d1 = [], d1Notes = [];
    if (fs50 !== null) { d1.push(bandLower(fs50, ANCHOR.firstSuccess)); d1Notes.push("首个成果 P50 " + fmt(fs50) + "s"); }
    if (ns50 !== null) { d1.push(bandHigher(ns50, ANCHOR.noviceSurvival)); d1Notes.push("新手存活 P50 " + fmt(ns50) + "s"); }
    var lat95 = p95(lat);
    var udr = deaths ? unfair / deaths : 0;
    var maxShare = null;
    Object.keys(causes).forEach(function (c) { var s = causes[c] / deaths; if (maxShare === null || s > maxShare) maxShare = s; });
    var d12 = [];
    if (ftMax !== null) d12.push(bandLower(ftMax, ANCHOR.frameP95));
    d12.push(errors === 0 ? 5 : 1.5);
    var src = "全景沙盘批次 " + batch.tier + " · " + runs.length + " 局 · 种子 " + batch.seed;
    function mk(score, missing, note) {
      return score === null ? { score: null, evidence: "E0", reason: src + "：缺指标" } :
        { score: score, evidence: ev, missing_submetric: !!missing, reason: src + "：" + note, source: "arena" };
    }
    return {
      errors: errors,
      dims: {
        D1: mk(d1.length ? roundHalf(d1.reduce(function (a, b) { return a + b; }, 0) / d1.length) : null, d1.length < 2, d1Notes.join("；") || "缺首个成果与新手存活"),
        D2: mk(lat95 === null ? null : bandLower(lat95, ANCHOR.latencyP95), false, "输入→首帧反馈 P95 " + lat95 + " 帧"),
        D4: mk(bandLower(udr, ANCHOR.unfairRatio), false, "不公平死亡占比 " + fmt(udr * 100, 1) + "%"),
        D5: mk(maxShare === null ? null : bandLower(maxShare, ANCHOR.maxCauseShare), false, "最大单项死因占比 " + (maxShare === null ? "—" : fmt(maxShare * 100, 1) + "%")),
        D12: mk(roundHalf(d12.reduce(function (a, b) { return a + b; }, 0) / d12.length), true, "帧时间 P95 最大 " + fmt(ftMax) + "ms；正常负载报错 " + errors + "；缺平台硬检查")
      }
    };
  }
  function importToScore() {
    if (cfg.cheat) return false;
    if (!A.batch || A.batchKey !== batchKey()) runBatch();
    if (!A.batch || A.batch.invalid) return false;
    var out = importDims(A.batch);
    var p = clone(LS.get("payload") || {});
    p.dims = p.dims || {};
    Object.keys(out.dims).forEach(function (d) {
      var prev = p.dims[d] && typeof p.dims[d] === "object" ? p.dims[d] : {};
      p.dims[d] = Object.assign({}, prev, out.dims[d]);
      if (out.dims[d].score === null) delete p.dims[d].missing_submetric;
    });
    p.genre = "action";
    p.errors_under_normal_load = out.errors;
    A.imported = { tier: A.batch.tier, evidence: A.batch.evidenceLevel, runs: A.batch.runs.length,
      dims: Object.keys(out.dims).reduce(function (o, d) { o[d] = out.dims[d].score; return o; }, {}) };
    LS.set({ payload: p });
    save();
    return true;
  }

  /* ---------- 样式 ---------- */
  function injectStyle() {
    if (doc.getElementById("tab-arena-style")) return;
    var css = [
      ".ar-toolbar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-bottom:12px}.ar-toolbar .ctl{margin:0}",
      ".ar-stage{display:flex;justify-content:center;min-width:0}.ar-stage canvas{display:block;max-width:100%;height:auto;image-rendering:pixelated;border:2px solid var(--line);border-radius:6px;background:#07080f}",
      ".ar-stage canvas:focus-visible{outline:2px solid var(--focus);outline-offset:2px}",
      ".ar-multi{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;width:100%}.ar-multi figure{margin:0;min-width:0}",
      ".ar-multi figcaption{font-size:12px;color:var(--muted);margin-bottom:2px}",
      ".ar-hint{font-size:12px;color:var(--muted);margin:8px 0 0}",
      ".banner.ar-invalid{background:var(--fail);color:var(--fail-ink);border:2px solid var(--fail);border-style:solid}",
      ".ar-chips{display:flex;flex-wrap:wrap;gap:6px}.ar-chips .btn{font-size:12px;padding:2px 8px;min-height:28px}",
      ".ar-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:16px}",
      ".ar-pre{margin:0;max-height:260px;overflow:auto;font:12px/1.5 var(--font-mono);background:var(--panel2);border:2px solid var(--line);border-radius:6px;padding:8px;white-space:pre-wrap;word-break:break-all}",
      ".ar-finding{border:2px solid var(--line);border-radius:10px;padding:10px 12px;margin-bottom:8px;font-size:13px;background:var(--panel2)}",
      ".ar-finding header{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-bottom:4px}.ar-finding b{font-family:var(--font-mono)}",
      ".ar-finding dl{display:grid;grid-template-columns:auto 1fr;gap:2px 8px;margin:4px 0 0}.ar-finding dt{color:var(--muted)}.ar-finding dd{margin:0;word-break:break-word}",
      ".ar-seq{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0}.ar-empty{font-size:13px;color:var(--muted)}",
      ".ar-err{font-weight:800}section[data-tab=arena] .tbl th,section[data-tab=arena] .tbl td{padding:6px 7px}"
    ].join("\n");
    doc.head.appendChild(el("style", { id: "tab-arena-style" }, css));
  }

  /* ---------- DOM ---------- */
  function chipToggle(id, label, on, onClick) {
    var b = el("button", { type: "button", class: "btn", "aria-pressed": String(!!on), "data-test": id }, label);
    b.addEventListener("click", onClick);
    return b;
  }
  function buildControls(host) {
    V.tier = UI.seg({ label: "评测档（L0 2–3 局 / L1 6–10 局序贯停 / L2 ≥10 局）", options: ["L0", "L1", "L2"], value: cfg.tier, testId: "arena-tier",
      onChange: function (v) { cfg.tier = v; save(); renderPanels(true); } });
    V.personaBox = el("div", { class: "ar-chips", "data-test": "arena-personas" });
    V.seed = el("input", { type: "number", min: "0", max: "4294967295", step: "1", value: String(LS.get("seed")), id: "arena-seed", "data-test": "arena-seed" });
    V.seed.addEventListener("change", function () { global.__PLAYTEST_LAB__.setSeed(V.seed.value); });
    V.injBox = el("div", { class: "ar-chips", "data-test": "arena-injectors" });
    V.cheat = UI.toggle({ label: "作弊驱动（禁）", testId: "arena-cheat", checked: cfg.cheat,
      onChange: function (v) { cfg.cheat = v; resetEvidence(); rebuild(); } });
    V.runBtn = el("button", { type: "button", class: "btn", "data-test": "arena-run-batch" }, [UI.icon("replay"), "运行批次"]);
    V.runBtn.addEventListener("click", function () { runBatch(); renderPanels(true); });
    V.importBtn = el("button", { type: "button", class: "btn", "data-test": "arena-import" }, [UI.icon("flag"), "导入算分台"]);
    V.importBtn.addEventListener("click", function () { importToScore(); renderPanels(true); });
    V.importStatus = el("p", { class: "card-sub", "data-test": "arena-import-status" }, "");
    host.appendChild(UI.card({ title: "评测配置", testId: "arena-config", body: [
      V.tier,
      el("div", { class: "ctl" }, [el("span", { class: "ctl-label" }, "画像（多选，舞台取前 1 / 4 个）"), V.personaBox]),
      el("div", { class: "ctl" }, [el("label", { for: "arena-seed" }, "种子（与全局种子同步）"), V.seed]),
      el("div", { class: "ctl" }, [el("span", { class: "ctl-label" }, "缺陷注入"), V.injBox]),
      V.cheat,
      el("div", { class: "card-actions" }, [V.runBtn, V.importBtn]),
      V.importStatus
    ] }));
  }
  function buildStage(host) {
    host.appendChild(el("div", { class: "tabpanel-head" }, [el("h2", null, "① 全景试玩沙盘"),
      el("p", null, "原创像素游戏「萤火回廊」：画像只读状态探针、只经输入队列派发真实键盘 / 触屏事件；实测指标可一键导入算分台。")]));
    V.invalid = el("div", { class: "banner ar-invalid", "data-test": "arena-invalid", role: "alert", hidden: true }, [UI.icon("warn"), CHEAT_TEXT]);
    host.appendChild(V.invalid);
    V.play = el("button", { type: "button", class: "btn", "data-test": "arena-play" }, "");
    V.play.addEventListener("click", function () { cfg.playing = !cfg.playing; save(); renderPanels(true); });
    var stepBtn = el("button", { type: "button", class: "btn", "data-test": "arena-step" }, "单步 +1 帧");
    stepBtn.addEventListener("click", function () { advance(1); draw(); renderPanels(true); });
    var resetBtn = el("button", { type: "button", class: "btn", "data-test": "arena-reset" }, [UI.icon("replay"), "重开"]);
    resetBtn.addEventListener("click", function () { rebuild(); });
    V.view = UI.seg({ options: [{ value: "single", label: "单人舞台" }, { value: "multi", label: "多画像 4 联" }], value: cfg.view, testId: "arena-view",
      onChange: function (v) { cfg.view = v; rebuild(); } });
    V.drive = UI.seg({ options: [{ value: "persona", label: "画像驱动" }, { value: "manual", label: "键盘手玩" }], value: cfg.drive, testId: "arena-drive",
      onChange: function (v) { cfg.drive = v; rebuild(); } });
    V.stage = el("div", { class: "ar-stage", "data-test": "arena-stage" });
    V.hint = el("p", { class: "ar-hint" }, "");
    host.appendChild(UI.card({ title: "舞台", body: [el("div", { class: "ar-toolbar" }, [V.play, stepBtn, resetBtn, V.view, V.drive]), V.stage, V.hint] }));
    V.live = el("div", { "data-test": "arena-live" });
    host.appendChild(UI.card({ title: "实时输出", subtitle: "每个舞台当前局的实测值：首次成果与存活单位为秒，反馈 P95 指输入到首帧反馈的帧数，帧 P95 为模拟帧时间毫秒，不公平为不公平死亡占比。报错只记进指标并在这里高亮，不写浏览器控制台。", body: V.live }));
    V.wilson = el("div", { "data-test": "arena-wilson" });
    V.seq = el("div", { class: "ar-seq", "data-test": "arena-seq" });
    V.batchInfo = el("p", { class: "card-sub", "data-test": "arena-batch-info" }, "");
    V.batchTable = el("div", { "data-test": "arena-batch" });
    host.appendChild(UI.card({ title: "批次结果 · Wilson 95% 胜率带", subtitle: "区间整体落在目标带内或带外即可停；跨带须继续加局。", body: [V.batchInfo, V.wilson, V.seq, V.batchTable] }));
    V.findings = el("div", { "data-test": "arena-findings" });
    host.appendChild(UI.card({ title: "发现草稿", subtitle: "检测到信号后用同一画像重放 2 次：2/2 confirmed，1/2 suspected，0/2 not-reproduced 并搁置。", body: V.findings }));
    V.actions = el("pre", { class: "ar-pre", "data-test": "arena-actions" }, "");
    V.probe = el("pre", { class: "ar-pre", "data-test": "arena-probe", "aria-label": "render_game_to_text 只读视图" }, "");
    host.appendChild(el("div", { class: "ar-grid" }, [
      UI.card({ title: "动作序列（iterate-client 格式）", body: V.actions }),
      UI.card({ title: "render_game_to_text() 只读视图", body: V.probe })
    ]));
    host.appendChild(UI.card({ body: UI.copyBox({ label: "等价 CLI 命令", text: "python -B tools/playtest_eval_cli.py metrics runs.jsonl out/ --config configs/genre-action.yaml --svg", testId: "arena-cli" }) }));
  }

  function renderChips() {
    V.personaBox.textContent = "";
    (PS() ? PS().list : []).forEach(function (p) {
      V.personaBox.appendChild(chipToggle("arena-persona-" + p.id, p.label, cfg.personas.indexOf(p.id) >= 0, function () {
        var i = cfg.personas.indexOf(p.id);
        if (i >= 0) { if (cfg.personas.length > 1) cfg.personas.splice(i, 1); } else cfg.personas.push(p.id);
        rebuild();
      }));
    });
    V.injBox.textContent = "";
    INJECTORS.forEach(function (inj) {
      V.injBox.appendChild(chipToggle("arena-inj-" + inj.key, inj.label, !!cfg.injectors[inj.key], function () {
        if (cfg.injectors[inj.key]) delete cfg.injectors[inj.key]; else cfg.injectors[inj.key] = true;
        resetEvidence();
        rebuild();
      }));
    });
  }

  function stageWidth() { return V && V.stage ? V.stage.clientWidth || 640 : 640; }
  function renderStageDom() {
    V.stage.textContent = "";
    var multi = cfg.view === "multi";
    var wrap = multi ? el("div", { class: "ar-multi" }) : V.stage;
    var w = stageWidth();
    A.live.forEach(function (st) {
      var c = el("canvas", { tabindex: "0", "data-test": "arena-canvas", "aria-label": "萤火回廊舞台 · " + personaMeta(st.persona).label });
      if (multi) {
        c.width = 160; c.height = 90;
        var k = Math.max(1, Math.floor((w / 2 - 8) / 160));
        c.style.width = 160 * k + "px";
        st.scale = 0.5;
        wrap.appendChild(el("figure", null, [el("figcaption", null, personaMeta(st.persona).label + " · 种子 " + st.seed), c]));
      } else {
        st.scale = Math.max(1, Math.min(4, Math.floor(w / 320)));
        c.width = 320 * st.scale; c.height = 180 * st.scale;
        c.style.width = c.width + "px";
        wrap.appendChild(c);
      }
      st.canvas = c;
      st.ctx = c.getContext("2d");
    });
    if (multi) V.stage.appendChild(wrap);
    wireLive();
    V.hint.textContent = cfg.cheat ? "作弊驱动：无敌 + 摆位直调玩法接口，本局仅作反例演示。" :
      (cfg.drive === "manual" ? "点击画布后用方向键 / WASD 移动、空格冲刺、回车开始；数字键 1–8 仍切页签。" :
        "画像按自身反应延迟读取探针，向画布派发真实键盘 / 触屏事件；点「键盘手玩」可自己上手。");
  }
  function rebuild() {
    buildLive();
    if (V) { renderChips(); renderStageDom(); draw(); }
    save();
    renderPanels(true);
  }
  function draw() {
    A.live.forEach(function (st) { if (st.ctx) st.game.render(st.ctx, st.scale); });
  }

  /* ---------- 面板 ---------- */
  function metricRow(label, m, extra) {
    var errCell = m.errors > 0 ? badge("fail", "报错 " + m.errors + " 次") : "0";
    if (m.errors > 0) errCell.setAttribute("data-test", "arena-live-errors");
    return Object.assign({
      who: label, first: m.firstAchievementSec === null ? "—" : fmt(m.firstAchievementSec), surv: fmt(m.survivalSec),
      lat: m.inputLatencyP95 === null ? "—" : String(m.inputLatencyP95), swallow: String(m.swallowedInputs),
      unfair: m.deaths.length ? fmt(m.unfairDeathRatio * 100, 0) + "%" : "0%", ft: m.frameTimeP95 === null ? "—" : fmt(m.frameTimeP95),
      err: errCell
    }, extra || {});
  }
  var LIVE_COLS = [
    { key: "who", label: "画像 / 局" }, { key: "first", label: "首次成果", align: "right" }, { key: "surv", label: "存活", align: "right" },
    { key: "lat", label: "反馈 P95", align: "right" }, { key: "swallow", label: "吞键", align: "right" },
    { key: "unfair", label: "不公平", align: "right" }, { key: "ft", label: "帧 P95", align: "right" }, { key: "err", label: "报错" }
  ];
  function renderLive() {
    V.live.textContent = "";
    if (!A.live.length) { V.live.appendChild(el("p", { class: "ar-empty" }, "游戏引擎未加载。")); return; }
    var rows = A.live.map(function (st) {
      var m = st.game.metrics();
      return metricRow(personaMeta(st.persona).label + " · 第 " + st.round + " 局" + (m.result ? "（" + m.result + "）" : ""), m);
    });
    V.live.appendChild(UI.table({ columns: LIVE_COLS, rows: rows, testId: "arena-live-table" }));
  }
  function renderBatch() {
    var b = A.batch;
    var C = global.LabCharts;
    V.seq.textContent = "";
    V.batchTable.textContent = "";
    var band = b ? b.band : (function () { var wb = R.genres && R.genres.action && R.genres.action.win_band; return wb ? [wb.mid_first_clear_min, wb.mid_first_clear_max] : [0.05, 0.25]; })();
    var rows = [];
    if (!b) {
      V.batchInfo.textContent = "尚未跑批：选好评测档与画像后点「运行批次」，或直接「导入算分台」（会先按当前配置跑一批）。";
      rows = cfg.personas.map(function (id) { return { label: personaMeta(id).label, k: 0, n: 0 }; });
    } else if (b.invalid) {
      V.batchInfo.textContent = CHEAT_TEXT + "（" + b.runs.length + " 局全部作废，不出统计）";
    } else {
      var stale = A.batchKey !== batchKey();
      V.batchInfo.textContent = b.tierLabel + " · " + b.runs.length + " 局 · 证据档 " + b.evidenceLevel + " · 种子 " + b.seed + (stale ? " · 配置已改，结果已过期" : "");
      Object.keys(b.perPersona).forEach(function (id) {
        var s = b.perPersona[id];
        rows.push({ label: s.label, k: s.wins, n: s.n });
        var light = badge(s.sequential.canStop ? "pass" : "warning", s.label + (s.sequential.canStop ? " · 可停" : " · 继续"));
        light.setAttribute("title", s.sequential.reason);
        light.setAttribute("data-test", "arena-seq-" + id);
        V.seq.appendChild(light);
      });
      V.batchTable.appendChild(UI.table({ columns: [{ key: "who", label: "画像" }, { key: "wins", label: "胜 / 局", align: "right" }].concat(LIVE_COLS.slice(1)),
        rows: Object.keys(b.perPersona).map(function (id) {
          var s = b.perPersona[id];
          var errCell = s.errors > 0 ? badge("fail", "报错 " + s.errors + " 次") : "0";
          return { who: s.label, wins: s.wins + " / " + s.n, first: fmt(s.firstAchievementMedian), surv: fmt(s.survivalMedian),
            lat: s.latencyP95 === null ? "—" : String(s.latencyP95), swallow: String(s.swallowedInputs),
            unfair: fmt(s.unfairDeathRatio * 100, 0) + "%", ft: fmt(s.frameTimeP95), err: errCell };
        }) }));
    }
    if (C) {
      var data = { rows: rows, band: band, bandLabel: "目标带" };
      if (V.wilsonChart) V.wilsonChart.update(data); else V.wilsonChart = C.wilsonBand(V.wilson, data, { label: "Wilson 95% 胜率区间" });
    }
  }
  function confLabel(c) { return { confirmed: "confirmed 已确认", suspected: "suspected 疑似", "not-reproduced": "not-reproduced 未复现" }[c] || c; }
  function renderFindings() {
    V.findings.textContent = "";
    if (cfg.cheat) { V.findings.appendChild(el("p", { class: "ar-empty" }, "作弊驱动下不登记发现：取证无效。")); return; }
    if (!A.findings.length) { V.findings.appendChild(el("p", { class: "ar-empty" }, "暂无发现草稿。开启缺陷注入并运行舞台或批次后自动登记。")); return; }
    A.findings.forEach(function (f) {
      var st = f.confidence === "confirmed" ? "fail" : (f.confidence === "suspected" ? "warning" : "untested");
      V.findings.appendChild(el("article", { class: "ar-finding", "data-test": "arena-finding", "data-type": f.type, "data-confidence": f.confidence, "data-signal": f.signal }, [
        el("header", null, [el("b", null, f.id), el("span", { class: "badge", "data-status": f.type === "P2" ? "warning" : "fail" }, f.type + (f.blocking ? " · 阻断" : "")),
          badge(st, confLabel(f.confidence)), el("span", null, "重放 " + f.replay)]),
        el("div", null, f.title),
        el("dl", null, [el("dt", null, "状态"), el("dd", null, f.status), el("dt", null, "事实"), el("dd", null, f.fact),
          el("dt", null, "位置"), el("dd", null, f.location), el("dt", null, "证据"), el("dd", null, f.evidence),
          el("dt", null, "影响维度"), el("dd", null, f.dims.join("、")), el("dt", null, "来源"), el("dd", null, f.source === "batch" ? "批次跑批" : "实时舞台")])
      ]));
    });
  }
  function renderProbe() {
    var st = A.live[0];
    if (!st) { V.probe.textContent = ""; V.actions.textContent = ""; return; }
    var txt = st.game.renderGameToText();
    try { V.probe.textContent = JSON.stringify(JSON.parse(txt), null, 1); } catch (e) { V.probe.textContent = txt; }
    if (st.driver) {
      var acts = st.driver.actions();
      V.actions.textContent = JSON.stringify({ steps: acts.steps.slice(-24) });
    } else {
      V.actions.textContent = cfg.cheat ? "作弊驱动直调玩法接口，没有真实输入序列。" : "键盘手玩：真人输入不记录画像动作序列。";
    }
  }
  function renderPanels(force) {
    if (!V) return;
    if (!force && A.frame - A.lastPanel < 6 && A.frame >= A.lastPanel) return;
    A.lastPanel = A.frame;
    V.play.textContent = cfg.playing ? "暂停" : "播放";
    V.play.setAttribute("aria-pressed", String(cfg.playing));
    V.tier.setValue(cfg.tier);
    V.view.setValue(cfg.view);
    V.drive.setValue(cfg.drive);
    V.cheat.setChecked(cfg.cheat);
    if (cfg.cheat) V.invalid.removeAttribute("hidden"); else V.invalid.setAttribute("hidden", "");
    var canImport = !cfg.cheat && !!PS();
    V.importBtn.disabled = !canImport;
    V.importBtn.title = canImport ? "把 D1 / D2 / D4 / D5 / D12 子指标写入算分台" : CHEAT_TEXT;
    V.runBtn.disabled = !PS();
    if (A.imported) {
      var parts = Object.keys(A.imported.dims).map(function (d) { return d + " " + (A.imported.dims[d] === null ? "未测" : fmt(A.imported.dims[d])); });
      V.importStatus.textContent = "已导入：" + parts.join(" · ") + "（证据档 " + A.imported.evidence + "，批次 " + A.imported.tier + " · " + A.imported.runs + " 局）";
    } else {
      V.importStatus.textContent = cfg.cheat ? "作弊驱动开启：不可导入。" : "尚未导入。";
    }
    if (doc.activeElement !== V.seed) V.seed.value = String(LS.get("seed"));
    renderLive();
    renderBatch();
    renderFindings();
    renderProbe();
  }

  /* ---------- 预设 ---------- */
  function preset(label, patch) {
    return {
      label: label,
      apply: function () {
        cfg = Object.assign(defaultCfg(), patch || {});
        resetEvidence();
        rebuild();
      }
    };
  }
  var PRESETS = {
    "clean-build": preset("干净构建"),
    "swallowed-input": preset("吞键", { injectors: { swallowInput: true } }),
    "short-telegraph": preset("预警过短", { injectors: { shortTelegraph: true } }),
    "error-under-load": preset("正常负载报错", { injectors: { errorUnderLoad: true } }),
    "cheat-driver": preset("作弊驱动（反例）", { cheat: true })
  };

  global.PlaytestTabs.register("arena", {
    presets: PRESETS,
    mount: function (ctx) {
      injectStyle();
      restore();
      V = {};
      buildControls(ctx.controls);
      buildStage(ctx.stage);
      buildLive();
      renderChips();
      renderStageDom();
      draw();
      renderPanels(true);
    },
    unmount: function () {
      teardownLive();
      if (V && V.wilsonChart) V.wilsonChart.destroy();
      V = null;
    },
    onState: function (state, changed) {
      if (!V) return;
      if (changed.indexOf("seed") >= 0) { resetEvidence(); rebuild(); }
    },
    step: function (n) {
      if (V && cfg.playing && A.live.length) advance(n || 1);
    },
    render: function () {
      if (!V) return;
      draw();
      renderPanels(false);
    }
  });
  global.PlaytestArenaTab = { importDims: importDims, signals: SIGNALS.map(function (s) { return s.kind; }) };
})(typeof window !== "undefined" ? window : globalThis);
