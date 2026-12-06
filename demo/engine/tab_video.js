/* tab_video.js — 页签 ⑨ 视频动态 M1–M6 × 打击感 E1–E8 × 回填 A4/D3 */
(function (global) {
  "use strict";
  if (!global.PlaytestTabs || !global.LabUI || !global.LabState) return;
  var UI = global.LabUI, LS = global.LabState, doc = global.document;
  var R = global.PLAYTEST_RULES || {}, VDE = R.video_dynamic_eval || {}, HFE = R.hit_feel_eval || {};
  var GENRES = [{ value: "action", label: "动作" }, { value: "card-rpg", label: "卡牌" }, { value: "management", label: "经营" }, { value: "puzzle", label: "解谜" }];

  function roundHalfUp(v, d) {
    if (v === null || v === undefined || !isFinite(Number(v))) return null;
    var dd = d === undefined ? 2 : d;
    if (dd >= 6) return Number(v);
    var x = Number(v), s = Math.abs(x).toFixed(6), dot = s.indexOf(".");
    var digs = (s.slice(0, dot) + s.slice(dot + 1)).split(""), keepLen = dot + Math.max(0, dd);
    if (+digs[keepLen] >= 5) {
      var i = keepLen - 1;
      for (; i >= 0; i -= 1) { digs[i] = +digs[i] + 1; if (digs[i] < 10) break; digs[i] = 0; }
      if (i < 0) { digs.unshift(1); keepLen += 1; }
    }
    var ip = digs.slice(0, keepLen - dd).join("") || "0", fp = dd > 0 ? digs.slice(keepLen - dd, keepLen).join("") : "";
    var out = Number(fp ? ip + "." + fp : ip);
    return x < 0 ? -out : out;
  }
  function roundToHalf(v) { return (v === null || v === undefined || !isFinite(Number(v))) ? null : roundHalfUp(Number(v) * 2, 0) / 2; }
  function clamp(v, lo, hi) { return v < lo ? lo : (v > hi ? hi : v); }
  function fmt(v, d) { return (v === null || v === undefined || !isFinite(Number(v))) ? "未测" : Number(v).toFixed(d === undefined ? 1 : d); }
  function uniq(a) { return a.filter(function (v, i) { return a.indexOf(v) === i; }); }
  function num(v, dflt) { var n = Number(v); return isFinite(n) ? n : (dflt || 0); }

  var SAMPLES = (global.VideoCharts && global.VideoCharts.demoSamples) || {};

  // Faithful port of video_scorer.score_video_probe (M1-M6 + E1-E8 + evidence_patch).
  function scoreProbe(probe, opts) {
    var o = opts || {};
    var ta = probe.track_a || {}, tb = probe.track_b || {}, au = ta.audio || {};
    var ts = tb.tier_spread || {};
    var genre = o.genre || (probe.config && probe.config.genre) || "action";
    var gp = (VDE.genre_profiles || {})[genre] || (VDE.genre_profiles || {}).action || {};
    var mw = VDE.metric_weights || { M1: 25, M2: 20, M3: 20, M4: 15, M5: 10, M6: 10 };
    var md = VDE.metric_defs || {};
    var rl = VDE.safety_redlines || {};
    var hrl = HFE.redlines || {};
    var caps = HFE.caps || {};
    var compW = HFE.composite_weights || {};
    var calibrated = !!o.calibrated;
    var winOnly = !!gp.windowed_anim_only;

    function capM(k, raw) {
      var bc = (md[k] && md[k].bot_cap !== undefined) ? Number(md[k].bot_cap) : 5.0;
      return roundToHalf(clamp(calibrated ? raw : Math.min(raw, bc), 0, 5));
    }

    var fFail = num(rl.freeze_fail_ms, 500), fWarn = num(rl.freeze_warn_ms, 150), bFail = num(rl.black_frame_ratio_fail, 0.02);
    var freezeMs = num(ta.freeze_run_max_ms, num(ta.max_freeze_sec) * 1000);
    var blackCnt = num(ta.black_frame_count), blackRatio = num(ta.black_frame_ratio);
    var actRatio = ta.active_frame_ratio == null ? 1 : num(ta.active_frame_ratio, 1);
    var stillCand = !!ta.still_screen_candidate || (blackCnt === 0 && actRatio < 0.02 && freezeMs >= fWarn);
    var stillExempt = winOnly && blackCnt === 0 && stillCand;
    var freezeFault = freezeMs >= fFail && !stillExempt, blackFault = blackRatio > bFail;
    var m1 = 5.0;
    if (stillExempt) m1 = 4.0;
    else if (freezeFault && blackFault) m1 = 1.0;
    else if (freezeFault || blackFault) m1 = 1.5;
    else if (freezeMs >= fWarn || blackCnt > 0) m1 = 3.0;
    if (!stillExempt && num(ta.freeze_events_per_min) >= 4.0) m1 = Math.min(m1, 2.5);
    if (!winOnly && num(ta.drop_cadence_ratio) > 0.35) m1 = Math.min(m1, 2.5);
    m1 = capM("M1", m1);

    var eff = num(ta.effective_fps), stepped = num(ta.stepped_anim_ratio);
    var fGood = num(gp.effective_anim_fps_good, 24), fLow = num(gp.effective_anim_fps_low, 8), fLowCap = num(gp.effective_anim_fps_low_cap, 2.5);
    var m2;
    if (eff >= fGood && stepped <= 0.15) m2 = 5.0;
    else if (eff <= fLow && (!winOnly || stepped >= 0.7)) m2 = Math.min(eff <= 3.0 ? 1.5 : fLowCap, fLowCap);
    else {
      m2 = 2.5 + 2.0 * clamp((eff - fLow) / Math.max(1, fGood - fLow), 0, 1);
      if (winOnly && !(ta.stutter_events || []).length && eff >= fLow) m2 = Math.max(m2, 4.0);
    }
    m2 = capM("M2", m2);

    var flashes = num(ta.flashes_per_sec_max), overexp = num(ta.overexposed_area_p95);
    var flLim = num(rl.flashes_per_sec_max, 3), flCap = num(rl.flashes_score_cap, 2.0);
    var ovLim = num(rl.overexposed_area_p95_max, 0.35), ovCap = num(rl.overexposed_score_cap, 2.5);
    var bursts = num(ta.vfx_burst_count), cov = num(ta.vfx_peak_coverage);
    var m3;
    if (flashes > flLim && overexp > ovLim) m3 = 1.0;
    else if (flashes > flLim) m3 = Math.min(flCap, flashes >= 5 ? 1.5 : flCap);
    else if (overexp > ovLim) m3 = ovCap;
    else m3 = (bursts >= 1 && cov >= 0.02 && cov <= 0.3) ? (calibrated ? 4.5 : 4.0) : 3.5;
    m3 = capM("M3", m3);

    var hasSr = typeof ta.static_area_ratio === "number" && isFinite(ta.static_area_ratio);
    var staticRatio = hasSr ? ta.static_area_ratio : 0;
    var staticMax = num(gp.static_area_ratio_max, 0.4), staticWarn = num(gp.static_area_ratio_warn, staticMax);
    var a4Rule = gp.a4_cap_on_exceed;
    var a4Cap = false, a4CapVal = null, exempt = false, m4 = null;
    if (!hasSr) {
      // missing/invalid obs stays untested
    } else if (a4Rule !== null && a4Rule !== undefined) {
      if (staticRatio <= staticMax) m4 = staticRatio <= 0.25 ? 5.0 : 4.5;
      else {
        a4Cap = true; a4CapVal = Number(a4Rule);
        m4 = staticRatio > 0.85 ? 1.5 : (staticRatio > 0.65 ? 2.0 : a4CapVal);
        m4 = Math.min(m4, a4CapVal);
      }
    } else {
      exempt = true;
      m4 = staticRatio <= staticMax ? 5.0 : (staticRatio <= staticWarn ? 4.0 : 3.5);
    }
    if (hasSr) m4 = capM("M4", m4);

    var hudStab = ta.hud_edge_stability == null ? 1 : num(ta.hud_edge_stability, 1);
    var camJit = ta.camera_jitter_score == null ? 1 : num(ta.camera_jitter_score, 1);
    var m5 = (hudStab < 0.7 || camJit < 0.65) ? 2.5 : ((hudStab < 0.9 || camJit < 0.85) ? 3.5 : 5.0);
    if (num(ta.hard_cut_black_flashes) > 0) m5 = Math.min(m5, 3.0);
    m5 = capM("M5", m5);

    var hasAudio = !!au.has_audio, m6 = null;
    if (hasAudio) {
      var clip = num(au.clipping_ratio), act = num(au.active_audio_ratio);
      m6 = clip > num(rl.audio_clipping_ratio_max, 0.01) ? num(rl.audio_clipping_score_cap, 2.5) : (act < 0.05 ? 2.0 : (calibrated ? 4.5 : 4.0));
      m6 = capM("M6", m6);
    }

    var mObj = {
      M1: { name: "流畅与冻帧", weight: mw.M1, score: m1, status: "measured", note: stillExempt ? "静态候选（非阻断）" : (freezeFault || blackFault ? "冻帧 " + freezeMs + "ms / 黑屏 " + blackCnt + "f" : "帧步进流畅") },
      M2: { name: "动作与步进", weight: mw.M2, score: m2, status: "measured", note: "有效步进 " + eff + "fps" },
      M3: { name: "特效与光敏安全", weight: mw.M3, score: m3, status: "measured", note: flashes > flLim ? "闪光 " + flashes + "/s 超 WCAG" : "光敏与过曝安全" },
      M4: { name: "动静活跃度", weight: mw.M4, score: m4, status: hasSr ? "measured" : "untested", note: hasSr ? "静止 " + (staticRatio * 100).toFixed(1) + "%" + (a4Cap ? "（A4 封顶）" : (exempt ? "（品类豁免）" : "")) : "缺静止占比观测未测" },
      M5: { name: "镜头与 HUD 稳定", weight: mw.M5, score: m5, status: "measured", note: "HUD " + hudStab.toFixed(2) },
      M6: { name: "音频与声画", weight: mw.M6, score: m6, status: hasAudio ? "measured" : "untested", note: hasAudio ? "音频 " + Math.round(num(au.active_audio_ratio) * 100) + "%" : "无声轨未测" }
    };
    var wSum = 0, wAcc = 0;
    ["M1", "M2", "M3", "M4", "M5", "M6"].forEach(function (k) {
      if (mObj[k].score !== null) { wSum += mObj[k].weight; wAcc += mObj[k].score * mObj[k].weight; }
    });
    var dynW = wSum > 0 ? roundHalfUp(wAcc / wSum, 2) : null;

    var hModes = HFE.genre_modes || {};
    var hfMode = String(hModes[genre] || "full");
    var hfApp = !(hfMode === "not_applicable" || hfMode === "off");
    var eItems = {}, hfComp = null, hfRaw = null;
    var hitEvents = tb.hit_events || [];
    if (!hfApp) {
      ["E1", "E2", "E3", "E4", "E5", "E6", "E7", "E8"].forEach(function (k) {
        eItems[k] = { name: (HFE.items && HFE.items[k] && HFE.items[k].name) || k, in_composite: k !== "E6", score: null, status: "not_applicable", note: genre + " 不适用" };
      });
    } else {
      var hitCount = hitEvents.length;
      var insufficient = hitCount < num(caps.min_samples_for_full_score, 2);
      var capE = function (v, applyS) {
        var lim = calibrated ? 5.0 : num(caps.ai_scorecard_max, 4.5);
        if (applyS !== false && insufficient) lim = Math.min(lim, num(caps.single_sample_max, 3.5));
        return roundToHalf(clamp(Math.min(v, lim), 0, 5));
      };
      var flashHits = hitEvents.filter(function (h) { return num(h.flash_peak_bright) > 0; });
      var e1 = flashHits.length >= 2 ? capE(calibrated ? 5.0 : 4.5) : (flashHits.length === 1 ? capE(3.5) : capE(2.0));

      var maxHs = num(tb.max_hitstop_ms), rollHs = num(tb.hitstop_rolling_max_ms_per_s);
      var hsLimit = num(hrl.hitstop_max_ms, 120), rollLimit = num(hrl.hitstop_rolling_ms_per_s, 300);
      var hsVals = hitEvents.map(function (h) { return num(h.hitstop_frames); }).filter(function (v) { return v > 0; });
      var distinctHs = uniq(hsVals).length;
      var e2;
      if (maxHs > hsLimit || rollHs > rollLimit) e2 = capE(maxHs > hsLimit ? 2.0 : 2.5);
      else if (hsVals.length >= 3 && distinctHs >= 3) e2 = capE(calibrated ? 5.0 : 4.5);
      else if (hsVals.length >= 2 && distinctHs >= 2) e2 = capE(4.0);
      else if (hsVals.length >= 1) e2 = capE(3.0);
      else e2 = capE(1.5);

      var tbOpt = HFE.turnbased_optional_items || ["E3", "E4"];
      var shakeMags = hitEvents.map(function (h) { return num(h.shake_peak_mag); }).filter(function (v) { return v > 0; });
      var hasDecay = hitEvents.some(function (h) { return !!h.shake_decay_envelope; });
      var e3Na = hfMode === "turnbased_four_beat" && tbOpt.indexOf("E3") >= 0 && !shakeMags.length;
      var e3 = e3Na ? null : (shakeMags.length >= 2 && uniq(shakeMags).length >= 2 && hudStab >= 0.85
        ? capE(hasDecay ? 4.5 : 4.0)
        : (shakeMags.length >= 1 ? capE(hudStab >= 0.8 ? 3.0 : 2.5) : capE(1.5)));

      var kbVals = hitEvents.map(function (h) { return num(h.knockback_delta_px); }).filter(function (v) { return v >= 1.5; });
      var e4Na = hfMode === "turnbased_four_beat" && tbOpt.indexOf("E4") >= 0 && !kbVals.length;
      var e4 = e4Na ? null : (kbVals.length >= 2 && (Math.max.apply(null, kbVals) - Math.min.apply(null, kbVals)) >= 4.0
        ? capE(calibrated ? 4.5 : 4.0)
        : (kbVals.length >= 1 ? capE(3.0) : capE(2.0)));

      var avMax = tb.av_sync_abs_max_frames === undefined ? null : tb.av_sync_abs_max_frames;
      var avLimit = num(hrl.av_sync_max_frames, 1);
      var audioSpan = num(ts.audio_rms_span);
      var e5 = !hasAudio ? null : (avMax !== null && num(avMax) <= avLimit && audioSpan >= 0.08 ? capE(calibrated ? 5.0 : 4.5)
        : (avMax !== null && num(avMax) <= avLimit ? capE(3.5)
          : (avMax !== null && num(avMax) <= 3 ? capE(2.5) : capE(2.0))));

      var channels = 0;
      if (num(ts.flash_ratio_span) >= 0.02) channels += 1;
      if (num(ts.hitstop_ms_span) >= 30) channels += 1;
      if (num(ts.shake_mag_span) >= 3) channels += 1;
      if (num(ts.audio_rms_span) >= 0.08) channels += 1;
      var e7 = insufficient ? capE(3.5) : (channels >= 3 ? capE(calibrated ? 5.0 : 4.5) : (channels === 2 ? capE(3.5) : (channels === 1 ? capE(2.5) : capE(1.5))));

      var e8 = flashes > flLim ? 1.0 : (overexp > 0.35 ? 2.0 : capE(3.5, false));

      eItems = {
        E1: { name: "命中确认", in_composite: true, score: e1, status: "measured", note: hitCount + " 次命中" },
        E2: { name: "顿帧", in_composite: true, score: e2, status: "measured", note: maxHs + "ms / " + rollHs + "ms/s" },
        E3: { name: "震屏", in_composite: true, score: e3, status: e3Na ? "not_applicable" : "measured", note: e3Na ? "四拍不适用" : (shakeMags.length ? "峰值 " + Math.max.apply(null, shakeMags) + "px" : "无震屏") },
        E4: { name: "击退/硬直", in_composite: true, score: e4, status: e4Na ? "not_applicable" : "measured", note: e4Na ? "四拍不适用" : (kbVals.length ? "位移 " + kbVals.length + " 次" : "未检出") },
        E5: { name: "音频同步", in_composite: true, score: e5, status: hasAudio ? "measured" : "untested", note: hasAudio ? "偏差 ≤" + avMax + " 帧" : "无声轨未测" },
        E6: { name: "输入响应", in_composite: false, score: null, status: "untested", note: "独立项不入公式" },
        E7: { name: "力度分级", in_composite: true, score: e7, status: "measured", note: channels + "/4 通道" },
        E8: { name: "克制与可访问", in_composite: true, score: e8, status: "measured", note: flashes > flLim ? "超 WCAG" : "缺可访问证据" }
      };
      var core = [e1, e2, e3, e4, e5].filter(function (x) { return x !== null; });
      var parts = [], totW = 0;
      if (core.length) { var cAvg = core.reduce(function (a, b) { return a + b; }, 0) / core.length; parts.push([cAvg, num(compW.core_e1_to_e5_avg, 0.5)]); }
      if (e7 !== null) parts.push([e7, num(compW.E7, 0.3)]);
      if (e8 !== null) parts.push([e8, num(compW.E8, 0.2)]);
      if (parts.length) {
        totW = parts.reduce(function (a, p) { return a + p[1]; }, 0);
        hfRaw = parts.reduce(function (a, p) { return a + p[0] * p[1]; }, 0) / totW;
        hfComp = roundToHalf(hfRaw);
        if (!calibrated && hfComp > num(caps.ai_scorecard_max, 4.5)) hfComp = num(caps.ai_scorecard_max, 4.5);
        if (insufficient && hfComp > num(caps.single_sample_max, 3.5)) hfComp = num(caps.single_sample_max, 3.5);
      }
    }

    var drafts = [];
    if (flashes > flLim) drafts.push({ code: "VF-WCAG-FLASH", severity: "P0", title: "闪光超 WCAG 3 次/s 红线" });
    if (freezeFault || blackFault) drafts.push({ code: "VF-FREEZE-BLACK", severity: "B", title: "冻帧/黑屏，触发 D12 阻断" });
    else if (stillExempt) drafts.push({ code: "VF-STILL-SCREEN-CANDIDATE", severity: "P2", title: "纯静止画面（静态候选）" });
    if (overexp > ovLim) drafts.push({ code: "VF-OVEREXPOSED", severity: "P1", title: "过曝 p95=" + Math.round(overexp * 100) + "% > 35%" });
    if (a4Cap) drafts.push({ code: "VF-STATIC-AREA", severity: "P1", title: "静止占比 " + (staticRatio * 100).toFixed(1) + "% > 40%，A4 封顶" });
    if (hfApp && (num(tb.max_hitstop_ms) > num(hrl.hitstop_max_ms, 120) || num(tb.hitstop_rolling_max_ms_per_s) > num(hrl.hitstop_rolling_ms_per_s, 300))) drafts.push({ code: "VF-HITSTOP-EXCEED", severity: "P1", title: "顿帧超红线" });
    if (hfApp && eItems.E8.score !== null && eItems.E8.score <= 3.5) drafts.push({ code: "VF-ACCESSIBILITY-MISSING", severity: "P2", title: "缺减震/减闪证据" });

    var refPath = (probe.metadata && probe.metadata.path) || "";
    var d3Max = num(caps.scheme_a_d3_bot_max, 4.0);
    var rawD3 = hfApp && hfComp !== null ? hfComp : m3;
    var d3Sug = calibrated ? rawD3 : Math.min(rawD3, d3Max);
    return {
      genre: genre, calibrated: calibrated,
      dynamic_scorecard: { genre: genre, weighted_score: dynW, metrics: mObj },
      hit_feel_scorecard: { applicable: hfApp, mode: hfMode, composite: hfComp, items: eItems },
      evidence_patch: {
        source: "video-eval-v1.1", genre: genre,
        dimension_evidence: {
          D11A: { A4: { suggested_score: m4, static_area_ratio: hasSr ? staticRatio : null, genre_limit: staticMax, a4_cap_triggered: a4Cap, a4_cap_value: a4CapVal, genre_exemption: exempt, evidence_level: hasSr ? "E3" : "E0", reference: refPath } },
          D3: { suggested_score: d3Sug, raw_hit_feel_composite: hfComp, bot_cap_applied: !calibrated && rawD3 > d3Max, bot_cap_value: d3Max, reference: (probe.metadata && probe.metadata.path) || "" }
        }
      },
      findings_drafts: drafts,
      grid: null, timeline: null,
      fps: probe.fps || null, hasAudio: hasAudio, source_video: refPath
    };
  }

  function normalizeImported(raw) {
    if (!raw || typeof raw !== "object") return null;
    if (raw.dynamic_scorecard && raw.hit_feel_scorecard) {
      var de = raw.evidence_patch && raw.evidence_patch.dimension_evidence;
      if (!de || !de.D11A || !de.D11A.A4 || !de.D3) return null;
      var m6 = raw.dynamic_scorecard.metrics && raw.dynamic_scorecard.metrics.M6;
      return { kind: "score", view: {
        source_video: raw.source_video || "imported-score.json",
        genre: raw.genre || "action", calibrated: !!raw.calibrated,
        dynamic_scorecard: raw.dynamic_scorecard, hit_feel_scorecard: raw.hit_feel_scorecard,
        evidence_patch: raw.evidence_patch, findings_drafts: raw.findings_drafts || [],
        grid: null, timeline: null, markers: [], bands: [],
        fps: raw.fps || null,
        hasAudio: !(m6 && m6.status === "untested")
      } };
    }
    if (raw.track_a && raw.track_b) {
      return { kind: "probe", probe: raw,
        source: (raw.metadata && raw.metadata.path) || "imported-probe.json",
        genre: (raw.config && raw.config.genre) || "action" };
    }
    return null;
  }

  var S = { sampleId: "hitfeel_combat", genre: "action", calibrated: false, imported: null, feedback: "" };
  var V = null;

  function currentEval() {
    if (S.imported && S.imported.kind === "score") return S.imported.view;
    var probe, meta = null;
    if (S.imported && S.imported.kind === "probe") probe = S.imported.probe;
    else { meta = SAMPLES[S.sampleId] || SAMPLES.hitfeel_combat; probe = meta.probe; }
    var ev = scoreProbe(probe, { genre: S.genre, calibrated: S.calibrated });
    if (meta) {
      var VC = global.VideoCharts;
      ev.source_video = "synthetic://" + meta.id + ".mp4";
      ev.grid = VC ? VC.makeGrid(meta.id) : null;
      ev.timeline = VC ? VC.makeTimeline(meta.id) : null;
      ev.markers = meta.markers || [];
      ev.bands = meta.bands || [];
    }
    return ev;
  }

  function applyBackfillToLab() {
    var ev = currentEval();
    var a4 = ev.evidence_patch.dimension_evidence.D11A.A4;
    var d3 = ev.evidence_patch.dimension_evidence.D3;
    var p = JSON.parse(JSON.stringify(LS.get("payload") || LS.defaultPayload()));
    p.genre = ev.genre;
    p.dims = p.dims || {};
    var m4m = ev.dynamic_scorecard.metrics && ev.dynamic_scorecard.metrics.M4;
    var srRaw = a4.static_area_ratio;
    var srOk = typeof srRaw === "number" && Number.isFinite(srRaw) && !(m4m && m4m.status === "untested");
    if (srOk) {
      p.dims.D11A = p.dims.D11A || { evidence: "E3", subanchors: {} };
      p.dims.D11A.subanchors = p.dims.D11A.subanchors || {};
      p.dims.D11A.subanchors.A4 = {
        score: a4.suggested_score, evidence: "E3", reference: a4.reference || ev.source_video,
        reason: "视频 16×9 实测"
      };
      p.art_metrics = p.art_metrics || {};
      if (a4.genre_exemption && !a4.a4_cap_triggered) delete p.art_metrics.art_static_area_ratio;
      else p.art_metrics.art_static_area_ratio = srRaw;
    }

    var d3Unlocked = false;
    try {
      var core = global.PlaytestCore;
      if (core && typeof core.evaluateHumanCalibration === "function") {
        var u = (core.evaluateHumanCalibration(p.calibration, R, undefined, p.round || null) || {}).subjective_dim_unlocks || {};
        d3Unlocked = u.D3 === true;
      }
    } catch (ignore) {}
    var rawD3 = d3.raw_hit_feel_composite != null
      ? Number(d3.raw_hit_feel_composite)
      : (d3.suggested_score == null ? null : Number(d3.suggested_score));
    var d3Score = rawD3;
    if (d3Score !== null && !d3Unlocked) d3Score = Math.min(d3Score, 4.0);
    p.dims.D3 = {
      score: d3Score, evidence: d3Unlocked ? "E3" : "E2", reference: d3.reference || ev.source_video,
      reason: d3Unlocked ? "视频回填（本轮校准解锁）" : "本轮未完成 D3 真人校准，Bot 4.0 封顶"
    };
    LS.set({ payload: p });
    S.feedback = (srOk ? "已回写 ③ A4=" + fmt(a4.suggested_score) : "③ A4 无效，保留既有值") + "；④ D3=" + fmt(d3Score) + (d3Unlocked ? "" : "（本轮未校准封顶4.0）");
    renderAll();
  }

  function buildControls(host) {
    host.textContent = "";
    V.genreSeg = UI.seg({ label: "品类（防误杀）", options: GENRES, value: S.genre, testId: "video-genre-seg", onChange: function (g) {
      if (S.imported && S.imported.kind === "score") { S.feedback = "分数卡无逐帧数据；换品类请导入探针"; renderAll(); return; }
      S.genre = g; S.feedback = ""; renderAll();
    } });
    V.calToggle = UI.toggle({ label: "真人校准（预览试算·不写账本）", checked: S.calibrated, testId: "video-cal-toggle", onChange: function (v) {
      if (S.imported && S.imported.kind === "score") { S.feedback = "分数卡按导入时校准展示；预览仅作用于重算"; renderAll(); return; }
      S.calibrated = v; S.feedback = ""; renderAll();
    } });
    var fileInput = UI.el("input", { type: "file", accept: ".json,application/json", "data-test": "video-import-file", style: "width:100%;font-size:12px" });
    fileInput.addEventListener("change", function () {
      var f = fileInput.files && fileInput.files[0];
      if (!f) return;
      var rd = new global.FileReader();
      rd.onload = function () {
        try {
          var norm = normalizeImported(JSON.parse(String(rd.result || "{}")));
          if (norm && norm.kind === "score") {
            S.imported = norm; S.feedback = "已导入分数卡：" + norm.view.source_video;
          } else if (norm && norm.kind === "probe") {
            S.imported = norm; S.genre = norm.genre; S.calibrated = false;
            S.feedback = "已导入探针：" + norm.source;
          } else {
            S.feedback = "JSON 不匹配 video-probe/score";
          }
        } catch (err) { S.feedback = "JSON 解析失败：" + String(err.message || err); }
        renderAll();
      };
      rd.readAsText(f, "utf-8");
    });
    V.feedbackEl = UI.el("div", { class: "vd-fb", "data-test": "video-feedback" });
    host.appendChild(UI.card({
      title: "视频动态 · 参数与导入",
      body: [
        V.genreSeg, V.calToggle,
        UI.el("div", { class: "ctl" }, [UI.el("label", null, "导入 video-probe/score JSON"), fileInput]),
        UI.el("div", { class: "card-actions" }, [
          UI.el("button", { type: "button", class: "btn", "data-test": "video-apply-score", onclick: applyBackfillToLab }, "一键回写 ③A4 与 ④D3"),
          UI.el("button", { type: "button", class: "btn", onclick: function () { global.__PLAYTEST_LAB__.setTab("art"); } }, "③ 美术"),
          UI.el("button", { type: "button", class: "btn", onclick: function () { global.__PLAYTEST_LAB__.setTab("score"); } }, "④ 方案 A")
        ]),
        V.feedbackEl
      ]
    }));
  }

  function buildStage(host) {
    host.textContent = "";
    host.appendChild(UI.el("div", { class: "tabpanel-head" }, [
      UI.el("h2", null, "⑨ 视频动态评测（M1–M6）× 打击感取证（E1–E8）"),
      UI.el("p", null, "热图、波形、双分卡与回填。")
    ]));
    V.srcLabel = UI.el("span", { class: "rule-badge", "data-test": "video-source-label" });
    V.kpiDyn = UI.el("div", { class: "vd-kpi-num", "data-test": "video-dyn-score" });
    V.kpiHf = UI.el("div", { class: "vd-kpi-num", "data-test": "video-hf-score" });
    V.hfBadgeHost = UI.el("div");
    V.kpiD3 = UI.el("div", { class: "vd-kpi-num", "data-test": "video-d3-suggested" });
    V.kpiA4 = UI.el("div", { class: "vd-kpi-num", "data-test": "video-a4-cap" });
    host.appendChild(UI.card({
      title: "双分卡与回填总览", badge: V.srcLabel,
      body: UI.el("div", { class: "vd-grid" }, [
        UI.el("div", { class: "vd-kpi" }, [UI.el("div", { class: "vd-kpi-lbl" }, "M1–M6 动态加权分"), V.kpiDyn]),
        UI.el("div", { class: "vd-kpi" }, [UI.el("div", { class: "vd-kpi-lbl" }, "E1–E8 综合分（E6 独立）"), V.kpiHf, V.hfBadgeHost]),
        UI.el("div", { class: "vd-kpi" }, [UI.el("div", { class: "vd-kpi-lbl" }, "回填 ④ D3 建议分"), V.kpiD3]),
        UI.el("div", { class: "vd-kpi" }, [UI.el("div", { class: "vd-kpi-lbl" }, "回填 ③ A4 静止占比"), V.kpiA4])
      ])
    }));
    V.heatmapHost = UI.el("div", { "data-test": "video-heatmap" });
    V.waveHost = UI.el("div", { "data-test": "video-waveforms" });
    host.appendChild(UI.card({ title: "16×9 动静热图（M4 static_area_ratio）", body: V.heatmapHost }));
    host.appendChild(UI.card({ title: "四轨逐帧波形（运动/闪白/震屏/音强）", body: V.waveHost }));
    V.mTableHost = UI.el("div", { class: "tbl-wrap", "data-test": "video-m-table" });
    V.eTableHost = UI.el("div", { class: "tbl-wrap", "data-test": "video-e-table" });
    host.appendChild(UI.card({ title: "轨道 A · 通用动态分卡（M1–M6）", body: V.mTableHost }));
    host.appendChild(UI.card({ title: "轨道 B · 打击感分卡（E1–E8）", body: V.eTableHost }));
    V.draftsHost = UI.el("div", { "data-test": "video-drafts" });
    host.appendChild(UI.card({ title: "红线草稿与整改桥接", body: V.draftsHost }));
  }

  function renderAll() {
    if (!V) return;
    var ev = currentEval(), dyn = ev.dynamic_scorecard, hf = ev.hit_feel_scorecard;
    var a4 = ev.evidence_patch.dimension_evidence.D11A.A4, d3 = ev.evidence_patch.dimension_evidence.D3;
    if (V.genreSeg && V.genreSeg.getValue() !== ev.genre) V.genreSeg.setValue(ev.genre, false);
    if (V.calToggle && V.calToggle.getChecked() !== !!ev.calibrated) V.calToggle.setChecked(!!ev.calibrated, false);
    V.feedbackEl.textContent = S.feedback || "";
    V.srcLabel.textContent = ev.source_video || "";
    V.kpiDyn.textContent = dyn.weighted_score == null ? "未测" : fmt(dyn.weighted_score, 2);
    V.kpiHf.textContent = hf.applicable ? fmt(hf.composite, 1) : "不适用";
    V.hfBadgeHost.textContent = "";
    V.hfBadgeHost.appendChild(UI.statusBadge(hf.applicable ? "pass" : "not_applicable", { label: hf.mode, testId: "video-hf-status" }));
    V.kpiD3.textContent = fmt(d3.suggested_score, 1) + (d3.bot_cap_applied ? " (Bot 封顶)" : "");
    V.kpiD3.setAttribute("data-value", String(d3.suggested_score));
    V.kpiA4.textContent = fmt(a4.suggested_score, 1) + " · " + (a4.a4_cap_triggered ? "A4 封顶" : (a4.genre_exemption ? "品类豁免" : "正常"));
    V.kpiA4.setAttribute("data-capped", a4.a4_cap_triggered ? "true" : "false");

    if (global.VideoCharts) {
      global.VideoCharts.renderHeatmap(V.heatmapHost, ev.grid, { staticRatio: a4.static_area_ratio, genreLimit: a4.genre_limit || 0.4, genreLabel: ev.genre, a4Capped: a4.a4_cap_triggered, exempt: a4.genre_exemption });
      global.VideoCharts.renderWaveforms(V.waveHost, ev.timeline, { fps: ev.fps, hasAudio: ev.hasAudio, markers: ev.markers, bands: ev.bands });
    }

    var SCN = [{ key: "sc", label: "分值", align: "right" }, { key: "st", label: "状态" }, { key: "note", label: "说明" }];
    var stKeyOf = function (it) {
      return it.status === "not_applicable" ? "not_applicable" : (it.status === "untested" ? "untested" : (it.score <= 2.0 ? "fail" : (it.score < 3.5 ? "warning" : "pass")));
    };
    V.mTableHost.textContent = "";
    V.mTableHost.appendChild(UI.table({
      columns: [{ key: "dim", label: "维度" }, { key: "w", label: "权重", align: "right" }].concat(SCN),
      rows: ["M1", "M2", "M3", "M4", "M5", "M6"].map(function (k) {
        var it = dyn.metrics[k];
        return { dim: k + " " + it.name, w: it.weight + "%", sc: fmt(it.score, 1), st: UI.statusBadge(stKeyOf(it), { testId: k === "M6" ? "video-m6-status" : null }), note: it.note };
      })
    }));

    V.eTableHost.textContent = "";
    V.eTableHost.appendChild(UI.table({
      columns: [{ key: "item", label: "项" }, { key: "fml", label: "合成" }].concat(SCN),
      rows: ["E1", "E2", "E3", "E4", "E5", "E6", "E7", "E8"].map(function (k) {
        var it = hf.items[k];
        return { item: k + " " + it.name, fml: it.in_composite ? "入公式" : "独立单列", sc: it.status === "not_applicable" ? "不适用" : fmt(it.score, 1), st: UI.statusBadge(stKeyOf(it), { testId: k === "E5" ? "video-e5-status" : null }), note: it.note };
      })
    }));

    V.draftsHost.textContent = "";
    var drafts = ev.findings_drafts || [];
    if (!drafts.length) V.draftsHost.appendChild(UI.el("p", { class: "card-sub", style: "margin:0" }, "无红线违例草稿；机器指标处于安全区间。"));
    else drafts.forEach(function (d) {
      V.draftsHost.appendChild(UI.el("div", { class: "vd-draft" }, [UI.statusBadge(d.severity === "P0" || d.severity === "B" ? "fail" : "warning", { label: d.severity }), UI.el("code", null, d.code), UI.el("span", null, d.title)]));
    });
  }

  function makePreset(id) {
    var sp = SAMPLES[id];
    return { label: sp.label, apply: function () { S.sampleId = id; S.genre = sp.defaultGenre; S.calibrated = false; S.imported = null; S.feedback = ""; renderAll(); } };
  }
  var PRESETS = {};
  Object.keys(SAMPLES).forEach(function (id) { PRESETS[id] = makePreset(id); });

  global.__PLAYTEST_VIDEO_TAB__ = {
    normalize: normalizeImported,
    score: function (probe, opts) { return scoreProbe(probe, opts || {}); }
  };

  var themeObs = null;
  global.PlaytestTabs.register("video", {
    presets: PRESETS,
    mount: function (ctx) {
      if (global.VideoCharts) global.VideoCharts.injectVideoTabStyle(UI, doc);
      V = {};
      buildControls(ctx.controls);
      buildStage(ctx.stage);
      renderAll();
      if (global.MutationObserver && doc && doc.documentElement) {
        themeObs = new global.MutationObserver(function () { renderAll(); });
        themeObs.observe(doc.documentElement, { attributes: true, attributeFilter: ["data-resolved-theme"] });
      }
    },
    unmount: function () { if (themeObs) { themeObs.disconnect(); themeObs = null; } V = null; },
    onState: function (state, changed) { if (V && changed.indexOf("theme") >= 0) renderAll(); }
  });
})(typeof window !== "undefined" ? window : globalThis);
