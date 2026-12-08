/* tab_score.js — 页签 ④ 方案 A 加权算分 × 七档平台判闸。
 * 只编辑 LabState.payload，全部数值都由 PlaytestCore.evaluate 算出；本文件不另写任何加权或判闸公式。
 * 零依赖 / file:// 可用：普通 <script src> 加载，通过 PlaytestTabs.register('score', …) 挂载。
 */
(function (global) {
  "use strict";

  if (!global.PlaytestTabs || !global.LabUI || !global.LabState) return;
  var R = global.PLAYTEST_RULES || {};
  var UI = global.LabUI;
  var LS = global.LabState;
  var doc = global.document;

  var DIM_LABEL = {
    D1: "上手与前 30 秒", D2: "操控响应", D3: "反馈与打击感", D4: "预警可读", D5: "挑战与张力", D6: "决策深度",
    D7: "内容多样", D8: "构筑多样", D9: "节奏与时长", D10: "长期动机", D11A: "美术品质", D11B: "声音与主题文本",
    D12: "稳定与技术"
  };
  var GROUP_META = {
    art: { label: "美术组", token: "art" }, gameplay: { label: "玩法组", token: "play" }, uxtech: { label: "体验技术组", token: "tech" }
  };
  var GROUP_ORDER = ["art", "gameplay", "uxtech"];
  var GENRES = [
    { value: "action", label: "动作" }, { value: "platformer", label: "平台" },
    { value: "shooter", label: "射击" }, { value: "card-rpg", label: "卡牌 RPG" },
    { value: "tower-defense", label: "塔防" }, { value: "management", label: "经营" },
    { value: "survival-crafting", label: "生存" }, { value: "puzzle", label: "解谜" },
    { value: "narrative", label: "叙事" }, { value: "pvp-party", label: "竞技派对" }
  ];
  var EVIDENCE = ["E3", "E2", "E1", "E0"];
  var SUBS = ["A1", "A2", "A3", "A4", "A5", "A6"];
  var UNIVERSAL_CORE = ["D1", "D2", "D11A", "D12"];
  var PLATFORMS = UI.platforms;
  var GENERAL_VETO = ["error_or_crash", "lookalike_majority", "ai_watermark_or_garbled_text", "chinese_only_ui",
    "d11a_below_floor_or_core_untested", "active_p0_or_blocking_bug"];
  var VETO_LABEL = {
    error_or_crash: "报错或崩溃", lookalike_majority: "一眼像过半", ai_watermark_or_garbled_text: "AI 水印或乱码",
    chinese_only_ui: "仅中文界面", d11a_below_floor_or_core_untested: "D11A 低于底线或核心维未测",
    active_p0_or_blocking_bug: "活跃 P0 或阻断 B", placeholder_content: "占位内容", remote_resources: "远程资源",
    privacy_policy_missing: "隐私政策缺失", att_tracking: "ATT 追踪授权", non_iap_unlock: "非内购解锁",
    metadata_other_platform: "元数据提及其他平台", china_storefront_without_license: "国区上架无版号",
    duplicate_bundle_id: "重复 Bundle ID", external_requests: "外部网络请求", sdk_event_violation: "SDK 事件违规",
    desktop_16_9_not_filled: "桌面 16:9 未铺满", adblock_or_incognito_unplayable: "拦截广告或无痕模式不可玩",
    iap_or_third_party_ads: "内购或第三方广告", reward_ad_ui: "激励广告界面", splash_brand: "启动品牌页",
    no_static_thumbnail: "无静态缩略图", ai_disclosure_missing_or_false: "AI 披露缺失或不实",
    capsule_disallowed_content: "胶囊图违规内容", screenshots_or_trailer_invalid: "截图或预告片无效",
    store_build_mismatch: "商店页与构建不符", install_launch_exit_fail: "安装、启动或退出失败",
    review_prompt_ads_paid_demo: "索评、广告或付费 Demo", blockchain_or_unlicensed_assets: "区块链或未授权素材",
    input_incomplete: "输入支持不完整", first_2h_softlock_or_retention_fail: "前 2 小时软锁或留存失败",
    similar_code: "代码相似", no_designed_ui_or_sfx: "无设计感界面或音效",
    main_package_over_4mb_or_remote_cdn: "主包超 4MB 或远程 CDN", iap_entry: "内购入口", induced_share: "诱导分享",
    ad_violation: "广告违规", name_violation: "名称违规", category_violation: "类目违规",
    no_age_tip_or_privacy: "无适龄提示或隐私说明", gambling_elements: "赌博元素"
  };
  UI.fieldLabels = Object.assign({}, VETO_LABEL, {
    steam_release: "Steam·正式", steam_demo: "Steam·Demo", wechat_ua: "微信·买量前",
    "evidence.wechat.perf_score": "微信性能分", "evidence.wechat.main_package_mb": "微信主包体积",
    clean_install_runs: "干净安装次数", clean_install_win64_ok: "Win64 干净安装",
    launched_via_steam_5min: "Steam 启动 5 分钟", menu_exit_ok: "菜单退出", steam_overlay_ok: "Steam 覆盖层",
    header_capsule: "顶部胶囊图", small_capsule: "小胶囊图", main_capsule: "主胶囊图",
    vertical_capsule: "竖版胶囊图", library_capsule: "库胶囊图", library_header: "库顶图",
    library_hero: "库主视觉图", library_logo: "库透明标志", safe_area_ok: "安全区",
    text_violation: "违规文案", pg13_ok: "PG-13 合规", tags_count: "商店标签数",
    description_matches_build: "简介与构建一致", english_text_filled: "英文文本",
    languages_listed: "商店列出语言", languages_in_build: "构建内置语言",
    general_done: "通用内容调查", mature_done: "成人内容调查", has_mature_content: "成人内容声明",
    uses_pregenerated_ai: "预生成 AI 声明", uses_live_generated_ai: "实时生成 AI 声明",
    gamepad_text_input_ok: "手柄文字输入", local_save_ok: "本地存档",
    steam_cloud_declared: "云存档声明", steam_cloud_sync_ok: "云存档同步",
    median_playtime_min: "中位游玩时长", fps_avg_1080p: "1080p 均值帧率",
    p95_frame_ms: "P95 帧时间", deck_fps_800p: "Deck 800p 帧率",
    min_spec_text: "最低配置文案", build_id: "构建标识", store_assets: "商店素材",
    store_page: "商店页", content_survey: "内容调查", ai_disclosure: "AI 披露"
  });
  var ROWS = [
    { id: "weighted_score", label: "加权总分", ids: ["weighted_score"] },
    { id: "d11a_min", label: "D11A 底线", ids: ["d11a_min"] },
    { id: "d11a_subanchors", label: "A 子项 A1–A6", ids: ["d11a_subanchors"] },
    { id: "d3_min", label: "D3 打击感", ids: ["d3_min"] },
    { id: "gameplay_group_min", label: "玩法组小计", ids: ["gameplay_group_min"] },
    { id: "all_dims_min", label: "全维底线", ids: ["all_dims_min"] },
    { id: "d12_d2", label: "D12 与 D2", ids: ["d12_min", "d2_min"] },
    { id: "dimension_targets", label: "逐维目标", ids: ["dimension_targets"] },
    { id: "normal_load_errors", label: "正常负载报错", ids: ["normal_load_errors"] },
    { id: "platform_extra", label: "平台附加", ids: null },
    { id: "veto", label: "否决", ids: null },
    { id: "active_blockers", label: "活跃 P0 / B", ids: ["active_p0_or_blocking_bug", "review_dispute"] },
    { id: "core_dims_tested", label: "核心维未测", ids: ["core_dims_tested"] }
  ];
  var SHORT = { internal: "内部", poki: "Poki", ios: "iOS", wechat: "微信上架", wechat_ua: "微信买量", steam_demo: "S1", steam_release: "S2" };
  var CLAIMED = {};
  ROWS.forEach(function (r) { (r.ids || []).forEach(function (id) { CLAIMED[id] = r.id; }); });

  function clone(v) { return JSON.parse(JSON.stringify(v)); }
  function el(tag, attrs, kids) { return UI.el(tag, attrs, kids); }
  function fmt(v, d) { return UI.fmt(v, d === undefined ? 2 : d); }
  function groupOf(dim) {
    for (var i = 0; i < GROUP_ORDER.length; i += 1) {
      var g = R.groups && R.groups[GROUP_ORDER[i]];
      if (g && g.dims.indexOf(dim) >= 0) return GROUP_ORDER[i];
    }
    return "uxtech";
  }
  function dimsInOrder() {
    var out = [];
    GROUP_ORDER.forEach(function (g) { ((R.groups && R.groups[g] && R.groups[g].dims) || []).forEach(function (d) { out.push(d); }); });
    return out;
  }
  function coreDims(genre) {
    var g = genre && R.genres && R.genres[genre];
    if (!g) return UNIVERSAL_CORE.slice();
    var out = g.core_dims.slice();
    ["D11A", "D12"].forEach(function (d) { if (out.indexOf(d) < 0) out.push(d); });
    return out;
  }
  function isSubjective(dim) { return (R.subjective_dims || []).indexOf(dim) >= 0; }
  function hasMissingCap(dim) { return !!(R.missing_submetric_caps && R.missing_submetric_caps[dim] !== undefined); }
  /** 聚合格子：全不适用 → 不适用；否则 fail > untested > warning > pass。 */
  function combine(list) {
    var st = list.filter(function (s) { return s && s !== "not_applicable"; });
    if (!list.length || !st.length) return "not_applicable";
    if (st.indexOf("fail") >= 0) return "fail";
    if (st.indexOf("untested") >= 0) return "untested";
    if (st.indexOf("warning") >= 0) return "warning";
    return "pass";
  }
  function rowChecks(gate, row) {
    if (!gate) return [];
    return gate.checks.filter(function (c) {
      if (row.ids) return row.ids.indexOf(c.id) >= 0;
      if (row.id === "veto") return c.section === "veto";
      return !CLAIMED[c.id] && c.section !== "veto";
    });
  }
  function cliFor(platform, payload) {
    var meta = PLATFORMS.filter(function (p) { return p.key === platform; })[0] || PLATFORMS[1];
    var cmd = "python -B tools/playtest_eval_cli.py gate metrics.json merged.json gate.json --config " + meta.config;
    if (payload && (payload.calibrated === true || payload.calibration)) cmd += " --calibration calibration.yaml";
    if (payload && payload.steam_evidence) cmd += " --steam-evidence steam.json";
    return cmd;
  }

  /* ---------- 预设负载：G1 / G3 / G4 / G5 与契约金样例逐字段一致 ---------- */
  function goldenDims(score, d11a, withSubs) {
    var dims = {};
    dimsInOrder().forEach(function (d) { dims[d] = { evidence: "E3", score: score }; });
    dims.D11A = { evidence: "E3", score: d11a };
    if (withSubs) {
      dims.D11A.subanchors = {};
      SUBS.forEach(function (a) {
        dims.D11A.subanchors[a] = { evidence: "E3", reason: "金样例子锚点取证", reference: "shots/" + a.toLowerCase() + ".png", score: d11a };
      });
    }
    return dims;
  }
  function ownerCal(round, subVal, dimVal) {
    var rnd = String(round || "demo-r1");
    var rec = { reviewer: "owner-lin", reviewer_type: "owner", round: rnd, evidence: "demo://shots/" + rnd + "-cal.png",
      reason: "同轮完整逐维真人校准记录", dimensions: { D10: dimVal, D11A: subVal, D11B: dimVal, D3: dimVal } };
    SUBS.forEach(function (a) { rec[a] = subVal; });
    return { round: rnd, records: [rec] };
  }
  function presetPayload(id) {
    var p;
    if (id === "poki-art-floor") {
      p = { round: "g1", calibration: ownerCal("g1", 3.5, 4.5), platform: "poki", dims: goldenDims(4.5, 3.5, true) };
    } else if (id === "steam-bot-ceiling") {
      p = { calibrated: false, platform: "steam_release", dims: goldenDims(5, 5, true) };
    } else if (id === "steam-human-unlock") {
      p = { round: "g4", calibration: ownerCal("g4", 5, 5), platform: "steam_release", stage: "S2", steam_evidence: {}, strict_evidence: true, dims: goldenDims(5, 5, true) };
    } else if (id === "card-rpg-renorm") {
      p = {
        round: "g5", calibration: ownerCal("g5", 4, 4), genre: "card-rpg", not_applicable: ["D4"], platform: "internal", dims: goldenDims(4, 4, false),
        veto: { error_or_crash: false, lookalike_majority: false, ai_watermark_or_garbled_text: false, chinese_only_ui: false, d11a_below_floor_or_core_untested: false, active_p0_or_blocking_bug: false }
      };
      p.dims.D2.score = 5;
    } else {
      var d = goldenDims(4.5, 3, true);
      d.D3 = { evidence: "E2", score: 3.5 }; d.D10 = { evidence: "E2", score: 3.5 }; d.D11B = { evidence: "E2", score: 3 };
      d.D6 = { evidence: "E2", score: 4 }; d.D7 = { evidence: "E2", score: 4 }; d.D8 = { evidence: "E2", score: 4 }; d.D9 = { evidence: "E2", score: 4 };
      var art = { A1: 2.5, A2: 3, A3: 3, A4: 2.5, A5: 2.5, A6: 3 };
      SUBS.forEach(function (a) { d.D11A.subanchors[a].score = art[a]; d.D11A.subanchors[a].reason = "MVP 美术未打磨：取证截图"; });
      d.D11A.score = 2.8;
      p = { calibrated: false, genre: "action", platform: "internal", dims: d };
    }
    p.strict_evidence = true;
    p.scoring_version = R.scoring_version || "v2.1-scheme-a";
    return p;
  }
  var PRESETS = {
    "mvp-ugly-art": { label: "MVP 玩法撑分 · 美术丑", platform: "internal" },
    "poki-art-floor": { label: "Poki 美术底线（G1）", platform: "poki" },
    "steam-bot-ceiling": { label: "Steam 纯 Bot 天花板（G3）", platform: "steam_release" },
    "steam-human-unlock": { label: "Steam 真人解锁（G4）", platform: "steam_release" },
    "card-rpg-renorm": { label: "卡牌 RPG 不适用重归一（G5）", platform: "internal" }
  };
  Object.keys(PRESETS).forEach(function (id) {
    PRESETS[id].apply = function () { LS.set({ payload: presetPayload(id), platform: PRESETS[id].platform }); };
  });

  /* ---------- 样式（只作用于本页签） ---------- */
  function injectStyle() {
    if (doc.getElementById("tab-score-style")) return;
    var css = [
      ".sc-group{border-left:4px solid var(--line);padding-left:10px;margin:0 0 16px}",
      ".sc-group[data-group=art]{border-left-color:var(--art)}.sc-group[data-group=gameplay]{border-left-color:var(--play)}.sc-group[data-group=uxtech]{border-left-color:var(--tech)}",
      ".sc-group h3{display:flex;justify-content:space-between;margin:0 0 8px}",
      ".sc-dim{padding:8px 0;border-bottom:1px solid var(--line)}.sc-dim:last-child{border-bottom:0}",
      ".sc-dim .ctl{margin:0}.sc-dim .ctl-row label{display:inline-flex;align-items:center;gap:4px}",
      ".sc-eff{font-size:12px;color:var(--muted);display:flex;justify-content:space-between;gap:6px;margin-top:2px}",
      ".sc-eff b{color:var(--text);font-variant-numeric:tabular-nums}",
      ".sc-opts{display:flex;flex-wrap:wrap;gap:4px 10px;align-items:center;margin-top:6px}",
      ".sc-opts .seg button{padding:2px 7px;font-size:12px}.sc-opts .ctl{margin:0}.sc-opts .switch{font-size:12px;padding:0}",
      ".sc-caps{font-size:12px;color:var(--muted);margin-top:4px}",
      ".sc-veto{display:flex;justify-content:space-between;align-items:center;gap:8px;padding:4px 0;font-size:12px}",
      ".sc-veto>span{flex:1;min-width:0}.sc-veto .ctl{flex:none;margin:0}.sc-veto .seg{flex-wrap:nowrap}.sc-veto .seg button{padding:2px 6px;font-size:12px}",
      ".sc-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(260px,1fr));gap:16px}",
      ".sc-stats{display:grid;grid-template-columns:1fr 1fr;gap:8px;font-size:13px}.sc-stats b{display:block;font:800 20px/1.2 var(--font-sans);font-variant-numeric:tabular-nums}",
      ".sc-mwrap{position:relative}.sc-matrix{table-layout:fixed;width:100%;min-width:520px}.sc-matrix col.sc-c0{width:96px}",
      ".sc-matrix th,.sc-matrix td{padding:4px 3px;text-align:center}.sc-matrix tbody th{text-align:left;white-space:normal;line-height:1.3;font-size:12px}",
      ".sc-matrix tbody th,.sc-matrix thead th:first-child{position:sticky;left:0;z-index:1;background:var(--panel2)}",
      ".sc-matrix .sc-cell{cursor:pointer;width:100%;max-width:44px;height:26px;padding:0;justify-content:center}.sc-matrix .sc-cell .ic{width:14px;height:14px}",
      ".sc-matrix th[data-active=true]{color:var(--text);box-shadow:inset 0 -3px 0 var(--text)}.sc-matrix th button{font:inherit;color:inherit;background:none;border:0;cursor:pointer;padding:0;white-space:nowrap}",
      ".sc-matrix .sc-cell[aria-pressed=true]{box-shadow:0 0 0 2px var(--panel),0 0 0 4px var(--text)}",
      ".sc-legend{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 8px}.sc-fade{display:none}",
      "@media (max-width:640px){.sc-fade{display:block;position:absolute;top:2px;right:2px;bottom:2px;width:28px;pointer-events:none;border-radius:0 8px 8px 0;background:linear-gradient(90deg,transparent,var(--panel))}}",
      ".sc-detail{font-size:13px}.sc-detail ul{margin:6px 0 0;padding-left:18px}.sc-detail li{margin:2px 0}",
      "details.sc-details>summary{cursor:pointer;font-weight:800}"
    ].join("\n");
    doc.head.appendChild(el("style", { id: "tab-score-style" }, css));
  }

  /* ---------- 页签实例 ---------- */
  var V = null;

  function mutate(fn) {
    var p = clone(LS.get("payload") || {});
    p.dims = p.dims || {};
    fn(p);
    LS.set({ payload: p });
  }
  function dimEntry(p, d) {
    if (!p.dims[d] || typeof p.dims[d] !== "object") p.dims[d] = { score: 4, evidence: "E2" };
    return p.dims[d];
  }

  function buildDimRow(d) {
    var row = { id: d };
    var lock = UI.icon("lock", "ic-sm");
    row.lock = lock;
    row.slider = UI.slider({
      label: d + " " + DIM_LABEL[d], min: 0, max: 5, step: 0.5, value: 4, testId: "dim-" + d + "-score",
      onInput: function (v) {
        mutate(function (p) {
          var e = dimEntry(p, d);
          e.score = v;
          if (d === "D11A" && e.subanchors) SUBS.forEach(function (a) { if (e.subanchors[a]) e.subanchors[a].score = v; });
        });
      }
    });
    var lab = row.slider.querySelector("label");
    if (isSubjective(d) && lab) lab.appendChild(lock);
    row.eff = el("b", { "data-test": "dim-" + d + "-eff" }, "—");
    row.weight = el("span", null, "");
    row.ev = UI.seg({ options: EVIDENCE, value: "E2", testId: "dim-" + d + "-ev", label: null,
      onChange: function (v) { mutate(function (p) { dimEntry(p, d).evidence = v; }); } });
    row.ev.querySelector(".seg").setAttribute("aria-label", d + " 证据档");
    row.miss = hasMissingCap(d) ? UI.toggle({ label: "缺子指标", testId: "dim-" + d + "-missing",
      onChange: function (v) { mutate(function (p) { dimEntry(p, d).missing_submetric = v; }); } }) : null;
    row.na = UI.toggle({ label: "不适用", testId: "dim-" + d + "-na",
      onChange: function (v) {
        mutate(function (p) {
          var na = Array.isArray(p.not_applicable) ? p.not_applicable.filter(function (x) { return x !== d; }) : [];
          if (v) na.push(d);
          if (na.length) p.not_applicable = na; else delete p.not_applicable;
        });
      } });
    row.caps = el("div", { class: "sc-caps" });
    row.root = el("div", { class: "sc-dim", "data-dim": d }, [
      row.slider,
      el("div", { class: "sc-eff" }, [el("span", null, ["有效分 ", row.eff]), row.weight]),
      el("div", { class: "sc-opts" }, [row.ev, row.miss, row.na]),
      row.caps
    ]);
    if (d === "D11A") row.caps.setAttribute("title", "滑杆统一设置 A1–A6，逐项细调见页签 ③");
    return row;
  }

  function vetoRow(key, tags) {
    var seg = UI.seg({ options: [{ value: "unset", label: "未查" }, { value: "clear", label: "无问题" }, { value: "hit", label: "命中" }],
      value: "unset", testId: "veto-" + key,
      onChange: function (v) {
        mutate(function (p) {
          var veto = Object.assign({}, p.veto || {});
          if (v === "unset") delete veto[key]; else veto[key] = v === "hit";
          if (Object.keys(veto).length) p.veto = veto; else delete p.veto;
        });
      } });
    seg.querySelector(".seg").setAttribute("aria-label", (VETO_LABEL[key] || key) + " 否决状态");
    return { key: key, seg: seg, root: el("div", { class: "sc-veto" }, [el("span", null, (VETO_LABEL[key] || key) + (tags ? " · " + tags : "")), seg]) };
  }

  function buildControls(host) {
    V.cal = UI.toggle({ label: "真人校准（负责人或 ≥3 位真人）", testId: "score-calibrated",
      onChange: function (v) {
        mutate(function (p) {
          if (v) {
            var rnd = p.round || "demo-r1";
            p.round = rnd;
            p.calibrated = true;
            var d11aScore = (p.dims && p.dims.D11A && typeof p.dims.D11A === "object" && isFinite(Number(p.dims.D11A.score))) ? Number(p.dims.D11A.score) : 5;
            p.calibration = ownerCal(rnd, d11aScore, 5);
          } else {
            p.calibrated = false;
            delete p.calibration;
          }
        });
      } });
    V.genre = UI.seg({ label: "品类档案（决定核心维）", options: GENRES, value: "action", testId: "score-genre",
      onChange: function (v) { mutate(function (p) { p.genre = v; if (Array.isArray(p.not_applicable)) p.not_applicable = p.not_applicable.filter(function (x) { return coreDims(v).indexOf(x) < 0; }); }); } });
    V.calNote = el("p", { class: "card-sub" }, "");
    V.balanceNote = el("p", { class: "card-sub", "data-test": "score-balance-targets" }, "");
    host.appendChild(UI.card({ title: "校准与档案", body: [V.cal, V.calNote, V.genre, V.balanceNote] }));

    V.rows = {};
    var body = [];
    GROUP_ORDER.forEach(function (g) {
      var meta = GROUP_META[g];
      var box = el("div", { class: "sc-group", "data-group": g }, [el("h3", null, [meta.label, el("span", { class: "num" }, String((R.groups[g] || {}).weight || "") + "%")])]);
      (R.groups[g].dims || []).forEach(function (d) { var row = buildDimRow(d); V.rows[d] = row; box.appendChild(row.root); });
      body.push(box);
    });
    host.appendChild(UI.card({ title: "13 维打分", subtitle: "每维先按证据档、缺子指标、主观维校准封顶，再参与加权；E0 记未测，永不当 0 分。", body: body, testId: "score-dims" }));

    V.vetos = {};
    var tagMap = {};
    PLATFORMS.forEach(function (pl) {
      ((R.platforms[pl.key] || {}).veto_keys || []).forEach(function (k) {
        if (GENERAL_VETO.indexOf(k) >= 0) return;
        (tagMap[k] = tagMap[k] || []).push(pl.label);
      });
    });
    var general = GENERAL_VETO.map(function (k) { var r = vetoRow(k, ""); V.vetos[k] = r; return r.root; });
    var special = Object.keys(tagMap).map(function (k) { var r = vetoRow(k, tagMap[k].join(" / ")); V.vetos[k] = r; return r.root; });
    var det = el("details", { class: "sc-details", "data-test": "score-vetoes" }, [
      el("summary", null, "否决开关（通用 6 条 + 平台专项）"),
      el("p", { class: "card-sub" }, "任一项填了「无问题」或「命中」即进入严格取证：其余未查项在对应平台记未测，内部档仅警告。"),
      el("h3", null, "通用"), el("div", null, general), el("h3", null, "平台专项"), el("div", null, special)
    ]);
    host.appendChild(UI.card({ body: det }));
  }

  function buildStage(host) {
    host.appendChild(el("div", { class: "tabpanel-head" }, [el("h2", null, "④ 方案 A 加权算分 × 七档平台判闸"),
      el("p", null, "13 维按证据档与真人校准封顶后加权；七档平台逐项判闸，单元格五态编码，点格子看差多少、差哪个子指标。")]));
    V.gaugeEl = el("div", { "data-test": "score-gauge" });
    V.gaugeLegend = el("p", { class: "card-sub", "data-test": "score-gauge-legend" }, "");
    var gaugeWrap = el("div", { style: "padding:0 76px 0 8px" }, V.gaugeEl);
    V.legacy = el("b", { "data-test": "score-legacy" }, "—");
    V.measured = el("b", null, "—");
    V.total = el("b", { "data-test": "score-total" }, "—");
    V.ceiling = el("b", null, fmt(R.bot_only_ceiling));
    var stats = el("div", { class: "sc-stats" }, [
      el("div", null, ["方案 A 加权", V.total]), el("div", null, ["已测权重均分", V.measured]),
      el("div", null, ["旧口径十二维简单平均", V.legacy]), el("div", null, ["纯 Bot 天花板", V.ceiling])
    ]);
    V.treeEl = el("div", { "data-test": "score-treemap" });
    V.stackEl = el("div", { "data-test": "score-stack" });
    host.appendChild(el("div", { class: "sc-grid" }, [
      UI.card({ title: "加权仪表", subtitle: "实线为当前判定平台门槛，虚线为纯 Bot 天花板 4.51。", body: [gaugeWrap, V.gaugeLegend, stats] }),
      UI.card({ title: "权重树图", subtitle: "D11A 独占 30%；声明不适用的维度先剔除再重归一。", body: V.treeEl })
    ]));
    host.appendChild(UI.card({ title: "三组小计（38 / 30 / 32）", subtitle: "每段是该组各维有效分 × 有效权重之和，段长相加即加权总分。", body: V.stackEl }));

    var thead = el("tr", null, [el("th", { scope: "col" }, "检查行")]);
    V.heads = {};
    PLATFORMS.forEach(function (pl) {
      var b = el("button", { type: "button", "data-platform": pl.key, title: pl.label, "aria-label": pl.label }, SHORT[pl.key] || pl.label);
      b.addEventListener("click", function () { LS.set({ platform: pl.key }); });
      var th = el("th", { scope: "col", "data-test": "matrix-head-" + pl.key }, b);
      V.heads[pl.key] = th;
      thead.appendChild(th);
    });
    var tbody = el("tbody");
    V.cells = {};
    ROWS.forEach(function (row) {
      var tr = el("tr", null, [el("th", { scope: "row" }, row.label)]);
      PLATFORMS.forEach(function (pl) {
        var b = el("button", { type: "button", class: "badge sc-cell", "data-test": "cell-" + pl.key + "-" + row.id, "data-status": "untested", "aria-pressed": "false" });
        b.addEventListener("click", function () { V.selected = { pk: pl.key, row: row.id }; renderMatrix(); renderDetail(); });
        V.cells[pl.key + "|" + row.id] = b;
        tr.appendChild(el("td", null, b));
      });
      tbody.appendChild(tr);
    });
    var cols = el("colgroup", null, [el("col", { class: "sc-c0" })].concat(PLATFORMS.map(function () { return el("col"); })));
    var table = el("table", { class: "tbl sc-matrix", "data-test": "score-matrix" }, [cols, el("thead", null, thead), tbody]);
    V.detail = el("div", { class: "sc-detail", "data-test": "score-cell-detail" }, "点任一单元格查看差多少、差哪个子指标。");
    var legend = el("div", { class: "sc-legend", "data-test": "matrix-legend" }, UI.statusKeys.map(function (k) { return UI.statusBadge(k); }));
    var wrap = el("div", { class: "sc-mwrap" }, [el("div", { class: "tbl-wrap", "data-test": "matrix-wrap" }, table), el("div", { class: "sc-fade", "aria-hidden": "true" })]);
    host.appendChild(UI.card({ title: "七档平台判闸矩阵", subtitle: "行是核心门槛，列是平台（S1 = Steam·Demo，S2 = Steam·正式）；格子只留图标与填充，悬停看全文。", body: [legend, wrap, V.detail] }));
    V.cli = UI.copyBox({ label: "等价 CLI 命令", text: cliFor("poki", null), testId: "score-cli" });
    host.appendChild(UI.card({ body: V.cli }));
  }

  /* ---------- 渲染 ---------- */
  function syncControls(p, res) {
    var calibrated = !!(res && res.calibrated);
    V.cal.setChecked(calibrated);
    V.calNote.textContent = calibrated ? "已校准：D3 / D10 / D11A / D11B 可到 5 分。" : "未校准：D3 / D10 / D11A / D11B 最高 4.0（AI 主观分封顶）。";
    var genre = p.genre || "action";
    V.genre.setValue(genre);
    if (V.balanceNote) {
      var bt = R.genres && R.genres[genre] && R.genres[genre].balance_audit_targets;
      if (bt && bt.applicable === false) {
        V.balanceNote.textContent = "v1.6 数值曲线审计（B1–B6）：非战斗品类自动标不适用（零误伤）。";
      } else if (bt && Array.isArray(bt.fodder_htk_band) && Array.isArray(bt.mistakes_to_die_band)) {
        V.balanceNote.textContent = "v1.6 数值曲线（B1–B6）：小怪 " + bt.fodder_htk_band[0] + "–" + bt.fodder_htk_band[1]
          + " 击 · 容错 " + bt.mistakes_to_die_band[0] + "–" + bt.mistakes_to_die_band[1]
          + " 次 · 陡墙 ≤" + Math.round((bt.wave_hazard_spike_max || 0.45) * 100) + "% · 顿帧 ≤"
          + (bt.hitstop_ms_per_s_p95_max || 300) + "ms/s。";
      } else {
        V.balanceNote.textContent = "";
      }
    }
    var core = coreDims(p.genre || null);
    var na = Array.isArray(p.not_applicable) ? p.not_applicable : [];
    Object.keys(V.rows).forEach(function (d) {
      var row = V.rows[d];
      var e = (p.dims && p.dims[d]) || {};
      var raw = typeof e === "object" ? e.score : e;
      if (d === "D11A" && res && res.dims && res.dims.D11A && res.dims.D11A.raw_score !== null && res.dims.D11A.raw_score !== undefined) raw = res.dims.D11A.raw_score;
      row.slider.setValue(raw === undefined || raw === null ? 0 : raw);
      row.ev.setValue(String((typeof e === "object" && (e.evidence || e.evidence_level)) || (raw !== undefined && raw !== null ? "E3" : "E0")).toUpperCase());
      if (row.miss) row.miss.setChecked(!!e.missing_submetric);
      row.na.setChecked(na.indexOf(d) >= 0);
      var isCore = core.indexOf(d) >= 0;
      row.na.disabled = isCore;
      row.na.title = isCore ? "核心维不可声明不适用" : "";
      var dr = res && res.dims ? res.dims[d] : null;
      var eff = dr ? dr.effective_score : null;
      row.eff.textContent = dr && dr.not_applicable ? "不适用" : (eff === null || eff === undefined ? "未测" : fmt(eff, 2));
      var w = res && res.weighted && res.weighted.effective_weights ? res.weighted.effective_weights[d] : 0;
      row.weight.textContent = "有效权重 " + fmt((w || 0) * 100, 1) + "%";
      row.caps.textContent = dr && dr.cap_reasons && dr.cap_reasons.length ? "封顶：" + dr.cap_reasons.join("；") : "";
      if (isSubjective(d)) {
        var use = row.lock.querySelector("use");
        if (use) use.setAttribute("href", calibrated ? "#i-unlock" : "#i-lock");
        row.lock.setAttribute("aria-label", calibrated ? "已解锁" : "主观维封顶 4.0");
      }
    });
    var veto = p.veto || {};
    Object.keys(V.vetos).forEach(function (k) {
      V.vetos[k].seg.setValue(Object.prototype.hasOwnProperty.call(veto, k) ? (veto[k] ? "hit" : "clear") : "unset");
    });
  }

  function renderCharts(res, platform) {
    var C = global.LabCharts;
    if (!C) return;
    var w = res && res.weighted;
    var spec = (R.platforms && R.platforms[platform]) || {};
    var meta = PLATFORMS.filter(function (pl) { return pl.key === platform; })[0] || PLATFORMS[1];
    var close = Math.abs(Number(spec.weighted_min) - Number(R.bot_only_ceiling)) < 0.3;
    V.gaugeLegend.textContent = "实线：" + meta.label + " 门槛 " + fmt(spec.weighted_min) + "；虚线：纯 Bot 天花板 " + fmt(R.bot_only_ceiling) + "。";
    var gaugeData = { value: w ? w.total_display : null, threshold: spec.weighted_min, thresholdLabel: "门槛", ceiling: R.bot_only_ceiling,
      ceilingLabel: close ? " " : "天花板 " + fmt(R.bot_only_ceiling), label: meta.label + " · 加权总分",
      status: res && res.gates && res.gates[platform] ? (w && w.total !== null && w.total + 1e-9 >= spec.weighted_min ? "pass" : (w && w.total === null ? "untested" : "fail")) : undefined };
    if (V.gauge) V.gauge.update(gaugeData); else V.gauge = C.gauge(V.gaugeEl, gaugeData, { label: "方案 A 加权总分仪表" });

    var items = [];
    var ew = w ? w.effective_weights : {};
    dimsInOrder().forEach(function (d) {
      var v = ew && ew[d] ? ew[d] : 0;
      if (v > 0) items.push({ key: d, label: d, value: v * 100, group: groupOf(d), display: fmt(v * 100, 1) + "%" });
    });
    if (V.tree) V.tree.update({ items: items }); else V.tree = C.treemap(V.treeEl, { items: items }, { label: "方案 A 有效权重树图", height: 240 });

    var segs = GROUP_ORDER.map(function (g) {
      var sum = 0;
      (R.groups[g].dims || []).forEach(function (d) {
        var dr = res && res.dims ? res.dims[d] : null;
        if (dr && dr.effective_score !== null && dr.effective_score !== undefined) sum += dr.effective_score * (dr.effective_weight || 0);
      });
      return { label: GROUP_META[g].label, value: sum, token: GROUP_META[g].token };
    });
    var stack = { rows: [{ label: "加权贡献", segments: segs }], max: 5 };
    if (V.stack) V.stack.update(stack, { decimals: 2 }); else V.stack = C.stackedBar(V.stackEl, stack, { label: "三组加权贡献堆叠条", decimals: 2 });

    V.total.textContent = w && w.total_display !== null ? fmt(w.total_display) : "未测";
    V.measured.textContent = fmt(w && w.measured_avg_display);
    V.legacy.textContent = fmt(w && w.legacy_equal_avg_display);
  }

  function renderMatrix() {
    var res = LS.get("result");
    var platform = LS.get("platform");
    PLATFORMS.forEach(function (pl) {
      var gate = res && res.gates ? res.gates[pl.key] : null;
      V.heads[pl.key].setAttribute("data-active", String(pl.key === platform));
      ROWS.forEach(function (row) {
        var cell = V.cells[pl.key + "|" + row.id];
        var st = gate ? combine(rowChecks(gate, row).map(function (c) { return c.status; })) : "untested";
        cell.setAttribute("data-status", st);
        cell.textContent = "";
        cell.appendChild(UI.icon(UI.statusMeta[st].icon));
        cell.setAttribute("aria-label", pl.label + " · " + row.label + "：" + UI.statusMeta[st].label);
        cell.setAttribute("title", pl.label + " · " + row.label + "：" + UI.statusMeta[st].label);
        cell.setAttribute("aria-pressed", String(!!(V.selected && V.selected.pk === pl.key && V.selected.row === row.id)));
      });
    });
  }

  function gapLines(pk, rowId, res) {
    var spec = R.platforms[pk] || {};
    var dims = res.dims || {};
    var w = res.weighted || {};
    var out = [];
    function eff(d) { return dims[d] ? dims[d].effective_score : null; }
    function line(name, val, req) {
      if (val === null || val === undefined) { out.push(name + " 未测，需取证（要求 ≥ " + fmt(req, 1) + "）"); return; }
      if (val + 1e-9 < req) out.push(name + " 差 " + fmt(req - val) + "（" + fmt(val) + " → " + fmt(req, 1) + "）");
    }
    function caps(d) { if (dims[d] && dims[d].cap_reasons && dims[d].cap_reasons.length) out.push(d + " 封顶原因：" + dims[d].cap_reasons.join("；")); }
    var na = w.not_applicable || [];
    var applicable = dimsInOrder().filter(function (d) { return na.indexOf(d) < 0; });
    if (rowId === "weighted_score") line("加权总分", w.total, spec.weighted_min);
    else if (rowId === "d11a_min") { line("D11A", eff("D11A"), spec.d11a_min); caps("D11A"); }
    else if (rowId === "d11a_subanchors") {
      var subs = dims.D11A && dims.D11A.subanchors ? dims.D11A.subanchors : {};
      SUBS.forEach(function (a) {
        var req = spec.a_sub_overrides && spec.a_sub_overrides[a] !== undefined ? spec.a_sub_overrides[a] : spec.a_sub_min;
        if (req !== null && req !== undefined) line(a, subs[a] ? subs[a].effective_score : null, req);
      });
    } else if (rowId === "d3_min") { line("D3", eff("D3"), spec.d3_min); caps("D3"); }
    else if (rowId === "gameplay_group_min" && spec.gameplay_group_min !== null && spec.gameplay_group_min !== undefined) line("玩法组小计", w.groups ? w.groups.gameplay : null, spec.gameplay_group_min);
    else if (rowId === "all_dims_min") applicable.forEach(function (d) { line(d, eff(d), spec.all_dims_min); });
    else if (rowId === "d12_d2") { line("D12", eff("D12"), spec.d12_min); line("D2", eff("D2"), spec.d2_min); caps("D12"); caps("D2"); }
    else if (rowId === "dimension_targets" && !(spec.platform_extras && spec.platform_extras.per_dimension_targets === false)) {
      applicable.forEach(function (d) {
        var t = Math.max(spec.all_dims_min, (spec.dimension_targets || {})[d] !== undefined ? spec.dimension_targets[d] : spec.all_dims_min);
        var before = out.length;
        line(d, eff(d), t);
        if (out.length > before) caps(d);
      });
    }
    return out;
  }

  function renderDetail() {
    var res = LS.get("result");
    if (!V.selected || !res || !res.gates) return;
    var pk = V.selected.pk, row = ROWS.filter(function (r) { return r.id === V.selected.row; })[0];
    var gate = res.gates[pk];
    var pl = PLATFORMS.filter(function (p) { return p.key === pk; })[0];
    var checks = rowChecks(gate, row);
    var st = combine(checks.map(function (c) { return c.status; }));
    V.detail.textContent = "";
    V.detail.appendChild(el("div", { class: "card-head" }, [el("h3", null, pl.label + " · " + row.label), UI.statusBadge(st)]));
    var gaps = gapLines(pk, row.id, res);
    if (gaps.length) {
      V.detail.appendChild(el("b", null, "差多少 / 差哪个子指标"));
      V.detail.appendChild(el("ul", { "data-test": "score-cell-gaps" }, gaps.map(function (g) { return el("li", null, g); })));
    }
    var list = el("ul");
    if (!checks.length) list.appendChild(el("li", null, "该档没有这一项检查（不适用）。"));
    checks.forEach(function (c) { list.appendChild(el("li", null, [UI.statusBadge(c.status), " " + c.label + "：" + c.detail])); });
    V.detail.appendChild(el("b", null, "引擎检查明细"));
    V.detail.appendChild(list);
  }

  function renderAll() {
    if (!V) return;
    var p = LS.get("payload") || {};
    var res = LS.get("result");
    var platform = LS.get("platform");
    syncControls(p, res);
    renderCharts(res, platform);
    renderMatrix();
    renderDetail();
    V.cli.setText(cliFor(platform, p));
  }

  global.PlaytestTabs.register("score", {
    presets: PRESETS,
    mount: function (ctx) {
      injectStyle();
      V = { selected: null };
      buildControls(ctx.controls);
      buildStage(ctx.stage);
    },
    unmount: function () {
      if (V) ["gauge", "tree", "stack"].forEach(function (k) { if (V[k]) V[k].destroy(); });
      V = null;
    },
    onState: function (state, changed) {
      if (!V) return;
      var keys = ["payload", "result", "platform", "mount"];
      if (changed.some(function (c) { return keys.indexOf(c) >= 0; })) renderAll();
    }
  });
  global.PlaytestScoreTab = { presetPayload: presetPayload, rows: ROWS, combine: combine };
})(typeof window !== "undefined" ? window : globalThis);
