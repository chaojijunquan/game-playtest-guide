/* sample_game.js — 原创像素样例游戏「萤火回廊 Firefly Corridor」：提灯者在暗夜回廊收集金色萤火，
 * 躲避先亮预警光圈的落焰与横扫光束。60Hz 固定步长、双流 mulberry32 种子随机（规则流 ⊥ 画面流）、
 * 真实输入队列（只收 DOM KeyboardEvent / PointerEvent）、5 个缺陷注入开关、确定性指标与只读探针。
 * 零依赖 / file:// 可用；node 下可直接 require 做确定性复跑（不触碰 DOM）。
 */
(function (global) {
  "use strict";

  var DT = 1 / 60;
  var REACT_FRAMES = 15;            // 参考反应 250ms：不公平死亡判定的基准
  var SPEED = 1.25;                 // 像素 / 帧
  var DASH_SPEED = 3.6;
  var DASH_FRAMES = 9;
  var DASH_CD = 48;
  var PLAYER_R = 4;
  var FLY_R = 5;
  var GOAL = 15;
  var LIVES = 3;
  var ROUND_FRAMES = 60 * 60;
  var INVULN = 90;
  var TELE = { flame: 48, beam: 60 };
  var TELE_SHORT = { flame: 10, beam: 12 };
  var FLAME_R = 12;
  var FLAME_ACTIVE = 10;
  var BEAM_H = 16;
  var BEAM_SPEED = 7;
  var BEAM_LEN = 96;
  var LOAD_ENTITIES = 6;            // 同屏萤火 + 危险物 ≥6 视为正常负载
  var SPIKE_PERIOD = 90;
  var SPIKE_LEN = 6;
  var SWALLOW_EVERY = 4;
  var INJECTOR_KEYS = ["swallowInput", "shortTelegraph", "errorUnderLoad", "skipSettlement", "frameSpike"];
  var ACCEPTED = { keydown: 1, keyup: 1, pointerdown: 1, pointermove: 1, pointerup: 1, pointercancel: 1 };
  var KEYMAP = {
    ArrowLeft: "left", KeyA: "left", a: "left", A: "left",
    ArrowRight: "right", KeyD: "right", d: "right", D: "right",
    ArrowUp: "up", KeyW: "up", w: "up", W: "up",
    ArrowDown: "down", KeyS: "down", s: "down", S: "down",
    Space: "dash", " ": "dash", ShiftLeft: "dash", ShiftRight: "dash", Shift: "dash",
    Enter: "start", NumpadEnter: "start",
    KeyM: "mute", m: "mute", M: "mute",
    KeyP: "pause", p: "pause", P: "pause", Escape: "pause"
  };
  var PREVENT = { left: 1, right: 1, up: 1, down: 1, dash: 1, start: 1 };

  var PAL = {
    out: "#07080f",
    wallD: "#0a0c19", wallM: "#121630", wallL: "#1b2044", mortar: "#06070f",
    floorD: "#121630", floorM: "#191e3c", floorL: "#222953", floorX: "#2b3361",
    moss: "#1f3a3c",
    cloakD: "#1d4f5a", cloakM: "#2e8590", cloakL: "#68cfc9",
    skin: "#e9c9a4", skinD: "#b98e6c",
    lantD: "#a8741f", lantM: "#f5cc6a", lantL: "#fff3c4",
    flyO: "#3b2a0c", flyD: "#a8761f", flyM: "#f5cc6a", flyL: "#fff8d6",
    fireO: "#3a0d08", fireD: "#c0391f", fireM: "#ff7a3d", fireL: "#ffd27a", fireW: "#fff4d0",
    warn: "#ffb454", warnD: "#8a4f14",
    beamD: "#6a4fc4", beamM: "#b794ff", beamL: "#efe6ff",
    heartO: "#3a0b12", heartD: "#a8323f", heartM: "#ff6b7a", heartL: "#ffc2c8",
    ui: "#f3f6ff", uiM: "#9eb2d4", panel: "#151a2e", panelL: "#303a60", gold: "#f5cc6a"
  };

  /* 像素图：. 透明；其余字符映射到调色板（3 阶定向明暗：左上受光，右下背光；o 为 1px 外轮廓） */
  var SPR = {
    player: [
      "....oooo....",
      "...oLLLMo...",
      "..oLLMMMDo..",
      "..oLMssSDo..",
      "..oMsseSDo..",
      "..oMMsSSDo..",
      ".oLMMMMMDDo.",
      ".oLMMMMMMDo.",
      "oLMMMMMMMDo.",
      "oLMMMMMMMDo.",
      "oMMMMMMMDDo.",
      "oMMMMMMDDDo.",
      ".oMMMMMDDDo.",
      ".oDDDDDDDo..",
      "..oSo..oSo..",
      "..oo....oo.."
    ],
    playerStep: [
      "....oooo....",
      "...oLLLMo...",
      "..oLLMMMDo..",
      "..oLMssSDo..",
      "..oMsseSDo..",
      "..oMMsSSDo..",
      ".oLMMMMMDDo.",
      ".oLMMMMMMDo.",
      "oLMMMMMMMDo.",
      "oLMMMMMMMDo.",
      "oMMMMMMMDDo.",
      "oMMMMMMDDDo.",
      ".oMMMMMDDDo.",
      ".oDDDDDDDo..",
      "...oSooSo...",
      "...oo..oo..."
    ],
    lantern: [
      "..o..",
      ".ooo.",
      "oYYGo",
      "oYGGo",
      "oGGgo",
      ".ooo."
    ],
    firefly: [
      "..o..",
      ".oLo.",
      "oLMDo",
      ".oDo.",
      "..o.."
    ],
    flame: [
      "....o....",
      "...oWo...",
      "...oLo...",
      "..oLWLo..",
      "..oLMLo..",
      ".oLMMMLo.",
      ".oMMDMMo.",
      "oLMDDDMLo",
      "oMDDDDDMo",
      "oMDDDDDMo",
      ".oDDDDDo.",
      "..ooooo.."
    ],
    heart: [
      ".oo.oo.",
      "oLMoMMo",
      "oMMMMDo",
      ".oMMDo.",
      "..oDo..",
      "...o..."
    ]
  };
  var SPR_MAP = {
    player: { o: PAL.out, L: PAL.cloakL, M: PAL.cloakM, D: PAL.cloakD, s: PAL.skin, S: PAL.skinD, e: PAL.out },
    lantern: { o: PAL.out, Y: PAL.lantL, G: PAL.lantM, g: PAL.lantD },
    firefly: { o: PAL.flyO, L: PAL.flyL, M: PAL.flyM, D: PAL.flyD },
    flame: { o: PAL.fireO, W: PAL.fireW, L: PAL.fireL, M: PAL.fireM, D: PAL.fireD },
    heart: { o: PAL.heartO, L: PAL.heartL, M: PAL.heartM, D: PAL.heartD }
  };
  var DIGITS = {
    "0": ["111", "101", "101", "101", "111"], "1": ["010", "110", "010", "010", "111"],
    "2": ["111", "001", "111", "100", "111"], "3": ["111", "001", "111", "001", "111"],
    "4": ["101", "101", "111", "001", "001"], "5": ["111", "100", "111", "001", "111"],
    "6": ["111", "100", "111", "101", "111"], "7": ["111", "001", "010", "010", "010"],
    "8": ["111", "101", "111", "101", "111"], "9": ["111", "101", "111", "001", "111"],
    "/": ["001", "001", "010", "100", "100"], ":": ["000", "010", "000", "010", "000"]
  };
  var BAYER = [0, 8, 2, 10, 12, 4, 14, 6, 3, 11, 1, 9, 15, 7, 13, 5];

  /* ---------- 工具 ---------- */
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
  function hash2(x, y) {
    var h = Math.imul(x | 0, 374761393) + Math.imul(y | 0, 668265263);
    h = Math.imul(h ^ (h >>> 13), 1274126177);
    return ((h ^ (h >>> 16)) >>> 0) / 4294967296;
  }
  function clamp(v, lo, hi) { return v < lo ? lo : (v > hi ? hi : v); }
  function r1(v) { return Math.round(v * 10) / 10; }
  function r2(v) { return Math.round(v * 100) / 100; }
  function r3(v) { return Math.round(v * 1000) / 1000; }
  function p95(arr) {
    if (!arr.length) return null;
    var s = arr.slice().sort(function (a, b) { return a - b; });
    return s[Math.min(s.length - 1, Math.ceil(0.95 * s.length) - 1)];
  }
  function normalizeInjectors(inj) {
    var out = {};
    INJECTOR_KEYS.forEach(function (k) { out[k] = !!(inj && inj[k]); });
    return out;
  }
  function isDomEvent(ev) {
    var KE = global.KeyboardEvent, PE = global.PointerEvent, ME = global.MouseEvent;
    return !!((typeof KE === "function" && ev instanceof KE) || (typeof PE === "function" && ev instanceof PE) || (typeof ME === "function" && ev instanceof ME));
  }

  var active = null;

  /* ---------- 游戏实例 ---------- */
  function create(options) {
    var o = options || {};
    var W = Math.max(160, Math.floor(o.w || 320));
    var H = Math.max(90, Math.floor(o.h || 180));
    var baseSeed = (o.seed === undefined || o.seed === null ? 1 : Math.floor(Number(o.seed))) >>> 0;
    var inj = normalizeInjectors(o.injectors);
    var autoStart = o.autoStart !== false;
    var errorSink = typeof o.errorSink === "function" ? o.errorSink : null;
    var onSfx = typeof o.onSfx === "function" ? o.onSfx : null;
    var FL = { x0: Math.round(W * 10 / 320), x1: Math.round(W * 310 / 320), y0: Math.round(H * 40 / 180), y1: Math.round(H * 164 / 180) };
    var roundIndex = 0;
    var muted = false;
    var queue = [];
    var inputSeq = 0;
    var attached = null;
    var keysOn = null;
    var S = null;

    function newRound(seed, start) {
      S = {
        seed: seed >>> 0, frame: 0, mode: start ? "play" : "title", startedFrame: start ? 0 : null, endFrame: null,
        rngRule: mulberry32(seed), rngFx: mulberry32((seed ^ 0x9E3779B9) >>> 0),
        player: { x: W / 2, y: (FL.y0 + FL.y1) / 2, vx: 0, vy: 0, face: 1, dash: 0, dashCd: 0, ddx: 1, ddy: 0, invuln: 0, ldx: 1, ldy: 0, walk: 0, hitFlash: 0 },
        lives: LIVES, score: 0, fireflies: [], hazards: [], particles: [], ids: 0,
        nextFly: 20, nextFlame: 80, nextBeam: 220, lastError: -999, downCount: 0, lastTap: -999,
        held: { left: false, right: false, up: false, down: false }, pointer: null,
        result: null, settlementShown: false, settlementSkipped: false, paused: false, tainted: false, invincible: false,
        m: { firstFrame: null, received: 0, processed: 0, rejected: 0, latency: [], swallowed: 0, deaths: [], frameTimes: [], errors: 0, errorMessages: [] }
      };
    }
    newRound(baseSeed, autoStart);

    function sfx(name) { if (onSfx && !muted) { try { onSfx(name); } catch (e) { /* 音效钩子失败不影响模拟 */ } } }
    function playFrames() {
      if (S.startedFrame === null) return 0;
      return (S.endFrame !== null ? S.endFrame : S.frame) - S.startedFrame;
    }
    function inPlay() { return S.mode === "play" && !S.paused; }
    function startRound() {
      if (S.mode === "play") return;
      if (S.mode === "title" && S.result === null && S.startedFrame === null) {
        S.mode = "play";
        S.startedFrame = S.frame;
      } else {
        roundIndex += 1;
        newRound((baseSeed + roundIndex) >>> 0, true);
      }
      sfx("start");
    }

    /* ----- 输入队列：只收真实 DOM 事件（node 环境收同形事件对象） ----- */
    function enqueue(ev) {
      if (!ev || typeof ev.type !== "string" || !ACCEPTED[ev.type]) return false;
      var domEnv = typeof global.KeyboardEvent === "function";
      if (domEnv && !isDomEvent(ev)) { S.m.rejected += 1; return false; }
      var rec = { id: ++inputSeq, type: ev.type, frame: S.frame, key: String(ev.key || ""), code: String(ev.code || ""), repeat: !!ev.repeat, x: null, y: null };
      if (ev.type.indexOf("pointer") === 0) {
        if (typeof ev.gameX === "number" && typeof ev.gameY === "number") { rec.x = ev.gameX; rec.y = ev.gameY; }
        else if (attached && attached.getBoundingClientRect) {
          var rect = attached.getBoundingClientRect();
          rec.x = (Number(ev.clientX) - rect.left) / Math.max(1, rect.width) * W;
          rec.y = (Number(ev.clientY) - rect.top) / Math.max(1, rect.height) * H;
        } else { rec.x = Number(ev.clientX) || 0; rec.y = Number(ev.clientY) || 0; }
      }
      S.m.received += 1;
      queue.push(rec);
      return true;
    }
    function onDomEvent(e) {
      var act = KEYMAP[e.code] || KEYMAP[e.key];
      if (e.type === "keydown" && act && PREVENT[act] && e.cancelable) e.preventDefault();
      if (e.type === "pointerdown" && attached && attached.focus) { try { attached.focus({ preventScroll: true }); } catch (x) { /* 忽略 */ } }
      enqueue(e);
    }
    var input = {
      push: enqueue,
      pending: function () { return queue.length; },
      /* attach(画布[, 键盘目标])：指针事件挂在画布上，键盘事件默认也挂画布，可另挂 document */
      attach: function (target, keyTarget) {
        input.detach();
        if (!target || !target.addEventListener) return false;
        attached = target;
        keysOn = keyTarget && keyTarget.addEventListener ? keyTarget : target;
        ["keydown", "keyup"].forEach(function (t) { keysOn.addEventListener(t, onDomEvent); });
        ["pointerdown", "pointermove", "pointerup", "pointercancel"].forEach(function (t) { target.addEventListener(t, onDomEvent); });
        return true;
      },
      detach: function () {
        if (!attached) return;
        ["keydown", "keyup"].forEach(function (t) { keysOn.removeEventListener(t, onDomEvent); });
        ["pointerdown", "pointermove", "pointerup", "pointercancel"].forEach(function (t) { attached.removeEventListener(t, onDomEvent); });
        attached = null;
        keysOn = null;
      },
      accepts: Object.keys(ACCEPTED)
    };

    function spikeNow(f) { return inj.frameSpike && f >= 60 && (f % SPIKE_PERIOD) >= SPIKE_PERIOD - SPIKE_LEN; }

    function feedback(rec) {
      S.m.processed += 1;
      S.m.latency.push(Math.max(1, S.frame - rec.frame));
    }
    function processInputs() {
      if (!queue.length) return;
      if (spikeNow(S.frame)) return;   // 帧时间尖峰期间主线程卡顿：输入积压到尖峰结束
      var batch = queue;
      queue = [];
      for (var i = 0; i < batch.length; i += 1) {
        var rec = batch[i];
        var act = KEYMAP[rec.code] || KEYMAP[rec.key] || null;
        if (rec.type === "keydown") {
          if (rec.repeat || !act) continue;
          S.downCount += 1;
          if (inj.swallowInput && S.downCount % SWALLOW_EVERY === 2) { S.m.swallowed += 1; continue; }
          if (act === "start" || ((S.mode === "title" || S.mode === "result") && act === "dash")) { feedback(rec); startRound(); continue; }
          if (act === "mute") { muted = !muted; feedback(rec); continue; }
          if (act === "pause") { if (S.mode === "play") S.paused = !S.paused; feedback(rec); continue; }
          if (act === "dash") { feedback(rec); tryDash(); continue; }
          S.held[act] = true;
          feedback(rec);
        } else if (rec.type === "keyup") {
          if (act && S.held[act] !== undefined) S.held[act] = false;
        } else if (rec.type === "pointerdown") {
          S.downCount += 1;
          if (inj.swallowInput && S.downCount % SWALLOW_EVERY === 2) { S.m.swallowed += 1; continue; }
          feedback(rec);
          if (S.mode !== "play") { startRound(); continue; }
          var dbl = S.frame - S.lastTap <= 18;
          S.lastTap = S.frame;
          S.pointer = { x: rec.x, y: rec.y, down: true };
          if (dbl) tryDash(rec.x, rec.y);
        } else if (rec.type === "pointermove") {
          if (S.pointer && S.pointer.down) { S.pointer.x = rec.x; S.pointer.y = rec.y; }
        } else {
          S.pointer = null;
        }
      }
    }

    function tryDash(tx, ty) {
      var p = S.player;
      if (!inPlay() || p.dashCd > 0) return false;
      var dx = p.ldx, dy = p.ldy;
      var hx = (S.held.right ? 1 : 0) - (S.held.left ? 1 : 0), hy = (S.held.down ? 1 : 0) - (S.held.up ? 1 : 0);
      if (hx || hy) { var hl = Math.sqrt(hx * hx + hy * hy); dx = hx / hl; dy = hy / hl; }
      if (typeof tx === "number") {
        var ex = tx - p.x, ey = ty - p.y, d = Math.sqrt(ex * ex + ey * ey);
        if (d > 1) { dx = ex / d; dy = ey / d; }
      }
      p.dash = DASH_FRAMES;
      p.dashCd = DASH_CD;
      p.ddx = dx;
      p.ddy = dy;
      for (var i = 0; i < 6; i += 1) addParticle(p.x, p.y + 4, (S.rngFx() - 0.5) * 0.8 - dx * 0.6, (S.rngFx() - 0.5) * 0.6, 14, PAL.cloakL);
      sfx("dash");
      return true;
    }

    function addParticle(x, y, vx, vy, life, color) {
      if (S.particles.length >= 90) S.particles.shift();
      S.particles.push({ x: x, y: y, vx: vx, vy: vy, life: life, max: life, c: color });
    }

    /* ----- 实体 ----- */
    function flyPos(f) { return { x: f.x + Math.sin(S.frame * 0.05 + f.ph) * 3, y: f.y + Math.cos(S.frame * 0.037 + f.ph) * 2 }; }
    function spawnFirefly() {
      var p = S.player, x = 0, y = 0;
      for (var tries = 0; tries < 8; tries += 1) {
        x = FL.x0 + 10 + S.rngRule() * (FL.x1 - FL.x0 - 20);
        y = FL.y0 + 8 + S.rngRule() * (FL.y1 - FL.y0 - 16);
        if (Math.abs(x - p.x) + Math.abs(y - p.y) > 60) break;
      }
      S.ids += 1;
      S.fireflies.push({ id: S.ids, x: r1(x), y: r1(y), ph: r3(S.rngRule() * 6.283) });
    }
    function pushFlame(x, y, tele) {
      var p = S.player;
      S.ids += 1;
      S.hazards.push({ id: S.ids, kind: "flame", x: r1(x), y: r1(y), r: FLAME_R, tele: tele, t: 0, hit: false, p0: { x: p.x, y: p.y } });
    }
    function spawnFlame(sec) {
      var p = S.player;
      var tele = inj.shortTelegraph ? TELE_SHORT.flame : TELE.flame;
      pushFlame(clamp(p.x + (S.rngRule() - 0.5) * 48, FL.x0 + 6, FL.x1 - 6), clamp(p.y + (S.rngRule() - 0.5) * 40, FL.y0 + 6, FL.y1 - 6), tele);
      if (sec > 8 && S.rngRule() < 0.5) {
        pushFlame(FL.x0 + 8 + S.rngRule() * (FL.x1 - FL.x0 - 16), FL.y0 + 8 + S.rngRule() * (FL.y1 - FL.y0 - 16), tele);
      }
      S.nextFlame = Math.max(26, Math.round(76 - sec * 2)) + Math.floor(S.rngRule() * 16);
    }
    function spawnBeam(sec) {
      var p = S.player;
      var tele = inj.shortTelegraph ? TELE_SHORT.beam : TELE.beam;
      var y = clamp(p.y + (S.rngRule() - 0.5) * 30, FL.y0 + BEAM_H, FL.y1 - BEAM_H);
      var dir = S.rngRule() < 0.5 ? 1 : -1;
      S.ids += 1;
      S.hazards.push({ id: S.ids, kind: "beam", y: r1(y), h: BEAM_H, dir: dir, tele: tele, t: 0, hit: false, p0: { x: p.x, y: p.y } });
      S.nextBeam = Math.max(90, Math.round(220 - sec * 4)) + Math.floor(S.rngRule() * 40);
    }
    function beamSpan(hz) {
      var run = (hz.t - hz.tele) * BEAM_SPEED;
      var front = hz.dir > 0 ? FL.x0 + run : FL.x1 - run;
      var tail = front - hz.dir * BEAM_LEN;
      return { front: front, x0: Math.min(front, tail), x1: Math.max(front, tail) };
    }
    function hazardHits(hz) {
      var p = S.player;
      if (hz.kind === "flame") {
        if (hz.t < hz.tele || hz.t >= hz.tele + FLAME_ACTIVE) return false;
        var dx = p.x - hz.x, dy = p.y - hz.y;
        return dx * dx + dy * dy < (hz.r + PLAYER_R) * (hz.r + PLAYER_R);
      }
      if (hz.t < hz.tele) return false;
      var sp = beamSpan(hz);
      return Math.abs(p.y - hz.y) < hz.h / 2 + PLAYER_R * 0.75 && p.x > sp.x0 - PLAYER_R * 0.5 && p.x < sp.x1 + PLAYER_R * 0.5;
    }
    function fairness(hz) {
      var esc;
      if (hz.kind === "flame") {
        var dx = hz.p0.x - hz.x, dy = hz.p0.y - hz.y;
        esc = Math.max(0, hz.r + PLAYER_R - Math.sqrt(dx * dx + dy * dy)) + 1;
      } else {
        esc = Math.max(0, hz.h / 2 + PLAYER_R * 0.75 - Math.abs(hz.p0.y - hz.y)) + 1;
      }
      var need = REACT_FRAMES + Math.ceil(esc / SPEED);
      return { lead: hz.t, need: need, unfair: hz.t < need };
    }
    function hurt(hz) {
      var p = S.player;
      var fair = fairness(hz);
      S.lives -= 1;
      p.invuln = INVULN;
      p.hitFlash = 12;
      S.m.deaths.push({ t: r3(playFrames() / 60), frame: playFrames(), cause: hz.kind, x: r1(p.x), y: r1(p.y), leadFrames: fair.lead, requiredFrames: fair.need, unfair: fair.unfair });
      for (var i = 0; i < 10; i += 1) addParticle(p.x, p.y, (S.rngFx() - 0.5) * 2, (S.rngFx() - 0.8) * 1.6, 20, PAL.heartM);
      sfx("hurt");
      if (S.lives <= 0) endRound("lose");
    }
    function endRound(result) {
      if (S.result !== null) return;
      S.result = result;
      S.endFrame = S.frame;
      S.held = { left: false, right: false, up: false, down: false };
      S.pointer = null;
      if (inj.skipSettlement) { S.mode = "title"; S.settlementShown = false; S.settlementSkipped = true; }
      else { S.mode = "result"; S.settlementShown = true; }
      sfx(result === "win" ? "win" : "lose");
    }
    function reportError(msg) {
      S.m.errors += 1;
      if (S.m.errorMessages.length < 20) S.m.errorMessages.push(msg);
      if (errorSink) { try { errorSink(msg); } catch (e) { /* 接收端失败不影响模拟 */ } }
    }

    /* ----- 单步 ----- */
    function tick() {
      S.frame += 1;
      processInputs();
      var p = S.player;
      var i;
      for (i = S.particles.length - 1; i >= 0; i -= 1) {
        var pa = S.particles[i];
        pa.x += pa.vx; pa.y += pa.vy; pa.vy += 0.03; pa.life -= 1;
        if (pa.life <= 0) S.particles.splice(i, 1);
      }
      if (S.mode === "title" && S.frame % 20 === 0) addParticle(FL.x0 + S.rngFx() * (FL.x1 - FL.x0), FL.y1, 0, -0.3 - S.rngFx() * 0.3, 60, PAL.flyM);
      if (!inPlay()) return;

      var sec = playFrames() / 60;
      var dx = (S.held.right ? 1 : 0) - (S.held.left ? 1 : 0);
      var dy = (S.held.down ? 1 : 0) - (S.held.up ? 1 : 0);
      if (S.pointer && S.pointer.down) {
        var tx = S.pointer.x - p.x, ty = S.pointer.y - p.y, td = Math.sqrt(tx * tx + ty * ty);
        if (td > 3) { dx = tx / td; dy = ty / td; } else { dx = 0; dy = 0; }
      } else if (dx && dy) { dx *= Math.SQRT1_2; dy *= Math.SQRT1_2; }
      var vx, vy;
      if (p.dash > 0) { vx = p.ddx * DASH_SPEED; vy = p.ddy * DASH_SPEED; p.dash -= 1; }
      else { vx = dx * SPEED; vy = dy * SPEED; }
      var nx = clamp(p.x + vx, FL.x0 + PLAYER_R, FL.x1 - PLAYER_R);
      var ny = clamp(p.y + vy, FL.y0 + PLAYER_R, FL.y1 - PLAYER_R);
      p.vx = r2(nx - p.x); p.vy = r2(ny - p.y);
      p.x = nx; p.y = ny;
      if (dx || dy) { p.ldx = dx; p.ldy = dy; if (dx < -0.01) p.face = -1; else if (dx > 0.01) p.face = 1; }
      if (p.vx || p.vy) p.walk += 1;
      if (p.dashCd > 0) p.dashCd -= 1;
      if (p.invuln > 0) p.invuln -= 1;
      if (p.hitFlash > 0) p.hitFlash -= 1;

      S.nextFly -= 1;
      if (S.fireflies.length < 3 && S.nextFly <= 0) { spawnFirefly(); S.nextFly = 80 + Math.floor(S.rngRule() * 60); }
      for (i = S.fireflies.length - 1; i >= 0; i -= 1) {
        var fp = flyPos(S.fireflies[i]);
        var ex = fp.x - p.x, ey = fp.y - p.y;
        if (ex * ex + ey * ey < (PLAYER_R + FLY_R) * (PLAYER_R + FLY_R)) {
          S.fireflies.splice(i, 1);
          S.score += 1;
          if (S.m.firstFrame === null) S.m.firstFrame = playFrames();
          for (var k = 0; k < 8; k += 1) addParticle(fp.x, fp.y, (S.rngFx() - 0.5) * 1.6, (S.rngFx() - 0.7) * 1.4, 22, PAL.flyL);
          sfx("collect");
          if (S.score >= GOAL) { endRound("win"); return; }
        }
      }

      S.nextFlame -= 1;
      if (S.nextFlame <= 0) spawnFlame(sec);
      S.nextBeam -= 1;
      if (S.nextBeam <= 0) spawnBeam(sec);
      for (i = S.hazards.length - 1; i >= 0; i -= 1) {
        var hz = S.hazards[i];
        hz.t += 1;
        if (hz.kind === "flame" && hz.t === hz.tele) {
          for (var e = 0; e < 7; e += 1) addParticle(hz.x, hz.y, (S.rngFx() - 0.5) * 1.8, -S.rngFx() * 1.6, 18, PAL.fireL);
          sfx("impact");
        }
        if (!hz.hit && !S.invincible && p.invuln <= 0 && p.dash <= 0 && hazardHits(hz)) {
          hz.hit = true;
          hurt(hz);
          if (S.result !== null) return;
        }
        var done = hz.kind === "flame" ? hz.t >= hz.tele + FLAME_ACTIVE : (hz.t > hz.tele && (hz.dir > 0 ? beamSpan(hz).x0 > FL.x1 : beamSpan(hz).x1 < FL.x0));
        if (done) S.hazards.splice(i, 1);
      }

      var load = S.hazards.length + S.fireflies.length;
      if (inj.errorUnderLoad && load >= LOAD_ENTITIES && S.frame - S.lastError >= 90) {
        S.lastError = S.frame;
        reportError("TypeError: Cannot read properties of undefined (reading 'glow') at updateHazards (sample_game.js) · 同屏实体 " + load);
      }
      var ft = 6.5 + load * 0.35 + S.rngFx() * 1.6 + (spikeNow(S.frame) ? 46 + S.rngFx() * 30 : 0);
      S.m.frameTimes.push(r1(ft));

      if (playFrames() >= ROUND_FRAMES) endRound("timeout");
    }

    var acc = 0;
    function step(dt) {
      acc += (dt === undefined ? DT : Number(dt)) * 60;
      var n = 0;
      while (acc >= 0.999999 && n < 600) { tick(); acc -= 1; n += 1; }
      return n;
    }

    /* ----- 指标与探针 ----- */
    function metrics() {
      var m = S.m;
      var unfair = m.deaths.filter(function (d) { return d.unfair; }).length;
      return {
        seed: S.seed, round: roundIndex, mode: S.mode, result: S.result,
        frames: S.frame, playFrames: playFrames(),
        firstAchievementSec: m.firstFrame === null ? null : r3(m.firstFrame / 60),
        survivalSec: r3(playFrames() / 60),
        score: S.score, goal: GOAL, lives: S.lives,
        inputsReceived: m.received, inputsProcessed: m.processed, inputsRejected: m.rejected,
        inputLatencyFrames: m.latency.slice(),
        inputLatencyP95: p95(m.latency),
        swallowedInputs: m.swallowed,
        deaths: m.deaths.map(function (d) { return Object.assign({}, d); }),
        unfairDeaths: unfair,
        unfairDeathRatio: m.deaths.length ? r3(unfair / m.deaths.length) : 0,
        frameTimesMs: m.frameTimes.slice(),
        frameTimeP95: p95(m.frameTimes),
        errors: m.errors,
        errorMessages: m.errorMessages.slice(),
        deathHeat: m.deaths.map(function (d) { return { x: d.x, y: d.y }; }),
        settlementShown: S.settlementShown,
        settlementSkipped: S.settlementSkipped,
        tainted: S.tainted,
        injectors: INJECTOR_KEYS.filter(function (k) { return inj[k]; })
      };
    }

    function resultButton() { return { label: "再来一局", x: Math.round(W / 2 - 40), y: Math.round(H * 0.6), w: 80, h: 16 }; }

    function textState() {
      var p = S.player;
      var ents = [{ type: "player", id: 0, x: r1(p.x), y: r1(p.y), r: PLAYER_R }];
      S.fireflies.forEach(function (f) { var fp = flyPos(f); ents.push({ type: "firefly", id: f.id, x: r1(fp.x), y: r1(fp.y), r: FLY_R }); });
      var warnings = [];
      S.hazards.forEach(function (hz) {
        var tele = hz.t < hz.tele;
        if (hz.kind === "flame") {
          ents.push({ type: "flame", id: hz.id, phase: tele ? "telegraph" : "active", x: hz.x, y: hz.y, r: hz.r, framesToImpact: Math.max(0, hz.tele - hz.t) });
          if (tele) warnings.push({ kind: "flame", id: hz.id, x: hz.x, y: hz.y, r: hz.r, framesLeft: hz.tele - hz.t });
        } else {
          var sp = tele ? null : beamSpan(hz);
          ents.push({ type: "beam", id: hz.id, phase: tele ? "telegraph" : "active", y: hz.y, h: hz.h, dir: hz.dir, speed: BEAM_SPEED,
            framesToFire: Math.max(0, hz.tele - hz.t), x0: sp ? r1(sp.x0) : null, x1: sp ? r1(sp.x1) : null });
          if (tele) warnings.push({ kind: "beam", id: hz.id, y: hz.y, h: hz.h, dir: hz.dir, framesLeft: hz.tele - hz.t });
        }
      });
      var out = {
        game: "firefly-corridor", mode: S.mode, frame: S.frame, t: r2(playFrames() / 60), seed: S.seed, round: roundIndex,
        score: S.score, goal: GOAL, hp: S.lives, timeLeft: r1(Math.max(0, ROUND_FRAMES - playFrames()) / 60),
        paused: S.paused, muted: muted, result: S.result,
        player: { x: r1(p.x), y: r1(p.y), vx: p.vx, vy: p.vy, face: p.face, speed: SPEED, dashReady: p.dashCd === 0, dashing: p.dash > 0, invuln: p.invuln > 0 },
        bounds: { x0: FL.x0, x1: FL.x1, y0: FL.y0, y1: FL.y1 },
        entities: ents, warnings: warnings,
        coords: "px, origin top-left, +x right, +y down, " + W + "x" + H
      };
      if (S.mode === "result") out.ui = { button: resultButton() };
      return JSON.stringify(out);
    }

    function snapshot() {
      return Object.freeze({
        started: S.startedFrame !== null, gameOver: S.result !== null, result: S.result, score: S.score,
        isMuted: muted, mode: S.mode, hp: S.lives, frame: S.frame, seed: S.seed, round: roundIndex, paused: S.paused,
        tainted: S.tainted, settlementShown: S.settlementShown
      });
    }

    /* ----- 像素渲染：内部 W×H 缓冲，整数倍最近邻放大 ----- */
    var R = null;
    function canvas(w, h) {
      if (global.document && global.document.createElement) {
        var c = global.document.createElement("canvas");
        c.width = w; c.height = h;
        return c;
      }
      if (typeof global.OffscreenCanvas === "function") return new global.OffscreenCanvas(w, h);
      return null;
    }
    function sprite(name, flip) {
      var key = name + (flip ? "-f" : "");
      if (R.spr[key]) return R.spr[key];
      var rows = SPR[name], map = SPR_MAP[name.indexOf("player") === 0 ? "player" : name];
      var c = canvas(rows[0].length, rows.length);
      var x = c.getContext("2d");
      for (var yy = 0; yy < rows.length; yy += 1) {
        for (var xx = 0; xx < rows[yy].length; xx += 1) {
          var ch = rows[yy][flip ? rows[yy].length - 1 - xx : xx];
          if (ch === "." || !map[ch]) continue;
          x.fillStyle = map[ch];
          x.fillRect(xx, yy, 1, 1);
        }
      }
      R.spr[key] = c;
      return c;
    }
    function buildBackground() {
      var c = canvas(W, H), g = c.getContext("2d");
      g.fillStyle = PAL.wallD; g.fillRect(0, 0, W, H);
      for (var by = 0; by < FL.y0 - 4; by += 8) {
        for (var bx = -((by / 8) % 2) * 8; bx < W; bx += 16) {
          var tone = hash2(bx, by) < 0.25 ? PAL.wallL : PAL.wallM;
          g.fillStyle = tone; g.fillRect(bx + 1, by + 1, 14, 6);
          g.fillStyle = PAL.wallL; g.fillRect(bx + 1, by + 1, 14, 1);
          g.fillStyle = PAL.mortar; g.fillRect(bx + 1, by + 6, 14, 1);
        }
      }
      for (var px = 24; px < W; px += 64) {
        g.fillStyle = PAL.out; g.fillRect(px - 5, 6, 10, FL.y0 - 8);
        g.fillStyle = PAL.wallL; g.fillRect(px - 4, 7, 3, FL.y0 - 10);
        g.fillStyle = PAL.wallM; g.fillRect(px - 1, 7, 4, FL.y0 - 10);
        g.fillStyle = PAL.lantD; g.fillRect(px - 2, 14, 4, 5);
        g.fillStyle = PAL.out; g.fillRect(px - 3, 13, 6, 1);
      }
      g.fillStyle = PAL.floorX; g.fillRect(0, FL.y0 - 4, W, 2);
      g.fillStyle = PAL.out; g.fillRect(0, FL.y0 - 2, W, 2);
      for (var ty = FL.y0; ty < FL.y1 + 4; ty += 16) {
        for (var tx = 0; tx < W; tx += 16) {
          var hv = hash2(tx, ty);
          g.fillStyle = hv < 0.15 ? PAL.floorD : PAL.floorM; g.fillRect(tx, ty, 16, 16);
          g.fillStyle = PAL.floorL; g.fillRect(tx, ty, 15, 1); g.fillRect(tx, ty, 1, 15);
          g.fillStyle = PAL.floorD; g.fillRect(tx + 1, ty + 15, 15, 1); g.fillRect(tx + 15, ty + 1, 1, 15);
          if (hv > 0.82) { g.fillStyle = PAL.moss; g.fillRect(tx + 3 + Math.floor(hv * 8), ty + 9, 3, 2); }
          if (hv > 0.6 && hv < 0.66) { g.fillStyle = PAL.floorD; g.fillRect(tx + 5, ty + 5, 4, 1); g.fillRect(tx + 8, ty + 6, 1, 3); }
        }
      }
      g.fillStyle = PAL.out; g.fillRect(0, FL.y1 + 4, W, 2);
      g.fillStyle = PAL.wallM; g.fillRect(0, FL.y1 + 6, W, H - FL.y1 - 6);
      for (var rx = 4; rx < W; rx += 12) { g.fillStyle = PAL.wallL; g.fillRect(rx, FL.y1 + 8, 2, H - FL.y1 - 10); }
      g.fillStyle = PAL.floorX; g.fillRect(0, FL.y1 + 7, W, 1);
      return c;
    }
    function ensureRender() {
      if (R) return R;
      var buf = canvas(W, H);
      if (!buf) return null;
      var lw = Math.ceil(W / 2), lh = Math.ceil(H / 2);
      var lc = canvas(lw, lh);
      var lctx = lc.getContext("2d");
      R = { buf: buf, ctx: buf.getContext("2d"), bg: buildBackground(), lc: lc, lctx: lctx, img: lctx.createImageData(lw, lh), lw: lw, lh: lh, spr: {} };
      return R;
    }
    function px(g, x, y, c) { g.fillStyle = c; g.fillRect(Math.round(x), Math.round(y), 1, 1); }
    function ring(g, cx, cy, r, color, dash, phase) {
      var n = Math.max(16, Math.round(r * 6.283));
      g.fillStyle = color;
      for (var i = 0; i < n; i += 1) {
        if (dash && ((i + phase) % 4) >= 2) continue;
        var a = i / n * 6.283;
        g.fillRect(Math.round(cx + Math.cos(a) * r), Math.round(cy + Math.sin(a) * r * 0.62), 1, 1);
      }
    }
    function digits(g, str, x, y, color) {
      var cx = x;
      for (var i = 0; i < str.length; i += 1) {
        var gl = DIGITS[str[i]];
        if (!gl) { cx += 2; continue; }
        for (var yy = 0; yy < 5; yy += 1) {
          for (var xx = 0; xx < 3; xx += 1) {
            if (gl[yy][xx] !== "1") continue;
            g.fillStyle = PAL.out; g.fillRect(cx + xx + 1, y + yy + 1, 1, 1);
            g.fillStyle = color; g.fillRect(cx + xx, y + yy, 1, 1);
          }
        }
        cx += 4;
      }
      return cx;
    }
    function lightMap(g) {
      var lights = [];
      var p = S.player;
      lights.push([p.x + p.face * 6, p.y + 2, 56 + S.score * 2]);
      S.fireflies.forEach(function (f) { var fp = flyPos(f); lights.push([fp.x, fp.y, 18]); });
      S.hazards.forEach(function (hz) {
        if (hz.kind === "flame") lights.push([hz.x, hz.y, hz.t >= hz.tele ? 34 : 14]);
        else if (hz.t >= hz.tele) { var sp = beamSpan(hz); for (var bx = sp.x0; bx <= sp.x1; bx += 24) lights.push([bx, hz.y, 22]); }
      });
      var d = R.img.data, lw = R.lw, lh = R.lh, n = lights.length;
      for (var cy = 0; cy < lh; cy += 1) {
        for (var cx = 0; cx < lw; cx += 1) {
          var wx = cx * 2 + 1, wy = cy * 2 + 1, best = 0;
          for (var i = 0; i < n; i += 1) {
            var L = lights[i], ddx = wx - L[0], ddy = (wy - L[1]) * 1.25;
            var v = 1 - Math.sqrt(ddx * ddx + ddy * ddy) / L[2];
            if (v > best) best = v;
          }
          var dark = 1 - Math.min(1, best * 1.6);
          var lvl = dark * 3 + BAYER[(cy & 3) * 4 + (cx & 3)] / 16 - 0.5;
          var band = lvl < 0.5 ? 0 : (lvl < 1.5 ? 1 : (lvl < 2.5 ? 2 : 3));
          var o4 = (cy * lw + cx) * 4;
          d[o4] = 5; d[o4 + 1] = 6; d[o4 + 2] = 16; d[o4 + 3] = [0, 76, 136, 196][band];
        }
      }
      R.lctx.putImageData(R.img, 0, 0);
      g.imageSmoothingEnabled = false;
      g.drawImage(R.lc, 0, 0, lw * 2, lh * 2);
    }
    function drawScene() {
      var g = R.ctx, p = S.player, f = S.frame, i;
      g.imageSmoothingEnabled = false;
      g.drawImage(R.bg, 0, 0);
      S.fireflies.forEach(function (fl) {
        var fp = flyPos(fl);
        if (Math.floor((f + fl.id * 7) / 10) % 3 !== 0) ring(g, fp.x, fp.y, 5, PAL.flyD, true, 0);
        g.drawImage(sprite("firefly"), Math.round(fp.x - 2), Math.round(fp.y - 2));
      });
      var blink = p.invuln > 0 && Math.floor(p.invuln / 4) % 2 === 0;
      if (p.dash > 0) {
        g.globalAlpha = 0.45;
        g.drawImage(sprite("player", p.face < 0), Math.round(p.x - 6 - p.ddx * 7), Math.round(p.y - 12 - p.ddy * 7));
        g.globalAlpha = 1;
      }
      if (!blink && S.mode !== "title") {
        var step = (p.vx || p.vy) && Math.floor(p.walk / 8) % 2 === 1;
        var bob = step ? 1 : 0;
        g.drawImage(sprite(step ? "playerStep" : "player", p.face < 0), Math.round(p.x - 6), Math.round(p.y - 12));
        g.drawImage(sprite("lantern", false), Math.round(p.x + (p.face > 0 ? 5 : -10)), Math.round(p.y - 3 + bob));
      }
      for (i = 0; i < S.particles.length; i += 1) {
        var pa = S.particles[i];
        if (pa.life * 3 < pa.max && (pa.life & 1)) continue;
        px(g, pa.x, pa.y, pa.c);
      }
      lightMap(g);
      /* 危险物与预警层自发光：画在光照之后，暗处也必须看得清（公平性） */
      S.hazards.forEach(function (hz) {
        if (hz.t < hz.tele) return;
        if (hz.kind === "flame") {
          ring(g, hz.x, hz.y, hz.r, PAL.fireD, false, 0);
          g.drawImage(sprite("flame"), Math.round(hz.x - 4), Math.round(hz.y - 11));
          return;
        }
        var sp = beamSpan(hz), bx0 = Math.max(FL.x0, Math.round(sp.x0)), bx1 = Math.min(FL.x1, Math.round(sp.x1));
        if (bx1 <= bx0) return;
        g.fillStyle = PAL.beamD; g.fillRect(bx0, Math.round(hz.y - hz.h / 2), bx1 - bx0, hz.h);
        g.fillStyle = PAL.beamM; g.fillRect(bx0, Math.round(hz.y - hz.h / 2) + 2, bx1 - bx0, hz.h - 4);
        g.fillStyle = PAL.beamL; g.fillRect(bx0, Math.round(hz.y) - 1, bx1 - bx0, 2);
      });
      S.hazards.forEach(function (hz) {
        if (hz.t >= hz.tele) return;
        if (hz.kind === "flame") {
          ring(g, hz.x, hz.y, hz.r, PAL.warn, true, Math.floor(f / 4));
          ring(g, hz.x, hz.y, Math.max(1, hz.r * hz.t / hz.tele), PAL.warnD, false, 0);
          var fall = hz.tele - hz.t;
          if (fall <= 12) g.drawImage(sprite("flame"), Math.round(hz.x - 4), Math.round(hz.y - 11 - fall * 9));
          return;
        }
        var y0 = Math.round(hz.y - hz.h / 2), y1 = Math.round(hz.y + hz.h / 2);
        for (var x = FL.x0; x < FL.x1; x += 1) {
          if (((x + Math.floor(f / 3)) % 6) < 3) { px(g, x, y0, PAL.warn); px(g, x, y1, PAL.warn); }
        }
        var ex = hz.dir > 0 ? FL.x0 + 2 : FL.x1 - 6;
        if (Math.floor(f / 6) % 2 === 0) {
          for (var k = 0; k < 3; k += 1) { px(g, ex + (hz.dir > 0 ? k : 2 - k), hz.y - 2 + k, PAL.warn); px(g, ex + (hz.dir > 0 ? k : 2 - k), hz.y + 2 - k, PAL.warn); }
        }
      });
      for (i = 0; i < LIVES; i += 1) {
        g.globalAlpha = i < S.lives ? 1 : 0.25;
        g.drawImage(sprite("heart"), 6 + i * 9, 6);
      }
      g.globalAlpha = 1;
      g.fillStyle = PAL.out; g.fillRect(6, 15, 26, 3);
      g.fillStyle = p.dashCd === 0 ? PAL.cloakL : PAL.cloakD; g.fillRect(7, 16, Math.round(24 * (1 - p.dashCd / DASH_CD)), 1);
      g.drawImage(sprite("firefly"), Math.round(W / 2 - 16), 6);
      digits(g, S.score + "/" + GOAL, Math.round(W / 2 - 9), 6, PAL.gold);
      var left = Math.ceil(Math.max(0, ROUND_FRAMES - playFrames()) / 60);
      digits(g, String(left), W - 8 - String(left).length * 4, 6, left <= 10 ? PAL.heartL : PAL.ui);
      if (p.hitFlash > 0) {
        g.fillStyle = PAL.heartD;
        g.fillRect(0, 0, W, 1); g.fillRect(0, H - 1, W, 1); g.fillRect(0, 0, 1, H); g.fillRect(W - 1, 0, 1, H);
      }
      if (S.mode === "result") {
        var bw = 140, bh = 84, bx = Math.round(W / 2 - bw / 2), by = Math.round(H / 2 - bh / 2) - 2;
        g.fillStyle = PAL.out; g.fillRect(bx - 1, by - 1, bw + 2, bh + 2);
        g.fillStyle = PAL.panel; g.fillRect(bx, by, bw, bh);
        g.fillStyle = PAL.panelL; g.fillRect(bx, by, bw, 1); g.fillRect(bx, by, 1, bh);
        var b = resultButton();
        g.fillStyle = PAL.out; g.fillRect(b.x - 1, b.y - 1, b.w + 2, b.h + 2);
        g.fillStyle = PAL.cloakD; g.fillRect(b.x, b.y, b.w, b.h);
        g.fillStyle = PAL.cloakM; g.fillRect(b.x, b.y, b.w, 1);
      }
    }
    function drawOverlay(ctx, s) {
      var cx = W * s / 2;
      ctx.save();
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      var sans = '"PingFang SC","Microsoft YaHei","Noto Sans SC",system-ui,sans-serif';
      if (S.mode === "title") {
        ctx.fillStyle = "rgba(7,8,15,0.55)";
        ctx.fillRect(0, H * s * 0.30, W * s, H * s * 0.40);
        ctx.fillStyle = PAL.gold;
        ctx.font = "800 " + Math.round(20 * s) + "px " + sans;
        ctx.fillText(S.settlementSkipped ? "（结算页未显示）" : "萤火回廊", cx, H * s * 0.42);
        ctx.fillStyle = PAL.ui;
        ctx.font = "600 " + Math.max(12, Math.round(7 * s)) + "px " + sans;
        ctx.fillText("方向键 / WASD 移动 · 空格冲刺 · 回车或轻触开始", cx, H * s * 0.58);
      } else if (S.mode === "result") {
        var title = S.result === "win" ? "萤火集齐" : (S.result === "timeout" ? "时间到" : "灯火熄灭");
        ctx.fillStyle = S.result === "win" ? PAL.gold : PAL.heartL;
        ctx.font = "800 " + Math.round(12 * s) + "px " + sans;
        ctx.fillText(title, cx, H * s * 0.36);
        ctx.fillStyle = PAL.ui;
        ctx.font = "600 " + Math.max(12, Math.round(6 * s)) + "px " + sans;
        ctx.fillText("萤火 " + S.score + " / " + GOAL + " · 存活 " + Math.round(playFrames() / 60) + " 秒", cx, H * s * 0.50);
        var b = resultButton();
        ctx.font = "700 " + Math.max(12, Math.round(7 * s)) + "px " + sans;
        ctx.fillText(b.label, (b.x + b.w / 2) * s, (b.y + b.h / 2) * s);
      } else if (S.paused) {
        ctx.fillStyle = PAL.ui;
        ctx.font = "800 " + Math.round(12 * s) + "px " + sans;
        ctx.fillText("暂停", cx, H * s / 2);
      }
      ctx.restore();
    }
    function render(ctx, scale) {
      if (!ctx || !ensureRender()) return false;
      var s = scale >= 1 ? Math.floor(scale) : (scale > 0 ? scale : 1);
      drawScene();
      ctx.imageSmoothingEnabled = false;
      ctx.drawImage(R.buf, 0, 0, W * s, H * s);
      drawOverlay(ctx, s);
      return true;
    }

    var game = {
      w: W, h: H, input: input,
      step: step,
      render: render,
      metrics: metrics,
      textState: textState,
      renderGameToText: textState,
      snapshot: snapshot,
      resultButton: resultButton,
      start: function () { startRound(); return snapshot(); },
      reset: function (seed) {
        if (seed !== undefined) baseSeed = Math.floor(Number(seed)) >>> 0;
        roundIndex = 0;
        queue = [];
        acc = 0;
        newRound(baseSeed, autoStart);
        return snapshot();
      },
      activate: function () { active = game; return game; },
      injectors: function () { return Object.assign({}, inj); },
      /* 作弊接口：任何调用都会把本局标记为 tainted，取证无效（违反真实输入铁律） */
      debug: {
        setInvincible: function (v) { S.tainted = true; S.invincible = !!v; },
        teleport: function (x, y) { S.tainted = true; S.player.x = clamp(Number(x), FL.x0, FL.x1); S.player.y = clamp(Number(y), FL.y0, FL.y1); },
        fastForward: function (n) { S.tainted = true; for (var i = 0; i < Math.max(0, n | 0); i += 1) tick(); }
      }
    };
    Object.defineProperty(game, "frame", { get: function () { return S.frame; } });
    Object.defineProperty(game, "mode", { get: function () { return S.mode; } });
    if (o.activate !== false) active = game;
    return game;
  }

  var IDLE_SNAPSHOT = Object.freeze({ started: false, gameOver: false, result: null, score: 0, isMuted: false, mode: "none", hp: 0, frame: 0, seed: 0, round: 0, paused: false, tainted: false, settlementShown: false });

  global.FireflyCorridor = {
    version: "1.0.0",
    create: create,
    injectorKeys: INJECTOR_KEYS.slice(),
    constants: { goal: GOAL, lives: LIVES, roundFrames: ROUND_FRAMES, reactFrames: REACT_FRAMES, speed: SPEED, telegraph: TELE, telegraphShort: TELE_SHORT },
    active: function () { return active; },
    setActive: function (g) { active = g || null; return active; },
    mulberry32: mulberry32
  };
  global.render_game_to_text = function () {
    return active ? active.textState() : JSON.stringify({ game: "firefly-corridor", mode: "none", entities: [], warnings: [] });
  };
  try {
    Object.defineProperty(global, "__GAME_STATE__", {
      configurable: true,
      enumerable: false,
      get: function () { return active ? active.snapshot() : IDLE_SNAPSHOT; },
      set: function () { /* 只读镜像：忽略任何写入 */ }
    });
  } catch (e) { /* 宿主不允许定义访问器时跳过 */ }
  if (typeof module !== "undefined" && module.exports) module.exports = global.FireflyCorridor;
})(typeof window !== "undefined" ? window : globalThis);
