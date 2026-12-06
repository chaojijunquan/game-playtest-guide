/* Pure JS Steam S0/S1/S2 Applicability Matrix & ST1-ST12 Evidence Checker.
 * Zero dependencies; file:// <script src> compatible; reads all rules from PLAYTEST_RULES.
 */
(function (global) {
  "use strict";

  var TRAILER_FPS = [30, 29.97, 60, 59.94];
  var TRAILER_CONTAINERS = ["mov", "wmv", "mp4"];
  var TRAILER_AUDIO_KHZ = [44.1, 48];

  function getRules(rules) {
    var r = rules || global.PLAYTEST_RULES;
    if (!r) {
      throw new Error("PLAYTEST_RULES is required");
    }
    return r;
  }

  function asNumber(value) {
    if (value === null || value === undefined || typeof value === "boolean") {
      return null;
    }
    var n = Number(value);
    return Number.isFinite(n) ? n : null;
  }

  function nonEmptyStr(val) {
    return typeof val === "string" && val.trim().length > 0;
  }

  function combineStatuses(statuses) {
    var hasFail = false;
    var hasUntested = false;
    for (var i = 0; i < statuses.length; i += 1) {
      if (statuses[i] === "fail") hasFail = true;
      else if (statuses[i] === "untested") hasUntested = true;
    }
    if (hasFail) return "fail";
    if (hasUntested) return "untested";
    return "pass";
  }

  function median(values) {
    var sorted = values.slice().sort(function (a, b) { return a - b; });
    var n = sorted.length;
    if (n === 0) return null;
    var mid = Math.floor(n / 2);
    return n % 2 === 1 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
  }

  function sameSet(a, b) {
    if (!Array.isArray(a) || !Array.isArray(b)) return false;
    var sa = {};
    var sb = {};
    for (var i = 0; i < a.length; i += 1) sa[a[i]] = true;
    for (var j = 0; j < b.length; j += 1) sb[b[j]] = true;
    var ka = Object.keys(sa);
    var kb = Object.keys(sb);
    if (ka.length !== kb.length) return false;
    for (var k = 0; k < ka.length; k += 1) {
      if (!sb[ka[k]]) return false;
    }
    return true;
  }

  function isSubset(sub, sup) {
    if (!Array.isArray(sub) || !Array.isArray(sup)) return false;
    var map = {};
    for (var i = 0; i < sup.length; i += 1) map[sup[i]] = true;
    for (var j = 0; j < sub.length; j += 1) {
      if (!map[sub[j]]) return false;
    }
    return true;
  }

  function applicability(stage, rules) {
    var r = getRules(rules);
    var mat = r.steam && r.steam.applicability && r.steam.applicability[stage];
    if (!mat) {
      return {};
    }
    var copy = {};
    var keys = Object.keys(mat);
    for (var i = 0; i < keys.length; i += 1) {
      copy[keys[i]] = mat[keys[i]];
    }
    return copy;
  }

  function check(stage, steamEvidence, humanCalOk, rules, thresholdsOverride) {
    var r = getRules(rules);
    var app = applicability(stage, r);
    var baseT = (r.steam && r.steam.thresholds) || {};
    var stT = {};
    var tk = Object.keys(baseT);
    for (var i = 0; i < tk.length; i += 1) stT[tk[i]] = baseT[tk[i]];
    if (thresholdsOverride && typeof thresholdsOverride === "object") {
      var ok = Object.keys(thresholdsOverride);
      for (var j = 0; j < ok.length; j += 1) stT[ok[j]] = thresholdsOverride[ok[j]];
    }

    var assetsSpec = (r.steam && r.steam.assets) || {};
    var ev = steamEvidence && typeof steamEvidence === "object" ? steamEvidence : {};
    var build = ev.build && typeof ev.build === "object" ? ev.build : {};
    var inp = ev.input && typeof ev.input === "object" ? ev.input : {};
    var deck = inp.deck && typeof inp.deck === "object" ? inp.deck : {};
    var playtest5h = ev.playtest_5h && typeof ev.playtest_5h === "object" ? ev.playtest_5h : {};
    var retention2h = ev.retention_2h && typeof ev.retention_2h === "object" ? ev.retention_2h : {};
    var demo = ev.demo && typeof ev.demo === "object" ? ev.demo : {};
    var aiDisc = ev.ai_disclosure && typeof ev.ai_disclosure === "object" ? ev.ai_disclosure : {};
    var survey = ev.content_survey && typeof ev.content_survey === "object" ? ev.content_survey : {};
    var assets = ev.store_assets && typeof ev.store_assets === "object" ? ev.store_assets : {};

    var checks = [];
    var blockingReasons = [];

    function addCheck(id, label, status, detail) {
      checks.push({ id: id, label: label, status: status, detail: detail, section: "steam" });
      if (status === "fail" || status === "untested") {
        blockingReasons.push(detail);
      }
    }

    function activeOrNA(stId, label) {
      if (app[stId] !== "check") {
        addCheck("steam_" + stId.toLowerCase(), "Steam " + stId + " " + label, "not_applicable", stage + " 档不适用 " + stId);
        return false;
      }
      return true;
    }

    // ST1: Clean install, launch, menu exit, platforms, steam_overlay_ok
    if (activeOrNA("ST1", "安装启动退出与覆盖层")) {
      var st1Statuses = [];
      var st1Notes = [];
      var minRuns = Number(stT.st1_min_clean_install_runs);
      if (build.clean_install_runs === null || build.clean_install_runs === undefined) {
        st1Statuses.push("untested");
        st1Notes.push("clean_install_runs 未测");
      } else if (Number(build.clean_install_runs) < minRuns) {
        st1Statuses.push("fail");
        st1Notes.push("干净安装次数 " + build.clean_install_runs + " < " + minRuns);
      } else {
        st1Statuses.push("pass");
      }

      var bChecks = [
        ["launched_via_steam_5min", true, "经 Steam 启动玩满 5 分钟"],
        ["menu_exit_ok", true, "菜单退出不崩溃"],
        ["third_party_installer", false, "无第三方安装器"],
        ["redistributables_ok", true, "运行库已配置"],
        ["clean_install_win64_ok", true, "Win64 干净安装通过"]
      ];
      for (var bi = 0; bi < bChecks.length; bi += 1) {
        var bk = bChecks[bi][0];
        var bexp = bChecks[bi][1];
        var bdesc = bChecks[bi][2];
        if (build[bk] === null || build[bk] === undefined) {
          st1Statuses.push("untested");
          st1Notes.push(bk + " 未测");
        } else if (build[bk] !== bexp) {
          st1Statuses.push("fail");
          st1Notes.push(bdesc + " 不达标 (" + bk + "=" + build[bk] + ")");
        } else {
          st1Statuses.push("pass");
        }
      }

      var cntKeys = ["crash_count", "error_count"];
      for (var ci = 0; ci < cntKeys.length; ci += 1) {
        var ck = cntKeys[ci];
        if (build[ck] === null || build[ck] === undefined) {
          st1Statuses.push("untested");
          st1Notes.push(ck + " 未测");
        } else if (Number(build[ck]) > 0) {
          st1Statuses.push("fail");
          st1Notes.push(ck + "=" + build[ck] + " > 0");
        } else {
          st1Statuses.push("pass");
        }
      }

      var reqPlats = stT.required_platforms || [];
      if (build.platforms === null || build.platforms === undefined) {
        st1Statuses.push("untested");
        st1Notes.push("build.platforms 未测");
      } else if (!sameSet(build.platforms, reqPlats)) {
        st1Statuses.push("fail");
        st1Notes.push("build.platforms 与要求不一致");
      } else {
        st1Statuses.push("pass");
      }

      var ovOk = build.steam_overlay_ok;
      var ovNote = build.steam_overlay_note;
      var ovStatus;
      var ovDetail;
      if (ovOk === null || ovOk === undefined) {
        ovStatus = "untested";
        ovDetail = "ST1 Steam 覆盖层未测（steam_overlay_ok 为 null）";
      } else if (ovOk === true) {
        ovStatus = "pass";
        ovDetail = "Steam 覆盖层（Shift+Tab）可用";
      } else if (stage === "S1") {
        if (nonEmptyStr(ovNote)) {
          ovStatus = "warning";
          ovDetail = "S1 Steam 覆盖层不可用但已写明原因：" + ovNote;
        } else {
          ovStatus = "fail";
          ovDetail = "S1 Steam 覆盖层不可用且缺少 steam_overlay_note 说明";
        }
      } else {
        ovStatus = "fail";
        ovDetail = "S2 正式发售档 Steam 覆盖层不可用（steam_overlay_ok=false）";
      }
      addCheck("steam_st1_overlay", "Steam ST1 覆盖层（Shift+Tab）", ovStatus, ovDetail);
      st1Statuses.push(ovStatus);
      if (ovStatus === "fail" || ovStatus === "untested" || ovStatus === "warning") {
        st1Notes.push(ovDetail);
      }

      var st1Status = combineStatuses(st1Statuses);
      if (st1Status === "pass" && st1Statuses.indexOf("warning") !== -1) {
        st1Status = "warning";
      }
      addCheck("steam_st1", "Steam ST1 安装启动退出", st1Status, st1Notes.length === 0 ? "ST1 通过" : st1Notes.join("；"));
    }

    // ST2: Performance
    if (activeOrNA("ST2", "性能与帧时间")) {
      var st2S = [];
      var st2N = [];
      var minFps = Number(stT.st2_min_fps_avg_1080p);
      var maxMs = Number(stT.st2_max_p95_frame_ms);
      var deckFpsMin = Number(stT.st2_min_deck_fps_800p);

      var fpsV = asNumber(build.min_spec_fps_avg_1080p);
      if (fpsV === null) {
        st2S.push("untested");
        st2N.push("min_spec_fps_avg_1080p 未测");
      } else if (fpsV < minFps) {
        st2S.push("fail");
        st2N.push("1080p 最低配置平均帧率 " + fpsV.toFixed(1) + " < " + minFps.toFixed(0));
      } else {
        st2S.push("pass");
      }

      var p95V = asNumber(build.min_spec_p95_frame_ms);
      if (p95V === null) {
        st2S.push("untested");
        st2N.push("min_spec_p95_frame_ms 未测");
      } else if (p95V > maxMs) {
        st2S.push("fail");
        st2N.push("1080p P95 帧时间 " + p95V.toFixed(1) + "ms > " + maxMs.toFixed(0) + "ms");
      } else {
        st2S.push("pass");
      }

      if (deck.declared === true) {
        var dfps = asNumber(deck.fps_800p);
        if (dfps === null) {
          st2S.push("untested");
          st2N.push("已声明 Deck 支持但 deck.fps_800p 未测");
        } else if (dfps < deckFpsMin) {
          st2S.push("fail");
          st2N.push("Deck 800p FPS " + dfps.toFixed(1) + " < " + deckFpsMin.toFixed(0));
        } else {
          st2S.push("pass");
        }
        if (deck.no_unsupported_warning === null || deck.no_unsupported_warning === undefined) {
          st2S.push("untested");
          st2N.push("deck.no_unsupported_warning 未测");
        } else if (deck.no_unsupported_warning !== true) {
          st2S.push("fail");
          st2N.push("Deck 弹出不支持设备警告");
        } else {
          st2S.push("pass");
        }
      }
      addCheck("steam_st2", "Steam ST2 性能与帧时间", combineStatuses(st2S), st2N.length === 0 ? "ST2 达标" : st2N.join("；"));
    }

    // ST3: Text px @ 1280x800
    if (activeOrNA("ST3", "1280x800 最小字高")) {
      var minPx = Number(stT.st3_min_text_px_1280x800);
      var txtPx = asNumber(deck.min_text_px_1280x800);
      if (txtPx === null) {
        addCheck("steam_st3", "Steam ST3 字号可读性", "untested", "ST3 1280x800 最小字高未测");
      } else if (txtPx < minPx) {
        addCheck("steam_st3", "Steam ST3 字号可读性", "fail", "ST3 1280x800 最小字高 " + txtPx.toFixed(1) + "px < " + minPx.toFixed(0) + "px");
      } else {
        addCheck("steam_st3", "Steam ST3 字号可读性", "pass", "ST3 最小字高 " + txtPx.toFixed(1) + "px >= " + minPx.toFixed(0) + "px");
      }
    }

    // ST4: Input & gamepad_text_input_ok
    if (activeOrNA("ST4", "键鼠与手柄输入")) {
      var st4S = [];
      var st4N = [];
      var reqBools = [
        ["kbm_full", "键鼠全程可玩"],
        ["kbm_rebinding", "键鼠支持改键"]
      ];
      if (stage === "S2") {
        reqBools.push(["controller_full", "手柄全程可玩"]);
        reqBools.push(["controller_default_config_all_content", "默认手柄配置覆盖全部内容"]);
        reqBools.push(["glyphs_match_device", "按键图标随设备切换"]);
      }
      for (var ii = 0; ii < reqBools.length; ii += 1) {
        var ik = reqBools[ii][0];
        var ilab = reqBools[ii][1];
        if (inp[ik] === null || inp[ik] === undefined) {
          st4S.push("untested");
          st4N.push("input." + ik + " 未测");
        } else if (inp[ik] !== true) {
          st4S.push("fail");
          st4N.push(ilab + " 不达标 (input." + ik + "=" + inp[ik] + ")");
        } else {
          st4S.push("pass");
        }
      }

      var gti = inp.gamepad_text_input_ok;
      var gtiSt;
      var gtiDet;
      if (typeof gti === "string" && gti.trim().toLowerCase() === "n/a") {
        gtiSt = "not_applicable";
        gtiDet = "游戏无手柄文字输入（gamepad_text_input_ok='n/a'）";
      } else if (gti === true) {
        gtiSt = "pass";
        gtiDet = "手柄文字输入通过";
      } else if (gti === false) {
        gtiSt = "fail";
        gtiDet = "手柄文字输入不通过（gamepad_text_input_ok=false）";
      } else if (stage === "S2") {
        gtiSt = "untested";
        gtiDet = "S2 必填项 input.gamepad_text_input_ok 未测";
      } else {
        gtiSt = "not_applicable";
        gtiDet = "S1 档 gamepad_text_input_ok 选填";
      }
      addCheck("steam_st4_gamepad_text", "Steam ST4 手柄文字输入", gtiSt, gtiDet);
      st4S.push(gtiSt);
      if (gtiSt === "fail" || gtiSt === "untested") st4N.push(gtiDet);

      addCheck("steam_st4", "Steam ST4 输入完整性", combineStatuses(st4S), st4N.length === 0 ? "ST4 通过" : st4N.join("；"));
    }

    // ST5: 5h human playtest (S2)
    if (activeOrNA("ST5", "真人 5 小时试玩证据")) {
      var minT5 = Number(stT.st5_min_testers);
      var minH5 = Number(stT.st5_min_hours);
      var minMed5 = Number(stT.st5_min_median_h);
      var bId = String(build.build_id || "").trim();
      var rawT5 = Array.isArray(playtest5h.testers) ? playtest5h.testers : [];
      var validByTester5 = {};
      var dupT5 = 0;
      var mismatch = false;
      for (var t5 = 0; t5 < rawT5.length; t5 += 1) {
        var rec = rawT5[t5];
        if (!rec || typeof rec !== "object") continue;
        var hrs = asNumber(rec.hours_played);
        var lastN = asNumber(rec.last_new_content_at_h);
        var tBid = String(rec.build_id || "").trim();
        if (!nonEmptyStr(rec.tester_id) || !nonEmptyStr(rec.recording_path) || !nonEmptyStr(rec.log_path) || !tBid || hrs === null || lastN === null) {
          continue;
        }
        if (bId && tBid !== bId) {
          mismatch = true;
          continue;
        }
        if (hrs >= minH5 || rec.finished === true) {
          var tid5 = String(rec.tester_id).trim().toLowerCase();
          if (Object.prototype.hasOwnProperty.call(validByTester5, tid5)) {
            dupT5 += 1;
            validByTester5[tid5] = Math.min(validByTester5[tid5], lastN);
          } else {
            validByTester5[tid5] = lastN;
          }
        }
      }
      var validLast = Object.keys(validByTester5).map(function (k) { return validByTester5[k]; });
      var dupNote5 = dupT5 > 0 ? "（已剔除 " + dupT5 + " 条重复 tester_id）" : "";
      if (mismatch && validLast.length < minT5) {
        addCheck("steam_st5", "Steam ST5 真人 5 小时试玩", "fail", "ST5 试玩构建号与送审构建 (" + bId + ") 不一致");
      } else if (validLast.length < minT5) {
        addCheck("steam_st5", "Steam ST5 真人 5 小时试玩", "untested", "ST5 真人 5 小时有效证据仅 " + validLast.length + " 人，要求 >= " + minT5 + " 人" + dupNote5);
      } else {
        var medH = median(validLast);
        if (medH < minMed5) {
          addCheck("steam_st5", "Steam ST5 真人 5 小时试玩", "fail", "ST5 最后新内容时间中位 " + medH.toFixed(2) + "h < " + minMed5.toFixed(1) + "h");
        } else {
          addCheck("steam_st5", "Steam ST5 真人 5 小时试玩", "pass", "ST5 通过（" + validLast.length + " 人，最后新内容中位 " + medH.toFixed(2) + "h）" + dupNote5);
        }
      }
    }

    // ST6: First 2h retention (S2)
    if (activeOrNA("ST6", "前 2 小时留存")) {
      var minT6 = Number(stT.st6_min_testers);
      var minR6 = Number(stT.st6_min_rate);
      var rawT6 = Array.isArray(retention2h.testers) ? retention2h.testers : [];
      var hasSoftlock = false;
      var validByTester6 = {};
      var dupT6 = 0;
      var missVid6 = 0;
      for (var t6 = 0; t6 < rawT6.length; t6 += 1) {
        var r6 = rawT6[t6];
        if (!r6 || typeof r6 !== "object") continue;
        if (r6.softlock === true || r6.save_loss === true) hasSoftlock = true;
        if (!nonEmptyStr(r6.tester_id) || typeof r6.continue_at_2h !== "boolean" || typeof r6.softlock !== "boolean" || typeof r6.save_loss !== "boolean") {
          continue;
        }
        var hasVid6 = nonEmptyStr(r6.recording_path) || nonEmptyStr(r6.video_path) || nonEmptyStr(r6.video) || nonEmptyStr(r6.recording);
        if (!hasVid6) {
          missVid6 += 1;
          continue;
        }
        var tid6 = String(r6.tester_id).trim().toLowerCase();
        var cont6 = r6.continue_at_2h === true;
        if (Object.prototype.hasOwnProperty.call(validByTester6, tid6)) {
          dupT6 += 1;
          validByTester6[tid6] = validByTester6[tid6] && cont6;
        } else {
          validByTester6[tid6] = cont6;
        }
      }
      var valid6 = Object.keys(validByTester6).map(function (k) { return validByTester6[k]; });
      var extra6 = [];
      if (dupT6 > 0) extra6.push("已剔除 " + dupT6 + " 条重复 tester_id");
      if (missVid6 > 0) extra6.push(missVid6 + " 条缺少录像路径未计入");
      var extraNote6 = extra6.length ? "（" + extra6.join("；") + "）" : "";
      if (hasSoftlock) {
        addCheck("steam_st6", "Steam ST6 前 2 小时留存", "fail", "ST6 前 2 小时存在卡关/软锁或丢档");
      } else if (valid6.length < minT6) {
        addCheck("steam_st6", "Steam ST6 前 2 小时留存", "untested", "ST6 前 2 小时留存有效样本 " + valid6.length + " 人，要求 >= " + minT6 + " 人" + extraNote6);
      } else {
        var cont = 0;
        for (var c6 = 0; c6 < valid6.length; c6 += 1) {
          if (valid6[c6] === true) cont += 1;
        }
        var rate = cont / valid6.length;
        if (rate + 1e-9 < minR6) {
          addCheck("steam_st6", "Steam ST6 前 2 小时留存", "fail", "ST6 2 小时愿意继续率 " + Math.round(rate * 100) + "% < " + Math.round(minR6 * 100) + "%");
        } else {
          addCheck("steam_st6", "Steam ST6 前 2 小时留存", "pass", "ST6 通过（" + valid6.length + " 人，继续率 " + Math.round(rate * 100) + "%）" + extraNote6);
        }
      }
    }

    // ST7: Demo check (S1)
    if (activeOrNA("ST7", "Demo 合规与体验时长")) {
      var minT7 = Number(stT.st7_min_testers);
      var rng7 = stT.st7_range_min || [30, 60];
      var lo7 = Number(rng7[0]);
      var hi7 = Number(rng7[1]);
      var st7S = [];
      var st7N = [];
      var dChecks = [
        ["is_free", true, "Demo 必须免费"],
        ["has_iap", false, "Demo 不得含内购"],
        ["has_ads", false, "Demo 不得含广告"],
        ["asks_for_review", false, "Demo 不得求评测"],
        ["capsule_marked_demo", true, "胶囊标明 Demo"],
        ["is_part_of_full_game", true, "Demo 为正式版一段"],
        ["ends_with_hook", true, "Demo 结尾有正式版钩子"]
      ];
      for (var di = 0; di < dChecks.length; di += 1) {
        var dk = dChecks[di][0];
        var dexp = dChecks[di][1];
        var ddesc = dChecks[di][2];
        if (demo[dk] === null || demo[dk] === undefined) {
          st7S.push("untested");
          st7N.push("demo." + dk + " 未测");
        } else if (demo[dk] !== dexp) {
          st7S.push("fail");
          st7N.push(ddesc + " 不达标 (demo." + dk + "=" + demo[dk] + ")");
        } else {
          st7S.push("pass");
        }
      }
      if (demo.tester_count === null || demo.tester_count === undefined || Number(demo.tester_count) < minT7) {
        st7S.push("untested");
        st7N.push("ST7 Demo 真人样本 " + (demo.tester_count || 0) + " 人，要求 >= " + minT7 + " 人");
      } else {
        st7S.push("pass");
      }
      var medM = asNumber(demo.median_playtime_min);
      if (medM === null) {
        st7S.push("untested");
        st7N.push("demo.median_playtime_min 未测");
      } else if (medM < lo7 || medM > hi7) {
        st7S.push("fail");
        st7N.push("ST7 Demo 中位游玩时长 " + medM.toFixed(1) + " 分钟不在 [" + lo7 + ", " + hi7 + "] 内");
      } else {
        st7S.push("pass");
      }
      addCheck("steam_st7", "Steam ST7 Demo 试玩检查", combineStatuses(st7S), st7N.length === 0 ? "ST7 通过" : st7N.join("；"));
    }

    // ST8: Store graphical assets & trailer
    if (activeOrNA("ST8", "商店素材与预告片")) {
      var st8S = [];
      var st8N = [];
      var assetDims = [
        ["header_capsule", assetsSpec.header_capsule],
        ["small_capsule", assetsSpec.small_capsule],
        ["main_capsule", assetsSpec.main_capsule],
        ["vertical_capsule", assetsSpec.vertical_capsule],
        ["library_capsule", [600, 900]],
        ["library_header", assetsSpec.header_capsule],
        ["library_hero", assetsSpec.library_hero]
      ];
      for (var ai = 0; ai < assetDims.length; ai += 1) {
        var ak = assetDims[ai][0];
        var reqDim = assetDims[ai][1];
        var aObj = assets[ak];
        if (!aObj || typeof aObj !== "object" || aObj.present === null || aObj.present === undefined) {
          st8S.push("untested");
          st8N.push("store_assets." + ak + " 未测");
          continue;
        }
        if (aObj.present !== true) {
          st8S.push("fail");
          st8N.push("store_assets." + ak + " 缺失");
          continue;
        }
        if (reqDim && (aObj.width !== reqDim[0] || aObj.height !== reqDim[1])) {
          st8S.push("fail");
          st8N.push(ak + " 尺寸 " + aObj.width + "x" + aObj.height + " != " + reqDim[0] + "x" + reqDim[1]);
        }
        if (aObj.text_violation === null || aObj.text_violation === undefined || aObj.pg13_ok === null || aObj.pg13_ok === undefined) {
          st8S.push("untested");
          st8N.push(ak + " text_violation/pg13_ok 未测");
        } else if (aObj.text_violation === true || aObj.pg13_ok === false) {
          st8S.push("fail");
          st8N.push(ak + " 含违规文案或非 PG-13");
        } else {
          st8S.push("pass");
        }
        if (ak === "small_capsule") {
          var legKeys = ["capsule_small_120x45_legible", "capsule_120x45_readable", "logo_legible_120x45", "min_size_legible", "readable_120x45"];
          var legible = null;
          for (var li = 0; li < legKeys.length; li += 1) {
            if (typeof aObj[legKeys[li]] === "boolean") {
              legible = aObj[legKeys[li]];
              break;
            }
          }
          if (legible === null) {
            var topLegKeys = ["capsule_small_120x45_legible", "capsule_120x45_readable", "min_size_legible"];
            for (var lj = 0; lj < topLegKeys.length; lj += 1) {
              if (typeof assets[topLegKeys[lj]] === "boolean") {
                legible = assets[topLegKeys[lj]];
                break;
              }
            }
          }
          if (legible === null) {
            st8S.push("untested");
            st8N.push("small_capsule 最小尺寸 120x45 可读性未测");
          } else if (legible !== true) {
            st8S.push("fail");
            st8N.push("small_capsule 最小尺寸 120x45 不可辨（legible=False）");
          }
        }
        if (ak === "library_hero") {
          if (aObj.safe_area_ok === null || aObj.safe_area_ok === undefined) {
            st8S.push("untested");
            st8N.push("library_hero.safe_area_ok 未测");
          } else if (aObj.safe_area_ok !== true) {
            st8S.push("fail");
            st8N.push("library_hero.safe_area_ok=False");
          }
        }
      }

      var logo = assets.library_logo;
      if (!logo || typeof logo !== "object" || logo.present === null || logo.present === undefined) {
        st8S.push("untested");
        st8N.push("store_assets.library_logo 未测");
      } else if (logo.present !== true || logo.has_alpha !== true || (logo.width !== 1280 && logo.height !== 720)) {
        st8S.push("fail");
        st8N.push("store_assets.library_logo 须为透明 PNG 且宽 1280 或高 720");
      } else {
        st8S.push("pass");
      }

      var shots = assets.screenshots;
      var shotsSpec = assetsSpec.screenshots_min || { count: 5, width: 1920, height: 1080 };
      var minAllAges = Number(stT.st8_min_all_ages_screenshots);
      if (!shots || typeof shots !== "object") {
        st8S.push("untested");
        st8N.push("store_assets.screenshots 未测");
      } else if (
        shots.count === null || shots.count === undefined ||
        shots.min_width === null || shots.min_width === undefined ||
        shots.min_height === null || shots.min_height === undefined ||
        shots.all_gameplay === null || shots.all_gameplay === undefined ||
        shots.all_ages_count === null || shots.all_ages_count === undefined
      ) {
        st8S.push("untested");
        st8N.push("store_assets.screenshots 字段不全");
      } else if (
        Number(shots.count) < Number(shotsSpec.count) ||
        Number(shots.min_width) < Number(shotsSpec.width) ||
        Number(shots.min_height) < Number(shotsSpec.height) ||
        shots.all_gameplay !== true ||
        Number(shots.all_ages_count) < minAllAges
      ) {
        st8S.push("fail");
        st8N.push("store_assets.screenshots 不满足数量、分辨率、全实机及全年龄要求");
      } else {
        st8S.push("pass");
      }

      var tr = assets.trailer;
      if (!tr || typeof tr !== "object" || tr.present === null || tr.present === undefined) {
        st8S.push("untested");
        st8N.push("store_assets.trailer 未测");
      } else if (
        tr.present !== true ||
        tr.gameplay_first !== true ||
        (asNumber(tr.width) || 99999) > 1920 ||
        (asNumber(tr.height) || 99999) > 1080 ||
        TRAILER_FPS.indexOf(Number(tr.fps)) === -1 ||
        (asNumber(tr.bitrate_kbps) || 0) < 5000 ||
        TRAILER_CONTAINERS.indexOf(String(tr.container || "").toLowerCase()) === -1 ||
        TRAILER_AUDIO_KHZ.indexOf(Number(tr.audio_khz)) === -1
      ) {
        st8S.push("fail");
        st8N.push("store_assets.trailer 不满足规格或首个非实机玩法");
      } else {
        st8S.push("pass");
      }

      if (assets.tags_count === null || assets.tags_count === undefined) {
        st8S.push("untested");
        st8N.push("store_assets.tags_count 未测");
      } else if (Number(assets.tags_count) < 5) {
        st8S.push("fail");
        st8N.push("tags_count=" + assets.tags_count + " < 5");
      } else {
        st8S.push("pass");
      }

      var aFlags = ["english_text_filled", "description_matches_build"];
      for (var fi = 0; fi < aFlags.length; fi += 1) {
        var fk = aFlags[fi];
        if (assets[fk] === null || assets[fk] === undefined) {
          st8S.push("untested");
          st8N.push("store_assets." + fk + " 未测");
        } else if (assets[fk] !== true) {
          st8S.push("fail");
          st8N.push("store_assets." + fk + "=False");
        } else {
          st8S.push("pass");
        }
      }

      addCheck("steam_st8", "Steam ST8 商店素材与预告片", combineStatuses(st8S), st8N.length === 0 ? "ST8 通过" : st8N.join("；"));
    }

    // ST9: Languages
    if (activeOrNA("ST9", "语言一致性与首发语言")) {
      var reqLangs = stT.required_languages || [];
      if (!Array.isArray(build.languages_listed) || !Array.isArray(build.languages_in_build)) {
        addCheck("steam_st9", "Steam ST9 语言核验", "untested", "ST9 languages_listed / languages_in_build 未测");
      } else if (!isSubset(build.languages_listed, build.languages_in_build)) {
        addCheck("steam_st9", "Steam ST9 语言核验", "fail", "ST9 商店列出语言未全部在构建中提供");
      } else if (!isSubset(reqLangs, build.languages_in_build) || !isSubset(reqLangs, build.languages_listed)) {
        addCheck("steam_st9", "Steam ST9 语言核验", "fail", "ST9 未覆盖首发必需语言");
      } else {
        addCheck("steam_st9", "Steam ST9 语言核验", "pass", "ST9 通过");
      }
    }

    // ST10: Content survey & AI disclosure
    if (activeOrNA("ST10", "内容调查与 AI 披露")) {
      var st10S = [];
      var st10N = [];

      if (survey.general_done === null || survey.general_done === undefined) {
        st10S.push("untested");
        st10N.push("content_survey.general_done 未测");
      } else if (survey.general_done !== true) {
        st10S.push("fail");
        st10N.push("content_survey.general_done=False");
      } else {
        st10S.push("pass");
      }

      if (survey.mature_done === null || survey.mature_done === undefined) {
        st10S.push("untested");
        st10N.push("content_survey.mature_done 未测");
      } else if (survey.mature_done !== true) {
        st10S.push("fail");
        st10N.push("content_survey.mature_done=False");
      } else {
        st10S.push("pass");
      }

      if (survey.has_mature_content === null || survey.has_mature_content === undefined) {
        st10S.push("untested");
        st10N.push("content_survey.has_mature_content 为 null（未测）");
      } else if (survey.has_mature_content === true) {
        if (survey.mature_done === true && nonEmptyStr(survey.reviewer_access_path)) {
          st10S.push("pass");
        } else {
          st10S.push("fail");
          st10N.push("has_mature_content=True 但缺少 mature_done=True 或 reviewer_access_path");
        }
      } else {
        st10S.push("pass");
      }

      if (aiDisc.uses_pregenerated_ai === null || aiDisc.uses_pregenerated_ai === undefined) {
        st10S.push("untested");
        st10N.push("ai_disclosure.uses_pregenerated_ai 未测");
      } else if (aiDisc.uses_pregenerated_ai === true) {
        if (aiDisc.survey_pregenerated_checked !== true || !nonEmptyStr(aiDisc.survey_description)) {
          st10S.push("fail");
          st10N.push("使用预生成 AI 内容但未勾选披露或缺少说明");
        } else {
          st10S.push("pass");
        }
      } else {
        st10S.push("pass");
      }

      if (aiDisc.uses_live_generated_ai === null || aiDisc.uses_live_generated_ai === undefined) {
        st10S.push("untested");
        st10N.push("ai_disclosure.uses_live_generated_ai 未测");
      } else if (aiDisc.uses_live_generated_ai === true) {
        if (!nonEmptyStr(aiDisc.guardrails_description)) {
          st10S.push("fail");
          st10N.push("使用实时生成 AI 但缺少防护措施说明");
        } else {
          st10S.push("pass");
        }
      } else {
        st10S.push("pass");
      }

      if (!nonEmptyStr(aiDisc.ledger_path)) {
        st10S.push("untested");
        st10N.push("ai_disclosure.ledger_path 未填");
      } else {
        st10S.push("pass");
      }

      var aiBools = [
        ["ledger_matches_survey", true, "AI 台账与问卷一致"],
        ["watermark_or_prompt_residue", false, "无 AI 水印或提示词残留"],
        ["rights_cleared", true, "素材版权清晰"]
      ];
      for (var abi = 0; abi < aiBools.length; abi += 1) {
        var abk = aiBools[abi][0];
        var abexp = aiBools[abi][1];
        var abdesc = aiBools[abi][2];
        if (aiDisc[abk] === null || aiDisc[abk] === undefined) {
          st10S.push("untested");
          st10N.push("ai_disclosure." + abk + " 未测");
        } else if (aiDisc[abk] !== abexp) {
          st10S.push("fail");
          st10N.push(abdesc + " 不达标 (ai_disclosure." + abk + "=" + aiDisc[abk] + ")");
        } else {
          st10S.push("pass");
        }
      }

      addCheck("steam_st10", "Steam ST10 内容调查与 AI 披露", combineStatuses(st10S), st10N.length === 0 ? "ST10 通过" : st10N.join("；"));
    }

    // ST11: Min spec & build id
    if (activeOrNA("ST11", "系统需求与构建一致")) {
      var st11S = [];
      var st11N = [];
      if (!nonEmptyStr(build.min_spec)) {
        st11S.push("untested");
        st11N.push("build.min_spec 未填");
      } else {
        st11S.push("pass");
      }
      if (!nonEmptyStr(build.build_id)) {
        st11S.push("untested");
        st11N.push("build.build_id 未填");
      } else {
        st11S.push("pass");
      }
      addCheck("steam_st11", "Steam ST11 最低配置与构建标识", combineStatuses(st11S), st11N.length === 0 ? "ST11 通过" : st11N.join("；"));
    }

    // ST12: Local save & Steam Cloud (S2)
    if (activeOrNA("ST12", "本地存档与云存档")) {
      var st12S = [];
      var st12N = [];
      if (build.local_save_ok === null || build.local_save_ok === undefined) {
        st12S.push("untested");
        st12N.push("build.local_save_ok 未测");
      } else if (build.local_save_ok !== true) {
        st12S.push("fail");
        st12N.push("本地存档强退会丢进度");
      } else {
        st12S.push("pass");
      }

      if (build.steam_cloud_declared === null || build.steam_cloud_declared === undefined) {
        st12S.push("untested");
        st12N.push("build.steam_cloud_declared 未测");
      } else if (build.steam_cloud_declared === true) {
        if (build.steam_cloud_sync_ok === null || build.steam_cloud_sync_ok === undefined) {
          st12S.push("untested");
          st12N.push("声明云存档但 steam_cloud_sync_ok 未测");
        } else if (build.steam_cloud_sync_ok !== true) {
          st12S.push("fail");
          st12N.push("Steam Cloud 两机同步失败");
        } else {
          st12S.push("pass");
        }
      } else {
        st12S.push("pass");
      }
      addCheck("steam_st12", "Steam ST12 存档与云同步", combineStatuses(st12S), st12N.length === 0 ? "ST12 通过" : st12N.join("；"));
    }

    // Optional explicit human calibration gate check when caller passes boolean `humanCalOk` on S2
    if (stage === "S2" && typeof humanCalOk === "boolean") {
      if (humanCalOk) {
        addCheck("steam_human_calibration", "Steam S2 真人校准", "pass", "S2 真人校准已通过");
      } else {
        addCheck("steam_human_calibration", "Steam S2 真人校准", "fail", "S2 正式发售档要求同轮真人校准");
      }
    }

    return {
      stage: stage,
      applicability: app,
      status: combineStatuses(checks.map(function (c) { return c.status; })),
      checks: checks,
      blocking_reasons: blockingReasons
    };
  }

  var api = {
    applicability: applicability,
    check: check
  };

  global.PlaytestSteam = api;
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
