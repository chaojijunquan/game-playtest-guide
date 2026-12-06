/* tab_steam.js — 页签 ⑦ Steam ST1–ST12 检查单。
 * 逐项判定只调 PlaytestSteam.check（阈值与 PlaytestCore 判闸同源：platform_extras.thresholds），
 * 控件只改一份紧凑表单，再生成 payload.steam_evidence / payload.stage / payload.veto 写回 LabState，判定栏与页签 ④ 同步。
 * 不使用任何平台商标图形；预览全部是原创程序化像素画。零依赖 / file:// 可用。
 */
(function (global) {
  "use strict";

  if (!global.PlaytestTabs || !global.LabUI || !global.LabState) return;
  var UI = global.LabUI;
  var LS = global.LabState;
  var doc = global.document;
  var R = global.PLAYTEST_RULES || {};
  var ST_IDS = ["ST1", "ST2", "ST3", "ST4", "ST5", "ST6", "ST7", "ST8", "ST9", "ST10", "ST11", "ST12"];
  var ST_LABEL = {
    ST1: "安装启动退出与覆盖层", ST2: "性能与帧时间", ST3: "1280×800 文字可读", ST4: "键鼠与手柄输入", ST5: "真人 5 小时试玩",
    ST6: "前 2 小时留存", ST7: "Demo 合规与时长", ST8: "胶囊与库资产", ST9: "语言与本地化", ST10: "内容调查与 AI 披露",
    ST11: "系统需求与构建号", ST12: "存档与云存档"
  };
  var VETOES = [
    ["ai_disclosure_missing_or_false", "07 AI 披露缺失或不实"], ["capsule_disallowed_content", "08 胶囊违规内容"],
    ["screenshots_or_trailer_invalid", "09 截图或预告片无效"], ["store_build_mismatch", "10 商店页与构建不符"],
    ["install_launch_exit_fail", "11 安装 / 启动 / 退出失败"], ["review_prompt_ads_paid_demo", "12 索评、广告或付费 Demo"],
    ["blockchain_or_unlicensed_assets", "13 区块链或未授权素材"], ["input_incomplete", "14 输入支持不完整"],
    ["first_2h_softlock_or_retention_fail", "15 前 2 小时软锁或留存失败"]
  ];
  var BUILD_ID = "build-r3";

  function clone(v) { return JSON.parse(JSON.stringify(v)); }
  function el(tag, attrs, kids) { return UI.el(tag, attrs, kids); }
  function fmt(v, d) { return UI.fmt(v, d === undefined ? 1 : d); }
  function badge(status, text) { var b = UI.statusBadge(status); if (text) b.lastChild.textContent = text; return b; }
  function thresholds(stage) {
    var key = stage === "S2" ? "steam_release" : "steam_demo";
    var p = R.platforms && R.platforms[key];
    return (p && p.platform_extras && p.platform_extras.thresholds) || (R.steam && R.steam.thresholds) || {};
  }
  function combine(list) {
    var s = list.filter(function (x) { return x !== "not_applicable"; });
    if (!s.length) return "not_applicable";
    if (s.indexOf("fail") >= 0) return "fail";
    if (s.indexOf("untested") >= 0) return "untested";
    if (s.indexOf("warning") >= 0) return "warning";
    return "pass";
  }

  /* ---------- 紧凑表单 → steam_evidence ---------- */
  function readyForm(stage) {
    return {
      stage: stage,
      st1: { runs: 10, overlay: "ok" }, st2: { fps: 72, p95: 16.4, deckFps: 45 }, st3: { px: 14 },
      st4: { kbm: true, pad: true, text: "na" }, st5: { testers: 3, median: 4.7 }, st6: { testers: 4, rate: 75 },
      st7: { testers: 4, median: 42, ok: true }, st8: { assets: true, textViolation: false, safeArea: true, heroText: false },
      st9: { langs: "both" }, st10: { mature: "no", matureDone: true, access: true, ai: "none" }, st11: { filled: true },
      st12: { local: true, cloud: true, sync: true },
      veto: VETOES.reduce(function (o, v) { o[v[0]] = "clear"; return o; }, {})
    };
  }
  function buildEvidence(f) {
    var b = { build_id: f.st11.filled ? BUILD_ID : "", min_spec: f.st11.filled ? "Windows 10 x64 · 四核 3.0GHz · 8GB · 2GB 显存" : "",
      launched_via_steam_5min: true, menu_exit_ok: true, third_party_installer: false, redistributables_ok: true, clean_install_win64_ok: true,
      crash_count: 0, error_count: 0, platforms: ["windows_x64"], clean_install_runs: f.st1.runs,
      min_spec_fps_avg_1080p: f.st2.fps, min_spec_p95_frame_ms: f.st2.p95, local_save_ok: f.st12.local, steam_cloud_declared: f.st12.cloud };
    if (f.st1.overlay === "ok") b.steam_overlay_ok = true;
    else if (f.st1.overlay === "note") { b.steam_overlay_ok = false; b.steam_overlay_note = "Demo 用自研全屏模式，覆盖层暂不可用；正式版改回系统窗口模式修复"; }
    else if (f.st1.overlay === "nonote") b.steam_overlay_ok = false;
    if (f.st12.cloud) b.steam_cloud_sync_ok = f.st12.sync;
    if (f.st9.langs === "both") { b.languages_listed = ["english", "schinese"]; b.languages_in_build = ["english", "schinese"]; }
    else if (f.st9.langs === "zh") { b.languages_listed = ["schinese"]; b.languages_in_build = ["schinese"]; }
    var input = { kbm_full: f.st4.kbm, kbm_rebinding: f.st4.kbm, controller_full: f.st4.pad, controller_default_config_all_content: f.st4.pad,
      glyphs_match_device: f.st4.pad, deck: { declared: true, fps_800p: f.st2.deckFps, no_unsupported_warning: true, min_text_px_1280x800: f.st3.px } };
    if (f.st4.text === "na") input.gamepad_text_input_ok = "n/a";
    else if (f.st4.text === "ok") input.gamepad_text_input_ok = true;
    else if (f.st4.text === "fail") input.gamepad_text_input_ok = false;
    var testers5 = [];
    for (var i = 0; i < f.st5.testers; i += 1) {
      testers5.push({ tester_id: "tester-0" + (i + 1), recording_path: "rec/tester-0" + (i + 1) + "-5h.webm", log_path: "runs/tester-0" + (i + 1) + ".jsonl",
        build_id: BUILD_ID, hours_played: 5.2, finished: true, last_new_content_at_h: Math.round((f.st5.median + (i - (f.st5.testers - 1) / 2) * 0.1) * 100) / 100 });
    }
    var testers6 = [];
    var keep = Math.round(f.st6.testers * f.st6.rate / 100);
    for (var j = 0; j < f.st6.testers; j += 1) {
      testers6.push({ tester_id: "tester-1" + (j + 1), recording_path: "demo://rec/tester-1" + (j + 1) + "-2h.mp4", continue_at_2h: j < keep, softlock: false, save_loss: false });
    }
    var demo = f.st7.ok ? { is_free: true, has_iap: false, has_ads: false, asks_for_review: false, capsule_marked_demo: true, is_part_of_full_game: true, ends_with_hook: true }
      : { is_free: true, has_iap: false, has_ads: false, asks_for_review: true, capsule_marked_demo: false, is_part_of_full_game: true, ends_with_hook: true };
    demo.tester_count = f.st7.testers;
    demo.median_playtime_min = f.st7.median;
    var survey = { general_done: true, mature_done: f.st10.matureDone };
    if (f.st10.mature === "no") survey.has_mature_content = false;
    else if (f.st10.mature === "yes") { survey.has_mature_content = true; if (f.st10.access) survey.reviewer_access_path = "设置 → 内容选项 → 解锁成人内容（审核账号已开）"; }
    var ai = { uses_live_generated_ai: false, ledger_path: "evidence/ai-ledger.md", ledger_matches_survey: true, watermark_or_prompt_residue: false, rights_cleared: true };
    if (f.st10.ai === "none") ai.uses_pregenerated_ai = false;
    else if (f.st10.ai === "disclosed") { ai.uses_pregenerated_ai = true; ai.survey_pregenerated_checked = true; ai.survey_description = "部分背景纹理由工具预生成后人工重绘"; }
    else { ai.uses_pregenerated_ai = true; ai.survey_pregenerated_checked = false; }
    var assets = {};
    if (f.st8.assets) {
      var spec = (R.steam && R.steam.assets) || {};
      function cap(dim, extra) { return Object.assign({ present: true, width: dim[0], height: dim[1], text_violation: f.st8.textViolation, pg13_ok: true }, extra || {}); }
      assets = { header_capsule: cap(spec.header_capsule), small_capsule: cap(spec.small_capsule, { capsule_small_120x45_legible: true }), main_capsule: cap(spec.main_capsule),
        vertical_capsule: cap(spec.vertical_capsule), library_capsule: cap([600, 900]), library_header: cap(spec.header_capsule),
        library_hero: cap(spec.library_hero, { safe_area_ok: f.st8.safeArea, text_violation: !!f.st8.heroText }), library_logo: { present: true, has_alpha: true, width: 1280, height: 520 },
        screenshots: { count: 6, min_width: 1920, min_height: 1080, all_gameplay: true, all_ages_count: 5 },
        trailer: { present: true, gameplay_first: true, width: 1920, height: 1080, fps: 60, bitrate_kbps: 8000, container: "mp4", audio_khz: 48 },
        tags_count: 8, english_text_filled: true, description_matches_build: true };
    }
    var ev = { build: b, input: input, demo: demo, content_survey: survey, ai_disclosure: ai, store_assets: assets };
    if (testers5.length) ev.playtest_5h = { testers: testers5 };
    if (testers6.length) ev.retention_2h = { testers: testers6 };
    return ev;
  }

  var F = readyForm("S1");
  var V = null;
  function save() { LS.set("tabs.steam", clone(F)); }
  function restore() { var s = LS.get("tabs.steam"); if (s && typeof s === "object" && s.st1) F = Object.assign(readyForm(s.stage || "S1"), clone(s)); }
  function writePayload() {
    var p = clone(LS.get("payload") || {});
    p.stage = F.stage;
    p.steam_evidence = buildEvidence(F);
    var veto = Object.assign({}, p.veto || {});
    VETOES.forEach(function (v) { var st = F.veto[v[0]]; if (st === "hit") veto[v[0]] = true; else if (st === "clear") veto[v[0]] = false; else delete veto[v[0]]; });
    if (Object.keys(veto).length) p.veto = veto; else delete p.veto;
    LS.set({ payload: p });
  }
  function change(fn) { fn(F); save(); writePayload(); }

  /* ---------- 判定 ---------- */
  function judge() {
    var PSt = global.PlaytestSteam;
    if (!PSt) return null;
    var res = PSt.check(F.stage, buildEvidence(F), null, R, thresholds(F.stage));
    var rows = {};
    ST_IDS.forEach(function (id) {
      var main = res.checks.filter(function (c) { return c.id === "steam_" + id.toLowerCase(); })[0];
      var subs = res.checks.filter(function (c) { return c.id.indexOf("steam_" + id.toLowerCase() + "_") === 0; });
      rows[id] = { status: main ? main.status : "not_applicable", detail: main ? main.detail : "", subs: subs };
    });
    var vetoRows = VETOES.map(function (v) { var st = F.veto[v[0]]; return { key: v[0], label: v[1], status: st === "hit" ? "fail" : (st === "clear" ? "pass" : "untested") }; });
    var all = ST_IDS.map(function (id) { return rows[id].status; }).concat(vetoRows.map(function (v) { return v.status; }));
    var blocking = [];
    ST_IDS.forEach(function (id) { var r = rows[id]; if (r.status === "fail" || r.status === "untested") blocking.push(id + " " + ST_LABEL[id] + "：" + r.detail); });
    vetoRows.forEach(function (v) { if (v.status === "fail") blocking.push("否决 " + v.label + "：命中"); else if (v.status === "untested") blocking.push("否决 " + v.label + "：未查"); });
    return { rows: rows, vetoRows: vetoRows, overall: combine(all), blocking: blocking, applicability: res.applicability };
  }

  /* ---------- 原创像素预览 ---------- */
  function paintScene(ctx, w, h, unit, bare) {
    var u = Math.max(1, unit);
    ctx.fillStyle = "#0b0d1c"; ctx.fillRect(0, 0, w, h);
    for (var y = 0; y < h * 0.3; y += 4 * u) for (var x = (y / (4 * u)) % 2 ? 4 * u : 0; x < w; x += 8 * u) { ctx.fillStyle = "#151a34"; ctx.fillRect(x + u, y + u, 7 * u, 3 * u); }
    ctx.fillStyle = "#1a1f3e"; ctx.fillRect(0, h * 0.3, w, h * 0.7);
    for (var ty = h * 0.3; ty < h; ty += 8 * u) for (var tx = 0; tx < w; tx += 8 * u) { ctx.fillStyle = "#232a52"; ctx.fillRect(tx, ty, 8 * u, u); ctx.fillRect(tx, ty, u, 8 * u); }
    var g = ctx.createRadialGradient(w * 0.32, h * 0.6, 2, w * 0.32, h * 0.6, h * 0.55);
    g.addColorStop(0, "rgba(245,204,106,0.35)"); g.addColorStop(1, "rgba(245,204,106,0)");
    ctx.fillStyle = g; ctx.fillRect(0, 0, w, h);
    var px = w * 0.28, py = h * 0.45, s = Math.max(1, Math.round(h / 40));
    if (bare) return;
    ctx.fillStyle = "#07080f"; ctx.fillRect(px - s, py - s, 8 * s, 12 * s);
    ctx.fillStyle = "#2e8590"; ctx.fillRect(px, py, 6 * s, 10 * s);
    ctx.fillStyle = "#68cfc9"; ctx.fillRect(px, py, 2 * s, 6 * s);
    ctx.fillStyle = "#f5cc6a"; ctx.fillRect(px + 7 * s, py + 5 * s, 2 * s, 2 * s);
    [[0.55, 0.4], [0.7, 0.62], [0.82, 0.35], [0.45, 0.75]].forEach(function (f) { ctx.fillStyle = "#fff8d6"; ctx.fillRect(w * f[0], h * f[1], s, s); ctx.fillStyle = "rgba(245,204,106,0.5)"; ctx.fillRect(w * f[0] - s, h * f[1] - s, 3 * s, 3 * s); });
  }
  var HERO_SPR = ["..oooo..", ".oLLMMo.", "oLMssMDo", "oMseSMDo", "oMMMMMDo", "oLMMMMDo", "oMMMMDDo", ".oDDDDo.", ".oSo.oSo"];
  var HERO_PAL = { o: "#07080f", L: "#68cfc9", M: "#2e8590", D: "#1d4f5a", s: "#e9c9a4", S: "#b98e6c", e: "#07080f" };
  function drawSubject(ctx, x, y, u) {
    var g = ctx.createRadialGradient(x + 9 * u, y + 4 * u, 1, x + 9 * u, y + 4 * u, 9 * u);
    g.addColorStop(0, "rgba(245,204,106,0.55)"); g.addColorStop(1, "rgba(245,204,106,0)");
    ctx.fillStyle = g; ctx.fillRect(x - 2 * u, y - 6 * u, 22 * u, 20 * u);
    HERO_SPR.forEach(function (row, yy) {
      for (var xx = 0; xx < row.length; xx += 1) { var c = HERO_PAL[row[xx]]; if (c) { ctx.fillStyle = c; ctx.fillRect(x + xx * u, y + yy * u, u, u); } }
    });
    ctx.fillStyle = "#07080f"; ctx.fillRect(x + 8 * u, y + 3 * u, 3 * u, 4 * u);
    ctx.fillStyle = "#f5cc6a"; ctx.fillRect(x + 8.5 * u, y + 3.5 * u, 2 * u, 3 * u);
    ctx.fillStyle = "#fff3c4"; ctx.fillRect(x + 8.5 * u, y + 3.5 * u, u, u);
    [[13, -3], [16, 2], [-4, -1]].forEach(function (f) { ctx.fillStyle = "#fff8d6"; ctx.fillRect(x + f[0] * u, y + f[1] * u, u, u); });
    ctx.fillStyle = "#ff7a3d"; ctx.fillRect(x + 15 * u, y + 5 * u, 2 * u, 3 * u);
    ctx.fillStyle = "#ffd27a"; ctx.fillRect(x + 15.5 * u, y + 5 * u, u, 2 * u);
  }
  /* 库主视觉只放画面主体，不放任何文字；主体须落在 860×380 安全区内 */
  function drawHero() {
    var c = V.hero, ctx = c.getContext("2d"), w = c.width, h = c.height;
    var t = thresholds(F.stage);
    var hero = t.st8_library_hero_px || [3840, 1240], safe = t.st8_safe_area_px || [860, 380];
    paintScene(ctx, w, h, 1, true);
    var sw = w * safe[0] / hero[0], sh = h * safe[1] / hero[1];
    var sx = (w - sw) / 2, sy = (h - sh) / 2;
    var u = Math.max(2, Math.floor(sh / 13));
    var bw = 20 * u, bh = 13 * u;
    var bx = F.st8.safeArea ? sx + (sw - bw) / 2 + 3 * u : 6, by = F.st8.safeArea ? sy + (sh - bh) / 2 + 4 * u : h - bh - 2;
    drawSubject(ctx, bx, by, u);
    ctx.save();
    ctx.setLineDash([6, 4]); ctx.lineWidth = 2;
    ctx.strokeStyle = "#5ce1e6"; ctx.strokeRect(sx, sy, sw, sh);
    if (!F.st8.safeArea) { ctx.strokeStyle = "#ff6b7a"; ctx.strokeRect(bx - 4 * u, by - 6 * u, bw + 4 * u, bh + 6 * u); }
    if (F.st8.heroText) {
      ctx.setLineDash([]);
      ctx.font = "800 18px \"PingFang SC\",\"Microsoft YaHei\",sans-serif";
      ctx.textBaseline = "middle";
      ctx.lineWidth = 3; ctx.strokeStyle = "#07080f"; ctx.fillStyle = "#ffffff";
      ctx.strokeText("萤火回廊 限时特惠", w - 176, 24); ctx.fillText("萤火回廊 限时特惠", w - 176, 24);
      ctx.setLineDash([4, 3]); ctx.lineWidth = 2; ctx.strokeStyle = "#ff6b7a"; ctx.strokeRect(w - 182, 10, 176, 28);
      ctx.setLineDash([]); ctx.fillStyle = "#ff6b7a"; ctx.fillRect(6, 6, 150, 20);
      ctx.fillStyle = "#ffffff"; ctx.font = "700 12px \"PingFang SC\",\"Microsoft YaHei\",sans-serif"; ctx.fillText("违规：库主视觉含文字", 12, 16);
    }
    ctx.restore();
  }
  function drawCapsule() {
    var c = V.capsule, ctx = c.getContext("2d");
    paintScene(ctx, 120, 45, 1);
    ctx.font = "800 12px \"PingFang SC\",\"Microsoft YaHei\",sans-serif";
    ctx.lineWidth = 3; ctx.strokeStyle = "#07080f"; ctx.fillStyle = "#f5cc6a";
    ctx.strokeText("萤火回廊", 6, 38); ctx.fillText("萤火回廊", 6, 38);
    if (F.st8.textViolation) {
      ctx.fillStyle = "#ff6b7a"; ctx.fillRect(64, 3, 54, 14);
      ctx.fillStyle = "#ffffff"; ctx.font = "700 10px sans-serif"; ctx.fillText("限时 -50%", 67, 13);
    }
  }

  /* ---------- 样式与 DOM ---------- */
  function injectStyle() {
    if (doc.getElementById("tab-steam-style")) return;
    var css = [
      ".sm-rows{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:10px}",
      ".sm-row{border:2px solid var(--line);border-radius:10px;padding:10px 12px;background:var(--panel2);min-width:0}",
      ".sm-row[data-status=not_applicable]{border-style:dashed;opacity:.86}.sm-row[data-status=untested]{background-image:repeating-linear-gradient(45deg,var(--hatch) 0 2px,transparent 2px 9px)}",
      ".sm-row header{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:6px}.sm-row header b{font-size:14px}",
      ".sm-row .ctl{margin:6px 0 0}.sm-row .seg button{font-size:12px;padding:3px 7px}.sm-row .switch{font-size:12px}",
      ".sm-row input[type=number]{width:84px;font:inherit;font-family:var(--font-mono);color:var(--text);background:var(--panel);border:2px solid var(--line);border-radius:6px;padding:2px 6px}",
      ".sm-detail{font-size:12px;color:var(--muted);margin:6px 0 0;word-break:break-word}.sm-subs{display:flex;flex-wrap:wrap;gap:4px;margin-top:6px}",
      ".sm-fields{display:flex;flex-wrap:wrap;gap:6px 12px;align-items:center;font-size:12px}",
      ".sm-deck{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-top:6px}.sm-deck div{border:2px solid var(--line);border-radius:6px;padding:6px;background:#07080f;color:#f3f6ff}",
      ".sm-deck small{display:block;color:#9eb2d4;font-size:12px;margin-bottom:4px}",
      ".sm-hero{display:block;width:100%;max-width:480px;height:auto;border:2px solid var(--line);border-radius:6px;image-rendering:pixelated}",
      ".sm-cap{display:block;width:120px;height:45px;border:2px solid var(--line);border-radius:4px}",
      ".sm-overall{display:flex;flex-wrap:wrap;gap:10px;align-items:center}.sm-overall .badge{font-size:14px;padding:6px 12px}",
      ".sm-block li{margin:3px 0;font-size:13px;word-break:break-word}.sm-veto{display:flex;justify-content:space-between;gap:8px;align-items:center;padding:4px 0;font-size:12px}",
      ".sm-veto .seg button{font-size:12px;padding:2px 6px}.sm-veto>span{flex:1;min-width:0}.sm-veto .ctl{flex:none;margin:0}.sm-veto .seg{flex-wrap:nowrap}",
      ".sm-row .seg[data-cols='2']{display:grid;grid-template-columns:1fr 1fr}.sm-row .seg[data-cols='2'] button{border-left:0;border-top:2px solid var(--line)}",
      ".sm-row .seg[data-cols='2'] button:nth-child(-n+2){border-top:0}.sm-row .seg[data-cols='2'] button:nth-child(even){border-left:2px solid var(--line)}"
    ].join("\n");
    doc.head.appendChild(el("style", { id: "tab-steam-style" }, css));
  }
  function num(id, value, min, max, step, fn) {
    var i = el("input", { type: "number", value: String(value), min: String(min), max: String(max), step: String(step), "data-test": id, "aria-label": id });
    i.addEventListener("change", function () { var v = Number(i.value); if (isFinite(v)) fn(Math.max(min, Math.min(max, v))); });
    return i;
  }
  function segOf(id, opts, value, fn) {
    var s = UI.seg({ options: opts, value: value, testId: id, onChange: fn });
    if (opts.length >= 4) s.querySelector(".seg").setAttribute("data-cols", "2");
    return s;
  }
  function tog(id, label, checked, fn) { return UI.toggle({ label: label, checked: checked, testId: id, onChange: fn }); }
  function rowControls(id) {
    var t = thresholds(F.stage);
    if (id === "ST1") return [el("div", { class: "sm-fields" }, ["干净安装次数（目标 " + t.st1_min_clean_install_runs + "）", num("st1-runs", F.st1.runs, 0, 20, 1, function (v) { change(function (f) { f.st1.runs = v; }); })]),
      segOf("st1-overlay", [{ value: "ok", label: "覆盖层可用" }, { value: "note", label: "不可用 + 说明" }, { value: "nonote", label: "不可用无说明" }, { value: "unknown", label: "未测" }], F.st1.overlay,
        function (v) { change(function (f) { f.st1.overlay = v; }); })];
    if (id === "ST2") return [el("div", { class: "sm-fields" }, ["平均 FPS ≥ " + t.st2_min_fps_avg_1080p, num("st2-fps", F.st2.fps, 0, 240, 1, function (v) { change(function (f) { f.st2.fps = v; }); }),
      "P95 ≤ " + t.st2_max_p95_frame_ms + "ms", num("st2-p95", F.st2.p95, 0, 100, 0.1, function (v) { change(function (f) { f.st2.p95 = v; }); }),
      "Deck 800p ≥ " + t.st2_min_deck_fps_800p, num("st2-deck", F.st2.deckFps, 0, 120, 1, function (v) { change(function (f) { f.st2.deckFps = v; }); })])];
    if (id === "ST3") return [el("div", { class: "sm-fields" }, ["实测最小字高 px", num("st3-px", F.st3.px, 4, 32, 1, function (v) { change(function (f) { f.st3.px = v; }); })]),
      el("div", { class: "sm-deck", "data-test": "st3-preview" }, [
        el("div", null, [el("small", null, "12px · 规则下限（1280×800）"), el("span", { style: "font-size:12px" }, "萤火 7 / 15 · 存活 31 秒 · 冲刺就绪")]),
        el("div", null, [el("small", null, "9px · 官方最低"), el("span", { style: "font-size:9px" }, "萤火 7 / 15 · 存活 31 秒 · 冲刺就绪")])])];
    if (id === "ST4") return [el("div", { class: "sm-fields" }, [tog("st4-kbm", "键鼠全程可玩 + 改键", F.st4.kbm, function (v) { change(function (f) { f.st4.kbm = v; }); }),
      tog("st4-pad", "手柄全程 + 默认配置 + 图标切换", F.st4.pad, function (v) { change(function (f) { f.st4.pad = v; }); })]),
      segOf("st4-text", [{ value: "na", label: "无文字输入 n/a" }, { value: "ok", label: "手柄文字输入通过" }, { value: "fail", label: "不通过" }, { value: "unknown", label: "未测" }], F.st4.text,
        function (v) { change(function (f) { f.st4.text = v; }); })];
    if (id === "ST5") return [el("div", { class: "sm-fields" }, ["独立测试者（各满 5 小时、带录像与日志）", num("st5-testers", F.st5.testers, 0, 6, 1, function (v) { change(function (f) { f.st5.testers = v; }); }),
      "最后新内容中位 h（≥ " + t.st5_min_median_h + "）", num("st5-median", F.st5.median, 0, 10, 0.1, function (v) { change(function (f) { f.st5.median = v; }); })]),
      el("p", { class: "sm-detail" }, "每人须有独立 tester_id、录像路径、日志路径，且构建号与送审构建一致；同一人重复不计。")];
    if (id === "ST6") return [el("div", { class: "sm-fields" }, ["独立测试者（≥ " + t.st6_min_testers + "）", num("st6-testers", F.st6.testers, 0, 10, 1, function (v) { change(function (f) { f.st6.testers = v; }); }),
      "愿意继续 %（≥ " + Math.round(t.st6_min_rate * 100) + "）", num("st6-rate", F.st6.rate, 0, 100, 5, function (v) { change(function (f) { f.st6.rate = v; }); })])];
    if (id === "ST7") return [el("div", { class: "sm-fields" }, ["测试者（≥ " + t.st7_min_testers + "）", num("st7-testers", F.st7.testers, 0, 10, 1, function (v) { change(function (f) { f.st7.testers = v; }); }),
      "中位分钟（" + (t.st7_range_min || []).join("–") + "）", num("st7-median", F.st7.median, 0, 180, 1, function (v) { change(function (f) { f.st7.median = v; }); }),
      tog("st7-ok", "免费、无内购广告、不索评、标明 Demo", F.st7.ok, function (v) { change(function (f) { f.st7.ok = v; }); })])];
    if (id === "ST8") {
      V.hero = el("canvas", { class: "sm-hero", width: "480", height: "155", "data-test": "st8-hero", "aria-label": "库主视觉 3840×1240 比例预览与 860×380 安全区" });
      V.capsule = el("canvas", { class: "sm-cap", width: "120", height: "45", "data-test": "st8-capsule", "aria-label": "小胶囊 120×45 真实尺寸预览" });
      return [el("div", { class: "sm-fields" }, [tog("st8-assets", "胶囊、库资产、截图、预告片齐全且尺寸正确", F.st8.assets, function (v) { change(function (f) { f.st8.assets = v; }); }),
        tog("st8-text", "胶囊含违规促销文字", F.st8.textViolation, function (v) { change(function (f) { f.st8.textViolation = v; }); }),
        tog("st8-safe", "主视觉主体在 860×380 安全区内", F.st8.safeArea, function (v) { change(function (f) { f.st8.safeArea = v; }); }),
        tog("st8-herotext", "库主视觉含文字（反例）", !!F.st8.heroText, function (v) { change(function (f) { f.st8.heroText = v; f.veto.capsule_disallowed_content = v ? "hit" : "clear"; }); })]),
        V.hero, el("div", { class: "sm-fields", style: "margin-top:6px" }, [V.capsule, el("span", { class: "sm-detail" }, "库主视觉不得含任何文字（Logo 只放在小胶囊与库 Logo 资产里）；青色虚线为 860×380 安全区；右侧 120×45 小胶囊为真实像素，Logo 必须一眼可读。")])];
    }
    if (id === "ST9") return [segOf("st9-langs", [{ value: "both", label: "英文 + 简中（商店与构建一致）" }, { value: "zh", label: "只有简中" }, { value: "unknown", label: "未测" }], F.st9.langs,
      function (v) { change(function (f) { f.st9.langs = v; }); })];
    if (id === "ST10") return [segOf("st10-mature", [{ value: "null", label: "成人内容未申报（null）" }, { value: "no", label: "无成人内容" }, { value: "yes", label: "有成人内容" }], F.st10.mature,
      function (v) { change(function (f) { f.st10.mature = v; }); }),
      el("div", { class: "sm-fields" }, [tog("st10-done", "mature_done 已填", F.st10.matureDone, function (v) { change(function (f) { f.st10.matureDone = v; }); }),
        tog("st10-access", "审核访问路径已写", F.st10.access, function (v) { change(function (f) { f.st10.access = v; }); })]),
      segOf("st10-ai", [{ value: "none", label: "未用预生成 AI" }, { value: "disclosed", label: "用了且已披露" }, { value: "undisclosed", label: "用了未披露" }], F.st10.ai,
        function (v) { change(function (f) { f.st10.ai = v; }); })];
    if (id === "ST11") return [tog("st11-filled", "最低配置与构建号已填写", F.st11.filled, function (v) { change(function (f) { f.st11.filled = v; }); })];
    return [el("div", { class: "sm-fields" }, [tog("st12-local", "强退不丢本地存档", F.st12.local, function (v) { change(function (f) { f.st12.local = v; }); }),
      tog("st12-cloud", "声明 Steam Cloud", F.st12.cloud, function (v) { change(function (f) { f.st12.cloud = v; }); }),
      tog("st12-sync", "两机云同步通过", F.st12.sync, function (v) { change(function (f) { f.st12.sync = v; }); })])];
  }

  function buildControls(host) {
    V.stage = UI.seg({ label: "档位", options: [{ value: "S0", label: "S0 商店页" }, { value: "S1", label: "S1 Demo / Next Fest" }, { value: "S2", label: "S2 正式发售" }], value: F.stage, testId: "steam-stage",
      onChange: function (v) { F.stage = v; save(); rebuildRows(); writePayload(); } });
    host.appendChild(UI.card({ title: "Steam 档位", subtitle: "切档后适用矩阵实时变化：「— 不适用」是虚线框，「未测」是斜线底，两者绝不混用。写入 Steam 证据即进入严格取证。", body: V.stage }));
    V.vetos = {};
    var rows = VETOES.map(function (v) {
      var s = UI.seg({ options: [{ value: "unset", label: "未查" }, { value: "clear", label: "无问题" }, { value: "hit", label: "命中" }], value: F.veto[v[0]] || "unset", testId: "steam-veto-" + v[0],
        onChange: function (x) { change(function (f) { f.veto[v[0]] = x; }); } });
      V.vetos[v[0]] = s;
      return el("div", { class: "sm-veto" }, [el("span", null, v[1]), s]);
    });
    host.appendChild(UI.card({ title: "否决项 07–15", subtitle: "命中即一票否决；未查记未测，同样阻断放行。", body: rows, testId: "steam-vetoes" }));
  }
  function buildStage(host) {
    host.appendChild(el("div", { class: "tabpanel-head" }, [el("h2", null, "⑦ Steam ST1–ST12 检查单"),
      el("p", null, "逐项判定全部来自 PlaytestSteam；平台徽章一律纯文字，预览图都是原创程序化像素画。")]));
    V.overall = el("span", { class: "badge", "data-test": "steam-overall", "data-status": "untested" }, "");
    V.gate = el("span", { class: "badge", "data-test": "steam-gate", "data-status": "untested" }, "");
    V.block = el("ol", { class: "sm-block", "data-test": "steam-blocking" });
    V.sync = el("span", { class: "card-sub", "data-test": "steam-sync", style: "margin:0" }, "");
    V.syncBtn = el("button", { type: "button", class: "btn", "data-test": "steam-write" }, [UI.icon("flag"), "写入算分台"]);
    V.syncBtn.addEventListener("click", function () { writePayload(); });
    host.appendChild(UI.card({ title: "检查单总状态", body: [el("div", { class: "sm-overall" }, [el("span", null, "ST1–ST12 + 否决 07–15"), V.overall, el("span", null, "含分数的平台判闸"), V.gate]),
      el("div", { class: "sm-overall", style: "margin-top:8px" }, [V.sync, V.syncBtn]),
      el("h3", { style: "margin:12px 0 4px" }, "阻断原因（只列不通过与未测，警告与不适用不混入）"), V.block] }));
    V.rows = el("div", { class: "sm-rows", "data-test": "steam-rows" });
    host.appendChild(V.rows);
    host.appendChild(UI.card({ body: UI.copyBox({ label: "等价 CLI 命令", testId: "steam-cli",
      text: "python -B tools/playtest_eval_cli.py gate metrics.json merged.json gate.json --config configs/art-first-steam-release.yaml --steam-evidence steam.json" }) }));
  }
  function rebuildRows() {
    if (!V) return;
    V.rows.textContent = "";
    V.rowEls = {};
    ST_IDS.forEach(function (id) {
      var st = UI.statusBadge("untested");
      var detail = el("p", { class: "sm-detail" }, "");
      var subs = el("div", { class: "sm-subs" });
      var row = el("section", { class: "sm-row", "data-test": "st-" + id, "data-status": "untested" },
        [el("header", null, [el("b", null, id + " · " + ST_LABEL[id]), st])].concat(rowControls(id), [subs, detail]));
      V.rowEls[id] = { row: row, badge: st, detail: detail, subs: subs };
      V.rows.appendChild(row);
    });
  }
  function renderAll() {
    if (!V) return;
    var j = judge();
    if (!j) return;
    V.stage.setValue(F.stage);
    VETOES.forEach(function (v) { V.vetos[v[0]].setValue(F.veto[v[0]] || "unset"); });
    ST_IDS.forEach(function (id) {
      var r = j.rows[id], e = V.rowEls[id];
      e.row.setAttribute("data-status", r.status);
      UI.setBadge(e.badge, r.status);
      e.detail.textContent = r.status === "not_applicable" ? "— 不适用：" + F.stage + " 档不查 " + id : r.detail;
      e.subs.textContent = "";
      r.subs.forEach(function (s) { e.subs.appendChild(badge(s.status, s.label.replace("Steam " + id + " ", "") + " · " + UI.statusMeta[s.status].label)); });
    });
    V.overall.setAttribute("data-status", j.overall);
    V.overall.textContent = "";
    V.overall.appendChild(UI.icon(UI.statusMeta[j.overall].icon, "ic-sm"));
    V.overall.appendChild(doc.createTextNode(F.stage + " 检查单 · " + UI.statusMeta[j.overall].label));
    var res = LS.get("result");
    var gk = F.stage === "S2" ? "steam_release" : "steam_demo";
    var g = res && res.gates ? res.gates[gk] : null;
    UI.setBadge(V.gate, g ? g.status : "untested", gk === "steam_release" ? "Steam·正式" : "Steam·Demo");
    var written = !!(LS.get("payload") || {}).steam_evidence;
    V.sync.textContent = written ? "检查单已写入算分负载（" + ((LS.get("payload") || {}).stage || F.stage) + "），判定栏与页签 ④ 已同步。" : "检查单尚未写入算分负载：改任一项、点预设或点右侧按钮即写入。";
    V.sync.setAttribute("data-written", String(written));
    V.block.textContent = "";
    if (!j.blocking.length) V.block.appendChild(el("li", null, "无阻断：检查单全部通过（警告项仍需在送审说明里写清）。"));
    j.blocking.forEach(function (b) { V.block.appendChild(el("li", null, b)); });
    if (V.hero) drawHero();
    if (V.capsule) drawCapsule();
  }

  function preset(label, form) {
    return { label: label, apply: function () { F = form(); save(); writePayload(); rebuildRows(); renderAll(); } };
  }
  var PRESETS = {
    "s1-demo-overlay-warn": preset("S1 Demo · 覆盖层警告", function () { var f = readyForm("S1"); f.st1.overlay = "note"; return f; }),
    "s2-untested": preset("S2 · 真人证据未测", function () {
      var f = readyForm("S2"); f.st5.testers = 0; f.st6.testers = 0;
      VETOES.forEach(function (v) { f.veto[v[0]] = "unset"; });
      return f;
    }),
    "s2-ready": preset("S2 · 检查单全绿", function () { return readyForm("S2"); })
  };

  global.PlaytestTabs.register("steam", {
    presets: PRESETS,
    mount: function (ctx) {
      injectStyle();
      restore();
      V = {};
      buildControls(ctx.controls);
      buildStage(ctx.stage);
      rebuildRows();
      renderAll();
    },
    unmount: function () { V = null; },
    onState: function (state, changed) {
      if (!V) return;
      if (changed.indexOf("payload") >= 0 || changed.indexOf("result") >= 0) renderAll();
    }
  });
  global.PlaytestSteamTab = { buildEvidence: buildEvidence, readyForm: readyForm, judge: function () { return judge(); } };
})(typeof window !== "undefined" ? window : globalThis);
