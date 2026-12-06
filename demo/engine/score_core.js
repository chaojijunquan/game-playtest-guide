/* Pure JS 13-Dimension Scheme A Scoring & 7-Profile Gate Engine (Contract C2).
 * Zero dependencies; file:// <script src> compatible; reads ALL weights & thresholds from PLAYTEST_RULES.
 */
(function (global) {
  "use strict";

  var LEGACY_12_DIMS = [
    "D1", "D2", "D3", "D4", "D5", "D6", "D7", "D8", "D9", "D10", "D11", "D12"
  ];

  var UNIVERSAL_CORE_DIMS = ["D1", "D2", "D11A", "D12"];

  var STEAM_VETO_PREFIX = {
    error_or_crash: "v01_error_or_crash",
    lookalike_majority: "v02_lookalike_majority",
    ai_watermark_or_garbled_text: "v03_ai_watermark_or_garbled_text",
    chinese_only_ui: "v04_chinese_only_ui",
    d11a_below_floor_or_core_untested: "v05_d11a_below_floor_or_core_untested",
    active_p0_or_blocking_bug: "v06_active_p0_or_blocking_bug",
    ai_disclosure_missing_or_false: "v07_ai_disclosure_missing_or_false",
    capsule_disallowed_content: "v08_capsule_disallowed_content",
    screenshots_or_trailer_invalid: "v09_screenshots_or_trailer_invalid",
    store_build_mismatch: "v10_store_build_mismatch",
    install_launch_exit_fail: "v11_install_launch_exit_fail",
    review_prompt_ads_paid_demo: "v12_review_prompt_ads_paid_demo",
    blockchain_or_unlicensed_assets: "v13_blockchain_or_unlicensed_assets",
    input_incomplete: "v14_input_incomplete",
    first_2h_softlock_or_retention_fail: "v15_first_2h_softlock_or_retention_fail"
  };

  var STEAM_STAGE_VETO_EXCLUSIONS = {
    S0: {
      error_or_crash: true,
      chinese_only_ui: true,
      d11a_below_floor_or_core_untested: true,
      active_p0_or_blocking_bug: true,
      store_build_mismatch: true,
      install_launch_exit_fail: true,
      review_prompt_ads_paid_demo: true,
      input_incomplete: true,
      first_2h_softlock_or_retention_fail: true
    },
    S1: {
      first_2h_softlock_or_retention_fail: true
    },
    S2: {}
  };

  var STEAM_EXTERNAL_ACTION_NOTICE =
    "放行不等于批准。Steamworks、付 $100、开商店页、上传构建、报名 Next Fest、发售，均须「制作人 / 项目负责人（Owner）」逐次批准。";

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

  function roundHalfUp(value, digits) {
    if (value === null || value === undefined || typeof value === "boolean") {
      return null;
    }
    var n = Number(value);
    if (!Number.isFinite(n)) {
      return null;
    }
    var d = digits === undefined ? 2 : digits;
    var snapped = Math.round(n * 1e6) / 1e6;
    if (d <= 0) {
      return snapped < 0 ? -Math.floor(-snapped + 0.5) : Math.floor(snapped + 0.5);
    }
    var fixed6 = snapped.toFixed(6);
    var sign = fixed6[0] === "-" ? -1 : 1;
    var absStr = sign < 0 ? fixed6.slice(1) : fixed6;
    var parts = absStr.split(".");
    var intPart = parts[0];
    var fracPart = (parts[1] || "") + "000000";
    var keep = fracPart.slice(0, d);
    var nextDigit = parseInt(fracPart[d] || "0", 10);
    var scaled = parseInt(intPart + keep, 10);
    if (nextDigit >= 5) {
      scaled += 1;
    }
    return (sign * scaled) / Math.pow(10, d);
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

  function getCoreDims(rules, genre) {
    var r = getRules(rules);
    var out = [];
    if (genre && r.genres && r.genres[genre] && Array.isArray(r.genres[genre].core_dims)) {
      var gd = r.genres[genre].core_dims;
      for (var i = 0; i < gd.length; i += 1) {
        if (out.indexOf(gd[i]) === -1) out.push(gd[i]);
      }
      if (out.indexOf("D11A") === -1) out.push("D11A");
      if (out.indexOf("D12") === -1) out.push("D12");
      return out;
    }
    return UNIVERSAL_CORE_DIMS.slice();
  }

  function capByEvidence(score, evidenceLevel, rules) {
    var r = getRules(rules);
    var evCaps = r.evidence_caps;
    var ev = evidenceLevel ? String(evidenceLevel).toUpperCase() : null;
    if (ev === "E0") {
      return {
        score: null,
        capped: true,
        sampleInsufficient: false,
        reason: "证据等级 E0 -> 未测（不记 0）"
      };
    }
    var n = asNumber(score);
    if (n === null) {
      return { score: null, capped: false, sampleInsufficient: false, reason: null };
    }
    var eff = Math.max(0, Math.min(5, n));
    if (ev && Object.prototype.hasOwnProperty.call(evCaps, ev) && evCaps[ev] !== null) {
      var capVal = Number(evCaps[ev]);
      var isE1 = ev === "E1";
      var wasCapped = eff > capVal;
      if (wasCapped) eff = capVal;
      return {
        score: eff,
        capped: wasCapped || isE1,
        sampleInsufficient: isE1,
        reason: isE1
          ? "证据等级 E1（样本不足）封顶 " + capVal.toFixed(1)
          : (wasCapped ? "证据等级 " + ev + " 封顶 " + capVal.toFixed(1) : null)
      };
    }
    return { score: eff, capped: false, sampleInsufficient: false, reason: null };
  }

  function capMissingSub(dim, score, missingSubmetric, rules) {
    var r = getRules(rules);
    var missCaps = r.missing_submetric_caps;
    var n = asNumber(score);
    if (n === null || !missingSubmetric || !Object.prototype.hasOwnProperty.call(missCaps, dim)) {
      return { score: n, capped: false, sampleInsufficient: false, reason: null };
    }
    var mCap = Number(missCaps[dim]);
    var eff = n > mCap ? mCap : n;
    return {
      score: eff,
      capped: true,
      sampleInsufficient: dim === "D11A",
      reason: dim + " 缺少子指标，封顶 " + mCap.toFixed(1)
    };
  }

  function capSubjective(dim, score, calibrated, rules, rater) {
    var r = getRules(rules);
    var subjDims = r.subjective_dims || [];
    var botCap = Number(r.bot_subjective_cap);
    var n = asNumber(score);
    if (n === null) {
      return { score: null, capped: false, reason: null };
    }
    var unlocked = Boolean(calibrated) || String(rater || "").toLowerCase() === "owner";
    if (subjDims.indexOf(dim) !== -1 && !unlocked && n > botCap) {
      return {
        score: botCap,
        capped: true,
        reason: "主观维 " + dim + " 无真人校准，Bot 硬封顶 " + botCap.toFixed(1)
      };
    }
    return { score: n, capped: false, reason: null };
  }

  function extractCalSubScore(rec, subKey) {
    if (Object.prototype.hasOwnProperty.call(rec, subKey)) {
      var v = rec[subKey];
      if (v && typeof v === "object") {
        return asNumber(v.human_score !== undefined ? v.human_score : v.score);
      }
      return asNumber(v);
    }
    if (rec.dimensions && rec.dimensions.D11A && rec.dimensions.D11A.subanchors && rec.dimensions.D11A.subanchors[subKey] !== undefined) {
      var se = rec.dimensions.D11A.subanchors[subKey];
      if (se && typeof se === "object") {
        return asNumber(se.human_score !== undefined ? se.human_score : se.score);
      }
      return asNumber(se);
    }
    return null;
  }

  function evaluateHumanCalibration(calibration, rules, minReviewers, targetRound) {
    var r = getRules(rules);
    var minRev = minReviewers !== undefined
      ? Number(minReviewers)
      : Number((r.steam && r.steam.thresholds && r.steam.thresholds.human_calibration_min_reviewers) || 3);
    var subKeys = Object.keys(r.d11a_sub_weights);
    var subjDims = r.subjective_dims || [];
    var emptyUnlocks = {};
    for (var eu = 0; eu < subjDims.length; eu += 1) emptyUnlocks[subjDims[eu]] = false;

    function invalidResult(reason, hRevs, oRevs) {
      return {
        valid: false,
        has_owner: false,
        qualifying_round: null,
        human_reviewers: hRevs || [],
        owner_reviewers: oRevs || [],
        min_reviewers: minRev,
        subanchor_scores: {},
        subjective_dim_unlocks: Object.assign({}, emptyUnlocks),
        reason: reason
      };
    }

    if (calibration === null || calibration === undefined) {
      return invalidResult("未提供真人校准记录");
    }

    if (typeof calibration === "boolean") {
      return invalidResult(
        calibration
          ? "严禁仅凭布尔 calibrated 标志解锁主观高分或校准门槛（须提供同轮完整真人校准记录）"
          : "未校准（纯 Bot）"
      );
    }

    var rawRecords = null;
    if (Array.isArray(calibration)) {
      rawRecords = calibration;
    } else if (typeof calibration === "object" && Array.isArray(calibration.records)) {
      rawRecords = calibration.records;
    } else {
      return invalidResult("真人校准对象缺少有效 records 记录列表");
    }

    if (rawRecords.length === 0) {
      return invalidResult("真人校准 records 为空");
    }

    var effTarget = String(targetRound || "").trim();
    if (!effTarget && typeof calibration === "object" && !Array.isArray(calibration) && typeof calibration.round === "string") {
      effTarget = calibration.round.trim();
    }
    var effTargetKey = effTarget.toLowerCase();

    function normRev(name) {
      var s = String(name || "");
      if (s.normalize) s = s.normalize("NFKC");
      return s.trim().toLowerCase().replace(/\s+/g, " ");
    }
    function hasEvReason(rec, entry) {
      var recEv = String((rec && (rec.evidence || rec.reference)) || "").trim();
      var recRe = String((rec && rec.reason) || "").trim();
      var eEv = entry && typeof entry === "object" ? String(entry.evidence || entry.reference || "").trim() : "";
      var eRe = entry && typeof entry === "object" ? String(entry.reason || "").trim() : "";
      return Boolean((eEv || recEv) && (eRe || recRe));
    }
    function calDimScore(rec, dim) {
      var dims = rec && typeof rec.dimensions === "object" ? rec.dimensions : null;
      var entry = dims && dims[dim] !== undefined ? dims[dim] : rec[dim];
      if (entry && typeof entry === "object") {
        var v = asNumber(entry.human_score !== undefined ? entry.human_score : entry.score);
        return v !== null && hasEvReason(rec, entry) ? v : null;
      }
      var vn = asNumber(entry);
      return vn !== null && hasEvReason(rec, null) ? vn : null;
    }
    function calSubScore(rec, sub) {
      var sv = extractCalSubScore(rec, sub);
      if (sv === null) return null;
      var subEntry = null;
      if (rec && rec.dimensions && rec.dimensions.D11A && rec.dimensions.D11A.subanchors) {
        subEntry = rec.dimensions.D11A.subanchors[sub];
      } else if (rec && rec.subanchors) {
        subEntry = rec.subanchors[sub];
      } else if (rec) {
        subEntry = rec[sub];
      }
      return hasEvReason(rec, subEntry) ? sv : null;
    }

    var dimOwner = {};
    var dimHuman = {};
    var roundDisplay = {};
    var missingRoundCnt = 0;
    var wrongRoundCnt = 0;

    for (var i = 0; i < rawRecords.length; i += 1) {
      var rec = rawRecords[i];
      if (!rec || typeof rec !== "object") continue;
      var reviewer = String(rec.reviewer || "").trim();
      var rtype = String(rec.reviewer_type || "").trim().toLowerCase();
      var rnd = String(rec.round || "").trim();
      if (!reviewer || (rtype !== "owner" && rtype !== "human")) continue;
      if (!rnd) {
        missingRoundCnt += 1;
        continue;
      }
      var rndKey = rnd.toLowerCase();
      if (effTargetKey && rndKey !== effTargetKey) {
        wrongRoundCnt += 1;
        continue;
      }
      if (!roundDisplay[rndKey]) roundDisplay[rndKey] = rnd;
      var revKey = normRev(reviewer);
      var tMap = rtype === "owner" ? dimOwner : dimHuman;

      var allSubsOk = subKeys.length > 0;
      for (var sj = 0; sj < subKeys.length; sj += 1) {
        if (calSubScore(rec, subKeys[sj]) === null) {
          allSubsOk = false;
          break;
        }
      }
      if (allSubsOk) {
        if (!tMap[rndKey]) tMap[rndKey] = {};
        if (!tMap[rndKey].D11A) tMap[rndKey].D11A = {};
        if (!tMap[rndKey].D11A[revKey]) tMap[rndKey].D11A[revKey] = rec;
      }
      var nonArtSubj = ["D3", "D10", "D11B"];
      for (var dj = 0; dj < nonArtSubj.length; dj += 1) {
        var sd = nonArtSubj[dj];
        if (calDimScore(rec, sd) !== null) {
          if (!tMap[rndKey]) tMap[rndKey] = {};
          if (!tMap[rndKey][sd]) tMap[rndKey][sd] = {};
          if (!tMap[rndKey][sd][revKey]) tMap[rndKey][sd][revKey] = rec;
        }
      }
    }

    var roundSet = {};
    Object.keys(dimOwner).forEach(function (k) { roundSet[k] = true; });
    Object.keys(dimHuman).forEach(function (k) { roundSet[k] = true; });
    var allRounds = Object.keys(roundSet).sort();

    function roundDimOk(rk, sd) {
      var oD = (dimOwner[rk] && dimOwner[rk][sd]) || {};
      var hD = (dimHuman[rk] && dimHuman[rk][sd]) || {};
      if (Object.keys(oD).length >= 1) return { ok: true, owner: true };
      if (Object.keys(hD).length >= minRev) return { ok: true, owner: false };
      return { ok: false, owner: false };
    }

    var qRound = null;
    var bestScore = -1;
    for (var ri = 0; ri < allRounds.length; ri += 1) {
      var rk = allRounds[ri];
      var d11 = roundDimOk(rk, "D11A");
      var cnt = 0;
      for (var uj = 0; uj < subjDims.length; uj += 1) {
        if (roundDimOk(rk, subjDims[uj]).ok) cnt += 1;
      }
      if (cnt === 0) continue;
      var sc = (d11.ok ? 100 : 0) + (d11.owner ? 10 : 0) + cnt;
      if (sc > bestScore) {
        bestScore = sc;
        qRound = rk;
      }
    }

    if (qRound === null) {
      var bestH = 0;
      var hRevSet = {};
      Object.keys(dimHuman).forEach(function (k) {
        var d11h = (dimHuman[k] && dimHuman[k].D11A) || {};
        var names = Object.keys(d11h);
        if (names.length > bestH) bestH = names.length;
        names.forEach(function (nm) { hRevSet[nm] = true; });
      });
      var extras = [];
      if (missingRoundCnt > 0) extras.push(missingRoundCnt + " 条记录缺失 round 已拒收");
      if (wrongRoundCnt > 0) extras.push(wrongRoundCnt + " 条跨轮记录与当前轮次不匹配");
      return invalidResult(
        "同轮有效真人校准不足：当前最多 " + bestH + " 人，要求 >= " + minRev + " 人或 1 条同轮完整 owner 记录" + (extras.length ? "（" + extras.join("；") + "）" : ""),
        Object.keys(hRevSet).sort(),
        []
      );
    }

    var unlocks = Object.assign({}, emptyUnlocks);
    var hasOwner = false;
    var oNameSet = {};
    var hNameSet = {};
    for (var uk = 0; uk < subjDims.length; uk += 1) {
      var udim = subjDims[uk];
      var rdOk = roundDimOk(qRound, udim);
      if (rdOk.ok) {
        unlocks[udim] = true;
        if (rdOk.owner) hasOwner = true;
      }
      var oM = (dimOwner[qRound] && dimOwner[qRound][udim]) || {};
      var hM = (dimHuman[qRound] && dimHuman[qRound][udim]) || {};
      Object.keys(oM).forEach(function (nm) { oNameSet[String(oM[nm].reviewer || nm).trim()] = true; });
      Object.keys(hM).forEach(function (nm) { hNameSet[String(hM[nm].reviewer || nm).trim()] = true; });
    }

    var subScores = {};
    if (unlocks.D11A) {
      var d11o = (dimOwner[qRound] && dimOwner[qRound].D11A) || {};
      var d11h = (dimHuman[qRound] && dimHuman[qRound].D11A) || {};
      var srcMap = Object.keys(d11o).length > 0 ? d11o : d11h;
      var srcRecs = Object.keys(srcMap).sort().map(function (n) { return srcMap[n]; });
      for (var si = 0; si < subKeys.length; si += 1) {
        var sk = subKeys[si];
        var vals = [];
        for (var sr = 0; sr < srcRecs.length; sr += 1) {
          var sv = calSubScore(srcRecs[sr], sk);
          if (sv !== null) vals.push(sv);
        }
        if (vals.length > 0) {
          var sum = 0;
          for (var vi = 0; vi < vals.length; vi += 1) sum += vals[vi];
          subScores[sk] = sum / vals.length;
        }
      }
    }

    var oNames = Object.keys(oNameSet).sort();
    var hNames = Object.keys(hNameSet).sort();
    var unlockedList = subjDims.filter(function (d) { return unlocks[d]; });
    return {
      valid: true,
      has_owner: hasOwner,
      qualifying_round: roundDisplay[qRound] || qRound,
      human_reviewers: hNames,
      owner_reviewers: oNames,
      min_reviewers: minRev,
      subanchor_scores: subScores,
      subjective_dim_unlocks: unlocks,
      reason: hasOwner
        ? "已通过同轮 owner 校准（" + oNames.join(", ") + "；解锁：" + unlockedList.join(", ") + "）"
        : "已通过同轮 " + hNames.length + " 位去重真人校准（解锁：" + unlockedList.join(", ") + "）"
    };
  }

  function legacyAverage12(dimScores, legacyD11) {
    var vals = [];
    for (var i = 0; i < LEGACY_12_DIMS.length; i += 1) {
      var d = LEGACY_12_DIMS[i];
      if (d === "D11") {
        var ld11 = asNumber(legacyD11);
        if (ld11 !== null) {
          vals.push(ld11);
        } else if (asNumber(dimScores.D11) !== null) {
          vals.push(asNumber(dimScores.D11));
        } else {
          var parts = [];
          if (asNumber(dimScores.D11A) !== null) parts.push(asNumber(dimScores.D11A));
          if (asNumber(dimScores.D11B) !== null) parts.push(asNumber(dimScores.D11B));
          if (parts.length > 0) {
            var ps = 0;
            for (var p = 0; p < parts.length; p += 1) ps += parts[p];
            vals.push(ps / parts.length);
          }
        }
      } else {
        var v = asNumber(dimScores[d]);
        if (v !== null) vals.push(v);
      }
    }
    if (vals.length === 0) return null;
    var tot = 0;
    for (var j = 0; j < vals.length; j += 1) tot += vals[j];
    return tot / vals.length;
  }

  function weighted(dimScores, notApplicable, rules, opts) {
    var r = getRules(rules);
    var options = opts && typeof opts === "object" ? opts : {};
    var scoringVersion = options.scoringVersion || r.scoring_version;
    var isEqual = scoringVersion === "v2.0-equal";
    var legAvg = legacyAverage12(dimScores, options.legacyD11);
    var naInput = Array.isArray(notApplicable) ? notApplicable : [];

    if (isEqual) {
      var protEq = options.coreDims || ["D1", "D2", "D12"];
      var naEq = {};
      var rejEq = [];
      for (var ei = 0; ei < naInput.length; ei += 1) {
        var ed = String(naInput[ei]);
        if (protEq.indexOf(ed) !== -1) rejEq.push(ed);
        else if (LEGACY_12_DIMS.indexOf(ed) !== -1) naEq[ed] = true;
      }
      var appEq = LEGACY_12_DIMS.filter(function (d) { return !naEq[d]; });
      var measEq = [];
      var untEq = [];
      for (var ej = 0; ej < appEq.length; ej += 1) {
        var scEq = asNumber(dimScores[appEq[ej]]);
        if (scEq === null) untEq.push(appEq[ej]);
        else measEq.push(scEq);
      }
      var totEq = measEq.length > 0
        ? measEq.reduce(function (a, b) { return a + b; }, 0) / measEq.length
        : null;
      var effWEq = {};
      LEGACY_12_DIMS.forEach(function (d) {
        effWEq[d] = (!naEq[d] && appEq.length > 0) ? 1 / appEq.length : 0;
      });
      return {
        scoring_version: "v2.0-equal",
        total: totEq,
        total_display: roundHalfUp(totEq, 2),
        measured_avg: totEq,
        measured_avg_display: roundHalfUp(totEq, 2),
        complete_total: untEq.length > 0 ? null : totEq,
        incomplete: untEq.length > 0,
        untested_dims: untEq,
        not_applicable: Object.keys(naEq).sort(),
        rejected_not_applicable: rejEq,
        applicable_weight: appEq.length,
        measured_weight: measEq.length,
        effective_weights: effWEq,
        groups: { art: null, gameplay: null, uxtech: null },
        groups_display: { art: null, gameplay: null, uxtech: null },
        group_incomplete: { art: true, gameplay: true, uxtech: true },
        legacy_equal_avg: legAvg,
        legacy_equal_avg_display: roundHalfUp(legAvg, 2)
      };
    }

    var baseWeights = r.scheme_a_weights;
    var allDims = Object.keys(baseWeights);
    var coreDims = options.coreDims || getCoreDims(r, options.genre);
    var naSet = {};
    var rejectedNa = [];

    for (var i = 0; i < naInput.length; i += 1) {
      var d = String(naInput[i]);
      if (coreDims.indexOf(d) !== -1) {
        rejectedNa.push(d);
      } else if (Object.prototype.hasOwnProperty.call(baseWeights, d)) {
        naSet[d] = true;
      }
    }

    var applicableDims = [];
    var applicableWeight = 0;
    for (var j = 0; j < allDims.length; j += 1) {
      var dk = allDims[j];
      if (!naSet[dk]) {
        applicableDims.push(dk);
        applicableWeight += Number(baseWeights[dk]);
      }
    }

    var measuredSum = 0;
    var measuredWeight = 0;
    var untestedDims = [];
    for (var k = 0; k < applicableDims.length; k += 1) {
      var ad = applicableDims[k];
      var sc = asNumber(dimScores[ad]);
      if (sc === null) {
        untestedDims.push(ad);
      } else {
        measuredSum += sc * Number(baseWeights[ad]);
        measuredWeight += Number(baseWeights[ad]);
      }
    }

    var total = measuredWeight > 0 ? measuredSum / measuredWeight : null;
    var incomplete = untestedDims.length > 0;

    var effWeights = {};
    for (var m = 0; m < allDims.length; m += 1) {
      var wd = allDims[m];
      effWeights[wd] = (naSet[wd] || applicableWeight === 0) ? 0.0 : Number(baseWeights[wd]) / applicableWeight;
    }

    var groupsOut = {};
    var groupsDisplay = {};
    var groupIncomplete = {};
    var groupKeys = Object.keys(r.groups);
    for (var g = 0; g < groupKeys.length; g += 1) {
      var gName = groupKeys[g];
      var gDims = (r.groups[gName].dims || []).filter(function (dimName) { return !naSet[dimName]; });
      var gSum = 0;
      var gW = 0;
      var gMissing = false;
      for (var gi = 0; gi < gDims.length; gi += 1) {
        var gs = asNumber(dimScores[gDims[gi]]);
        if (gs === null) {
          gMissing = true;
        } else {
          gSum += gs * Number(baseWeights[gDims[gi]]);
          gW += Number(baseWeights[gDims[gi]]);
        }
      }
      var gVal = gW > 0 ? gSum / gW : null;
      groupsOut[gName] = gVal;
      groupsDisplay[gName] = roundHalfUp(gVal, 2);
      groupIncomplete[gName] = gMissing || gDims.length === 0;
    }

    return {
      scoring_version: scoringVersion,
      total: total,
      total_display: roundHalfUp(total, 2),
      measured_avg: total,
      measured_avg_display: roundHalfUp(total, 2),
      complete_total: incomplete ? null : total,
      incomplete: incomplete,
      untested_dims: untestedDims,
      not_applicable: Object.keys(naSet).sort(),
      rejected_not_applicable: rejectedNa,
      applicable_weight: applicableWeight,
      measured_weight: measuredWeight,
      effective_weights: effWeights,
      groups: groupsOut,
      groups_display: groupsDisplay,
      group_incomplete: groupIncomplete,
      legacy_equal_avg: legAvg,
      legacy_equal_avg_display: roundHalfUp(legAvg, 2)
    };
  }

  function lookupVeto(vetoMap, key) {
    if (!vetoMap || typeof vetoMap !== "object") return undefined;
    var candidates = [key];
    if (STEAM_VETO_PREFIX[key]) candidates.push(STEAM_VETO_PREFIX[key]);
    if (key === "similar_code") candidates.push("wechat_similar_code");
    for (var i = 0; i < candidates.length; i += 1) {
      if (Object.prototype.hasOwnProperty.call(vetoMap, candidates[i])) {
        return vetoMap[candidates[i]];
      }
    }
    return undefined;
  }

  function isVetoHit(val) {
    if (val === null || val === undefined) return null;
    if (typeof val === "boolean") return val;
    if (Array.isArray(val)) return val.length > 0;
    return Boolean(val);
  }

  function findActiveBlockingFindings(findings) {
    if (!findings) return [];
    var items = Array.isArray(findings) ? findings : (Array.isArray(findings.items) ? findings.items : []);
    var blockers = [];
    for (var i = 0; i < items.length; i += 1) {
      var it = items[i];
      if (!it || typeof it !== "object") continue;
      if (String(it.status || "").trim().toLowerCase() !== "active") continue;
      var evSt = String(it.evidence_status || "").trim().toLowerCase();
      var conf = String(it.confidence || "").trim().toLowerCase();
      if (evSt !== "confirmed" && conf !== "confirmed") continue;
      var ftype = String(it.type || "").trim().toUpperCase();
      if (ftype === "P0" || (ftype === "B" && it.blocking === true)) {
        blockers.push(it);
      }
    }
    return blockers;
  }

  function gate(platformKey, evaluatedState, rules, opts) {
    var r = getRules(rules);
    var options = opts && typeof opts === "object" ? opts : {};
    var pSpec = (r.platforms && r.platforms[platformKey]) || r.platforms.internal;
    var extras = pSpec.platform_extras || {};
    var isSteam = platformKey.indexOf("steam") === 0;
    var isWechat = platformKey === "wechat" || platformKey === "wechat_ua";
    var stage = isSteam ? (options.stage || extras.stage || (platformKey === "steam_release" ? "S2" : "S1")) : null;
    var isS0 = isSteam && stage === "S0";

    var allDims = Object.keys(r.scheme_a_weights);
    var subKeys = Object.keys(r.d11a_sub_weights);
    var coreDims = options.coreDims || getCoreDims(r, options.genre);
    var wRes = evaluatedState.weighted;
    var dimsMap = evaluatedState.dims || {};
    var d11aObj = evaluatedState.d11a || null;
    var naList = wRes.not_applicable || [];
    var naSet = {};
    naList.forEach(function (d) { naSet[d] = true; });
    var applicableDims = allDims.filter(function (d) { return !naSet[d]; });

    var scores = {};
    var subanchors = {};
    var hasSubanchors = false;
    for (var i = 0; i < allDims.length; i += 1) {
      var d = allDims[i];
      var de = dimsMap[d];
      scores[d] = de && typeof de === "object" ? asNumber(de.effective_score) : asNumber(de);
      if (d === "D11A" && de && de.subanchors) {
        hasSubanchors = true;
        for (var si = 0; si < subKeys.length; si += 1) {
          var sk = subKeys[si];
          var se = de.subanchors[sk];
          subanchors[sk] = se && typeof se === "object" ? asNumber(se.effective_score) : asNumber(se);
        }
      }
    }
    if (!hasSubanchors && d11aObj && d11aObj.subanchors) {
      hasSubanchors = true;
      for (var sj = 0; sj < subKeys.length; sj += 1) {
        var skj = subKeys[sj];
        var sej = d11aObj.subanchors[skj];
        subanchors[skj] = sej && typeof sej === "object" ? asNumber(sej.effective_score) : asNumber(sej);
      }
    }

    var checks = [];
    var blockingReasons = [];
    function addCheck(id, label, status, detail, section) {
      checks.push({ id: id, label: label, status: status, detail: detail, section: section });
      if (status === "fail" || status === "untested") {
        blockingReasons.push(detail);
      }
    }

    var normalErrors = Number(evaluatedState.errors_under_normal_load || 0);
    var ev = options.evidence && typeof options.evidence === "object" ? options.evidence : null;
    var steamEv = options.steamEvidence || (ev && ev.steam) || null;
    if (steamEv && steamEv.build) {
      var ec = asNumber(steamEv.build.error_count);
      var cc = asNumber(steamEv.build.crash_count);
      if (ec !== null && ec > normalErrors) normalErrors = ec;
      if (cc !== null && cc > normalErrors) normalErrors = cc;
    }

    var calValid = Boolean(evaluatedState.calibrated);
    var calInfo = evaluatedState.calibration || { reason: calValid ? "已校准" : "未校准" };
    var strictEvidence = Boolean(options.strictEvidence);

    // 1. Score checks
    if (isS0) {
      addCheck("weighted_score", "加权总分", "not_applicable", "S0 商店页公开前不算加权总分，仅查美术闸门与素材/内容调查合规", "score");
    } else {
      var wMin = Number(pSpec.weighted_min);
      if (wRes.total === null) {
        addCheck("weighted_score", "加权总分", "untested", "加权总分未测（要求 >= " + wMin.toFixed(2) + "）", "score");
      } else if (wRes.total + 1e-9 < wMin) {
        addCheck("weighted_score", "加权总分", "fail", "加权总分 " + roundHalfUp(wRes.total, 2).toFixed(2) + " < " + wMin.toFixed(2), "score");
      } else if (wRes.incomplete) {
        addCheck(
          "weighted_score",
          "加权总分",
          "untested",
          "已测加权分 " + roundHalfUp(wRes.total, 2).toFixed(2) + " >= " + wMin.toFixed(2) + "，但存在未测维度 (" + wRes.untested_dims.join(", ") + ")，不完整不放行",
          "score"
        );
      } else {
        addCheck("weighted_score", "加权总分", "pass", "加权总分 " + roundHalfUp(wRes.total, 2).toFixed(2) + " >= " + wMin.toFixed(2), "score");
      }

      // D11A min
      var d11aMin = Number(pSpec.d11a_min);
      var d11aV = scores.D11A;
      if (d11aV === null) {
        addCheck("d11a_min", "D11A 美术品质底线", "untested", "D11A 未测（要求 >= " + d11aMin.toFixed(1) + "）", "score");
      } else if (d11aV + 1e-9 < d11aMin) {
        addCheck("d11a_min", "D11A 美术品质底线", "fail", "D11A=" + roundHalfUp(d11aV, 2).toFixed(2) + " < 底线 " + d11aMin.toFixed(1), "score");
      } else {
        addCheck("d11a_min", "D11A 美术品质底线", "pass", "D11A=" + roundHalfUp(d11aV, 2).toFixed(2) + " >= 底线 " + d11aMin.toFixed(1), "score");
      }

      // A1-A6 subanchor min + overrides
      if (hasSubanchors && pSpec.a_sub_min !== null && pSpec.a_sub_min !== undefined) {
        var subStatuses = [];
        var subNotes = [];
        var overrides = pSpec.a_sub_overrides || {};
        for (var ai = 0; ai < subKeys.length; ai += 1) {
          var ak = subKeys[ai];
          var reqSub = Number(Object.prototype.hasOwnProperty.call(overrides, ak) ? overrides[ak] : pSpec.a_sub_min);
          var sv = subanchors[ak];
          if (sv === null || sv === undefined) {
            subStatuses.push("untested");
            subNotes.push(ak + " 未测（要求 >= " + reqSub.toFixed(1) + "）");
          } else if (sv + 1e-9 < reqSub) {
            subStatuses.push("fail");
            subNotes.push(ak + "=" + sv.toFixed(2) + " < " + reqSub.toFixed(1));
          } else {
            subStatuses.push("pass");
          }
        }
        addCheck("d11a_subanchors", "D11A 子锚点 A1–A6 底线", combineStatuses(subStatuses), subNotes.length === 0 ? "A1–A6 全部达标" : subNotes.join("；"), "score");
      }

      // D3 min
      var d3Min = Number(pSpec.d3_min);
      if (naSet.D3) {
        addCheck("d3_min", "D3 打击感底线", "not_applicable", "D3 不适用", "score");
      } else if (scores.D3 === null) {
        addCheck("d3_min", "D3 打击感底线", "untested", "D3 未测（要求 >= " + d3Min.toFixed(1) + "）", "score");
      } else if (scores.D3 + 1e-9 < d3Min) {
        addCheck("d3_min", "D3 打击感底线", "fail", "D3=" + scores.D3.toFixed(2) + " < " + d3Min.toFixed(1), "score");
      } else {
        addCheck("d3_min", "D3 打击感底线", "pass", "D3=" + scores.D3.toFixed(2) + " >= " + d3Min.toFixed(1), "score");
      }

      // Gameplay group subtotal
      if (pSpec.gameplay_group_min === null || pSpec.gameplay_group_min === undefined) {
        addCheck("gameplay_group_min", "玩法组小计", "not_applicable", platformKey + " 不单独设玩法组小计线", "score");
      } else {
        var gpMin = Number(pSpec.gameplay_group_min);
        var gpVal = wRes.groups.gameplay;
        if (gpVal === null) {
          addCheck("gameplay_group_min", "玩法组小计", "untested", "玩法组小计未测（要求 >= " + gpMin.toFixed(1) + "）", "score");
        } else if (gpVal + 1e-9 < gpMin) {
          addCheck("gameplay_group_min", "玩法组小计", "fail", "玩法组小计 " + roundHalfUp(gpVal, 2).toFixed(2) + " < " + gpMin.toFixed(1), "score");
        } else if (wRes.group_incomplete.gameplay) {
          addCheck("gameplay_group_min", "玩法组小计", "untested", "玩法组存在未测维度（当前已测均值 " + roundHalfUp(gpVal, 2).toFixed(2) + "）", "score");
        } else {
          addCheck("gameplay_group_min", "玩法组小计", "pass", "玩法组小计 " + roundHalfUp(gpVal, 2).toFixed(2) + " >= " + gpMin.toFixed(1), "score");
        }
      }

      // All dims min
      var allMin = Number(pSpec.all_dims_min);
      var allS = [];
      var allN = [];
      for (var adI = 0; adI < applicableDims.length; adI += 1) {
        var adk = applicableDims[adI];
        var adv = scores[adk];
        if (adv === null) {
          allS.push("untested");
          allN.push(adk + " 未测");
        } else if (adv + 1e-9 < allMin) {
          allS.push("fail");
          allN.push(adk + "=" + adv.toFixed(2) + " < " + allMin.toFixed(1));
        } else {
          allS.push("pass");
        }
      }
      addCheck("all_dims_min", "全维底线", combineStatuses(allS), allN.length === 0 ? "全部适用维度 >= " + allMin.toFixed(1) : allN.join("；"), "score");

      // D12 & D2 min
      var pairSpecs = [
        ["D12", "d12_min", "D12 稳定与技术底线"],
        ["D2", "d2_min", "D2 操控响应底线"]
      ];
      for (var pi = 0; pi < pairSpecs.length; pi += 1) {
        var pd = pairSpecs[pi][0];
        var pk = pairSpecs[pi][1];
        var pl = pairSpecs[pi][2];
        var reqP = Number(pSpec[pk]);
        var pv = scores[pd];
        if (pv === null) {
          addCheck(pk, pl, "untested", pd + " 未测（要求 >= " + reqP.toFixed(1) + "）", "score");
        } else if (pv + 1e-9 < reqP) {
          addCheck(pk, pl, "fail", pd + "=" + pv.toFixed(2) + " < " + reqP.toFixed(1), "score");
        } else {
          addCheck(pk, pl, "pass", pd + "=" + pv.toFixed(2) + " >= " + reqP.toFixed(1), "score");
        }
      }

      // Per-dimension targets
      var enablePerDim = extras.per_dimension_targets !== false;
      if (enablePerDim) {
        var dtMap = pSpec.dimension_targets || {};
        var dtS = [];
        var dtN = [];
        for (var di = 0; di < applicableDims.length; di += 1) {
          var dimK = applicableDims[di];
          var targetV = Math.max(allMin, Number(dtMap[dimK] !== undefined ? dtMap[dimK] : allMin));
          var dv = scores[dimK];
          if (dv === null) {
            dtS.push("untested");
            dtN.push(dimK + " 未测（目标 >= " + targetV.toFixed(1) + "）");
          } else if (dv + 1e-9 < targetV) {
            dtS.push("fail");
            dtN.push(dimK + "=" + dv.toFixed(2) + " < 目标 " + targetV.toFixed(1));
          } else {
            dtS.push("pass");
          }
        }
        addCheck("dimension_targets", "平台逐维目标", combineStatuses(dtS), dtN.length === 0 ? "全部适用维度达到平台逐维目标" : dtN.join("；"), "score");
      } else {
        addCheck("dimension_targets", "平台逐维目标", "not_applicable", platformKey + " 档不启用逐维目标", "score");
      }

      // Core dims tested
      var untestedCore = coreDims.filter(function (cd) { return scores[cd] === null; });
      if (untestedCore.length > 0) {
        addCheck("core_dims_tested", "核心维度完整取证", "untested", "核心维未测（阻断放行）：" + untestedCore.join(", "), "score");
      } else {
        addCheck("core_dims_tested", "核心维度完整取证", "pass", "核心维 (" + coreDims.join(", ") + ") 均已取证", "score");
      }

      // Human calibration requirement
      if (pSpec.require_human_calibration) {
        if (calValid) {
          addCheck("human_calibration", "真人评分校准", "pass", calInfo.reason || "已通过真人校准", "score");
        } else {
          addCheck("human_calibration", "真人评分校准", "fail", platformKey + " 要求同轮真人校准（纯 Bot 上限 " + Number(r.bot_only_ceiling).toFixed(2) + "）：" + (calInfo.reason || ""), "score");
        }
      }
    }

    // 2. Stability, dispute & active blocking findings
    var errMax = Number(pSpec.normal_load_errors_max || 0);
    if (!isS0) {
      if (normalErrors > errMax) {
        addCheck("normal_load_errors", "正常负载 0 报错", "fail", "正常负载报错数 " + normalErrors + " > " + errMax, "quality");
      } else {
        addCheck("normal_load_errors", "正常负载 0 报错", "pass", "正常负载 0 报错", "quality");
      }
    }
    if (evaluatedState.disputed === true) {
      addCheck("review_dispute", "主复评一致性", "fail", "主复评存在未解决分歧（均值差 > 0.3 或单项差 > 1.0，绝不取平均）", "quality");
    }

    var activeBlockers = findActiveBlockingFindings(options.findings);
    if (activeBlockers.length > 0) {
      var bids = activeBlockers.map(function (b) { return String(b.id || b.type); });
      addCheck("active_p0_or_blocking_bug", "活跃确认 P0/阻断故障", "fail", "存在活跃已确认 P0 或阻断 B：" + bids.join(", "), "quality");
    } else {
      addCheck("active_p0_or_blocking_bug", "活跃确认 P0/阻断故障", "pass", "无活跃已确认 P0 或阻断 B", "quality");
    }

    // 3. Platform vetoes
    var vetoMap = (ev && ev.veto && typeof ev.veto === "object") ? ev.veto : {};
    var vetoKeys = Array.isArray(pSpec.veto_keys) ? pSpec.veto_keys : [];
    var vetoMissMode = String(extras.veto_missing || "untested");
    var stageExcl = isSteam ? (STEAM_STAGE_VETO_EXCLUSIONS[stage] || {}) : {};
    var runFullEvidence = strictEvidence || Object.keys(vetoMap).length > 0 || ev !== null || steamEv !== null;

    for (var vi = 0; vi < vetoKeys.length; vi += 1) {
      var vk = vetoKeys[vi];
      if (isSteam && stageExcl[vk]) {
        addCheck("veto_" + vk, "否决项 " + vk, "not_applicable", stage + " 档不适用否决项 " + vk, "veto");
        continue;
      }
      var rawV = lookupVeto(vetoMap, vk);
      var hit = isVetoHit(rawV);

      if (vk === "error_or_crash") {
        if (normalErrors > 0) hit = true;
        else if (hit === null && !isS0) hit = false;
      } else if (vk === "active_p0_or_blocking_bug") {
        if (activeBlockers.length > 0) hit = true;
        else if (hit === null && !isS0) hit = false;
      } else if (vk === "d11a_below_floor_or_core_untested") {
        if (!isS0) {
          var unc = coreDims.filter(function (cd) { return scores[cd] === null; });
          if (scores.D11A !== null && scores.D11A + 1e-9 < Number(pSpec.d11a_min)) {
            hit = true;
          } else if (unc.length > 0 || scores.D11A === null) {
            hit = null;
          } else if (hit === null) {
            hit = false;
          }
        }
      } else if (vk === "lookalike_majority") {
        if (d11aObj && d11aObj.lookalike_veto === true) hit = true;
      }

      if (hit === true) {
        addCheck("veto_" + vk, "否决项 " + vk, "fail", "命中一票否决项：" + vk, "veto");
      } else if (hit === false) {
        addCheck("veto_" + vk, "否决项 " + vk, "pass", "否决项 " + vk + " 已查无问题", "veto");
      } else if (runFullEvidence) {
        var missSt = vetoMissMode === "warning" ? "warning" : "untested";
        addCheck("veto_" + vk, "否决项 " + vk, missSt, "否决项 " + vk + " 未测（" + (missSt === "warning" ? "内部档仅警告" : "未测不放行") + "）", "veto");
      }
    }

    // 4. WeChat extras
    if (isWechat && runFullEvidence) {
      var wcEv = (ev && ev.wechat && typeof ev.wechat === "object") ? ev.wechat : {};
      var perfMin = Number(extras.perf_score_min);
      var pkgMax = Number(extras.main_package_mb_max);
      var perfV = asNumber(wcEv.perf_score);
      if (perfV === null) {
        addCheck("wechat_perf_score", "微信性能分", "untested", "evidence.wechat.perf_score 未测（要求 >= " + perfMin.toFixed(0) + "）", "wechat");
      } else if (perfV + 1e-9 < perfMin) {
        addCheck("wechat_perf_score", "微信性能分", "fail", "微信性能分 " + perfV.toFixed(1) + " < " + perfMin.toFixed(0), "wechat");
      } else {
        addCheck("wechat_perf_score", "微信性能分", "pass", "微信性能分 " + perfV.toFixed(1) + " >= " + perfMin.toFixed(0), "wechat");
      }
      var pkgV = asNumber(wcEv.main_package_mb);
      if (pkgV === null) {
        addCheck("wechat_main_package_mb", "微信主包体积", "untested", "evidence.wechat.main_package_mb 未测（要求 <= " + pkgMax.toFixed(1) + "MB）", "wechat");
      } else if (pkgV - 1e-9 > pkgMax) {
        addCheck("wechat_main_package_mb", "微信主包体积", "fail", "微信主包 " + pkgV.toFixed(2) + "MB > " + pkgMax.toFixed(1) + "MB", "wechat");
      } else {
        addCheck("wechat_main_package_mb", "微信主包体积", "pass", "微信主包 " + pkgV.toFixed(2) + "MB <= " + pkgMax.toFixed(1) + "MB", "wechat");
      }
    }

    // 5. Steam ST1-ST12 matrix via PlaytestSteam
    if (isSteam && runFullEvidence && global.PlaytestSteam) {
      var stRes = global.PlaytestSteam.check(stage, steamEv || {}, null, r, extras.thresholds);
      for (var sti = 0; sti < stRes.checks.length; sti += 1) {
        var ck = stRes.checks[sti];
        addCheck(ck.id, ck.label, ck.status, ck.detail, ck.section);
      }
    }

    var overallStatus = combineStatuses(checks.map(function (c) { return c.status; }));
    var out = {
      scoring_version: wRes.scoring_version,
      platform_profile: platformKey,
      stage: stage,
      weighted_score: wRes.total,
      weighted_score_display: roundHalfUp(wRes.total, 2),
      measured_avg: wRes.measured_avg,
      incomplete: wRes.incomplete,
      group_scores: wRes.groups,
      legacy_equal_avg: wRes.legacy_equal_avg,
      bot_only_ceiling: Number(r.bot_only_ceiling),
      status: overallStatus,
      blocking_reasons: blockingReasons,
      checks: checks,
      change_log: []
    };
    if (isSteam) {
      out.external_action_notice = STEAM_EXTERNAL_ACTION_NOTICE;
    }
    return out;
  }

  function evaluate(payload, rules) {
    var r = getRules(rules);
    var p = payload && typeof payload === "object" ? payload : {};
    var scoringVersion = String(p.scoring_version || r.scoring_version);

    // Calibration resolution (NEVER unlock subjective dims from bare boolean calibrated/calibration=true without real records!)
    var rawCal = p.calibration;
    var targetRound = typeof p.round === "string" && p.round.trim() ? p.round.trim() : null;
    var calInfo;
    var calibrated;
    if (p.calibrated === false && rawCal === undefined) {
      calInfo = evaluateHumanCalibration(false, r, undefined, targetRound);
      calibrated = false;
    } else if (p.calibrated === false) {
      calInfo = evaluateHumanCalibration(false, r, undefined, targetRound);
      calibrated = false;
    } else {
      calInfo = evaluateHumanCalibration(rawCal !== undefined ? rawCal : p.calibrated, r, undefined, targetRound);
      calibrated = Boolean(calInfo.valid);
    }
    var dimUnlocks = calInfo && calInfo.subjective_dim_unlocks ? calInfo.subjective_dim_unlocks : {};

    var genre = p.genre || null;
    var coreDims = genre ? getCoreDims(r, genre) : UNIVERSAL_CORE_DIMS.slice();
    var naList = Array.isArray(p.not_applicable) ? p.not_applicable.map(String) : [];

    var dimsIn = p.dims || p.dimensions || {};
    Object.keys(dimsIn).forEach(function (dk) {
      var de = dimsIn[dk];
      if (de && typeof de === "object" && de.not_applicable === true && naList.indexOf(dk) === -1) {
        naList.push(dk);
      }
    });

    // Normal load errors
    var normalErrors = 0;
    ["errors_under_normal_load", "normal_load_errors"].forEach(function (ek) {
      var evN = asNumber(p[ek]);
      if (evN !== null && evN > normalErrors) normalErrors = Math.trunc(evN);
    });
    if (p.metrics) {
      var msum = p.metrics.summary || p.metrics;
      ["errors_under_normal_load", "normal_load_errors"].forEach(function (ek) {
        var evN = asNumber(msum[ek]);
        if (evN !== null && evN > normalErrors) normalErrors = Math.trunc(evN);
      });
    }
    if (p.steam_evidence && p.steam_evidence.build) {
      var bec = asNumber(p.steam_evidence.build.error_count);
      var bcc = asNumber(p.steam_evidence.build.crash_count);
      if (bec !== null && bec > normalErrors) normalErrors = Math.trunc(bec);
      if (bcc !== null && bcc > normalErrors) normalErrors = Math.trunc(bcc);
    }

    // D11A subanchor synthesis
    var d11aEntryIn = dimsIn.D11A;
    var d11aSubsIn = null;
    if (d11aEntryIn && typeof d11aEntryIn === "object" && d11aEntryIn.subanchors && typeof d11aEntryIn.subanchors === "object") {
      d11aSubsIn = d11aEntryIn.subanchors;
    } else if (p.d11a_subanchors && typeof p.d11a_subanchors === "object") {
      d11aSubsIn = p.d11a_subanchors;
    } else if (p.subanchors && typeof p.subanchors === "object") {
      d11aSubsIn = p.subanchors;
    }

    var d11aSynth = null;
    if (d11aSubsIn !== null && global.PlaytestArt) {
      var d11aUnlocked = Boolean(dimUnlocks.D11A);
      var artFlags = Object.assign(
        {
          requireEvidenceRefs: Boolean(p.require_evidence_refs),
          calibrationSubanchors: d11aUnlocked ? calInfo.subanchor_scores : {}
        },
        p.art_metrics || (p.evidence && p.evidence.metrics) || {}
      );
      d11aSynth = global.PlaytestArt.composeD11A(d11aSubsIn, artFlags, d11aUnlocked, r);
    }

    var baseWeights = r.scheme_a_weights;
    var targetDims = scoringVersion === "v2.0-equal" ? LEGACY_12_DIMS : Object.keys(baseWeights);
    var dimResults = {};
    var effScores = {};

    for (var i = 0; i < targetDims.length; i += 1) {
      var dim = targetDims[i];
      var entry = dimsIn[dim];
      var rawS = null;
      var evLvl = "E0";
      var missSub = false;
      var rater = null;
      var note = "";

      if (entry && typeof entry === "object") {
        rawS = asNumber(entry.score);
        evLvl = entry.evidence_level || entry.evidence || null;
        missSub = Boolean(entry.missing_submetric);
        rater = entry.rater || null;
        note = String(entry.deduction_note || entry.reason || "");
      } else if (entry !== undefined && entry !== null) {
        rawS = asNumber(entry);
        evLvl = rawS !== null ? "E3" : "E0";
      }

      var caps = [];
      var sampleInsuff = false;
      var effS = null;

      if (dim === "D11A" && d11aSynth && d11aSynth.effective_score !== null) {
        rawS = d11aSynth.raw_score;
        var baseVal = d11aSynth.effective_score;
        var cEv = capByEvidence(baseVal, evLvl, r);
        effS = cEv.score;
        if (cEv.reason) caps.push(cEv.reason);
        if (cEv.sampleInsufficient) sampleInsuff = true;

        var cMiss = capMissingSub("D11A", effS, missSub || d11aSynth.missing_subanchors.length > 0, r);
        effS = cMiss.score;
        if (cMiss.reason) caps.push(cMiss.reason);
        if (cMiss.sampleInsufficient) sampleInsuff = true;

        var cSub = capSubjective("D11A", effS, Boolean(dimUnlocks.D11A), r, rater);
        effS = cSub.score;
        if (cSub.reason) caps.push(cSub.reason);

        var mergedCaps = d11aSynth.cap_reasons.slice();
        caps.forEach(function (c) {
          if (mergedCaps.indexOf(c) === -1) mergedCaps.push(c);
        });
        caps = mergedCaps;
        sampleInsuff = sampleInsuff || Boolean(d11aSynth.sample_insufficient);
      } else {
        var cEv2 = capByEvidence(rawS, evLvl, r);
        effS = cEv2.score;
        if (cEv2.reason) caps.push(cEv2.reason);
        if (cEv2.sampleInsufficient) sampleInsuff = true;

        var cMiss2 = capMissingSub(dim, effS, missSub, r);
        effS = cMiss2.score;
        if (cMiss2.reason) caps.push(cMiss2.reason);
        if (cMiss2.sampleInsufficient) sampleInsuff = true;

        var cSub2 = capSubjective(dim, effS, Boolean(dimUnlocks[dim]), r, rater);
        effS = cSub2.score;
        if (cSub2.reason) caps.push(cSub2.reason);

        if (dim === "D12" && effS !== null && normalErrors > 0) {
          if (effS >= 2.0) effS = 1.5;
          caps.push("正常负载存在 " + normalErrors + " 个报错 -> D12 压至 <2.0（" + effS.toFixed(1) + "）");
        }
      }

      var dimOut = {
        raw_score: rawS,
        effective_score: effS,
        evidence_level: evLvl ? String(evLvl).toUpperCase() : null,
        weight: baseWeights[dim] || 0,
        cap_reasons: caps,
        deduction_note: note || caps.join("；"),
        sample_insufficient: sampleInsuff,
        not_applicable: naList.indexOf(dim) !== -1 && coreDims.indexOf(dim) === -1
      };
      if (dim === "D11A" && d11aSynth) {
        dimOut.subanchors = d11aSynth.subanchors;
      }
      dimResults[dim] = dimOut;
      effScores[dim] = effS;
    }

    var wRes = weighted(effScores, naList, r, {
      scoringVersion: scoringVersion,
      genre: genre,
      coreDims: coreDims,
      legacyD11: p.legacy_d11
    });

    Object.keys(dimResults).forEach(function (dk) {
      dimResults[dk].effective_weight = wRes.effective_weights[dk] || 0;
    });

    // Build combined evidence & findings for gates
    var hasExplicitEv = Boolean(
      p.evidence !== undefined ||
      p.veto !== undefined ||
      p.steam_evidence !== undefined ||
      p.wechat_evidence !== undefined ||
      p.wechat !== undefined ||
      p.strict_evidence === true
    );

    var combinedEv = null;
    if (hasExplicitEv) {
      combinedEv = p.evidence && typeof p.evidence === "object" ? Object.assign({}, p.evidence) : {};
      if (p.veto && typeof p.veto === "object") combinedEv.veto = Object.assign({}, p.veto);
      if (p.wechat_evidence && typeof p.wechat_evidence === "object") combinedEv.wechat = Object.assign({}, p.wechat_evidence);
      else if (p.wechat && typeof p.wechat === "object") combinedEv.wechat = Object.assign({}, p.wechat);
      if (p.steam_evidence && typeof p.steam_evidence === "object") combinedEv.steam = Object.assign({}, p.steam_evidence);
    }

    if (d11aSynth && d11aSynth.lookalike_veto) {
      if (!combinedEv) combinedEv = {};
      combinedEv.veto = Object.assign({}, combinedEv.veto || {}, { lookalike_majority: true });
    }

    var findingsObj = p.findings || null;
    if (d11aSynth && d11aSynth.p0_drafts && d11aSynth.p0_drafts.length > 0) {
      var existingF = Array.isArray(findingsObj)
        ? findingsObj.slice()
        : (findingsObj && Array.isArray(findingsObj.items) ? findingsObj.items.slice() : []);
      findingsObj = { items: existingF.concat(d11aSynth.p0_drafts) };
    }

    var steamEv = p.steam_evidence || (combinedEv && combinedEv.steam) || null;
    var strictEvidence = p.strict_evidence !== undefined ? Boolean(p.strict_evidence) : hasExplicitEv;

    var stateForGate = {
      dims: dimResults,
      d11a: d11aSynth,
      weighted: wRes,
      calibrated: calibrated,
      calibration: calInfo,
      errors_under_normal_load: normalErrors,
      disputed: Boolean(p.disputed)
    };

    var targetPlat = String(p.platform || "internal");
    var gatesOut = {};
    var platKeys = Object.keys(r.platforms);
    for (var pkI = 0; pkI < platKeys.length; pkI += 1) {
      var pkName = platKeys[pkI];
      var canonicalStage = r.platforms[pkName] && r.platforms[pkName].platform_extras ? r.platforms[pkName].platform_extras.stage : undefined;
      var pkStage = (p.stage !== undefined && (pkName === targetPlat || !p.platform)) ? p.stage : canonicalStage;
      gatesOut[pkName] = gate(pkName, stateForGate, r, {
        genre: genre,
        coreDims: coreDims,
        stage: pkStage,
        evidence: combinedEv,
        steamEvidence: steamEv,
        findings: findingsObj,
        strictEvidence: strictEvidence
      });
    }

    return {
      scoring_version: scoringVersion,
      calibrated: calibrated,
      calibration: calInfo,
      bot_only_ceiling: Number(r.bot_only_ceiling),
      dims: dimResults,
      d11a: d11aSynth,
      weighted: wRes,
      group_scores: wRes.groups,
      legacy_equal_avg: wRes.legacy_equal_avg,
      gates: gatesOut,
      gate: gatesOut[targetPlat] || null
    };
  }

  var api = {
    roundHalfUp: roundHalfUp,
    combineStatuses: combineStatuses,
    capByEvidence: capByEvidence,
    capSubjective: capSubjective,
    capMissingSub: capMissingSub,
    evaluateHumanCalibration: evaluateHumanCalibration,
    weighted: weighted,
    legacyAverage12: legacyAverage12,
    gate: gate,
    evaluate: evaluate
  };

  global.PlaytestCore = api;
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
