/* tab_findings.js — 页签 ⑤ 发现台账 × What-If 提分沙盘 × 到门槛最短路径。
 * 提分、优先分与到门槛路径只调 PlaytestFlow.whatif / priority / pathToGate（内部再调 PlaytestCore.evaluate），本文件不另写算分。
 * 零依赖 / file:// 可用：普通 <script src> 加载，通过 PlaytestTabs.register('findings', …) 挂载。
 */
(function (global) {
  "use strict";

  if (!global.PlaytestTabs || !global.LabUI || !global.LabState) return;
  var UI = global.LabUI;
  var LS = global.LabState;
  var doc = global.document;
  var R = global.PLAYTEST_RULES || {};

  var TYPE_LABEL = { P0: "P0 设计问题", P1: "P1 摩擦", P2: "P2 打磨", B: "B 技术故障", L: "L 亮点" };
  var STATUS_LABEL = { active: "active 活跃", suspected: "suspected 疑似", "not-reproduced": "not-reproduced 搁置", closed: "closed 已关闭" };
  var ROUTE_LABEL = { design: "design 设计变更", balance: "balance 平衡调整", bug: "bug 故障", polish: "polish 打磨" };
  var TRI = { confirmed: "pass", assumed: "warning", unknown: "untested" };
  var DIM_LABEL = { D1: "上手与前 30 秒", D2: "操控响应", D3: "反馈与打击感", D4: "预警可读", D5: "挑战与张力", D6: "决策深度", D7: "内容多样",
    D8: "构筑多样", D9: "节奏与时长", D10: "长期动机", D11A: "美术品质", D11B: "声音与主题文本", D12: "稳定与技术" };
  var LINKS = { hit: "https://chaojijunquan.github.io/game-hit-feel-guide/", ui: "https://chaojijunquan.github.io/game-ui-guide/" };
  var SIGNAL_CARD = {
    swallow: { type: "P1", dims: ["D2"], route: "bug", title: "按键被吞：按下事件进了输入队列却没有反馈" },
    unfair: { type: "P1", dims: ["D4"], route: "balance", title: "预警过短：提前量小于反应 + 规避耗时" },
    errors: { type: "B", dims: ["D12"], route: "bug", title: "正常负载报错", blocking: true },
    settlement: { type: "P1", dims: ["D1"], route: "bug", title: "结算页被跳过" },
    spike: { type: "P1", dims: ["D12"], route: "bug", title: "帧时间尖峰导致输入积压" }
  };

  /* ---------- 样例台账（原创样例游戏「萤火回廊」的一轮评测） ---------- */
  var LEDGER = [
    { id: "F001", type: "P1", status: "active", replay: "2/2", location: "medium-a-01 · 1.0s", fact: "吞键 3 次，收到输入 18 个",
      evidence: "medium-a-01 @1.0s · f001-medium-a-01.png", dims: ["D2"], tri: "confirmed", route: "bug" },
    { id: "F002", type: "P1", status: "suspected", replay: "1/2", location: "实机截图 shots/live-a1.png", fact: "实机 A1 比概念掉 1.0：明暗只剩 2 阶",
      evidence: "concept/a1.png ↔ shots/live-a1.png", dims: ["D11A"], tri: "assumed", route: "polish" },
    { id: "F003", type: "P0", status: "active", replay: "2/2", location: "核心循环 · 第 20–40 秒", fact: "收集萤火要贴近落焰，躲避又要远离：两条核心目标互相打架",
      evidence: "newbie-a-02 @24.8s · f003-newbie-a-02.png；runs.jsonl#deaths", dims: ["D5", "D6"], tri: "assumed", route: "design", blocking: true },
    { id: "F004", type: "B", status: "active", replay: "2/2", location: "medium-a-03 · 18.4s", fact: "同屏实体 ≥ 6 时持续抛 TypeError",
      evidence: "medium-a-03 @18.4s · f004-medium-a-03.png；控制台日志摘录", dims: ["D12"], tri: "confirmed", route: "bug", blocking: true },
    { id: "F005", type: "P2", status: "not-reproduced", replay: "0/2", location: "serious-a-01 · 41.0s", fact: "后半段节奏偏快（仅一局观察到）",
      evidence: "serious-a-01 @41.0s · f005-serious-a-01.png", dims: ["D9"], tri: "unknown", route: "balance" },
    { id: "F006", type: "L", status: "active", replay: "2/2", location: "全程", fact: "提灯光照把萤火与危险物分层得很清楚，新手一眼能读懂",
      evidence: "shots/live-overview.png；newbie-a-01 口述", dims: ["D11A", "D4"], tri: "confirmed", route: "polish" },
    { id: "F007", type: "P1", status: "closed", replay: "2/2", location: "build-r2 复验", fact: "结算页被跳过：新构建复验通过后关闭",
      evidence: "build-r2 · medium-b-01 @33.0s · f007-medium-b-01.png", dims: ["D1"], tri: "confirmed", route: "bug" }
  ];
  var ITEMS_DEFAULT = [
    { id: "I001", title: "补齐主角 3 阶明暗与轮廓", target: "D11A：A1 色板统一、A3 清晰可读", effort: "S", confidence: "高", setPatch: { D11A: 4.0 }, finding: "F002" },
    { id: "I002", title: "首 30 秒引导与新手存活", target: "D1 首个成果 P50 ≤ 15s；D5 / D6 目标互斥拆解", effort: "M", confidence: "高", setPatch: { D1: 4.5, D5: 4.5, D6: 4.5 }, finding: "F003" },
    { id: "I003", title: "拉长败局时长", target: "D9 败局时长 P25 ≥ 35s", effort: "L", confidence: "低", setPatch: { D9: 4.0 }, finding: "F005" },
    { id: "I004", title: "命中闪白 + 顿帧", target: "D3 打击感七通道", effort: "M", confidence: "中", setPatch: { D3: 5.0 } },
    { id: "I005", title: "修复吞键", target: "D2 输入→首帧反馈 P95 ≤ 1 帧且吞键 0", effort: "S", confidence: "高", setPatch: { D2: 5.0 }, finding: "F001" },
    { id: "I006", title: "界面去表单化", target: "D11A：A5 界面设计", effort: "M", confidence: "中", setPatch: { A5: 4.5 } }
  ];
  var F4_ITEMS = [
    { id: "I001", title: "D11A 美术提到 4.0", target: "D11A 美术品质 → 4.0", effort: "S", confidence: "高", setPatch: { D11A: 4.0 }, finding: "F002" },
    { id: "I002", title: "D1 / D5 / D6 提到 4.5", target: "D1 首个成果、D5 挑战、D6 决策深度", effort: "M", confidence: "高", setPatch: { D1: 4.5, D5: 4.5, D6: 4.5 }, finding: "F003" },
    { id: "I003", title: "D9 节奏提到 4.0", target: "D9 败局时长 P25", effort: "L", confidence: "低", setPatch: { D9: 4.0 }, finding: "F005" }
  ];
  function flowPayload(d11a, rest) {
    var dims = { D11A: { score: d11a, evidence: "E3" } };
    ["D3", "D1", "D5", "D6", "D7", "D8", "D9", "D10", "D4", "D11B"].forEach(function (k) { dims[k] = { score: rest, evidence: "E3" }; });
    dims.D3 = { score: 4.0, evidence: "E3" };
    dims.D12 = { score: 4.5, evidence: "E3" };
    dims.D2 = { score: 4.5, evidence: "E3" };
    return { calibrated: false, strict_evidence: true, platform: "internal", dims: dims };
  }

  function clone(v) { return JSON.parse(JSON.stringify(v)); }
  function el(tag, attrs, kids) { return UI.el(tag, attrs, kids); }
  function fmt(v, d) { return UI.fmt(v, d === undefined ? 2 : d); }
  function signed(v, d) { if (v === null || v === undefined || !isFinite(v)) return "—"; return (v >= 0 ? "+" : "") + Number(v).toFixed(d === undefined ? 2 : d); }
  var TYPE_TONE = { P0: "fail", B: "fail", P1: "warn", P2: "line", L: "pass" };
  /* 分类标签：中性描边，不带五态判定图标；五态徽章只用于判定结论 */
  function tag(kind, tone, text) { return el("span", { class: "fd-tag", "data-kind": kind, "data-tone": tone }, text); }
  function badge(status, text) { var b = UI.statusBadge(status); b.lastChild.textContent = text; return b; }
  function platLabel(k) { var p = UI.platforms.filter(function (x) { return x.key === k; })[0]; return p ? p.label : k; }

  function globalPlatform() { return LS.get("platform") || "poki"; }
  function defaults() { return { items: clone(ITEMS_DEFAULT), target: globalPlatform(), customTarget: false, selected: null, preset: null }; }
  var T = defaults();
  var V = null;

  function save() { LS.set("tabs.findings", { items: T.items, target: T.target, customTarget: !!T.customTarget, selected: T.selected, preset: T.preset }); }
  function restore() {
    var s = LS.get("tabs.findings");
    if (s && typeof s === "object") {
      if (Array.isArray(s.items) && s.items.length) T.items = clone(s.items);
      T.customTarget = !!s.customTarget;
      T.target = (T.customTarget && s.target) ? s.target : globalPlatform();
      T.selected = s.selected || null;
      T.preset = s.preset || null;
    } else {
      T.customTarget = false;
      T.target = globalPlatform();
    }
  }
  function ledger() {
    var out = LEDGER.slice();
    var arena = LS.get("tabs.arena");
    (arena && Array.isArray(arena.findings) ? arena.findings : []).forEach(function (f, i) {
      var tpl = SIGNAL_CARD[f.signal];
      if (!tpl) return;
      out.push({ id: "S" + String(i + 1).padStart(3, "0"), type: f.type || tpl.type, status: f.confidence === "not-reproduced" ? "not-reproduced" : (f.confidence === "suspected" ? "suspected" : "active"),
        replay: f.replay, location: "页签 ① 沙盘 · " + f.id, fact: tpl.title, evidence: "沙盘发现 " + f.id + "（重放 " + f.replay + "）",
        dims: tpl.dims, tri: f.confidence === "confirmed" ? "confirmed" : (f.confidence === "suspected" ? "assumed" : "unknown"), route: tpl.route, blocking: !!tpl.blocking, synced: true });
    });
    return out;
  }
  function confFromReplay(r) {
    var m = /^(\d+)\/(\d+)$/.exec(String(r || ""));
    if (!m) return "unknown";
    var k = Number(m[1]);
    return k >= 2 ? "confirmed" : (k === 1 ? "suspected" : "not-reproduced");
  }

  /* ---------- 计算：What-If / 优先分 / 到门槛路径 ---------- */
  function basePayload() {
    var p = clone(LS.get("payload") || {});
    p.platform = T.target;
    return p;
  }
  function analyse() {
    var F = global.PlaytestFlow, C = global.PlaytestCore;
    if (!F || !C) return null;
    var p = basePayload();
    var base = C.evaluate(p, R);
    var gate = base.gates[T.target];
    var reasons = gate ? gate.blocking_reasons.join("；") : "";
    var rows = T.items.map(function (it) {
      var wf = F.whatif(p, it.setPatch, R);
      var pr = F.priority(wf.delta, it.confidence, it.effort, R);
      var dims = Object.keys(it.setPatch).map(function (k) { return /^A\d$/.test(k) ? "D11A" : k; });
      var blocking = wf.gateUnblocked || dims.some(function (d) { return reasons.indexOf(d) >= 0; });
      return { item: it, wf: wf, pr: pr, blocking: blocking };
    });
    rows.sort(function (a, b) {
      if (a.blocking !== b.blocking) return a.blocking ? -1 : 1;
      var sa = a.pr.score === null ? -1 : a.pr.score, sb = b.pr.score === null ? -1 : b.pr.score;
      if (sa !== sb) return sb - sa;
      return a.item.id < b.item.id ? -1 : 1;
    });
    var path = F.pathToGate(T.items, p, T.target, R);
    var steps = [];
    var acc = {};
    var prev = base.weighted.total;
    var seq = path.reached && path.combo.length ? path.combo : rows.map(function (r) { return r.item.id; });
    seq.forEach(function (id) {
      var it = T.items.filter(function (x) { return x.id === id; })[0];
      if (!it) return;
      Object.keys(it.setPatch).forEach(function (k) { acc[k] = it.setPatch[k]; });
      var wf = F.whatif(p, acc, R);
      var capped = wf.afterWeighted !== null && prev !== null && wf.afterWeighted - prev <= 1e-9;
      steps.push({ label: it.id, delta: wf.afterWeighted !== null && prev !== null ? wf.afterWeighted - prev : 0, capped: capped });
      prev = wf.afterWeighted;
    });
    return { base: base, gate: gate, rows: rows, path: path, steps: steps, allItems: !(path.reached && path.combo.length), threshold: (R.platforms[T.target] || {}).weighted_min };
  }

  /* ---------- 样式 ---------- */
  function injectStyle() {
    if (doc.getElementById("tab-findings-style")) return;
    var css = [
      ".fd-cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:10px}",
      ".fd-card{border:2px solid var(--line);border-radius:10px;padding:10px 12px;background:var(--panel2);font-size:13px;min-width:0}",
      ".fd-card[data-type=L]{border-color:var(--pass)}.fd-card[data-status=closed],.fd-card[data-status=not-reproduced]{opacity:.78}",
      ".fd-card header{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin-bottom:6px}.fd-card header b{font-family:var(--font-mono)}",
      ".fd-card dl{display:grid;grid-template-columns:auto 1fr;gap:2px 8px;margin:6px 0 0}.fd-card dt{color:var(--muted)}.fd-card dd{margin:0;word-break:break-word}",
      ".fd-tag{display:inline-flex;align-items:center;gap:4px;font:700 12px/1.2 var(--font-sans);padding:3px 8px;border-radius:6px;border:2px solid var(--line);color:var(--text);background:transparent;white-space:nowrap}",
      ".fd-tag[data-tone=fail]{border-color:var(--fail)}.fd-tag[data-tone=warn]{border-color:var(--warn)}.fd-tag[data-tone=pass]{border-color:var(--pass)}.fd-tag[data-tone=text]{border-color:var(--muted)}.fd-tag[data-tone=dash]{border-style:dashed;border-color:var(--muted);color:var(--muted)}",
      ".fd-item{border:2px solid var(--line);border-radius:10px;padding:10px 12px;margin-bottom:8px;background:var(--panel2);font-size:13px;cursor:pointer}",
      ".fd-item[aria-pressed=true]{border-color:var(--text)}.fd-item header{display:flex;flex-wrap:wrap;gap:6px;align-items:center}",
      ".fd-item .fd-flow{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:4px 12px;margin-top:6px;color:var(--muted)}.fd-item .fd-flow b{color:var(--text);font-family:var(--font-sans);font-variant-numeric:tabular-nums}",
      ".fd-cap{margin-top:6px;padding:6px 8px;border-radius:6px;background:var(--warn);color:var(--warn-ink);font-weight:700;font-size:12px}",
      ".fd-chips{display:flex;flex-wrap:wrap;gap:8px}.fd-chip{display:inline-flex;gap:6px;align-items:center;border:2px solid var(--line);border-radius:999px;padding:4px 12px;font-size:13px;font-weight:700;color:var(--text);text-decoration:none;background:var(--panel2)}",
      ".fd-chip[data-active=true]{border-color:var(--warn)}.fd-pre{margin:0;max-height:320px;overflow:auto;white-space:pre-wrap;font:13px/1.6 var(--font-sans);background:var(--panel2);border:2px solid var(--line);border-radius:6px;padding:10px}",
      ".fd-rule li{margin:4px 0}.fd-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:16px}"
    ].join("\n");
    doc.head.appendChild(el("style", { id: "tab-findings-style" }, css));
  }

  /* ---------- DOM ---------- */
  function buildControls(host) {
    V.target = el("select", { id: "fd-target", "data-test": "path-target" });
    UI.platforms.forEach(function (p) { V.target.appendChild(el("option", { value: p.key }, p.label)); });
    V.target.addEventListener("change", function () { T.target = V.target.value; T.customTarget = true; save(); renderAll(); });
    host.appendChild(UI.card({ title: "What-If 目标", subtitle: "改进项与到门槛路径都按这里的目标平台重算。",
      body: [el("div", { class: "ctl" }, [el("label", { for: "fd-target" }, "目标平台"), V.target])] }));
    host.appendChild(UI.card({ title: "发现关闭规则", testId: "findings-close-rule", body: el("ul", { class: "fd-rule card-sub", style: "padding-left:16px;margin:0" }, [
      el("li", null, "开发说「改好了」、构建通过、单测通过：只是复验输入，不关闭发现。"),
      el("li", null, "关闭必须在新构建上复验，并记下构建号、局号与截图。"),
      el("li", null, "首访类问题（上手、看懂规则、第一印象）必须开新的盲玩会话复验，老玩家复验不算。"),
      el("li", null, "重放 2/2 → confirmed；1/2 → suspected；0/2 → not-reproduced 搁置，不进分数。")
    ]) }));
  }
  function buildStage(host) {
    host.appendChild(el("div", { class: "tabpanel-head" }, [el("h2", null, "⑤ 发现台账 × What-If 提分沙盘"),
      el("p", null, "发现按重放置信分级；改进项逐条重算维度与加权变化，被封顶压住时如实显示 +0；求到门槛的最少改进组合。")]));
    V.cards = el("div", { class: "fd-cards", "data-test": "findings-ledger" });
    host.appendChild(UI.card({ title: "发现台账", subtitle: "证据三态：confirmed 有录屏 / 日志实证，assumed 推断待验，unknown 未知；L 亮点改动时要保护。", body: V.cards }));
    V.chips = el("div", { class: "fd-chips", "data-test": "findings-bridges" });
    host.appendChild(UI.card({ title: "跨仓桥接", subtitle: "扣分维度一键转深评：打击感、UI 与设计评审。", body: V.chips }));
    V.items = el("div", { "data-test": "whatif-items" });
    host.appendChild(UI.card({ title: "改进清单（What-If 实时重算）", subtitle: "目标子指标 → 维度变化 → 加权变化；卡门槛的项置顶，其余按优先分 = 提分 × 置信 ÷ 工作量 排序。", body: V.items }));
    V.wf = el("div", { "data-test": "path-waterfall" });
    V.pathInfo = el("div", { class: "card-sub", "data-test": "path-info" }, "");
    host.appendChild(UI.card({ title: "到门槛最短路径", subtitle: "≤ 12 条改进项时穷举全部子集，取工作量最小且能过闸的组合。", body: [V.pathInfo, V.wf] }));
    V.task = el("pre", { class: "fd-pre", "data-test": "task-card" }, "点任一改进项预览 tasks/Ixx.md 任务卡。");
    host.appendChild(el("div", { class: "fd-grid" }, [UI.card({ title: "任务卡预览（tasks/Ixx.md）", body: V.task })]));
    host.appendChild(UI.card({ body: UI.copyBox({ label: "等价 CLI 命令", testId: "findings-cli",
      text: "python -B tools/playtest_eval_cli.py whatif metrics.json primary.json whatif.json --config configs/art-first.yaml --anchors configs/anchors-default.yaml --improvements improvements.json" }) }));
  }

  /* ---------- 渲染 ---------- */
  function renderLedger() {
    V.cards.textContent = "";
    var protectIds = [];
    ledger().forEach(function (f) {
      var conf = confFromReplay(f.replay);
      if (f.type === "L") protectIds.push(f.id);
      var head = [el("b", null, f.id), tag("type", TYPE_TONE[f.type] || "line", TYPE_LABEL[f.type] || f.type),
        tag("status", f.status === "closed" ? "pass" : (f.status === "suspected" ? "warn" : (f.status === "active" ? "text" : "dash")), STATUS_LABEL[f.status] || f.status),
        tag("confidence", conf === "confirmed" ? "pass" : (conf === "suspected" ? "warn" : "dash"), "重放 " + f.replay + " · " + conf)];
      if (f.blocking) head.push(tag("blocking", "fail", "blocking 阻断"));
      if (f.type === "L") head.push(el("span", { class: "fd-tag fd-protect", "data-tone": "pass", "data-test": "finding-protect" }, [UI.icon("lock", "ic-sm"), "要保护"]));
      V.cards.appendChild(el("article", { class: "fd-card", "data-test": "finding-card", "data-type": f.type, "data-status": f.status, "data-confidence": conf, "data-tri": f.tri }, [
        el("header", null, head),
        el("div", null, f.fact),
        el("dl", null, [el("dt", null, "位置"), el("dd", null, f.location), el("dt", null, "证据"), el("dd", null, f.evidence),
          el("dt", null, "影响维度"), el("dd", null, f.dims.map(function (d) { return d + " " + (DIM_LABEL[d] || ""); }).join("、")),
          el("dt", null, "证据三态"), el("dd", null, tag("tri", f.tri === "confirmed" ? "pass" : (f.tri === "assumed" ? "warn" : "dash"), f.tri)),
          el("dt", null, "路由"), el("dd", null, ROUTE_LABEL[f.route] || f.route)].concat(f.synced ? [el("dt", null, "来源"), el("dd", null, "页签 ① 沙盘同步")] : []))
      ]));
    });
    V.protect = protectIds;
  }
  function renderBridges(A) {
    V.chips.textContent = "";
    var dims = A ? A.base.dims : {};
    var spec = R.platforms[T.target] || {};
    function eff(d) { return dims[d] ? dims[d].effective_score : null; }
    function target(d) { return Math.max(spec.all_dims_min || 0, (spec.dimension_targets || {})[d] || 0); }
    var d3 = eff("D3"), d11a = eff("D11A");
    var a5 = dims.D11A && dims.D11A.subanchors && dims.D11A.subanchors.A5 ? dims.D11A.subanchors.A5.effective_score : null;
    var d3Low = d3 === null || d3 < 5 - 1e-9;
    var uiLow = (d11a === null || d11a < 5 - 1e-9) || (a5 !== null && a5 < 5 - 1e-9);
    V.chips.appendChild(el("a", { class: "fd-chip", href: LINKS.hit, target: "_blank", rel: "noopener", "data-test": "bridge-hit", "data-active": String(d3Low && (d3 === null || d3 < target("D3"))) },
      [UI.icon("link", "ic-sm"), "打击感深评 · D3 " + (d3 === null ? "未测" : fmt(d3)) + (d3Low ? " 扣分" : " 满分")]));
    V.chips.appendChild(el("a", { class: "fd-chip", href: LINKS.ui, target: "_blank", rel: "noopener", "data-test": "bridge-ui", "data-active": String(uiLow && (d11a === null || d11a < target("D11A"))) },
      [UI.icon("link", "ic-sm"), "UI 深评 · D11A " + (d11a === null ? "未测" : fmt(d11a)) + (a5 !== null ? " / A5 " + fmt(a5) : "") + (uiLow ? " 扣分" : "")]));
    var p0 = ledger().filter(function (f) { return f.type === "P0" && f.status !== "closed"; });
    var tri = p0.length ? p0.map(function (f) { return f.id + " " + f.tri; }).join("、") : "无";
    V.chips.appendChild(el("span", { class: "fd-chip", "data-test": "bridge-design", "data-active": String(p0.length > 0) },
      [UI.icon("flag", "ic-sm"), "设计评审 · P0 结构性矛盾 " + p0.length + " 条（证据三态 confirmed / assumed / unknown：" + tri + "）"]));
  }
  function renderItems(A) {
    V.items.textContent = "";
    if (!A) { V.items.appendChild(el("p", { class: "card-sub" }, "评分内核未加载。")); return; }
    A.rows.forEach(function (row) {
      var it = row.item, wf = row.wf;
      var dimTxt = Object.keys(wf.dimDeltas).map(function (d) { var x = wf.dimDeltas[d]; return d + " " + fmt(x.before) + "→" + fmt(x.after); }).join("；") || "无维度变化";
      var kids = [
        el("header", null, [el("b", null, it.id), el("span", null, it.title), row.blocking ? badge("fail", "卡门槛 · 置顶") : null,
          badge(wf.delta > 1e-9 ? "pass" : "warning", "加权 " + signed(wf.delta, 3))]),
        el("div", { class: "fd-flow" }, [
          el("span", null, ["目标子指标 ", el("b", null, it.target)]),
          el("span", null, ["维度变化 ", el("b", null, dimTxt)]),
          el("span", null, ["加权变化 ", el("b", null, fmt(wf.beforeWeightedDisplay) + " → " + fmt(wf.afterWeightedDisplay))]),
          el("span", null, ["置信 / 工作量 ", el("b", null, it.confidence + " / " + it.effort)]),
          el("span", null, ["优先分 ", el("b", { "data-test": "whatif-priority" }, row.pr.score === null ? "工作量未知" : fmt(row.pr.score, 4))]),
          el("span", null, ["判闸 ", el("b", null, (wf.beforeGateStatus || "—") + " → " + (wf.afterGateStatus || "—"))])
        ])
      ];
      if (wf.capNotes.length) kids.push(el("div", { class: "fd-cap", "data-test": "whatif-capped-note", role: "note" }, ["封顶，实际 +0：", wf.capNotes.join("；")]));
      var card = el("div", { class: "fd-item", "data-test": "whatif-item", "data-id": it.id, "data-blocking": String(row.blocking), role: "button", tabindex: "0",
        "aria-pressed": String(T.selected === it.id) }, kids);
      function pick() { T.selected = it.id; save(); renderItems(A); renderTask(A); }
      card.addEventListener("click", pick);
      card.addEventListener("keydown", function (e) { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } });
      V.items.appendChild(card);
    });
  }
  function renderPath(A) {
    V.pathInfo.textContent = "";
    if (!A) return;
    var p = A.path;
    var reached = !!p.reached;
    V.pathInfo.appendChild(el("div", { style: "display:flex;flex-wrap:wrap;gap:8px;align-items:center" }, [
      el("span", null, platLabel(T.target) + " 门槛 " + fmt(A.threshold)),
      el("span", { class: "badge", "data-status": reached ? "pass" : "fail", "data-test": "path-reached", "data-reached": String(reached) }, "reached = " + String(reached)),
      el("span", null, ["组合 ", el("b", { class: reached && p.combo.length ? "num" : null, "data-test": "path-combo" }, !reached ? "无组合能过闸" : (p.combo.length ? p.combo.join(" + ") : "无需改进"))]),
      el("span", null, ["预计加权 ", el("b", { class: "num", "data-test": "path-expected" }, fmt(p.expectedWeightedDisplay))]),
      el("span", null, "判闸 " + p.gateStatus)
    ]));
    if (!reached && p.blockingReasons.length) V.pathInfo.appendChild(el("div", null, "仍阻断：" + p.blockingReasons.slice(0, 3).join("；")));
    if (A.allItems) V.pathInfo.appendChild(el("div", null, "瀑布按优先顺序叠加全部改进项：每段是一条改进的加权增量，黄色斜线段为被封顶压住的 +0。"));
    var data = { start: A.base.weighted.total === null ? 0 : A.base.weighted.total, startLabel: "当前", steps: A.steps, endLabel: "预计", threshold: A.threshold, thresholdLabel: platLabel(T.target) + " 门槛" };
    if (global.LabCharts) {
      if (V.wfChart) V.wfChart.update(data); else V.wfChart = global.LabCharts.waterfall(V.wf, data, { label: "到门槛瀑布图", height: 240 });
    }
  }
  function renderTask(A) {
    if (!A || !T.selected) { V.task.textContent = "点任一改进项预览 tasks/Ixx.md 任务卡。"; return; }
    var row = A.rows.filter(function (r) { return r.item.id === T.selected; })[0];
    if (!row) { V.task.textContent = "该改进项已不在清单中。"; return; }
    var it = row.item, wf = row.wf;
    var dimLines = Object.keys(wf.dimDeltas).map(function (d) { var x = wf.dimDeltas[d]; return "- " + d + " " + (DIM_LABEL[d] || "") + "：" + fmt(x.before) + " → " + fmt(x.after) + "（" + signed(x.delta) + "）"; });
    var protects = ledger().filter(function (f) { return f.type === "L"; }).map(function (f) { return "- " + f.id + " L：" + f.fact + "（要保护）"; });
    var touched = Object.keys(it.setPatch).join(" / ");
    var lines = [
      "# " + it.id + " · " + it.title,
      "",
      "## 目标",
      "- 子指标：" + it.target,
      "- 关联发现：" + (it.finding || "无"),
      "- 加权：" + fmt(wf.beforeWeightedDisplay) + " → " + fmt(wf.afterWeightedDisplay) + "（" + signed(wf.delta, 3) + "）",
      "- 判闸（" + platLabel(T.target) + "）：" + (wf.beforeGateStatus || "—") + " → " + (wf.afterGateStatus || "—")
    ].concat(dimLines.length ? dimLines : ["- 维度变化：无"]).concat(wf.capNotes.length ? ["- 注意：封顶，实际 +0（" + wf.capNotes.join("；") + "）"] : []).concat([
      "",
      "## 不做",
      "- 只动 " + touched + "，不顺手改其他维度与美术资源",
      "- 不为了过闸改动规则阈值或证据档",
      "",
      "## 要保护（L 亮点）"
    ]).concat(protects.length ? protects : ["- 无"]).concat([
      "",
      "## 验收（Given / When / Then）",
      "- Given 新构建与固定种子 " + LS.get("seed"),
      "- When 6 画像按 L1 序贯停跑批，并逐项复核 " + touched,
      "- Then " + it.target + " 达标，且不新增 P0 / P1、L 亮点不退化",
      "",
      "## 复验档位",
      "- " + (it.effort === "L" ? "L2（≥10 局）" : "L1（6–10 局序贯停）") + "；首访类问题另开新盲玩会话",
      "- 置信 " + it.confidence + " · 工作量 " + it.effort + " · 优先分 " + (row.pr.score === null ? "工作量未知" : fmt(row.pr.score, 4))
    ]);
    V.task.textContent = lines.join("\n");
  }
  function renderAll() {
    if (!V) return;
    V.target.value = T.target;
    var A = analyse();
    renderLedger();
    renderBridges(A);
    renderItems(A);
    renderPath(A);
    renderTask(A);
  }

  /* ---------- 预设 ---------- */
  var PRESETS = {
    "path-to-internal": { label: "到内部交付门槛（3.79 → ≥4.0）", apply: function () {
      T = { items: clone(F4_ITEMS), target: "internal", customTarget: false, selected: "I002", preset: "path-to-internal" };
      save();
      LS.set({ payload: Object.assign(flowPayload(3.8, 3.5), { scoring_version: R.scoring_version }), platform: "internal" });
      renderAll();
    } },
    "bot-capped-gain": { label: "Bot 封顶下的 +0 提分", apply: function () {
      var items = clone(ITEMS_DEFAULT).filter(function (it) { return ["I004", "I001", "I005"].indexOf(it.id) >= 0; });
      T = { items: items, target: "internal", customTarget: false, selected: "I004", preset: "bot-capped-gain" };
      save();
      LS.set({ payload: Object.assign(flowPayload(3.8, 4.0), { scoring_version: R.scoring_version }), platform: "internal" });
      renderAll();
    } }
  };

  global.PlaytestTabs.register("findings", {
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
      if (V && V.wfChart) V.wfChart.destroy();
      V = null;
    },
    onState: function (state, changed) {
      if (!V) return;
      if (changed.indexOf("platform") >= 0 && !T.customTarget) {
        T.target = state.platform || "poki";
        save();
        renderAll();
        return;
      }
      if (changed.indexOf("payload") >= 0 || changed.indexOf("result") >= 0) renderAll();
    }
  });
  global.PlaytestFindingsTab = { ledger: ledger, analyse: function () { return analyse(); } };
})(typeof window !== "undefined" ? window : globalThis);
