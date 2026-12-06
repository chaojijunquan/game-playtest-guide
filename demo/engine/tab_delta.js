/* tab_delta.js — 页签 ⑥ 匿名独立复评合并 × 轮次 Delta 回归告警。
 * 合并只调 PlaytestFlow.mergeReview（逐维取低、无引证置 null、争议不取平均），轮次对比只调 PlaytestFlow.delta（口径不同禁止相减）。
 * 零依赖 / file:// 可用：普通 <script src> 加载，通过 PlaytestTabs.register('delta', …) 挂载。
 */
(function (global) {
  "use strict";

  if (!global.PlaytestTabs || !global.LabUI || !global.LabState) return;
  var UI = global.LabUI;
  var LS = global.LabState;
  var doc = global.document;
  var R = global.PLAYTEST_RULES || {};

  var DIM_LABEL = { D1: "上手与前 30 秒", D2: "操控响应", D3: "反馈与打击感", D4: "预警可读", D5: "挑战与张力", D6: "决策深度", D7: "内容多样",
    D8: "构筑多样", D9: "节奏与时长", D10: "长期动机", D11A: "美术品质", D11B: "声音与主题文本", D12: "稳定与技术" };
  var LEGACY_VERSION = "v2.0-equal";
  var PREV_DIMS = { D1: 3.5, D2: 4.5, D3: 3.5, D4: 4.0, D5: 3.5, D6: 3.5, D7: 3.5, D8: 3.5, D9: 4.0, D10: 3.5, D11A: 3.6, D11B: 3.5, D12: 4.5 };
  var PREV_ITEMS = [
    { id: "I004", title: "命中顿帧 +2 帧", targets: ["D3"], expected: 0.04, risk: ["D2"], note: "顿帧拉长让输入积压：改 A（D3）坏 B（D2）" },
    { id: "I002", title: "首 30 秒引导", targets: ["D1"], expected: 0.03, risk: [] },
    { id: "I007", title: "新增一种危险物", targets: ["D7"], expected: 0.025, risk: ["D4"], note: "新危险物预警样式未统一，可能拖累 D4" }
  ];
  var WIN = { prev: { k: 3, n: 10 }, cur: { k: 5, n: 10 } };

  function clone(v) { return JSON.parse(JSON.stringify(v)); }
  function el(tag, attrs, kids) { return UI.el(tag, attrs, kids); }
  function fmt(v, d) { return UI.fmt(v, d === undefined ? 2 : d); }
  function signed(v) { return v === null || v === undefined || !isFinite(v) ? "—" : (v >= 0 ? "+" : "") + Number(v).toFixed(2); }
  function badge(status, text) { var b = UI.statusBadge(status); b.lastChild.textContent = text; return b; }
  var ORDER = ["D1", "D2", "D3", "D4", "D5", "D6", "D7", "D8", "D9", "D10", "D11A", "D11B", "D12"];
  function dimCell(k) { return el("span", { title: k + " " + DIM_LABEL[k] }, [el("span", { class: "dl-code" }, k), el("span", { class: "dl-name" }, " " + DIM_LABEL[k])]); }
  function dimKeys() { var w = R.scheme_a_weights || PREV_DIMS; return ORDER.filter(function (k) { return Object.prototype.hasOwnProperty.call(w, k); }); }
  function round2Payload() {
    var d = {};
    var src = { D1: 4.0, D2: 4.0, D3: 4.0, D4: 4.0, D5: 3.5, D6: 3.5, D7: 4.0, D8: 3.5, D9: 4.0, D10: 3.5, D11B: 3.5, D12: 4.5 };
    Object.keys(src).forEach(function (k) { d[k] = { score: src[k], evidence: "E3" }; });
    d.D11A = { score: 3.6, evidence: "E3" };
    return { scoring_version: R.scoring_version, calibrated: false, genre: "action", platform: "internal", dims: d };
  }

  function defaults() {
    return { review: null, prevVersion: R.scoring_version || "v2.1-scheme-a", prev: clone(PREV_DIMS) };
  }
  var T = defaults();
  var V = null;

  function save() { LS.set("tabs.delta", clone(T)); }
  function restore() {
    var s = LS.get("tabs.delta");
    if (s && typeof s === "object") T = Object.assign(defaults(), clone(s));
  }
  function primaryDims() {
    var res = LS.get("result");
    var out = {};
    dimKeys().forEach(function (k) { out[k] = res && res.dims && res.dims[k] ? res.dims[k].effective_score : null; });
    return out;
  }
  function ensureReview() {
    if (T.review) return;
    var p = primaryDims();
    T.review = {};
    dimKeys().forEach(function (k) {
      var v = p[k] === null || p[k] === undefined ? 3.5 : p[k];
      T.review[k] = { score: Math.max(0, Math.round((k === "D11A" ? v - 0.5 : v) * 2) / 2), cited: true };
    });
  }
  function reviewInput() {
    var dims = {};
    dimKeys().forEach(function (k) {
      var r = T.review[k];
      dims[k] = r.cited ? { score: r.score, citation: "shots/review-" + k.toLowerCase() + ".png", reason: "复评截图逐项取证" } : { score: r.score, reason: "凭印象，未附证据" };
    });
    return { dimensions: dims };
  }

  /* ---------- 样式 ---------- */
  function injectStyle() {
    if (doc.getElementById("tab-delta-style")) return;
    var css = [
      ".dl-banner{border:2px solid var(--warn);background:var(--warn);color:var(--warn-ink)}.dl-block{border:2px solid var(--fail);background:var(--fail);color:var(--fail-ink)}",
      ".dl-tbl td input[type=number]{width:72px;font:inherit;font-family:var(--font-mono);color:var(--text);background:var(--panel2);border:2px solid var(--line);border-radius:6px;padding:2px 6px}",
      ".dl-tbl td .switch{font-size:12px;padding:0}.dl-tbl tr[data-alert=true] td{background:var(--fail);color:var(--fail-ink)}",
      ".dl-tbl tr[data-alert=true] td .badge{box-shadow:0 0 0 2px var(--fail-ink)}",
      ".dl-tbl th,.dl-tbl td{white-space:nowrap}.dl-tbl td.dl-verdict{white-space:normal;min-width:150px}.dl-code{font-weight:800}",
      ".dl-mwrap{position:relative}.dl-fade{display:none}",
      "@media (max-width:640px){.dl-name,.dl-long{display:none}.dl-tbl td.dl-verdict{white-space:nowrap;min-width:0}",
      ".dl-fade{display:block;position:absolute;top:2px;right:2px;bottom:2px;width:28px;pointer-events:none;border-radius:0 8px 8px 0;background:linear-gradient(90deg,transparent,var(--panel))}",
      ".dl-tbl .switch>span:last-child{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}}",
      ".dl-pre{margin:0;max-height:300px;overflow:auto;white-space:pre-wrap;font:12px/1.6 var(--font-mono);background:var(--panel2);border:2px solid var(--line);border-radius:6px;padding:10px}",
      ".dl-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:16px}",
      ".dl-note{font-size:13px;margin:8px 0 0}.dl-list{margin:6px 0 0;padding-left:18px;font-size:13px}"
    ].join("\n");
    doc.head.appendChild(el("style", { id: "tab-delta-style" }, css));
  }

  /* ---------- DOM ---------- */
  function buildControls(host) {
    V.version = UI.seg({ label: "上轮评分口径", options: [{ value: R.scoring_version, label: R.scoring_version + "（同尺）" }, { value: LEGACY_VERSION, label: LEGACY_VERSION + "（旧尺）" }],
      value: T.prevVersion, testId: "delta-version", onChange: function (v) { T.prevVersion = v; save(); renderAll(); } });
    host.appendChild(UI.card({ title: "轮次设置", subtitle: "口径不同的两轮绝不相减，必须按新尺复评。", body: [V.version] }));
    host.appendChild(UI.card({ title: "合并规则", body: el("ul", { class: "dl-list card-sub" }, [
      el("li", null, "逐维取低：min(主评, 复评)，绝不取平均。"),
      el("li", null, "复评理由没有引证（截图 / 录屏 / 日志 / 局号）的维度按 null 处理，显示未测。"),
      el("li", null, "均值差 > " + ((R.review_delta || {}).mean_max) + " 或任一单项差 > " + ((R.review_delta || {}).item_max) + "：不取平均，先补测。"),
      el("li", null, "复评员只拿匿名复评包：只有事实与证据，不给主评分数与级别。")
    ]) }));
  }
  function buildStage(host) {
    host.appendChild(el("div", { class: "tabpanel-head" }, [el("h2", null, "⑥ 复评合并 × 轮次 Delta"),
      el("p", null, "主评与独立复评逐维取低；轮次之间下降 ≥ 0.5 告警并关联改坏项；口径不同禁止相减；改善或退步只在 Wilson 区间严格不重叠时成立。")]));
    V.dispute = el("div", { class: "banner dl-banner", "data-test": "review-dispute-banner", role: "alert", hidden: true }, "");
    host.appendChild(V.dispute);
    V.merge = el("div", { "data-test": "review-merge" });
    V.mergeSum = el("p", { class: "dl-note", "data-test": "review-summary" }, "");
    V.apply = el("button", { type: "button", class: "btn", "data-test": "review-apply" }, [UI.icon("flag"), "合并分写回算分台"]);
    V.apply.addEventListener("click", applyMerged);
    host.appendChild(UI.card({ title: "匿名独立复评合并", subtitle: "主评取自当前算分台的有效分；复评分与「引证」可逐维修改。", body: [V.merge, V.mergeSum, el("div", { class: "card-actions" }, [V.apply])] }));
    V.pack = el("pre", { class: "dl-pre", "data-test": "review-pack" }, "");
    host.appendChild(UI.card({ title: "匿名复评包（示意）", subtitle: "只含事实与证据字段，不含主评分数与级别，避免锚定。", body: V.pack }));

    V.blocked = el("div", { class: "banner dl-block", "data-test": "delta-version-blocked", role: "alert", hidden: true }, "");
    host.appendChild(V.blocked);
    V.slope = el("div", { "data-test": "delta-slope" });
    V.table = el("div", { "data-test": "delta-table" });
    host.appendChild(UI.card({ title: "轮次 Delta（上轮 → 本轮）", subtitle: "斜率图只画有变化的维度；任一维下降 ≥ 0.5 标红，并列出可能改坏它的上轮改进项。", body: [V.slope, V.table] }));
    V.expect = el("div", { "data-test": "delta-expected" });
    V.wilson = el("div", { "data-test": "delta-wilson" });
    V.wilsonNote = el("p", { class: "dl-note", "data-test": "delta-wilson-note" }, "");
    host.appendChild(UI.card({ title: "上轮改进项：预计 vs 实际", body: V.expect }));
    host.appendChild(UI.card({ title: "改善 / 退步判定：Wilson 95% 区间", subtitle: "中档画像胜率，两轮区间严格不重叠才算改善或退步。", body: [V.wilson, V.wilsonNote] }));
    host.appendChild(UI.card({ body: UI.copyBox({ label: "等价 CLI 命令", testId: "delta-cli",
      text: "python -B tools/playtest_eval_cli.py merge primary.json merged.json --config configs/art-first.yaml --review review.json --require-citations" }) }));
  }

  /* ---------- 合并 ---------- */
  function applyMerged() {
    if (!V || !V.lastMerge || V.lastMerge.disputed) return;
    var p = clone(LS.get("payload") || {});
    p.dims = p.dims || {};
    Object.keys(V.lastMerge.dimensions).forEach(function (k) {
      var m = V.lastMerge.dimensions[k];
      if (m.effective_score === null || k === "D11A") return;
      p.dims[k] = Object.assign({}, p.dims[k] && typeof p.dims[k] === "object" ? p.dims[k] : { evidence: "E3" }, { score: m.effective_score, reason: "主复评逐维取低合并" });
    });
    LS.set({ payload: p });
  }
  function renderMerge() {
    var F = global.PlaytestFlow;
    ensureReview();
    var prim = primaryDims();
    var primary = { dimensions: {} };
    dimKeys().forEach(function (k) { primary.dimensions[k] = { effective_score: prim[k] }; });
    var mr = F ? F.mergeReview(primary, reviewInput(), { requireCitations: true, rules: R }) : null;
    V.lastMerge = mr;
    V.merge.textContent = "";
    if (!mr) { V.merge.appendChild(el("p", { class: "card-sub" }, "流程内核未加载。")); return; }
    var disputeDims = mr.disputes.map(function (d) { return d.dimension; });
    var rows = dimKeys().map(function (k) {
      var m = mr.dimensions[k] || {};
      var r = T.review[k];
      var input = el("input", { type: "number", min: "0", max: "5", step: "0.5", value: String(r.score), "data-test": "review-score-" + k, "aria-label": k + " 复评分" });
      input.addEventListener("change", function () { var v = Number(input.value); if (isFinite(v)) { T.review[k].score = Math.max(0, Math.min(5, v)); save(); renderMerge(); } });
      var cite = UI.toggle({ label: "引证", checked: r.cited, testId: "review-cite-" + k, onChange: function (v) { T.review[k].cited = v; save(); renderMerge(); } });
      var merged = m.effective_score === null || m.effective_score === undefined ? UI.statusBadge("untested") : el("b", { class: "num" }, fmt(m.effective_score));
      return { dim: dimCell(k), primary: prim[k] === null ? UI.statusBadge("untested") : fmt(prim[k]), review: input, cite: cite, merged: merged,
        delta: m.delta === null || m.delta === undefined ? "—" : fmt(m.delta), flag: disputeDims.indexOf(k) >= 0 ? badge("warning", "争议") : (m.citation_missing ? badge("untested", "无引证") : "") };
    });
    var tblWrap = UI.table({ testId: "review-table", columns: [{ key: "dim", label: "维度" }, { key: "primary", label: "主评", align: "right" }, { key: "review", label: "复评" },
      { key: "cite", label: "引证" }, { key: "merged", label: "合并（取低）", align: "right" }, { key: "delta", label: "差", align: "right" }, { key: "flag", label: "标记" }], rows: rows });
    V.merge.appendChild(el("div", { class: "dl-mwrap" }, [tblWrap, el("span", { class: "dl-fade", "aria-hidden": "true" })]));
    V.merge.querySelector("table").classList.add("dl-tbl");
    V.mergeSum.textContent = "均值差 " + fmt(mr.mean_delta, 3) + " · 最大单项差 " + fmt(mr.max_item_delta) + " · 无引证维度 " + (mr.citation_missing_dims.length ? mr.citation_missing_dims.join("、") : "无");
    if (mr.disputed) {
      V.dispute.removeAttribute("hidden");
      V.dispute.textContent = "";
      V.dispute.appendChild(UI.icon("warn"));
      V.dispute.appendChild(doc.createTextNode("主复评分歧：不取平均，先补测。" + mr.disputes.map(function (d) { return d.dimension === "MEAN" ? "均值差 " + d.delta : d.dimension + " 差 " + d.delta; }).join("；")));
    } else V.dispute.setAttribute("hidden", "");
    V.apply.disabled = mr.disputed;
    V.apply.title = mr.disputed ? "存在争议：先补测再合并" : "把逐维取低后的合并分写回算分台";
    var pack = {
      build: "build-r2", seed: LS.get("seed"), platform: LS.get("platform"), protocol: "盲评：只看事实与证据，独立给分，理由必须附引证",
      facts: ["新手 2 局均在 30 秒内被落焰击中", "中档画像吞键 3 次（输入队列有记录、无反馈）", "同屏实体 ≥ 6 时持续抛错", "提灯光照把萤火与危险物分层清楚"],
      evidence: ["runs.jsonl", "shots/live-overview.png", "rec/medium-a-01.webm", "metrics.json#first_success_p50_s", "f004-medium-a-03.png"],
      withheld: ["主评分数", "主评级别", "加权总分", "平台判闸结论"]
    };
    V.pack.textContent = JSON.stringify(pack, null, 2);
  }

  /* ---------- 轮次 Delta ---------- */
  function renderDelta() {
    var F = global.PlaytestFlow;
    var cur = primaryDims();
    var prev = { scoring_version: T.prevVersion, dimensions: {} };
    var curIn = { scoring_version: (LS.get("result") || {}).scoring_version || R.scoring_version, dimensions: {} };
    dimKeys().forEach(function (k) { prev.dimensions[k] = { effective_score: T.prev[k] }; curIn.dimensions[k] = { effective_score: cur[k] }; });
    var dr = F ? F.delta(prev, curIn) : null;
    V.table.textContent = "";
    V.slope.textContent = "";
    if (!dr) return;
    if (dr.blocked) {
      V.blocked.removeAttribute("hidden");
      V.blocked.textContent = "";
      V.blocked.appendChild(UI.icon("cross"));
      V.blocked.appendChild(doc.createTextNode("口径变更，禁止相减，请按新尺复评（上轮 " + dr.previous_version + " · 本轮 " + dr.current_version + "）。"));
      V.table.appendChild(el("p", { class: "card-sub" }, "两轮口径不同：斜率图与逐维差值已停用。"));
      if (V.slopeChart) { V.slopeChart.destroy(); V.slopeChart = null; }
    } else {
      V.blocked.setAttribute("hidden", "");
      var all = dimKeys().filter(function (k) { return dr.dims[k]; });
      var moved = all.filter(function (k) { return dr.dims[k].diff !== null && Math.abs(dr.dims[k].diff) >= 0.05; });
      var rows = (moved.length ? moved : all).map(function (k) { return { label: k, prev: dr.dims[k].prev, cur: dr.dims[k].cur }; });
      if (global.LabCharts) {
        var data = { leftLabel: "上轮", rightLabel: "本轮", rows: rows, alertDrop: 0.5 };
        if (V.slopeChart) V.slopeChart.update(data); else V.slopeChart = global.LabCharts.slope(V.slope, data, { label: "轮次斜率图", height: 340 });
      }
      var tbl = el("table", { class: "tbl dl-tbl", "data-test": "delta-rows" });
      tbl.appendChild(el("thead", null, el("tr", null, ["维度", "上轮", "本轮", "差", "判定"].map(function (h) { return el("th", { scope: "col" }, h); }))));
      var body = el("tbody");
      dimKeys().forEach(function (k) {
        var d = dr.dims[k];
        if (!d) return;
        var link = d.alert ? PREV_ITEMS.filter(function (it) { return it.risk.indexOf(k) >= 0; }) : [];
        var verdict = d.alert ? [badge("fail", "下降 ≥ 0.5")].concat(link.length ? [el("span", { title: link.map(function (it) { return it.id + " " + it.title + "：" + it.note; }).join("；") }, " " + link.map(function (it) { return it.id; }).join("、")),
            el("span", { class: "dl-long" }, " 疑似改 A 坏 B：" + link.map(function (it) { return it.title + "（" + it.note + "）"; }).join("；"))]
          : [el("span", null, " 先复测"), el("span", { class: "dl-long" }, "：未找到关联改进项")]) : (d.diff !== null && d.diff > 0.001 ? [badge("pass", "上升")] : [el("span", null, "持平")]);
        body.appendChild(el("tr", { "data-alert": String(!!d.alert), "data-dim": k }, [el("td", null, dimCell(k)), el("td", { class: "num" }, fmt(d.prev)),
          el("td", { class: "num" }, fmt(d.cur)), el("td", { class: "num" }, signed(d.diff)), el("td", { class: "dl-verdict" }, verdict)]));
      });
      tbl.appendChild(body);
      V.table.appendChild(el("div", { class: "tbl-wrap" }, tbl));
    }
    var weights = (LS.get("result") || {}).weighted ? LS.get("result").weighted.effective_weights : {};
    var exRows = PREV_ITEMS.map(function (it) {
      var actual = null;
      if (!dr.blocked) {
        actual = 0;
        it.targets.forEach(function (k) { var d = dr.dims[k]; if (d && d.diff !== null) actual += d.diff * (weights[k] || 0); });
      }
      var st = actual === null ? "untested" : (actual + 1e-9 >= it.expected ? "pass" : (actual > 1e-9 ? "warning" : "fail"));
      return { id: it.id + " " + it.title, target: it.targets.join("、"), expected: signed(it.expected), actual: actual === null ? "口径不同，不可比" : signed(actual), st: badge(st, actual === null ? "未测" : (st === "pass" ? "达到预计" : (st === "warning" ? "低于预计" : "没有提分"))) };
    });
    V.expect.textContent = "";
    V.expect.appendChild(UI.table({ testId: "delta-expected-table", columns: [{ key: "id", label: "改进项" }, { key: "target", label: "目标维" }, { key: "expected", label: "预计加权", align: "right" },
      { key: "actual", label: "实际加权", align: "right" }, { key: "st", label: "结论" }], rows: exRows }));
    var Fw = global.PlaytestFlow;
    if (Fw && global.LabCharts) {
      var a = Fw.wilson(WIN.prev.k, WIN.prev.n), b = Fw.wilson(WIN.cur.k, WIN.cur.n);
      var data2 = { rows: [{ label: "上轮", k: WIN.prev.k, n: WIN.prev.n }, { label: "本轮", k: WIN.cur.k, n: WIN.cur.n }] };
      if (V.wilsonChart) V.wilsonChart.update(data2); else V.wilsonChart = global.LabCharts.wilsonBand(V.wilson, data2, { label: "两轮胜率 Wilson 区间" });
      var overlap = !(a.hi < b.lo || b.hi < a.lo);
      V.wilsonNote.textContent = (overlap ? "区间重叠（" : "区间不重叠（") + fmt(a.lo * 100, 0) + "%–" + fmt(a.hi * 100, 0) + "% vs " + fmt(b.lo * 100, 0) + "%–" + fmt(b.hi * 100, 0) + "%）：" +
        (overlap ? "不能判改善，胜率从 30% 到 50% 仍在抽样误差内，需加局。" : "可以判定改善或退步。");
      V.wilsonNote.setAttribute("data-overlap", String(overlap));
    }
  }
  function renderAll() {
    if (!V) return;
    V.version.setValue(T.prevVersion);
    renderMerge();
    renderDelta();
  }

  /* ---------- 预设 ---------- */
  function presetApply(mutateFn) {
    return function () {
      LS.set({ payload: round2Payload(), platform: "internal" });
      T = defaults();
      T.review = null;
      ensureReview();
      mutateFn(T);
      save();
      renderAll();
    };
  }
  var PRESETS = {
    "regression-alert": { label: "回归告警（D2 掉 0.5）", apply: presetApply(function () {}) },
    "version-mismatch": { label: "口径变更", apply: presetApply(function (t) { t.prevVersion = LEGACY_VERSION; }) },
    "review-dispute": { label: "主复评分歧", apply: presetApply(function (t) { t.review.D2 = { score: 2.5, cited: true }; t.review.D3 = { score: 4.0, cited: false }; }) }
  };

  global.PlaytestTabs.register("delta", {
    presets: PRESETS,
    mount: function (ctx) {
      injectStyle();
      restore();
      V = {};
      buildControls(ctx.controls);
      buildStage(ctx.stage);
      renderAll();
    },
    unmount: function () {
      if (V) ["slopeChart", "wilsonChart"].forEach(function (k) { if (V[k]) V[k].destroy(); });
      V = null;
    },
    onState: function (state, changed) {
      if (!V) return;
      if (changed.indexOf("payload") >= 0 || changed.indexOf("result") >= 0) renderAll();
    }
  });
  global.PlaytestDeltaTab = { round2Payload: round2Payload };
})(typeof window !== "undefined" ? window : globalThis);
