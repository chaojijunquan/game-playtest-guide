#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Dual-track dynamic (M1-M6) & hit-feel (E1-E8) scoring engine with Scheme A evidence patch.

Implements Seam 3 (DynamicScorer) for playtest_eval v1.1:
- Single-source-of-truth weights, genre profiles, caps, and redlines loaded from
  `data/playtest-rules.v1.2.json` via `playtest_eval.schema.load_rules_json()`.
- Track A: Cross-genre M1-M6 scorecard (25/20/20/15/10/10) with 4-genre adaptation
  (`action`, `card-rpg`, `management`, `puzzle`) and honest `untested` renormalization when silent.
- Track B: Action/combat E1-E8 scorecard following `round_to_half(0.5*avg(E1..E5) + 0.3*E7 + 0.2*E8)`
  with `E6` strictly independent, single-sample 3.5 cap, AI 4.5 cap, and Scheme A D3 4.0 Bot cap.
- Safety & hit-feel redline finding drafts (`P0`/`P1`/`P2`/`B`) and Scheme A `evidence_patch`.

Pure Python 3.9+ standard library (zero third-party dependencies).
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from playtest_eval import schema
from playtest_eval import video_io


SCHEMA_VERSION: str = "1.1"
VALID_GENRES: Tuple[str, ...] = ("action", "card-rpg", "management", "puzzle")

# Required visual observation groups per dynamic metric (R2-P1-2): every group must have at
# least one field present in track_a; otherwise the metric is honestly `untested`/None and
# must NEVER fall back to a default 0-defect / 5.0-full-marks reading.
_M_REQUIRED_OBS: Dict[str, Tuple[Tuple[str, ...], ...]] = {
    "M1": (("freeze_run_max_ms", "max_freeze_sec"), ("effective_fps", "black_frame_count")),
    "M2": (("motion_score_p50", "motion_smoothness", "effective_fps"), ("stepped_anim_ratio",)),
    "M3": (("flashes_per_sec_max",), ("overexposed_area_p95",)),
    "M4": (("static_area_ratio",),),
    "M5": (("hud_edge_stability", "hud_stability_score", "camera_jitter_score", "camera_jitter_p95"),),
}

_CORE_VISUAL_OBS_KEYS: Tuple[str, ...] = tuple(
    sorted({k for groups in _M_REQUIRED_OBS.values() for group in groups for k in group})
)


def _has_valid_numeric_obs(mapping: Mapping[str, Any], key: str) -> bool:
    """True only when `key` exists with a genuine finite numeric observation.

    Explicit null, booleans, strings, NaN/inf and containers are all invalid;
    genuine measured zeros (0 / 0.0) remain valid observations.
    """
    if key not in mapping:
        return False
    val = mapping.get(key)
    if val is None or isinstance(val, bool) or not isinstance(val, (int, float)):
        return False
    return math.isfinite(float(val))


def _missing_required_obs(ta: Mapping[str, Any], metric_key: str) -> List[str]:
    missing: List[str] = []
    for group in _M_REQUIRED_OBS.get(metric_key, ()):
        if not any(_has_valid_numeric_obs(ta, k) for k in group):
            missing.append("/".join(group))
    return missing


class InvalidProbeInputError(video_io.InvalidMediaError):
    """Raised when video-score receives an empty or structurally invalid video-probe payload."""


def _validate_probe_input(probe: Any) -> None:
    if not isinstance(probe, Mapping) or not probe:
        raise InvalidProbeInputError(
            "Invalid video-probe input: payload is empty or not a JSON object (exit code 2)."
        )
    ta = probe.get("track_a")
    if not isinstance(ta, Mapping) or not ta:
        raise InvalidProbeInputError(
            "Invalid video-probe input: missing non-empty 'track_a' observations (cannot default to passed)."
        )
    raw_fc = probe.get("frame_count")
    if not isinstance(raw_fc, (int, float)) or isinstance(raw_fc, bool) or int(raw_fc) <= 0:
        raise InvalidProbeInputError(
            f"Invalid video-probe input: 'frame_count' must be > 0, got {raw_fc!r}."
        )
    raw_fps = probe.get("fps")
    eff_fps = ta.get("effective_fps")
    has_valid_fps = (
        (isinstance(raw_fps, (int, float)) and not isinstance(raw_fps, bool) and float(raw_fps) > 0.0)
        or (isinstance(eff_fps, (int, float)) and not isinstance(eff_fps, bool) and float(eff_fps) > 0.0)
    )
    if not has_valid_fps:
        raise InvalidProbeInputError(
            "Invalid video-probe input: missing positive 'fps' / 'track_a.effective_fps'."
        )
    if not any(_has_valid_numeric_obs(ta, k) for k in _CORE_VISUAL_OBS_KEYS):
        raise InvalidProbeInputError(
            "Invalid video-probe input: 'track_a' carries no valid core visual observations (M1-M5); "
            "null/invalid placeholders, fps/frame_count/audio metadata alone can never be scored or passed (exit code 2)."
        )


def _classify_freeze_fault(
    ta: Mapping[str, Any],
    g_prof: Mapping[str, Any],
    redlines: Mapping[str, Any],
) -> Tuple[bool, bool, bool]:
    """Return (freeze_fault, black_fault, still_screen_exempt) for P1-4 anti-false-positive handling."""
    freeze_ms = float(ta.get("freeze_run_max_ms") or (float(ta.get("max_freeze_sec") or 0.0) * 1000.0))
    black_cnt = int(ta.get("black_frame_count") or 0)
    black_ratio = float(ta.get("black_frame_ratio") or 0.0)
    freeze_fail_ms = float(redlines["freeze_fail_ms"])
    freeze_warn_ms = float(redlines["freeze_warn_ms"])
    black_fail_ratio = float(redlines["black_frame_ratio_fail"])
    windowed_only = bool(g_prof.get("windowed_anim_only", False))
    active_ratio = float(ta.get("active_frame_ratio") if ta.get("active_frame_ratio") is not None else 1.0)
    still_cand = bool(ta.get("still_screen_candidate")) or (
        black_cnt == 0 and active_ratio < 0.02 and freeze_ms >= freeze_warn_ms
    )
    still_exempt = bool(windowed_only and black_cnt == 0 and still_cand)
    black_fault = bool(black_ratio > black_fail_ratio)
    freeze_fault = bool(freeze_ms >= freeze_fail_ms and not still_exempt)
    return freeze_fault, black_fault, still_exempt


def _resolve_hitstop_budget(
    probe: Mapping[str, Any],
    overrides: Mapping[str, Any],
    h_red: Mapping[str, Any],
) -> Tuple[bool, Optional[float], str]:
    """Return (has_valid_budget_decl, declared_limit_ms, reason) for P2-4 single-hit exemption.

    R2-P2-4: the >120ms single-hit exemption requires ALL THREE elements simultaneously:
    1) hitstop_budget_declared is strictly boolean True (never False/None/truthy non-bool);
    2) hitstop_budget_ms is an explicitly provided positive finite number (never auto-filled
       from the rolling 300ms/s cap);
    3) hitstop_budget_reason is a non-empty string.
    """
    cfg = probe.get("config") if isinstance(probe.get("config"), Mapping) else {}
    if "hitstop_budget_declared" in overrides:
        raw_decl = overrides.get("hitstop_budget_declared")
    else:
        raw_decl = cfg.get("hitstop_budget_declared")
    declared_flag = raw_decl is True
    raw_ms = overrides.get("hitstop_budget_ms")
    if raw_ms is None:
        raw_ms = cfg.get("hitstop_budget_ms")
    budget_ms: Optional[float] = None
    if isinstance(raw_ms, (int, float)) and not isinstance(raw_ms, bool):
        ms_val = float(raw_ms)
        if math.isfinite(ms_val) and ms_val > 0.0:
            budget_ms = ms_val
    reason = str(
        overrides.get("hitstop_budget_reason")
        or overrides.get("hitstop_budget_note")
        or cfg.get("hitstop_budget_reason")
        or cfg.get("hitstop_budget_note")
        or ""
    ).strip()
    valid = bool(declared_flag and budget_ms is not None and reason)
    return valid, budget_ms, reason


def _clamp(val: float, lo: float, hi: float) -> float:
    if val < lo:
        return lo
    if val > hi:
        return hi
    return val


def _score_step(val: float, lo: float = 0.0, hi: float = 5.0) -> float:
    clamped = _clamp(val, lo, hi)
    rounded = schema.round_to_half(clamped)
    return float(rounded) if rounded is not None else 0.0


def _normalize_genre(raw: Optional[str]) -> str:
    text = (raw or "action").strip().lower()
    if text in VALID_GENRES:
        return text
    if text in ("card", "rpg", "turnbased", "turn-based"):
        return "card-rpg"
    if text in ("sim", "tycoon", "strategy", "idle"):
        return "management"
    if text in ("casual", "match3", "logic"):
        return "puzzle"
    return "action"


def _resolve_hit_feel_mode(
    genre: str,
    hit_feel_flag: Optional[str],
    genre_modes: Mapping[str, str],
) -> Tuple[bool, str]:
    flag = (hit_feel_flag or "auto").strip().lower()
    if flag == "off":
        return False, "off"
    if flag == "on":
        return True, "full"
    mode = str(genre_modes.get(genre, "full"))
    if mode in ("not_applicable", "off"):
        return False, "not_applicable"
    return True, mode


