/* Pure JS Art Quality (D11A A1-A6), Concept Gate & Live Drift Engine.
 * Zero dependencies; file:// <script src> compatible; reads all rules from PLAYTEST_RULES.
 */
(function (global) {
  "use strict";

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
      if (statuses[i] === "fail") {
        hasFail = true;
      } else if (statuses[i] === "untested") {
        hasUntested = true;
      }
    }
    if (hasFail) return "fail";
    if (hasUntested) return "untested";
    return "pass";
  }

  function nonEmptyStr(val) {
    return typeof val === "string" && val.trim().length > 0;
  }

  function extractScore(entry) {
    if (entry === null || entry === undefined || typeof entry === "boolean") {
      return null;
    }
    if (typeof entry === "number") {
      return Number.isFinite(entry) ? entry : null;
    }
    if (typeof entry === "object") {
      var keys = ["effective_score", "final_score", "merged_score", "score"];
      for (var i = 0; i < keys.length; i += 1) {
        var v = asNumber(entry[keys[i]]);
        if (v !== null) return v;
      }
    }
    return null;
  }

  function pickFlag(subEntry, flags, keys) {
    for (var i = 0; i < keys.length; i += 1) {
      var k = keys[i];
      if (subEntry && typeof subEntry === "object" && Object.prototype.hasOwnProperty.call(subEntry, k)) {
        return subEntry[k];
      }
      if (flags && typeof flags === "object" && Object.prototype.hasOwnProperty.call(flags, k)) {
        return flags[k];
      }
    }
    return undefined;
  }

  function composeD11A(sub, flags, calibrated, rules) {
    var r = getRules(rules);
    var subWeights = r.d11a_sub_weights;
    var artRule = r.art_gate;
    var evidenceCaps = r.evidence_caps;
    var missingCaps = r.missing_submetric_caps;
    var botCap = Number(r.bot_subjective_cap);

    var subsIn = sub && typeof sub === "object" ? sub : {};
    var fIn = flags && typeof flags === "object" ? flags : {};
    var requireRefs = fIn.requireEvidenceRefs !== false;
    var calSubs = fIn.calibrationSubanchors && typeof fIn.calibrationSubanchors === "object"
      ? fIn.calibrationSubanchors
      : {};
    var isCalibrated = Boolean(calibrated);

    var subKeys = Object.keys(subWeights);
    var subResults = {};
    var weightedSum = 0;
    var measuredWeight = 0;
    var missingSubanchors = [];
    var lookalikeP0 = false;
    var lookalikeVeto = false;
    var calibrationDivergences = [];

    for (var i = 0; i < subKeys.length; i += 1) {
      var k = subKeys[i];
      var w = Number(subWeights[k]);
      var rawEntry = Object.prototype.hasOwnProperty.call(subsIn, k) ? subsIn[k] : null;
      var entryObj = rawEntry && typeof rawEntry === "object" ? rawEntry : null;

      var rawScore = null;
      var evLevel = null;
      var caps = [];
      var noteParts = [];

      if (entryObj) {
        rawScore = asNumber(entryObj.score);
        var rawEv = entryObj.evidence_level || entryObj.evidence;
        evLevel = rawEv ? String(rawEv).toUpperCase() : null;
        if (requireRefs && rawScore !== null) {
          if (!nonEmptyStr(entryObj.reference) || !nonEmptyStr(entryObj.reason)) {
            rawScore = null;
            noteParts.push(k + " 缺证据引用或理由，按未测处理");
          }
        }
      } else if (typeof rawEntry === "number") {
        if (!requireRefs) {
          rawScore = asNumber(rawEntry);
        } else {
          rawScore = null;
          noteParts.push(k + " 缺证据引用或理由，按未测处理");
        }
      }

      var eff = rawScore;
      var hardCap = null;

      if (k === "A1") {
        var paletteRatio = asNumber(pickFlag(entryObj, fIn, ["delta_e_in_palette_ratio", "art_palette_in_ratio"]));
        var minPalette = Number(artRule.delta_e_palette_min);
        var a1Cap = Number(artRule.delta_e_a1_cap);
        if (eff !== null && paletteRatio !== null && paletteRatio < minPalette) {
          if (eff > a1Cap) eff = a1Cap;
          hardCap = a1Cap;
          caps.push("delta_e_in_palette_ratio=" + paletteRatio.toFixed(2) + " < " + minPalette + " -> A1 封顶 " + a1Cap.toFixed(1));
        }
      } else if (k === "A2") {
        var lookalike = pickFlag(entryObj, fIn, ["art_lookalike_majority", "lookalike_majority"]);
        if (lookalike === true) {
          var a2Cap = Number(artRule.lookalike_a2_cap);
          lookalikeP0 = true;
          lookalikeVeto = true;
          hardCap = a2Cap;
          if (eff !== null && eff > a2Cap) eff = a2Cap;
          caps.push("art_lookalike_majority=True -> A2 封顶 " + a2Cap.toFixed(1) + " + P0 + 一票否决");
        }
      } else if (k === "A3") {
        var lowres = asNumber(pickFlag(entryObj, fIn, ["art_lowres_assets", "lowres_assets", "low_dpr_assets"]));
        if (eff !== null && lowres !== null && lowres > 0) {
          var deduct = 0.5 * Math.trunc(lowres);
          eff = Math.max(1.0, eff - deduct);
          caps.push("低 2x DPR 关键素材 " + Math.trunc(lowres) + " 件，每件扣 0.5（最低 1.0）-> " + eff.toFixed(2));
        }
      } else if (k === "A4") {
        var staticRatio = asNumber(pickFlag(entryObj, fIn, ["static_area_ratio", "art_static_area_ratio"]));
        var maxStatic = Number(artRule.static_area_ratio_max);
        var a4Cap = Number(artRule.static_area_a4_cap);
        if (eff !== null && staticRatio !== null && staticRatio > maxStatic) {
          if (eff > a4Cap) eff = a4Cap;
          hardCap = a4Cap;
          caps.push("static_area_ratio=" + staticRatio.toFixed(2) + " > " + maxStatic + " -> A4 封顶 " + a4Cap.toFixed(1));
        }
      } else if (k === "A5") {
        var formLike = pickFlag(entryObj, fIn, ["ui_form_like", "art_ui_form_like"]);
        if (eff !== null && formLike === true) {
          var a5Cap = Number(artRule.form_ui_a5_cap);
          if (eff > a5Cap) eff = a5Cap;
          hardCap = a5Cap;
          caps.push("ui_form_like=True -> A5 封顶 " + a5Cap.toFixed(1));
        }
      } else if (k === "A6") {
        var thumbOk = pickFlag(entryObj, fIn, ["thumb_128_ok", "art_thumb_128_ok", "capsule_small_120x45_legible"]);
        if (eff !== null && thumbOk === false) {
          var a6Cap = Number(artRule.thumb_128_a6_cap);
          if (eff > a6Cap) eff = a6Cap;
          hardCap = a6Cap;
          caps.push("thumb_128_ok=False -> A6 封顶 " + a6Cap.toFixed(1));
        }
        if (eff !== null && !isCalibrated && eff > botCap) {
          eff = botCap;
          caps.push("未真人校准，A6 Bot 初筛封顶 " + botCap.toFixed(1));
        }
      }

      // Evidence level cap on subanchor
      if (evLevel === "E0") {
        eff = null;
        caps.push("证据等级 E0 -> 未测");
      } else if (evLevel && Object.prototype.hasOwnProperty.call(evidenceCaps, evLevel) && evidenceCaps[evLevel] !== null && eff !== null) {
        var eCap = Number(evidenceCaps[evLevel]);
        if (eff > eCap) {
          eff = eCap;
          caps.push("证据等级 " + evLevel + " 封顶 " + eCap.toFixed(1));
        }
      }

      // Human calibration override (still retaining hard caps)
      if (isCalibrated && Object.prototype.hasOwnProperty.call(calSubs, k) && eff !== null) {
        var hScore = asNumber(calSubs[k]);
        if (hScore !== null) {
          if (Math.abs(hScore - eff) > 1.0) {
            calibrationDivergences.push({
              subanchor: k,
              bot_score: roundHalfUp(eff, 2),
              human_score: roundHalfUp(hScore, 2),
              delta: roundHalfUp(hScore - eff, 2)
            });
          }
          eff = hScore;
          if (hardCap !== null && eff > hardCap) {
            eff = hardCap;
          }
        }
      }

      if (eff === null) {
        missingSubanchors.push(k);
      } else {
        weightedSum += eff * w;
        measuredWeight += w;
      }

      subResults[k] = {
        weight: w,
        raw_score: rawScore,
        effective_score: eff,
        evidence_level: evLevel,
        cap_reasons: caps,
        deduction_note: noteParts.join("；")
      };
    }

    var d11aCaps = [];
    var sampleInsufficient = false;
    var rawD11a = null;
    var effD11a = null;

    if (measuredWeight > 0) {
      rawD11a = weightedSum / measuredWeight;
      effD11a = rawD11a;
      if (missingSubanchors.length > 0) {
        sampleInsufficient = true;
        var missCap = Number(missingCaps.D11A);
        if (effD11a > missCap) {
          effD11a = missCap;
        }
        d11aCaps.push(
          "D11A 缺少子锚点 (" + missingSubanchors.join(", ") + ")，按已测权重归一并封顶 " + missCap.toFixed(1) + "（样本不足）"
        );
      }
      if (!isCalibrated && effD11a > botCap) {
        effD11a = botCap;
        d11aCaps.push("主观维无真人校准，Bot 封顶 " + botCap.toFixed(1));
      }
    }

    var p0Drafts = [];
    if (lookalikeP0) {
      p0Drafts.push({
        id: "F-ART-LOOKALIKE-P0",
        type: "P0",
        status: "active",
        confidence: "高",
        evidence_status: "confirmed",
        dimensions: ["D11A"],
        submetrics: ["A2", "art_lookalike_majority"],
        title: "美术原创性否决：与模板或竞品「一眼像」票数过半",
        reason: "art_lookalike_majority=True，A2 封顶 " + Number(artRule.lookalike_a2_cap).toFixed(1) + "，生成 P0 并触发一票否决"
      });
    }

    return {
      subanchors: subResults,
      raw_score: rawD11a,
      effective_score: effD11a,
      measured_weight: measuredWeight,
      missing_subanchors: missingSubanchors,
      sample_insufficient: sampleInsufficient,
      sampleInsufficient: sampleInsufficient,
      cap_reasons: d11aCaps,
      lookalike_p0: lookalikeP0,
      lookalikeP0: lookalikeP0,
      lookalike_veto: lookalikeVeto,
      lookalikeVeto: lookalikeVeto,
      p0_drafts: p0Drafts,
      calibration_divergences: calibrationDivergences
    };
  }

  function conceptGate(concept, rules) {
    var r = getRules(rules);
    var artRule = r.art_gate;
    var itemsList = artRule.concept_items;
    var cWeights = artRule.concept_weights;
    var threshold = Number(concept && concept.concept_min !== undefined ? concept.concept_min : artRule.concept_min);

    var container = (concept && (concept.items || concept.subanchors)) || concept || {};
    var checks = [];
    var blocking = [];
    var conceptItems = {};
    var wSum = 0;
    var wTot = 0;
    var incomplete = false;

    for (var i = 0; i < itemsList.length; i += 1) {
      var k = itemsList[i];
      var raw = container[k];
      var sc = extractScore(raw);
      var w = Number(cWeights[k]);
      conceptItems[k] = {
        score: sc,
        reason: raw && typeof raw === "object" ? String(raw.reason || "").trim() : "",
        reference: raw && typeof raw === "object" ? String(raw.reference || "").trim() : ""
      };

      var st;
      var detail;
      if (sc === null) {
        incomplete = true;
        st = "untested";
        detail = "概念项 " + k + " 未测（缺失评分）";
      } else if (sc + 1e-9 < threshold) {
        st = "fail";
        detail = "概念项 " + k + "=" + sc.toFixed(2) + " < 门槛 " + threshold.toFixed(2);
        wSum += sc * w;
        wTot += w;
      } else {
        st = "pass";
        detail = "概念项 " + k + "=" + sc.toFixed(2) + " >= 门槛 " + threshold.toFixed(2);
        wSum += sc * w;
        wTot += w;
      }

      checks.push({ id: "concept_" + k, label: "美术概念闸门 " + k, status: st, detail: detail, section: "concept_gate" });
      if (st === "fail" || st === "untested") blocking.push(detail);
    }

    var baselineExact = wTot > 0 ? wSum / wTot : null;
    var approvedBy = Object.prototype.hasOwnProperty.call(concept || {}, "approved_by")
      ? String((concept && concept.approved_by) || "").trim()
      : String((concept && concept.approved_by_role) || "").trim();
    var approvedAt = String((concept && concept.approved_at) || "").trim();
    var approvalOk = Boolean(approvedBy && approvedAt);

    var appDetail = approvalOk
      ? "已书面批准（" + approvedBy + " @ " + approvedAt + "）"
      : "缺少书面批准记录";
    checks.push({
      id: "concept_approval",
      label: "美术概念闸门书面批准",
      status: approvalOk ? "pass" : "fail",
      detail: appDetail,
      section: "concept_gate"
    });
    if (!approvalOk) blocking.push(appDetail);

    var status = combineStatuses(checks.map(function (c) { return c.status; }));
    return {
      stage: "concept",
      threshold: threshold,
      concept_items: conceptItems,
      concept_baseline: roundHalfUp(baselineExact, 2),
      concept_baseline_exact: baselineExact,
      concept_incomplete: incomplete,
      approval: { approved_by: approvedBy, approved_at: approvedAt, ok: approvalOk },
      status: status,
      passed: status === "pass",
      checks: checks,
      blocking_reasons: blocking
    };
  }

  function extractLiveArt(live, itemsList) {
    var d11aObj = null;
    if (live && typeof live === "object") {
      if (live.dimensions && live.dimensions.D11A !== undefined) d11aObj = live.dimensions.D11A;
      else if (live.dims && live.dims.D11A !== undefined) d11aObj = live.dims.D11A;
      else if (live.D11A !== undefined) d11aObj = live.D11A;
      else if (live.d11a !== undefined) d11aObj = live.d11a;
    }
    var liveD11a = extractScore(d11aObj);
    var containers = [];
    if (d11aObj && typeof d11aObj === "object") {
      if (d11aObj.subanchors) containers.push(d11aObj.subanchors);
      if (d11aObj.items) containers.push(d11aObj.items);
    }
    if (live && live.d11a && live.d11a.subanchors) containers.push(live.d11a.subanchors);
    if (live && live.subanchors) containers.push(live.subanchors);
    if (live && typeof live === "object") containers.push(live);

    var subs = {};
    for (var i = 0; i < itemsList.length; i += 1) {
      var k = itemsList[i];
      subs[k] = null;
      for (var c = 0; c < containers.length; c += 1) {
        if (Object.prototype.hasOwnProperty.call(containers[c], k)) {
          var v = extractScore(containers[c][k]);
          if (v !== null) {
            subs[k] = v;
            break;
          }
        }
      }
    }
    return { d11a: liveD11a, subs: subs };
  }

  function drift(concept, live, rules) {
    var r = getRules(rules);
    var artRule = r.art_gate;
    var itemsList = artRule.concept_items;
    var dropMax = Number(artRule.live_drop_max);

    var cGate = conceptGate(concept, r);
    var liveArt = extractLiveArt(live, itemsList);
    var drafts = [];
    var itemComparisons = {};
    var statuses = [];

    for (var i = 0; i < itemsList.length; i += 1) {
      var k = itemsList[i];
      var cs = cGate.concept_items[k].score;
      var ls = liveArt.subs[k];
      var st;
      var dropVal = null;
      var faded = false;
      if (cs === null || ls === null) {
        st = "untested";
      } else {
        dropVal = Math.round((cs - ls) * 1e6) / 1e6;
        if (dropVal + 1e-9 >= dropMax) {
          st = "warning";
          faded = true;
          drafts.push({
            id: "F-ART-FADE-" + k,
            type: "P1",
            category: "implementation_fade",
            status: "active",
            item: k,
            dimensions: ["D11A"],
            submetrics: [k],
            concept_score: roundHalfUp(cs, 2),
            live_score: roundHalfUp(ls, 2),
            drop: roundHalfUp(dropVal, 2),
            threshold: dropMax,
            reason: "实机 " + k + " 实现掉色：概念 " + cs.toFixed(2) + " -> 实机 " + ls.toFixed(2) + "，掉分 " + dropVal.toFixed(2) + " >= " + dropMax.toFixed(2)
          });
        } else {
          st = "pass";
        }
      }
      statuses.push(st);
      itemComparisons[k] = {
        concept_score: roundHalfUp(cs, 2),
        live_score: roundHalfUp(ls, 2),
        drop: roundHalfUp(dropVal, 2),
        fade: faded,
        status: st
      };
    }

    var d11aDrop = null;
    var d11aFade = false;
    var d11aStatus;
    if (cGate.concept_baseline_exact === null || liveArt.d11a === null) {
      d11aStatus = "untested";
    } else {
      d11aDrop = Math.round((cGate.concept_baseline_exact - liveArt.d11a) * 1e6) / 1e6;
      if (d11aDrop + 1e-9 >= dropMax) {
        d11aStatus = "warning";
        d11aFade = true;
        drafts.push({
          id: "F-ART-FADE-D11A",
          type: "P1",
          category: "implementation_fade",
          status: "active",
          item: "D11A",
          dimensions: ["D11A"],
          submetrics: ["D11A"],
          concept_score: roundHalfUp(cGate.concept_baseline_exact, 2),
          live_score: roundHalfUp(liveArt.d11a, 2),
          drop: roundHalfUp(d11aDrop, 2),
          threshold: dropMax,
          reason: "实机 D11A 实现掉色：概念基线 " + cGate.concept_baseline_exact.toFixed(2) + " -> 实机 " + liveArt.d11a.toFixed(2) + "，掉分 " + d11aDrop.toFixed(2) + " >= " + dropMax.toFixed(2)
        });
      } else {
        d11aStatus = "pass";
      }
    }
    statuses.push(d11aStatus);

    return {
      drop_threshold: dropMax,
      concept_baseline: cGate.concept_baseline,
      live_d11a: roundHalfUp(liveArt.d11a, 2),
      d11a_drop: roundHalfUp(d11aDrop, 2),
      d11a_fade: d11aFade,
      items: itemComparisons,
      status: combineStatuses(statuses),
      implementation_fade: drafts.length > 0,
      implementation_fade_p1_drafts: drafts
    };
  }

  var api = {
    composeD11A: composeD11A,
    conceptGate: conceptGate,
    drift: drift
  };

  global.PlaytestArt = api;
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
