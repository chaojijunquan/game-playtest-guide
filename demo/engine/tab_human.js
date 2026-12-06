/* tab_human.js — 页签 ⑧ 真人校准台：最小必答四问（AI 不得代答）、miniPXI 11 构念（只列构念名与 -3..+3 档位，不含任何题面原文）、
 * D11A 逐项真人校准（负责人 1 条或 ≥3 位不同真人同轮，规范化去重），以及 REPORT 模板。
 * 校准记录写入 LabState.payload.calibration，由 PlaytestCore.evaluate 判定是否解锁；本文件不另写校准算法。零依赖 / file:// 可用。
 */
(function (global) {
  "use strict";

  if (!global.PlaytestTabs || !global.LabUI || !global.LabState) return;
  var UI = global.LabUI;
  var LS = global.LabState;
  var doc = global.document;
  var R = global.PLAYTEST_RULES || {};
  var SVG = "http://www.w3.org/2000/svg";
  var SUBS = ["A1", "A2", "A3", "A4", "A5", "A6"];
  var SUBJ = ["D3", "D10", "D11B"];
  var QUESTIONS = [
    { id: "q1", short: "不耐烦", text: "会不会不耐烦？" },
    { id: "q2", short: "手累 / 失误", text: "手上累不累、有没有操作失误？" },
    { id: "q3", short: "再来一局", text: "想不想再来一局？" },
    { id: "q4", short: "被卡住", text: "有没有哪一刻被卡住？" }
  ];
  var BLIND = ["没有不耐烦机制：AI 不会因为等待或重复而烦躁", "没有手：AI 零操作失误，也不会手累", "有先验污染：AI 读过规则与代码，会高估游戏的自解释能力"];
  var PXI = [
    { id: "mastery", name: "掌控感" }, { id: "challenge", name: "挑战" }, { id: "progress", name: "进度反馈" }, { id: "audiovisual", name: "视听吸引" },
    { id: "clarity", name: "目标与规则清晰" }, { id: "meaning", name: "意义" }, { id: "curiosity", name: "好奇" }, { id: "competence", name: "精通" },
    { id: "autonomy", name: "自主" }, { id: "immersion", name: "沉浸" }, { id: "enjoyment", name: "乐趣" }
  ];
  var LINKS = { q1: ["challenge", "progress", "immersion", "enjoyment"], q2: ["mastery", "competence", "challenge"],
    q3: ["enjoyment", "curiosity", "meaning", "autonomy"], q4: ["clarity", "progress", "mastery"] };
  var PXI_URL = "https://playerexperienceinventory.org/";
  var QCOLOR = ["var(--play)", "var(--art)", "var(--tech)", "var(--fail)"];

  function clone(v) { return JSON.parse(JSON.stringify(v)); }
  function el(tag, attrs, kids) { return UI.el(tag, attrs, kids); }
  function fmt(v, d) { return UI.fmt(v, d === undefined ? 2 : d); }
  function badge(status, text) { var b = UI.statusBadge(status); if (text) b.lastChild.textContent = text; return b; }
  function norm(name) {
    var s = String(name || "");
    if (s.normalize) s = s.normalize("NFKC");
    return s.trim().toLowerCase().replace(/\s+/g, " ");
  }
  function sampleAnswers() {
    return { q1: "第 3 局开始有点烦：落焰连续砸在同一片区域，躲完马上又来。", q2: "手不累，但冲刺方向和预期不一致，失误两次。",
      q3: "想再来一局，因为差两只萤火就集齐了。", q4: "第一次不知道光束会横扫整条走廊，被卡在原地挨了一下。" };
  }
  function defaultReport() {
    return { tester: "tester-01", build: "build-r3", minutes: 35, first: "部分", mood: "好奇", pains: "高｜平衡｜新手 30 秒内被落焰连击\n中｜设计｜收集与躲避目标互相打架\n低｜打磨｜结算页按钮离手指太远",
      bugs: "冲刺方向偶尔取上一帧方向 | 是\n同屏实体多时帧时间尖峰 | 否", replay: "也许", difficulty: "偏难", pace: "偏快", length: 12,
      top3: "加长落焰预警\n冲刺取当前按键方向\n第一次光束前给一次演示" };
  }
  function defaults() { return { answers: { q1: "", q2: "", q3: "", q4: "" }, pxi: {}, records: [], report: defaultReport() }; }
  var T = defaults();
  var V = null;

  function save() { LS.set("tabs.human", clone(T)); }
  function restore() { var s = LS.get("tabs.human"); if (s && typeof s === "object") T = Object.assign(defaults(), clone(s)); }

  /* ---------- 记录 → payload.calibration ---------- */
  function distinctInfo() {
    var rounds = {};
    T.records.forEach(function (r) {
      var k = String(r.round || "r1").trim() || "r1";
      rounds[k] = rounds[k] || { owners: {}, humans: {}, raw: 0 };
      rounds[k].raw += 1;
      var n = norm(r.reviewer);
      if (!n) return;
      if (r.type === "owner") rounds[k].owners[n] = true; else rounds[k].humans[n] = true;
    });
    var best = { round: null, owners: 0, humans: 0, distinct: 0, raw: 0 };
    Object.keys(rounds).sort().forEach(function (k) {
      var o = Object.keys(rounds[k].owners).length, h = Object.keys(rounds[k].humans).length;
      var d = Object.keys(Object.assign({}, rounds[k].owners, rounds[k].humans)).length;
      if (d > best.distinct) best = { round: k, owners: o, humans: h, distinct: d, raw: rounds[k].raw };
    });
    return best;
  }
  function adoption(p, res) {
    var info = distinctInfo();
    var minRev = Number((R.steam && R.steam.thresholds && R.steam.thresholds.human_calibration_min_reviewers) || 3);
    var src = T.records.filter(function (r) { return String(r.round || "r1").trim() === info.round; });
    var owners = src.filter(function (r) { return r.type === "owner"; });
    var pool = owners.length ? owners : (info.humans >= minRev ? src.filter(function (r) { return r.type !== "owner"; }) : []);
    var seen = {}, uniq = [];
    pool.forEach(function (r) { var n = norm(r.reviewer); if (n && !seen[n]) { seen[n] = true; uniq.push(r); } });
    var out = [];
    SUBJ.forEach(function (d) {
      var vals = uniq.map(function (r) { return Number(r[d]); }).filter(function (v) { return isFinite(v); });
      if (!vals.length) return;
      var avg = vals.reduce(function (a, b) { return a + b; }, 0) / vals.length;
      var entry = p.dims && p.dims[d] && typeof p.dims[d] === "object" ? p.dims[d] : null;
      var bot = entry ? (entry.bot_score !== undefined ? entry.bot_score : entry.score) : null;
      if (bot === null || bot === undefined) return;
      out.push({ dim: d, bot: bot, human: avg, adopt: Math.abs(avg - bot) > 1 + 1e-9 });
    });
    return out;
  }
  function writePayload() {
    var p = clone(LS.get("payload") || {});
    p.dims = p.dims || {};
    SUBJ.forEach(function (d) {
      var e = p.dims[d];
      if (e && typeof e === "object" && e.bot_score !== undefined) { e.score = e.bot_score; delete e.bot_score; delete e.rater; e.reason = e.reason === "真人校准：分差 > 1 采用真人值" ? "" : e.reason; }
    });
    delete p.calibrated;
    if (T.records.length) {
      p.calibration = { records: T.records.map(function (r) {
        var rnd = String(r.round || "r1").trim() || "r1";
        var rec = { reviewer: norm(r.reviewer), reviewer_type: r.type === "owner" ? "owner" : "human", round: rnd,
          evidence: "demo://human-cal-" + rnd + ".yaml", reason: "同轮真人校准台实填记录", dimensions: {} };
        SUBS.forEach(function (a) { if (isFinite(Number(r[a]))) rec[a] = Number(r[a]); });
        SUBJ.forEach(function (d) { if (isFinite(Number(r[d]))) rec.dimensions[d] = Number(r[d]); });
        return rec;
      }) };
      adoption(p).forEach(function (a) {
        if (!a.adopt) return;
        var e = p.dims[a.dim];
        e.bot_score = a.bot;
        e.score = Math.round(a.human * 2) / 2;
        e.rater = "human";
        e.reason = "真人校准：分差 > 1 采用真人值";
      });
    } else {
      delete p.calibration;
      p.calibrated = false;
    }
    LS.set({ payload: p });
  }

  /* ---------- 样式与 DOM ---------- */
  function injectStyle() {
    if (doc.getElementById("tab-human-style")) return;
    var css = [
      ".hm-q{border:2px solid var(--line);border-radius:10px;padding:10px 12px;background:var(--panel2);margin-bottom:8px}",
      ".hm-q header{display:flex;flex-wrap:wrap;justify-content:space-between;align-items:center;gap:6px 8px;margin-bottom:6px}.hm-q b{display:inline-flex;gap:6px;align-items:center;min-width:0}",
      ".hm-q textarea,.hm-report textarea{width:100%;min-height:52px;font:inherit;font-size:13px;color:var(--text);background:var(--panel);border:2px solid var(--line);border-radius:6px;padding:6px 8px;resize:vertical}",
      ".hm-blind{margin:0;padding-left:18px;font-size:13px}.hm-blind li{margin:4px 0}",
      ".hm-pxi{display:grid;grid-template-columns:minmax(96px,auto) 1fr;gap:6px 12px;align-items:center;font-size:13px}.hm-pxi .seg button{padding:2px 7px;font-size:12px;font-family:var(--font-mono)}",
      ".hm-pxi .ctl{margin:0}.hm-map{display:block;width:100%;height:auto;margin-top:12px}.hm-maplist{display:none;margin:12px 0 0;padding:0;list-style:none;font-size:13px}",
      ".hm-maplist li{border-left:4px solid var(--line);padding:4px 8px;margin:4px 0;background:var(--panel2);border-radius:0 6px 6px 0}",
      ".hm-four{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,220px);gap:12px;align-items:start}.hm-blindbox{border:2px dashed var(--line);border-radius:10px;padding:10px 12px}",
      ".hm-blindbox h3{margin:0 0 6px;color:var(--text)}@media (max-width:760px){.hm-four{grid-template-columns:1fr}}",
      "@media (max-width:640px){.hm-map{display:none}.hm-maplist{display:block}}",
      ".hm-recs{display:flex;flex-direction:column;gap:8px}.hm-rec{border:2px solid var(--line);border-radius:10px;padding:8px 10px;background:var(--panel2)}",
      ".hm-rec label{display:flex;flex-direction:column;gap:2px;font-size:12px;font-weight:700;color:var(--muted);min-width:0}",
      ".hm-rec-head{display:flex;flex-wrap:wrap;gap:8px;align-items:flex-end;margin-bottom:6px}.hm-rec-head label:first-child{flex:1 1 140px}",
      ".hm-rec-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(58px,1fr));gap:6px}",
      ".hm-rec input,.hm-rec select{width:100%;min-width:0;font:inherit;font-size:13px;font-variant-numeric:tabular-nums;color:var(--text);background:var(--panel);border:2px solid var(--line);border-radius:6px;padding:3px 6px}",
      ".hm-rec input[data-field=round]{width:64px}",
      ".hm-stats{display:flex;flex-wrap:wrap;gap:10px 16px;align-items:center;font-size:13px}.hm-stats b{font:800 22px/1.1 var(--font-mono);font-variant-numeric:tabular-nums}",
      ".hm-report{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:8px 12px}.hm-report label{font-size:12px;font-weight:700}.hm-report .seg button{font-size:12px;padding:2px 7px}",
      ".hm-report input{width:100%;font:inherit;font-size:13px;color:var(--text);background:var(--panel);border:2px solid var(--line);border-radius:6px;padding:4px 6px}",
      ".hm-pre{margin:8px 0 0;width:100%;max-height:360px;overflow:auto;white-space:pre-wrap;overflow-wrap:anywhere;font:13px/1.6 var(--font-sans);background:var(--panel2);border:2px solid var(--line);border-radius:6px;padding:10px}"
    ].join("\n");
    doc.head.appendChild(el("style", { id: "tab-human-style" }, css));
  }

  function buildFour() {
    V.qs = {};
    var body = QUESTIONS.map(function (q, i) {
      var ta = el("textarea", { "data-test": "human-" + q.id, "data-human-only": "true", "aria-label": q.text + "（仅限真人作答）", placeholder: "仅限真人测试者亲口回答；实验室与 AI 不预填、不代答。" });
      ta.value = T.answers[q.id] || "";
      ta.addEventListener("change", function () { T.answers[q.id] = ta.value; save(); renderAll(); });
      var st = UI.statusBadge("untested");
      V.qs[q.id] = { ta: ta, st: st };
      return el("div", { class: "hm-q" }, [el("header", null, [el("b", null, [UI.icon("lock", "ic-sm"), (i + 1) + ". " + q.text]), st]), ta]);
    });
    var blind = el("aside", { class: "hm-blindbox" }, [el("h3", null, "AI 三大结构性盲区"), el("ul", { class: "hm-blind card-sub" }, BLIND.map(function (b) { return el("li", null, b); }))]);
    return UI.card({ title: "第一层 · 最小必答四问", subtitle: "锁图标表示 AI 不得代答：这四问测的正是 AI 的结构性盲区。", testId: "human-four",
      body: el("div", { class: "hm-four" }, [el("div", null, body), blind]) });
  }
  function buildControls(host) {
    host.appendChild(UI.card({ title: "校准规则", body: el("ul", { class: "hm-blind card-sub" }, [
      el("li", null, "负责人 1 条完整记录，或同一轮 ≥ 3 位不同真人逐项记录，才解锁主观维与 D11A。"),
      el("li", null, "审核人名先规范化（去空白、统一大小写与全半角）再去重，同一人重复只计 1 人。"),
      el("li", null, "与 Bot 分差 > 1 的项采用真人值，并写进差异记录。"),
      el("li", null, "四问只收真人原话，实验室与 AI 不预填、不代答。")]) }));
  }

  function buildMap() {
    var w = 640, h = 330;
    var svg = doc.createElementNS(SVG, "svg");
    svg.setAttribute("viewBox", "0 0 " + w + " " + h);
    svg.setAttribute("class", "hm-map");
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", "四问与 miniPXI 11 构念对应关系");
    svg.setAttribute("data-test", "human-map");
    function node(tag, attrs, style) { var n = doc.createElementNS(SVG, tag); Object.keys(attrs).forEach(function (k) { n.setAttribute(k, attrs[k]); }); if (style) n.setAttribute("style", style); svg.appendChild(n); return n; }
    var qy = {}, py = {};
    QUESTIONS.forEach(function (q, i) { qy[q.id] = 50 + i * 76; });
    PXI.forEach(function (c, i) { py[c.id] = 18 + i * 29; });
    Object.keys(LINKS).forEach(function (q, qi) {
      LINKS[q].forEach(function (c) {
        node("path", { d: "M170 " + qy[q] + " C 300 " + qy[q] + ", 340 " + py[c] + ", 470 " + py[c], fill: "none", "stroke-width": "2", "data-q": q }, "stroke:" + QCOLOR[qi] + ";opacity:.8");
      });
    });
    QUESTIONS.forEach(function (q, qi) {
      node("rect", { x: "8", y: String(qy[q.id] - 15), width: "162", height: "30", rx: "6" }, "fill:var(--panel2);stroke:" + QCOLOR[qi] + ";stroke-width:2");
      var t = node("text", { x: "18", y: String(qy[q.id] + 5), "font-size": "13", "font-weight": "700" }, "fill:var(--text);font-family:var(--font-sans)");
      t.textContent = "问 · " + q.short;
    });
    PXI.forEach(function (c) {
      node("circle", { cx: "474", cy: String(py[c.id]), r: "5" }, "fill:var(--art)");
      var t = node("text", { x: "486", y: String(py[c.id] + 4), "font-size": "13" }, "fill:var(--text);font-family:var(--font-sans)");
      t.textContent = c.name;
    });
    return svg;
  }

  function buildStage(host) {
    host.appendChild(el("div", { class: "tabpanel-head" }, [el("h2", null, "⑧ 真人校准台"),
      el("p", null, "四问由真人作答；miniPXI 只列构念与档位；D11A 与主观维由负责人 1 条或 ≥ 3 位不同真人同轮记录解锁，解锁后实时回写算分台。")]));
    host.appendChild(buildFour());
    V.pxi = {};
    var grid = el("div", { class: "hm-pxi", "data-test": "human-pxi" });
    PXI.forEach(function (c) {
      var opts = [-3, -2, -1, 0, 1, 2, 3].map(function (v) { return { value: v, label: (v > 0 ? "+" : "") + v }; });
      var s = UI.seg({ options: opts, value: T.pxi[c.id] === undefined ? null : T.pxi[c.id], testId: "pxi-" + c.id, label: null,
        onChange: function (v) { T.pxi[c.id] = v; save(); renderAll(); } });
      s.querySelector(".seg").setAttribute("aria-label", c.name + " 档位");
      V.pxi[c.id] = s;
      grid.appendChild(el("span", null, c.name));
      grid.appendChild(s);
    });
    host.appendChild(UI.card({ title: "第二层 · miniPXI 11 构念（-3 … +3）", testId: "human-pxi-card",
      subtitle: "这里只列构念名与档位，不收录任何题面原文；正式施测请使用官方量表。",
      body: [el("p", { class: "card-sub" }, ["官方来源：", el("a", { href: PXI_URL, target: "_blank", rel: "noopener", "data-test": "human-pxi-link" }, "miniPXI (Haider et al., CHI PLAY 2022)")]),
        grid, buildMap(), el("ul", { class: "hm-maplist", "data-test": "human-maplist" }, QUESTIONS.map(function (q, qi) {
          return el("li", { style: "border-left-color:" + QCOLOR[qi] }, [el("b", null, "问 · " + q.short), " → " + LINKS[q.id].map(function (c) { return PXI.filter(function (x) { return x.id === c; })[0].name; }).join("、")]);
        }))] }));

    V.distinct = el("b", { "data-test": "human-distinct-count" }, "0");
    V.unlocked = el("span", { class: "badge", "data-test": "human-unlocked", "data-unlocked": "false", "data-status": "untested" }, "");
    V.d11a = el("b", { "data-test": "human-d11a-effective" }, "—");
    V.reason = el("p", { class: "card-sub", "data-test": "human-reason" }, "");
    V.dedupe = el("p", { class: "card-sub", "data-test": "human-dedupe" }, "");
    V.records = el("div", { "data-test": "human-records" });
    V.diverge = el("div", { "data-test": "human-divergences" });
    var add = el("button", { type: "button", class: "btn", "data-test": "human-add" }, "添加一条真人记录");
    add.addEventListener("click", function () { T.records.push({ reviewer: "tester-0" + (T.records.length + 1), type: "human", round: "r2", A1: 4, A2: 4, A3: 4, A4: 4, A5: 4, A6: 4, D3: 4, D10: 4, D11B: 4 }); save(); writePayload(); });
    host.appendChild(UI.card({ title: "第三层 · D11A 逐项真人校准与解锁", testId: "human-calibration", body: [
      el("div", { class: "hm-stats" }, [el("span", null, ["去重后独立真人 ", V.distinct]), V.unlocked, el("span", null, ["D11A 有效分 ", V.d11a])]),
      V.reason, V.dedupe, V.records, el("div", { class: "card-actions" }, [add]),
      el("h3", { style: "margin:12px 0 4px" }, "差异记录（与 Bot 分差 > 1 采用真人值）"), V.diverge] }));

    V.report = el("div", { class: "hm-report" });
    V.md = el("pre", { class: "hm-pre", "data-test": "human-report-md", "aria-label": "REPORT Markdown 预览" }, "");
    var copy = el("button", { type: "button", class: "btn", "data-test": "human-report-copy" }, [UI.icon("copy"), el("span", { "data-label": "" }, "复制")]);
    copy.addEventListener("click", function () { UI.copyText(V.md.textContent, copy); });
    host.appendChild(UI.card({ title: "REPORT 模板", badge: copy, subtitle: "会话信息、第一印象、痛点、bug、总体评估、Top 3，发现按设计变更 / 平衡调整 / Bug / 打磨四桶路由；右上角一键复制 Markdown。",
      body: [V.report, el("h3", { style: "margin:12px 0 0" }, "Markdown 预览"), V.md], testId: "human-report" }));
    buildReportForm();
  }

  function field(label, input) { return el("div", null, [el("label", null, label), input]); }
  function textIn(key, multi) {
    var i = el(multi ? "textarea" : "input", multi ? { "data-test": "report-" + key } : { type: "text", "data-test": "report-" + key });
    i.value = String(T.report[key] === undefined ? "" : T.report[key]);
    i.addEventListener("change", function () { T.report[key] = i.value; save(); renderReport(); });
    return i;
  }
  function segIn(key, opts) {
    return UI.seg({ options: opts, value: T.report[key], testId: "report-" + key, onChange: function (v) { T.report[key] = v; save(); renderReport(); } });
  }
  function buildReportForm() {
    V.report.textContent = "";
    [field("测试者", textIn("tester")), field("构建号", textIn("build")), field("会话分钟", textIn("minutes")),
      field("第一印象：看懂了吗", segIn("first", ["是", "否", "部分"])), field("情绪", segIn("mood", ["兴奋", "好奇", "平静", "困惑", "烦躁"])),
      field("痛点（每行：高 / 中 / 低｜设计 / 平衡 / 打磨｜描述）", textIn("pains", true)), field("Bug（每行：描述 | 可复现 是 / 否）", textIn("bugs", true)),
      field("会再玩吗", segIn("replay", ["会", "也许", "不会"])), field("难度", segIn("difficulty", ["偏易", "合适", "偏难"])),
      field("节奏", segIn("pace", ["偏慢", "合适", "偏快"])), field("理想会话长度（分钟）", textIn("length")), field("Top 3", textIn("top3", true))
    ].forEach(function (n) { V.report.appendChild(n); });
  }

  /* ---------- 渲染 ---------- */
  function reportMarkdown() {
    var r = T.report;
    var buckets = { "设计变更": [], "平衡调整": [], "Bug": [], "打磨": [] };
    var map = { "设计": "设计变更", "平衡": "平衡调整", "打磨": "打磨" };
    var pains = String(r.pains || "").split("\n").filter(Boolean).map(function (l) {
      var parts = l.split("｜");
      var sev = parts.length > 2 ? parts[0] : "中", bucket = parts.length > 2 ? map[parts[1]] || "打磨" : "打磨", text = parts.length > 2 ? parts.slice(2).join("｜") : l;
      buckets[bucket].push(text);
      return "| " + sev + " | " + text + " | " + bucket + " |";
    });
    var bugs = String(r.bugs || "").split("\n").filter(Boolean).map(function (l) {
      var parts = l.split("|"), text = parts[0].trim(), rep = (parts[1] || "否").trim();
      buckets.Bug.push(text);
      return "| " + text + " | " + rep + " |";
    });
    var answered = QUESTIONS.map(function (q) { return "- " + q.text + " " + (T.answers[q.id] ? T.answers[q.id] : "（待真人作答）"); });
    var lines = ["# 试玩 REPORT · " + r.tester + " · " + r.build, "", "## 会话信息", "- 测试者：" + r.tester + "　构建：" + r.build + "　时长：" + r.minutes + " 分钟", "",
      "## 第一印象", "- 看懂了吗：" + r.first + "　情绪：" + r.mood, "", "## 最小必答四问（真人作答）"].concat(answered, ["", "## 痛点", "| 严重度 | 描述 | 路由 |", "| --- | --- | --- |"], pains,
      ["", "## Bug", "| 描述 | 可复现 |", "| --- | --- |"], bugs,
      ["", "## 总体评估", "- 会再玩吗：" + r.replay + "　难度：" + r.difficulty + "　节奏：" + r.pace + "　理想会话：" + r.length + " 分钟", "", "## Top 3"],
      String(r.top3 || "").split("\n").filter(Boolean).map(function (t, i) { return (i + 1) + ". " + t; }),
      ["", "## 发现四桶路由"], Object.keys(buckets).map(function (k) { return "- " + k + "：" + (buckets[k].length ? buckets[k].join("；") : "无"); }));
    return lines.join("\n");
  }
  function renderReport() { if (V) V.md.textContent = reportMarkdown(); }
  function renderRecords(res) {
    V.records.textContent = "";
    var list = el("div", { class: "hm-recs", "data-test": "human-records-list" });
    T.records.forEach(function (r, idx) {
      function inp(key, type) {
        var i = el("input", { type: type || "number", step: "0.5", min: "0", max: "5", value: String(r[key] === undefined ? "" : r[key]), "data-field": key, "aria-label": key });
        i.addEventListener("change", function () { T.records[idx][key] = type === "text" ? i.value : Number(i.value); save(); writePayload(); });
        return i;
      }
      var sel = el("select", { "data-field": "type", "aria-label": "身份" }, [el("option", { value: "human" }, "真人"), el("option", { value: "owner" }, "负责人")]);
      sel.value = r.type;
      sel.addEventListener("change", function () { T.records[idx].type = sel.value; save(); writePayload(); });
      var del = el("button", { type: "button", class: "btn", "aria-label": "删除记录" }, "删");
      del.addEventListener("click", function () { T.records.splice(idx, 1); save(); writePayload(); });
      list.appendChild(el("article", { class: "hm-rec", "data-record": String(idx) }, [
        el("div", { class: "hm-rec-head" }, [el("label", null, ["真人", inp("reviewer", "text")]), el("label", null, ["身份", sel]), el("label", null, ["轮次", inp("round", "text")]), del]),
        el("div", { class: "hm-rec-grid" }, SUBS.concat(SUBJ).map(function (k) { return el("label", null, [k, inp(k)]); }))
      ]));
    });
    if (!T.records.length) list.appendChild(el("p", { class: "card-sub" }, "还没有真人校准记录：D11A 与主观维保持 Bot 封顶 4.0。"));
    V.records.appendChild(list);
  }
  function renderAll() {
    if (!V) return;
    var res = LS.get("result");
    var p = LS.get("payload") || {};
    QUESTIONS.forEach(function (q) {
      var e = V.qs[q.id];
      if (doc.activeElement !== e.ta) e.ta.value = T.answers[q.id] || "";
      UI.setBadge(e.st, T.answers[q.id] ? "pass" : "untested", T.answers[q.id] ? "真人已答" : "待真人作答");
    });
    PXI.forEach(function (c) { V.pxi[c.id].setValue(T.pxi[c.id] === undefined ? null : T.pxi[c.id]); });
    var info = distinctInfo();
    var unlocked = !!(res && res.calibrated);
    V.distinct.textContent = String(info.distinct);
    V.distinct.setAttribute("data-count", String(info.distinct));
    V.unlocked.setAttribute("data-unlocked", String(unlocked));
    V.unlocked.setAttribute("data-status", unlocked ? "pass" : "untested");
    V.unlocked.textContent = "";
    V.unlocked.appendChild(UI.icon(unlocked ? "unlock" : "lock", "ic-sm"));
    V.unlocked.appendChild(doc.createTextNode(unlocked ? "已解锁：主观维可到 5" : "未解锁：Bot 封顶 4.0"));
    var d = res && res.dims && res.dims.D11A ? res.dims.D11A.effective_score : null;
    V.d11a.textContent = d === null || d === undefined ? "未测" : fmt(d);
    V.reason.textContent = res && res.calibration ? "引擎判定：" + res.calibration.reason : "";
    V.dedupe.textContent = T.records.length ? "第 " + (info.round || "—") + " 轮共 " + info.raw + " 条记录 → 规范化（去空白、统一大小写与全半角）后独立 " + info.distinct + " 人" +
      (info.owners ? "（含负责人 " + info.owners + " 位，负责人记录优先）" : "") + "。" : "";
    if (doc.activeElement === null || !V.records.contains(doc.activeElement)) renderRecords(res);
    V.diverge.textContent = "";
    var divs = (res && res.d11a && res.d11a.calibration_divergences) || [];
    var subj = adoption(p).filter(function (a) { return a.adopt; });
    var rows = divs.map(function (x) { return { item: x.subanchor, bot: fmt(x.bot_score), human: fmt(x.human_score), delta: fmt(x.delta), note: "已采用真人值" }; })
      .concat(subj.map(function (a) { return { item: a.dim, bot: fmt(a.bot), human: fmt(a.human), delta: fmt(a.human - a.bot), note: "已写回算分台" }; }));
    if (!rows.length) V.diverge.appendChild(el("p", { class: "card-sub" }, unlocked ? "无分差 > 1 的项。" : "未解锁，暂无差异记录。"));
    else V.diverge.appendChild(UI.table({ testId: "human-divergence-table", columns: [{ key: "item", label: "项" }, { key: "bot", label: "Bot", align: "right" },
      { key: "human", label: "真人", align: "right" }, { key: "delta", label: "差", align: "right" }, { key: "note", label: "处理" }], rows: rows }));
    renderReport();
  }

  /* ---------- 预设 ---------- */
  function rec(name, type, scores, subj) {
    var r = { reviewer: name, type: type, round: "r2" };
    SUBS.forEach(function (a, i) { r[a] = scores[i]; });
    SUBJ.forEach(function (d, i) { r[d] = subj[i]; });
    return r;
  }
  function preset(label, records) {
    return {
      label: label,
      apply: function () {
        T = defaults();
        T.answers = sampleAnswers();
        T.records = records();
        save();
        LS.set({ payload: LS.defaultPayload ? LS.defaultPayload() : clone(LS.get("payload")) });
        writePayload();
      }
    };
  }
  var PRESETS = {
    "four-questions-only": preset("只有四问（未校准）", function () { return []; }),
    "owner-unlock": preset("负责人 1 条解锁", function () { return [rec("owner-lead", "owner", [5, 5, 5, 5, 4.5, 5], [4.5, 4.5, 4.5])]; }),
    "three-humans-unlock": preset("3 位不同真人解锁", function () {
      return [rec("tester-01", "human", [4.5, 5, 4.5, 5, 4.5, 4.5], [4.5, 4, 4]), rec("tester-02", "human", [5, 4.5, 4.5, 4.5, 4, 5], [4.5, 4.5, 4]),
        rec("tester-03", "human", [4.5, 4.5, 5, 5, 4.5, 4.5], [5, 4, 4.5])];
    }),
    "dup-reviewer": preset("同一人重复提交", function () {
      return [rec("Tester-A", "human", [5, 5, 5, 5, 5, 5], [5, 5, 5]), rec("  tester-a ", "human", [5, 5, 5, 5, 5, 5], [5, 5, 5]), rec("ＴＥＳＴＥＲ-Ａ", "human", [5, 5, 5, 5, 5, 5], [5, 5, 5])];
    })
  };

  global.PlaytestTabs.register("human", {
    presets: PRESETS,
    mount: function (ctx) {
      injectStyle();
      restore();
      V = {};
      buildControls(ctx.controls);
      buildStage(ctx.stage);
      renderAll();
    },
    unmount: function () { V = null; },
    onState: function (state, changed) {
      if (!V) return;
      if (changed.indexOf("payload") >= 0 || changed.indexOf("result") >= 0) renderAll();
    }
  });
  global.PlaytestHumanTab = { norm: norm, distinctInfo: function () { return distinctInfo(); } };
})(typeof window !== "undefined" ? window : globalThis);
