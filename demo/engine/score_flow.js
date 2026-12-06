/* Pure JS Workflow Engine: Wilson CI, Sequential Stopping, What-If, Priority, Path-to-Gate, Review Merge, Delta.
 * Zero dependencies; file:// <script src> compatible; delegates all scoring to PlaytestCore.evaluate.
 */
(function (global) {
  "use strict";

  var CITATION_RE = /([\w./\\-]+\.(?:png|jpe?g|webp|gif|svg|webm|mp4|mov|json|jsonl|ya?ml|csv|log|md|txt)|[\w./\\-]+#[\w.-]+|(?:shots|rec|clips|runs|templates|evidence|platform)\/[\w./-]+|\bF\d{2,4}\b|\b[a-z]+-[a-z0-9]+-\d{2,}\b)/i;

  function getRules(rules) {
    var r = rules || global.PLAYTEST_RULES;
    if (!r) throw new Error("PLAYTEST_RULES is required");
    return r;
  }

  function getCore() {
    if (!global.PlaytestCore) throw new Error("PlaytestCore must be loaded before PlaytestFlow");
    return global.PlaytestCore;
  }

  function clone(obj) {
    return JSON.parse(JSON.stringify(obj));
  }

  function asNumber(value) {
    if (value === null || value === undefined || typeof value === "boolean") return null;
    var n = Number(value);
    return Number.isFinite(n) ? n : null;
  }

  function wilson(k, n, z) {
    var total = Number(n);
    var succ = Number(k);
    var zVal = z === undefined ? 1.959964 : Number(z);
    if (total < 0) throw new Error("n must be >= 0");
    if (succ < 0 || succ > total) throw new Error("k must be in [0, n]");
    if (total === 0) {
      return { lo: 0.0, hi: 1.0, rate: null, k: 0, n: 0 };
    }
    var p = succ / total;
    var z2 = zVal * zVal;
    var denom = 1 + z2 / total;
    var center = (p + z2 / (2 * total)) / denom;
    var margin = (zVal * Math.sqrt((p * (1 - p) + z2 / (4 * total)) / total)) / denom;
    var lo = Math.max(0.0, center - margin);
    var hi = Math.min(1.0, center + margin);
    return { lo: lo, hi: hi, rate: p, k: succ, n: total };
  }

  function sequentialStop(k, n, band, minRuns, maxRuns) {
    var minR = minRuns === undefined ? 6 : Number(minRuns);
    var maxR = maxRuns === undefined ? 10 : Number(maxRuns);
    var w = wilson(k, n);
    var hasBand = Array.isArray(band) && band.length === 2;

    if (n < minR) {
      return {
        canStop: false,
        decision: "continue",
        wilson: w,
        band: hasBand ? [Number(band[0]), Number(band[1])] : null,
        k: k,
        n: n,
        reason: "已计分 " + n + " 局 < 最少局数 " + minR + "，须继续采样"
      };
    }
    if (n >= maxR) {
      return {
        canStop: true,
        decision: "stop_max_runs",
        wilson: w,
        band: hasBand ? [Number(band[0]), Number(band[1])] : null,
        k: k,
        n: n,
        reason: "已达最大局数上限 " + maxR + "，停止采样"
      };
    }
    if (!hasBand) {
      return {
        canStop: true,
        decision: "stop_no_band",
        wilson: w,
        band: null,
        k: k,
        n: n,
        reason: "无目标带且已满最少局数 " + minR + "，可停止"
      };
    }

    var bLo = Number(band[0]);
    var bHi = Number(band[1]);
    if (w.lo >= bLo - 1e-9 && w.hi <= bHi + 1e-9) {
      return {
        canStop: true,
        decision: "stop_inside_band",
        wilson: w,
        band: [bLo, bHi],
        k: k,
        n: n,
        reason: "Wilson 95% 区间整体落在目标带内，可提前停止"
      };
    }
    if (w.hi < bLo - 1e-9 || w.lo > bHi + 1e-9) {
      return {
        canStop: true,
        decision: "stop_outside_band",
        wilson: w,
        band: [bLo, bHi],
        k: k,
        n: n,
        reason: "Wilson 95% 区间整体落在目标带外，可提前停止"
      };
    }
    return {
      canStop: false,
      decision: "continue_straddling",
      wilson: w,
      band: [bLo, bHi],
      k: k,
      n: n,
      reason: "Wilson 95% 区间跨目标带边界，需继续加局至上限 " + maxR
    };
  }

  function applyPatchToPayload(payload, setPatch, rules) {
    var next = clone(payload);
    if (!next.dims) next.dims = {};
    var patch = setPatch && typeof setPatch === "object" ? setPatch : {};
    var allDims = Object.keys(rules.scheme_a_weights);
    var subKeys = Object.keys(rules.d11a_sub_weights);
    var touched = [];

    function applyDimValue(dimKey, val) {
      touched.push(dimKey);
      var existing = next.dims[dimKey] && typeof next.dims[dimKey] === "object"
        ? next.dims[dimKey]
        : { evidence: "E3" };
      if (val && typeof val === "object") {
        next.dims[dimKey] = Object.assign({}, existing, val);
      } else {
        next.dims[dimKey] = Object.assign({}, existing, { score: asNumber(val) });
      }
    }

    if (patch.dims && typeof patch.dims === "object") {
      Object.keys(patch.dims).forEach(function (dk) { applyDimValue(dk, patch.dims[dk]); });
    }

    Object.keys(patch).forEach(function (k) {
      if (k === "dims") return;
      if (allDims.indexOf(k) !== -1) {
        applyDimValue(k, patch[k]);
      } else if (subKeys.indexOf(k) !== -1) {
        touched.push("D11A");
        if (!next.dims.D11A) next.dims.D11A = { evidence: "E3", subanchors: {} };
        if (!next.dims.D11A.subanchors) next.dims.D11A.subanchors = {};
        var prevSub = next.dims.D11A.subanchors[k] && typeof next.dims.D11A.subanchors[k] === "object"
          ? next.dims.D11A.subanchors[k]
          : { evidence: "E3", reference: "whatif", reason: "whatif" };
        next.dims.D11A.subanchors[k] = typeof patch[k] === "object" && patch[k] !== null
          ? Object.assign({}, prevSub, patch[k])
          : Object.assign({}, prevSub, { score: asNumber(patch[k]) });
      } else if (k === "errors_under_normal_load" || k === "normal_load_errors") {
        touched.push("D12");
        next.errors_under_normal_load = Math.max(0, Math.trunc(Number(patch[k]) || 0));
      } else if (k === "calibrated") {
        next.calibrated = Boolean(patch[k]);
      } else if (k === "evidence" && patch.evidence && typeof patch.evidence === "object") {
        next.evidence = Object.assign({}, next.evidence || {}, patch.evidence);
      }
    });

    return { payload: next, touched: touched };
  }

  function whatif(payload, setPatch, rules) {
    var r = getRules(rules);
    var core = getCore();
    var beforeEval = core.evaluate(payload, r);
    var patched = applyPatchToPayload(payload, setPatch, r);
    var afterEval = core.evaluate(patched.payload, r);

    var allDims = Object.keys(r.scheme_a_weights);
    var dimDeltas = {};
    var capNotes = [];

    for (var i = 0; i < allDims.length; i += 1) {
      var d = allDims[i];
      var bD = beforeEval.dims[d] || {};
      var aD = afterEval.dims[d] || {};
      var bEff = asNumber(bD.effective_score);
      var aEff = asNumber(aD.effective_score);
      var aRaw = asNumber(aD.raw_score);
      var diff = (aEff !== null && bEff !== null) ? (aEff - bEff) : null;
      var isTouched = patched.touched.indexOf(d) !== -1;

      if (isTouched || (diff !== null && Math.abs(diff) > 1e-9)) {
        dimDeltas[d] = {
          before: core.roundHalfUp(bEff, 2),
          after: core.roundHalfUp(aEff, 2),
          delta: core.roundHalfUp(diff, 2),
          cap_reasons: (aD.cap_reasons || []).slice()
        };
      }
      if (isTouched && aEff !== null && aRaw !== null && aRaw - aEff > 1e-9 && (bEff === null || Math.abs(aEff - bEff) <= 1e-9)) {
        var cTxt = (aD.cap_reasons || []).join("；") || "受封顶限制";
        capNotes.push("维度 " + d + " 被封顶压住（原始 " + aRaw.toFixed(2) + " -> 有效 " + aEff.toFixed(2) + "），实际提分 +0（" + cTxt + "）");
      }
    }

    var bTot = beforeEval.weighted.total;
    var aTot = afterEval.weighted.total;
    var deltaVal = (aTot !== null && bTot !== null) ? (aTot - bTot) : 0;
    if (patched.touched.length > 0 && deltaVal <= 1e-9 && capNotes.length === 0) {
      capNotes.push("重算后加权总分变化 +0，请检查是否受封顶（Bot 4.0 / 证据封顶 / 缺子指标封顶）限制");
    }

    var targetPlat = String(payload.platform || "internal");
    var bGate = beforeEval.gates[targetPlat] || beforeEval.gate;
    var aGate = afterEval.gates[targetPlat] || afterEval.gate;

    return {
      beforeWeighted: bTot,
      beforeWeightedDisplay: core.roundHalfUp(bTot, 2),
      afterWeighted: aTot,
      afterWeightedDisplay: core.roundHalfUp(aTot, 2),
      delta: deltaVal,
      deltaDisplay: core.roundHalfUp(deltaVal, 4),
      dimDeltas: dimDeltas,
      capNotes: capNotes,
      beforeGateStatus: bGate ? bGate.status : null,
      afterGateStatus: aGate ? aGate.status : null,
      gateUnblocked: Boolean(bGate && aGate && bGate.status !== "pass" && aGate.status === "pass"),
      beforeEval: beforeEval,
      afterEval: afterEval
    };
  }

  function priority(gain, conf, effort, rules) {
    var r = getRules(rules);
    var core = getCore();
    var confMap = (r.enums && r.enums.confidence_factor) || {};
    var effMap = (r.enums && r.enums.effort_factor) || {};

    var confKey = String(conf || "中").trim();
    var cf = Object.prototype.hasOwnProperty.call(confMap, confKey)
      ? Number(confMap[confKey])
      : (confKey.toLowerCase() === "high" ? Number(confMap["高"]) : (confKey.toLowerCase() === "low" ? Number(confMap["低"]) : Number(confMap["中"])));

    var effKey = String(effort || "?").trim().toUpperCase();
    var ef = Object.prototype.hasOwnProperty.call(effMap, effKey) ? Number(effMap[effKey]) : null;
    if (ef === null) {
      return {
        score: null,
        scoreDisplay: null,
        effortUnknown: true,
        confidenceFactor: cf,
        effortFactor: null
      };
    }
    var g = Math.max(0, Number(gain) || 0);
    var score = (g * cf) / ef;
    return {
      score: score,
      scoreDisplay: core.roundHalfUp(score, 4),
      effortUnknown: false,
      confidenceFactor: cf,
      effortFactor: ef
    };
  }

  function pathToGate(items, payload, platformKey, rules) {
    var r = getRules(rules);
    var core = getCore();
    var plat = String(platformKey || payload.platform || "internal");
    var basePayload = clone(payload);
    basePayload.platform = plat;

    var baseEval = core.evaluate(basePayload, r);
    if (baseEval.gates[plat] && baseEval.gates[plat].status === "pass") {
      return {
        combo: [],
        expectedWeighted: baseEval.weighted.total,
        expectedWeightedDisplay: core.roundHalfUp(baseEval.weighted.total, 2),
        gateStatus: "pass",
        reached: true,
        blockingReasons: []
      };
    }

    var list = Array.isArray(items) ? items.slice() : [];
    var effMap = (r.enums && r.enums.effort_factor) || {};

    function effortCost(subset) {
      var sum = 0;
      for (var i = 0; i < subset.length; i += 1) {
        var ek = String(subset[i].effort || "").trim().toUpperCase();
        sum += Object.prototype.hasOwnProperty.call(effMap, ek) ? Number(effMap[ek]) : 10;
      }
      return sum;
    }

    function evalSubset(subset) {
      var combinedPatch = {};
      for (var i = 0; i < subset.length; i += 1) {
        var patch = subset[i].setPatch || (subset[i].whatif && subset[i].whatif.set) || subset[i].set || {};
        Object.keys(patch).forEach(function (k) { combinedPatch[k] = patch[k]; });
      }
      var patched = applyPatchToPayload(basePayload, combinedPatch, r);
      return core.evaluate(patched.payload, r);
    }

    function combinations(arr, size) {
      var res = [];
      function helper(start, chosen) {
        if (chosen.length === size) {
          res.push(chosen.slice());
          return;
        }
        for (var i = start; i < arr.length; i += 1) {
          chosen.push(arr[i]);
          helper(i + 1, chosen);
          chosen.pop();
        }
      }
      helper(0, []);
      return res;
    }

    var bestSubset = null;
    var bestEval = null;

    if (list.length <= 12) {
      for (var sz = 1; sz <= list.length; sz += 1) {
        var subs = combinations(list, sz);
        var passing = [];
        for (var si = 0; si < subs.length; si += 1) {
          var ev = evalSubset(subs[si]);
          if (ev.gates[plat] && ev.gates[plat].status === "pass") {
            passing.push({
              subset: subs[si],
              evalRes: ev,
              cost: effortCost(subs[si]),
              total: ev.weighted.total || 0
            });
          }
        }
        if (passing.length > 0) {
          passing.sort(function (a, b) {
            if (a.cost !== b.cost) return a.cost - b.cost;
            return b.total - a.total;
          });
          bestSubset = passing[0].subset;
          bestEval = passing[0].evalRes;
          break;
        }
      }
    } else {
      // Greedy by priority descending
      var scored = list.map(function (it) {
        var wf = whatif(basePayload, it.setPatch || (it.whatif && it.whatif.set) || it.set || {}, r);
        var pr = priority(wf.delta, it.confidence, it.effort, r);
        return { item: it, blocking: Boolean(it.gate_blocking), prScore: pr.score === null ? -1 : pr.score, gain: wf.delta };
      });
      scored.sort(function (a, b) {
        if (a.blocking !== b.blocking) return a.blocking ? -1 : 1;
        if (a.prScore !== b.prScore) return b.prScore - a.prScore;
        return b.gain - a.gain;
      });
      var acc = [];
      for (var gi = 0; gi < scored.length; gi += 1) {
        acc.push(scored[gi].item);
        var evG = evalSubset(acc);
        bestSubset = acc.slice();
        bestEval = evG;
        if (evG.gates[plat] && evG.gates[plat].status === "pass") break;
      }
    }

    if (!bestEval) {
      bestSubset = list.slice();
      bestEval = list.length > 0 ? evalSubset(bestSubset) : baseEval;
    }

    var gOut = bestEval.gates[plat] || bestEval.gate;
    return {
      combo: (bestSubset || []).map(function (it) { return String(it.id); }),
      expectedWeighted: bestEval.weighted.total,
      expectedWeightedDisplay: core.roundHalfUp(bestEval.weighted.total, 2),
      gateStatus: gOut ? gOut.status : "untested",
      reached: Boolean(gOut && gOut.status === "pass"),
      blockingReasons: gOut ? gOut.blocking_reasons.slice() : []
    };
  }

  function hasValidCitation(entry) {
    if (!entry || typeof entry !== "object") return false;
    var keys = ["citation", "reference", "evidence"];
    for (var i = 0; i < keys.length; i += 1) {
      var v = entry[keys[i]];
      if (typeof v === "string" && v.trim().length > 0) return true;
      if (Array.isArray(v) && v.some(function (x) { return typeof x === "string" && x.trim().length > 0; })) return true;
    }
    if (typeof entry.reason === "string" && CITATION_RE.test(entry.reason)) {
      return true;
    }
    return false;
  }

  function mergeReview(primary, review, opts) {
    var options = opts && typeof opts === "object" ? opts : {};
    var r = options.rules || global.PLAYTEST_RULES;
    var core = getCore();
    var requireCitations = options.requireCitations !== false;
    var meanMax = options.meanMax !== undefined
      ? Number(options.meanMax)
      : Number((r && r.review_delta && r.review_delta.mean_max) || 0.3);
    var itemMax = options.itemMax !== undefined
      ? Number(options.itemMax)
      : Number((r && r.review_delta && r.review_delta.item_max) || 1.0);

    var pDims = (primary && (primary.dimensions || primary.dims)) || primary || {};
    var rDims = (review && (review.dimensions || review.dims)) || review || {};

    var dimSet = {};
    Object.keys(pDims).forEach(function (k) { dimSet[k] = true; });
    Object.keys(rDims).forEach(function (k) { dimSet[k] = true; });
    var dimKeys = Object.keys(dimSet).sort();

    var mergedDims = {};
    var disputes = [];
    var citationMissing = [];
    var pComp = [];
    var rComp = [];
    var maxItemDelta = 0;

    for (var i = 0; i < dimKeys.length; i += 1) {
      var dim = dimKeys[i];
      var pe = pDims[dim];
      var re = rDims[dim];
      var ps = pe && typeof pe === "object"
        ? asNumber(pe.effective_score !== undefined ? pe.effective_score : (pe.final_score !== undefined ? pe.final_score : pe.score))
        : asNumber(pe);

      var rs = null;
      var citeMiss = false;
      if (re && typeof re === "object") {
        var rawR = asNumber(re.score !== undefined ? re.score : re.review);
        if (rawR !== null) {
          if (requireCitations && !hasValidCitation(re)) {
            rs = null;
            citeMiss = true;
            citationMissing.push(dim);
          } else {
            rs = rawR;
          }
        }
      } else if (asNumber(re) !== null) {
        if (requireCitations) {
          rs = null;
          citeMiss = true;
          citationMissing.push(dim);
        } else {
          rs = asNumber(re);
        }
      }

      var ms = null;
      var deltaV = null;
      if (ps !== null && rs !== null) {
        ms = Math.min(ps, rs);
        deltaV = Math.abs(ps - rs);
        pComp.push(ps);
        rComp.push(rs);
        if (deltaV > maxItemDelta) maxItemDelta = deltaV;
        if (deltaV > itemMax + 1e-9) {
          disputes.push({
            dimension: dim,
            primary: core.roundHalfUp(ps, 2),
            review: core.roundHalfUp(rs, 2),
            delta: core.roundHalfUp(deltaV, 2),
            reason: "单项差 " + deltaV.toFixed(2) + " > " + itemMax.toFixed(2) + "（绝不取平均，须补测）"
          });
        }
      }

      mergedDims[dim] = {
        primary_score: ps,
        review_score: rs,
        effective_score: ms,
        delta: core.roundHalfUp(deltaV, 2),
        citation_missing: citeMiss
      };
    }

    var meanDelta = 0;
    var pMean = null;
    var rMean = null;
    if (pComp.length > 0 && rComp.length > 0) {
      pMean = pComp.reduce(function (a, b) { return a + b; }, 0) / pComp.length;
      rMean = rComp.reduce(function (a, b) { return a + b; }, 0) / rComp.length;
      meanDelta = Math.abs(pMean - rMean);
    }

    if (meanDelta > meanMax + 1e-9) {
      disputes.push({
        dimension: "MEAN",
        primary: core.roundHalfUp(pMean, 3),
        review: core.roundHalfUp(rMean, 3),
        delta: core.roundHalfUp(meanDelta, 3),
        reason: "主复评均值差 " + meanDelta.toFixed(3) + " > " + meanMax.toFixed(2) + "（绝不取平均，须补测）"
      });
    }

    return {
      dimensions: mergedDims,
      disputed: disputes.length > 0,
      disputes: disputes,
      citation_missing_dims: citationMissing,
      mean_delta: core.roundHalfUp(meanDelta, 3),
      max_item_delta: core.roundHalfUp(maxItemDelta, 2)
    };
  }

  function delta(prev, cur) {
    var core = getCore();
    var prevVer = String((prev && prev.scoring_version) || "");
    var curVer = String((cur && cur.scoring_version) || "");
    if (prevVer && curVer && prevVer !== curVer) {
      return {
        blocked: "version-mismatch",
        comparable: false,
        previous_version: prevVer,
        current_version: curVer,
        reason: "口径变更（" + prevVer + " vs " + curVer + "），禁止直接相减，需按新尺复评",
        dims: {},
        alerts: []
      };
    }

    var pDims = (prev && (prev.dimensions || prev.dims)) || prev || {};
    var cDims = (cur && (cur.dimensions || cur.dims)) || cur || {};
    var keysSet = {};
    Object.keys(pDims).forEach(function (k) { keysSet[k] = true; });
    Object.keys(cDims).forEach(function (k) { keysSet[k] = true; });
    var keys = Object.keys(keysSet).sort();

    var dimsOut = {};
    var alerts = [];

    for (var i = 0; i < keys.length; i += 1) {
      var k = keys[i];
      var pv = pDims[k] && typeof pDims[k] === "object"
        ? asNumber(pDims[k].effective_score !== undefined ? pDims[k].effective_score : pDims[k].score)
        : asNumber(pDims[k]);
      var cv = cDims[k] && typeof cDims[k] === "object"
        ? asNumber(cDims[k].effective_score !== undefined ? cDims[k].effective_score : cDims[k].score)
        : asNumber(cDims[k]);

      if (pv === null && cv === null) continue;
      var diff = (pv !== null && cv !== null) ? (cv - pv) : null;
      var isAlert = Boolean(diff !== null && diff <= -0.5 + 1e-9);
      dimsOut[k] = {
        prev: core.roundHalfUp(pv, 2),
        cur: core.roundHalfUp(cv, 2),
        diff: core.roundHalfUp(diff, 2),
        alert: isAlert
      };
      if (isAlert) {
        alerts.push({
          dimension: k,
          prev: core.roundHalfUp(pv, 2),
          cur: core.roundHalfUp(cv, 2),
          diff: core.roundHalfUp(diff, 2)
        });
      }
    }

    return {
      blocked: null,
      comparable: true,
      previous_version: prevVer || null,
      current_version: curVer || null,
      dims: dimsOut,
      alert: alerts.length > 0,
      alerts: alerts
    };
  }

  var api = {
    wilson: wilson,
    sequentialStop: sequentialStop,
    whatif: whatif,
    priority: priority,
    pathToGate: pathToGate,
    mergeReview: mergeReview,
    delta: delta
  };

  global.PlaytestFlow = api;
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
  }
})(typeof window !== "undefined" ? window : globalThis);
