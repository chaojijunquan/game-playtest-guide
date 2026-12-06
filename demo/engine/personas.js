/* personas.js — 6 个试玩画像的真实输入策略与 L0 / L1 / L2 采样调度（window.Personas）。
 * 铁律：画像只读 render_game_to_text() 的 JSON 输出，只产出键盘 / 触屏事件描述，经游戏输入队列派发；
 * 不改游戏内部状态。作弊驱动（摆位 / 无敌 / 快进 / 直调玩法接口）一开，整批 invalid 且不计入统计。
 * 零依赖 / file:// 可用；node 下可直接 require 跑批（事件描述转为同形事件对象）。
 */
(function (global) {
  "use strict";

  var LIST = [
    { id: "newbie", label: "新手", reactMs: 450, aimErr: 0.35, decisionMs: 120 },
    { id: "medium", label: "中档", reactMs: 300, aimErr: 0.2, decisionMs: 80 },
    { id: "serious", label: "认真打", reactMs: 220, aimErr: 0.1, decisionMs: 50 },
    { id: "learner", label: "学习型", reactMs: 350, aimErr: 0.25, learnRate: 0.15, decisionMs: 90 },
    { id: "touch-medium", label: "触屏中档", reactMs: 320, aimErr: 0.25, touch: true, decisionMs: 90 },
    { id: "ablation", label: "能力剥离", reactMs: 300, aimErr: 0.2, disable: ["dash"], decisionMs: 80 }
  ];
  var TIERS = {
    L0: { min: 2, max: 3, label: "L0 快速冒烟（2–3 局）" },
    L1: { min: 6, max: 10, label: "L1 序贯停（6–10 局）" },
    L2: { min: 10, max: 10, label: "L2 完整样本（≥10 局）" }
  };
  var DIRS = [[0, 0], [1, 0], [-1, 0], [0, 1], [0, -1], [0.7071, 0.7071], [-0.7071, 0.7071], [0.7071, -0.7071], [-0.7071, -0.7071]];
  var KEY_OF = { left: ["ArrowLeft", "ArrowLeft"], right: ["ArrowRight", "ArrowRight"], up: ["ArrowUp", "ArrowUp"], down: ["ArrowDown", "ArrowDown"], dash: [" ", "Space"], start: ["Enter", "Enter"] };
  var CHEAT_REASON = "取证无效：违反真实输入铁律（摆位 / 无敌 / 快进 / 直调玩法接口）";
  var DEFAULT_BAND = [0.05, 0.25];

  function mulberry32(a) {
    var s = a >>> 0;
    return function () {
      s = (s + 0x6D2B79F5) >>> 0;
      var t = s;
      t = Math.imul(t ^ (t >>> 15), t | 1);
      t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }
  function strHash(str) {
    var h = 0x811c9dc5;
    for (var i = 0; i < str.length; i += 1) { h ^= str.charCodeAt(i); h = Math.imul(h, 0x01000193) >>> 0; }
    return h;
  }
  function byId(id) {
    for (var i = 0; i < LIST.length; i += 1) if (LIST[i].id === id) return LIST[i];
    return null;
  }
  function indexOfPersona(id) {
    for (var i = 0; i < LIST.length; i += 1) if (LIST[i].id === id) return i;
    return -1;
  }
  function r3(v) { return v === null || v === undefined ? null : Math.round(v * 1000) / 1000; }
  function pad2(n) { return n < 10 ? "0" + n : String(n); }
  function median(arr) {
    var a = arr.filter(function (v) { return v !== null && v !== undefined && isFinite(v); }).sort(function (x, y) { return x - y; });
    if (!a.length) return null;
    var m = Math.floor(a.length / 2);
    return a.length % 2 ? a[m] : (a[m - 1] + a[m]) / 2;
  }
  function p95(arr) {
    if (!arr.length) return null;
    var s = arr.slice().sort(function (a, b) { return a - b; });
    return s[Math.min(s.length - 1, Math.ceil(0.95 * s.length) - 1)];
  }
  function wilson(k, n) {
    if (global.PlaytestFlow && typeof global.PlaytestFlow.wilson === "function") return global.PlaytestFlow.wilson(k, n);
    if (!n) return { lo: 0, hi: 1, rate: null, k: 0, n: 0 };
    var z = 1.959964, ph = k / n, z2 = z * z, den = 1 + z2 / n;
    var c = (ph + z2 / (2 * n)) / den, mg = z * Math.sqrt((ph * (1 - ph) + z2 / (4 * n)) / n) / den;
    return { lo: Math.max(0, c - mg), hi: Math.min(1, c + mg), rate: ph, k: k, n: n };
  }
  function defaultBand() {
    var r = global.PLAYTEST_RULES;
    var wb = r && r.genres && r.genres.action && r.genres.action.win_band;
    if (wb && isFinite(wb.mid_first_clear_min) && isFinite(wb.mid_first_clear_max)) return [Number(wb.mid_first_clear_min), Number(wb.mid_first_clear_max)];
    return DEFAULT_BAND.slice();
  }
  function unfairMax() {
    var r = global.PLAYTEST_RULES;
    var wb = r && r.genres && r.genres.action && r.genres.action.win_band;
    return wb && isFinite(wb.unfair_death_max) ? Number(wb.unfair_death_max) : 0.05;
  }

  /* ---------- 画像有效参数（学习型逐局变强） ---------- */
  function effective(persona, runIndex) {
    var lr = persona.learnRate || 0;
    var k = Math.max(0, (runIndex || 1) - 1);
    var factor = lr ? Math.pow(1 - lr, k) : 1;
    var react = lr ? Math.max(200, persona.reactMs * Math.pow(1 - lr * 0.5, k)) : persona.reactMs;
    return {
      reactFrames: Math.max(1, Math.round(react / 1000 * 60)),
      decisionFrames: Math.max(2, Math.round((persona.decisionMs || 80) / 1000 * 60)),
      aimErr: persona.aimErr * factor,
      canDash: !(persona.disable && persona.disable.indexOf("dash") >= 0),
      touch: !!persona.touch
    };
  }

  /* ---------- 威胁评估：只用探针 JSON 中的字段 ---------- */
  function dangerAt(s, x, y, ahead) {
    var risk = 0;
    var pr = 4;
    (s.entities || []).forEach(function (e) {
      if (e.type === "flame") {
        var eta = e.phase === "active" ? 0 : e.framesToImpact;
        if (eta > ahead + 24) return;
        var dx = x - e.x, dy = y - e.y, rr = e.r + pr + 3;
        if (dx * dx + dy * dy < rr * rr) risk += 120 / (1 + eta);
      } else if (e.type === "beam") {
        if (Math.abs(y - e.y) >= e.h / 2 + pr + 3) return;
        if (e.phase === "telegraph") {
          var travel = e.dir > 0 ? x - s.bounds.x0 : s.bounds.x1 - x;
          var etaB = e.framesToFire + Math.max(0, travel) / (e.speed || 6);
          if (etaB <= ahead + 30) risk += 120 / (1 + etaB);
        } else {
          var front = e.dir > 0 ? e.x1 : e.x0;
          var ahd = e.dir > 0 ? x - e.x0 : e.x1 - x;
          if (ahd > -6) {
            var etaA = Math.max(0, (e.dir > 0 ? x - front : front - x)) / (e.speed || 6);
            risk += 160 / (1 + etaA);
          }
        }
      }
    });
    return risk;
  }
  function nearestFirefly(s, p) {
    var best = null, bd = Infinity;
    (s.entities || []).forEach(function (e) {
      if (e.type !== "firefly") return;
      var d = Math.abs(e.x - p.x) + Math.abs(e.y - p.y);
      if (d < bd) { bd = d; best = e; }
    });
    return best;
  }

  /** 感知误差：每个危险物首次进入视野时按 aimErr 抽一次位置偏差（像素），模拟误判落点与光束行。 */
  function perceive(s, m, eff) {
    var mag = eff.aimErr * 16;
    if (!mag) return s;
    var seen = {};
    var ents = (s.entities || []).map(function (e) {
      if (e.type !== "flame" && e.type !== "beam") return e;
      seen[e.id] = true;
      if (!m.noise[e.id]) m.noise[e.id] = [(m.rng() - 0.5) * 2 * mag, (m.rng() - 0.5) * 2 * mag];
      var n = m.noise[e.id];
      var c = Object.assign({}, e);
      if (e.type === "flame") { c.x = e.x + n[0]; c.y = e.y + n[1]; } else { c.y = e.y + n[1]; }
      return c;
    });
    Object.keys(m.noise).forEach(function (k) { if (!seen[k]) delete m.noise[k]; });
    return Object.assign({}, s, { entities: ents });
  }

  function newMemo(persona, seed, runIndex) {
    return { persona: persona.id, rng: mulberry32((seed ^ strHash(persona.id) ^ 0xA5A5A5A5) >>> 0), runIndex: runIndex || 1,
      held: {}, pressedAt: {}, lastDir: [0, 0], startSent: -999, pointerDown: false, lastFrame: -1, decisions: 0, noise: {} };
  }

  function keyEv(type, action) {
    var k = KEY_OF[action];
    return { type: type, key: k[0], code: k[1] };
  }

  /**
   * policy(persona, textState[, memo]) -> 事件描述数组。
   * textState 为 render_game_to_text() 的 JSON 字符串（或已解析对象）；memo 为本局记忆（可省略）。
   */
  function policy(persona, textState, memo) {
    var P = typeof persona === "string" ? byId(persona) : persona;
    if (!P) return [];
    var s = typeof textState === "string" ? JSON.parse(textState) : textState;
    if (!s || !s.player) return [];
    var m = memo || newMemo(P, 1, 1);
    var eff = effective(P, m.runIndex);
    var out = [];
    m.decisions += 1;
    m.lastFrame = s.frame;

    if (s.mode === "title" || s.mode === "result") {
      if (s.frame - m.startSent > 30) {
        m.startSent = s.frame;
        if (eff.touch) {
          var b = s.ui && s.ui.button;
          var tx = b ? b.x + b.w / 2 : 160, ty = b ? b.y + b.h / 2 : 120;
          out.push({ type: "pointerdown", x: tx, y: ty, pointerType: "touch" }, { type: "pointerup", x: tx, y: ty, pointerType: "touch" });
          m.pointerDown = false;
        } else {
          out.push(keyEv("keydown", "start"), keyEv("keyup", "start"));
        }
      }
      return out;
    }
    if (s.mode !== "play" || s.paused) return out;

    var p = s.player;
    var ahead = 18;
    s = perceive(s, m, eff);
    var lapse = m.rng() < eff.aimErr * 0.5;
    var here = dangerAt(s, p.x, p.y, ahead);
    var target = nearestFirefly(s, p);
    var best = DIRS[0], bestScore = Infinity, scores = [];
    for (var i = 0; i < DIRS.length; i += 1) {
      var d = DIRS[i];
      var qx = Math.max(s.bounds.x0 + 5, Math.min(s.bounds.x1 - 5, p.x + d[0] * p.speed * ahead));
      var qy = Math.max(s.bounds.y0 + 5, Math.min(s.bounds.y1 - 5, p.y + d[1] * p.speed * ahead));
      var mx = (p.x + qx) / 2, my = (p.y + qy) / 2;
      var sc = lapse ? 0 : dangerAt(s, qx, qy, ahead) + dangerAt(s, mx, my, ahead / 2) * 0.6;
      if (target) sc += (Math.abs(target.x - qx) + Math.abs(target.y - qy)) * 0.08;
      if (qx <= s.bounds.x0 + 6 || qx >= s.bounds.x1 - 6 || qy <= s.bounds.y0 + 6 || qy >= s.bounds.y1 - 6) sc += 2;
      if (d[0] === m.lastDir[0] && d[1] === m.lastDir[1]) sc -= 0.5;
      scores.push(sc);
      if (sc < bestScore) { bestScore = sc; best = d; }
    }
    if (m.rng() < eff.aimErr) {
      var idx = DIRS.indexOf(best);
      var alt = idx === 0 ? 1 + Math.floor(m.rng() * 8) : (m.rng() < 0.5 ? 0 : 1 + Math.floor(m.rng() * 8));
      best = DIRS[alt];
    }
    m.lastDir = best;
    var wantDash = eff.canDash && p.dashReady && here > 6 && bestScore > here * 0.7 && best !== DIRS[0];

    if (eff.touch) {
      var gx = p.x + best[0] * 28, gy = p.y + best[1] * 28;
      if (best === DIRS[0]) {
        if (m.pointerDown) { out.push({ type: "pointerup", x: p.x, y: p.y, pointerType: "touch" }); m.pointerDown = false; }
      } else if (!m.pointerDown) {
        out.push({ type: "pointerdown", x: gx, y: gy, pointerType: "touch" });
        m.pointerDown = true;
        m.pressedAt.pointer = s.frame;
      } else {
        var stuck = s.frame - (m.pressedAt.pointer || 0) > 3 && !p.vx && !p.vy;
        if (stuck) {
          out.push({ type: "pointerup", x: gx, y: gy, pointerType: "touch" }, { type: "pointerdown", x: gx, y: gy, pointerType: "touch" });
          m.pressedAt.pointer = s.frame;
        } else {
          out.push({ type: "pointermove", x: gx, y: gy, pointerType: "touch" });
        }
      }
      if (wantDash && m.pointerDown) {
        out.push({ type: "pointerup", x: gx, y: gy, pointerType: "touch" }, { type: "pointerdown", x: gx, y: gy, pointerType: "touch" });
      }
      return out;
    }

    var want = { left: best[0] < -0.3, right: best[0] > 0.3, up: best[1] < -0.3, down: best[1] > 0.3 };
    ["left", "right", "up", "down"].forEach(function (k) {
      if (want[k] && !m.held[k]) {
        out.push(keyEv("keydown", k));
        m.held[k] = true;
        m.pressedAt[k] = s.frame;
      } else if (!want[k] && m.held[k]) {
        out.push(keyEv("keyup", k));
        m.held[k] = false;
      } else if (want[k] && m.held[k]) {
        var axisV = k === "left" ? -p.vx : (k === "right" ? p.vx : (k === "up" ? -p.vy : p.vy));
        var nearWall = (k === "left" && p.x <= s.bounds.x0 + 6) || (k === "right" && p.x >= s.bounds.x1 - 6) ||
          (k === "up" && p.y <= s.bounds.y0 + 6) || (k === "down" && p.y >= s.bounds.y1 - 6);
        if (axisV <= 0 && !nearWall && !p.dashing && s.frame - m.pressedAt[k] > 3) {
          out.push(keyEv("keyup", k), keyEv("keydown", k));
          m.pressedAt[k] = s.frame;
        }
      }
    });
    if (wantDash) out.push(keyEv("keydown", "dash"), keyEv("keyup", "dash"));
    return out;
  }

  /* ---------- 事件描述 → 真实事件 ---------- */
  function toEvent(desc, target) {
    var KE = global.KeyboardEvent, PE = global.PointerEvent;
    if (desc.type.indexOf("key") === 0) {
      if (typeof KE === "function") return new KE(desc.type, { key: desc.key, code: desc.code, bubbles: true, cancelable: true });
      return { type: desc.type, key: desc.key, code: desc.code, repeat: false };
    }
    var cx = desc.x, cy = desc.y;
    if (target && typeof target.getBoundingClientRect === "function") {
      var rect = target.getBoundingClientRect();
      var gw = desc.gameW || 320, gh = desc.gameH || 180;
      cx = rect.left + desc.x / gw * rect.width;
      cy = rect.top + desc.y / gh * rect.height;
    }
    var ev;
    if (typeof PE === "function") {
      ev = new PE(desc.type, { clientX: cx, clientY: cy, pointerId: 1, pointerType: desc.pointerType || "touch", isPrimary: true, bubbles: true, cancelable: true });
    } else {
      ev = { type: desc.type, clientX: cx, clientY: cy, pointerId: 1, pointerType: desc.pointerType || "touch" };
    }
    if (!target) { ev.gameX = desc.x; ev.gameY = desc.y; }
    return ev;
  }

  /**
   * createDriver({persona, game, target, seed, runIndex}) -> { tick(), memo }。
   * 每帧先读探针缓存，按反应延迟取旧状态决策；有 DOM 目标时 dispatchEvent，否则推入游戏输入队列。
   */
  function createDriver(opts) {
    var P = typeof opts.persona === "string" ? byId(opts.persona) : opts.persona;
    var game = opts.game;
    var runIndex = opts.runIndex || 1;
    var eff = effective(P, runIndex);
    var memo = newMemo(P, opts.seed || 1, runIndex);
    var buf = [];
    var frameNo = 0;
    var sent = 0;
    var log = [];
    var lastButtons = "";
    var heldNow = {};
    function read() { return typeof game.renderGameToText === "function" ? game.renderGameToText() : global.render_game_to_text(); }
    function dispatch(desc) {
      sent += 1;
      if (desc.type === "keydown" || desc.type === "keyup") {
        var name = desc.code === "Space" ? "space" : (desc.code === "Enter" ? "enter" : desc.code.replace("Arrow", "").toLowerCase());
        if (desc.type === "keydown") heldNow[name] = true; else delete heldNow[name];
      } else if (desc.type === "pointerdown") heldNow.touch = true;
      else if (desc.type === "pointerup" || desc.type === "pointercancel") delete heldNow.touch;
      var tgt = opts.target || null;
      var ev = toEvent(desc, tgt);
      if (tgt && typeof tgt.dispatchEvent === "function") tgt.dispatchEvent(ev);
      else game.input.push(ev);
    }
    function logFrame() {
      var btns = Object.keys(heldNow).sort();
      var key = btns.join(",");
      if (log.length && key === lastButtons) log[log.length - 1].frames += 1;
      else if (log.length < 400) { log.push({ buttons: btns, frames: 1 }); lastButtons = key; }
      delete heldNow.space;
      delete heldNow.enter;
    }
    return {
      memo: memo,
      persona: P,
      tick: function () {
        buf.push(read());
        if (buf.length > eff.reactFrames + 1) buf.shift();
        if (frameNo % eff.decisionFrames === 0 && buf.length > eff.reactFrames) {
          var evs = policy(P, buf[0], memo);
          for (var i = 0; i < evs.length; i += 1) dispatch(evs[i]);
        }
        logFrame();
        frameNo += 1;
      },
      inputsSent: function () { return sent; },
      actions: function () { return { steps: log.map(function (st) { return { buttons: st.buttons.slice(), frames: st.frames }; }) }; }
    };
  }

  /* ---------- 单局 ---------- */
  function runOne(P, personaIndex, runIndex, opts) {
    var seed = ((opts.seed >>> 0) + personaIndex * 1000 + runIndex) >>> 0;
    var id = P.id + "-" + (opts.batch || "a") + "-" + pad2(runIndex);
    var game = global.FireflyCorridor.create({ seed: seed, injectors: opts.injectors || {}, activate: false, autoStart: true });
    var cs = global.FireflyCorridor.constants;
    var maxFrames = opts.maxFrames || (cs.roundFrames + 120);
    var driver = createDriver({ persona: P, game: game, seed: seed, runIndex: runIndex });
    for (var f = 0; f < maxFrames; f += 1) {
      if (opts.cheatDriver) {
        if (f === 0) game.debug.setInvincible(true);
        if (f % 20 === 10) {
          var st = JSON.parse(game.renderGameToText());
          var fly = (st.entities || []).filter(function (e) { return e.type === "firefly"; })[0];
          if (fly) game.debug.teleport(fly.x, fly.y);
        }
      } else {
        driver.tick();
      }
      game.step();
      if (game.snapshot().gameOver) break;
    }
    var m = game.metrics();
    var lat = m.inputLatencyFrames;
    return {
      id: id, persona: P.id, label: P.label, runIndex: runIndex, seed: seed,
      result: m.result || "unfinished", win: m.result === "win",
      score: m.score, frames: m.playFrames, survivalSec: m.survivalSec, firstAchievementSec: m.firstAchievementSec,
      inputsSent: driver.inputsSent(), inputsProcessed: m.inputsProcessed, swallowedInputs: m.swallowedInputs,
      latencyP95: p95(lat), latencyMean: lat.length ? r3(lat.reduce(function (a, b) { return a + b; }, 0) / lat.length) : null,
      latencyFrames: lat,
      deaths: m.deaths, unfairDeaths: m.unfairDeaths, unfairDeathRatio: m.unfairDeathRatio,
      frameTimeP95: m.frameTimeP95, errors: m.errors, errorMessages: m.errorMessages,
      settlementShown: m.settlementShown, deathHeat: m.deathHeat,
      invalid: !!m.tainted, invalidReason: m.tainted ? CHEAT_REASON : null,
      injectors: m.injectors,
      actions: opts.cheatDriver ? { steps: [] } : driver.actions()
    };
  }

  function personaStats(P, runs, band, tier) {
    var n = runs.length;
    var wins = runs.filter(function (r) { return r.win; }).length;
    var w = wilson(wins, n);
    var seq = null;
    if (global.PlaytestFlow && typeof global.PlaytestFlow.sequentialStop === "function") {
      seq = global.PlaytestFlow.sequentialStop(wins, n, band, TIERS.L1.min, TIERS.L1.max);
    } else {
      var inside = w.lo >= band[0] && w.hi <= band[1], outside = w.hi < band[0] || w.lo > band[1];
      seq = { canStop: n >= 10 || (n >= 6 && (inside || outside)), decision: n < 6 ? "continue" : (inside ? "stop_inside_band" : (outside ? "stop_outside_band" : "continue_straddling")), wilson: w, band: band };
    }
    var lat = [];
    var deaths = 0, unfair = 0;
    runs.forEach(function (r) { lat = lat.concat(r.latencyFrames); deaths += r.deaths.length; unfair += r.unfairDeaths; });
    return {
      persona: P.id, label: P.label, tier: tier, n: n, wins: wins, rate: n ? r3(wins / n) : null,
      wilson: { lo: r3(w.lo), hi: r3(w.hi), rate: w.rate === null ? null : r3(w.rate) },
      sequential: { canStop: !!seq.canStop, decision: seq.decision, reason: seq.reason || "" },
      firstAchievementMedian: r3(median(runs.map(function (r) { return r.firstAchievementSec; }))),
      survivalMedian: r3(median(runs.map(function (r) { return r.survivalSec; }))),
      latencyP95: p95(lat),
      swallowedInputs: runs.reduce(function (a, r) { return a + r.swallowedInputs; }, 0),
      deaths: deaths, unfairDeaths: unfair, unfairDeathRatio: deaths ? r3(unfair / deaths) : 0,
      frameTimeP95: p95(runs.map(function (r) { return r.frameTimeP95; }).filter(function (v) { return v !== null; })),
      errors: runs.reduce(function (a, r) { return a + r.errors; }, 0),
      settlementMissing: runs.filter(function (r) { return r.result !== "unfinished" && !r.settlementShown; }).length
    };
  }

  /**
   * runBatch({tier, personas, seed, injectors, cheatDriver, band, runs, batch}) -> {runs, perPersona, summary, signals, ...}
   * L0 每画像 2 局、结果分歧再加 1 局；L1 6 局起每局后调用 PlaytestFlow.sequentialStop，最多 10 局；L2 ≥10 局。
   * 每局种子 = seed + personaIndex*1000 + runIndex；局号 <画像>-<字母>-<两位局号>。
   */
  function runBatch(options) {
    var o = options || {};
    var tier = TIERS[o.tier] ? o.tier : "L0";
    var ids = (o.personas && o.personas.length ? o.personas : LIST.map(function (p) { return p.id; })).filter(function (id) { return byId(id); });
    var seed = (o.seed === undefined ? 1 : Math.floor(Number(o.seed))) >>> 0;
    var band = Array.isArray(o.band) && o.band.length === 2 ? [Number(o.band[0]), Number(o.band[1])] : defaultBand();
    var batch = /^[a-z]$/.test(o.batch || "") ? o.batch : "a";
    var cheat = !!o.cheatDriver;
    var injectors = o.injectors || {};
    if (!global.FireflyCorridor) throw new Error("FireflyCorridor 未加载");
    var runs = [];
    var perPersona = {};
    ids.forEach(function (id) {
      var P = byId(id);
      var pi = indexOfPersona(id);
      var mine = [];
      var maxRuns = tier === "L2" ? Math.max(10, Math.floor(o.runs || 10)) : TIERS[tier].max;
      for (var r = 1; r <= maxRuns; r += 1) {
        var run = runOne(P, pi, r, { seed: seed, injectors: injectors, cheatDriver: cheat, batch: batch, maxFrames: o.maxFrames });
        mine.push(run);
        runs.push(run);
        if (cheat) { if (r >= TIERS[tier].min) break; continue; }
        if (tier === "L0" && r === 2 && mine[0].win === mine[1].win) break;
        if (tier === "L1" && r >= TIERS.L1.min) {
          var k = mine.filter(function (x) { return x.win; }).length;
          var seq = global.PlaytestFlow && global.PlaytestFlow.sequentialStop ? global.PlaytestFlow.sequentialStop(k, r, band, TIERS.L1.min, TIERS.L1.max) : { canStop: r >= TIERS.L1.max };
          if (seq.canStop) break;
        }
      }
      if (!cheat) perPersona[id] = personaStats(P, mine, band, tier);
    });

    var invalid = cheat || runs.some(function (r) { return r.invalid; });
    if (invalid) {
      runs.forEach(function (r) { r.invalid = true; r.invalidReason = CHEAT_REASON; });
      return { tier: tier, tierLabel: TIERS[tier].label, seed: seed, band: band, batch: batch, injectors: injectors,
        invalid: true, invalidReason: CHEAT_REASON, runs: runs, perPersona: {}, summary: null, signals: null, evidenceLevel: "E0" };
    }

    var allLat = [], deaths = 0, unfair = 0;
    runs.forEach(function (r) { allLat = allLat.concat(r.latencyFrames); deaths += r.deaths.length; unfair += r.unfairDeaths; });
    var finished = runs.filter(function (r) { return r.result !== "unfinished"; });
    var summary = {
      runs: runs.length, wins: runs.filter(function (r) { return r.win; }).length,
      firstAchievementMedian: r3(median(runs.map(function (r) { return r.firstAchievementSec; }))),
      survivalMedian: r3(median(runs.map(function (r) { return r.survivalSec; }))),
      latencyP95: p95(allLat),
      swallowedInputs: runs.reduce(function (a, r) { return a + r.swallowedInputs; }, 0),
      deaths: deaths, unfairDeaths: unfair, unfairDeathRatio: deaths ? r3(unfair / deaths) : 0,
      frameTimeP95: p95(runs.map(function (r) { return r.frameTimeP95; }).filter(function (v) { return v !== null; })),
      errors: runs.reduce(function (a, r) { return a + r.errors; }, 0),
      settlementShownRatio: finished.length ? r3(finished.filter(function (r) { return r.settlementShown; }).length / finished.length) : null
    };
    var signals = {
      swallowedInput: summary.swallowedInputs > 0,
      unfairTelegraph: summary.unfairDeathRatio > unfairMax(),
      errorsUnderLoad: summary.errors > 0,
      settlementMissing: summary.settlementShownRatio !== null && summary.settlementShownRatio < 1,
      frameSpikes: summary.frameTimeP95 !== null && summary.frameTimeP95 > 1000 / 60
    };
    var allStop = Object.keys(perPersona).every(function (k) { return perPersona[k].sequential.canStop; });
    var evidence = tier === "L0" ? "E1" : (tier === "L2" ? "E3" : (allStop ? "E3" : "E2"));
    return { tier: tier, tierLabel: TIERS[tier].label, seed: seed, band: band, batch: batch, injectors: injectors,
      invalid: false, invalidReason: null, runs: runs, perPersona: perPersona, summary: summary, signals: signals, evidenceLevel: evidence };
  }

  global.Personas = {
    version: "1.0.0",
    list: LIST.map(function (p) { return Object.assign({}, p, { disable: p.disable ? p.disable.slice() : undefined }); }),
    tiers: TIERS,
    byId: byId,
    effective: effective,
    policy: policy,
    newMemo: newMemo,
    toEvent: toEvent,
    createDriver: createDriver,
    runBatch: runBatch,
    cheatReason: CHEAT_REASON
  };
  if (typeof module !== "undefined" && module.exports) module.exports = global.Personas;
})(typeof window !== "undefined" ? window : globalThis);
