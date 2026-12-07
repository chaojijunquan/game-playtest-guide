"""7-profile platform gate engine (internal, poki, ios, wechat, wechat_ua, steam_demo, steam_release).

Implements:
- Weighted total, D11A floor, A1-A6 subanchor floors & overrides, D3 floor,
  gameplay group subtotal, all-dims floor, D12/D2 floors, per-dimension targets
- Normal-load 0-error check, review dispute check, active confirmed P0 / blocking B check
- Full platform veto checks (internal warning-on-missing, Poki, iOS, WeChat 22-32 + perf/package,
  Steam v01-v15 with S0/S1/S2 stage applicability)
- Steam ST1-ST12 applicability matrix (S0/S1/S2), including steam_overlay_ok S1 warning vs S2 fail,
  has_mature_content null->untested, gamepad_text_input_ok "n/a", and change_log audit
- Strict five-state priority: fail > untested > pass; blocking_reasons only includes fail & untested.
"""

from __future__ import annotations

import statistics
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .schema import (
    ALL_DIMS,
    BLOCKING_STATUSES,
    BOT_ONLY_CEILING,
    BOT_SUBJECTIVE_CAP,
    D11A_SUB_WEIGHTS,
    D11A_SUBANCHORS,
    EVIDENCE_CAPS,
    MISSING_SUBMETRIC_CAPS,
    SCORING_VERSION_SCHEME_A,
    STEAM_EXTERNAL_ACTION_NOTICE,
    STEAM_VETO_PREFIX_MAP,
    STEAM_VETO_STAGE_APPLICABILITY,
    SUBJECTIVE_DIMS,
    combine_statuses,
    get_core_dims,
    load_rules_json,
    round_half_up,
)
from .scorer import compute_weighted_scores, evaluate_human_calibration

_VALID_STEAM_STAGES = frozenset({"S0", "S1", "S2"})

_A6_LEGIBILITY_KEYS = (
    "thumb_128_ok",
    "art_thumb_128_ok",
    "capsule_small_120x45_legible",
    "capsule_120x45_readable",
    "logo_legible_120x45",
    "min_size_legible",
    "readable_120x45",
)

_STEAM_REQUIRED_ASSETS: Dict[str, Tuple[int, int]] = {
    "header_capsule": (920, 430),
    "small_capsule": (462, 174),
    "main_capsule": (1232, 706),
    "vertical_capsule": (748, 896),
    "library_capsule": (600, 900),
    "library_header": (920, 430),
    "library_hero": (3840, 1240),
}

_STEAM_TRAILER_FPS = (30, 29.97, 60, 59.94)
_STEAM_TRAILER_CONTAINERS = ("mov", "wmv", "mp4")
_STEAM_TRAILER_AUDIO_KHZ = (44.1, 48, 48.0)

_CHANGE_LOG_REQUIRED_FIELDS = ("field", "old", "new", "approved_by", "reason", "at")


