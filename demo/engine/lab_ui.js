/* lab_ui.js — 实验室外壳：LabState、PlaytestTabs、LabUI、主题三态、URL 参数、1–9 快捷键、时钟与 __PLAYTEST_LAB__ 钩子。
 * 零依赖 / file:// 可用：普通 <script src> 加载，不用 module、fetch、XHR 与任何网络资源。 */
(function (global) {
  "use strict";

  var doc = global.document || null;
  var hasDOM = !!(doc && typeof doc.createElement === "function");
  var VERSION = "1.0.0";
  var SVG_NS = "http://www.w3.org/2000/svg";
  var STORE_PREFIX = "playtest-lab:";
  var THEMES = ["light", "dark", "system"];

  /* 占位说明是 HTML 静态标记，页签模块挂载时替换 */
  var TABS = [
    { id: "arena", num: 1, title: "全景沙盘" }, { id: "ladder", num: 2, title: "三层与七红线" },
    { id: "art", num: 3, title: "美术闸门" }, { id: "score", num: 4, title: "方案 A 与七档判闸" },
    { id: "findings", num: 5, title: "发现与 What-If" }, { id: "delta", num: 6, title: "复评与 Delta" },
    { id: "steam", num: 7, title: "Steam ST1–12" }, { id: "human", num: 8, title: "真人校准" },
    { id: "video", num: 9, title: "视频动态" }
  ];
  var TAB_IDS = TABS.map(function (t) { return t.id; });

  var PLATFORMS = [
    { key: "internal", label: "内部交付", config: "configs/art-first-internal.yaml" },
    { key: "poki", label: "Poki", config: "configs/art-first.yaml" },
    { key: "ios", label: "iOS", config: "configs/art-first-ios.yaml" },
    { key: "wechat", label: "微信·上架", config: "configs/art-first-wechat.yaml" },
    { key: "wechat_ua", label: "微信·买量前", config: "configs/art-first-wechat-ua.yaml" },
    { key: "steam_demo", label: "Steam·Demo", config: "configs/art-first-steam-demo.yaml" },
    { key: "steam_release", label: "Steam·正式", config: "configs/art-first-steam-release.yaml" }
  ];
  var PLATFORM_KEYS = PLATFORMS.map(function (p) { return p.key; });

  var STATUS_META = {
    pass: { label: "通过", icon: "check" },
    fail: { label: "不通过", icon: "cross" },
    warning: { label: "警告", icon: "warn" },
    untested: { label: "未测", icon: "dashed-circle" },
    not_applicable: { label: "不适用", icon: "dash" }
  };
  var STATUS_KEYS = ["pass", "fail", "warning", "untested", "not_applicable"];
  var GROUPS = [
    { key: "art", label: "美术组" }, { key: "gameplay", label: "玩法组" }, { key: "uxtech", label: "体验技术组" }
  ];

  /* ---------- 通用工具 ---------- */
  function rules() { return global.PLAYTEST_RULES || null; }
  function isObj(v) { return v !== null && typeof v === "object" && !Array.isArray(v); }
  function clone(v) { return v === undefined ? undefined : JSON.parse(JSON.stringify(v)); }
  function platformMeta(key) { for (var i = 0; i < PLATFORMS.length; i += 1) { if (PLATFORMS[i].key === key) return PLATFORMS[i]; } return PLATFORMS[1]; }
  function normStatus(s) { return STATUS_META[s] ? s : "untested"; }
  function fmt(n, d) {
    if (n === null || n === undefined || n === "" || !isFinite(Number(n))) return "—";
    return Number(n).toFixed(d === undefined ? 2 : d);
  }
  function deferThrow(err) { setTimeout(function () { throw err; }, 0); }

  function storeGet(key) {
    try { return global.localStorage ? global.localStorage.getItem(STORE_PREFIX + key) : null; } catch (e) { return null; }
  }
  function storeSet(key, value) {
    try { if (global.localStorage) global.localStorage.setItem(STORE_PREFIX + key, String(value)); } catch (e) { /* 无存储时照常运行 */ }
  }

  /* 稳定序列化：键排序，丢弃函数与 undefined */
  function stableStringify(value) {
    if (value === null || value === undefined) return "null";
    var t = typeof value;
    if (t === "number") return isFinite(value) ? JSON.stringify(value) : "null";
    if (t === "boolean" || t === "string") return JSON.stringify(value);
    if (t === "function") return "null";
    if (Array.isArray(value)) return "[" + value.map(stableStringify).join(",") + "]";
    var keys = Object.keys(value).sort();
    var parts = [];
    for (var i = 0; i < keys.length; i += 1) {
      var v = value[keys[i]];
      if (v === undefined || typeof v === "function") continue;
      parts.push(JSON.stringify(keys[i]) + ":" + stableStringify(v));
    }
    return "{" + parts.join(",") + "}";
  }
  /* FNV-1a 32 位，8 位十六进制 */
  function fnv1a(str) {
    var h = 0x811c9dc5;
    for (var i = 0; i < str.length; i += 1) {
      h ^= str.charCodeAt(i);
      h = Math.imul(h, 0x01000193) >>> 0;
    }
    return ("0000000" + h.toString(16)).slice(-8);
  }

  /* ---------- 默认负载：样例构建 Bot 首轮（未校准） ---------- */
  function defaultPayload() {
    var r = rules() || {};
    function sub(score, ev, shot) {
      return { score: score, evidence: ev, reference: "shots/" + shot + ".png", reason: "样例构建 Bot 首轮逐项取证" };
    }
    function dim(score, ev) { return { score: score, evidence: ev }; }
    return {
      scoring_version: r.scoring_version || "v2.1-scheme-a",
      platform: "poki",
      genre: "action",
      calibrated: false,
      strict_evidence: true,
      dims: {
        D1: dim(4.5, "E3"), D2: dim(4.5, "E3"), D3: dim(4.0, "E2"), D4: dim(4.0, "E2"),
        D5: dim(4.0, "E2"), D6: dim(3.5, "E2"), D7: dim(4.0, "E2"), D8: dim(3.5, "E2"),
        D9: dim(4.0, "E2"), D10: dim(4.0, "E2"), D11B: dim(4.0, "E2"), D12: dim(4.5, "E3"),
        D11A: {
          evidence: "E2",
          subanchors: {
            A1: sub(4.0, "E2", "a1-palette"), A2: sub(4.5, "E2", "a2-identity"), A3: sub(4.0, "E2", "a3-readability"),
            A4: sub(3.5, "E2", "a4-motion"), A5: sub(4.0, "E2", "a5-ui"), A6: sub(4.0, "E2", "a6-thumbnail")
          }
        }
      }
    };
  }

  function evaluatePayload(payload) {
    if (!global.PlaytestCore || !rules()) return { result: null, error: "评分内核未加载" };
    try {
      return { result: global.PlaytestCore.evaluate(payload, rules()), error: null };
    } catch (e) {
      return { result: null, error: String((e && e.message) || e) };
    }
  }

  /* ---------- LabState ---------- */
  var state = {
    tab: "arena", theme: "system", platform: "poki", seed: 1205, preset: null, record: false,
    payload: null, result: null, resultError: null, tabs: {}
  };
  var frame = 0;
  var subscribers = [];
  var DERIVED = { result: true, resultError: true };

  function notify(changed) {
    var list = subscribers.slice();
    for (var i = 0; i < list.length; i += 1) {
      try { list[i](state, changed); } catch (e) { deferThrow(e); }
    }
  }

  var LabState = {
    get: function (path) {
      if (!path) return state;
      var parts = String(path).split(".");
      var cur = state;
      for (var i = 0; i < parts.length; i += 1) {
        if (cur === null || cur === undefined) return undefined;
        cur = cur[parts[i]];
      }
      return cur;
    },
    set: function (patch, value) {
      if (typeof patch === "string") {
        var parts = patch.split(".");
        var top = parts[0];
        var obj = {};
        if (parts.length === 1) {
          obj[top] = value;
        } else {
          var base = isObj(state[top]) ? clone(state[top]) : {};
          var cur = base;
          for (var i = 1; i < parts.length - 1; i += 1) {
            if (!isObj(cur[parts[i]])) cur[parts[i]] = {};
            cur = cur[parts[i]];
          }
          cur[parts[parts.length - 1]] = value;
          obj[top] = base;
        }
        patch = obj;
      }
      if (!isObj(patch)) return state;
      var changed = [];
      Object.keys(patch).forEach(function (k) {
        if (DERIVED[k]) return;
        if (k === "tabs" && isObj(patch.tabs)) {
          state.tabs = Object.assign({}, state.tabs, patch.tabs);
          changed.push("tabs");
          return;
        }
        if (state[k] !== patch[k]) {
          state[k] = patch[k];
          changed.push(k);
        }
      });
      if (changed.indexOf("payload") >= 0) {
        var ev = evaluatePayload(state.payload);
        state.result = ev.result;
        state.resultError = ev.error;
        changed.push("result");
      }
      if (changed.length) notify(changed);
      return state;
    },
    subscribe: function (fn) {
      if (typeof fn !== "function") return function () {};
      subscribers.push(fn);
      return function () {
        var i = subscribers.indexOf(fn);
        if (i >= 0) subscribers.splice(i, 1);
      };
    },
    reset: function () {
      LabState.set({ payload: defaultPayload(), preset: null });
      return state;
    },
    defaultPayload: defaultPayload
  };

  /* ---------- LabUI 控件工厂 ---------- */
  var uidSeq = 0;
  function uid(prefix) { uidSeq += 1; return (prefix || "lab") + "-" + uidSeq; }
  function q(sel, root) { return hasDOM ? (root || doc).querySelector(sel) : null; }
  function qa(sel, root) { return hasDOM ? Array.prototype.slice.call((root || doc).querySelectorAll(sel)) : []; }

  function el(tag, attrs, children) {
    var node = doc.createElement(tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        var v = attrs[k];
        if (v === null || v === undefined || v === false) return;
        if (k === "class") node.className = v;
        else if (k === "text") node.textContent = v;
        else if (k.slice(0, 2) === "on" && typeof v === "function") node.addEventListener(k.slice(2), v);
        else node.setAttribute(k, v === true ? "" : String(v));
      });
    }
    appendChildren(node, children);
    return node;
  }
  function appendChildren(node, children) {
    if (children === null || children === undefined) return node;
    if (!Array.isArray(children)) children = [children];
    children.forEach(function (c) {
      if (c === null || c === undefined || c === false) return;
      node.appendChild(typeof c === "string" || typeof c === "number" ? doc.createTextNode(String(c)) : c);
    });
    return node;
  }
  function icon(name, cls) {
    var svg = doc.createElementNS(SVG_NS, "svg");
    svg.setAttribute("class", "ic" + (cls ? " " + cls : ""));
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("focusable", "false");
    var use = doc.createElementNS(SVG_NS, "use");
    use.setAttribute("href", "#i-" + name);
    svg.appendChild(use);
    return svg;
  }

  /* 五态徽章：填充 + 图标 + 标签；未测永不显示为 0 */
  function statusBadge(status, opts) {
    var o = opts || {};
    var s = normStatus(status);
    var meta = STATUS_META[s];
    var node = el(o.tag || "span", { class: "badge" + (o.className ? " " + o.className : ""), "data-status": s, title: o.title || null });
    node.appendChild(icon(meta.icon, "ic-sm"));
    node.appendChild(doc.createTextNode(o.label ? o.label + " · " + meta.label : meta.label));
    if (o.testId) node.setAttribute("data-test", o.testId);
    return node;
  }
  function setBadge(node, status, label) {
    var s = normStatus(status);
    node.setAttribute("data-status", s);
    node.textContent = "";
    node.appendChild(icon(STATUS_META[s].icon, "ic-sm"));
    node.appendChild(doc.createTextNode(label ? label + " · " + STATUS_META[s].label : STATUS_META[s].label));
  }

  function slider(o) {
    var id = uid("sl");
    var format = typeof o.format === "function" ? o.format : function (v) { return fmt(v, o.decimals === undefined ? 1 : o.decimals); };
    var input = el("input", { type: "range", id: id, min: o.min === undefined ? 0 : o.min, max: o.max === undefined ? 5 : o.max,
      step: o.step === undefined ? 0.5 : o.step, value: o.value === undefined ? 0 : o.value, "data-test": o.testId || null });
    var out = el("output", { for: id, class: "num" }, format(Number(input.value)));
    var wrap = el("div", { class: "ctl ctl-slider" }, [
      el("div", { class: "ctl-row" }, [el("label", { for: id }, o.label || ""), out]),
      input
    ]);
    input.addEventListener("input", function () {
      var v = Number(input.value);
      out.textContent = format(v);
      if (typeof o.onInput === "function") o.onInput(v);
    });
    wrap.input = input;
    wrap.getValue = function () { return Number(input.value); };
    wrap.setValue = function (v) { input.value = String(v); out.textContent = format(Number(input.value)); };
    return wrap;
  }

  function seg(o) {
    var options = (o.options || []).map(function (opt) { return typeof opt === "object" ? opt : { value: opt, label: String(opt) }; });
    var value = o.value === undefined && options.length ? options[0].value : o.value;
    var group = el("div", { class: "seg", role: "group", "aria-label": o.label || null, "data-test": o.testId || null });
    var buttons = options.map(function (opt) {
      var b = el("button", { type: "button", "aria-pressed": String(opt.value === value), "data-value": String(opt.value) },
        [opt.icon ? icon(opt.icon) : null, opt.label]);
      b.addEventListener("click", function () { wrap.setValue(opt.value, true); });
      group.appendChild(b);
      return b;
    });
    var wrap = el("div", { class: "ctl ctl-seg" }, [o.label ? el("span", { class: "ctl-label" }, o.label) : null, group]);
    wrap.getValue = function () { return value; };
    wrap.setValue = function (v, fire) {
      value = v;
      buttons.forEach(function (b, i) { b.setAttribute("aria-pressed", String(options[i].value === v)); });
      if (fire && typeof o.onChange === "function") o.onChange(v);
    };
    return wrap;
  }

  function toggle(o) {
    var checked = !!o.checked;
    var btn = el("button", { type: "button", class: "switch", role: "switch", "aria-checked": String(checked), "data-test": o.testId || null },
      [el("span", { class: "switch-track", "aria-hidden": "true" }), el("span", null, o.label || "")]);
    btn.addEventListener("click", function () { btn.setChecked(!checked, true); });
    btn.getChecked = function () { return checked; };
    btn.setChecked = function (v, fire) {
      checked = !!v;
      btn.setAttribute("aria-checked", String(checked));
      if (fire && typeof o.onChange === "function") o.onChange(checked);
    };
    return btn;
  }

  function card(o) {
    var c = el("section", { class: "card" + (o.className ? " " + o.className : ""), "data-test": o.testId || null });
    if (o.title || o.badge) {
      c.appendChild(el("div", { class: "card-head" }, [el("h2", null, o.title || ""), o.badge || null]));
    }
    if (o.subtitle) c.appendChild(el("p", { class: "card-sub" }, o.subtitle));
    if (o.body) appendChildren(c, o.body);
    if (o.actions && o.actions.length) c.appendChild(el("div", { class: "card-actions" }, o.actions));
    return c;
  }

  function table(o) {
    var cols = o.columns || [];
    var tbl = el("table", { class: "tbl", "data-test": o.testId || null });
    if (o.caption) tbl.appendChild(el("caption", null, o.caption));
    var thead = el("thead");
    var hr = el("tr");
    cols.forEach(function (c) { hr.appendChild(el("th", { scope: "col", class: c.align === "right" ? "num" : null }, c.label || c.key)); });
    thead.appendChild(hr);
    tbl.appendChild(thead);
    var tbody = el("tbody");
    (o.rows || []).forEach(function (row) {
      var tr = el("tr");
      cols.forEach(function (c) {
        var v = typeof c.render === "function" ? c.render(row) : row[c.key];
        if (typeof c.format === "function" && typeof c.render !== "function") v = c.format(v, row);
        var td = el("td", { class: c.align === "right" ? "num" : null });
        appendChildren(td, v === null || v === undefined ? "—" : v);
        tr.appendChild(td);
      });
      tbody.appendChild(tr);
    });
    tbl.appendChild(tbody);
    return el("div", { class: "tbl-wrap" }, tbl);
  }

  function copyText(text, btn) {
    function done(ok) {
      if (!btn) return;
      btn.setAttribute("data-copied", ok ? "true" : "false");
      var label = btn.querySelector("[data-label]");
      if (label) label.textContent = ok ? "已复制" : "请手动复制";
      setTimeout(function () {
        btn.removeAttribute("data-copied");
        if (label) label.textContent = "复制";
      }, 1200);
    }
    function fallback() {
      var ok = false;
      try {
        var ta = el("textarea", { readonly: true, style: "position:fixed;opacity:0" });
        ta.value = text;
        doc.body.appendChild(ta);
        ta.select();
        ok = doc.execCommand ? doc.execCommand("copy") : false;
        doc.body.removeChild(ta);
      } catch (e) { ok = false; }
      done(ok);
    }
    try {
      if (global.navigator && global.navigator.clipboard && global.isSecureContext) {
        global.navigator.clipboard.writeText(text).then(function () { done(true); }, fallback);
        return;
      }
    } catch (e) { /* 走降级路径 */ }
    fallback();
  }

  function copyBox(o) {
    var code = el("code", { "data-test": o.testId || null }, o.text || "");
    var btn = el("button", { type: "button", class: "btn", "aria-label": "复制" },
      [icon("copy"), el("span", { "data-label": "" }, "复制")]);
    btn.addEventListener("click", function () { copyText(code.textContent, btn); });
    var wrap = el("div", { class: "copybox" }, [o.label ? el("h3", null, o.label) : null, el("div", { class: "copybox-row" }, [code, btn])]);
    wrap.setText = function (t) { code.textContent = t; };
    return wrap;
  }

  var LabUI = {
    el: el, icon: icon, uid: uid, fmt: fmt,
    slider: slider, seg: seg, toggle: toggle, statusBadge: statusBadge, setBadge: setBadge,
    card: card, table: table, copyBox: copyBox, copyText: copyText,
    statusMeta: STATUS_META, statusKeys: STATUS_KEYS.slice(), platforms: PLATFORMS, tabs: TABS,
    onTick: function (fn) { return addHook(tickers, fn); },
    onRender: function (fn) { return addHook(renderers, fn); }
  };

  /* ---------- PlaytestTabs ---------- */
  var registry = {};
  var mounted = null;
  var booted = false;

  function normalizePresets(p) {
    var out = [];
    if (Array.isArray(p)) {
      p.forEach(function (it) { if (it && it.id) out.push({ id: String(it.id), label: it.label || it.id, def: it }); });
    } else if (isObj(p)) {
      Object.keys(p).forEach(function (k) { out.push({ id: k, label: (p[k] && p[k].label) || k, def: p[k] }); });
    }
    return out;
  }

  var PlaytestTabs = {
    ids: TAB_IDS.slice(),
    register: function (id, def) {
      if (TAB_IDS.indexOf(id) < 0) throw new Error("未知页签：" + id);
      registry[id] = isObj(def) ? def : {};
      if (booted) {
        if (state.tab === id) { mounted = null; mountTab(id); }
        renderPresets();
      }
      return registry[id];
    },
    get: function (id) { return registry[id] || null; },
    presets: function (id) { return normalizePresets(registry[id] && registry[id].presets); },
    active: function () { return state.tab; }
  };

  function panelEl(id) { return q('section[data-tab="' + id + '"]'); }
  function controlsEl(id) { return q('[data-controls="' + id + '"]'); }
  function tabBtn(id) { return q('[data-tab-btn="' + id + '"]'); }

  function makeCtx(id) {
    return {
      id: id, stage: panelEl(id), controls: controlsEl(id), state: LabState, ui: LabUI,
      charts: global.LabCharts || null, lab: api, rules: rules(), seed: state.seed
    };
  }

  function mountTab(id) {
    var def = registry[id];
    if (!def || mounted === id) return;
    var panel = panelEl(id);
    var ctl = controlsEl(id);
    if (panel) { panel.textContent = ""; panel.removeAttribute("data-placeholder"); }
    if (ctl) ctl.textContent = "";
    mounted = id;
    if (typeof def.mount === "function") def.mount(makeCtx(id));
    if (typeof def.onState === "function") def.onState(state, ["mount"]);
  }
  function unmountTab(id) {
    var def = registry[id];
    if (mounted !== id) return;
    mounted = null;
    if (def && typeof def.unmount === "function") def.unmount();
    var panel = panelEl(id);
    if (panel && def) panel.textContent = "";
  }

  function applyTabDom(id) {
    TAB_IDS.forEach(function (tid) {
      var on = tid === id;
      var b = tabBtn(tid);
      if (b) { b.setAttribute("aria-selected", String(on)); b.setAttribute("tabindex", on ? "0" : "-1"); }
      var p = panelEl(tid);
      if (p) { if (on) p.removeAttribute("hidden"); else p.setAttribute("hidden", ""); }
      var c = controlsEl(tid);
      if (c) { if (on) c.removeAttribute("hidden"); else c.setAttribute("hidden", ""); }
    });
    if (hasDOM) doc.documentElement.setAttribute("data-tab", id);
  }

  function setTab(id) {
    if (TAB_IDS.indexOf(id) < 0) return false;
    var prev = state.tab;
    if (prev !== id) unmountTab(prev);
    if (prev !== id) LabState.set({ tab: id });
    if (hasDOM) {
      applyTabDom(id);
      mountTab(id);
      renderPresets();
    }
    storeSet("tab", id);
    return true;
  }

  /* ---------- 预设 ---------- */
  var SHELL_PRESETS = {
    "default": { label: "恢复默认样例", apply: function () { LabState.set({ payload: defaultPayload() }); } }
  };
  var pendingPreset = null;

  function findPreset(id) {
    var order = [state.tab].concat(TAB_IDS.filter(function (t) { return t !== state.tab; }));
    for (var i = 0; i < order.length; i += 1) {
      var list = PlaytestTabs.presets(order[i]);
      for (var j = 0; j < list.length; j += 1) {
        if (list[j].id === id) return { tab: order[i], preset: list[j].def };
      }
    }
    if (SHELL_PRESETS[id]) return { tab: null, preset: SHELL_PRESETS[id] };
    return null;
  }

  function applyPreset(id) {
    var key = String(id || "");
    var hit = findPreset(key);
    if (!hit) { pendingPreset = key; return false; }
    pendingPreset = null;
    if (hit.tab && hit.tab !== state.tab) setTab(hit.tab);
    var p = hit.preset;
    var ctx = makeCtx(hit.tab || state.tab);
    if (typeof p === "function") p(ctx, api);
    else if (p && typeof p.apply === "function") p.apply(ctx, api);
    else if (p && isObj(p.patch)) LabState.set(p.patch);
    else if (isObj(p)) LabState.set(p);
    LabState.set({ preset: key === "default" ? null : key });
    renderPresets();
    renderNow();
    return true;
  }

  function renderPresets() {
    var host = q('[data-test="preset-list"]');
    if (!host) return;
    host.textContent = "";
    var list = PlaytestTabs.presets(state.tab);
    if (!list.length) host.appendChild(el("span", { class: "preset-empty" }, "本页签暂无预设"));
    list.concat([{ id: "default", label: SHELL_PRESETS["default"].label }]).forEach(function (pr) {
      host.appendChild(el("button", { type: "button", class: "btn", "data-preset": pr.id,
        "aria-pressed": String(state.preset === pr.id) }, [pr.id === "default" ? icon("replay") : null, pr.label]));
    });
  }

  /* ---------- 主题三态 ---------- */
  var mql = null;
  try { mql = hasDOM && global.matchMedia ? global.matchMedia("(prefers-color-scheme: light)") : null; } catch (e) { mql = null; }

  function resolvedTheme(choice) {
    if (choice === "light" || choice === "dark") return choice;
    return mql && mql.matches ? "light" : "dark";
  }
  function emitTheme() {
    if (!hasDOM) return;
    var detail = { theme: state.theme, resolved: resolvedTheme(state.theme) };
    try { doc.dispatchEvent(new global.CustomEvent("lab:themechange", { detail: detail })); } catch (e) { /* 忽略 */ }
  }
  function applyTheme(choice, persist) {
    var c = THEMES.indexOf(choice) >= 0 ? choice : "system";
    if (hasDOM) {
      var root = doc.documentElement;
      if (c === "system") root.removeAttribute("data-theme");
      else root.setAttribute("data-theme", c);
      root.setAttribute("data-resolved-theme", resolvedTheme(c));
      qa("[data-theme-choice]").forEach(function (b) { b.setAttribute("aria-pressed", String(b.getAttribute("data-theme-choice") === c)); });
    }
    if (persist) storeSet("theme", c);
    var changed = state.theme !== c;
    LabState.set({ theme: c });
    if (changed || persist !== undefined) emitTheme();
    return c;
  }
  function setTheme(choice) { return applyTheme(choice, true); }

  /* ---------- 时钟：rAF 驱动；录制模式只由 step() 推进 ---------- */
  var tickers = [];
  var renderers = [];
  var rafId = null;
  var lastTs = null;
  var acc = 0;

  function addHook(list, fn) {
    if (typeof fn !== "function") return function () {};
    list.push(fn);
    return function () { var i = list.indexOf(fn); if (i >= 0) list.splice(i, 1); };
  }
  function advance(n) {
    var count = Math.max(0, Math.floor(Number(n) || 0));
    var def = mounted ? registry[mounted] : null;
    for (var i = 0; i < count; i += 1) {
      frame += 1;
      for (var j = 0; j < tickers.length; j += 1) tickers[j](frame);
      if (def && typeof def.step === "function") def.step(1, frame);
    }
    if (count) {
      for (var k = 0; k < renderers.length; k += 1) renderers[k](frame);
      if (def && typeof def.render === "function") def.render(frame);
      bindText("frame", String(frame));
    }
    return frame;
  }
  function loop(ts) {
    rafId = null;
    if (state.record) return;
    if (lastTs === null) lastTs = ts;
    var dt = Math.min(0.25, Math.max(0, (ts - lastTs) / 1000));
    lastTs = ts;
    acc += dt * 60;
    var n = 0;
    while (acc >= 1 && n < 8) { acc -= 1; n += 1; }
    if (acc > 8) acc = 0;
    if (n) advance(n);
    startClock();
  }
  function startClock() {
    if (rafId !== null || state.record || !global.requestAnimationFrame) return;
    rafId = global.requestAnimationFrame(loop);
  }
  function stopClock() {
    if (rafId !== null && global.cancelAnimationFrame) global.cancelAnimationFrame(rafId);
    rafId = null;
    lastTs = null;
    acc = 0;
  }

  /* ---------- 判定栏 ---------- */
  function bindText(name, text) { qa('[data-bind="' + name + '"]').forEach(function (n) { n.textContent = text; }); }

  function cliCommand(platform, calibrated) {
    var cmd = "python -B tools/playtest_eval_cli.py gate metrics.json merged.json gate.json --config " + platformMeta(platform).config;
    if (calibrated) cmd += " --calibration calibration.yaml";
    if (platform === "steam_demo" || platform === "steam_release") cmd += " --steam-evidence steam.json";
    return cmd + " --findings findings.json";
  }

  function renderVerdict() {
    if (!hasDOM || !q('[data-test="verdict"]')) return;
    var res = state.result;
    var w = res && res.weighted;
    var big = q('[data-test="verdict-weighted"]');
    var total = w ? w.total_display : null;
    var empty = total === null || total === undefined;
    big.textContent = empty ? (res ? "未测" : "—") : fmt(total, 2);
    big.setAttribute("data-empty", String(empty));
    big.setAttribute("data-value", empty ? "" : String(total));

    var meta = q('[data-test="verdict-meta"]');
    meta.textContent = "";
    appendChildren(meta, ["已测权重均分 ", el("b", null, fmt(w && w.measured_avg_display, 2)),
      " · 旧十二维均分 ", el("b", null, fmt(w && w.legacy_equal_avg_display, 2))]);
    if (w && w.not_applicable && w.not_applicable.length) appendChildren(meta, [" · 不适用 ", el("b", null, w.not_applicable.join("、"))]);

    GROUPS.forEach(function (g) {
      var row = q('[data-test="group-' + g.key + '"]');
      if (!row) return;
      var v = w && w.groups_display ? w.groups_display[g.key] : null;
      var has = v !== null && v !== undefined && isFinite(Number(v));
      row.querySelector(".gbar-val").textContent = has ? fmt(v, 2) : "未测";
      row.querySelector(".gbar-fill").style.width = has ? Math.max(0, Math.min(100, Number(v) / 5 * 100)).toFixed(1) + "%" : "0%";
      row.setAttribute("data-value", has ? String(v) : "");
    });

    PLATFORMS.forEach(function (p) {
      var pill = q('[data-test="gate-' + p.key + '"]');
      if (!pill) return;
      var g = res && res.gates ? res.gates[p.key] : null;
      var st = normStatus(g ? g.status : "untested");
      pill.setAttribute("data-status", st);
      pill.setAttribute("aria-pressed", String(p.key === state.platform));
      pill.setAttribute("aria-label", p.label + "：" + STATUS_META[st].label);
      var stateEl = pill.querySelector(".pill-state");
      stateEl.textContent = "";
      stateEl.appendChild(icon(STATUS_META[st].icon, "ic-sm"));
      stateEl.appendChild(doc.createTextNode(STATUS_META[st].label));
    });

    var gate = res && res.gates ? res.gates[state.platform] : null;
    var ol = q('[data-test="blocking-reasons"]');
    ol.textContent = "";
    if (state.resultError) {
      ol.appendChild(el("li", { class: "none" }, "评分失败：" + state.resultError));
    } else if (!gate) {
      ol.appendChild(el("li", { class: "none" }, "评分内核未加载"));
    } else if (!gate.blocking_reasons || !gate.blocking_reasons.length) {
      ol.appendChild(el("li", { class: "none" }, gate.status === "pass" ? "无阻断原因：该档检查全部通过" : "无阻断原因记录"));
    } else {
      gate.blocking_reasons.slice(0, 3).forEach(function (r) {
        var map = (global.LabUI && global.LabUI.fieldLabels) || {};
        var s = String(r).replace(/[a-z][a-z0-9]*(?:\.[a-z0-9_]+|_[a-z0-9_]+)+/g, function (k) {
          if (map[k]) return map[k];
          var tail = k.split(".").pop();
          return map[tail] || k.split(".").map(function (x) { return map[x] || x.replace(/_/g, " "); }).join("·");
        }).replace(/_/g, " ");
        var li = el("li");
        s.split(/(未测)/g).forEach(function (t) {
          if (t) li.appendChild(t === "未测" ? el("span", { class: "v-untested" }, t) : doc.createTextNode(t));
        });
        ol.appendChild(li);
      });
    }
    bindText("platform-label", platformMeta(state.platform).label);

    var cal = q('[data-test="calibration-badge"]');
    var calibrated = !!(res && res.calibrated);
    cal.setAttribute("data-state", calibrated ? "calibrated" : "bot-capped");
    cal.textContent = "";
    cal.appendChild(icon(calibrated ? "human" : "lock", "ic-sm"));
    cal.appendChild(el("span", null, calibrated ? "已真人校准" : "Bot 封顶中"));
    cal.setAttribute("title", calibrated ? "主观维已按真人校准解锁" : "未经真人校准：D3 / D10 / D11A / D11B 最高 4.0");

    var cli = q('[data-test="cli-command"]');
    if (cli) cli.textContent = cliCommand(state.platform, calibrated);

    bindText("mini-weighted", empty ? (res ? "未测" : "—") : fmt(total, 2));
    var mini = q('[data-bind="mini-gate"]');
    if (mini) setBadge(mini, gate ? gate.status : "untested", platformMeta(state.platform).label);

    var sel = q("#ctl-platform");
    if (sel && sel.value !== state.platform) sel.value = state.platform;
  }

  function renderLegend() {
    var host = q('[data-test="badge-legend"]');
    if (!host) return;
    host.textContent = "";
    STATUS_KEYS.forEach(function (s) { host.appendChild(statusBadge(s, { testId: "badge-legend-" + s })); });
  }

  function renderBinds() {
    bindText("seed", String(state.seed));
    bindText("frame", String(frame));
    var seedInput = q("#ctl-seed");
    if (seedInput && doc.activeElement !== seedInput) seedInput.value = String(state.seed);
  }

  function renderNow() {
    renderVerdict();
    renderBinds();
    var def = mounted ? registry[mounted] : null;
    if (def && typeof def.render === "function") def.render(frame);
    return frame;
  }

  /* ---------- 公共动作 ---------- */
  function toSeed(n) {
    var v = Math.floor(Number(n));
    if (!isFinite(v)) return null;
    return v >>> 0;
  }
  function setSeed(n) {
    var v = toSeed(n);
    if (v === null) return state.seed;
    LabState.set({ seed: v });
    renderBinds();
    return v;
  }
  function setPlatform(key) {
    if (PLATFORM_KEYS.indexOf(key) < 0) return false;
    LabState.set({ platform: key });
    return true;
  }

  function gameText() {
    if (typeof global.render_game_to_text !== "function") return null;
    try { return String(global.render_game_to_text()); } catch (e) { return null; }
  }

  function verdictSummary() {
    var res = state.result;
    var gates = {};
    PLATFORM_KEYS.forEach(function (k) { gates[k] = res && res.gates && res.gates[k] ? res.gates[k].status : "untested"; });
    return {
      weighted: res && res.weighted ? res.weighted.total_display : null,
      measuredAvg: res && res.weighted ? res.weighted.measured_avg_display : null,
      calibrated: !!(res && res.calibrated),
      gates: gates,
      blocking: res && res.gates && res.gates[state.platform] ? (res.gates[state.platform].blocking_reasons || []).slice(0, 3) : []
    };
  }

  function getState() {
    return clone({
      tab: state.tab, theme: state.theme, resolvedTheme: resolvedTheme(state.theme), platform: state.platform,
      seed: state.seed, preset: state.preset, record: state.record, frame: frame,
      payload: state.payload, tabs: state.tabs, verdict: verdictSummary()
    });
  }

  function setState(patch) {
    if (!isObj(patch)) return getState();
    var rest = {};
    Object.keys(patch).forEach(function (k) {
      if (k === "tab") setTab(patch.tab);
      else if (k === "theme") setTheme(patch.theme);
      else if (k === "seed") setSeed(patch.seed);
      else if (k === "platform") setPlatform(patch.platform);
      else if (k === "frame" || DERIVED[k] || k === "verdict" || k === "resolvedTheme") { /* 只读字段 */ }
      else rest[k] = patch[k];
    });
    if (Object.keys(rest).length) LabState.set(rest);
    renderNow();
    return getState();
  }

  function score(payload) {
    if (!global.PlaytestCore) throw new Error("PlaytestCore 未加载");
    return global.PlaytestCore.evaluate(clone(payload), rules());
  }

  function stateHash() {
    return fnv1a(stableStringify({
      tab: state.tab, platform: state.platform, seed: state.seed, preset: state.preset, frame: frame,
      payload: state.payload, tabs: state.tabs, game: gameText()
    }));
  }

  function step(n) {
    advance(n === undefined ? 1 : n);
    renderNow();
    return frame;
  }

  var api = {
    version: VERSION,
    rulesVersion: String((rules() && rules().rules_version) || "1.2"),
    ready: false,
    tabs: TAB_IDS.slice(),
    platforms: PLATFORM_KEYS.slice(),
    setTab: setTab,
    setTheme: setTheme,
    applyPreset: applyPreset,
    setSeed: setSeed,
    setPlatform: setPlatform,
    step: step,
    getState: getState,
    setState: setState,
    score: score,
    stateHash: stateHash,
    renderNow: renderNow
  };

  /* ---------- URL 参数 ---------- */
  function readParams() {
    var out = {};
    var sp = null;
    try { sp = new global.URLSearchParams((global.location && global.location.search) || ""); } catch (e) { sp = null; }
    if (!sp) return out;
    var tab = sp.get("tab");
    if (tab && TAB_IDS.indexOf(tab) >= 0) out.tab = tab;
    var theme = sp.get("theme");
    if (theme && THEMES.indexOf(theme) >= 0) out.theme = theme;
    var preset = sp.get("preset");
    if (preset && /^[A-Za-z0-9_-]{1,48}$/.test(preset)) out.preset = preset;
    var seed = sp.get("seed");
    if (seed !== null && /^\d{1,10}$/.test(seed)) out.seed = toSeed(seed);
    var platform = sp.get("platform");
    if (platform && PLATFORM_KEYS.indexOf(platform) >= 0) out.platform = platform;
    if (sp.get("record") === "1") out.record = true;
    return out;
  }

  /* ---------- 事件绑定 ---------- */
  function isTypingTarget(t) {
    if (!t || !t.tagName) return false;
    if (t.isContentEditable) return true;
    var tag = t.tagName.toLowerCase();
    if (tag === "textarea" || tag === "select") return true;
    if (tag === "input") {
      var type = (t.getAttribute("type") || "text").toLowerCase();
      return ["button", "checkbox", "radio", "range", "color", "submit", "reset"].indexOf(type) < 0;
    }
    return false;
  }

  function wireDom() {
    qa("[data-tab-btn]").forEach(function (b) {
      b.addEventListener("click", function () { setTab(b.getAttribute("data-tab-btn")); });
      b.addEventListener("keydown", function (e) {
        var i = TAB_IDS.indexOf(b.getAttribute("data-tab-btn"));
        var next = null;
        if (e.key === "ArrowRight" || e.key === "ArrowDown") next = TAB_IDS[(i + 1) % TAB_IDS.length];
        else if (e.key === "ArrowLeft" || e.key === "ArrowUp") next = TAB_IDS[(i + TAB_IDS.length - 1) % TAB_IDS.length];
        else if (e.key === "Home") next = TAB_IDS[0];
        else if (e.key === "End") next = TAB_IDS[TAB_IDS.length - 1];
        if (next) { e.preventDefault(); setTab(next); var nb = tabBtn(next); if (nb) nb.focus(); }
      });
    });

    doc.addEventListener("keydown", function (e) {
      if (e.defaultPrevented || e.ctrlKey || e.metaKey || e.altKey) return;
      if (isTypingTarget(e.target)) return;
      if (typeof e.key === "string" && e.key.length === 1 && e.key >= "1" && e.key <= "9") {
        var id = TAB_IDS[Number(e.key) - 1];
        var fromTab = e.target && e.target.getAttribute && e.target.getAttribute("role") === "tab";
        setTab(id);
        if (fromTab) { var nb = tabBtn(id); if (nb) nb.focus(); }
        e.preventDefault();
      }
    });

    qa("[data-theme-choice]").forEach(function (b) {
      b.addEventListener("click", function () { setTheme(b.getAttribute("data-theme-choice")); });
    });
    if (mql) {
      var onScheme = function () {
        if (state.theme === "system") {
          doc.documentElement.setAttribute("data-resolved-theme", resolvedTheme("system"));
          emitTheme();
        }
      };
      if (typeof mql.addEventListener === "function") mql.addEventListener("change", onScheme);
      else if (typeof mql.addListener === "function") mql.addListener(onScheme);
    }

    var seedInput = q("#ctl-seed");
    if (seedInput) seedInput.addEventListener("change", function () { setSeed(seedInput.value); });
    var sel = q("#ctl-platform");
    if (sel) sel.addEventListener("change", function () { setPlatform(sel.value); });
    qa("[data-gate]").forEach(function (pill) {
      pill.addEventListener("click", function () { setPlatform(pill.getAttribute("data-gate")); });
    });
    var presetHost = q('[data-test="preset-list"]');
    if (presetHost) {
      presetHost.addEventListener("click", function (e) {
        var b = e.target && e.target.closest ? e.target.closest("[data-preset]") : null;
        if (b) applyPreset(b.getAttribute("data-preset"));
      });
    }
    qa("[data-copy-target]").forEach(function (b) {
      b.addEventListener("click", function () {
        var target = q('[data-test="' + b.getAttribute("data-copy-target") + '"]');
        if (target) copyText(target.textContent, b);
      });
    });
  }

  LabState.subscribe(function (s, changed) {
    if (!booted) return;
    if (changed.indexOf("result") >= 0 || changed.indexOf("platform") >= 0 || changed.indexOf("payload") >= 0) renderVerdict();
    if (changed.indexOf("seed") >= 0) renderBinds();
    var def = mounted ? registry[mounted] : null;
    if (def && typeof def.onState === "function") def.onState(s, changed);
  });

  /* ---------- 启动 ---------- */
  function boot() {
    if (booted) return;
    var params = readParams();
    var stored = { theme: storeGet("theme"), tab: storeGet("tab") };
    if (params.record) {
      state.record = true;
      doc.documentElement.classList.add("rec");
    }
    var themeChoice = params.theme || (THEMES.indexOf(stored.theme) >= 0 ? stored.theme : "system");
    applyTheme(themeChoice);
    state.seed = params.seed !== undefined ? params.seed : state.seed;
    state.platform = params.platform || state.platform;
    var ev = evaluatePayload(defaultPayload());
    state.payload = defaultPayload();
    state.result = ev.result;
    state.resultError = ev.error;

    wireDom();
    renderLegend();
    booted = true;
    var startTab = params.tab || (TAB_IDS.indexOf(stored.tab) >= 0 ? stored.tab : "arena");
    state.tab = startTab;
    applyTabDom(startTab);
    mountTab(startTab);
    renderPresets();
    if (params.preset) applyPreset(params.preset);
    if (pendingPreset) LabState.set({ preset: pendingPreset });
    renderNow();
    api.ready = true;
    try { doc.dispatchEvent(new global.CustomEvent("lab:ready", { detail: { version: VERSION } })); } catch (e) { /* 忽略 */ }
    startClock();
  }

  global.LabState = LabState;
  global.LabUI = LabUI;
  global.PlaytestTabs = PlaytestTabs;
  global.__PLAYTEST_LAB__ = api;

  if (hasDOM && doc.documentElement) {
    if (doc.readyState === "loading") doc.addEventListener("DOMContentLoaded", boot);
    else setTimeout(boot, 0);
  }
})(typeof window !== "undefined" ? window : globalThis);