def _as_finite_float(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        fval = float(val)
        return fval if math.isfinite(fval) else None
    return None


def _median_float(values: Sequence[float]) -> Optional[float]:
    if not values:
        return None
    ordered = sorted(float(v) for v in values)
    mid = len(ordered) // 2
    if len(ordered) % 2 == 1:
        return ordered[mid]
    return 0.5 * (ordered[mid - 1] + ordered[mid])


def _extract_runs_record_errors(rec: Mapping[str, Any]) -> int:
    total = 0
    sources: List[Mapping[str, Any]] = [rec]
    nested = rec.get("metrics")
    if isinstance(nested, Mapping):
        sources.append(nested)
    for src in sources:
        sub_total = 0
        for key in ("errors", "console_errors", "page_errors", "runtime_errors"):
            val = src.get(key)
            if isinstance(val, bool):
                sub_total += int(val)
            elif isinstance(val, (int, float)):
                sub_total += max(0, int(val))
            elif isinstance(val, list):
                sub_total += len(val)
        for key in ("error_count", "errors_under_normal_load"):
            val = src.get(key)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                sub_total = max(sub_total, max(0, int(val)))
        total = max(total, sub_total)
    return total


def _extract_runs_signals(runs_records: Optional[Sequence[Mapping[str, Any]]]) -> Dict[str, Any]:
    """Extract optional telemetry signals (input latency/drops, FPS, P95 frame time, errors, accessibility) from runs.jsonl."""
    signals: Dict[str, Any] = {
        "input_drops": None,
        "input_latency_frames": None,
        "accessibility_settings": None,
        "scene_transition_slowmo_leak": None,
        "telemetry_fps_median": None,
        "telemetry_fps_min": None,
        "telemetry_frame_time_p95_ms": None,
        "normal_load_errors": None,
        "runs_count": 0,
    }
    if not runs_records:
        return signals
    drops_total = 0
    saw_drops = False
    latencies: List[float] = []
    fps_vals: List[float] = []
    ft_p95_vals: List[float] = []
    normal_errors = 0
    rec_count = 0
    for rec in runs_records:
        if not isinstance(rec, Mapping):
            continue
        rec_count += 1
        metrics = rec.get("metrics") if isinstance(rec.get("metrics"), Mapping) else rec
        if not isinstance(metrics, Mapping):
            continue
        if "input_drops" in metrics and metrics["input_drops"] is not None:
            saw_drops = True
            try:
                drops_total += int(metrics["input_drops"])
            except (TypeError, ValueError):
                pass
        if "input_latency_frames" in metrics and metrics["input_latency_frames"] is not None:
            try:
                latencies.append(float(metrics["input_latency_frames"]))
            except (TypeError, ValueError):
                pass
        if "accessibility_settings" in metrics and isinstance(metrics["accessibility_settings"], bool):
            signals["accessibility_settings"] = metrics["accessibility_settings"]
        if "scene_transition_slowmo_leak" in metrics and isinstance(metrics["scene_transition_slowmo_leak"], bool):
            signals["scene_transition_slowmo_leak"] = metrics["scene_transition_slowmo_leak"]

        fps_v = _as_finite_float(rec.get("fps_avg"))
        if fps_v is None:
            fps_v = _as_finite_float(metrics.get("fps_avg"))
        if fps_v is not None and fps_v > 0.0:
            fps_vals.append(fps_v)

        ft_v: Optional[float] = None
        for key in ("frame_time_p95_ms", "p95_frame_ms", "frame_ms_p95", "frame_time_ms"):
            ft_v = _as_finite_float(rec.get(key))
            if ft_v is None:
                ft_v = _as_finite_float(metrics.get(key))
            if ft_v is not None and ft_v >= 0.0:
                break
        if ft_v is not None:
            ft_p95_vals.append(ft_v)

        is_stress = bool(rec.get("stress") is True or rec.get("is_stress") is True)
        if not is_stress:
            normal_errors += _extract_runs_record_errors(rec)

    if saw_drops:
        signals["input_drops"] = drops_total
    if latencies:
        signals["input_latency_frames"] = max(latencies)
    if fps_vals:
        med = _median_float(fps_vals)
        signals["telemetry_fps_median"] = round(med, 2) if med is not None else None
        signals["telemetry_fps_min"] = round(min(fps_vals), 2)
    if ft_p95_vals:
        signals["telemetry_frame_time_p95_ms"] = round(max(ft_p95_vals), 2)
    if rec_count > 0:
        signals["normal_load_errors"] = int(normal_errors)
        signals["runs_count"] = rec_count
    return signals


def _build_telemetry_cross_check(
    probe: Mapping[str, Any],
    runs_signals: Mapping[str, Any],
    g_prof: Mapping[str, Any],
    redlines: Mapping[str, Any],
) -> Optional[Dict[str, Any]]:
    """Cross-check game telemetry FPS / P95 frame time against video capture cadence (P1-03)."""
    ta = probe.get("track_a") or {}
    probe_xc = ta.get("telemetry_cross_check") if isinstance(ta.get("telemetry_cross_check"), Mapping) else None

    fps_med = _as_finite_float(runs_signals.get("telemetry_fps_median"))
    fps_min = _as_finite_float(runs_signals.get("telemetry_fps_min"))
    ft_p95 = _as_finite_float(runs_signals.get("telemetry_frame_time_p95_ms"))
    norm_errs = runs_signals.get("normal_load_errors")

    if fps_med is None and probe_xc is not None:
        fps_med = _as_finite_float(probe_xc.get("telemetry_fps_median"))
        fps_min = _as_finite_float(probe_xc.get("telemetry_fps_min"))
        ft_p95 = _as_finite_float(probe_xc.get("telemetry_frame_time_p95_ms"))
        norm_errs = probe_xc.get("normal_load_errors")

    if fps_med is None:
        return None

    errs_int = int(norm_errs) if isinstance(norm_errs, (int, float)) and not isinstance(norm_errs, bool) else 0
    freeze_fault, black_fault, still_exempt = _classify_freeze_fault(ta, g_prof, redlines)
    non_ui_freeze_ms = float(
        ta.get("non_ui_pause_freeze_run_max_ms")
        if _has_valid_numeric_obs(ta, "non_ui_pause_freeze_run_max_ms")
        else (ta.get("freeze_run_max_ms") or (float(ta.get("max_freeze_sec") or 0.0) * 1000.0))
    )
    black_cnt = int(ta.get("black_frame_count") or 0)
    drop_ratio = float(ta.get("drop_cadence_ratio") or 0.0)
    freeze_epm = float(ta.get("freeze_events_per_min") or 0.0)
    eff_fps = float(ta.get("effective_fps") or 0.0)
    freeze_fail_ms = float(redlines["freeze_fail_ms"])
    freeze_warn_ms = float(redlines["freeze_warn_ms"])

    game_smooth = bool(
        fps_med >= 55.0
        and (fps_min is None or fps_min >= 55.0)
        and errs_int == 0
        and (ft_p95 is None or ft_p95 <= 22.0)
    )
    no_hard_video_fault = bool(
        black_cnt == 0
        and (not black_fault)
        and (not freeze_fault)
        and (not still_exempt)
        and non_ui_freeze_ms < freeze_fail_ms
    )
    step_symptoms = bool(
        drop_ratio > 0.35
        or (freeze_warn_ms <= non_ui_freeze_ms < freeze_fail_ms)
        or freeze_epm >= 4.0
    )
    capture_step_limited = bool(game_smooth and no_hard_video_fault and step_symptoms)
    idle_or_capture_hold_exempt = bool(
        game_smooth and black_cnt == 0 and (not black_fault) and (not still_exempt) and freeze_fault
    )

    if idle_or_capture_hold_exempt:
        note = (
            f"游戏内遥测中位 {fps_med:.1f} FPS 流畅且 0 黑帧 vs 视频连续静止 {non_ui_freeze_ms:.0f}ms"
            "（已排除 D12 主线程卡死阻断，请结合拼图复核开场/空窗静止或录屏步进受限）"
        )
    elif capture_step_limited:
        note = (
            f"游戏内遥测 {fps_med:.1f} FPS 流畅 vs 录屏通道有效步进 {eff_fps:.1f} fps"
            "（通道采样步进受限，不判游戏卡顿）"
        )
    else:
        min_disp = fps_min if fps_min is not None else fps_med
        note = f"游戏内遥测中位 {fps_med:.1f} FPS（最小 {min_disp:.1f} FPS） vs 录屏有效步进 {eff_fps:.1f} fps"

    return {
        "telemetry_fps_median": round(fps_med, 2),
        "telemetry_fps_min": round(fps_min, 2) if fps_min is not None else round(fps_med, 2),
        "telemetry_frame_time_p95_ms": round(ft_p95, 2) if ft_p95 is not None else None,
        "normal_load_errors": errs_int,
        "video_effective_fps": round(eff_fps, 2),
        "video_drop_cadence_ratio": round(drop_ratio, 4),
        "capture_step_limited": capture_step_limited,
        "idle_or_capture_hold_exempt": idle_or_capture_hold_exempt,
        "hitstop_false_positive_suppressed": False,
        "note": note,
    }


def _all_exceeding_hitstops_in_ui_pause(probe: Mapping[str, Any], h_red: Mapping[str, Any]) -> bool:
    """Return True if hitstop_candidates exist and every candidate exceeding single limit falls inside ui_pause_events."""
    ta = probe.get("track_a") or {}
    tb = probe.get("track_b") or {}
    ui_pauses = ta.get("ui_pause_events") or []
    cands = tb.get("hitstop_candidates") or []
    if not ui_pauses or not cands:
        return False
    ui_ranges = [
        (int(u.get("entry_frame", u.get("start_frame", 0))), int(u.get("end_frame", u.get("start_frame", 0))))
        for u in ui_pauses
    ]
    hs_limit = float(h_red["hitstop_max_ms"])
    exceeding = [c for c in cands if float(c.get("duration_ms") or 0.0) > hs_limit]
    if not exceeding:
        return False
    for c in exceeding:
        cf = int(c.get("frame") or 0)
        ce = int(c.get("end_frame") or cf)
        if not any(cf >= lo and ce <= hi for lo, hi in ui_ranges):
            return False
    return True


def _merge_manual_and_runs(
    runs_signals: Mapping[str, Any],
    manual_overrides: Optional[Mapping[str, Any]],
) -> Dict[str, Any]:
    merged = dict(runs_signals)
    if isinstance(manual_overrides, Mapping):
        for k, v in manual_overrides.items():
            merged[k] = v
    return merged


def _make_ref(probe: Mapping[str, Any], frame: Optional[int] = None) -> str:
    meta = probe.get("metadata") or {}
    path = str(meta.get("path") or "video")
    name = path.replace("\\", "/").rsplit("/", 1)[-1]
    n_frames = int(probe.get("frame_count") or 0)
    if frame is not None:
        return f"{name}#f{int(frame)}"
    return f"{name}#f0-f{max(0, n_frames - 1)}"


def _score_track_a_m1_m6(
    probe: Mapping[str, Any],
    genre: str,
    vde_rules: Mapping[str, Any],
    overrides: Mapping[str, Any],
    calibrated: bool,
    ignored_manual_overrides: Optional[List[Dict[str, str]]] = None,
    telemetry_xc: Optional[Mapping[str, Any]] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Compute M1-M6 cross-genre dynamic scorecard and A4 static-area metadata."""
    ta = probe.get("track_a") or {}
    weights: Dict[str, int] = dict(vde_rules["metric_weights"])
    metric_defs: Mapping[str, Mapping[str, Any]] = vde_rules["metric_defs"]
    redlines: Mapping[str, Any] = vde_rules["safety_redlines"]
    g_prof: Mapping[str, Any] = vde_rules["genre_profiles"][genre]

    def _cap_for(metric_key: str, raw_score: float) -> float:
        if calibrated:
            return _score_step(raw_score, 0.0, 5.0)
        cap = float(metric_defs[metric_key].get("bot_cap", 5.0))
        return _score_step(min(raw_score, cap), 0.0, 5.0)

    metrics_out: Dict[str, Dict[str, Any]] = {}

    # ---- M1: Frame fluency, freeze runs, black frames (E3) ----
    freeze_ms = float(ta.get("freeze_run_max_ms") or (float(ta.get("max_freeze_sec") or 0.0) * 1000.0))
    freeze_epm = float(ta.get("freeze_events_per_min") or 0.0)
    black_cnt = int(ta.get("black_frame_count") or 0)
    black_ratio = float(ta.get("black_frame_ratio") or 0.0)
    drop_ratio = float(ta.get("drop_cadence_ratio") or 0.0)

    freeze_fail_ms = float(redlines["freeze_fail_ms"])
    freeze_warn_ms = float(redlines["freeze_warn_ms"])
    black_fail_ratio = float(redlines["black_frame_ratio_fail"])
    windowed_only = bool(g_prof.get("windowed_anim_only", False))
    freeze_fault, black_fault, still_exempt = _classify_freeze_fault(ta, g_prof, redlines)

    capture_step_limited = bool(telemetry_xc and telemetry_xc.get("capture_step_limited"))
    idle_hold_exempt = bool(telemetry_xc and telemetry_xc.get("idle_or_capture_hold_exempt"))
    m1_score = 5.0
    m1_notes: List[str] = []
    if still_exempt:
        m1_score = 4.0
        m1_notes.append(
            f"静态等待候选（{freeze_ms:.0f}ms、0 黑帧，非动作品类静止棋盘/思考画面，不判技术冻帧阻断，需结合操作日志复核）"
        )
    elif idle_hold_exempt and telemetry_xc is not None:
        m1_score = 3.5
        m1_notes.append(str(telemetry_xc["note"]))
    elif freeze_fault and black_fault:
        m1_score = 1.0
        m1_notes.append(f"触发严重冻帧({freeze_ms:.0f}ms)与黑屏({black_ratio * 100:.2f}%)双红线")
    elif freeze_fault or black_fault:
        m1_score = 1.5
        if freeze_fault:
            m1_notes.append(f"最长冻帧 {freeze_ms:.0f}ms >= {freeze_fail_ms:.0f}ms 故障线")
        if black_fault:
            m1_notes.append(f"黑屏占比 {black_ratio * 100:.2f}% > {black_fail_ratio * 100:.1f}%")
    elif capture_step_limited and telemetry_xc is not None:
        m1_score = 4.0
        m1_notes.append(str(telemetry_xc["note"]))
    elif freeze_ms >= freeze_warn_ms or black_cnt > 0:
        m1_score = 3.0
        m1_notes.append(f"存在卡顿({freeze_ms:.0f}ms)或黑屏({black_cnt}帧)")
    if (not still_exempt) and (not capture_step_limited) and (not idle_hold_exempt) and freeze_epm >= 4.0:
        m1_score = min(m1_score, 2.5)
        m1_notes.append(f"冻帧频率 {freeze_epm:.1f} 次/分偏高")
    if (not windowed_only) and (not capture_step_limited) and (not idle_hold_exempt) and drop_ratio > 0.35:
        m1_score = min(m1_score, 2.5)
        m1_notes.append(f"重复帧占比 {drop_ratio * 100:.1f}% 偏高")
    if not m1_notes:
        m1_notes.append("无异常冻帧与黑屏，帧步进流畅")
    if "M1" in overrides and overrides["M1"] is not None:
        m1_score = float(overrides["M1"])
    m1_final = _cap_for("M1", m1_score)
    metrics_out["M1"] = {
        "name": metric_defs["M1"]["name"],
        "weight": weights["M1"],
        "score": m1_final,
        "status": "measured",
        "evidence_level": metric_defs["M1"]["evidence_level"],
        "note": "；".join(m1_notes),
    }

    # ---- M2: Motion smoothness & animation step cadence (E2, AI cap 4.5) ----
    eff_fps = float(ta.get("effective_fps") or 0.0)
    stepped_ratio = float(ta.get("stepped_anim_ratio") or 0.0)
    smoothness = float(ta.get("motion_smoothness") or 0.0)
    fps_good = float(g_prof["effective_anim_fps_good"])
    fps_low = float(g_prof["effective_anim_fps_low"])
    fps_low_cap = float(g_prof["effective_anim_fps_low_cap"])

    m2_notes: List[str] = []
    if eff_fps >= fps_good and stepped_ratio <= 0.15:
        m2_score = 5.0
        m2_notes.append(f"有效步进 {eff_fps:.1f}fps 流畅")
    elif eff_fps <= fps_low and ((not windowed_only) or stepped_ratio >= 0.70):
        m2_score = 1.5 if eff_fps <= 3.0 else fps_low_cap
        m2_score = min(m2_score, fps_low_cap)
        m2_notes.append(f"有效动画步进 {eff_fps:.1f}fps <= {fps_low:.1f}fps（封顶 {fps_low_cap}）")
    else:
        frac = _clamp((eff_fps - fps_low) / max(1.0, fps_good - fps_low), 0.0, 1.0)
        m2_score = 2.5 + 2.0 * frac
        if windowed_only and len(ta.get("stutter_events") or []) == 0 and eff_fps >= fps_low:
            m2_score = max(m2_score, 4.0)
            m2_notes.append(f"{genre} 品类按交互动画窗口评测（有效步进 {eff_fps:.1f}fps）")
        else:
            m2_notes.append(f"有效步进 {eff_fps:.1f}fps，动作平滑度 {smoothness:.2f}")
    if "M2" in overrides and overrides["M2"] is not None:
        m2_score = float(overrides["M2"])
    m2_final = _cap_for("M2", m2_score)
    metrics_out["M2"] = {
        "name": metric_defs["M2"]["name"],
        "weight": weights["M2"],
        "score": m2_final,
        "status": "measured",
        "evidence_level": metric_defs["M2"]["evidence_level"],
        "note": "；".join(m2_notes),
    }

    # ---- M3: VFX clarity & WCAG 2.3.1 photosensitive safety (Bot cap 4.0) ----
    flashes_max = int(ta.get("flashes_per_sec_max") or 0)
    overexp_p95 = float(ta.get("overexposed_area_p95") or 0.0)
    vfx_bursts = int(ta.get("vfx_burst_count") or 0)
    vfx_peak_cov = float(ta.get("vfx_peak_coverage") or 0.0)

    flash_limit = int(redlines["flashes_per_sec_max"])
    flash_cap = float(redlines["flashes_score_cap"])
    overexp_limit = float(redlines["overexposed_area_p95_max"])
    overexp_cap = float(redlines["overexposed_score_cap"])

    m3_notes: List[str] = []
    if flashes_max > flash_limit and overexp_p95 > overexp_limit:
        m3_score = 1.0
        m3_notes.append(f"触发 WCAG 2.3.1 频闪红线({flashes_max}/s > {flash_limit}/s)与过曝({overexp_p95 * 100:.1f}%)")
    elif flashes_max > flash_limit:
        m3_score = min(flash_cap, 1.5 if flashes_max >= 5 else flash_cap)
        m3_notes.append(f"触发 WCAG 2.3.1 频闪红线({flashes_max}/s > {flash_limit}/s，封顶 {flash_cap})")
    elif overexp_p95 > overexp_limit:
        m3_score = overexp_cap
        m3_notes.append(f"过曝面积 p95={overexp_p95 * 100:.1f}% > {overexp_limit * 100:.0f}%（封顶 {overexp_cap}）")
    else:
        if vfx_bursts >= 1 and 0.02 <= vfx_peak_cov <= 0.30:
            m3_score = 4.5 if calibrated else 4.0
            m3_notes.append(f"检出 {vfx_bursts} 次克制 VFX 爆发（峰值覆盖 {vfx_peak_cov * 100:.1f}%），光敏安全")
        else:
            m3_score = 3.5
            m3_notes.append("无光敏与过曝风险（VFX 审美精细度需结合拼图复核）")
    if "M3" in overrides and overrides["M3"] is not None:
        m3_score = float(overrides["M3"])
    m3_final = _cap_for("M3", m3_score)
    metrics_out["M3"] = {
        "name": metric_defs["M3"]["name"],
        "weight": weights["M3"],
        "score": m3_final,
        "status": "measured",
        "evidence_level": metric_defs["M3"]["evidence_level"],
        "note": "；".join(m3_notes),
    }

    # ---- M4: Spatial static area ratio (16x9 grid, genre-adaptive anti-false-positive) ----
    # Missing/null/invalid observation stays None (never coerced to 0.0); the R2-P1-2
    # loop below then marks M4 untested and A4 carries None/E0 instead of 0.0/E3.
    static_ratio: Optional[float] = (
        float(ta.get("static_area_ratio")) if _has_valid_numeric_obs(ta, "static_area_ratio") else None
    )
    static_max = float(g_prof["static_area_ratio_max"])
    static_warn = float(g_prof.get("static_area_ratio_warn", static_max))
    a4_cap_rule = g_prof.get("a4_cap_on_exceed")

    a4_cap_triggered = False
    a4_cap_value: Optional[float] = None
    genre_exemption = False
    m4_notes: List[str] = []

    if static_ratio is None:
        m4_score = 0.0  # placeholder; overwritten to untested/None by the R2-P1-2 loop below
    elif a4_cap_rule is not None:
        # Action genre: strict >0.40 triggers A4 3.0 cap
        if static_ratio <= static_max:
            m4_score = 5.0 if static_ratio <= 0.25 else 4.5
            m4_notes.append(f"静止面积占比 {static_ratio * 100:.1f}% <= {static_max * 100:.0f}% 活跃达标")
        else:
            a4_cap_triggered = True
            a4_cap_value = float(a4_cap_rule)
            if static_ratio > 0.85:
                m4_score = 1.5
            elif static_ratio > 0.65:
                m4_score = 2.0
            else:
                m4_score = a4_cap_value
            m4_score = min(m4_score, a4_cap_value)
            m4_notes.append(
                f"action 品类静止面积占比 {static_ratio * 100:.1f}% > {static_max * 100:.0f}%，触发 D11A·A4 {a4_cap_value:.1f} 硬封顶"
            )
    else:
        # Non-action genres (card-rpg / management / puzzle): exempt from 40% action cap
        genre_exemption = True
        if static_ratio <= static_max:
            m4_score = 5.0
            m4_notes.append(f"{genre} 品类静止占比 {static_ratio * 100:.1f}% <= {static_max * 100:.0f}% 正常")
        elif static_ratio <= static_warn:
            m4_score = 4.0
            m4_notes.append(f"{genre} 品类静止占比 {static_ratio * 100:.1f}%（豁免动作类 40% 硬封顶）")
        else:
            m4_score = 3.5
            m4_notes.append(
                f"{genre} 品类高静态底板占比 {static_ratio * 100:.1f}%（豁免动作类 40% A4 封顶，建议关注局部反馈活跃度）"
            )
    if "M4" in overrides and overrides["M4"] is not None:
        m4_score = float(overrides["M4"])
    m4_final = _cap_for("M4", m4_score)
    metrics_out["M4"] = {
        "name": metric_defs["M4"]["name"],
        "weight": weights["M4"],
        "score": m4_final,
        "status": "measured",
        "evidence_level": metric_defs["M4"]["evidence_level"],
        "note": "；".join(m4_notes),
    }

    a4_meta = {
        "static_area_ratio": round(static_ratio, 4) if static_ratio is not None else None,
        "genre_limit": static_max,
        "a4_cap_triggered": a4_cap_triggered,
        "a4_cap_value": a4_cap_value,
        "genre_exemption": genre_exemption,
        "suggested_score": m4_final,
        "note": "；".join(m4_notes),
    }

    # ---- M5: Camera / transition & HUD stability (E2, AI cap 4.5) ----
    hud_stab = float(ta.get("hud_edge_stability") if ta.get("hud_edge_stability") is not None else 1.0)
    cam_jitter = float(ta.get("camera_jitter_score") if ta.get("camera_jitter_score") is not None else 1.0)
    hard_black_flashes = int(ta.get("hard_cut_black_flashes") or 0)

    m5_score = 5.0
    m5_notes: List[str] = []
    if hud_stab < 0.70 or cam_jitter < 0.65:
        m5_score = 2.5
        m5_notes.append(f"HUD 稳态({hud_stab:.2f})或镜头平稳度({cam_jitter:.2f})偏低")
    elif hud_stab < 0.90 or cam_jitter < 0.85:
        m5_score = 3.5
        m5_notes.append(f"偶发 HUD 晃动或镜头微抖（HUD={hud_stab:.2f}, cam={cam_jitter:.2f}）")
    else:
        m5_notes.append(f"HUD 边带稳固({hud_stab:.2f})且镜头平滑({cam_jitter:.2f})")
    if hard_black_flashes > 0:
        m5_score = min(m5_score, 3.0)
        m5_notes.append(f"转场检出 {hard_black_flashes} 次黑帧闪烁")
    if "M5" in overrides and overrides["M5"] is not None:
        m5_score = float(overrides["M5"])
    m5_final = _cap_for("M5", m5_score)
    metrics_out["M5"] = {
        "name": metric_defs["M5"]["name"],
        "weight": weights["M5"],
        "score": m5_final,
        "status": "measured",
        "evidence_level": metric_defs["M5"]["evidence_level"],
        "note": "；".join(m5_notes),
    }

    # ---- M6: Audio presence & clarity (untested if silent; Bot cap 4.0) ----
    audio = ta.get("audio") or {}
    has_audio = bool(audio.get("has_audio"))
    clip_ratio_max = float(redlines["audio_clipping_ratio_max"])
    clip_cap = float(redlines["audio_clipping_score_cap"])

    if not has_audio:
        m6_note = "无声轨未测（按已测维度权重重归一，不记 0 分亦不默认通过）"
        if "M6" in overrides and overrides["M6"] is not None:
            m6_note += "；已忽略无声轨场景的 M6 手工覆写"
            if ignored_manual_overrides is not None:
                ignored_manual_overrides.append(
                    {
                        "key": "M6",
                        "reason": "无声轨视频禁止通过 --manual 强行标为 measured，保持 untested",
                    }
                )
        metrics_out["M6"] = {
            "name": metric_defs["M6"]["name"],
            "weight": weights["M6"],
            "score": None,
            "status": "untested",
            "evidence_level": "E0",
            "note": m6_note,
        }
    else:
        active_audio = float(audio.get("active_audio_ratio") or 0.0)
        clip_ratio = float(audio.get("clipping_ratio") or 0.0)
        m6_notes: List[str] = []
        if clip_ratio > clip_ratio_max:
            m6_score = clip_cap
            m6_notes.append(f"音频削波占比 {clip_ratio * 100:.2f}% > {clip_ratio_max * 100:.1f}%（封顶 {clip_cap}）")
        elif active_audio < 0.05:
            m6_score = 2.0
            m6_notes.append(f"有效发声占比过低({active_audio * 100:.1f}%)")
        else:
            m6_score = 4.5 if calibrated else 4.0
            m6_notes.append(f"有效音频占比 {active_audio * 100:.1f}%，无削波失真")
        if "M6" in overrides and overrides["M6"] is not None:
            m6_score = float(overrides["M6"])
        m6_final = _cap_for("M6", m6_score)
        metrics_out["M6"] = {
            "name": metric_defs["M6"]["name"],
            "weight": weights["M6"],
            "score": m6_final,
            "status": "measured",
            "evidence_level": metric_defs["M6"]["evidence_level"],
            "note": "；".join(m6_notes),
        }

    # ---- R2-P1-2: dimensions lacking their required visual observations are honestly untested ----
    for mkey in ("M1", "M2", "M3", "M4", "M5"):
        m_missing = _missing_required_obs(ta, mkey)
        if not m_missing:
            continue
        if overrides.get(mkey) is not None:
            metrics_out[mkey]["note"] += (
                f"；注意：机器观测缺失（{'、'.join(m_missing)}），当前分数来自人工/覆写证据"
            )
            continue
        metrics_out[mkey] = {
            "name": metric_defs[mkey]["name"],
            "weight": weights[mkey],
            "score": None,
            "status": "untested",
            "evidence_level": "E0",
            "note": f"缺少必需画面观测字段（{'、'.join(m_missing)}），诚实标未测（绝不默认 0 缺陷或满分 5.0）",
        }
    a4_meta["suggested_score"] = metrics_out["M4"]["score"]
    if metrics_out["M4"]["status"] == "untested":
        a4_meta["observation_missing"] = True
        a4_meta["note"] = metrics_out["M4"]["note"]

    # Weighted synthesis with honest renormalization over measured items
    eff_w_sum = 0
    weighted_acc = 0.0
    untested_metrics: List[str] = []
    for key in ("M1", "M2", "M3", "M4", "M5", "M6"):
        entry = metrics_out[key]
        if entry["score"] is None:
            untested_metrics.append(key)
        else:
            w = int(entry["weight"])
            eff_w_sum += w
            weighted_acc += float(entry["score"]) * float(w)

    weighted_raw = (weighted_acc / float(eff_w_sum)) if eff_w_sum > 0 else None
    weighted_display = schema.round_half_up(weighted_raw, 2) if weighted_raw is not None else None

    scorecard = {
        "genre": genre,
        "calibrated": bool(calibrated),
        "weighted_score": weighted_display,
        "weighted_score_raw": round(weighted_raw, 6) if weighted_raw is not None else None,
        "effective_weight_sum": eff_w_sum,
        "untested_metrics": untested_metrics,
        "complete": len(untested_metrics) == 0,
        "metrics": metrics_out,
    }
    if telemetry_xc is not None:
        scorecard["telemetry_cross_check"] = dict(telemetry_xc)
    return scorecard, a4_meta


def _score_track_b_e1_e8(
    probe: Mapping[str, Any],
    genre: str,
    hit_feel_flag: Optional[str],
    hfe_rules: Mapping[str, Any],
    overrides: Mapping[str, Any],
    calibrated: bool,
    ignored_manual_overrides: Optional[List[Dict[str, str]]] = None,
    telemetry_xc: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Compute E1-E8 hit-feel scorecard with official formula, E6 independence, and caps."""
    enabled, mode = _resolve_hit_feel_mode(genre, hit_feel_flag, hfe_rules["genre_modes"])
    item_defs: Mapping[str, Mapping[str, Any]] = hfe_rules["items"]
    caps: Mapping[str, Any] = hfe_rules["caps"]
    redlines: Mapping[str, Any] = hfe_rules["redlines"]
    comp_w: Mapping[str, float] = hfe_rules["composite_weights"]
    tb_optional = set(hfe_rules.get("turnbased_optional_items") or ("E3", "E4"))

    if not enabled:
        na_items = {
            k: {
                "name": item_defs[k]["name"],
                "in_composite": bool(item_defs[k]["in_composite"]),
                "score": None,
                "status": "not_applicable",
                "note": f"{genre} 品类默认不适用打击感专项（零误伤）",
            }
            for k in ("E1", "E2", "E3", "E4", "E5", "E6", "E7", "E8")
        }
        return {
            "applicable": False,
            "mode": mode,
            "status": "not_applicable",
            "calibrated": bool(calibrated),
            "sample_count": 0,
            "sample_insufficient": False,
            "composite": None,
            "composite_raw": None,
            "ai_cap_applied": False,
            "items": na_items,
        }

    ta = probe.get("track_a") or {}
    tb = probe.get("track_b") or {}
    audio = ta.get("audio") or {}
    has_audio = bool(audio.get("has_audio"))

    hit_events: Sequence[Mapping[str, Any]] = tb.get("hit_events") or []
    hit_count = len(hit_events)
    min_samples = int(caps["min_samples_for_full_score"])
    single_sample_max = float(caps["single_sample_max"])
    ai_max = float(caps["ai_scorecard_max"])
    sample_insufficient = hit_count < min_samples

    def _cap_item(val: float, apply_sample_cap: bool = True) -> float:
        limit = 5.0 if calibrated else ai_max
        if apply_sample_cap and sample_insufficient:
            limit = min(limit, single_sample_max)
        return _score_step(min(val, limit), 0.0, 5.0)

    items_out: Dict[str, Dict[str, Any]] = {}

    # ---- E1: Hit confirmation (flash / spark) ----
    flash_hits = [h for h in hit_events if float(h.get("flash_peak_bright") or 0.0) > 0.0]
    if "E1" in overrides and overrides["E1"] is not None:
        e1_score: Optional[float] = _cap_item(float(overrides["E1"]))
        e1_status = "measured"
        e1_note = "人工/覆写确认命中反馈"
    elif len(flash_hits) >= 2:
        e1_score = _cap_item(4.5 if not calibrated else 5.0)
        e1_status = "measured"
        e1_note = f"检出 {len(flash_hits)} 次清晰命中闪白确认（需拼图复核命中点方向）"
    elif len(flash_hits) == 1:
        e1_score = _cap_item(3.5)
        e1_status = "measured"
        e1_note = "仅 1 次命中样本（样本不足，最高 3.5）"
    else:
        e1_score = _cap_item(2.0)
        e1_status = "measured"
        e1_note = "未检出明显受击闪白/火花跃升"
    items_out["E1"] = {
        "name": item_defs["E1"]["name"],
        "in_composite": True,
        "score": e1_score,
        "status": e1_status,
        "note": e1_note,
    }

    # ---- E2: Hitstop (duration, tiering, <= 120ms / <= 300ms/s redlines; P2-4 budget decl) ----
    max_hs_ms = float(tb.get("max_hitstop_ms") or 0.0)
    roll_hs_ms = float(tb.get("hitstop_rolling_max_ms_per_s") or 0.0)
    hs_limit = float(redlines["hitstop_max_ms"])
    hs_roll_limit = float(redlines["hitstop_rolling_ms_per_s"])
    hs_vals = [int(h.get("hitstop_frames") or 0) for h in hit_events if int(h.get("hitstop_frames") or 0) > 0]
    distinct_hs = len(set(hs_vals))
    hs_budget_valid, hs_budget_ms, hs_budget_reason = _resolve_hitstop_budget(probe, overrides, redlines)
    suppress_hs_fp = bool(
        (telemetry_xc and telemetry_xc.get("capture_step_limited"))
        or _all_exceeding_hitstops_in_ui_pause(probe, redlines)
    )
    single_hs_exceeded = bool(
        max_hs_ms > hs_limit
        and not (hs_budget_valid and hs_budget_ms is not None and max_hs_ms <= hs_budget_ms)
        and not suppress_hs_fp
    )
    rolling_hs_exceeded = bool(roll_hs_ms > hs_roll_limit and not suppress_hs_fp)

    if "E2" in overrides and overrides["E2"] is not None:
        e2_raw = float(overrides["E2"])
        if single_hs_exceeded or rolling_hs_exceeded:
            e2_raw = min(e2_raw, 2.5)
        e2_score = _cap_item(e2_raw)
        e2_note = "人工/覆写确认顿帧"
    elif single_hs_exceeded or rolling_hs_exceeded:
        e2_score = _cap_item(2.0 if single_hs_exceeded else 2.5)
        e2_note = f"顿帧超红线（单次 {max_hs_ms:.1f}ms / 滚动 {roll_hs_ms:.1f}ms/s，上限 {hs_limit:.0f}/{hs_roll_limit:.0f}）"
    elif suppress_hs_fp and (max_hs_ms > hs_limit or roll_hs_ms > hs_roll_limit):
        e2_score = _cap_item(3.0)
        e2_note = "录屏通道步进受限或模态界面暂停已抑制顿帧超限误报，需结合 60fps 原生录屏或拼图复核"
    elif max_hs_ms > hs_limit and hs_budget_valid:
        e2_score = _cap_item(4.0)
        e2_note = f"单次顿帧 {max_hs_ms:.1f}ms 在设计预算内（<= {hs_budget_ms:.0f}ms：{hs_budget_reason}），滚动 {roll_hs_ms:.1f}ms/s 合规"
    elif len(hs_vals) >= 3 and distinct_hs >= 3:
        e2_score = _cap_item(4.5 if not calibrated else 5.0)
        e2_note = f"检出 {distinct_hs} 档分级顿帧（最长 {max_hs_ms:.1f}ms <= {hs_limit:.0f}ms）"
    elif len(hs_vals) >= 2 and distinct_hs >= 2:
        e2_score = _cap_item(4.0)
        e2_note = f"检出 {distinct_hs} 档顿帧（最长 {max_hs_ms:.1f}ms）"
    elif len(hs_vals) >= 1:
        e2_score = _cap_item(3.0)
        e2_note = f"存在顿帧（{hs_vals[0]} 帧）但档位单一或样本不足"
    else:
        e2_score = _cap_item(1.5)
        e2_note = "未检出明显命中顿帧"
    items_out["E2"] = {
        "name": item_defs["E2"]["name"],
        "in_composite": True,
        "score": e2_score,
        "status": "measured",
        "note": e2_note,
    }

    # ---- E3: Camera shake (optional N/A in turnbased_four_beat) ----
    shake_mags = [int(h.get("shake_peak_mag") or 0) for h in hit_events if int(h.get("shake_peak_mag") or 0) > 0]
    hud_stab = float(ta.get("hud_edge_stability") if ta.get("hud_edge_stability") is not None else 1.0)
    has_decay = any(bool(h.get("shake_decay_envelope")) for h in hit_events)

    if "E3" in overrides and overrides["E3"] is not None:
        e3_score: Optional[float] = _cap_item(float(overrides["E3"]))
        e3_status = "measured"
        e3_note = "人工/覆写确认震屏"
    elif mode == "turnbased_four_beat" and "E3" in tb_optional and not shake_mags:
        e3_score = None
        e3_status = "not_applicable"
        e3_note = "回合制四拍模式无震屏记为 not_applicable（不误扣）"
    elif len(shake_mags) >= 2 and len(set(shake_mags)) >= 2 and hud_stab >= 0.85:
        e3_score = _cap_item(4.5 if has_decay else 4.0)
        e3_status = "measured"
        e3_note = f"检出分级震屏（峰值 {min(shake_mags)}–{max(shake_mags)}px）且 HUD 边带稳固({hud_stab:.2f})"
    elif len(shake_mags) >= 1:
        e3_score = _cap_item(3.0 if hud_stab >= 0.80 else 2.5)
        e3_status = "measured"
        e3_note = f"检出震屏（峰值 {max(shake_mags)}px），分档或 HUD 稳态待优化"
    else:
        e3_score = _cap_item(1.5)
        e3_status = "measured"
        e3_note = "未检出明显中重击震屏"
    items_out["E3"] = {
        "name": item_defs["E3"]["name"],
        "in_composite": True,
        "score": e3_score,
        "status": e3_status,
        "note": e3_note,
    }

    # ---- E4: Knockback / hit-stun (optional N/A in turnbased_four_beat) ----
    kb_vals = [float(h.get("knockback_delta_px") or 0.0) for h in hit_events if float(h.get("knockback_delta_px") or 0.0) >= 1.5]
    if "E4" in overrides and overrides["E4"] is not None:
        e4_score: Optional[float] = _cap_item(float(overrides["E4"]))
        e4_status = "measured"
        e4_note = "人工/覆写确认击退与硬直"
    elif mode == "turnbased_four_beat" and "E4" in tb_optional and not kb_vals:
        e4_score = None
        e4_status = "not_applicable"
        e4_note = "回合制四拍模式无位移击退记为 not_applicable（不误扣）"
    elif len(kb_vals) >= 2 and (max(kb_vals) - min(kb_vals)) >= 4.0:
        e4_score = _cap_item(4.5 if calibrated else 4.0)
        e4_status = "measured"
        e4_note = f"顿帧后检出分层局部击退位移（{min(kb_vals):.1f}–{max(kb_vals):.1f}px，需拼图核验方向）"
    elif len(kb_vals) >= 1:
        e4_score = _cap_item(3.0)
        e4_status = "measured"
        e4_note = "检出单一击退候选（需拼图复核）"
    else:
        e4_score = _cap_item(2.0)
        e4_status = "measured"
        e4_note = "未检出明显受击位移候选（需拼图复核）"
    items_out["E4"] = {
        "name": item_defs["E4"]["name"],
        "in_composite": True,
        "score": e4_score,
        "status": e4_status,
        "note": e4_note,
    }

    # ---- E5: Audio layering & AV sync (strictly untested when silent) ----
    av_limit = int(redlines["av_sync_max_frames"])
    av_abs_max = tb.get("av_sync_abs_max_frames")
    tier_spread = tb.get("tier_spread") or {}
    audio_span = float(tier_spread.get("audio_rms_span") or 0.0)

    if not has_audio:
        e5_score: Optional[float] = None
        e5_status = "untested"
        e5_note = "无声轨未测（按已测核心项重归一，绝不补 0 或默认通过）"
        if "E5" in overrides and overrides["E5"] is not None:
            e5_note += "；已忽略无声轨场景的 E5 手工覆写"
            if ignored_manual_overrides is not None:
                ignored_manual_overrides.append(
                    {
                        "key": "E5",
                        "reason": "无声轨视频禁止通过 --manual 强行标为 measured，保持 untested",
                    }
                )
    elif "E5" in overrides and overrides["E5"] is not None:
        e5_score = _cap_item(float(overrides["E5"]))
        e5_status = "measured"
        e5_note = "人工/覆写确认音频分层与同步"
    elif av_abs_max is not None and int(av_abs_max) <= av_limit and audio_span >= 0.08:
        e5_score = _cap_item(4.5 if not calibrated else 5.0)
        e5_status = "measured"
        e5_note = f"声画偏差 <= {int(av_abs_max)} 帧且命中响度分层清晰（跨度 {audio_span:.3f}）"
    elif av_abs_max is not None and int(av_abs_max) <= av_limit:
        e5_score = _cap_item(3.5)
        e5_status = "measured"
        e5_note = f"声画同步达标（<= {int(av_abs_max)} 帧），但响度分层跨度偏小"
    elif av_abs_max is not None and int(av_abs_max) <= 3:
        e5_score = _cap_item(2.5)
        e5_status = "measured"
        e5_note = f"声画最大偏差 {int(av_abs_max)} 帧 > {av_limit} 帧标准"
    else:
        e5_score = _cap_item(2.0)
        e5_status = "measured"
        e5_note = "未匹配到清晰同步命中瞬态音或偏差过大"
    items_out["E5"] = {
        "name": item_defs["E5"]["name"],
        "in_composite": True,
        "score": e5_score,
        "status": e5_status,
        "note": e5_note,
    }

    # ---- E6: Input response (strictly independent, excluded from composite formula) ----
    input_drops = overrides.get("input_drops")
    input_lat = overrides.get("input_latency_frames")
    if "E6" in overrides and overrides["E6"] is not None:
        e6_score: Optional[float] = _score_step(float(overrides["E6"]), 0.0, 5.0)
        e6_status = "measured"
        e6_note = "独立输入响应人工/覆写记录（不计入综合公式）"
    elif input_drops is not None or input_lat is not None:
        drops_n = int(input_drops or 0)
        lat_f = float(input_lat) if input_lat is not None else 1.0
        if drops_n > 0:
            e6_score = _score_step(1.5 if drops_n >= 2 else 2.0)
            e6_note = f"联查确认吞键 {drops_n} 次（触发红线；独立项不入综合公式）"
        elif lat_f <= 1.0:
            e6_score = _score_step(5.0 if calibrated else 4.5)
            e6_note = f"输入响应 <= {lat_f:.1f} 帧且 0 吞键（独立项不入综合公式）"
        elif lat_f <= 3.0:
            e6_score = 3.0
            e6_note = f"输入响应 {lat_f:.1f} 帧（独立项不入综合公式）"
        else:
            e6_score = 2.0
            e6_note = f"输入延迟 {lat_f:.1f} 帧偏高（独立项不入综合公式）"
        e6_status = "measured"
    else:
        e6_score = None
        e6_status = "untested"
        e6_note = "视频无按键叠加且未联查 runs.jsonl 输入延迟，诚实标未测（独立项不入综合公式）"
    items_out["E6"] = {
        "name": item_defs["E6"]["name"],
        "in_composite": False,
        "score": e6_score,
        "status": e6_status,
        "note": e6_note,
    }

    # ---- E7: Tier differentiation (light / medium / heavy separation) ----
    if "E7" in overrides and overrides["E7"] is not None:
        e7_score = _cap_item(float(overrides["E7"]))
        e7_note = "人工/覆写确认力度分级"
    elif sample_insufficient:
        e7_score = _cap_item(3.5)
        e7_note = f"仅 {hit_count} 次命中样本，无法证明多档层次（封顶 {single_sample_max}）"
    else:
        channels_separated = 0
        if float(tier_spread.get("flash_ratio_span") or 0.0) >= 0.02:
            channels_separated += 1
        if float(tier_spread.get("hitstop_ms_span") or 0.0) >= 30.0:
            channels_separated += 1
        if float(tier_spread.get("shake_mag_span") or 0.0) >= 3.0:
            channels_separated += 1
        if float(tier_spread.get("audio_rms_span") or 0.0) >= 0.08:
            channels_separated += 1
        if channels_separated >= 3:
            e7_score = _cap_item(4.5 if not calibrated else 5.0)
        elif channels_separated == 2:
            e7_score = _cap_item(3.5)
        elif channels_separated == 1:
            e7_score = _cap_item(2.5)
        else:
            e7_score = _cap_item(1.5)
        e7_note = f"闪白/顿帧/震屏/音频四通道中有 {channels_separated} 个拉开明确梯度"
    items_out["E7"] = {
        "name": item_defs["E7"]["name"],
        "in_composite": True,
        "score": e7_score,
        "status": "measured",
        "note": e7_note,
    }

    # ---- E8: Restraint & accessibility (WCAG <= 3 flashes/s + overexposure + toggle evidence) ----
    flashes_max = int(ta.get("flashes_per_sec_max") or 0)
    overexp_p95 = float(ta.get("overexposed_area_p95") or 0.0)
    flash_limit = int(redlines["flashes_per_sec_max"])
    has_access_ev = overrides.get("accessibility_settings") is True

    if "E8" in overrides and overrides["E8"] is not None:
        e8_raw = float(overrides["E8"])
        if flashes_max > flash_limit:
            e8_raw = min(e8_raw, 1.5)
        e8_score = _cap_item(e8_raw, apply_sample_cap=False)
        e8_note = "人工/覆写确认克制与可访问性"
    elif flashes_max > flash_limit:
        e8_score = 1.0
        e8_note = f"触发 WCAG 2.3.1 红线（1 秒闪光 {flashes_max} 次 > {flash_limit} 次）"
    elif overexp_p95 > 0.35:
        e8_score = 2.0
        e8_note = f"过曝遮挡 p95={overexp_p95 * 100:.1f}% > 35%"
    elif has_access_ev:
        e8_score = _cap_item(4.5 if not calibrated else 5.0, apply_sample_cap=False)
        e8_note = "光敏与过曝安全，且已核验减震/减闪设置证据"
    else:
        e8_score = _cap_item(3.5, apply_sample_cap=False)
        e8_note = "光敏与过曝安全，但缺少减震/减闪设置界面证据（需补证）"
    items_out["E8"] = {
        "name": item_defs["E8"]["name"],
        "in_composite": True,
        "score": e8_score,
        "status": "measured",
        "note": e8_note,
    }

    # ---- Official composite synthesis: round_to_half(0.5*avg(E1..E5) + 0.3*E7 + 0.2*E8) ----
    core_scores = [
        float(items_out[k]["score"])
        for k in ("E1", "E2", "E3", "E4", "E5")
        if items_out[k]["score"] is not None
    ]
    core_avg = (sum(core_scores) / float(len(core_scores))) if core_scores else None

    parts: List[Tuple[float, float]] = []
    if core_avg is not None:
        parts.append((core_avg, float(comp_w["core_e1_to_e5_avg"])))
    if items_out["E7"]["score"] is not None:
        parts.append((float(items_out["E7"]["score"]), float(comp_w["E7"])))
    if items_out["E8"]["score"] is not None:
        parts.append((float(items_out["E8"]["score"]), float(comp_w["E8"])))

    if parts:
        total_w = sum(w for _, w in parts)
        raw_comp = sum(val * w for val, w in parts) / total_w
        comp_rounded = schema.round_to_half(raw_comp)
        assert comp_rounded is not None
        final_comp = float(comp_rounded)
        ai_cap_applied = False
        if (not calibrated) and final_comp > ai_max:
            final_comp = ai_max
            ai_cap_applied = True
        if sample_insufficient and final_comp > single_sample_max:
            final_comp = single_sample_max
    else:
        raw_comp = None
        final_comp = None
        ai_cap_applied = False

    return {
        "applicable": True,
        "mode": mode,
        "status": "measured",
        "calibrated": bool(calibrated),
        "sample_count": hit_count,
        "sample_insufficient": sample_insufficient,
        "core_e1_to_e5_avg": round(core_avg, 4) if core_avg is not None else None,
        "composite": final_comp,
        "composite_raw": round(raw_comp, 6) if raw_comp is not None else None,
        "ai_cap_applied": ai_cap_applied,
        "items": items_out,
    }


def _collect_findings_and_bridges(
    probe: Mapping[str, Any],
    genre: str,
    dynamic_card: Mapping[str, Any],
    hit_card: Mapping[str, Any],
    a4_meta: Mapping[str, Any],
    vde_rules: Mapping[str, Any],
    hfe_rules: Mapping[str, Any],
    overrides: Mapping[str, Any],
    telemetry_xc: Optional[Dict[str, Any]] = None,
) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[str]]:
    """Generate structured P0/P1/P2/B finding drafts, blocking redlines, and external skill bridge hints."""
    ta = probe.get("track_a") or {}
    tb = probe.get("track_b") or {}
    v_red = vde_rules["safety_redlines"]
    h_red = hfe_rules["redlines"]
    drafts: List[Dict[str, Any]] = []
    bridges: List[str] = []

    def _add_bridge(msg: str) -> None:
        if msg not in bridges:
            bridges.append(msg)

    # 1. WCAG 2.3.1 photosensitive flash redline -> P0
    flashes_max = int(ta.get("flashes_per_sec_max") or 0)
    if flashes_max > int(v_red["flashes_per_sec_max"]):
        fl_frames = ta.get("flash_transition_frames") or []
        first_f = int(fl_frames[0]) if fl_frames else 0
        drafts.append(
            {
                "code": "VF-WCAG-FLASH",
                "severity": "P0",
                "dimension": "D3/M3/E8",
                "verification": "machine_objective",
                "title": f"1 秒窗口闪光 {flashes_max} 次，突破 WCAG 2.3.1 安全红线（<= 3 次/秒）",
                "evidence_ref": _make_ref(probe, first_f),
                "blocking": True,
                "remediation_bridge": "game-hit-feel-add",
            }
        )
        _add_bridge("检测到光敏闪光超限，建议桥接 game-hit-feel-brief / game-hit-feel-add 收敛受击闪白上限并加入减闪开关。")

    # 2. Severe freeze (>= 500ms) or black screen (> 2%) -> B (technical defect for D12; P1-4 still-screen guard)
    freeze_ms = float(ta.get("freeze_run_max_ms") or 0.0)
    black_ratio = float(ta.get("black_frame_ratio") or 0.0)
    g_prof = vde_rules["genre_profiles"][genre]
    freeze_fault, black_fault, still_exempt = _classify_freeze_fault(ta, g_prof, v_red)
    idle_hold_exempt = bool(telemetry_xc and telemetry_xc.get("idle_or_capture_hold_exempt"))
    if idle_hold_exempt:
        stutters = ta.get("stutter_events") or []
        anchor_f = int(stutters[0]["start_frame"]) if stutters else 0
        drafts.append(
            {
                "code": "VF-IDLE-STATIC-HOLD",
                "severity": "P2",
                "dimension": "D9/M1",
                "verification": "requires_sheet_confirmation",
                "title": f"游戏内遥测流畅且 0 黑帧，但视频存在 {freeze_ms:.0f}ms 连续静止（已排除 D12 卡死阻断，请结合拼图复核开场/空窗静止或录屏步进受限）",
                "evidence_ref": _make_ref(probe, anchor_f),
                "blocking": False,
                "remediation_bridge": "design-game",
            }
        )
    elif freeze_fault or black_fault:
        stutters = ta.get("stutter_events") or []
        anchor_f = int(stutters[0]["start_frame"]) if stutters else 0
        drafts.append(
            {
                "code": "VF-FREEZE-BLACK",
                "severity": "B",
                "dimension": "D12/M1",
                "verification": "machine_objective",
                "title": f"检出严重冻帧({freeze_ms:.0f}ms)或黑屏({black_ratio * 100:.2f}%)，触发 D12 技术稳定性故障",
                "evidence_ref": _make_ref(probe, anchor_f),
                "blocking": True,
                "remediation_bridge": "diagnosing-bugs",
            }
        )
    elif still_exempt:
        drafts.append(
            {
                "code": "VF-STILL-SCREEN-CANDIDATE",
                "severity": "P2",
                "dimension": "M1",
                "verification": "needs_review",
                "title": f"检测到非动作品类纯静止画面（{freeze_ms:.0f}ms、0 黑帧），记为静态等待候选而非阻断故障",
                "evidence_ref": _make_ref(probe, 0),
                "blocking": False,
                "remediation_bridge": "none",
            }
        )

    # 3. Overexposure washout (> 35% p95) -> P1
    overexp_p95 = float(ta.get("overexposed_area_p95") or 0.0)
    if overexp_p95 > float(v_red["overexposed_area_p95_max"]):
        drafts.append(
            {
                "code": "VF-OVEREXPOSED",
                "severity": "P1",
                "dimension": "D3/M3/E8",
                "verification": "machine_objective",
                "title": f"高光过曝面积 p95={overexp_p95 * 100:.1f}% 超过 35% 光污染上限",
                "evidence_ref": _make_ref(probe),
                "blocking": False,
                "remediation_bridge": "game-hit-feel-add",
            }
        )

    # 4. Action static_area_ratio > 0.40 -> P1 (A4 cap 3.0)
    if a4_meta.get("a4_cap_triggered"):
        drafts.append(
            {
                "code": "VF-STATIC-AREA",
                "severity": "P1",
                "dimension": "D11A.A4/M4",
                "verification": "machine_objective",
                "title": f"action 品类静止面积占比 {float(a4_meta['static_area_ratio']) * 100:.1f}% > 40%，触发 A4 3.0 硬封顶",
                "evidence_ref": _make_ref(probe),
                "blocking": False,
                "remediation_bridge": "design-game",
            }
        )

    # 5. Audio clipping -> P1
    audio = ta.get("audio") or {}
    if audio.get("has_audio") and float(audio.get("clipping_ratio") or 0.0) > float(v_red["audio_clipping_ratio_max"]):
        drafts.append(
            {
                "code": "VF-AUDIO-CLIP",
                "severity": "P1",
                "dimension": "D11B/M6",
                "verification": "machine_objective",
                "title": f"音频削波占比 {float(audio['clipping_ratio']) * 100:.2f}% 超过 1% 上限",
                "evidence_ref": _make_ref(probe),
                "blocking": False,
                "remediation_bridge": "audio-design",
            }
        )

    # 6. Hit-feel specific 5 redlines (when hit-feel scorecard is applicable)
    if hit_card.get("applicable"):
        max_hs_ms = float(tb.get("max_hitstop_ms") or 0.0)
        roll_hs_ms = float(tb.get("hitstop_rolling_max_ms_per_s") or 0.0)
        hs_budget_valid, hs_budget_ms, _hs_budget_reason = _resolve_hitstop_budget(probe, overrides, h_red)
        suppress_hs_fp = bool(
            (telemetry_xc and telemetry_xc.get("capture_step_limited"))
            or _all_exceeding_hitstops_in_ui_pause(probe, h_red)
        )
        single_exceeded = bool(
            max_hs_ms > float(h_red["hitstop_max_ms"])
            and not (hs_budget_valid and hs_budget_ms is not None and max_hs_ms <= hs_budget_ms)
        )
        rolling_exceeded = bool(roll_hs_ms > float(h_red["hitstop_rolling_ms_per_s"]))
        if (single_exceeded or rolling_exceeded) and suppress_hs_fp:
            if telemetry_xc is not None:
                telemetry_xc["hitstop_false_positive_suppressed"] = True
        elif single_exceeded or rolling_exceeded:
            drafts.append(
                {
                    "code": "VF-HITSTOP-EXCEED",
                    "severity": "P1",
                    "dimension": "D3/E2",
                    "verification": "requires_sheet_confirmation",
                    "title": f"顿帧超限（单次 {max_hs_ms:.1f}ms / 1 秒滚动 {roll_hs_ms:.1f}ms，上限 120ms / 300ms/s）",
                    "evidence_ref": _make_ref(probe),
                    "blocking": False,
                    "remediation_bridge": "game-hit-feel-brief",
                }
            )
            _add_bridge("检测到顿帧超限或打击感扣分，建议桥接 game-hit-feel-brief / game-hit-feel-add 重建四档顿帧预算与 FeedbackDirector。")

        if overrides.get("input_drops") is not None and int(overrides["input_drops"]) > 0:
            drafts.append(
                {
                    "code": "VF-INPUT-DROP",
                    "severity": "P0",
                    "dimension": "D3/E6",
                    "verification": "telemetry_or_human_confirmed",
                    "title": f"联查确认输入吞键 {int(overrides['input_drops'])} 次，违反打击感零吞键红线",
                    "evidence_ref": _make_ref(probe),
                    "blocking": True,
                    "remediation_bridge": "game-hit-feel-add",
                }
            )
            _add_bridge("检测到吞键红线，建议桥接 game-hit-feel-add 接入输入缓冲（Input Buffer）并在顿帧期保护指令队列。")

        if overrides.get("scene_transition_slowmo_leak") is True:
            drafts.append(
                {
                    "code": "VF-SLOWMO-LEAK",
                    "severity": "P0",
                    "dimension": "D3/D12",
                    "verification": "telemetry_or_human_confirmed",
                    "title": "切场景残留慢动作或 timeScale 未复位（触发红线）",
                    "evidence_ref": _make_ref(probe),
                    "blocking": True,
                    "remediation_bridge": "game-hit-feel-add",
                }
            )

        av_abs_max = tb.get("av_sync_abs_max_frames")
        if av_abs_max is not None and int(av_abs_max) > int(h_red["av_sync_max_frames"]):
            drafts.append(
                {
                    "code": "VF-AV-SYNC",
                    "severity": "P1",
                    "dimension": "D3/E5",
                    "verification": "machine_objective",
                    "title": f"打击声画同步最大偏差 {int(av_abs_max)} 帧 > {int(h_red['av_sync_max_frames'])} 帧红线",
                    "evidence_ref": _make_ref(probe),
                    "blocking": False,
                    "remediation_bridge": "game-hit-feel-add",
                }
            )

        if overrides.get("accessibility_settings") is not True:
            drafts.append(
                {
                    "code": "VF-ACCESSIBILITY-MISSING",
                    "severity": "P2",
                    "dimension": "D3/E8",
                    "verification": "requires_human_or_ui_check",
                    "title": "未提供减震/减闪可访问性设置界面证据（建议补充设置截图）",
                    "evidence_ref": _make_ref(probe),
                    "blocking": False,
                    "remediation_bridge": "game-hit-feel-brief",
                }
            )

        comp = hit_card.get("composite")
        if comp is not None and float(comp) < 3.5:
            _add_bridge("打击感 E1–E8 综合分低于 3.5，建议桥接 game-hit-feel-brief 定方案并由 game-hit-feel-add 落地四档反馈。")

    # 7. HUD flicker bridge hint
    if float(ta.get("hud_edge_stability") if ta.get("hud_edge_stability") is not None else 1.0) < 0.85:
        _add_bridge("检测到 HUD 边带随震屏晃动或闪烁，建议桥接 game-ui-eval / game-ui-add 隔离相机震屏层与 UI 画布。")

    blocking = [d for d in drafts if d.get("blocking")]
    return drafts, blocking, bridges


def score_video_probe(
    probe: Mapping[str, Any],
    *,
    genre: Optional[str] = None,
    hit_feel: Optional[str] = None,
    runs_records: Optional[Sequence[Mapping[str, Any]]] = None,
    manual_overrides: Optional[Mapping[str, Any]] = None,
    calibrated: bool = False,
    rules: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Score a video_probe output into M1-M6 + E1-E8 scorecards, finding drafts, and Scheme A evidence_patch."""
    _validate_probe_input(probe)
    loaded_rules = rules if rules is not None else schema.load_rules_json()
    vde_rules = loaded_rules["video_dynamic_eval"]
    hfe_rules = loaded_rules["hit_feel_eval"]

    cfg = probe.get("config") or {}
    resolved_genre = _normalize_genre(genre or cfg.get("genre") or "action")
    resolved_hf = hit_feel if hit_feel is not None else cfg.get("hit_feel", "auto")

    runs_signals = _extract_runs_signals(runs_records)
    overrides = _merge_manual_and_runs(runs_signals, manual_overrides)
    ignored_manual_overrides: List[Dict[str, str]] = []
    telemetry_xc = _build_telemetry_cross_check(
        probe,
        runs_signals,
        vde_rules["genre_profiles"][resolved_genre],
        vde_rules["safety_redlines"],
    )

    dynamic_card, a4_meta = _score_track_a_m1_m6(
        probe,
        resolved_genre,
        vde_rules,
        overrides,
        calibrated=bool(calibrated),
        ignored_manual_overrides=ignored_manual_overrides,
        telemetry_xc=telemetry_xc,
    )
    hit_card = _score_track_b_e1_e8(
        probe,
        resolved_genre,
        resolved_hf,
        hfe_rules,
        overrides,
        calibrated=bool(calibrated),
        ignored_manual_overrides=ignored_manual_overrides,
        telemetry_xc=telemetry_xc,
    )
    drafts, blocking_redlines, bridge_hints = _collect_findings_and_bridges(
        probe,
        resolved_genre,
        dynamic_card,
        hit_card,
        a4_meta,
        vde_rules,
        hfe_rules,
        overrides,
        telemetry_xc=telemetry_xc,
    )
    if telemetry_xc is not None:
        dynamic_card["telemetry_cross_check"] = dict(telemetry_xc)

    # Build Scheme A backward-compatible evidence_patch
    ta = probe.get("track_a") or {}
    audio = ta.get("audio") or {}
    d3_bot_max = float(hfe_rules["caps"]["scheme_a_d3_bot_max"])
    ref_full = _make_ref(probe)

    if hit_card["applicable"] and hit_card["composite"] is not None:
        raw_d3 = float(hit_card["composite"])
        d3_bot_applied = (not calibrated) and raw_d3 > d3_bot_max
        d3_suggested: Optional[float] = min(raw_d3, d3_bot_max) if not calibrated else raw_d3
        d3_ev_level = "E3" if calibrated else "E2"
    else:
        m3_score = dynamic_card["metrics"]["M3"]["score"]
        raw_d3 = float(m3_score) if m3_score is not None else None
        d3_bot_applied = (not calibrated) and (raw_d3 is not None) and raw_d3 > d3_bot_max
        d3_suggested = (min(raw_d3, d3_bot_max) if not calibrated else raw_d3) if raw_d3 is not None else None
        d3_ev_level = "E2" if raw_d3 is not None else "E0"

    freeze_ms = float(ta.get("freeze_run_max_ms") or 0.0)
    black_cnt = int(ta.get("black_frame_count") or 0)
    black_ratio = float(ta.get("black_frame_ratio") or 0.0)
    g_prof_d12 = vde_rules["genre_profiles"][resolved_genre]
    d12_freeze_fault, d12_black_fault, _d12_still_exempt = _classify_freeze_fault(
        ta, g_prof_d12, vde_rules["safety_redlines"]
    )
    idle_hold_exempt = bool(telemetry_xc and telemetry_xc.get("idle_or_capture_hold_exempt"))
    d12_blocking = bool((d12_freeze_fault or d12_black_fault) and not idle_hold_exempt)
    m1_obs_missing = bool(_missing_required_obs(ta, "M1"))
    m4_obs_missing = bool(_missing_required_obs(ta, "M4"))

    patch_metrics: Dict[str, Any] = {}
    if not m4_obs_missing:
        patch_metrics["art_static_area_ratio"] = {
            "value": a4_meta["static_area_ratio"],
            "reference": ref_full,
            "reason": a4_meta["note"],
            "genre_limit": a4_meta["genre_limit"],
            "a4_cap_triggered": a4_meta["a4_cap_triggered"],
            "genre_exemption": a4_meta["genre_exemption"],
        }

    evidence_patch: Dict[str, Any] = {
        "source": "video-eval-v1.1",
        "genre": resolved_genre,
        "calibrated": bool(calibrated),
        "reference": ref_full,
        "metrics": patch_metrics,
        "dimension_evidence": {
            "D11A": {
                "A4": {
                    "suggested_score": a4_meta["suggested_score"],
                    "static_area_ratio": a4_meta["static_area_ratio"],
                    "genre_limit": a4_meta["genre_limit"],
                    "a4_cap_triggered": a4_meta["a4_cap_triggered"],
                    "a4_cap_value": a4_meta["a4_cap_value"],
                    "genre_exemption": a4_meta["genre_exemption"],
                    "evidence_level": "E3" if a4_meta["static_area_ratio"] is not None else "E0",
                    "reference": ref_full,
                    "deduction_note": a4_meta["note"],
                }
            },
            "D3": {
                "suggested_score": d3_suggested,
                "raw_hit_feel_composite": hit_card["composite"],
                "bot_cap_applied": d3_bot_applied,
                "bot_cap_value": d3_bot_max,
                "hit_feel_mode": hit_card["mode"],
                "evidence_level": d3_ev_level,
                "reference": ref_full,
            },
            "D4": {
                "vfx_burst_count": int(ta.get("vfx_burst_count") or 0),
                "vfx_peak_coverage": float(ta.get("vfx_peak_coverage") or 0.0),
                "reference": ref_full,
                "note": "爆发前兆与视觉反馈可读性辅助参考（仍须结合玩法实测）",
            },
            "D12": {
                "freeze_run_max_ms": freeze_ms,
                "black_frame_count": black_cnt,
                "black_frame_ratio": black_ratio,
                "blocking_defect": d12_blocking,
                "evidence_level": "E0" if m1_obs_missing else "E3",
                "observation_missing": m1_obs_missing,
                "reference": ref_full,
            },
            "D11B": {
                "has_audio": bool(audio.get("has_audio")),
                "active_audio_ratio": audio.get("active_audio_ratio"),
                "clipping_ratio": audio.get("clipping_ratio"),
                "status": "measured" if audio.get("has_audio") else "untested",
                "evidence_level": "E2" if audio.get("has_audio") else "E0",
                "reference": ref_full,
            },
        },
    }

    out_payload: Dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "source_video": str((probe.get("metadata") or {}).get("path") or ""),
        "genre": resolved_genre,
        "calibrated": bool(calibrated),
        "dynamic_scorecard": dynamic_card,
        "hit_feel_scorecard": hit_card,
        "evidence_patch": evidence_patch,
        "findings_drafts": drafts,
        "blocking_redlines": blocking_redlines,
        "passed": len(blocking_redlines) == 0,
        "ignored_manual_overrides": ignored_manual_overrides,
        "bridge_hints": bridge_hints,
        "honest_boundaries": probe.get("honest_boundaries") or {},
    }
    if telemetry_xc is not None:
        out_payload["telemetry_cross_check"] = dict(telemetry_xc)
    return out_payload