def _as_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _non_empty_str(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _add_check(
    checks: List[Dict[str, Any]],
    blocking_reasons: List[str],
    check_id: str,
    label: str,
    status: str,
    detail: str,
    section: str,
) -> None:
    checks.append(
        {
            "id": check_id,
            "label": label,
            "status": status,
            "detail": detail,
            "section": section,
        }
    )
    if status in BLOCKING_STATUSES:
        blocking_reasons.append(detail)


def _resolve_profile_and_stage(
    config: Mapping[str, Any],
    rules: Mapping[str, Any],
) -> Tuple[str, Optional[str]]:
    gate_cfg = config.get("gate") if isinstance(config.get("gate"), Mapping) else {}
    profile_cfg = config.get("profile") if isinstance(config.get("profile"), Mapping) else {}

    plat = gate_cfg.get("platform_profile")
    stage = profile_cfg.get("stage") if profile_cfg.get("stage") is not None else gate_cfg.get("stage")

    if not plat:
        if profile_cfg.get("platform") == "steam":
            if stage == "S1":
                plat = "steam_demo"
            elif stage == "S2":
                plat = "steam_release"
            else:
                plat = "steam_demo"
        else:
            plat = "internal"

    plat_str = str(plat)
    if plat_str.startswith("steam") and (stage is None or str(stage).strip() == ""):
        p_spec = rules.get("platforms", {}).get(plat_str, {})
        stage = p_spec.get("platform_extras", {}).get("stage")
        if not stage:
            stage = "S2" if plat_str == "steam_release" else "S1"

    return plat_str, str(stage).strip() if stage is not None and str(stage).strip() else None


def _resolve_thresholds(
    platform_profile: str,
    stage: Optional[str],
    config: Mapping[str, Any],
    rules: Mapping[str, Any],
) -> Dict[str, Any]:
    """Normalize thresholds from playtest-rules.v1.2.json + config.gate overrides."""
    base_spec = rules.get("platforms", {}).get(platform_profile)
    if not isinstance(base_spec, Mapping):
        base_spec = rules.get("platforms", {}).get("internal", {})

    gate_cfg = config.get("gate") if isinstance(config.get("gate"), Mapping) else {}
    extras = dict(base_spec.get("platform_extras") or {})

    # Start with single-source-of-truth defaults from rules JSON
    t: Dict[str, Any] = {
        "weighted_min": base_spec.get("weighted_min"),
        "d11a_min": base_spec.get("d11a_min"),
        "a_sub_min": base_spec.get("a_sub_min"),
        "a_sub_overrides": dict(base_spec.get("a_sub_overrides") or {}),
        "d3_min": base_spec.get("d3_min"),
        "gameplay_group_min": base_spec.get("gameplay_group_min"),
        "all_dims_min": base_spec.get("all_dims_min"),
        "d12_min": base_spec.get("d12_min"),
        "d2_min": base_spec.get("d2_min"),
        "dimension_targets": dict(base_spec.get("dimension_targets") or {}),
        "require_human_calibration": bool(base_spec.get("require_human_calibration", False)),
        "normal_load_errors_max": int(base_spec.get("normal_load_errors_max", 0)),
        "veto_keys": list(base_spec.get("veto_keys") or []),
        "platform_extras": extras,
        "steam_thresholds": dict(
            extras.get("thresholds") or rules.get("steam", {}).get("thresholds") or {}
        ),
        "change_log": list(gate_cfg.get("change_log") or []),
    }

    # Snapshot canonical baseline before applying config.gate overrides (for change_log audit)
    baseline_scalars = {
        k: t[k]
        for k in (
            "weighted_min",
            "d11a_min",
            "a_sub_min",
            "d3_min",
            "gameplay_group_min",
            "all_dims_min",
            "d12_min",
            "d2_min",
            "require_human_calibration",
            "normal_load_errors_max",
        )
    }
    baseline_a_sub_overrides = dict(t["a_sub_overrides"])
    baseline_dim_targets = dict(t["dimension_targets"])
    baseline_steam_thresholds = dict(t["steam_thresholds"])

    # Apply overrides from config.gate (supporting flat, platform-keyed, and S1/S2 stage-keyed forms)
    def _pick_override(val: Any) -> Optional[float]:
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            return float(val)
        if isinstance(val, Mapping):
            if stage and stage in val and isinstance(val[stage], (int, float)):
                return float(val[stage])
            if platform_profile in val and isinstance(val[platform_profile], (int, float)):
                return float(val[platform_profile])
        return None

    for key in ("weighted_min", "weighted_average_min"):
        if key in gate_cfg:
            ov = _pick_override(gate_cfg[key])
            if ov is not None:
                t["weighted_min"] = ov

    if "d11a_min" in gate_cfg:
        ov = _pick_override(gate_cfg["d11a_min"])
        if ov is not None:
            t["d11a_min"] = ov

    if isinstance(gate_cfg.get("art_minima"), Mapping):
        am = gate_cfg["art_minima"].get(platform_profile)
        if isinstance(am, Mapping):
            if _as_float(am.get("D11A")) is not None:
                t["d11a_min"] = float(am["D11A"])
            if _as_float(am.get("subanchor_min")) is not None:
                t["a_sub_min"] = float(am["subanchor_min"])
            if isinstance(am.get("subanchors"), Mapping):
                t["a_sub_overrides"].update({k: float(v) for k, v in am["subanchors"].items()})

    if "a_sub_min" in gate_cfg:
        raw_asub = gate_cfg["a_sub_min"]
        if isinstance(raw_asub, (int, float)) and not isinstance(raw_asub, bool):
            t["a_sub_min"] = float(raw_asub)
        elif isinstance(raw_asub, Mapping) and stage and isinstance(raw_asub.get(stage), Mapping):
            st_sub = raw_asub[stage]
            if _as_float(st_sub.get("all")) is not None:
                t["a_sub_min"] = float(st_sub["all"])
            for k, v in st_sub.items():
                if k != "all" and _as_float(v) is not None:
                    t["a_sub_overrides"][k] = float(v)

    for cfg_key, target_key in (
        ("d3_min", "d3_min"),
        ("gameplay_group_min", "gameplay_group_min"),
        ("all_dims_min", "all_dims_min"),
        ("d12_min", "d12_min"),
        ("d2_min", "d2_min"),
    ):
        if cfg_key in gate_cfg:
            ov = _pick_override(gate_cfg[cfg_key])
            if ov is not None:
                t[target_key] = ov

    if "d12_d2_min" in gate_cfg:
        ov = _pick_override(gate_cfg["d12_d2_min"])
        if ov is not None:
            t["d12_min"] = ov
            t["d2_min"] = ov

    if isinstance(gate_cfg.get("dimension_targets"), Mapping):
        dt = gate_cfg["dimension_targets"]
        # Platform-keyed (art-first.yaml)
        if platform_profile in dt and isinstance(dt[platform_profile], Mapping):
            for d_k, d_v in dt[platform_profile].items():
                fv = _as_float(d_v)
                if fv is not None:
                    t["dimension_targets"][d_k] = fv
        # Dimension-keyed (flat or S1/S2 stage-keyed)
        for d_k in ALL_DIMS:
            if d_k in dt:
                val = dt[d_k]
                if isinstance(val, Mapping) and stage and stage in val:
                    fv = _as_float(val[stage])
                    if fv is not None:
                        t["dimension_targets"][d_k] = fv
                else:
                    fv = _as_float(val)
                    if fv is not None:
                        t["dimension_targets"][d_k] = fv

    if isinstance(gate_cfg.get("require_human_calibration"), bool):
        t["require_human_calibration"] = gate_cfg["require_human_calibration"]

    if isinstance(gate_cfg.get("normal_load_errors_max"), int):
        t["normal_load_errors_max"] = gate_cfg["normal_load_errors_max"]

    # Steam-specific numeric thresholds override from config.gate
    st_keys = (
        "st1_min_clean_install_runs",
        "st1_min_session_minutes",
        "st2_min_fps_avg_1080p",
        "st2_max_p95_frame_ms",
        "st2_min_deck_fps_800p",
        "st3_min_text_px_1280x800",
        "st3_official_floor_px",
        "st5_min_testers",
        "st5_min_hours",
        "st5_min_median_h",
        "st6_min_testers",
        "st6_min_rate",
        "st7_min_testers",
        "st7_range_min",
        "st8_min_all_ages_screenshots",
        "required_platforms",
        "required_languages",
        "human_calibration_min_reviewers",
    )
    nested_st_maps: List[Mapping[str, Any]] = []
    for nested_k in ("steam_thresholds", "thresholds"):
        if isinstance(gate_cfg.get(nested_k), Mapping):
            nested_st_maps.append(gate_cfg[nested_k])
    for sk in st_keys:
        if sk in gate_cfg and gate_cfg[sk] is not None:
            t["steam_thresholds"][sk] = gate_cfg[sk]
        else:
            for nmap in nested_st_maps:
                if sk in nmap and nmap[sk] is not None:
                    t["steam_thresholds"][sk] = nmap[sk]
                    break

    # Detect ANY modified default threshold so mandatory change_log audit can enforce governance
    def _vals_equal(a: Any, b: Any) -> bool:
        if isinstance(a, bool) or isinstance(b, bool):
            return type(a) is type(b) and a == b
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return abs(float(a) - float(b)) <= 1e-9
        return a == b

    modified_thresholds: List[Dict[str, Any]] = []
    for k, base_v in baseline_scalars.items():
        cur_v = t.get(k)
        if not _vals_equal(base_v, cur_v):
            modified_thresholds.append({"field": k, "default": base_v, "actual": cur_v})
    for sub_k in sorted(set(baseline_a_sub_overrides.keys()) | set(t["a_sub_overrides"].keys())):
        if not _vals_equal(baseline_a_sub_overrides.get(sub_k), t["a_sub_overrides"].get(sub_k)):
            modified_thresholds.append(
                {
                    "field": f"a_sub_overrides.{sub_k}",
                    "default": baseline_a_sub_overrides.get(sub_k),
                    "actual": t["a_sub_overrides"].get(sub_k),
                }
            )
    for dim_k in sorted(set(baseline_dim_targets.keys()) | set(t["dimension_targets"].keys())):
        if not _vals_equal(baseline_dim_targets.get(dim_k), t["dimension_targets"].get(dim_k)):
            modified_thresholds.append(
                {
                    "field": f"dimension_targets.{dim_k}",
                    "default": baseline_dim_targets.get(dim_k),
                    "actual": t["dimension_targets"].get(dim_k),
                }
            )
    for st_k in sorted(set(baseline_steam_thresholds.keys()) | set(t["steam_thresholds"].keys())):
        if not _vals_equal(baseline_steam_thresholds.get(st_k), t["steam_thresholds"].get(st_k)):
            modified_thresholds.append(
                {
                    "field": st_k,
                    "default": baseline_steam_thresholds.get(st_k),
                    "actual": t["steam_thresholds"].get(st_k),
                }
            )
    t["modified_thresholds"] = modified_thresholds

    return t


def _extract_scores_and_subanchors(
    merged: Mapping[str, Any],
) -> Tuple[Dict[str, Optional[float]], Dict[str, Optional[float]], bool]:
    dims_map = merged.get("dimensions") or merged.get("dims") or {}
    scores: Dict[str, Optional[float]] = {}
    subanchors: Dict[str, Optional[float]] = {}
    has_subanchors = False

    if isinstance(dims_map, Mapping):
        for dim in ALL_DIMS:
            entry = dims_map.get(dim)
            if isinstance(entry, Mapping):
                val = None
                for k in ("effective_score", "final_score", "score"):
                    fv = _as_float(entry.get(k))
                    if fv is not None:
                        val = fv
                        break
                scores[dim] = val
                if dim == "D11A" and isinstance(entry.get("subanchors"), Mapping):
                    has_subanchors = True
                    for sub in D11A_SUBANCHORS:
                        se = entry["subanchors"].get(sub)
                        if isinstance(se, Mapping):
                            sv = None
                            for k in ("effective_score", "final_score", "score"):
                                fsv = _as_float(se.get(k))
                                if fsv is not None:
                                    sv = fsv
                                    break
                            subanchors[sub] = sv
                        else:
                            subanchors[sub] = _as_float(se)
            else:
                scores[dim] = _as_float(entry)

    if not has_subanchors and isinstance(merged.get("d11a"), Mapping):
        d11a_subs = merged["d11a"].get("subanchors")
        if isinstance(d11a_subs, Mapping):
            has_subanchors = True
            for sub in D11A_SUBANCHORS:
                se = d11a_subs.get(sub)
                if isinstance(se, Mapping):
                    subanchors[sub] = _as_float(
                        se.get("effective_score") if "effective_score" in se else se.get("score")
                    )
                else:
                    subanchors[sub] = _as_float(se)

    return scores, subanchors, has_subanchors


def _find_active_blocking_findings(findings: Any) -> List[Dict[str, Any]]:
    if findings is None:
        return []
    if isinstance(findings, Mapping) and isinstance(findings.get("items"), list):
        items = findings["items"]
    elif isinstance(findings, Sequence) and not isinstance(findings, (str, bytes)):
        items = list(findings)
    else:
        return []

    blockers: List[Dict[str, Any]] = []
    for item in items:
        if not isinstance(item, Mapping):
            continue
        status = str(item.get("status") or "").strip().lower()
        if status != "active":
            continue
        ev_status = str(item.get("evidence_status") or "").strip().lower()
        conf = str(item.get("confidence") or "").strip().lower()
        is_confirmed = (ev_status == "confirmed") or (conf == "confirmed")
        if not is_confirmed:
            continue
        ftype = str(item.get("type") or "").strip().upper()
        if ftype == "P0" or (ftype == "B" and item.get("blocking") is True):
            blockers.append(dict(item))
    return blockers


def _lookup_veto_value(veto_map: Mapping[str, Any], key: str) -> Any:
    """Resolve a veto key across plain, Steam v01..v15 prefixed, and WeChat aliases."""
    candidates = [key]
    if key in STEAM_VETO_PREFIX_MAP:
        candidates.append(STEAM_VETO_PREFIX_MAP[key])
    if key == "similar_code":
        candidates.append("wechat_similar_code")
    for cand in candidates:
        if cand in veto_map:
            return veto_map[cand]
    return None


def _is_veto_hit(val: Any) -> Optional[bool]:
    """Return True if veto hit, False if cleared, None if untested."""
    if val is None:
        return None
    if isinstance(val, bool):
        return val
    if isinstance(val, Sequence) and not isinstance(val, (str, bytes)):
        return len(val) > 0
    return bool(val)


def _evaluate_steam_st_checks(
    stage: str,
    steam_ev: Mapping[str, Any],
    thresholds: Mapping[str, Any],
    rules: Mapping[str, Any],
    checks: List[Dict[str, Any]],
    blocking_reasons: List[str],
) -> None:
    """Evaluate Steam ST1-ST12 checks strictly following the S0/S1/S2 applicability matrix."""
    if stage not in _VALID_STEAM_STAGES:
        if not any(c.get("id") == "steam_stage_valid" for c in checks):
            _add_check(
                checks,
                blocking_reasons,
                "steam_stage_valid",
                "Steam 阶段枚举校验",
                "fail",
                f"Steam 非法阶段枚举：{stage!r}（仅允许 S0 / S1 / S2，严禁跳过 ST1–ST12）",
                "steam",
            )
        return
    applicability = rules.get("steam", {}).get("applicability", {}).get(stage, {})
    st_t = thresholds["steam_thresholds"]

    build = steam_ev.get("build") if isinstance(steam_ev.get("build"), Mapping) else {}
    inp = steam_ev.get("input") if isinstance(steam_ev.get("input"), Mapping) else {}
    deck = inp.get("deck") if isinstance(inp.get("deck"), Mapping) else {}
    playtest_5h = steam_ev.get("playtest_5h") if isinstance(steam_ev.get("playtest_5h"), Mapping) else {}
    retention_2h = steam_ev.get("retention_2h") if isinstance(steam_ev.get("retention_2h"), Mapping) else {}
    demo = steam_ev.get("demo") if isinstance(steam_ev.get("demo"), Mapping) else {}
    ai_disc = steam_ev.get("ai_disclosure") if isinstance(steam_ev.get("ai_disclosure"), Mapping) else {}
    survey = steam_ev.get("content_survey") if isinstance(steam_ev.get("content_survey"), Mapping) else {}
    assets = steam_ev.get("store_assets") if isinstance(steam_ev.get("store_assets"), Mapping) else {}

    def _na_or_active(st_id: str, label: str) -> bool:
        mode = applicability.get(st_id, "not_applicable")
        if mode != "check":
            _add_check(
                checks,
                blocking_reasons,
                f"steam_{st_id.lower()}",
                f"Steam {st_id} {label}",
                "not_applicable",
                f"{stage} 档不适用 {st_id}",
                "steam",
            )
            return False
        return True

    # --- ST1: Clean install, launch, menu exit, platforms, steam_overlay_ok ---
    if _na_or_active("ST1", "安装启动退出与覆盖层"):
        sub_statuses: List[str] = []
        sub_notes: List[str] = []

        min_runs = int(st_t.get("st1_min_clean_install_runs", 10))
        runs_val = build.get("clean_install_runs")
        if runs_val is None:
            sub_statuses.append("untested")
            sub_notes.append("clean_install_runs 未测")
        elif int(runs_val) < min_runs:
            sub_statuses.append("fail")
            sub_notes.append(f"干净安装次数 {runs_val} < {min_runs}")
        else:
            sub_statuses.append("pass")

        for bkey, expect_val, desc in (
            ("launched_via_steam_5min", True, "经 Steam 启动玩满 5 分钟"),
            ("menu_exit_ok", True, "菜单退出不崩溃"),
            ("third_party_installer", False, "无第三方安装器"),
            ("redistributables_ok", True, "运行库已配置"),
            ("clean_install_win64_ok", True, "Win64 干净安装通过"),
        ):
            v = build.get(bkey)
            if v is None:
                sub_statuses.append("untested")
                sub_notes.append(f"{bkey} 未测")
            elif v is not expect_val:
                sub_statuses.append("fail")
                sub_notes.append(f"{desc} 不达标 ({bkey}={v})")
            else:
                sub_statuses.append("pass")

        for ckey in ("crash_count", "error_count"):
            cv = build.get(ckey)
            if cv is None:
                sub_statuses.append("untested")
                sub_notes.append(f"{ckey} 未测")
            elif int(cv) > 0:
                sub_statuses.append("fail")
                sub_notes.append(f"{ckey}={cv} > 0")
            else:
                sub_statuses.append("pass")

        # Platforms must match required_platforms exactly
        req_plats = list(st_t.get("required_platforms") or ["windows_x64"])
        plats = build.get("platforms")
        if plats is None:
            sub_statuses.append("untested")
            sub_notes.append("build.platforms 未测")
        elif not isinstance(plats, Sequence) or isinstance(plats, str) or set(plats) != set(req_plats):
            sub_statuses.append("fail")
            sub_notes.append(f"build.platforms={plats} 与要求 {req_plats} 不一致")
        else:
            sub_statuses.append("pass")

        # steam_overlay_ok special rule: null->untested; S1 false+note->warning, false+no note->fail; S2 false->fail
        overlay_ok = build.get("steam_overlay_ok")
        overlay_note = build.get("steam_overlay_note")
        if overlay_ok is None:
            ov_status = "untested"
            ov_detail = "ST1 Steam 覆盖层未测（steam_overlay_ok 为 null）"
        elif overlay_ok is True:
            ov_status = "pass"
            ov_detail = "Steam 覆盖层（Shift+Tab）可用"
        else:
            if stage == "S1":
                if _non_empty_str(overlay_note):
                    ov_status = "warning"
                    ov_detail = f"S1 Steam 覆盖层不可用但已写明原因：{overlay_note}"
                else:
                    ov_status = "fail"
                    ov_detail = "S1 Steam 覆盖层不可用且缺少 steam_overlay_note 说明"
            else:
                ov_status = "fail"
                ov_detail = "S2 正式发售档 Steam 覆盖层不可用（steam_overlay_ok=false）"

        _add_check(
            checks,
            blocking_reasons,
            "steam_st1_overlay",
            "Steam ST1 覆盖层（Shift+Tab）",
            ov_status,
            ov_detail,
            "steam",
        )
        sub_statuses.append(ov_status)
        if ov_status in ("fail", "untested", "warning"):
            sub_notes.append(ov_detail)

        st1_status = combine_statuses(sub_statuses)
        if st1_status == "pass" and "warning" in sub_statuses:
            st1_status = "warning"
        _add_check(
            checks,
            blocking_reasons,
            "steam_st1",
            "Steam ST1 安装启动退出",
            st1_status,
            "ST1 通过" if not sub_notes else "；".join(sub_notes),
            "steam",
        )

    # --- ST2: Performance @ Min Spec & Deck ---
    if _na_or_active("ST2", "性能与帧时间"):
        s_list: List[str] = []
        notes: List[str] = []
        min_fps = float(st_t.get("st2_min_fps_avg_1080p", 60))
        max_ms = float(st_t.get("st2_max_p95_frame_ms", 20))
        deck_fps_min = float(st_t.get("st2_min_deck_fps_800p", 30))

        fps_v = _as_float(build.get("min_spec_fps_avg_1080p"))
        if fps_v is None:
            s_list.append("untested")
            notes.append("min_spec_fps_avg_1080p 未测")
        elif fps_v < min_fps:
            s_list.append("fail")
            notes.append(f"1080p 最低配置平均帧率 {fps_v:.1f} < {min_fps:.0f}")
        else:
            s_list.append("pass")

        p95_v = _as_float(build.get("min_spec_p95_frame_ms"))
        if p95_v is None:
            s_list.append("untested")
            notes.append("min_spec_p95_frame_ms 未测")
        elif p95_v > max_ms:
            s_list.append("fail")
            notes.append(f"1080p P95 帧时间 {p95_v:.1f}ms > {max_ms:.0f}ms")
        else:
            s_list.append("pass")

        if deck.get("declared") is True:
            dfps = _as_float(deck.get("fps_800p"))
            if dfps is None:
                s_list.append("untested")
                notes.append("已声明 Deck 支持但 deck.fps_800p 未测")
            elif dfps < deck_fps_min:
                s_list.append("fail")
                notes.append(f"Deck 800p FPS {dfps:.1f} < {deck_fps_min:.0f}")
            else:
                s_list.append("pass")

            no_warn = deck.get("no_unsupported_warning")
            if no_warn is None:
                s_list.append("untested")
                notes.append("deck.no_unsupported_warning 未测")
            elif no_warn is not True:
                s_list.append("fail")
                notes.append("Deck 弹出不支持设备警告")
            else:
                s_list.append("pass")

        st2_status = combine_statuses(s_list)
        _add_check(
            checks,
            blocking_reasons,
            "steam_st2",
            "Steam ST2 性能与帧时间",
            st2_status,
            "ST2 达标" if not notes else "；".join(notes),
            "steam",
        )

    # --- ST3: Text Readability @ 1280x800 ---
    if _na_or_active("ST3", "1280x800 最小字高"):
        min_px = float(st_t.get("st3_min_text_px_1280x800", 12))
        txt_px = _as_float(deck.get("min_text_px_1280x800"))
        if txt_px is None:
            st3_status = "untested"
            st3_detail = "ST3 1280x800 最小字高未测"
        elif txt_px < min_px:
            st3_status = "fail"
            st3_detail = f"ST3 1280x800 最小字高 {txt_px:.1f}px < {min_px:.0f}px"
        else:
            st3_status = "pass"
            st3_detail = f"ST3 最小字高 {txt_px:.1f}px >= {min_px:.0f}px"
        _add_check(checks, blocking_reasons, "steam_st3", "Steam ST3 字号可读性", st3_status, st3_detail, "steam")

    # --- ST4: Input (KBM + Controller + gamepad_text_input_ok) ---
    if _na_or_active("ST4", "键鼠与手柄输入"):
        s_list = []
        notes = []
        if "text_input_controller_ok" in inp and "gamepad_text_input_ok" not in inp:
            notes.append("检测到已弃用键 input.text_input_controller_ok，请改用 input.gamepad_text_input_ok")

        req_bools: List[Tuple[str, str]] = [
            ("kbm_full", "键鼠全程可玩"),
            ("kbm_rebinding", "键鼠支持改键"),
        ]
        if stage == "S2":
            req_bools.extend(
                [
                    ("controller_full", "手柄全程可玩"),
                    ("controller_default_config_all_content", "默认手柄配置覆盖全部内容"),
                    ("glyphs_match_device", "按键图标随设备切换"),
                ]
            )

        for key, label in req_bools:
            v = inp.get(key)
            if v is None:
                s_list.append("untested")
                notes.append(f"input.{key} 未测")
            elif v is not True:
                s_list.append("fail")
                notes.append(f"{label} 不达标 (input.{key}={v})")
            else:
                s_list.append("pass")

        # gamepad_text_input_ok: bool | "n/a" | None (S2 required, S1 optional)
        gti = inp.get("gamepad_text_input_ok")
        if isinstance(gti, str) and gti.strip().lower() == "n/a":
            gti_status = "not_applicable"
            gti_detail = "游戏无手柄文字输入（gamepad_text_input_ok='n/a'）"
        elif gti is True:
            gti_status = "pass"
            gti_detail = "手柄文字输入通过"
        elif gti is False:
            gti_status = "fail"
            gti_detail = "手柄文字输入不通过（gamepad_text_input_ok=false）"
        else:
            if stage == "S2":
                gti_status = "untested"
                gti_detail = "S2 必填项 input.gamepad_text_input_ok 未测"
            else:
                gti_status = "not_applicable"
                gti_detail = "S1 档 gamepad_text_input_ok 选填"

        _add_check(
            checks,
            blocking_reasons,
            "steam_st4_gamepad_text",
            "Steam ST4 手柄文字输入",
            gti_status,
            gti_detail,
            "steam",
        )
        s_list.append(gti_status)
        if gti_status in ("fail", "untested"):
            notes.append(gti_detail)

        st4_status = combine_statuses(s_list)
        _add_check(
            checks,
            blocking_reasons,
            "steam_st4",
            "Steam ST4 输入完整性",
            st4_status,
            "ST4 通过" if not notes else "；".join(notes),
            "steam",
        )

    # --- ST5: Human 5h Playtest (S2 mandatory) ---
    if _na_or_active("ST5", "真人 5 小时试玩证据"):
        min_testers = int(st_t.get("st5_min_testers", 3))
        min_hours = float(st_t.get("st5_min_hours", 5.0))
        min_med_h = float(st_t.get("st5_min_median_h", 4.5))
        build_id = str(build.get("build_id") or "").strip()

        raw_testers = playtest_5h.get("testers") if isinstance(playtest_5h.get("testers"), list) else []
        valid_by_tester: Dict[str, float] = {}
        duplicate_count = 0
        build_mismatch = False
        for t_rec in raw_testers:
            if not isinstance(t_rec, Mapping):
                continue
            tid = _non_empty_str(t_rec.get("tester_id"))
            rec_path = _non_empty_str(t_rec.get("recording_path"))
            log_path = _non_empty_str(t_rec.get("log_path"))
            t_bid = str(t_rec.get("build_id") or "").strip()
            hrs = _as_float(t_rec.get("hours_played"))
            fin = t_rec.get("finished") is True
            last_new = _as_float(t_rec.get("last_new_content_at_h"))
            if not (tid and rec_path and log_path and t_bid and hrs is not None and last_new is not None):
                continue
            if build_id and t_bid != build_id:
                build_mismatch = True
                continue
            if hrs >= min_hours or fin:
                tid_norm = str(t_rec["tester_id"]).strip().lower()
                if tid_norm in valid_by_tester:
                    duplicate_count += 1
                    valid_by_tester[tid_norm] = min(valid_by_tester[tid_norm], last_new)
                else:
                    valid_by_tester[tid_norm] = last_new

        valid_last_new = list(valid_by_tester.values())
        if build_mismatch and len(valid_last_new) < min_testers:
            st5_status = "fail"
            st5_detail = f"ST5 试玩构建号与送审构建 ({build_id}) 不一致"
        elif len(valid_last_new) < min_testers:
            st5_status = "untested"
            dup_note = f"（已剔除 {duplicate_count} 条重复 tester_id）" if duplicate_count else ""
            st5_detail = f"ST5 真人 5 小时去重有效证据仅 {len(valid_last_new)} 人{dup_note}，要求 >= {min_testers} 人"
        else:
            med_h = statistics.median(valid_last_new)
            if med_h < min_med_h:
                st5_status = "fail"
                st5_detail = f"ST5 最后新内容时间中位 {med_h:.2f}h < {min_med_h:.1f}h"
            else:
                st5_status = "pass"
                st5_detail = f"ST5 通过（去重 {len(valid_last_new)} 人，最后新内容中位 {med_h:.2f}h）"
        _add_check(checks, blocking_reasons, "steam_st5", "Steam ST5 真人 5 小时试玩", st5_status, st5_detail, "steam")

    # --- ST6: First 2h Retention (S2) ---
    if _na_or_active("ST6", "前 2 小时留存"):
        min_testers = int(st_t.get("st6_min_testers", 4))
        min_rate = float(st_t.get("st6_min_rate", 0.70))
        raw_testers = retention_2h.get("testers") if isinstance(retention_2h.get("testers"), list) else []

        has_softlock_or_loss = False
        valid_by_tester_st6: Dict[str, Dict[str, bool]] = {}
        duplicate_st6 = 0
        missing_video_st6 = 0
        for t_rec in raw_testers:
            if not isinstance(t_rec, Mapping):
                continue
            if t_rec.get("softlock") is True or t_rec.get("save_loss") is True:
                has_softlock_or_loss = True
            has_core_fields = (
                _non_empty_str(t_rec.get("tester_id"))
                and isinstance(t_rec.get("continue_at_2h"), bool)
                and isinstance(t_rec.get("softlock"), bool)
                and isinstance(t_rec.get("save_loss"), bool)
            )
            if not has_core_fields:
                continue
            has_video = any(
                _non_empty_str(t_rec.get(vk))
                for vk in ("recording_path", "video_path", "video", "recording")
            )
            if not has_video:
                missing_video_st6 += 1
                continue
            tid_norm = str(t_rec["tester_id"]).strip().lower()
            cont_val = bool(t_rec["continue_at_2h"])
            if tid_norm in valid_by_tester_st6:
                duplicate_st6 += 1
                valid_by_tester_st6[tid_norm]["continue_at_2h"] = (
                    valid_by_tester_st6[tid_norm]["continue_at_2h"] and cont_val
                )
            else:
                valid_by_tester_st6[tid_norm] = {"continue_at_2h": cont_val}

        valid_t = list(valid_by_tester_st6.values())
        if has_softlock_or_loss:
            st6_status = "fail"
            st6_detail = "ST6 前 2 小时存在卡关/软锁或丢档"
        elif len(valid_t) < min_testers:
            st6_status = "untested"
            extra_notes: List[str] = []
            if duplicate_st6:
                extra_notes.append(f"已剔除 {duplicate_st6} 条重复 tester_id")
            if missing_video_st6:
                extra_notes.append(f"{missing_video_st6} 条缺少录像路径未计入")
            suffix = f"（{'；'.join(extra_notes)}）" if extra_notes else ""
            st6_detail = f"ST6 前 2 小时留存去重有效样本 {len(valid_t)} 人{suffix}，要求 >= {min_testers} 人且每条须含录像路径"
        else:
            cont_rate = sum(1 for x in valid_t if x.get("continue_at_2h") is True) / len(valid_t)
            if cont_rate + 1e-9 < min_rate:
                st6_status = "fail"
                st6_detail = f"ST6 2 小时愿意继续率 {cont_rate:.0%} < {min_rate:.0%}"
            else:
                st6_status = "pass"
                st6_detail = f"ST6 通过（去重 {len(valid_t)} 人，继续率 {cont_rate:.0%}）"
        _add_check(checks, blocking_reasons, "steam_st6", "Steam ST6 前 2 小时留存", st6_status, st6_detail, "steam")

    # --- ST7: Demo Check (S1) ---
    if _na_or_active("ST7", "Demo 合规与体验时长"):
        min_testers = int(st_t.get("st7_min_testers", 3))
        rng = st_t.get("st7_range_min", [30, 60])
        lo_m, hi_m = float(rng[0]), float(rng[1])
        s_list = []
        notes = []

        for key, expect, desc in (
            ("is_free", True, "Demo 必须免费"),
            ("has_iap", False, "Demo 不得含内购"),
            ("has_ads", False, "Demo 不得含广告"),
            ("asks_for_review", False, "Demo 不得求评测"),
            ("capsule_marked_demo", True, "胶囊标明 Demo"),
            ("is_part_of_full_game", True, "Demo 为正式版一段"),
            ("ends_with_hook", True, "Demo 结尾有正式版钩子"),
        ):
            v = demo.get(key)
            if v is None:
                s_list.append("untested")
                notes.append(f"demo.{key} 未测")
            elif v is not expect:
                s_list.append("fail")
                notes.append(f"{desc} 不达标 (demo.{key}={v})")
            else:
                s_list.append("pass")

        tc = demo.get("tester_count")
        if tc is None or int(tc) < min_testers:
            s_list.append("untested")
            notes.append(f"ST7 Demo 真人样本 {tc or 0} 人，要求 >= {min_testers} 人")
        else:
            s_list.append("pass")

        med_m = _as_float(demo.get("median_playtime_min"))
        if med_m is None:
            s_list.append("untested")
            notes.append("demo.median_playtime_min 未测")
        elif med_m < lo_m or med_m > hi_m:
            s_list.append("fail")
            notes.append(f"ST7 Demo 中位游玩时长 {med_m:.1f} 分钟不在 [{lo_m:.0f}, {hi_m:.0f}] 内")
        else:
            s_list.append("pass")

        st7_status = combine_statuses(s_list)
        _add_check(
            checks,
            blocking_reasons,
            "steam_st7",
            "Steam ST7 Demo 试玩检查",
            st7_status,
            "ST7 通过" if not notes else "；".join(notes),
            "steam",
        )

    # --- ST8: Store Assets, Screenshots, Trailer ---
    if _na_or_active("ST8", "商店素材与预告片"):
        s_list = []
        notes = []

        for a_key, (req_w, req_h) in _STEAM_REQUIRED_ASSETS.items():
            a_obj = assets.get(a_key)
            if not isinstance(a_obj, Mapping) or a_obj.get("present") is None:
                s_list.append("untested")
                notes.append(f"store_assets.{a_key} 未测")
                continue
            if a_obj.get("present") is not True:
                s_list.append("fail")
                notes.append(f"store_assets.{a_key} 缺失")
                continue
            w, h = a_obj.get("width"), a_obj.get("height")
            if w != req_w or h != req_h:
                s_list.append("fail")
                notes.append(f"{a_key} 尺寸 {w}x{h} != {req_w}x{req_h}")
            if a_obj.get("text_violation") is None or a_obj.get("pg13_ok") is None:
                s_list.append("untested")
                notes.append(f"{a_key} text_violation/pg13_ok 未测")
            elif a_obj.get("text_violation") is True or a_obj.get("pg13_ok") is False:
                s_list.append("fail")
                notes.append(f"{a_key} 含违规文案或非 PG-13")
            else:
                s_list.append("pass")
            if a_key == "library_hero":
                sa = a_obj.get("safe_area_ok")
                if sa is None:
                    s_list.append("untested")
                    notes.append("library_hero.safe_area_ok 未测")
                elif sa is not True:
                    s_list.append("fail")
                    notes.append("library_hero.safe_area_ok=False（未落在中心 860x380 安全区）")
            if a_key == "small_capsule":
                legible: Optional[bool] = None
                for lkey in (
                    "capsule_small_120x45_legible",
                    "capsule_120x45_readable",
                    "logo_legible_120x45",
                    "min_size_legible",
                    "readable_120x45",
                ):
                    if isinstance(a_obj.get(lkey), bool):
                        legible = a_obj[lkey]
                        break
                if legible is None:
                    for lkey in ("capsule_small_120x45_legible", "capsule_120x45_readable", "min_size_legible"):
                        if isinstance(assets.get(lkey), bool):
                            legible = assets[lkey]
                            break
                if legible is None:
                    s_list.append("untested")
                    notes.append("small_capsule 最小尺寸 120x45 可读性未测")
                elif legible is not True:
                    s_list.append("fail")
                    notes.append("small_capsule 最小尺寸 120x45 不可辨（legible=False）")
                else:
                    s_list.append("pass")

        # library_logo
        logo = assets.get("library_logo")
        if not isinstance(logo, Mapping) or logo.get("present") is None:
            s_list.append("untested")
            notes.append("store_assets.library_logo 未测")
        elif logo.get("present") is not True or logo.get("has_alpha") is not True or (
            logo.get("width") != 1280 and logo.get("height") != 720
        ):
            s_list.append("fail")
            notes.append("store_assets.library_logo 须为透明 PNG 且宽 1280 或高 720")
        else:
            s_list.append("pass")

        # screenshots
        shots = assets.get("screenshots")
        min_all_ages = int(st_t.get("st8_min_all_ages_screenshots", 4))
        if not isinstance(shots, Mapping):
            s_list.append("untested")
            notes.append("store_assets.screenshots 未测")
        else:
            sc = shots.get("count")
            sw = shots.get("min_width")
            sh = shots.get("min_height")
            sg = shots.get("all_gameplay")
            saa = shots.get("all_ages_count")
            if any(x is None for x in (sc, sw, sh, sg, saa)):
                s_list.append("untested")
                notes.append("store_assets.screenshots 字段不全")
            elif int(sc) < 5 or int(sw) < 1920 or int(sh) < 1080 or sg is not True or int(saa) < min_all_ages:
                s_list.append("fail")
                notes.append("store_assets.screenshots 不满足 >=5 张、>=1920x1080、全实机及全年龄要求")
            else:
                s_list.append("pass")

        # trailer
        tr = assets.get("trailer")
        if not isinstance(tr, Mapping) or tr.get("present") is None:
            s_list.append("untested")
            notes.append("store_assets.trailer 未测")
        elif (
            tr.get("present") is not True
            or tr.get("gameplay_first") is not True
            or (_as_float(tr.get("width")) or 99999) > 1920
            or (_as_float(tr.get("height")) or 99999) > 1080
            or tr.get("fps") not in _STEAM_TRAILER_FPS
            or (_as_float(tr.get("bitrate_kbps")) or 0) < 5000
            or str(tr.get("container") or "").lower() not in _STEAM_TRAILER_CONTAINERS
            or tr.get("audio_khz") not in _STEAM_TRAILER_AUDIO_KHZ
        ):
            s_list.append("fail")
            notes.append("store_assets.trailer 不满足规格或首个非实机玩法")
        else:
            s_list.append("pass")

        # tags / english / description match
        tags_c = assets.get("tags_count")
        if tags_c is None:
            s_list.append("untested")
            notes.append("store_assets.tags_count 未测")
        elif int(tags_c) < 5:
            s_list.append("fail")
            notes.append(f"tags_count={tags_c} < 5")
        else:
            s_list.append("pass")

        for bkey in ("english_text_filled", "description_matches_build"):
            bv = assets.get(bkey)
            if bv is None:
                s_list.append("untested")
                notes.append(f"store_assets.{bkey} 未测")
            elif bv is not True:
                s_list.append("fail")
                notes.append(f"store_assets.{bkey}=False")
            else:
                s_list.append("pass")

        st8_status = combine_statuses(s_list)
        _add_check(
            checks,
            blocking_reasons,
            "steam_st8",
            "Steam ST8 商店素材与预告片",
            st8_status,
            "ST8 通过" if not notes else "；".join(notes),
            "steam",
        )

    # --- ST9: Languages ---
    if _na_or_active("ST9", "语言一致性与首发语言"):
        req_langs = set(st_t.get("required_languages") or ["english", "schinese"])
        listed = build.get("languages_listed")
        in_build = build.get("languages_in_build")
        if listed is None or in_build is None:
            st9_status = "untested"
            st9_detail = "ST9 languages_listed / languages_in_build 未测"
        else:
            s_listed = set(listed)
            s_in = set(in_build)
            if not s_listed.issubset(s_in):
                st9_status = "fail"
                st9_detail = f"ST9 商店列出语言 {sorted(s_listed - s_in)} 未在构建中提供"
            elif not req_langs.issubset(s_in) or not req_langs.issubset(s_listed):
                st9_status = "fail"
                st9_detail = f"ST9 未覆盖首发必需语言 {sorted(req_langs)}"
            else:
                st9_status = "pass"
                st9_detail = f"ST9 通过（语言：{sorted(s_listed)}）"
        _add_check(checks, blocking_reasons, "steam_st9", "Steam ST9 语言核验", st9_status, st9_detail, "steam")

    # --- ST10: Content Survey (with has_mature_content) & AI Disclosure ---
    if _na_or_active("ST10", "内容调查与 AI 披露"):
        s_list = []
        notes = []

        # content_survey
        gen_done = survey.get("general_done")
        mat_done = survey.get("mature_done")
        has_mat = survey.get("has_mature_content")
        access_path = survey.get("reviewer_access_path")

        if gen_done is None:
            s_list.append("untested")
            notes.append("content_survey.general_done 未测")
        elif gen_done is not True:
            s_list.append("fail")
            notes.append("content_survey.general_done=False")
        else:
            s_list.append("pass")

        if mat_done is None:
            s_list.append("untested")
            notes.append("content_survey.mature_done 未测")
        elif mat_done is not True:
            s_list.append("fail")
            notes.append("content_survey.mature_done=False")
        else:
            s_list.append("pass")

        if has_mat is None:
            s_list.append("untested")
            notes.append("content_survey.has_mature_content 为 null（未测）")
        elif has_mat is True:
            if mat_done is True and _non_empty_str(access_path):
                s_list.append("pass")
            else:
                s_list.append("fail")
                notes.append("has_mature_content=True 但缺少 mature_done=True 或 reviewer_access_path")
        else:
            s_list.append("pass")

        # ai_disclosure
        uses_pre = ai_disc.get("uses_pregenerated_ai")
        if uses_pre is None:
            s_list.append("untested")
            notes.append("ai_disclosure.uses_pregenerated_ai 未测")
        elif uses_pre is True:
            if ai_disc.get("survey_pregenerated_checked") is not True or not _non_empty_str(
                ai_disc.get("survey_description")
            ):
                s_list.append("fail")
                notes.append("使用预生成 AI 内容但未勾选披露或缺少说明")
            else:
                s_list.append("pass")
        else:
            s_list.append("pass")

        uses_live = ai_disc.get("uses_live_generated_ai")
        if uses_live is None:
            s_list.append("untested")
            notes.append("ai_disclosure.uses_live_generated_ai 未测")
        elif uses_live is True:
            if not _non_empty_str(ai_disc.get("guardrails_description")):
                s_list.append("fail")
                notes.append("使用实时生成 AI 但缺少防护措施说明")
            else:
                s_list.append("pass")
        else:
            s_list.append("pass")

        if not _non_empty_str(ai_disc.get("ledger_path")):
            s_list.append("untested")
            notes.append("ai_disclosure.ledger_path 未填")
        else:
            s_list.append("pass")

        for bkey, expect, desc in (
            ("ledger_matches_survey", True, "AI 台账与问卷一致"),
            ("watermark_or_prompt_residue", False, "无 AI 水印或提示词残留"),
            ("rights_cleared", True, "素材版权清晰"),
        ):
            v = ai_disc.get(bkey)
            if v is None:
                s_list.append("untested")
                notes.append(f"ai_disclosure.{bkey} 未测")
            elif v is not expect:
                s_list.append("fail")
                notes.append(f"{desc} 不达标 (ai_disclosure.{bkey}={v})")
            else:
                s_list.append("pass")

        st10_status = combine_statuses(s_list)
        _add_check(
            checks,
            blocking_reasons,
            "steam_st10",
            "Steam ST10 内容调查与 AI 披露",
            st10_status,
            "ST10 通过" if not notes else "；".join(notes),
            "steam",
        )

    # --- ST11: Min Spec & Store Consistency ---
    if _na_or_active("ST11", "系统需求与构建一致"):
        s_list = []
        notes = []
        if not _non_empty_str(build.get("min_spec")):
            s_list.append("untested")
            notes.append("build.min_spec 未填")
        else:
            s_list.append("pass")
        if not _non_empty_str(build.get("build_id")):
            s_list.append("untested")
            notes.append("build.build_id 未填")
        else:
            s_list.append("pass")
        st11_status = combine_statuses(s_list)
        _add_check(
            checks,
            blocking_reasons,
            "steam_st11",
            "Steam ST11 最低配置与构建标识",
            st11_status,
            "ST11 通过" if not notes else "；".join(notes),
            "steam",
        )

    # --- ST12: Local Save & Steam Cloud (S2) ---
    if _na_or_active("ST12", "本地存档与云存档"):
        s_list = []
        notes = []
        lso = build.get("local_save_ok")
        if lso is None:
            s_list.append("untested")
            notes.append("build.local_save_ok 未测")
        elif lso is not True:
            s_list.append("fail")
            notes.append("本地存档强退会丢进度")
        else:
            s_list.append("pass")

        scd = build.get("steam_cloud_declared")
        if scd is None:
            s_list.append("untested")
            notes.append("build.steam_cloud_declared 未测")
        elif scd is True:
            scs = build.get("steam_cloud_sync_ok")
            if scs is None:
                s_list.append("untested")
                notes.append("声明云存档但 steam_cloud_sync_ok 未测")
            elif scs is not True:
                s_list.append("fail")
                notes.append("Steam Cloud 两机同步失败")
            else:
                s_list.append("pass")
        else:
            s_list.append("pass")

        st12_status = combine_statuses(s_list)
        _add_check(
            checks,
            blocking_reasons,
            "steam_st12",
            "Steam ST12 存档与云同步",
            st12_status,
            "ST12 通过" if not notes else "；".join(notes),
            "steam",
        )


def evaluate_gate(
    metrics: Optional[Mapping[str, Any]],
    merged: Mapping[str, Any],
    config: Optional[Mapping[str, Any]],
    evidence: Optional[Mapping[str, Any]] = None,
    findings: Optional[Any] = None,
    calibration: Optional[Any] = None,
    steam_evidence: Optional[Mapping[str, Any]] = None,
    rules: Optional[Mapping[str, Any]] = None,
    strict_evidence: bool = True,
    video_eval: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Evaluate 7-profile release gate and return standardized gate-result dictionary."""
    cfg = config if isinstance(config, Mapping) else {}
    ev = evidence if isinstance(evidence, Mapping) else {}
    rules_dict = dict(rules) if rules is not None else load_rules_json()

    platform_profile, stage = _resolve_profile_and_stage(cfg, rules_dict)
    thresholds = _resolve_thresholds(platform_profile, stage, cfg, rules_dict)

    is_steam = platform_profile.startswith("steam") or (
        isinstance(cfg.get("profile"), Mapping) and cfg["profile"].get("platform") == "steam"
    )
    is_wechat = platform_profile in ("wechat", "wechat_ua")
    is_s0 = is_steam and stage == "S0"

    scoring_version = str(
        merged.get("scoring_version") or cfg.get("scoring_version") or SCORING_VERSION_SCHEME_A
    )
    genre = merged.get("genre") or cfg.get("genre")
    core_dims = get_core_dims(rules_dict, genre=genre, config=cfg) if genre else ("D1", "D2", "D11A", "D12")

    gate_cfg = cfg.get("gate") if isinstance(cfg.get("gate"), Mapping) else {}
    not_applicable: List[str] = list(merged.get("not_applicable") or [])
    if isinstance(gate_cfg.get("not_applicable"), Sequence) and not isinstance(gate_cfg.get("not_applicable"), str):
        for d in gate_cfg["not_applicable"]:
            if str(d) not in not_applicable:
                not_applicable.append(str(d))

    scores, subanchors, has_subanchors = _extract_scores_and_subanchors(merged)

    checks: List[Dict[str, Any]] = []
    blocking_reasons: List[str] = []

    # Resolve Steam evidence early (needed for A6 readability & error count inspection)
    resolved_steam_ev = steam_evidence
    if resolved_steam_ev is None and isinstance(ev.get("steam"), Mapping):
        resolved_steam_ev = ev["steam"]
    if resolved_steam_ev is None and isinstance(cfg.get("evidence"), Mapping) and isinstance(cfg["evidence"].get("steam"), Mapping):
        resolved_steam_ev = cfg["evidence"]["steam"]

    # Validate Steam stage enum & profile consistency (NEVER silently skip ST1-ST12 on illegal stage!)
    steam_stage_error: Optional[str] = None
    if is_steam:
        if stage not in _VALID_STEAM_STAGES:
            steam_stage_error = f"Steam 非法阶段枚举：{stage!r}（仅允许 S0 / S1 / S2，禁止跳过检查）"
        elif platform_profile == "steam_demo" and stage != "S1":
            steam_stage_error = f"Steam 档位与阶段不一致：steam_demo 仅允许 S1，实传 {stage!r}"
        elif platform_profile == "steam_release" and stage != "S2":
            steam_stage_error = f"Steam 档位与阶段不一致：steam_release 仅允许 S2，实传 {stage!r}"
        if steam_stage_error:
            _add_check(
                checks,
                blocking_reasons,
                "steam_stage_valid",
                "Steam 阶段枚举校验",
                "fail",
                steam_stage_error,
                "steam",
            )

    # Strict calibration resolution (NEVER trust bare boolean `merged["calibrated"] = True` without real records!)
    # Rule 07 L104: resolve current evaluation round and require same-round non-empty round on records!
    min_rev = int(thresholds["steam_thresholds"].get("human_calibration_min_reviewers", 3))
    cal_source = calibration if calibration is not None else merged.get("calibration")
    if cal_source is None and isinstance(ev.get("calibration"), Mapping):
        cal_source = ev["calibration"]
    declared_round_pairs: List[Tuple[str, str, str]] = []
    _round_candidates: Tuple[Tuple[str, Any], ...] = (
        ("merged", merged.get("round")),
        ("metrics", metrics.get("round") if isinstance(metrics, Mapping) else None),
        (
            "metrics.summary",
            (metrics.get("summary") or {}).get("round")
            if isinstance(metrics, Mapping) and isinstance(metrics.get("summary"), Mapping)
            else None,
        ),
        ("evidence", ev.get("round")),
        (
            "steam_evidence",
            resolved_steam_ev.get("round") if isinstance(resolved_steam_ev, Mapping) else None,
        ),
        ("config", cfg.get("round")),
    )
    for _src_name, _raw_r in _round_candidates:
        if isinstance(_raw_r, str) and _raw_r.strip():
            _clean_r = _raw_r.strip()
            declared_round_pairs.append((_src_name, _clean_r, _clean_r.casefold()))

    _unique_norm_rounds = sorted({norm for _, _, norm in declared_round_pairs})
    if len(_unique_norm_rounds) > 1:
        _conflict_desc = "、".join(f"{src}={raw}" for src, raw, _ in declared_round_pairs)
        cal_info: Dict[str, Any] = {
            "valid": False,
            "source": "round_conflict",
            "reviewer_count": 0,
            "reason": (
                f"检测到跨轮材料冲突（{_conflict_desc}；冲突轮次集合：{_unique_norm_rounds}），"
                "禁止使用跨轮评分或校准材料放行"
            ),
            "subjective_dim_unlocks": {d: False for d in SUBJECTIVE_DIMS},
            "subanchor_scores": {},
            "reviewers": [],
            "round": None,
            "round_conflict": _unique_norm_rounds,
        }
    else:
        if len(_unique_norm_rounds) == 1:
            eval_round: Optional[str] = declared_round_pairs[0][1]
        elif isinstance(cal_source, Mapping) and isinstance(cal_source.get("round"), str) and cal_source["round"].strip():
            eval_round = cal_source["round"].strip()
        else:
            eval_round = None
        cal_info = evaluate_human_calibration(cal_source, min_reviewers=min_rev, target_round=eval_round)
    calibrated = bool(cal_info["valid"])
    dim_unlocks = (
        cal_info.get("subjective_dim_unlocks")
        if isinstance(cal_info.get("subjective_dim_unlocks"), Mapping)
        else {}
    )

    # Extract evidence levels for all dims & D11A subanchors (NEVER trust legacy cached scores over E0/E1/E2!)
    _ev_rank = {"E0": 0, "E1": 1, "E2": 2, "E3": 3}

    def _norm_ev_lvl(raw_lvl: Any) -> Optional[str]:
        if isinstance(raw_lvl, str):
            u = raw_lvl.strip().upper()
            if u in _ev_rank:
                return u
        return None

    def _pick_stricter_ev(cur: Optional[str], cand: Optional[str]) -> Optional[str]:
        if cand is None:
            return cur
        if cur is None:
            return cand
        return cand if _ev_rank[cand] < _ev_rank[cur] else cur

    dim_ev_levels: Dict[str, Optional[str]] = {d: None for d in ALL_DIMS}
    sub_ev_levels: Dict[str, Optional[str]] = {s: None for s in D11A_SUBANCHORS}

    merged_dims_map = merged.get("dimensions") or merged.get("dims")
    if isinstance(merged_dims_map, Mapping):
        for dim in ALL_DIMS:
            entry = merged_dims_map.get(dim)
            if isinstance(entry, Mapping):
                lvl = _norm_ev_lvl(entry.get("evidence_level") or entry.get("evidence"))
                dim_ev_levels[dim] = _pick_stricter_ev(dim_ev_levels[dim], lvl)
                if dim == "D11A" and isinstance(entry.get("subanchors"), Mapping):
                    for sub in D11A_SUBANCHORS:
                        se = entry["subanchors"].get(sub)
                        if isinstance(se, Mapping):
                            slvl = _norm_ev_lvl(se.get("evidence_level") or se.get("evidence"))
                            sub_ev_levels[sub] = _pick_stricter_ev(sub_ev_levels[sub], slvl)
    if isinstance(merged.get("d11a"), Mapping) and isinstance(merged["d11a"].get("subanchors"), Mapping):
        for sub in D11A_SUBANCHORS:
            se = merged["d11a"]["subanchors"].get(sub)
            if isinstance(se, Mapping):
                slvl = _norm_ev_lvl(se.get("evidence_level") or se.get("evidence"))
                sub_ev_levels[sub] = _pick_stricter_ev(sub_ev_levels[sub], slvl)
    if isinstance(ev.get("evidence_levels"), Mapping):
        for dim in ALL_DIMS:
            lvl = _norm_ev_lvl(ev["evidence_levels"].get(dim))
            dim_ev_levels[dim] = _pick_stricter_ev(dim_ev_levels[dim], lvl)
    if isinstance(ev.get("dimensions"), Mapping):
        for dim in ALL_DIMS:
            entry = ev["dimensions"].get(dim)
            if isinstance(entry, Mapping):
                lvl = _norm_ev_lvl(entry.get("evidence_level") or entry.get("evidence"))
                dim_ev_levels[dim] = _pick_stricter_ev(dim_ev_levels[dim], lvl)
                if dim == "D11A" and isinstance(entry.get("subanchors"), Mapping):
                    for sub in D11A_SUBANCHORS:
                        se = entry["subanchors"].get(sub)
                        if isinstance(se, Mapping):
                            slvl = _norm_ev_lvl(se.get("evidence_level") or se.get("evidence"))
                            sub_ev_levels[sub] = _pick_stricter_ev(sub_ev_levels[sub], slvl)

    # Detect explicit A6 128x128 thumbnail / 120x45 small-capsule unreadability across merged, evidence & steam assets
    def _detect_a6_unreadable() -> bool:
        containers: List[Mapping[str, Any]] = []
        dims_m = merged.get("dimensions") or merged.get("dims")
        if isinstance(dims_m, Mapping) and isinstance(dims_m.get("D11A"), Mapping):
            d11a_m = dims_m["D11A"]
            if isinstance(d11a_m.get("subanchors"), Mapping) and isinstance(d11a_m["subanchors"].get("A6"), Mapping):
                containers.append(d11a_m["subanchors"]["A6"])
            containers.append(d11a_m)
        if isinstance(merged.get("d11a"), Mapping):
            d11a_m2 = merged["d11a"]
            if isinstance(d11a_m2.get("subanchors"), Mapping) and isinstance(d11a_m2["subanchors"].get("A6"), Mapping):
                containers.append(d11a_m2["subanchors"]["A6"])
        if isinstance(ev.get("dimensions"), Mapping) and isinstance(ev["dimensions"].get("D11A"), Mapping):
            ev_d11a = ev["dimensions"]["D11A"]
            if isinstance(ev_d11a.get("subanchors"), Mapping) and isinstance(ev_d11a["subanchors"].get("A6"), Mapping):
                containers.append(ev_d11a["subanchors"]["A6"])
        if isinstance(ev.get("metrics"), Mapping):
            ev_met = ev["metrics"]
            for ak in _A6_LEGIBILITY_KEYS:
                raw_v = ev_met.get(ak)
                if raw_v is False:
                    return True
                if isinstance(raw_v, Mapping) and raw_v.get("value") is False:
                    return True
        if isinstance(resolved_steam_ev, Mapping) and isinstance(resolved_steam_ev.get("store_assets"), Mapping):
            sa_map = resolved_steam_ev["store_assets"]
            containers.append(sa_map)
            if isinstance(sa_map.get("small_capsule"), Mapping):
                containers.append(sa_map["small_capsule"])
        for cont in containers:
            for ak in _A6_LEGIBILITY_KEYS:
                if cont.get(ak) is False:
                    return True
        return False

    # Re-enforce evidence-level caps on A1-A6 subanchors first
    ev_caps_map = rules_dict.get("evidence_caps", EVIDENCE_CAPS)
    if has_subanchors:
        for sub in D11A_SUBANCHORS:
            slvl = sub_ev_levels.get(sub)
            if slvl == "E0":
                subanchors[sub] = None
            elif slvl in ev_caps_map and ev_caps_map[slvl] is not None and subanchors.get(sub) is not None:
                subanchors[sub] = min(float(subanchors[sub]), float(ev_caps_map[slvl]))

    a6_unreadable = _detect_a6_unreadable()
    if a6_unreadable:
        if subanchors.get("A6") is not None and subanchors["A6"] > 3.0:
            subanchors["A6"] = 3.0
        elif has_subanchors and subanchors.get("A6") is None and sub_ev_levels.get("A6") != "E0":
            subanchors["A6"] = 3.0

    if has_subanchors and not bool(dim_unlocks.get("D11A", False)):
        if subanchors.get("A6") is not None and float(subanchors["A6"]) > BOT_SUBJECTIVE_CAP:
            subanchors["A6"] = BOT_SUBJECTIVE_CAP

    # P1-4: ALWAYS re-synthesize D11A conservatively from effective A1-A6 subanchors when present
    # (NEVER trust a stale higher parent D11A score!)
    if has_subanchors:
        sub_weights_map = rules_dict.get("d11a_sub_weights", D11A_SUB_WEIGHTS)
        w_sum = 0.0
        w_tot = 0
        missing_subs_gate: List[str] = []
        for sk in D11A_SUBANCHORS:
            sv = subanchors.get(sk)
            if sv is None:
                missing_subs_gate.append(sk)
            else:
                w_sk = int(sub_weights_map.get(sk, D11A_SUB_WEIGHTS[sk]))
                w_sum += float(sv) * w_sk
                w_tot += w_sk
        if w_tot == 0:
            scores["D11A"] = None
        else:
            synth_d11a = w_sum / float(w_tot)
            if missing_subs_gate:
                synth_d11a = min(synth_d11a, float(MISSING_SUBMETRIC_CAPS["D11A"]))
            if scores.get("D11A") is None or float(scores["D11A"]) > synth_d11a:
                scores["D11A"] = synth_d11a

    # P1-4: Re-enforce evidence-level caps (E0 -> None/untested, E1 -> 3.5, E2 -> 4.5) on ALL dimensions
    for dim in ALL_DIMS:
        dlvl = dim_ev_levels.get(dim)
        if dlvl == "E0":
            scores[dim] = None
        elif dlvl in ev_caps_map and ev_caps_map[dlvl] is not None and scores.get(dim) is not None:
            scores[dim] = min(float(scores[dim]), float(ev_caps_map[dlvl]))

    # Re-enforce Bot 4.0 subjective cap per dimension BEFORE computing weighted scores (NEVER blindly trust merged!)
    for sdim in SUBJECTIVE_DIMS:
        if scores.get(sdim) is not None and not bool(dim_unlocks.get(sdim, False)):
            if float(scores[sdim]) > BOT_SUBJECTIVE_CAP:
                scores[sdim] = BOT_SUBJECTIVE_CAP

    weighted = compute_weighted_scores(
        scores,
        not_applicable=not_applicable,
        scoring_version=scoring_version,
        weights=gate_cfg.get("weights") if isinstance(gate_cfg.get("weights"), Mapping) else None,
        core_dims=core_dims,
    )

    weighted_score = weighted["total"]
    measured_avg = weighted["measured_avg"]
    incomplete = bool(weighted["incomplete"])
    group_scores = weighted["groups"]
    legacy_equal_avg = weighted["legacy_equal_avg"]
    na_set = set(weighted["not_applicable"])
    applicable_dims = [d for d in ALL_DIMS if d not in na_set]

    # Normal load error count resolution: strictly distinguish explicit measured 0 vs missing (None)
    err_candidates: List[int] = []
    if isinstance(metrics, Mapping):
        msum = metrics.get("summary") if isinstance(metrics.get("summary"), Mapping) else metrics
        for k in ("errors_under_normal_load", "normal_load_errors"):
            if isinstance(msum.get(k), (int, float)) and not isinstance(msum.get(k), bool):
                err_candidates.append(max(0, int(msum[k])))
    for mk in ("errors_under_normal_load", "normal_load_errors"):
        if isinstance(merged.get(mk), (int, float)) and not isinstance(merged.get(mk), bool):
            err_candidates.append(max(0, int(merged[mk])))
    if isinstance(ev.get("metrics"), Mapping):
        for ek in ("normal_load_errors", "errors_under_normal_load"):
            nle = ev["metrics"].get(ek)
            if isinstance(nle, Mapping) and isinstance(nle.get("value"), (int, float)) and not isinstance(nle.get("value"), bool):
                err_candidates.append(max(0, int(nle["value"])))
            elif isinstance(nle, (int, float)) and not isinstance(nle, bool):
                err_candidates.append(max(0, int(nle)))
    if isinstance(resolved_steam_ev, Mapping) and isinstance(resolved_steam_ev.get("build"), Mapping):
        b = resolved_steam_ev["build"]
        for k in ("error_count", "crash_count"):
            if isinstance(b.get(k), (int, float)) and not isinstance(b.get(k), bool):
                err_candidates.append(max(0, int(b[k])))
    normal_load_errors: Optional[int] = max(err_candidates) if err_candidates else None

    # --- 1. Score & Threshold Checks (not_applicable for Steam S0) ---
    if is_s0:
        _add_check(
            checks,
            blocking_reasons,
            "weighted_score",
            "加权总分",
            "not_applicable",
            "S0 商店页公开前不算加权总分，仅查美术闸门与素材/内容调查合规",
            "score",
        )
    else:
        w_min = float(thresholds["weighted_min"])
        if weighted_score is None:
            w_st = "untested"
            w_det = f"加权总分未测（要求 >= {w_min:.2f}）"
        elif weighted_score + 1e-9 < w_min:
            w_st = "fail"
            w_det = f"加权总分 {round_half_up(weighted_score, 2):.2f} < {w_min:.2f}"
        elif incomplete:
            w_st = "untested"
            w_det = (
                f"已测加权分 {round_half_up(weighted_score, 2):.2f} >= {w_min:.2f}，"
                f"但存在未测维度 ({', '.join(weighted['untested_dims'])})，不完整不放行"
            )
        else:
            w_st = "pass"
            w_det = f"加权总分 {round_half_up(weighted_score, 2):.2f} >= {w_min:.2f}"
        _add_check(checks, blocking_reasons, "weighted_score", "加权总分", w_st, w_det, "score")

        # D11A floor
        d11a_min = float(thresholds["d11a_min"])
        d11a_val = scores.get("D11A")
        if d11a_val is None:
            st = "untested"
            det = f"D11A 未测（要求 >= {d11a_min:.1f}）"
        elif d11a_val + 1e-9 < d11a_min:
            st = "fail"
            det = f"D11A={round_half_up(d11a_val, 2):.2f} < 底线 {d11a_min:.1f}"
        else:
            st = "pass"
            det = f"D11A={round_half_up(d11a_val, 2):.2f} >= 底线 {d11a_min:.1f}"
        _add_check(checks, blocking_reasons, "d11a_min", "D11A 美术品质底线", st, det, "score")

        # A1-A6 subanchor floor + overrides
        a_min_default = thresholds.get("a_sub_min")
        a_overrides = thresholds.get("a_sub_overrides") or {}
        if a_min_default is not None:
            if has_subanchors:
                sub_statuses: List[str] = []
                sub_notes: List[str] = []
                for sub in D11A_SUBANCHORS:
                    req_sub = float(a_overrides.get(sub, a_min_default))
                    sv = subanchors.get(sub)
                    if sv is None:
                        sub_statuses.append("untested")
                        sub_notes.append(f"{sub} 未测（要求 >= {req_sub:.1f}）")
                    elif sv + 1e-9 < req_sub:
                        sub_statuses.append("fail")
                        if sub == "A6" and a6_unreadable:
                            sub_notes.append(f"A6={sv:.2f} < {req_sub:.1f}（128x128 缩略图或 120x45 胶囊不可辨，强制封顶 3.0）")
                        else:
                            sub_notes.append(f"{sub}={sv:.2f} < {req_sub:.1f}")
                    else:
                        sub_statuses.append("pass")
                a_st = combine_statuses(sub_statuses)
                _add_check(
                    checks,
                    blocking_reasons,
                    "d11a_subanchors",
                    "D11A 子锚点 A1–A6 底线",
                    a_st,
                    "A1–A6 全部达标" if not sub_notes else "；".join(sub_notes),
                    "score",
                )
            elif strict_evidence:
                _add_check(
                    checks,
                    blocking_reasons,
                    "d11a_subanchors",
                    "D11A 子锚点 A1–A6 底线",
                    "untested",
                    f"缺失 D11A 子锚点 A1–A6 数据（{platform_profile} 档要求全部子锚点 >= {float(a_min_default):.1f}），未测不放行",
                    "score",
                )
        if a6_unreadable and not has_subanchors:
            req_a6 = float(a_overrides.get("A6", a_min_default or 3.0))
            if 3.0 + 1e-9 < req_a6:
                _add_check(
                    checks,
                    blocking_reasons,
                    "a6_thumb_legibility",
                    "A6 缩略图/胶囊可读性",
                    "fail",
                    f"A6 128x128 缩略图或 120x45 胶囊不可辨，强制封顶 3.0 < {req_a6:.1f}",
                    "score",
                )

        # D3 floor
        d3_min = float(thresholds["d3_min"])
        d3_val = scores.get("D3")
        if "D3" in na_set:
            _add_check(checks, blocking_reasons, "d3_min", "D3 打击感底线", "not_applicable", "D3 不适用", "score")
        elif d3_val is None:
            _add_check(checks, blocking_reasons, "d3_min", "D3 打击感底线", "untested", f"D3 未测（要求 >= {d3_min:.1f}）", "score")
        elif d3_val + 1e-9 < d3_min:
            _add_check(checks, blocking_reasons, "d3_min", "D3 打击感底线", "fail", f"D3={d3_val:.2f} < {d3_min:.1f}", "score")
        else:
            _add_check(checks, blocking_reasons, "d3_min", "D3 打击感底线", "pass", f"D3={d3_val:.2f} >= {d3_min:.1f}", "score")

        # Gameplay group subtotal
        gp_min = thresholds.get("gameplay_group_min")
        if gp_min is None:
            _add_check(
                checks,
                blocking_reasons,
                "gameplay_group_min",
                "玩法组小计",
                "not_applicable",
                f"{platform_profile} 不单独设玩法组小计线",
                "score",
            )
        else:
            gp_val = group_scores.get("gameplay")
            gp_inc = weighted["group_incomplete"].get("gameplay", False)
            if gp_val is None:
                gp_st, gp_det = "untested", f"玩法组小计未测（要求 >= {float(gp_min):.1f}）"
            elif gp_val + 1e-9 < float(gp_min):
                gp_st, gp_det = "fail", f"玩法组小计 {round_half_up(gp_val, 2):.2f} < {float(gp_min):.1f}"
            elif gp_inc:
                gp_st, gp_det = "untested", f"玩法组存在未测维度（当前已测均值 {round_half_up(gp_val, 2):.2f}）"
            else:
                gp_st, gp_det = "pass", f"玩法组小计 {round_half_up(gp_val, 2):.2f} >= {float(gp_min):.1f}"
            _add_check(checks, blocking_reasons, "gameplay_group_min", "玩法组小计", gp_st, gp_det, "score")

        # All applicable dimensions floor
        all_min = float(thresholds["all_dims_min"])
        all_statuses: List[str] = []
        all_notes: List[str] = []
        for dim in applicable_dims:
            val = scores.get(dim)
            if val is None:
                all_statuses.append("untested")
                all_notes.append(f"{dim} 未测")
            elif val + 1e-9 < all_min:
                all_statuses.append("fail")
                all_notes.append(f"{dim}={val:.2f} < {all_min:.1f}")
            else:
                all_statuses.append("pass")
        _add_check(
            checks,
            blocking_reasons,
            "all_dims_min",
            "全维底线",
            combine_statuses(all_statuses),
            f"全部适用维度 >= {all_min:.1f}" if not all_notes else "；".join(all_notes),
            "score",
        )

        # D12 & D2 floors
        for dim, t_key, label in (
            ("D12", "d12_min", "D12 稳定与技术底线"),
            ("D2", "d2_min", "D2 操控响应底线"),
        ):
            req = float(thresholds[t_key])
            val = scores.get(dim)
            if val is None:
                _add_check(checks, blocking_reasons, t_key, label, "untested", f"{dim} 未测（要求 >= {req:.1f}）", "score")
            elif val + 1e-9 < req:
                _add_check(checks, blocking_reasons, t_key, label, "fail", f"{dim}={val:.2f} < {req:.1f}", "score")
            else:
                _add_check(checks, blocking_reasons, t_key, label, "pass", f"{dim}={val:.2f} >= {req:.1f}", "score")

        # Per-dimension targets: max(all_dims_min, dimension_targets[D])
        enable_per_dim = thresholds["platform_extras"].get("per_dimension_targets", True)
        if enable_per_dim:
            dt_map = thresholds.get("dimension_targets") or {}
            dt_statuses: List[str] = []
            dt_notes: List[str] = []
            for dim in applicable_dims:
                target = max(all_min, float(dt_map.get(dim, all_min)))
                val = scores.get(dim)
                if val is None:
                    dt_statuses.append("untested")
                    dt_notes.append(f"{dim} 未测（目标 >= {target:.1f}）")
                elif val + 1e-9 < target:
                    dt_statuses.append("fail")
                    dt_notes.append(f"{dim}={val:.2f} < 目标 {target:.1f}")
                else:
                    dt_statuses.append("pass")
            _add_check(
                checks,
                blocking_reasons,
                "dimension_targets",
                "平台逐维目标",
                combine_statuses(dt_statuses),
                "全部适用维度达到平台逐维目标" if not dt_notes else "；".join(dt_notes),
                "score",
            )
        else:
            _add_check(
                checks,
                blocking_reasons,
                "dimension_targets",
                "平台逐维目标",
                "not_applicable",
                f"{platform_profile} 档不启用逐维目标",
                "score",
            )

        # Core dims untested check
        untested_core = [d for d in core_dims if scores.get(d) is None]
        if untested_core:
            _add_check(
                checks,
                blocking_reasons,
                "core_dims_tested",
                "核心维度完整取证",
                "untested",
                f"核心维未测（阻断放行）：{', '.join(untested_core)}",
                "score",
            )
        else:
            _add_check(
                checks,
                blocking_reasons,
                "core_dims_tested",
                "核心维度完整取证",
                "pass",
                f"核心维 ({', '.join(core_dims)}) 均已取证",
                "score",
            )

        # Human calibration check (required on steam_release / S2)
        if thresholds["require_human_calibration"]:
            if calibrated:
                _add_check(
                    checks,
                    blocking_reasons,
                    "human_calibration",
                    "真人评分校准",
                    "pass",
                    cal_info["reason"],
                    "score",
                )
            else:
                cal_st = (
                    "untested"
                    if cal_info.get("round_conflict")
                    else (
                        "fail"
                        if (cal_source is False or merged.get("calibrated") is False)
                        else "untested"
                    )
                )
                _add_check(
                    checks,
                    blocking_reasons,
                    "human_calibration",
                    "真人评分校准",
                    cal_st,
                    f"{platform_profile} 要求同轮有效真人校准记录（严禁仅凭布尔 calibrated 放行）：{cal_info['reason']}",
                    "score",
                )

    # --- 2. Stability, Dispute & Active Findings Checks ---
    err_max = int(thresholds["normal_load_errors_max"])
    if not is_s0:
        if normal_load_errors is None:
            _add_check(
                checks,
                blocking_reasons,
                "normal_load_errors",
                "正常负载 0 报错",
                "untested",
                "正常负载报错数未测（缺失实测错误计数，严禁默认按 0 报错放行）",
                "quality",
            )
        elif normal_load_errors > err_max:
            _add_check(
                checks,
                blocking_reasons,
                "normal_load_errors",
                "正常负载 0 报错",
                "fail",
                f"正常负载报错数 {normal_load_errors} > {err_max}",
                "quality",
            )
        else:
            _add_check(
                checks,
                blocking_reasons,
                "normal_load_errors",
                "正常负载 0 报错",
                "pass",
                "正常负载 0 报错",
                "quality",
            )

    if merged.get("disputed") is True:
        _add_check(
            checks,
            blocking_reasons,
            "review_dispute",
            "主复评一致性",
            "fail",
            "主复评存在未解决分歧（均值差 > 0.3 或单项差 > 1.0，绝不取平均）",
            "quality",
        )

    merged_video_eval = merged.get("video_eval") if isinstance(merged.get("video_eval"), Mapping) else None
    effective_video = video_eval if isinstance(video_eval, Mapping) else merged_video_eval
    effective_findings = findings

    # B1: Aggregate unresolved video blocking findings from BOTH merged/primary AND explicit --video
    # so appending a clean --video NEVER overwrites or silently closes an earlier confirmed P0/B!
    v_blocking_items: List[Dict[str, Any]] = []
    seen_v_keys = set()

    def _draft_has_explicit_resolution(draft: Mapping[str, Any]) -> bool:
        if str(draft.get("verification") or "").strip().lower() == "resolved":
            return True
        resolved_by = str(draft.get("resolved_by") or "").strip()
        resolution_evidence = str(draft.get("resolution_evidence") or "").strip()
        return bool(resolved_by and resolution_evidence)

    def _collect_blocking_from_drafts(drafts_seq: Any, src_video: str) -> None:
        if not isinstance(drafts_seq, Sequence) or isinstance(drafts_seq, (str, bytes)):
            return
        for draft in drafts_seq:
            if not isinstance(draft, Mapping):
                continue
            status_val = str(draft.get("status") or "active").strip().lower()
            # B1/R2: a closed mark is only honored with a traceable explicit resolution record;
            # closed-without-evidence (or any conflict with an active mention) stays blocking.
            if status_val in ("closed", "resolved", "fixed") and _draft_has_explicit_resolution(draft):
                continue
            sev = str(draft.get("severity") or draft.get("type") or "").upper()
            if draft.get("blocking") or sev in ("P0", "B"):
                code = str(draft.get("code") or draft.get("id") or "VF-REDLINE")
                ref = str(draft.get("evidence_ref") or draft.get("reference") or "")
                origin = str(draft.get("source_video") or src_video or ref)
                v_type = sev if sev in ("P0", "B") else "P0"
                dedup_key = (origin, code, v_type)
                if dedup_key in seen_v_keys:
                    continue
                seen_v_keys.add(dedup_key)
                v_blocking_items.append(
                    {
                        "id": code,
                        "type": v_type,
                        "status": "active",
                        "evidence_status": "confirmed",
                        "title": str(draft.get("title") or ""),
                        "reference": ref,
                        "source_video": origin,
                        "source": "video-eval-v1.1",
                    }
                )

    _collect_blocking_from_drafts(merged.get("video_findings"), str((merged_video_eval or {}).get("source_video") or ""))
    if isinstance(merged_video_eval, Mapping):
        _collect_blocking_from_drafts(
            merged_video_eval.get("findings_drafts"),
            str(merged_video_eval.get("source_video") or ""),
        )
    if isinstance(video_eval, Mapping):
        _collect_blocking_from_drafts(
            video_eval.get("findings_drafts"),
            str(video_eval.get("source_video") or ""),
        )

    if v_blocking_items:
        if isinstance(findings, Mapping) and isinstance(findings.get("items"), list):
            effective_findings = {"items": list(findings["items"]) + v_blocking_items}
        elif isinstance(findings, list):
            effective_findings = list(findings) + v_blocking_items
        else:
            effective_findings = {"items": v_blocking_items}

    active_blockers = _find_active_blocking_findings(effective_findings)
    if active_blockers:
        ids = ", ".join(str(b.get("id") or b.get("type")) for b in active_blockers)
        _add_check(
            checks,
            blocking_reasons,
            "active_p0_or_blocking_bug",
            "活跃确认 P0/阻断故障",
            "fail",
            f"存在活跃已确认 P0 或阻断 B：{ids}",
            "quality",
        )
    else:
        _add_check(
            checks,
            blocking_reasons,
            "active_p0_or_blocking_bug",
            "活跃确认 P0/阻断故障",
            "pass",
            "无活跃已确认 P0 或阻断 B",
            "quality",
        )

    # --- 3. Platform Veto Checks ---
    veto_map: Dict[str, Any] = {}
    for src_map in (ev.get("veto"), ev.get("vetoes"), cfg.get("veto"), cfg.get("vetoes")):
        if isinstance(src_map, Mapping):
            for k, v in src_map.items():
                veto_map.setdefault(str(k), v)

    veto_missing_mode = str(thresholds["platform_extras"].get("veto_missing", "untested"))
    veto_keys: List[str] = list(thresholds["veto_keys"])
    steam_stage_vetoes = set(STEAM_VETO_STAGE_APPLICABILITY.get(stage or "S2", ())) if is_steam else set()

    known_veto_keys: set[str] = set(veto_keys) | set(STEAM_VETO_PREFIX_MAP.keys()) | set(STEAM_VETO_PREFIX_MAP.values())
    known_veto_keys.add("wechat_similar_code")
    for p_spec in (rules_dict.get("platforms") or {}).values():
        if isinstance(p_spec, Mapping):
            for vk in p_spec.get("veto_keys") or []:
                known_veto_keys.add(str(vk))
    unknown_veto_keys = sorted(k for k in veto_map.keys() if k not in known_veto_keys)
    if unknown_veto_keys:
        _add_check(
            checks,
            blocking_reasons,
            "veto_unknown_keys",
            "未知否决键检查",
            "warning",
            f"检测到未识别的否决键：{', '.join(unknown_veto_keys)}（请核对拼写或平台配置，当前仅警告不阻断）",
            "veto",
        )

    # Check if we should evaluate full evidence/veto checks
    run_full_evidence = strict_evidence or bool(veto_map) or (evidence is not None) or (resolved_steam_ev is not None)

    for vkey in veto_keys:
        if is_steam and vkey not in steam_stage_vetoes:
            _add_check(
                checks,
                blocking_reasons,
                f"veto_{vkey}",
                f"否决项 {vkey}",
                "not_applicable",
                f"{stage} 档不适用否决项 {vkey}",
                "veto",
            )
            continue

        raw_val = _lookup_veto_value(veto_map, vkey)
        hit = _is_veto_hit(raw_val)

        # Auto-derive computed veto keys when not explicitly set to True
        if vkey == "error_or_crash":
            if normal_load_errors is not None and normal_load_errors > 0:
                hit = True
            elif hit is None and not is_s0 and normal_load_errors is not None and normal_load_errors == 0:
                hit = False
        elif vkey == "active_p0_or_blocking_bug":
            if active_blockers:
                hit = True
            elif hit is None and not is_s0:
                hit = False
        elif vkey == "d11a_below_floor_or_core_untested":
            if not is_s0:
                d11a_v = scores.get("D11A")
                untested_core = [d for d in core_dims if scores.get(d) is None]
                if d11a_v is not None and d11a_v + 1e-9 < float(thresholds["d11a_min"]):
                    hit = True
                elif untested_core or d11a_v is None:
                    hit = None  # untested -> blocks!
                elif hit is None:
                    hit = False
        elif vkey == "lookalike_majority":
            d11a_obj = merged.get("d11a")
            if isinstance(d11a_obj, Mapping) and d11a_obj.get("lookalike_veto") is True:
                hit = True

        if hit is True:
            _add_check(
                checks,
                blocking_reasons,
                f"veto_{vkey}",
                f"否决项 {vkey}",
                "fail",
                f"命中一票否决项：{vkey}",
                "veto",
            )
        elif hit is False:
            _add_check(
                checks,
                blocking_reasons,
                f"veto_{vkey}",
                f"否决项 {vkey}",
                "pass",
                f"否决项 {vkey} 已查无问题",
                "veto",
            )
        else:
            if not run_full_evidence:
                continue
            miss_status = "warning" if veto_missing_mode == "warning" else "untested"
            _add_check(
                checks,
                blocking_reasons,
                f"veto_{vkey}",
                f"否决项 {vkey}",
                miss_status,
                f"否决项 {vkey} 未测（{'内部档仅警告' if miss_status == 'warning' else '未测不放行'}）",
                "veto",
            )

    # --- 4. WeChat Platform Extras (perf_score >= 80, main_package_mb <= 4) ---
    if is_wechat and run_full_evidence:
        wc_ev = ev.get("wechat") if isinstance(ev.get("wechat"), Mapping) else {}
        perf_min = float(thresholds["platform_extras"].get("perf_score_min", 80))
        pkg_max = float(thresholds["platform_extras"].get("main_package_mb_max", 4))

        perf_val = _as_float(wc_ev.get("perf_score"))
        if perf_val is None:
            _add_check(checks, blocking_reasons, "wechat_perf_score", "微信性能分", "untested", f"evidence.wechat.perf_score 未测（要求 >= {perf_min:.0f}）", "wechat")
        elif perf_val + 1e-9 < perf_min:
            _add_check(checks, blocking_reasons, "wechat_perf_score", "微信性能分", "fail", f"微信性能分 {perf_val:.1f} < {perf_min:.0f}", "wechat")
        else:
            _add_check(checks, blocking_reasons, "wechat_perf_score", "微信性能分", "pass", f"微信性能分 {perf_val:.1f} >= {perf_min:.0f}", "wechat")

        pkg_val = _as_float(wc_ev.get("main_package_mb"))
        if pkg_val is None:
            _add_check(checks, blocking_reasons, "wechat_main_package_mb", "微信主包体积", "untested", f"evidence.wechat.main_package_mb 未测（要求 <= {pkg_max:.1f}MB）", "wechat")
        elif pkg_val - 1e-9 > pkg_max:
            _add_check(checks, blocking_reasons, "wechat_main_package_mb", "微信主包体积", "fail", f"微信主包 {pkg_val:.2f}MB > {pkg_max:.1f}MB", "wechat")
        else:
            _add_check(checks, blocking_reasons, "wechat_main_package_mb", "微信主包体积", "pass", f"微信主包 {pkg_val:.2f}MB <= {pkg_max:.1f}MB", "wechat")

    # --- 5. Steam ST1-ST12 Matrix & change_log Audit ---
    if is_steam and run_full_evidence:
        _evaluate_steam_st_checks(
            stage=stage or ("S2" if platform_profile == "steam_release" else "S1"),
            steam_ev=resolved_steam_ev if isinstance(resolved_steam_ev, Mapping) else {},
            thresholds=thresholds,
            rules=rules_dict,
            checks=checks,
            blocking_reasons=blocking_reasons,
        )

    change_log = thresholds.get("change_log") or []
    modified_thresholds = thresholds.get("modified_thresholds") or []

    def _log_vals_equal(a: Any, b: Any) -> bool:
        if isinstance(a, bool) or isinstance(b, bool):
            return type(a) is type(b) and a == b
        if isinstance(a, (int, float)) and isinstance(b, (int, float)):
            return abs(float(a) - float(b)) <= 1e-9
        return a == b

    bad_entries: List[int] = []
    logged_pairs_by_field: Dict[str, List[Tuple[Any, Any]]] = {}
    for idx, entry in enumerate(change_log):
        if not isinstance(entry, Mapping):
            bad_entries.append(idx)
            continue
        has_meta = all(_non_empty_str(entry.get(f)) for f in ("field", "approved_by", "reason", "at"))
        old_key = next((k for k in ("old", "old_value", "from") if k in entry), None)
        new_key = next((k for k in ("new", "new_value", "to") if k in entry), None)
        if not (has_meta and old_key is not None and new_key is not None):
            bad_entries.append(idx)
        else:
            f_name = str(entry["field"]).strip()
            pair = (entry[old_key], entry[new_key])
            aliases = [f_name]
            if "." in f_name:
                aliases.append(f_name.rsplit(".", 1)[-1])
            if f_name in ("d12_d2_min", "gate.d12_d2_min"):
                aliases.extend(["d12_min", "d2_min"])
            for al in aliases:
                logged_pairs_by_field.setdefault(al, []).append(pair)

    if modified_thresholds:
        mod_names = [m["field"] for m in modified_thresholds]
        uncovered: List[str] = []
        mismatched_values: List[str] = []
        for mod in modified_thresholds:
            f = mod["field"]
            base_v = mod["default"]
            actual_v = mod["actual"]
            matched_pairs: List[Tuple[Any, Any]] = []
            for key_cand in (f, f.rsplit(".", 1)[-1], f.split(".", 1)[0]):
                if key_cand in logged_pairs_by_field:
                    matched_pairs.extend(logged_pairs_by_field[key_cand])
            if not matched_pairs:
                uncovered.append(f)
                continue
            direct_ok = any(
                _log_vals_equal(o, base_v) and _log_vals_equal(n, actual_v)
                for o, n in matched_pairs
            )
            chained_ok = (
                len(matched_pairs) >= 2
                and _log_vals_equal(matched_pairs[0][0], base_v)
                and _log_vals_equal(matched_pairs[-1][1], actual_v)
            )
            if not (direct_ok or chained_ok):
                pairs_txt = ", ".join(f"{o}->{n}" for o, n in matched_pairs)
                mismatched_values.append(f"{f}（实际 {base_v}->{actual_v}，日志审批 {pairs_txt}）")

        if not change_log:
            _add_check(
                checks,
                blocking_reasons,
                "gate_change_log",
                "阈值变更审批记录 change_log",
                "fail",
                f"修改了默认阈值（{', '.join(mod_names)}），但 gate.change_log 为空（缺少审批人/理由/日期），禁止放行",
                "audit",
            )
        elif bad_entries:
            _add_check(
                checks,
                blocking_reasons,
                "gate_change_log",
                "阈值变更审批记录 change_log",
                "fail",
                f"修改了默认阈值且 gate.change_log 存在缺少必填审计字段的条目（索引：{bad_entries}）",
                "audit",
            )
        elif uncovered:
            _add_check(
                checks,
                blocking_reasons,
                "gate_change_log",
                "阈值变更审批记录 change_log",
                "fail",
                f"以下被修改的默认阈值在 gate.change_log 中缺少对应审批记录：{', '.join(uncovered)}",
                "audit",
            )
        elif mismatched_values:
            _add_check(
                checks,
                blocking_reasons,
                "gate_change_log",
                "阈值变更审批记录 change_log",
                "fail",
                f"以下被修改的默认阈值与 gate.change_log 审批值不一致（严禁超额放宽）：{'；'.join(mismatched_values)}",
                "audit",
            )
        else:
            _add_check(
                checks,
                blocking_reasons,
                "gate_change_log",
                "阈值变更审批记录 change_log",
                "pass",
                f"gate.change_log 已完整审批并核验 {len(mod_names)} 项阈值变更（{', '.join(mod_names)}）",
                "audit",
            )
    elif change_log:
        if bad_entries:
            _add_check(
                checks,
                blocking_reasons,
                "gate_change_log",
                "阈值变更审批记录 change_log",
                "fail",
                f"gate.change_log 存在缺少必填审计字段的条目（索引：{bad_entries}）",
                "audit",
            )
        else:
            _add_check(
                checks,
                blocking_reasons,
                "gate_change_log",
                "阈值变更审批记录 change_log",
                "pass",
                f"gate.change_log 已记录 {len(change_log)} 条完整审批记录",
                "audit",
            )

    overall_status = combine_statuses(c["status"] for c in checks)

    result: Dict[str, Any] = {
        "scoring_version": scoring_version,
        "platform_profile": platform_profile,
        "stage": stage,
        "weighted_score": weighted_score,
        "weighted_score_display": round_half_up(weighted_score, 2),
        "measured_avg": measured_avg,
        "incomplete": incomplete,
        "group_scores": group_scores,
        "legacy_equal_avg": legacy_equal_avg,
        "bot_only_ceiling": BOT_ONLY_CEILING,
        "status": overall_status,
        "blocking_reasons": blocking_reasons,
        "checks": checks,
        "change_log": list(change_log),
    }
    if unknown_veto_keys:
        result["unknown_veto_keys"] = unknown_veto_keys
    if is_steam:
        result["external_action_notice"] = STEAM_EXTERNAL_ACTION_NOTICE
    if isinstance(effective_video, Mapping) or v_blocking_items:
        combined_blocking_codes = list(
            dict.fromkeys(
                [str(item.get("id") or "") for item in v_blocking_items if item.get("id")]
                + [
                    str(d.get("code") or "")
                    for d in ((effective_video or {}).get("blocking_redlines") or [])
                    if isinstance(d, Mapping) and d.get("code")
                ]
            )
        )
        result["video_eval_summary"] = {
            "source_video": (effective_video or {}).get("source_video", ""),
            "genre": (effective_video or {}).get("genre"),
            "passed": (len(combined_blocking_codes) == 0) and bool((effective_video or {}).get("passed", True)),
            "blocking_redlines": combined_blocking_codes,
            "dynamic_weighted_score": (
                ((effective_video or {}).get("dynamic_scorecard") or {}).get("weighted_score")
                if isinstance((effective_video or {}).get("dynamic_scorecard"), Mapping)
                else None
            ),
            "hit_feel_composite": (
                ((effective_video or {}).get("hit_feel_scorecard") or {}).get("composite")
                if isinstance((effective_video or {}).get("hit_feel_scorecard"), Mapping)
                else None
            ),
        }
    return result
