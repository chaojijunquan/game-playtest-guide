/* video_charts.js — 纯原生 SVG 图表：16×9 动静活跃热图 + 四轨逐帧同步波形（零依赖 / file:// 可用）。 */
(function (global) {
  "use strict";

  var doc = global.document;
  var SVG_NS = "http://www.w3.org/2000/svg";

  function svgEl(tag, attrs, text) {
    var n = doc.createElementNS(SVG_NS, tag);
    if (attrs) {
      Object.keys(attrs).forEach(function (k) {
        if (attrs[k] !== null && attrs[k] !== undefined) n.setAttribute(k, String(attrs[k]));
      });
    }
    if (text !== undefined && text !== null) n.textContent = String(text);
    return n;
  }

  function isLight() {
    var root = doc && doc.documentElement;
    return !!(root && root.getAttribute("data-resolved-theme") === "light");
  }

  function palette() {
    var light = isLight();
    return light
      ? {
          bg: "#f6f7fb",
          card: "#ffffff",
          grid: "#cbd5e8",
          ink: "#151a2e",
          muted: "#50607e",
          staticCell: "#d9dfec",
          lowCell: "#99c6d6",
          midCell: "#2496ad",
          highCell: "#6441b8",
          motion: "#086a80",
          flash: "#b47400",
          shake: "#6441b8",
          audio: "#1c7c41",
          danger: "#b3203a",
          hitBand: "rgba(180, 116, 0, 0.16)",
          warnBand: "rgba(179, 32, 58, 0.16)"
        }
      : {
          bg: "#0c0e1a",
          card: "#151a2e",
          grid: "#303a60",
          ink: "#f3f6ff",
          muted: "#9eb2d4",
          staticCell: "#202744",
          lowCell: "#23536d",
          midCell: "#3aa7b8",
          highCell: "#b794ff",
          motion: "#5ce1e6",
          flash: "#f5cc6a",
          shake: "#b794ff",
          audio: "#7ef29d",
          danger: "#ff6b7a",
          hitBand: "rgba(245, 204, 106, 0.18)",
          warnBand: "rgba(255, 107, 122, 0.18)"
        };
  }

  function cellFill(val, pal) {
    if (val < 0.08) return pal.staticCell;
    if (val < 0.35) return pal.lowCell;
    if (val < 0.68) return pal.midCell;
    return pal.highCell;
  }

  function emptyCard(host, testId, title, hint) {
    var pal = palette();
    host.textContent = "";
    var box = doc.createElement("div");
    box.setAttribute("data-test", testId);
    box.style.cssText = "border:2px dashed " + pal.grid + ";border-radius:8px;background:" + pal.card + ";padding:22px 16px;text-align:center";
    var t = doc.createElement("div");
    t.style.cssText = "font-weight:700;color:" + pal.ink + ";font-size:13px;margin-bottom:6px";
    t.textContent = title;
    var h = doc.createElement("div");
    h.style.cssText = "color:" + pal.muted + ";font-size:12px";
    h.textContent = hint;
    box.appendChild(t);
    box.appendChild(h);
    host.appendChild(box);
  }

  function renderHeatmap(host, grid, opts) {
    if (!host || !doc) return;
    if (!Array.isArray(grid) || grid.length !== 9) {
      emptyCard(host, "video-heatmap-empty", "未提供 16×9 空间热图数据",
        "video-score.json 仅含分数卡；请导入带 grid_16x9 实测网格的 video-probe.json。");
      return;
    }
    var o = opts || {};
    var pal = palette();
    var rows = grid;
    var staticRatio = Number(o.staticRatio || 0);
    var genreLimit = Number(o.genreLimit || 0.4);
    var genreLabel = o.genreLabel || "action";
    var capped = !!o.a4Capped;

    var W = 640, H = 310;
    var padX = 24, padTop = 34, cellW = 36, cellH = 24, gap = 1;
    var svg = svgEl("svg", {
      viewBox: "0 0 " + W + " " + H,
      role: "img",
      "aria-label": "16x9 画面动静活跃热图",
      style: "width:100%;height:auto;display:block;border-radius:8px;background:" + pal.card
    });

    svg.appendChild(svgEl("text", {
      x: padX, y: 20, fill: pal.ink, "font-size": 12, "font-weight": 700
    }, "16×9 空间网格（144 格）· 静止占比 " + (staticRatio * 100).toFixed(1) + "% · " + genreLabel + " 参考线 ≤" + Math.round(genreLimit * 100) + "%"));

    var tagX = W - padX;
    svg.appendChild(svgEl("text", {
      x: tagX, y: 20, fill: capped ? pal.danger : pal.audio, "font-size": 12, "font-weight": 700, "text-anchor": "end"
    }, capped ? "触发 A4 3.0 封顶" : (o.exempt ? "品类豁免防误杀" : "活跃度达标")));

    var staticCnt = 0;
    for (var r = 0; r < 9; r += 1) {
      var rowArr = Array.isArray(rows[r]) ? rows[r] : [];
      for (var c = 0; c < 16; c += 1) {
        var v = Number(rowArr[c] || 0);
        if (v < 0.08) staticCnt += 1;
        var x = padX + c * (cellW + gap);
        var y = padTop + r * (cellH + gap);
        var rect = svgEl("rect", {
          x: x, y: y, width: cellW, height: cellH, rx: 3,
          fill: cellFill(v, pal), stroke: pal.grid, "stroke-width": 0.75,
          "data-cell": r + "-" + c, "data-activity": v.toFixed(2)
        });
        rect.appendChild(svgEl("title", null, "格 (" + (c + 1) + "," + (r + 1) + ") 活跃度 " + Math.round(v * 100) + "%"));
        svg.appendChild(rect);
      }
    }

    // Bottom threshold bar & legend
    var barY = padTop + 9 * (cellH + gap) + 14;
    var barW = 16 * (cellW + gap) - gap;
    svg.appendChild(svgEl("rect", { x: padX, y: barY, width: barW, height: 10, rx: 5, fill: pal.grid }));
    svg.appendChild(svgEl("rect", {
      x: padX, y: barY, width: Math.max(4, Math.min(barW, barW * staticRatio)), height: 10, rx: 5,
      fill: capped ? pal.danger : pal.motion
    }));
    var limX = padX + Math.max(0, Math.min(barW, barW * genreLimit));
    svg.appendChild(svgEl("line", {
      x1: limX, y1: barY - 4, x2: limX, y2: barY + 14, stroke: pal.flash, "stroke-width": 2.5
    }));

    var legY = barY + 28;
    var items = [
      { c: pal.staticCell, t: "静态 (<8%) " + staticCnt + "格" },
      { c: pal.lowCell, t: "微动" },
      { c: pal.midCell, t: "中活跃" },
      { c: pal.highCell, t: "高活跃" }
    ];
    var lx = padX;
    items.forEach(function (it) {
      svg.appendChild(svgEl("rect", { x: lx, y: legY - 9, width: 12, height: 10, rx: 2, fill: it.c, stroke: pal.grid, "stroke-width": 0.8 }));
      svg.appendChild(svgEl("text", { x: lx + 16, y: legY, fill: pal.muted, "font-size": 11 }, it.t));
      lx += it.t.length * 10 + 36;
    });

    host.textContent = "";
    host.appendChild(svg);
  }

  function buildPath(series, x0, yBottom, w, h, maxVal) {
    var n = series.length;
    if (!n) return "M " + x0 + " " + yBottom;
    var denom = maxVal > 0 ? maxVal : 1;
    var step = n > 1 ? w / (n - 1) : 0;
    var parts = [];
    for (var i = 0; i < n; i += 1) {
      var v = Math.max(0, Math.min(1, Number(series[i] || 0) / denom));
      var px = (x0 + i * step).toFixed(1);
      var py = (yBottom - v * h).toFixed(1);
      parts.push((i === 0 ? "M " : "L ") + px + " " + py);
    }
    return parts.join(" ");
  }

  function renderWaveforms(host, timeline, opts) {
    if (!host || !doc) return;
    if (!timeline || !Array.isArray(timeline.motion)) {
      emptyCard(host, "video-waveforms-empty", "未提供逐帧四轨时间序列",
        "请同时导入含时间序列的 video-probe.json 后再查看波形与事件标记；此处绝不渲染伪造波形。");
      return;
    }
    var o = opts || {};
    var pal = palette();
    var tl = timeline;
    var motion = Array.isArray(tl.motion) ? tl.motion : [0, 0];
    var flash = Array.isArray(tl.flash) ? tl.flash : [0, 0];
    var shake = Array.isArray(tl.shake) ? tl.shake : [0, 0];
    var audio = Array.isArray(tl.audio) ? tl.audio : [0, 0];
    var n = Math.max(motion.length, flash.length, shake.length, audio.length, 2);
    var hasAudio = o.hasAudio !== false;
    var markers = Array.isArray(o.markers) ? o.markers : [];
    var bands = Array.isArray(o.bands) ? o.bands : [];

    var W = 680, H = 312;
    var left = 112, right = 18, plotW = W - left - right;
    var topStart = 26, rowH = 66, plotH = 44;

    var svg = svgEl("svg", {
      viewBox: "0 0 " + W + " " + H,
      role: "img",
      "aria-label": "四轨逐帧同步波形图",
      style: "width:100%;height:auto;display:block;border-radius:8px;background:" + pal.card
    });

    svg.appendChild(svgEl("text", {
      x: 14, y: 17, fill: pal.ink, "font-size": 12, "font-weight": 700
    }, "四轨逐帧同步波形（共 " + n + " 采样点 · " + (o.fps ? o.fps + "fps" : "fps 未标注") + "）"));

    // Highlight bands (hitstop / freeze / flash danger)
    bands.forEach(function (b) {
      var bx0 = left + (Math.max(0, b.start) / Math.max(1, n - 1)) * plotW;
      var bx1 = left + (Math.min(n - 1, b.end) / Math.max(1, n - 1)) * plotW;
      svg.appendChild(svgEl("rect", {
        x: bx0.toFixed(1), y: topStart, width: Math.max(4, bx1 - bx0).toFixed(1), height: rowH * 4 - 8,
        fill: b.kind === "danger" ? pal.warnBand : pal.hitBand
      }));
    });

    var tracks = [
      { key: "motion", label: "① 运动强度", data: motion, color: pal.motion, max: 1.0, unit: "" },
      { key: "flash", label: "② 闪白覆盖", data: flash, color: pal.flash, max: 1.0, unit: "%" },
      { key: "shake", label: "③ 震屏位移", data: shake, color: pal.shake, max: Math.max(10, Math.max.apply(null, shake.concat([1]))), unit: "px" },
      { key: "audio", label: "④ 音频瞬态", data: hasAudio ? audio : audio.map(function () { return 0; }), color: hasAudio ? pal.audio : pal.muted, max: 1.0, unit: "" }
    ];

    tracks.forEach(function (tr, idx) {
      var yTop = topStart + idx * rowH;
      var yBot = yTop + plotH + 6;
      svg.appendChild(svgEl("rect", {
        x: left, y: yTop, width: plotW, height: plotH + 10, rx: 4,
        fill: pal.bg, stroke: pal.grid, "stroke-width": 1
      }));
      svg.appendChild(svgEl("text", {
        x: 14, y: yTop + 22, fill: pal.ink, "font-size": 12, "font-weight": 700
      }, tr.label));

      var peak = Math.max.apply(null, tr.data.concat([0]));
      var peakTxt = tr.key === "audio" && !hasAudio
        ? "无声轨"
        : (tr.unit === "%" ? Math.round(peak * 100) + "%" : (tr.unit === "px" ? peak.toFixed(0) + "px" : peak.toFixed(2)));
      svg.appendChild(svgEl("text", {
        x: 14, y: yTop + 39, fill: pal.muted, "font-size": 11
      }, "峰值 " + peakTxt));

      var d = buildPath(tr.data, left + 2, yBot, plotW - 4, plotH, tr.max);
      svg.appendChild(svgEl("path", {
        d: d, fill: "none", stroke: tr.color, "stroke-width": 2,
        "stroke-dasharray": (tr.key === "audio" && !hasAudio) ? "5 4" : null,
        "data-track": tr.key
      }));

      if (tr.key === "audio" && !hasAudio) {
        svg.appendChild(svgEl("text", {
          x: left + plotW / 2, y: yTop + 30, fill: pal.muted, "font-size": 12, "font-weight": 700, "text-anchor": "middle"
        }, "无声轨 · M6 / E5 记为未测 (untested)"));
      }
    });

    // Event markers (H1/H2/H3 / WCAG flash / Freeze)
    markers.forEach(function (m) {
      var mx = left + (Math.max(0, Math.min(n - 1, m.idx)) / Math.max(1, n - 1)) * plotW;
      var col = m.danger ? pal.danger : pal.flash;
      svg.appendChild(svgEl("line", {
        x1: mx.toFixed(1), y1: topStart, x2: mx.toFixed(1), y2: topStart + rowH * 4 - 8,
        stroke: col, "stroke-width": 1.3, "stroke-dasharray": "3 3"
      }));
      svg.appendChild(svgEl("text", {
        x: Math.min(W - 36, mx + 3).toFixed(1), y: topStart + 11, fill: col, "font-size": 10, "font-weight": 700
      }, m.label || ""));
    });

    host.textContent = "";
    host.appendChild(svg);
  }

  function makeGrid(mode) {
    var g = [], r, c;
    for (r = 0; r < 9; r += 1) {
      var row = [];
      for (c = 0; c < 16; c += 1) {
        if (mode === "static_card_board") {
          row.push((r >= 3 && r <= 5 && c >= 5 && c <= 10) ? (0.55 + ((r + c) % 3) * 0.14) : 0.02);
        } else if (mode === "flash_overexpose") {
          row.push(r === 0 ? 0.05 : 0.78);
        } else if (mode === "puppet_2fps_silent") {
          row.push(r === 0 ? 0.02 : ((c % 4 === 0) ? 0.04 : 0.30));
        } else {
          row.push(r === 0 ? 0.02 : (0.48 + ((r * 3 + c * 5) % 5) * 0.10));
        }
      }
      g.push(row);
    }
    return g;
  }

  function makeTimeline(preset) {
    var N = 60, m = [], f = [], s = [], a = [], i;
    for (i = 0; i < N; i += 1) {
      if (preset === "hitfeel_combat") {
        var hit = (i === 10 || i === 11) || (i >= 28 && i <= 30) || (i >= 46 && i <= 49);
        m.push(hit ? 0.08 : 0.62 + Math.sin(i * 0.4) * 0.08);
        f.push(i === 10 ? 0.04 : (i === 28 ? 0.07 : (i === 46 ? 0.12 : 0)));
        s.push(i === 10 ? 3 : (i === 28 ? 11 : (i === 29 ? 6 : (i === 46 ? 20 : (i === 47 ? 13 : (i === 48 ? 7 : 0))))));
        a.push(i === 10 ? 0.25 : (i === 28 ? 0.55 : (i === 46 ? 0.88 : 0.04)));
      } else if (preset === "static_card_board") {
        m.push((i % 20) < 10 ? 0.34 : 0.08);
        f.push(i === 5 || i === 25 || i === 45 ? 0.03 : 0);
        s.push(0);
        a.push(i === 5 || i === 25 || i === 45 ? 0.32 : 0.03);
      } else if (preset === "flash_overexpose") {
        var fl = i === 6 || i === 12 || i === 18 || i === 24 || i === 30 || i === 36;
        m.push(fl ? 0.92 : 0.45);
        f.push(fl ? 0.96 : 0.02);
        s.push(fl ? 4 : 0);
        a.push(fl ? 0.72 : 0.08);
      } else if (preset === "freeze_stutter") {
        var frz = (i >= 16 && i <= 31) || (i >= 32 && i <= 34);
        m.push(frz ? 0 : 0.58);
        f.push(0);
        s.push(0);
        a.push(frz ? 0 : 0.30);
      } else {
        m.push(i % 15 === 0 ? 0.72 : 0);
        f.push(0);
        s.push(0);
        a.push(0);
      }
    }
    return { motion: m, flash: f, shake: s, audio: a };
  }

  // Offline demo probe fixtures (visual demo data, same family as makeGrid/makeTimeline).
  function mkHit(flash, hsF, shake, kb) {
    return { flash_peak_bright: flash, hitstop_frames: hsF, shake_peak_mag: shake, shake_decay_envelope: shake > 0, knockback_delta_px: kb };
  }
  function mkA(over) {
    return Object.assign({ freeze_run_max_ms: 0, freeze_events_per_min: 0, black_frame_count: 0, black_frame_ratio: 0, drop_cadence_ratio: 0.02, effective_fps: 60, stepped_anim_ratio: 0.02, stutter_events: [], hard_cut_black_flashes: 0, hud_edge_stability: 1, camera_jitter_score: 1, flashes_per_sec_max: 0, overexposed_area_p95: 0, vfx_burst_count: 0, vfx_peak_coverage: 0, static_area_ratio: 0.1, audio: { has_audio: true, active_audio_ratio: 0.4, clipping_ratio: 0 } }, over);
  }
  function mkB(over) {
    return Object.assign({ hit_events: [], max_hitstop_ms: 0, hitstop_rolling_max_ms_per_s: 0, av_sync_abs_max_frames: 0, tier_spread: {} }, over);
  }

  var SAMPLES = {
    hitfeel_combat: {
      id: "hitfeel_combat", label: "三档打击感（60fps）", defaultGenre: "action",
      markers: [{ idx: 10, label: "H1 轻2f" }, { idx: 28, label: "H2 中4f" }, { idx: 46, label: "H3 重6f" }],
      bands: [{ start: 10, end: 11 }, { start: 28, end: 30 }, { start: 46, end: 49 }],
      probe: { fps: 60, metadata: { path: "synthetic://hitfeel_combat.mp4" },
        track_a: mkA({ vfx_burst_count: 3, vfx_peak_coverage: 0.11, static_area_ratio: 0.111, camera_jitter_score: 0.96, audio: { has_audio: true, active_audio_ratio: 0.48, clipping_ratio: 0 } }),
        track_b: mkB({ hit_events: [mkHit(0.04, 2, 3, 2), mkHit(0.07, 4, 11, 6.5), mkHit(0.12, 6, 20, 11)], max_hitstop_ms: 100, hitstop_rolling_max_ms_per_s: 166.7, tier_spread: { flash_ratio_span: 0.08, hitstop_ms_span: 66.7, shake_mag_span: 17, audio_rms_span: 0.6 } }) }
    },
    static_card_board: {
      id: "static_card_board", label: "静态棋盘/卡牌（30fps）", defaultGenre: "card-rpg",
      markers: [{ idx: 5, label: "出牌1" }, { idx: 25, label: "出牌2" }, { idx: 45, label: "出牌3" }], bands: [],
      probe: { fps: 30, metadata: { path: "synthetic://static_card_board.mp4" },
        track_a: mkA({ freeze_run_max_ms: 67, effective_fps: 18, stepped_anim_ratio: 0.18, drop_cadence_ratio: 0.18, camera_jitter_score: 0.98, vfx_burst_count: 2, vfx_peak_coverage: 0.08, static_area_ratio: 0.74, audio: { has_audio: true, active_audio_ratio: 0.35, clipping_ratio: 0 } }),
        track_b: mkB({ hit_events: [mkHit(0.03, 0, 0, 0), mkHit(0.03, 0, 0, 0)], tier_spread: { audio_rms_span: 0.1 } }) }
    },
    flash_overexpose: {
      id: "flash_overexpose", label: "WCAG 频闪过曝红线", defaultGenre: "action",
      markers: [{ idx: 6, label: "闪1", danger: true }, { idx: 18, label: "闪3", danger: true }, { idx: 36, label: "闪6(超WCAG)", danger: true }],
      bands: [{ start: 6, end: 37, kind: "danger" }],
      probe: { fps: 60, metadata: { path: "synthetic://flash_overexpose.mp4" },
        track_a: mkA({ freeze_run_max_ms: 17, effective_fps: 57, hud_edge_stability: 0.95, camera_jitter_score: 0.9, flashes_per_sec_max: 6, overexposed_area_p95: 0.95, vfx_burst_count: 6, vfx_peak_coverage: 0.96, static_area_ratio: 0.12, audio: { has_audio: true, active_audio_ratio: 0.5, clipping_ratio: 0 } }),
        track_b: mkB({ hit_events: [mkHit(0.9, 2, 4, 2), mkHit(0.9, 2, 4, 2), mkHit(0.9, 2, 4, 2), mkHit(0.9, 2, 4, 2), mkHit(0.9, 2, 4, 2), mkHit(0.9, 2, 4, 2)], max_hitstop_ms: 83, hitstop_rolling_max_ms_per_s: 360, tier_spread: { audio_rms_span: 0.3 } }) }
    },
    freeze_stutter: {
      id: "freeze_stutter", label: "500ms 冻帧 + 3帧黑屏", defaultGenre: "action",
      markers: [{ idx: 16, label: "冻帧500ms", danger: true }, { idx: 32, label: "黑屏3f", danger: true }],
      bands: [{ start: 16, end: 34, kind: "danger" }],
      probe: { fps: 60, metadata: { path: "synthetic://freeze_stutter.mp4" },
        track_a: mkA({ freeze_run_max_ms: 500, freeze_events_per_min: 1.2, black_frame_count: 3, black_frame_ratio: 0.025, drop_cadence_ratio: 0.25, effective_fps: 43.5, stepped_anim_ratio: 0.25, stutter_events: [1], hud_edge_stability: 0.96, camera_jitter_score: 0.92, flashes_per_sec_max: 1, static_area_ratio: 0.14, audio: { has_audio: true, active_audio_ratio: 0.32, clipping_ratio: 0 } }),
        track_b: mkB({ hit_events: [mkHit(0.05, 0, 0, 0)], av_sync_abs_max_frames: 2 }) }
    },
    puppet_2fps_silent: {
      id: "puppet_2fps_silent", label: "2fps 木偶步进 + 无声轨", defaultGenre: "action",
      markers: [{ idx: 15, label: "跳步1" }, { idx: 30, label: "跳步2" }, { idx: 45, label: "跳步3" }], bands: [],
      probe: { fps: 60, metadata: { path: "synthetic://puppet_2fps_silent.mp4" },
        track_a: mkA({ freeze_run_max_ms: 483, freeze_events_per_min: 2, drop_cadence_ratio: 0.3, effective_fps: 2, stepped_anim_ratio: 0.97, stutter_events: [1], camera_jitter_score: 0.95, static_area_ratio: 0.23, audio: { has_audio: false, active_audio_ratio: 0, clipping_ratio: 0 } }),
        track_b: mkB({ hit_events: [mkHit(0, 0, 0, 0), mkHit(0, 0, 0, 0)], av_sync_abs_max_frames: null }) }
    }
  };

  function injectVideoTabStyle(UI, doc) {
    if (!doc || injectVideoTabStyle.done) return;
    injectVideoTabStyle.done = true;
    doc.head.appendChild(UI.el("style", null,
      ".vd-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}" +
      ".vd-kpi{background:var(--panel2);border:2px solid var(--line);border-radius:8px;padding:10px 12px}" +
      ".vd-kpi-num{font:800 22px/1.15 var(--font-mono);font-variant-numeric:tabular-nums}" +
      ".vd-kpi-lbl{font-size:12px;color:var(--muted);margin-bottom:4px}" +
      ".vd-draft{background:var(--panel2);border:2px solid var(--line);border-radius:8px;padding:8px 10px;display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-bottom:6px;font-size:13px}" +
      ".vd-fb{margin-top:8px;font-size:12px;color:var(--play-ink);font-weight:700}"
    ));
  }

  global.VideoCharts = {
    demoSamples: SAMPLES,
    injectVideoTabStyle: injectVideoTabStyle,
    makeGrid: makeGrid,
    makeTimeline: makeTimeline,
    renderHeatmap: renderHeatmap,
    renderWaveforms: renderWaveforms
  };
})(typeof window !== "undefined" ? window : globalThis);
