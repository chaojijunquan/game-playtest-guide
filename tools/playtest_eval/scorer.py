"""Core 13-dimension Scheme A scoring engine and Contract C2 pure evaluator.

Implements:
- Scheme A 13-dimension weighted scoring (art 38 / gameplay 30 / uxtech 32)
- v2.0-equal backward compatibility & legacy 12-dim equal average reference
- D11A 6-subanchor synthesis (20/20/20/15/10/15) with all hard caps
- Evidence level caps (E3=5.0, E2=4.5, E1=3.5 sample_insufficient, E0=None)
- Missing submetric caps (D1/D7/D9=4.5, D12=4.0, D11A=3.5)
- Subjective 4-dim Bot cap (4.0 -> 4.51 pure-Bot ceiling) & human calibration unlock
- `not_applicable` exclusion with weight renormalization (core dims protected)
- Normal-load error penalty (D12 < 2.0 when errors_under_normal_load > 0)
- `evaluate_payload(payload, rules)` pure function aligned with frontend PlaytestCore.evaluate (C2)
"""

from __future__ import annotations

import copy
import math
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .balance_audit import audit_balance
from .schema import (
    ALL_DIMS,
    BOT_ONLY_CEILING,
    BOT_SUBJECTIVE_CAP,
    D11A_SUB_WEIGHTS,
    D11A_SUBANCHORS,
    EVIDENCE_CAPS,
    GROUPS_SCHEME_A,
    LEGACY_12_DIMS,
    MISSING_SUBMETRIC_CAPS,
    SCORING_VERSION_EQUAL,
    SCORING_VERSION_RULES,
    SCORING_VERSION_SCHEME_A,
    SUBJECTIVE_DIMS,
    WEIGHTS_SCHEME_A,
    get_core_dims,
    load_rules_json,
    normalize_genre,
    round_half_up,
    round_to_half,
)


def _as_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        if math.isnan(value) or math.isinf(value):
            return None
        return float(value)
    return None


def _as_bool(value: Any) -> Optional[bool]:
    if isinstance(value, bool):
        return value
    return None


_REASON_KEYS: Tuple[str, ...] = ("reason", "deduction_note", "note")
_REF_KEYS: Tuple[str, ...] = ("reference", "citation", "evidence_ref")


def _pick_first_text(mapping: Optional[Mapping[str, Any]], keys: Sequence[str]) -> str:
    if not isinstance(mapping, Mapping):
        return ""
    for k in keys:
        val = mapping.get(k)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return ""


def _extract_evidence_metric(
    metrics_map: Optional[Mapping[str, Any]],
    keys: Sequence[str],
    require_refs: bool = False,
) -> Tuple[Any, Optional[str], Optional[str], Optional[Dict[str, Any]]]:
    """Extract a metric value from evidence.metrics (or flat dict), optionally enforcing ref+reason."""
    if not isinstance(metrics_map, Mapping):
        return None, None, None, None
    for key in keys:
        if key not in metrics_map:
            continue
        raw = metrics_map[key]
        if isinstance(raw, Mapping) and "value" in raw:
            val = raw.get("value")
            ref = _pick_first_text(raw, _REF_KEYS)
            reason = _pick_first_text(raw, _REASON_KEYS)
            if require_refs and (not ref or not reason):
                return None, ref or None, reason or None, dict(raw)
            return val, ref or None, reason or None, dict(raw)
        if not require_refs:
            return raw, None, None, None
    return None, None, None, None


def _has_non_empty_text(val: Any) -> bool:
    if isinstance(val, str):
        return bool(val.strip())
    if isinstance(val, Sequence) and not isinstance(val, (str, bytes)):
        return any(isinstance(x, str) and bool(x.strip()) for x in val)
    return False


def _extract_entry_evidence_and_reason(
    entry: Any,
    rec: Mapping[str, Any],
    parent_entry: Optional[Mapping[str, Any]] = None,
) -> Tuple[bool, bool]:
    ev_candidates: List[Any] = []
    rs_candidates: List[Any] = []
    if isinstance(entry, Mapping):
        ev_candidates.extend(
            entry.get(k) for k in ("evidence", "reference", "citation", "evidence_ref")
        )
        rs_candidates.extend(entry.get(k) for k in ("reason", "deduction_note", "note", "notes", "comment"))
    if isinstance(parent_entry, Mapping):
        ev_candidates.extend(
            parent_entry.get(k) for k in ("evidence", "reference", "citation", "evidence_ref")
        )
        rs_candidates.extend(
            parent_entry.get(k) for k in ("reason", "deduction_note", "note", "notes", "comment")
        )
    ev_candidates.extend(rec.get(k) for k in ("evidence", "reference", "citation", "evidence_ref"))
    rs_candidates.extend(rec.get(k) for k in ("reason", "deduction_note", "note", "notes", "comment"))

    has_ev = any(_has_non_empty_text(v) for v in ev_candidates)
    has_rs = any(_has_non_empty_text(v) for v in rs_candidates)
    return has_ev, has_rs


def _extract_calibration_subscore(
    rec: Mapping[str, Any],
    sub_key: str,
    require_evidence_and_reason: bool = True,
) -> Optional[float]:
    entry: Any = None
    parent_entry: Optional[Mapping[str, Any]] = None
    if sub_key in rec:
        entry = rec[sub_key]
    else:
        dims = rec.get("dimensions")
        if isinstance(dims, Mapping) and isinstance(dims.get("D11A"), Mapping):
            parent_entry = dims["D11A"]
            subs = parent_entry.get("subanchors")
            if isinstance(subs, Mapping) and sub_key in subs:
                entry = subs[sub_key]
        if entry is None and isinstance(rec.get("subanchors"), Mapping) and sub_key in rec["subanchors"]:
            entry = rec["subanchors"][sub_key]

    if entry is None:
        return None
    if isinstance(entry, Mapping):
        score = _as_float(entry.get("human_score") if "human_score" in entry else entry.get("score"))
    else:
        score = _as_float(entry)
    if score is None or score < 0.0 or score > 5.0:
        return None
    if require_evidence_and_reason:
        has_ev, has_rs = _extract_entry_evidence_and_reason(entry, rec, parent_entry)
        if not (has_ev and has_rs):
            return None
    return score


def _extract_calibration_dim_score(
    rec: Mapping[str, Any],
    dim_key: str,
    require_evidence_and_reason: bool = True,
) -> Optional[float]:
    entry: Any = None
    dims = rec.get("dimensions")
    if isinstance(dims, Mapping) and dim_key in dims:
        entry = dims[dim_key]
    elif dim_key in rec:
        entry = rec[dim_key]

    if entry is None:
        return None
    if isinstance(entry, Mapping):
        score = _as_float(entry.get("human_score") if "human_score" in entry else entry.get("score"))
    else:
        score = _as_float(entry)
    if score is None or score < 0.0 or score > 5.0:
        return None
    if require_evidence_and_reason:
        has_ev, has_rs = _extract_entry_evidence_and_reason(entry, rec, None)
        if not (has_ev and has_rs):
            return None
    return score


def evaluate_human_calibration(
    calibration: Optional[Any],
    min_reviewers: int = 3,
    target_round: Optional[str] = None,
) -> Dict[str, Any]:
    """Validate same-round owner (1+) or distinct human (>=min_reviewers) per-dimension calibration records.

    Hard rules:
    - Bare boolean `calibrated: true` or record-less `{"valid": true}` NEVER unlocks any subjective dim.
    - Empty records (reviewer/reviewer_type only, without numeric scores + non-empty evidence + reason)
      NEVER unlock any subjective dim.
    - D11A unlock (>4.0) requires valid scores + non-empty evidence + non-empty reason covering ALL 6
      subanchors A1..A6 (1+ owner or >=min_reviewers distinct humans in the same round).
    - D3, D10, D11B each unlock (>4.0) independently ONLY when qualifying same-round records provide
      valid numeric score + non-empty evidence + non-empty reason for that specific dimension.
    """
    empty_unlocks = {d: False for d in SUBJECTIVE_DIMS}

    def _invalid_result(
        reason: str,
        human_revs: Optional[List[str]] = None,
        owner_revs: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        return {
            "valid": False,
            "has_owner": False,
            "qualifying_round": None,
            "human_reviewers": list(human_revs or []),
            "owner_reviewers": list(owner_revs or []),
            "min_reviewers": min_reviewers,
            "subanchor_scores": {},
            "subjective_dim_unlocks": dict(empty_unlocks),
            "reason": reason,
        }

    if calibration is None:
        return _invalid_result("未提供真人校准记录")

    if isinstance(calibration, bool):
        return _invalid_result(
            "严禁仅凭布尔 calibrated 标志解锁主观高分或校准门槛（须提供同轮完整真人校准记录）"
            if calibration
            else "未校准（纯 Bot）"
        )

    if isinstance(calibration, Mapping):
        raw_records = calibration.get("records")
        if not isinstance(raw_records, Sequence) or isinstance(raw_records, (str, bytes)):
            return _invalid_result("真人校准对象缺少有效 records 记录列表")
        raw_records = list(raw_records)
    elif isinstance(calibration, Sequence) and not isinstance(calibration, (str, bytes)):
        raw_records = list(calibration)
    else:
        return _invalid_result("真人校准输入格式无效")

    if not raw_records:
        return _invalid_result("真人校准 records 为空")

    # Resolve effective target round: explicit target_round takes priority, then calibration container's round
    eff_target_round = str(target_round or "").strip()
    if not eff_target_round and isinstance(calibration, Mapping):
        eff_target_round = str(calibration.get("round") or "").strip()
    eff_target_round_key = eff_target_round.lower()

    # Track per-round, per-dimension qualifying reviewers (deduplicated by normalized reviewer ID)
    dim_owner: Dict[str, Dict[str, Dict[str, Mapping[str, Any]]]] = {}
    dim_human: Dict[str, Dict[str, Dict[str, Mapping[str, Any]]]] = {}
    round_records: Dict[str, List[Mapping[str, Any]]] = {}
    round_display: Dict[str, str] = {}
    seen_humans_all: set = set()
    seen_owners_all: set = set()
    missing_round_count = 0
    wrong_round_count = 0

    for rec in raw_records:
        if not isinstance(rec, Mapping):
            continue
        reviewer = str(rec.get("reviewer") or "").strip()
        rtype = str(rec.get("reviewer_type") or "").strip().lower()
        rnd = str(rec.get("round") or "").strip()
        if not reviewer or rtype not in ("owner", "human"):
            continue
        # Rule 07 L104: every human/owner calibration record MUST declare a non-empty round;
        # missing/empty round is NEVER grouped into a default bucket!
        if not rnd:
            missing_round_count += 1
            continue
        round_key = rnd.lower()
        if eff_target_round_key and round_key != eff_target_round_key:
            wrong_round_count += 1
            continue
        round_display.setdefault(round_key, rnd)
        rev_key = reviewer.lower()

        if rtype == "owner":
            seen_owners_all.add(reviewer)
        else:
            seen_humans_all.add(reviewer)

        rec_matched_any = False

        # D11A requires ALL 6 subanchors A1..A6 with numeric score + non-empty evidence + non-empty reason
        if all(
            _extract_calibration_subscore(rec, sub, require_evidence_and_reason=True) is not None
            for sub in D11A_SUBANCHORS
        ):
            rec_matched_any = True
            target_map = dim_owner if rtype == "owner" else dim_human
            target_map.setdefault(round_key, {}).setdefault("D11A", {}).setdefault(rev_key, rec)

        # D3, D10, D11B each verified independently
        for sdim in ("D3", "D10", "D11B"):
            if _extract_calibration_dim_score(rec, sdim, require_evidence_and_reason=True) is not None:
                rec_matched_any = True
                target_map = dim_owner if rtype == "owner" else dim_human
                target_map.setdefault(round_key, {}).setdefault(sdim, {}).setdefault(rev_key, rec)

        if rec_matched_any:
            round_records.setdefault(round_key, []).append(rec)

    all_rounds = sorted(set(dim_owner.keys()) | set(dim_human.keys()))

    def _round_dim_qualifies(rnd_k: str, sdim: str) -> Tuple[bool, bool]:
        owners_d = dim_owner.get(rnd_k, {}).get(sdim, {})
        humans_d = dim_human.get(rnd_k, {}).get(sdim, {})
        if len(owners_d) >= 1:
            return True, True
        if len(humans_d) >= min_reviewers:
            return True, False
        return False, False

    qualifying_round: Optional[str] = None
    best_rank: Tuple[int, int, int] = (-1, -1, -1)

    for rnd in all_rounds:
        d11a_ok, d11a_owner = _round_dim_qualifies(rnd, "D11A")
        unlocked_cnt = sum(1 for d in SUBJECTIVE_DIMS if _round_dim_qualifies(rnd, d)[0])
        if unlocked_cnt == 0:
            continue
        rank = (1 if d11a_ok else 0, 1 if d11a_owner else 0, unlocked_cnt)
        if rank > best_rank:
            best_rank = rank
            qualifying_round = rnd

    if qualifying_round is None:
        best_human_d11a = max(
            (len(dim_human.get(r, {}).get("D11A", {})) for r in all_rounds),
            default=0,
        )
        extra_bits: List[str] = []
        if missing_round_count:
            extra_bits.append(f"{missing_round_count} 条记录缺失 round 字段已拒收")
        if wrong_round_count and eff_target_round:
            extra_bits.append(f"{wrong_round_count} 条记录轮次与当前评测轮次 {eff_target_round!r} 不匹配已拒收")
        extra_txt = f"（{'；'.join(extra_bits)}）" if extra_bits else ""
        return _invalid_result(
            (
                f"同轮有效真人校准不足{extra_txt}（须含非空同轮 round、逐维/六子锚点分数与非空 evidence、reason）："
                f"当前 D11A 有效真人最多 {best_human_d11a} 人，要求 >= {min_reviewers} 人或 1 条完整 owner 记录"
            ),
            human_revs=sorted(seen_humans_all),
            owner_revs=sorted(seen_owners_all),
        )

    subjective_dim_unlocks: Dict[str, bool] = {}
    any_owner = False
    for d in SUBJECTIVE_DIMS:
        ok_d, is_own_d = _round_dim_qualifies(qualifying_round, d)
        subjective_dim_unlocks[d] = ok_d
        if ok_d and is_own_d:
            any_owner = True

    d11a_owner_map = dim_owner.get(qualifying_round, {}).get("D11A", {})
    d11a_human_map = dim_human.get(qualifying_round, {}).get("D11A", {})

    subanchor_scores: Dict[str, float] = {}
    if subjective_dim_unlocks["D11A"]:
        source_recs = list(d11a_owner_map.values()) if d11a_owner_map else list(d11a_human_map.values())
        for sub in D11A_SUBANCHORS:
            vals = [
                s
                for s in (
                    _extract_calibration_subscore(r, sub, require_evidence_and_reason=True)
                    for r in source_recs
                )
                if s is not None
            ]
            if vals:
                subanchor_scores[sub] = sum(vals) / len(vals)

    owner_names = sorted(
        {
            str(r.get("reviewer") or "").strip()
            for dmap in dim_owner.get(qualifying_round, {}).values()
            for r in dmap.values()
        }
    )
    human_names = sorted(
        {
            str(r.get("reviewer") or "").strip()
            for dmap in dim_human.get(qualifying_round, {}).values()
            for r in dmap.values()
        }
    )

    d11a_valid = bool(subjective_dim_unlocks["D11A"])
    unlocked_list = [d for d in SUBJECTIVE_DIMS if subjective_dim_unlocks[d]]
    if d11a_valid:
        reason = (
            f"已通过同轮 owner 校准（{', '.join(owner_names)}；解锁：{', '.join(unlocked_list)}）"
            if any_owner and owner_names
            else f"已通过同轮 {len(d11a_human_map)} 位去重真人校准（解锁：{', '.join(unlocked_list)}）"
        )
    else:
        reason = (
            f"D11A 六子锚点未完成有效同轮校准（仅解锁：{', '.join(unlocked_list)}），整体真人校准未达标"
        )

    return {
        "valid": d11a_valid,
        "has_owner": bool(d11a_owner_map) if d11a_valid else False,
        "qualifying_round": round_display.get(qualifying_round, qualifying_round),
        "human_reviewers": human_names,
        "owner_reviewers": owner_names,
        "min_reviewers": min_reviewers,
        "subanchor_scores": subanchor_scores,
        "subjective_dim_unlocks": subjective_dim_unlocks,
        "records": copy.deepcopy(round_records.get(qualifying_round, [])),
        "reason": reason,
    }


def _score_band_lower_better(value: float, thresholds: Mapping[str, float]) -> float:
    for score_str in ("5", "4", "3", "2"):
        if score_str in thresholds and value <= float(thresholds[score_str]):
            return float(score_str)
    return 1.0


def _score_band_higher_better(
    value: float, thresholds: Mapping[str, float], floor: float = 1.0
) -> float:
    for score_str in ("5", "4", "3", "2"):
        if score_str in thresholds and value >= float(thresholds[score_str]):
            return float(score_str)
    return floor


def _has_any_key(mapping: Optional[Mapping[str, Any]], keys: Sequence[str]) -> bool:
    return isinstance(mapping, Mapping) and any(k in mapping for k in keys)


def _has_explicit_null_metric(
    art_metrics: Optional[Mapping[str, Any]],
    direct_entry: Optional[Mapping[str, Any]],
    keys: Sequence[str],
    require_refs: bool,
) -> bool:
    for k in keys:
        if isinstance(direct_entry, Mapping) and k in direct_entry and direct_entry.get(k) is None:
            return True
        if isinstance(art_metrics, Mapping) and k in art_metrics:
            val, _, _, _ = _extract_evidence_metric(art_metrics, (k,), require_refs=require_refs)
            if val is None:
                return True
    return False


def _score_a1_from_metrics(
    art_metrics: Optional[Mapping[str, Any]],
    direct_entry: Optional[Mapping[str, Any]],
    require_refs: bool,
) -> Tuple[Optional[float], List[str], Optional[float], str]:
    cap_reasons: List[str] = []
    note_parts: List[str] = []

    raw_score: Optional[float] = None
    if direct_entry is not None:
        raw_score = _as_float(direct_entry.get("score"))
        if require_refs and raw_score is not None:
            ref = _pick_first_text(direct_entry, _REF_KEYS)
            reason = _pick_first_text(direct_entry, _REASON_KEYS)
            if not ref or not reason:
                raw_score = None
                note_parts.append("A1 缺证据引用或理由，按未测处理")

    offstyle_val, _, _, _ = _extract_evidence_metric(
        art_metrics, ("art_offstyle_assets",), require_refs=require_refs
    )
    from_offstyle = False
    if raw_score is None and offstyle_val is not None:
        cnt = _as_float(offstyle_val)
        if cnt is not None:
            from_offstyle = True
            if cnt <= 0:
                raw_score = 5.0
            elif cnt <= 1:
                raw_score = 4.0
            elif cnt <= 3:
                raw_score = 3.0
            elif cnt <= 6:
                raw_score = 2.0
            else:
                raw_score = 1.0
            note_parts.append(f"跳脱素材数={int(cnt)} -> 原始分 {raw_score:.1f}")

    # Check delta_e / palette in ratio (required companion observation per rubric 02 L151,155)
    palette_ratio_verified: Optional[float] = None
    palette_ratio_any: Optional[float] = None
    if direct_entry is not None:
        for k in ("delta_e_in_palette_ratio", "art_palette_in_ratio"):
            if k in direct_entry:
                v_p = _as_float(direct_entry.get(k))
                if v_p is not None:
                    palette_ratio_verified = v_p
                    palette_ratio_any = v_p
                break
    if palette_ratio_verified is None:
        pr_v, _, _, _ = _extract_evidence_metric(
            art_metrics,
            ("delta_e_in_palette_ratio", "art_palette_in_ratio"),
            require_refs=require_refs,
        )
        palette_ratio_verified = _as_float(pr_v)
    if palette_ratio_any is None:
        pr_any, _, _, _ = _extract_evidence_metric(
            art_metrics,
            ("delta_e_in_palette_ratio", "art_palette_in_ratio"),
            require_refs=False,
        )
        palette_ratio_any = _as_float(pr_any)

    a1_primary_keys = ("art_offstyle_assets",)
    a1_companion_keys = ("delta_e_in_palette_ratio", "art_palette_in_ratio")
    a1_obs_present = (
        from_offstyle
        or _has_any_key(direct_entry, a1_companion_keys)
        or _has_any_key(art_metrics, a1_primary_keys)
        or _has_any_key(art_metrics, a1_companion_keys)
    )
    if (a1_obs_present and palette_ratio_verified is None) or _has_explicit_null_metric(
        art_metrics, direct_entry, a1_primary_keys, require_refs
    ):
        note_parts.append("A1 缺少必要配套观测/引证 (art_palette_in_ratio / delta_e_in_palette_ratio)，按未测处理")
        return None, cap_reasons, None, "；".join(note_parts)

    eff_score = raw_score
    palette_ratio = palette_ratio_verified if palette_ratio_verified is not None else palette_ratio_any
    if eff_score is not None and palette_ratio is not None and palette_ratio < 0.8:
        if eff_score > 3.0:
            eff_score = 3.0
        cap_reasons.append(f"delta_e_in_palette_ratio={palette_ratio:.2f} < 0.8 -> A1 封顶 3.0")

    return raw_score, cap_reasons, eff_score, "；".join(note_parts)


def _score_a2_from_metrics(
    art_metrics: Optional[Mapping[str, Any]],
    direct_entry: Optional[Mapping[str, Any]],
    require_refs: bool,
) -> Tuple[Optional[float], List[str], Optional[float], str, bool]:
    cap_reasons: List[str] = []
    note_parts: List[str] = []

    raw_score: Optional[float] = None
    if direct_entry is not None:
        raw_score = _as_float(direct_entry.get("score"))
        if require_refs and raw_score is not None:
            ref = _pick_first_text(direct_entry, _REF_KEYS)
            reason = _pick_first_text(direct_entry, _REASON_KEYS)
            if not ref or not reason:
                raw_score = None
                note_parts.append("A2 缺证据引用或理由，按未测处理")

    from_metrics = False
    if raw_score is None:
        sil_val, _, _, _ = _extract_evidence_metric(
            art_metrics, ("art_silhouette_distinct_rate",), require_refs=require_refs
        )
        b5_val, _, _, _ = _extract_evidence_metric(
            art_metrics, ("art_blind5s_rate",), require_refs=require_refs
        )
        sil = _as_float(sil_val)
        b5 = _as_float(b5_val)
        if sil is not None and b5 is not None:
            from_metrics = True
            s_sil = _score_band_higher_better(sil, {"5": 0.95, "4": 0.85, "3": 0.70}, floor=2.0)
            s_b5 = _score_band_higher_better(b5, {"5": 0.80, "4": 0.60, "3": 0.40}, floor=2.0)
            raw_score = (s_sil + s_b5) / 2.0
            note_parts.append(
                f"剪影区分率={sil:.2f}({s_sil:.0f}档), 5秒盲看={b5:.2f}({s_b5:.0f}档) -> {raw_score:.2f}"
            )

    lookalike_verified: Optional[bool] = None
    lookalike_any: Optional[bool] = None
    if direct_entry is not None:
        for k in ("art_lookalike_majority", "lookalike_majority"):
            if k in direct_entry:
                b_lk = _as_bool(direct_entry.get(k))
                if b_lk is not None:
                    lookalike_verified = b_lk
                    lookalike_any = b_lk
                break
    if lookalike_verified is None:
        lk_v, _, _, _ = _extract_evidence_metric(
            art_metrics, ("art_lookalike_majority", "lookalike_majority"), require_refs=require_refs
        )
        lookalike_verified = _as_bool(lk_v)
    if lookalike_any is None:
        lk_any, _, _, _ = _extract_evidence_metric(
            art_metrics, ("art_lookalike_majority", "lookalike_majority"), require_refs=False
        )
        lookalike_any = _as_bool(lk_any)

    lookalike_hit = (lookalike_verified is True) or (lookalike_any is True)
    a2_primary_keys = ("art_silhouette_distinct_rate", "art_blind5s_rate")
    a2_companion_keys = ("art_lookalike_majority", "lookalike_majority")
    a2_obs_present = (
        from_metrics
        or _has_any_key(direct_entry, a2_companion_keys)
        or _has_any_key(art_metrics, a2_primary_keys)
        or _has_any_key(art_metrics, a2_companion_keys)
    )
    if (a2_obs_present and lookalike_verified is None) or _has_explicit_null_metric(
        art_metrics, direct_entry, a2_primary_keys, require_refs
    ):
        note_parts.append("A2 缺少必要配套观测/引证 (art_lookalike_majority)，按未测处理")
        if lookalike_hit:
            cap_reasons.append("art_lookalike_majority=True -> A2 封顶 2.5 + P0 + 一票否决")
        return None, cap_reasons, None, "；".join(note_parts), lookalike_hit

    eff_score = raw_score
    if lookalike_hit:
        if eff_score is not None and eff_score > 2.5:
            eff_score = 2.5
        cap_reasons.append("art_lookalike_majority=True -> A2 封顶 2.5 + P0 + 一票否决")

    return raw_score, cap_reasons, eff_score, "；".join(note_parts), lookalike_hit


def _score_a3_from_metrics(
    art_metrics: Optional[Mapping[str, Any]],
    direct_entry: Optional[Mapping[str, Any]],
    require_refs: bool,
) -> Tuple[Optional[float], List[str], Optional[float], str, int]:
    cap_reasons: List[str] = []
    note_parts: List[str] = []

    raw_score: Optional[float] = None
    if direct_entry is not None:
        raw_score = _as_float(direct_entry.get("score"))
        if require_refs and raw_score is not None:
            ref = _pick_first_text(direct_entry, _REF_KEYS)
            reason = _pick_first_text(direct_entry, _REASON_KEYS)
            if not ref or not reason:
                raw_score = None
                note_parts.append("A3 缺证据引用或理由，按未测处理")

    from_metrics = False
    if raw_score is None:
        def_val, _, _, def_meta = _extract_evidence_metric(
            art_metrics, ("art_defects",), require_refs=require_refs
        )
        defects = _as_float(def_val)
        if defects is not None:
            from_metrics = True
            severity = str((def_meta or {}).get("severity") or "").strip().lower()
            is_major = severity in ("明显", "major", "obvious", "high")
            if defects <= 0:
                raw_score = 5.0
            elif defects == 1 and not is_major:
                raw_score = 4.0
            elif defects <= 3 or (defects == 1 and is_major):
                raw_score = 3.0
            else:
                raw_score = 2.0
            note_parts.append(f"瑕疵数={int(defects)} -> 原始分 {raw_score:.1f}")

    lowres_verified: Optional[float] = None
    lowres_any: Optional[float] = None
    if direct_entry is not None:
        for k in ("art_lowres_assets", "lowres_assets", "low_dpr_assets"):
            if k in direct_entry:
                v_lr = _as_float(direct_entry.get(k))
                if v_lr is not None:
                    lowres_verified = v_lr
                    lowres_any = v_lr
                break
    if lowres_verified is None:
        lr_v, _, _, _ = _extract_evidence_metric(
            art_metrics,
            ("art_lowres_assets", "lowres_assets", "low_dpr_assets"),
            require_refs=require_refs,
        )
        lowres_verified = _as_float(lr_v)
    if lowres_any is None:
        lr_any, _, _, _ = _extract_evidence_metric(
            art_metrics,
            ("art_lowres_assets", "lowres_assets", "low_dpr_assets"),
            require_refs=False,
        )
        lowres_any = _as_float(lr_any)

    lowres_count = lowres_verified if lowres_verified is not None else lowres_any
    lowres_int = int(lowres_count) if (lowres_count is not None and lowres_count > 0) else 0
    a3_primary_keys = ("art_defects",)
    a3_companion_keys = ("art_lowres_assets", "lowres_assets", "low_dpr_assets")
    a3_obs_present = (
        from_metrics
        or _has_any_key(direct_entry, a3_companion_keys)
        or _has_any_key(art_metrics, a3_primary_keys)
        or _has_any_key(art_metrics, a3_companion_keys)
    )
    if (a3_obs_present and lowres_verified is None) or _has_explicit_null_metric(
        art_metrics, direct_entry, a3_primary_keys, require_refs
    ):
        note_parts.append("A3 缺少必要配套观测/引证 (art_lowres_assets)，按未测处理")
        return None, cap_reasons, None, "；".join(note_parts), lowres_int

    eff_score = raw_score
    if eff_score is not None and lowres_int > 0:
        deduction = 0.5 * lowres_int
        eff_score = max(1.0, eff_score - deduction)
        cap_reasons.append(
            f"低 2x DPR 关键素材 {lowres_int} 件，每件扣 0.5（最低 1.0）-> {eff_score:.2f}"
        )

    return raw_score, cap_reasons, eff_score, "；".join(note_parts), lowres_int


def _score_a4_from_metrics(
    art_metrics: Optional[Mapping[str, Any]],
    direct_entry: Optional[Mapping[str, Any]],
    require_refs: bool,
) -> Tuple[Optional[float], List[str], Optional[float], str]:
    cap_reasons: List[str] = []
    note_parts: List[str] = []

    raw_score: Optional[float] = None
    if direct_entry is not None:
        raw_score = _as_float(direct_entry.get("score"))
        if require_refs and raw_score is not None:
            ref = _pick_first_text(direct_entry, _REF_KEYS)
            reason = _pick_first_text(direct_entry, _REASON_KEYS)
            if not ref or not reason:
                raw_score = None
                note_parts.append("A4 缺证据引用或理由，按未测处理")

    from_metrics = False
    if raw_score is None:
        chk_val, _, _, _ = _extract_evidence_metric(
            art_metrics, ("art_motion_checklist",), require_refs=require_refs
        )
        chk = _as_float(chk_val)
        if chk is not None:
            from_metrics = True
            if chk >= 5:
                raw_score = 5.0
            elif chk >= 4:
                raw_score = 4.0
            elif chk >= 3:
                raw_score = 3.0
            else:
                raw_score = 2.0
            note_parts.append(f"动效清单满足 {int(chk)}/5 -> 原始分 {raw_score:.1f}")

    static_verified: Optional[float] = None
    static_any: Optional[float] = None
    if direct_entry is not None:
        for k in ("static_area_ratio", "art_static_area_ratio"):
            if k in direct_entry:
                v_sr = _as_float(direct_entry.get(k))
                if v_sr is not None:
                    static_verified = v_sr
                    static_any = v_sr
                break
    if static_verified is None:
        sr_v, _, _, _ = _extract_evidence_metric(
            art_metrics, ("static_area_ratio", "art_static_area_ratio"), require_refs=require_refs
        )
        static_verified = _as_float(sr_v)
    if static_any is None:
        sr_any, _, _, _ = _extract_evidence_metric(
            art_metrics, ("static_area_ratio", "art_static_area_ratio"), require_refs=False
        )
        static_any = _as_float(sr_any)

    a4_primary_keys = ("art_motion_checklist",)
    a4_companion_keys = ("static_area_ratio", "art_static_area_ratio")
    a4_obs_present = (
        from_metrics
        or _has_any_key(direct_entry, a4_companion_keys)
        or _has_any_key(art_metrics, a4_primary_keys)
        or _has_any_key(art_metrics, a4_companion_keys)
    )
    if (a4_obs_present and static_verified is None) or _has_explicit_null_metric(
        art_metrics, direct_entry, a4_primary_keys, require_refs
    ):
        note_parts.append("A4 缺少必要配套观测/引证 (art_static_area_ratio)，按未测处理")
        return None, cap_reasons, None, "；".join(note_parts)

    eff_score = raw_score
    static_ratio = static_verified if static_verified is not None else static_any
    a4_genre_exempt = False
    if isinstance(direct_entry, Mapping) and bool(direct_entry.get("genre_exemption")):
        a4_genre_exempt = True
    elif isinstance(art_metrics, Mapping):
        for k in ("art_static_area_ratio", "static_area_ratio"):
            raw_sr_entry = art_metrics.get(k)
            if isinstance(raw_sr_entry, Mapping) and bool(raw_sr_entry.get("genre_exemption")):
                a4_genre_exempt = True
                break
    if eff_score is not None and static_ratio is not None and static_ratio > 0.4:
        if a4_genre_exempt:
            note_parts.append(f"static_area_ratio={static_ratio:.2f}（品类豁免 0.40 封顶）")
        else:
            if eff_score > 3.0:
                eff_score = 3.0
            cap_reasons.append(f"static_area_ratio={static_ratio:.2f} > 0.4 -> A4 封顶 3.0")

    return raw_score, cap_reasons, eff_score, "；".join(note_parts)


def _score_a5_from_metrics(
    art_metrics: Optional[Mapping[str, Any]],
    direct_entry: Optional[Mapping[str, Any]],
    require_refs: bool,
) -> Tuple[Optional[float], List[str], Optional[float], str]:
    cap_reasons: List[str] = []
    note_parts: List[str] = []

    raw_score: Optional[float] = None
    if direct_entry is not None:
        raw_score = _as_float(direct_entry.get("score"))
        if require_refs and raw_score is not None:
            ref = _pick_first_text(direct_entry, _REF_KEYS)
            reason = _pick_first_text(direct_entry, _REASON_KEYS)
            if not ref or not reason:
                raw_score = None
                note_parts.append("A5 缺证据引用或理由，按未测处理")

    from_metrics = False
    if raw_score is None:
        chk_val, _, _, _ = _extract_evidence_metric(
            art_metrics, ("art_ui_checklist",), require_refs=require_refs
        )
        chk = _as_float(chk_val)
        if chk is not None:
            from_metrics = True
            if chk >= 8:
                raw_score = 5.0
            elif chk >= 7:
                raw_score = 4.0
            elif chk >= 5:
                raw_score = 3.0
            else:
                raw_score = 2.0
            note_parts.append(f"UI 一致性清单满足 {int(chk)}/8 -> 原始分 {raw_score:.1f}")

    form_verified: Optional[bool] = None
    form_any: Optional[bool] = None
    if direct_entry is not None:
        for k in ("ui_form_like", "art_ui_form_like"):
            if k in direct_entry:
                v_fl = _as_bool(direct_entry.get(k))
                if v_fl is not None:
                    form_verified = v_fl
                    form_any = v_fl
                break
    if form_verified is None:
        fl_v, _, _, _ = _extract_evidence_metric(
            art_metrics, ("ui_form_like", "art_ui_form_like"), require_refs=require_refs
        )
        form_verified = _as_bool(fl_v)
    if form_any is None:
        fl_any, _, _, _ = _extract_evidence_metric(
            art_metrics, ("ui_form_like", "art_ui_form_like"), require_refs=False
        )
        form_any = _as_bool(fl_any)

    a5_primary_keys = ("art_ui_checklist",)
    a5_companion_keys = ("ui_form_like", "art_ui_form_like")
    a5_obs_present = (
        from_metrics
        or _has_any_key(direct_entry, a5_companion_keys)
        or _has_any_key(art_metrics, a5_primary_keys)
        or _has_any_key(art_metrics, a5_companion_keys)
    )
    if (a5_obs_present and form_verified is None) or _has_explicit_null_metric(
        art_metrics, direct_entry, a5_primary_keys, require_refs
    ):
        note_parts.append("A5 缺少必要配套观测/引证 (art_ui_form_like)，按未测处理")
        return None, cap_reasons, None, "；".join(note_parts)

    eff_score = raw_score
    form_like = form_verified if form_verified is not None else form_any
    if eff_score is not None and form_like is True:
        if eff_score > 3.0:
            eff_score = 3.0
        cap_reasons.append("ui_form_like=True -> A5 封顶 3.0")

    return raw_score, cap_reasons, eff_score, "；".join(note_parts)


def _score_a6_from_metrics(
    art_metrics: Optional[Mapping[str, Any]],
    direct_entry: Optional[Mapping[str, Any]],
    require_refs: bool,
    calibrated: bool,
) -> Tuple[Optional[float], List[str], Optional[float], str]:
    cap_reasons: List[str] = []
    note_parts: List[str] = []

    raw_score: Optional[float] = None
    if direct_entry is not None:
        raw_score = _as_float(direct_entry.get("score"))
        if require_refs and raw_score is not None:
            ref = _pick_first_text(direct_entry, _REF_KEYS)
            reason = _pick_first_text(direct_entry, _REASON_KEYS)
            if not ref or not reason:
                raw_score = None
                note_parts.append("A6 缺证据引用或理由，按未测处理")

    from_metrics = False
    if raw_score is None:
        top3_val, _, _, _ = _extract_evidence_metric(
            art_metrics, ("art_thumb_top3_rate",), require_refs=require_refs
        )
        top3 = _as_float(top3_val)
        if top3 is not None:
            from_metrics = True
            raw_score = _score_band_higher_better(
                top3, {"5": 0.60, "4": 0.40, "3": 0.25}, floor=2.0
            )
            note_parts.append(f"缩略图进前3比例={top3:.2f} -> 原始分 {raw_score:.1f}")

    thumb_keys = (
        "thumb_128_ok",
        "art_thumb_128_ok",
        "capsule_small_120x45_legible",
        "capsule_120x45_readable",
        "logo_legible_120x45",
    )
    thumb_verified: Optional[bool] = None
    thumb_any: Optional[bool] = None
    if direct_entry is not None:
        for k in thumb_keys:
            if k in direct_entry:
                val_b = _as_bool(direct_entry.get(k))
                if val_b is False:
                    thumb_verified = False
                    thumb_any = False
                    break
                if val_b is True and thumb_verified is None:
                    thumb_verified = True
                    thumb_any = True
    if thumb_verified is not False:
        for k in thumb_keys:
            t_v, _, _, _ = _extract_evidence_metric(art_metrics, (k,), require_refs=require_refs)
            val_b = _as_bool(t_v)
            if val_b is False:
                thumb_verified = False
                break
            if val_b is True and thumb_verified is None:
                thumb_verified = True
    if thumb_any is not False:
        for k in thumb_keys:
            t_val, _, _, _ = _extract_evidence_metric(art_metrics, (k,), require_refs=False)
            val_b = _as_bool(t_val)
            if val_b is False:
                thumb_any = False
                break
            if val_b is True and thumb_any is None:
                thumb_any = True

    a6_primary_keys = ("art_thumb_top3_rate",)
    a6_obs_present = (
        from_metrics
        or _has_any_key(direct_entry, thumb_keys)
        or _has_any_key(art_metrics, a6_primary_keys)
        or _has_any_key(art_metrics, thumb_keys)
    )
    if (a6_obs_present and thumb_verified is None) or _has_explicit_null_metric(
        art_metrics, direct_entry, a6_primary_keys, require_refs
    ):
        note_parts.append("A6 缺少必要配套观测/引证 (art_thumb_128_ok)，按未测处理")
        return None, cap_reasons, None, "；".join(note_parts)

    thumb_ok = False if (thumb_verified is False or thumb_any is False) else thumb_verified
    eff_score = raw_score
    if eff_score is not None and thumb_ok is False:
        if eff_score > 3.0:
            eff_score = 3.0
        cap_reasons.append("thumb_128_ok/capsule_120x45_readable=False -> A6 封顶 3.0")

    if eff_score is not None and not calibrated and eff_score > BOT_SUBJECTIVE_CAP:
        eff_score = BOT_SUBJECTIVE_CAP
        cap_reasons.append("未真人校准，A6 Bot 初筛封顶 4.0")

    return raw_score, cap_reasons, eff_score, "；".join(note_parts)


def synthesize_d11a(
    subanchors_input: Optional[Mapping[str, Any]] = None,
    art_metrics: Optional[Mapping[str, Any]] = None,
    calibrated: bool = False,
    calibration_info: Optional[Mapping[str, Any]] = None,
    require_evidence_refs: bool = False,
    sub_weights: Optional[Mapping[str, int]] = None,
) -> Dict[str, Any]:
    """Synthesize D11A from six subanchors A1-A6 (20/20/20/15/10/15) with all hard caps."""
    weights = dict(sub_weights or D11A_SUB_WEIGHTS)
    subs_in = subanchors_input if isinstance(subanchors_input, Mapping) else {}
    if isinstance(calibration_info, Mapping):
        cal_unlocks = calibration_info.get("subjective_dim_unlocks")
        if isinstance(cal_unlocks, Mapping) and "D11A" in cal_unlocks:
            cal_valid = bool(cal_unlocks.get("D11A"))
        else:
            cal_valid = bool(calibration_info.get("valid"))
    else:
        cal_valid = bool(calibrated)
    cal_subs = (
        calibration_info.get("subanchor_scores", {})
        if isinstance(calibration_info, Mapping) and cal_valid
        else {}
    )

    def _norm_direct(k: str) -> Optional[Mapping[str, Any]]:
        if k not in subs_in:
            return None
        v = subs_in[k]
        if isinstance(v, Mapping):
            return v
        fv = _as_float(v)
        return {"score": fv} if fv is not None else {"score": None}

    sub_results: Dict[str, Dict[str, Any]] = {}
    lookalike_p0 = False
    lookalike_veto = False
    calibration_divergences: List[Dict[str, Any]] = []

    raw_a1, caps_a1, eff_a1, note_a1 = _score_a1_from_metrics(
        art_metrics, _norm_direct("A1"), require_evidence_refs
    )
    raw_a2, caps_a2, eff_a2, note_a2, lk_hit = _score_a2_from_metrics(
        art_metrics, _norm_direct("A2"), require_evidence_refs
    )
    if lk_hit:
        lookalike_p0 = True
        lookalike_veto = True
    raw_a3, caps_a3, eff_a3, note_a3, lowres_a3 = _score_a3_from_metrics(
        art_metrics, _norm_direct("A3"), require_evidence_refs
    )
    raw_a4, caps_a4, eff_a4, note_a4 = _score_a4_from_metrics(
        art_metrics, _norm_direct("A4"), require_evidence_refs
    )
    raw_a5, caps_a5, eff_a5, note_a5 = _score_a5_from_metrics(
        art_metrics, _norm_direct("A5"), require_evidence_refs
    )
    raw_a6, caps_a6, eff_a6, note_a6 = _score_a6_from_metrics(
        art_metrics, _norm_direct("A6"), require_evidence_refs, cal_valid
    )

    packed = {
        "A1": (raw_a1, eff_a1, caps_a1, note_a1),
        "A2": (raw_a2, eff_a2, caps_a2, note_a2),
        "A3": (raw_a3, eff_a3, caps_a3, note_a3),
        "A4": (raw_a4, eff_a4, caps_a4, note_a4),
        "A5": (raw_a5, eff_a5, caps_a5, note_a5),
        "A6": (raw_a6, eff_a6, caps_a6, note_a6),
    }

    # Reconcile human calibration scores while strictly retaining ALL objective hard caps
    hard_cap_limits: Dict[str, Optional[float]] = {k: None for k in D11A_SUBANCHORS}
    if any("封顶 3.0" in c for c in caps_a1):
        hard_cap_limits["A1"] = 3.0
    elif any("封顶 3.5" in c for c in caps_a1):
        hard_cap_limits["A1"] = 3.5
    if lk_hit:
        hard_cap_limits["A2"] = 2.5
    if any("封顶 3.0" in c for c in caps_a4):
        hard_cap_limits["A4"] = 3.0
    if any("封顶 3.0" in c for c in caps_a5):
        hard_cap_limits["A5"] = 3.0
    if any("封顶 3.0" in c for c in caps_a6):
        hard_cap_limits["A6"] = 3.0

    weighted_sum = 0.0
    measured_weight = 0
    missing_subs: List[str] = []

    for sub in D11A_SUBANCHORS:
        raw_s, eff_s, caps, note = packed[sub]
        d_entry = _norm_direct(sub)
        ev_level = None
        ev_cap_val: Optional[float] = None
        if d_entry is not None:
            raw_ev_lvl = d_entry.get("evidence_level") or d_entry.get("evidence")
            ev_level = str(raw_ev_lvl).upper() if isinstance(raw_ev_lvl, str) and raw_ev_lvl.strip() else None
            if ev_level == "E0":
                eff_s = None
                caps.append("证据等级 E0 -> 未测")
            elif ev_level in EVIDENCE_CAPS and EVIDENCE_CAPS[ev_level] is not None and eff_s is not None:
                ev_cap_val = float(EVIDENCE_CAPS[ev_level])
                if eff_s > ev_cap_val:
                    eff_s = ev_cap_val
                    caps.append(f"证据等级 {ev_level} 封顶 {ev_cap_val:.1f}")

        # Apply human calibration override ONLY to lift Bot 4.0 subjective cap;
        # NEVER bypass E0/E1/E2 evidence caps, A3 low-DPR deduction, or any objective hard cap!
        if cal_valid and sub in cal_subs and eff_s is not None and ev_level != "E0":
            h_score = max(0.0, min(5.0, float(cal_subs[sub])))
            if abs(h_score - eff_s) > 1.0:
                calibration_divergences.append(
                    {
                        "subanchor": sub,
                        "bot_score": round_half_up(eff_s, 2),
                        "human_score": round_half_up(h_score, 2),
                        "delta": round_half_up(h_score - eff_s, 2),
                    }
                )
            cal_eff = h_score
            if sub == "A3" and lowres_a3 > 0:
                cal_eff = max(1.0, cal_eff - 0.5 * lowres_a3)
                caps = [c for c in caps if "低 2x DPR 关键素材" not in c]
                caps.append(
                    f"低 2x DPR 关键素材 {lowres_a3} 件，每件扣 0.5（最低 1.0）-> {cal_eff:.2f}"
                )
            if ev_cap_val is not None and cal_eff > ev_cap_val:
                cal_eff = ev_cap_val
                ev_cap_msg = f"证据等级 {ev_level} 封顶 {ev_cap_val:.1f}"
                if ev_cap_msg not in caps:
                    caps.append(ev_cap_msg)
            if hard_cap_limits[sub] is not None and cal_eff > float(hard_cap_limits[sub]):
                cal_eff = float(hard_cap_limits[sub])
            eff_s = cal_eff

        if eff_s is None:
            missing_subs.append(sub)
        else:
            weighted_sum += eff_s * weights[sub]
            measured_weight += weights[sub]

        sub_results[sub] = {
            "weight": weights[sub],
            "raw_score": raw_s,
            "effective_score": eff_s,
            "evidence_level": ev_level,
            "cap_reasons": caps,
            "deduction_note": note,
        }

    d11a_caps: List[str] = []
    sample_insufficient = False

    if measured_weight == 0:
        d11a_raw = None
        d11a_eff = None
    else:
        d11a_raw = weighted_sum / measured_weight
        d11a_eff = d11a_raw
        if missing_subs:
            sample_insufficient = True
            if d11a_eff > MISSING_SUBMETRIC_CAPS["D11A"]:
                d11a_eff = MISSING_SUBMETRIC_CAPS["D11A"]
            d11a_caps.append(
                f"D11A 缺少子锚点 ({', '.join(missing_subs)})，按已测权重归一并封顶 3.5（样本不足）"
            )
        if not cal_valid and d11a_eff > BOT_SUBJECTIVE_CAP:
            d11a_eff = BOT_SUBJECTIVE_CAP
            d11a_caps.append("主观维无真人校准，Bot 封顶 4.0")

    p0_drafts: List[Dict[str, Any]] = []
    if lookalike_p0:
        p0_drafts.append(
            {
                "id": "F-ART-LOOKALIKE-P0",
                "type": "P0",
                "status": "active",
                "confidence": "高",
                "evidence_status": "confirmed",
                "dimensions": ["D11A"],
                "submetrics": ["A2", "art_lookalike_majority"],
                "title": "美术原创性否决：与模板或竞品「一眼像」票数过半",
                "reason": "art_lookalike_majority=True，A2 封顶 2.5，生成 P0 并触发一票否决",
            }
        )

    return {
        "subanchors": sub_results,
        "raw_score": d11a_raw,
        "effective_score": d11a_eff,
        "measured_weight": measured_weight,
        "missing_subanchors": missing_subs,
        "sample_insufficient": sample_insufficient,
        "cap_reasons": d11a_caps,
        "lookalike_p0": lookalike_p0,
        "lookalike_veto": lookalike_veto,
        "p0_drafts": p0_drafts,
        "calibration_divergences": calibration_divergences,
    }


def compute_weighted_scores(
    dim_scores: Mapping[str, Optional[float]],
    not_applicable: Sequence[str] = (),
    scoring_version: str = SCORING_VERSION_SCHEME_A,
    weights: Optional[Mapping[str, int]] = None,
    core_dims: Optional[Sequence[str]] = None,
    legacy_d11: Optional[float] = None,
) -> Dict[str, Any]:
    """Compute Scheme A (or v2.0-equal) weighted total, group subtotals, and legacy 12-dim avg."""
    is_equal_mode = scoring_version == SCORING_VERSION_EQUAL

    # Legacy 12-dim simple average (reference)
    legacy_vals: List[float] = []
    for d in LEGACY_12_DIMS:
        if d == "D11":
            if legacy_d11 is not None:
                legacy_vals.append(float(legacy_d11))
            elif "D11" in dim_scores and dim_scores["D11"] is not None:
                legacy_vals.append(float(dim_scores["D11"]))
            else:
                parts = [
                    float(dim_scores[k])
                    for k in ("D11A", "D11B")
                    if k in dim_scores and dim_scores[k] is not None
                ]
                if parts:
                    legacy_vals.append(sum(parts) / len(parts))
        else:
            v = dim_scores.get(d)
            if v is not None:
                legacy_vals.append(float(v))
    legacy_equal_avg = (sum(legacy_vals) / len(legacy_vals)) if legacy_vals else None

    if is_equal_mode:
        protected = set(core_dims or ("D1", "D2", "D12"))
        na_set = {d for d in not_applicable if d in LEGACY_12_DIMS and d not in protected}
        rejected_na = [d for d in not_applicable if d in protected]
        applicable = [d for d in LEGACY_12_DIMS if d not in na_set]
        measured = [
            float(dim_scores[d])
            for d in applicable
            if dim_scores.get(d) is not None
        ]
        untested = [d for d in applicable if dim_scores.get(d) is None]
        total = (sum(measured) / len(measured)) if measured else None
        eff_w = {d: (1.0 / len(applicable) if d in applicable else 0.0) for d in LEGACY_12_DIMS}
        return {
            "scoring_version": SCORING_VERSION_EQUAL,
            "total": total,
            "total_display": round_half_up(total, 2),
            "measured_avg": total,
            "measured_avg_display": round_half_up(total, 2),
            "complete_total": None if untested else total,
            "incomplete": len(untested) > 0,
            "untested_dims": untested,
            "not_applicable": sorted(na_set),
            "rejected_not_applicable": rejected_na,
            "applicable_weight": len(applicable),
            "measured_weight": len(measured),
            "effective_weights": eff_w,
            "groups": {"art": None, "gameplay": None, "uxtech": None},
            "groups_display": {"art": None, "gameplay": None, "uxtech": None},
            "group_incomplete": {"art": True, "gameplay": True, "uxtech": True},
            "legacy_equal_avg": legacy_equal_avg,
            "legacy_equal_avg_display": round_half_up(legacy_equal_avg, 2),
        }

    # Scheme A 13-dimension weighted calculation
    base_weights = dict(weights or WEIGHTS_SCHEME_A)
    protected = set(core_dims or ("D1", "D2", "D11A", "D12"))
    na_set = {d for d in not_applicable if d in base_weights and d not in protected}
    rejected_na = [d for d in not_applicable if d in protected]

    applicable_dims = [d for d in base_weights if d not in na_set]
    applicable_weight = sum(base_weights[d] for d in applicable_dims)

    measured_sum = 0.0
    measured_weight = 0
    untested_dims: List[str] = []

    for d in applicable_dims:
        score = dim_scores.get(d)
        if score is None:
            untested_dims.append(d)
        else:
            measured_sum += float(score) * base_weights[d]
            measured_weight += base_weights[d]

    total = (measured_sum / measured_weight) if measured_weight > 0 else None
    incomplete = len(untested_dims) > 0

    effective_weights: Dict[str, float] = {}
    for d, w in base_weights.items():
        if d in na_set or applicable_weight == 0:
            effective_weights[d] = 0.0
        else:
            effective_weights[d] = w / applicable_weight

    # Group subtotals (renormalized over applicable measured dims within each group)
    groups_out: Dict[str, Optional[float]] = {}
    groups_display: Dict[str, Optional[float]] = {}
    group_incomplete: Dict[str, bool] = {}

    for g_name, g_spec in GROUPS_SCHEME_A.items():
        g_dims = [d for d in g_spec["dims"] if d not in na_set]
        g_sum = 0.0
        g_w = 0
        g_missing = False
        for d in g_dims:
            sc = dim_scores.get(d)
            if sc is None:
                g_missing = True
            else:
                g_sum += float(sc) * base_weights[d]
                g_w += base_weights[d]
        g_val = (g_sum / g_w) if g_w > 0 else None
        groups_out[g_name] = g_val
        groups_display[g_name] = round_half_up(g_val, 2)
        group_incomplete[g_name] = g_missing or (len(g_dims) == 0)

    return {
        "scoring_version": scoring_version,
        "total": total,
        "total_display": round_half_up(total, 2),
        "measured_avg": total,
        "measured_avg_display": round_half_up(total, 2),
        "complete_total": None if incomplete else total,
        "incomplete": incomplete,
        "untested_dims": untested_dims,
        "not_applicable": sorted(na_set),
        "rejected_not_applicable": rejected_na,
        "applicable_weight": applicable_weight,
        "measured_weight": measured_weight,
        "effective_weights": effective_weights,
        "groups": groups_out,
        "groups_display": groups_display,
        "group_incomplete": group_incomplete,
        "legacy_equal_avg": legacy_equal_avg,
        "legacy_equal_avg_display": round_half_up(legacy_equal_avg, 2),
    }


def _apply_dimension_caps(
    dim: str,
    raw_score: Optional[float],
    evidence_level: Optional[str],
    calibrated: bool,
    missing_submetric: bool = False,
    errors_under_normal_load: int = 0,
    rater: Optional[str] = None,
    rules: Optional[Mapping[str, Any]] = None,
) -> Tuple[Optional[float], List[str], bool]:
    """Apply evidence cap, missing-submetric cap, subjective Bot cap, and normal-load error cap."""
    cap_reasons: List[str] = []
    sample_insufficient = False

    ev_caps = (rules or {}).get("evidence_caps", EVIDENCE_CAPS)
    miss_caps = (rules or {}).get("missing_submetric_caps", MISSING_SUBMETRIC_CAPS)
    subj_dims = tuple((rules or {}).get("subjective_dims", SUBJECTIVE_DIMS))
    bot_cap = float((rules or {}).get("bot_subjective_cap", BOT_SUBJECTIVE_CAP))

    ev = str(evidence_level).upper() if evidence_level else None
    if ev == "E0":
        cap_reasons.append("证据等级 E0 -> 未测（不记 0）")
        return None, cap_reasons, False

    if raw_score is None:
        return None, cap_reasons, False

    eff = max(0.0, min(5.0, float(raw_score)))

    # Evidence cap
    if ev in ev_caps and ev_caps[ev] is not None:
        cap_val = float(ev_caps[ev])
        if ev == "E1":
            sample_insufficient = True
            cap_reasons.append(f"证据等级 E1（样本不足）封顶 {cap_val:.1f}")
        if eff > cap_val:
            eff = cap_val
            if ev != "E1":
                cap_reasons.append(f"证据等级 {ev} 封顶 {cap_val:.1f}")

    # Missing submetric cap
    if missing_submetric and dim in miss_caps:
        m_cap = float(miss_caps[dim])
        if dim == "D11A":
            sample_insufficient = True
        if eff > m_cap:
            eff = m_cap
        cap_reasons.append(f"{dim} 缺少子指标，封顶 {m_cap:.1f}")

    # Subjective Bot cap (must be explicitly unlocked via validated per-dimension human calibration)
    dim_unlocked = bool(calibrated)
    if dim in subj_dims and not dim_unlocked:
        if eff > bot_cap:
            eff = bot_cap
            cap_reasons.append(f"主观维 {dim} 无真人校准，Bot 硬封顶 {bot_cap:.1f}")

    # Normal load errors -> D12 < 2.0 (capped at 1.5)
    if dim == "D12" and errors_under_normal_load > 0:
        if eff >= 2.0:
            eff = 1.5
        cap_reasons.append(
            f"正常负载存在 {errors_under_normal_load} 个报错 -> D12 压至 <2.0（{eff:.1f}）"
        )

    return eff, cap_reasons, sample_insufficient


def _infer_errors_under_normal_load(
    metrics: Optional[Mapping[str, Any]] = None,
    evidence: Optional[Mapping[str, Any]] = None,
    payload: Optional[Mapping[str, Any]] = None,
) -> int:
    candidates: List[int] = []
    if isinstance(payload, Mapping):
        for k in ("errors_under_normal_load", "normal_load_errors"):
            v = payload.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                candidates.append(max(0, int(v)))
    if isinstance(metrics, Mapping):
        summary = metrics.get("summary") if isinstance(metrics.get("summary"), Mapping) else metrics
        for k in ("errors_under_normal_load", "normal_load_errors"):
            v = summary.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                candidates.append(max(0, int(v)))
    if isinstance(evidence, Mapping):
        ev_metrics = evidence.get("metrics")
        if isinstance(ev_metrics, Mapping):
            val, _, _, _ = _extract_evidence_metric(
                ev_metrics, ("normal_load_errors", "errors_under_normal_load"), require_refs=False
            )
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                candidates.append(max(0, int(val)))
        steam_ev = evidence.get("steam")
        if isinstance(steam_ev, Mapping) and isinstance(steam_ev.get("build"), Mapping):
            b = steam_ev["build"]
            for k in ("error_count", "crash_count"):
                v = b.get(k)
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    candidates.append(max(0, int(v)))
    return max(candidates) if candidates else 0


def score_evaluation(
    metrics: Optional[Mapping[str, Any]],
    config: Optional[Mapping[str, Any]],
    anchors: Optional[Mapping[str, Any]],
    evidence: Optional[Mapping[str, Any]] = None,
    platform: Optional[Mapping[str, Any]] = None,
    calibration: Optional[Any] = None,
    video_eval: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Compute primary dimension scores from metrics, config, anchors, evidence, platform & calibration."""
    cfg = config if isinstance(config, Mapping) else {}
    anc = anchors if isinstance(anchors, Mapping) else {}
    ev = evidence if isinstance(evidence, Mapping) else {}
    ev_metrics_raw = ev.get("metrics") if isinstance(ev.get("metrics"), Mapping) else {}
    ev_metrics: Dict[str, Any] = dict(ev_metrics_raw)
    ev_levels = ev.get("evidence_levels") if isinstance(ev.get("evidence_levels"), Mapping) else {}
    ev_dims = ev.get("dimensions") if isinstance(ev.get("dimensions"), Mapping) else {}

    v_patch = (
        video_eval.get("evidence_patch")
        if isinstance(video_eval, Mapping) and isinstance(video_eval.get("evidence_patch"), Mapping)
        else None
    )
    v_dim_ev = (
        v_patch.get("dimension_evidence")
        if isinstance(v_patch, Mapping) and isinstance(v_patch.get("dimension_evidence"), Mapping)
        else {}
    )
    v_metrics = (
        v_patch.get("metrics")
        if isinstance(v_patch, Mapping) and isinstance(v_patch.get("metrics"), Mapping)
        else {}
    )
    if v_metrics and "art_static_area_ratio" not in ev_metrics:
        v_sar = v_metrics.get("art_static_area_ratio")
        if isinstance(v_sar, Mapping) and v_sar.get("value") is not None:
            ev_metrics["art_static_area_ratio"] = {
                "value": v_sar.get("value"),
                "reference": v_sar.get("reference") or "video-eval-v1.1",
                "reason": v_sar.get("reason") or "video-eval-v1.1 16x9 static_area_ratio",
                "genre_exemption": bool(v_sar.get("genre_exemption")),
            }
    summary = (
        metrics.get("summary")
        if isinstance(metrics, Mapping) and isinstance(metrics.get("summary"), Mapping)
        else (metrics if isinstance(metrics, Mapping) else {})
    )

    rules = load_rules_json()
    scoring_version = str(cfg.get("scoring_version") or SCORING_VERSION_SCHEME_A)
    raw_genre = cfg.get("genre") or anc.get("profile")
    genre = normalize_genre(str(raw_genre)) if raw_genre else None
    gate_cfg = cfg.get("gate") if isinstance(cfg.get("gate"), Mapping) else {}
    min_reviewers = int(gate_cfg.get("human_calibration_min_reviewers", 3))
    target_round = next(
        (
            str(r).strip()
            for r in (
                ev.get("round"),
                metrics.get("round") if isinstance(metrics, Mapping) else None,
                summary.get("round") if isinstance(summary, Mapping) else None,
                cfg.get("round"),
            )
            if isinstance(r, str) and r.strip()
        ),
        None,
    )
    cal_info = evaluate_human_calibration(calibration, min_reviewers=min_reviewers, target_round=target_round)
    calibrated = bool(cal_info["valid"])
    dim_unlocks = cal_info.get("subjective_dim_unlocks") if isinstance(cal_info.get("subjective_dim_unlocks"), Mapping) else {}

    errors_under_normal_load = _infer_errors_under_normal_load(metrics, ev)
    anc_dims = anc.get("dimensions") if isinstance(anc.get("dimensions"), Mapping) else {}

    bt_raw = summary.get("balance_telemetry") if isinstance(summary, Mapping) else None
    bal_audit: Optional[Dict[str, Any]] = None
    if isinstance(bt_raw, Mapping) and bt_raw.get("available"):
        cand_audit = audit_balance(metrics or {"summary": summary}, config=cfg, genre=genre, rules=rules)
        if cand_audit.get("applicable") and cand_audit.get("status") == "evaluated":
            bal_audit = cand_audit
    bal_dims = bal_audit.get("dimensions", {}) if isinstance(bal_audit, Mapping) else {}
    bal_path_codes = {
        str(p.get("code"))
        for p in (bal_audit.get("pathologies") or [])
        if isinstance(p, Mapping) and p.get("code")
    } if isinstance(bal_audit, Mapping) else set()

    not_applicable: List[str] = []
    if isinstance(gate_cfg.get("not_applicable"), Sequence) and not isinstance(gate_cfg.get("not_applicable"), str):
        not_applicable.extend(str(d) for d in gate_cfg["not_applicable"])

    # Auto-exclude genre default_not_applicable_dims (e.g., narrative D3/D8) unless explicitly scored or video-applicable
    default_na_dims: List[str] = []
    g_rules_spec = (rules.get("genres") or {}).get(genre) if genre and isinstance(rules.get("genres"), Mapping) else None
    for src_map in (g_rules_spec, cfg, anc):
        if isinstance(src_map, Mapping):
            dna = src_map.get("default_not_applicable_dims")
            if isinstance(dna, Sequence) and not isinstance(dna, str):
                for item in dna:
                    s_item = str(item)
                    if s_item not in default_na_dims:
                        default_na_dims.append(s_item)
    video_hit_applicable = bool(
        isinstance(video_eval, Mapping)
        and isinstance(video_eval.get("hit_feel_scorecard"), Mapping)
        and video_eval["hit_feel_scorecard"].get("applicable") is True
    )
    for d_na in default_na_dims:
        if d_na in not_applicable:
            continue
        has_ev_score = (
            d_na in ev_dims
            and isinstance(ev_dims[d_na], Mapping)
            and _as_float(ev_dims[d_na].get("score")) is not None
        )
        if has_ev_score:
            continue
        if d_na == "D3" and video_hit_applicable:
            continue
        not_applicable.append(d_na)

    dim_results: Dict[str, Dict[str, Any]] = {}

    def _get_ev_level(dim: str, default: str) -> str:
        if dim in ev_levels and ev_levels[dim]:
            return str(ev_levels[dim]).upper()
        if dim in ev_dims and isinstance(ev_dims[dim], Mapping):
            lvl = ev_dims[dim].get("evidence_level") or ev_dims[dim].get("evidence")
            if lvl:
                return str(lvl).upper()
        return default

    def _override_from_ev_dims(dim: str) -> Tuple[Optional[float], Optional[str], Optional[str], Optional[str]]:
        if dim in ev_dims and isinstance(ev_dims[dim], Mapping):
            entry = ev_dims[dim]
            return (
                _as_float(entry.get("score")),
                entry.get("rater"),
                _pick_first_text(entry, _REASON_KEYS) or None,
                _pick_first_text(entry, _REF_KEYS) or None,
            )
        return None, None, None, None

    # --- D1: Onboarding & First 30s Hook ---
    d1_anc = anc_dims.get("D1", {}) if isinstance(anc_dims, Mapping) else {}
    d1_subs: List[float] = []
    d1_notes: List[str] = []
    d1_missing = False
    fs_val = _as_float(summary.get("first_success_p50_s"))
    if fs_val is None:
        v, _, _, _ = _extract_evidence_metric(ev_metrics, ("first_success_p50_s", "first_meaningful_choice_p50_s"))
        fs_val = _as_float(v)
    if fs_val is not None:
        s_fs = _score_band_lower_better(
            fs_val, d1_anc.get("first_success_p50_s", {"5": 10, "4": 15, "3": 30, "2": 60})
        )
        d1_subs.append(s_fs)
        d1_notes.append(f"首个成果 P50={fs_val:.1f}s（{s_fs:.0f}分档）")
    else:
        d1_missing = True
        d1_notes.append("缺少首个成果 P50")

    ns_val = _as_float(summary.get("novice_survival_p50_s"))
    if ns_val is None:
        v, _, _, _ = _extract_evidence_metric(ev_metrics, ("novice_survival_p50_s",))
        ns_val = _as_float(v)
    if ns_val is not None:
        s_ns = _score_band_higher_better(
            ns_val, d1_anc.get("novice_survival_p50_s", {"5": 90, "4": 75, "3": 60, "2": 30})
        )
        d1_subs.append(s_ns)
        d1_notes.append(f"新手存活 P50={ns_val:.1f}s（{s_ns:.0f}分档）")
    else:
        d1_missing = True
        d1_notes.append("缺少新手存活 P50")

    ev_s, ev_r, ev_note, _ = _override_from_ev_dims("D1")
    d1_raw = ev_s if ev_s is not None else (round_to_half(sum(d1_subs) / len(d1_subs)) if d1_subs else None)
    d1_ev = _get_ev_level("D1", "E3" if d1_subs else "E0")
    d1_eff, d1_caps, d1_insuff = _apply_dimension_caps(
        "D1", d1_raw, d1_ev, calibrated, missing_submetric=d1_missing and ev_s is None, rater=ev_r, rules=rules
    )
    dim_results["D1"] = {
        "raw_score": d1_raw,
        "effective_score": d1_eff,
        "evidence_level": d1_ev,
        "cap_reasons": d1_caps,
        "deduction_note": ev_note or "；".join(d1_notes),
        "sample_insufficient": d1_insuff,
        "not_applicable": "D1" in not_applicable,
    }

    # --- D2: Input Responsiveness ---
    d2_anc = anc_dims.get("D2", {}) if isinstance(anc_dims, Mapping) else {}
    d2_notes: List[str] = []
    in_p95 = _as_float(summary.get("input_to_feedback_p95_frames"))
    if in_p95 is None:
        v, _, _, _ = _extract_evidence_metric(ev_metrics, ("input_to_feedback_p95_frames",))
        in_p95 = _as_float(v)
    d2_auto: Optional[float] = None
    if in_p95 is not None:
        d2_auto = _score_band_lower_better(
            in_p95, d2_anc.get("input_to_feedback_p95_frames", {"5": 1, "4": 2, "3": 3, "2": 5})
        )
        d2_notes.append(f"输入到反馈 P95={in_p95:.2f}帧（{d2_auto:.0f}分档）")
    ev_s, ev_r, ev_note, _ = _override_from_ev_dims("D2")
    d2_raw = ev_s if ev_s is not None else d2_auto
    d2_ev = _get_ev_level("D2", "E3" if d2_auto is not None else "E0")
    d2_eff, d2_caps, d2_insuff = _apply_dimension_caps(
        "D2", d2_raw, d2_ev, calibrated, rater=ev_r, rules=rules
    )
    dim_results["D2"] = {
        "raw_score": d2_raw,
        "effective_score": d2_eff,
        "evidence_level": d2_ev,
        "cap_reasons": d2_caps,
        "deduction_note": ev_note or ("；".join(d2_notes) or "未测"),
        "sample_insufficient": d2_insuff,
        "not_applicable": "D2" in not_applicable,
    }

    # --- D3: Hit Feel / Feedback (Subjective) ---
    ev_s, ev_r, ev_note, _ = _override_from_ev_dims("D3")
    v_d3 = v_dim_ev.get("D3") if isinstance(v_dim_ev.get("D3"), Mapping) else None
    d3_from_video = False
    if ev_s is None and "D3" not in not_applicable and v_d3 is not None and v_d3.get("suggested_score") is not None:
        raw_v_d3 = v_d3.get("raw_hit_feel_composite")
        ev_s = _as_float(raw_v_d3) if raw_v_d3 is not None else _as_float(v_d3.get("suggested_score"))
        d3_from_video = ev_s is not None
    default_d3_ev = (
        str(v_d3.get("evidence_level") or "E2").upper()
        if d3_from_video and v_d3 is not None
        else ("E2" if ev_s is not None else "E0")
    )
    d3_ev = _get_ev_level("D3", default_d3_ev)
    d3_eff, d3_caps, d3_insuff = _apply_dimension_caps(
        "D3", ev_s, d3_ev, bool(dim_unlocks.get("D3", False)), rater=ev_r, rules=rules
    )
    d3_note_final = ev_note or (
        f"视频打击感取证回填（mode={v_d3.get('hit_feel_mode')}，ref={v_d3.get('reference')}）"
        if d3_from_video and v_d3 is not None
        else ("无实测证据，记未测" if ev_s is None else "")
    )
    if bal_audit is not None:
        b6_entry = bal_dims.get("B6") if isinstance(bal_dims.get("B6"), Mapping) else {}
        b6_metrics = b6_entry.get("metrics") if isinstance(b6_entry.get("metrics"), Mapping) else {}
        hf_sep = b6_metrics.get("hitfeel_tier_separation")
        hs_p95 = _as_float(b6_metrics.get("hitstop_ms_per_s_p95"))
        if hf_sep is not None or hs_p95 is not None:
            d3_warn_parts: List[str] = []
            if hs_p95 is not None and hs_p95 > 300.0:
                d3_warn_parts.append(f"每秒累计顿帧 P95={hs_p95:.0f}ms > 300ms（顿帧发闷）")
            if hf_sep is False:
                d3_warn_parts.append("轻/中/重/终结打击感同档无区分")
            if d3_warn_parts:
                warn_txt = "数值×打击感耦合警示：" + "，".join(d3_warn_parts) + "（封顶 3.5）"
                if d3_eff is not None and d3_eff > 3.5:
                    d3_eff = 3.5
                if warn_txt not in d3_caps:
                    d3_caps.append(warn_txt)
                d3_note_final = f"{d3_note_final}；{warn_txt}".strip("；")
    dim_results["D3"] = {
        "raw_score": ev_s,
        "effective_score": d3_eff,
        "evidence_level": d3_ev,
        "cap_reasons": d3_caps,
        "deduction_note": d3_note_final,
        "sample_insufficient": d3_insuff,
        "not_applicable": "D3" in not_applicable,
    }
    if v_d3 is not None:
        dim_results["D3"]["video_evidence"] = dict(v_d3)

    # --- D4: Warning Readability (with genre substitutes) ---
    d4_anc = anc_dims.get("D4", {}) if isinstance(anc_dims, Mapping) else {}
    d4_auto: Optional[float] = None
    d4_notes: List[str] = []
    if genre == "tower-defense":
        sub_spec = anc.get("D4_substitute") or (
            (g_rules_spec.get("d4_substitute") if isinstance(g_rules_spec, Mapping) else None) or {}
        )
        metric_name = sub_spec.get("metric", "wave_preview_and_counter_readability")
        v, _, _, _ = _extract_evidence_metric(
            ev_metrics, (metric_name, "wave_preview_and_counter_readability", "enemy_intent_visible_rate")
        )
        fv = _as_float(v)
        if fv is not None:
            d4_auto = _score_band_higher_better(
                fv, sub_spec.get("bands", {"5": 0.95, "4": 0.85, "3": 0.70, "2": 0.50})
            )
            d4_notes.append(f"手工替代指标 {metric_name}={fv:.2f}（{d4_auto:.0f}分档）")
    elif genre == "narrative":
        sub_spec = anc.get("D4_substitute") or (
            (g_rules_spec.get("d4_substitute") if isinstance(g_rules_spec, Mapping) else None) or {}
        )
        metric_name = sub_spec.get("metric", "choice_consequence_foreshadow_rate")
        v, _, _, _ = _extract_evidence_metric(
            ev_metrics, (metric_name, "choice_consequence_foreshadow_rate", "foreshadow_readability_rate")
        )
        fv = _as_float(v)
        if fv is not None:
            d4_auto = _score_band_higher_better(
                fv, sub_spec.get("bands", {"5": 0.90, "4": 0.75, "3": 0.60, "2": 0.45})
            )
            d4_notes.append(f"手工替代指标 {metric_name}={fv:.2f}（{d4_auto:.0f}分档）")
    elif genre == "card-rpg" or "D4_substitute" in anc:
        sub_spec = anc.get("D4_substitute", {})
        metric_name = sub_spec.get("metric", "enemy_intent_visible_rate")
        v, _, _, _ = _extract_evidence_metric(ev_metrics, (metric_name, "intent_visibility_rate"))
        fv = _as_float(v)
        if fv is not None:
            d4_auto = _score_band_higher_better(
                fv, sub_spec.get("bands", {"5": 0.95, "4": 0.85, "3": 0.70, "2": 0.50})
            )
            d4_notes.append(f"手工替代指标 {metric_name}={fv:.2f}（{d4_auto:.0f}分档）")
    elif genre == "puzzle" or "rule_readability" in anc:
        v, _, _, _ = _extract_evidence_metric(ev_metrics, ("rule_readability_rate", "rule_readability"))
        fv = _as_float(v)
        if fv is not None:
            d4_auto = _score_band_higher_better(
                fv, anc.get("rule_readability", {"5": 0.90, "4": 0.75, "3": 0.60}), floor=2.0
            )
            d4_notes.append(f"手工替代指标 规则可读性={fv:.2f}（{d4_auto:.0f}分档）")
    else:
        udr = _as_float(summary.get("unfair_death_ratio"))
        if udr is None:
            v, _, _, _ = _extract_evidence_metric(ev_metrics, ("unfair_death_ratio",))
            udr = _as_float(v)
        if udr is not None:
            d4_auto = _score_band_lower_better(
                udr, d4_anc.get("unfair_death_ratio", {"5": 0.0, "4": 0.05, "3": 0.15, "2": 0.30})
            )
            d4_notes.append(f"不公平死亡占比={udr:.2%}（{d4_auto:.0f}分档）")

    ev_s, ev_r, ev_note, _ = _override_from_ev_dims("D4")
    d4_raw = ev_s if ev_s is not None else d4_auto
    d4_ev = _get_ev_level("D4", "E3" if d4_auto is not None else "E0")
    d4_eff, d4_caps, d4_insuff = _apply_dimension_caps(
        "D4", d4_raw, d4_ev, calibrated, rater=ev_r, rules=rules
    )
    dim_results["D4"] = {
        "raw_score": d4_raw,
        "effective_score": d4_eff,
        "evidence_level": d4_ev,
        "cap_reasons": d4_caps,
        "deduction_note": ev_note or ("；".join(d4_notes) or "未测"),
        "sample_insufficient": d4_insuff,
        "not_applicable": "D4" in not_applicable,
    }

    # --- D5: Challenge & Tension ---
    d5_auto: Optional[float] = None
    d5_notes: List[str] = []
    s_dc: Optional[float] = None
    raw_dc = _as_float(summary.get("max_death_cause_share"))
    eff_dc = _as_float(summary.get("effective_max_death_cause_share"))
    used_dc = eff_dc if eff_dc is not None else raw_dc
    if used_dc is not None:
        s_dc = _score_band_lower_better(used_dc, {"5": 0.35, "4": 0.45, "3": 0.60, "2": 0.75})
        if eff_dc is not None and raw_dc is not None and abs(eff_dc - raw_dc) > 1e-9:
            d5_notes.append(
                f"最大单项死因占比={raw_dc:.2%}（小败局贝叶斯平滑后={eff_dc:.2%}，{s_dc:.0f}分档）"
            )
        else:
            d5_notes.append(f"最大单项死因占比={used_dc:.2%}（{s_dc:.0f}分档）")

    s_grad: Optional[float] = None
    grad = summary.get("persona_skill_gradient")
    if isinstance(grad, Mapping) and grad.get("available"):
        novice_wr = _as_float(grad.get("novice_win_rate"))
        mid_wr = _as_float(grad.get("mid_win_rate"))
        skilled_wr = _as_float(grad.get("skilled_win_rate"))
        spread = _as_float(grad.get("spread"))
        if spread is None and novice_wr is not None and skilled_wr is not None:
            spread = skilled_wr - novice_wr
        wipeout = bool(grad.get("wipeout"))
        trivial_all_win = bool(grad.get("trivial_all_win"))
        upper_sat = bool(grad.get("upper_ceiling_saturated"))
        monotonic_ok = (
            bool(grad.get("monotonic_ok"))
            if "monotonic_ok" in grad
            else (
                novice_wr is not None
                and skilled_wr is not None
                and novice_wr < skilled_wr
                and (mid_wr is None or novice_wr <= mid_wr <= skilled_wr)
            )
        )
        if novice_wr is not None and skilled_wr is not None:
            if novice_wr > skilled_wr + 0.10:
                s_grad = 1.5
                grad_desc = "画像胜率倒挂"
            elif wipeout:
                s_grad = 2.0
                grad_desc = "全员全灭"
            elif trivial_all_win:
                s_grad = 2.5
                grad_desc = "全员无脑满胜"
            elif monotonic_ok and (spread or 0.0) >= 0.35 and upper_sat:
                s_grad = 3.5
                grad_desc = "上段饱和"
            elif monotonic_ok and (spread or 0.0) >= 0.35 and not upper_sat:
                if (
                    0.05 <= novice_wr <= 0.45
                    and (mid_wr is None or 0.30 <= mid_wr <= 0.85)
                    and skilled_wr >= 0.70
                ):
                    s_grad = 5.0
                    grad_desc = "完整健康梯度"
                else:
                    s_grad = 4.5
                    grad_desc = "健康梯度"
            else:
                s_grad = 3.0
                grad_desc = "温和正梯度"
            d5_notes.append(
                f"画像技巧梯度（novice={novice_wr:.0%}, "
                + (f"mid={mid_wr:.0%}, " if mid_wr is not None else "")
                + f"skilled={skilled_wr:.0%}, {grad_desc}）={s_grad:.1f}分"
            )

    s_balance_curve: Optional[float] = None
    d5_bal_cap: Optional[float] = None
    if bal_audit is not None:
        bc_scores = [
            _as_float((bal_dims.get(k) or {}).get("score"))
            for k in ("B1", "B3", "B4")
        ]
        bc_valid = [x for x in bc_scores if x is not None]
        if bc_valid:
            s_balance_curve = round_to_half(sum(bc_valid) / len(bc_valid))
            bal_tags: List[str] = []
            if "sponge_enemy" in bal_path_codes:
                bal_tags.append("小怪海绵(HTK>10/精英TTK>30s)")
                d5_bal_cap = min(d5_bal_cap, 3.0) if d5_bal_cap is not None else 3.0
            if "trivial_oneshot" in bal_path_codes:
                bal_tags.append("假一击必杀(普通HTK=1)")
                d5_bal_cap = min(d5_bal_cap, 3.0) if d5_bal_cap is not None else 3.0
            if "difficulty_cliff" in bal_path_codes:
                bal_tags.append("单波断崖陡墙(>70%)")
                d5_bal_cap = min(d5_bal_cap, 3.0) if d5_bal_cap is not None else 3.0
            tag_suffix = f"（检出：{'、'.join(bal_tags)}）" if bal_tags else ""
            d5_notes.append(f"数值曲线（B1/B3/B4）={s_balance_curve:.1f}分{tag_suffix}")

    d5_parts = [x for x in (s_dc, s_grad, s_balance_curve) if x is not None]
    if len(d5_parts) >= 2:
        d5_auto = round_to_half(sum(d5_parts) / len(d5_parts))
    elif len(d5_parts) == 1:
        d5_auto = d5_parts[0]
    if d5_auto is not None and d5_bal_cap is not None and d5_auto > d5_bal_cap:
        d5_auto = d5_bal_cap

    ev_s, ev_r, ev_note, _ = _override_from_ev_dims("D5")
    d5_raw = ev_s if ev_s is not None else d5_auto
    d5_ev = _get_ev_level("D5", "E3" if d5_auto is not None else "E0")
    d5_eff, d5_caps, d5_insuff = _apply_dimension_caps(
        "D5", d5_raw, d5_ev, calibrated, rater=ev_r, rules=rules
    )
    if ev_s is None and d5_bal_cap is not None:
        d5_caps.append(f"数值曲线病灶触发 D5 封顶 {d5_bal_cap:.1f}")
    dim_results["D5"] = {
        "raw_score": d5_raw,
        "effective_score": d5_eff,
        "evidence_level": d5_ev,
        "cap_reasons": d5_caps,
        "deduction_note": ev_note or ("；".join(d5_notes) or "未测"),
        "sample_insufficient": d5_insuff,
        "not_applicable": "D5" in not_applicable,
    }

    # --- D6: Decision Depth ---
    ev_s, ev_r, ev_note, _ = _override_from_ev_dims("D6")
    d6_auto: Optional[float] = None
    d6_auto_note = ""
    d6_dead_wp = False
    if ev_s is None and bal_audit is not None:
        b2_entry = bal_dims.get("B2") if isinstance(bal_dims.get("B2"), Mapping) else {}
        b2_sc = _as_float(b2_entry.get("score"))
        if b2_sc is not None:
            d6_auto = b2_sc
            d6_auto_note = f"弱点与技巧断点实测（B2={b2_sc:.1f}分：{b2_entry.get('note') or ''}）"
            if "dead_weakpoint" in bal_path_codes:
                d6_dead_wp = True
                d6_auto = min(d6_auto, 2.5)
                d6_auto_note += "；弱点无离散收益（HTK缩减≤5%），封顶 2.5"
    d6_raw = ev_s if ev_s is not None else d6_auto
    d6_ev = _get_ev_level("D6", "E2" if ev_s is not None else ("E3" if d6_auto is not None else "E0"))
    d6_eff, d6_caps, d6_insuff = _apply_dimension_caps(
        "D6", d6_raw, d6_ev, calibrated, rater=ev_r, rules=rules
    )
    if d6_dead_wp:
        if d6_eff is not None and d6_eff > 2.5:
            d6_eff = 2.5
        d6_caps.append("弱点无离散收益（HTK 缩减 ≤5%），D6 封顶 2.5")
    dim_results["D6"] = {
        "raw_score": d6_raw,
        "effective_score": d6_eff,
        "evidence_level": d6_ev,
        "cap_reasons": d6_caps,
        "deduction_note": ev_note or (d6_auto_note if d6_auto is not None else ("未测" if d6_raw is None else "")),
        "sample_insufficient": d6_insuff,
        "not_applicable": "D6" in not_applicable,
    }

    # --- D7: Content Diversity ---
    d7_missing = False
    d7_auto: Optional[float] = None
    d7_notes: List[str] = []
    dc_types = _as_float(summary.get("death_cause_types"))
    enc_types = _as_float(summary.get("encountered_enemy_types"))
    distinct_upgrades = _as_float(summary.get("distinct_upgrades_seen"))
    distinct_builds = _as_float(summary.get("distinct_builds_count"))

    threat_types = max(int(dc_types or 0), int(enc_types or 0))
    s_threat: Optional[float] = None
    if threat_types > 0:
        s_threat = _score_band_higher_better(threat_types, {"5": 5, "4": 4, "3": 3, "2": 2})

    ne_5m_raw, _, _, _ = _extract_evidence_metric(ev_metrics, ("new_events_first_5min",))
    ne_pm_raw, _, _, _ = _extract_evidence_metric(ev_metrics, ("new_events_per_min",))
    ne_5m = _as_float(ne_5m_raw)
    ne_pm = _as_float(ne_pm_raw)
    s_events: Optional[float] = None
    if ne_5m is not None or ne_pm is not None:
        eff_5m = ne_5m if ne_5m is not None else float(ne_pm) * 5.0
        s_events = _score_band_higher_better(eff_5m, {"5": 8, "4": 5, "3": 3, "2": 1})
        d7_notes.append(f"前5分钟新事件={eff_5m:.1f}（{s_events:.0f}分档）")
    elif (enc_types or 0) > 0 and ((distinct_upgrades or 0) >= 2 or (distinct_builds or 0) >= 3):
        event_variety = int(enc_types or 0) + int(distinct_upgrades or 0)
        s_events = _score_band_higher_better(event_variety, {"5": 11, "4": 8, "3": 5, "2": 3})
        d7_notes.append(
            f"实遇敌种+机制事件={event_variety}（敌种={int(enc_types or 0)}, 升级/事件={int(distinct_upgrades or 0)}，{s_events:.0f}分档）"
        )

    if s_threat is not None and s_events is not None:
        d7_auto = round_to_half((s_threat + s_events) / 2.0)
        d7_missing = False
        d7_notes.insert(0, f"威胁种类={threat_types}（{s_threat:.0f}分档）")
    elif s_threat is not None:
        d7_auto = s_threat
        d7_missing = True  # only threat/death_cause_types without event variety or new_events_per_min
        if (enc_types or 0) > (dc_types or 0):
            d7_notes.append(f"实遇敌种={threat_types}（缺前5分钟新事件密度，封顶4.5）")
        else:
            d7_notes.append(f"死因种类={int(dc_types or 0)}（缺前5分钟新事件密度，封顶4.5）")
    elif s_events is not None:
        d7_auto = s_events
        d7_missing = True
    ev_s, ev_r, ev_note, _ = _override_from_ev_dims("D7")
    d7_raw = ev_s if ev_s is not None else d7_auto
    d7_ev = _get_ev_level("D7", "E3" if d7_auto is not None else "E0")
    d7_eff, d7_caps, d7_insuff = _apply_dimension_caps(
        "D7", d7_raw, d7_ev, calibrated, missing_submetric=d7_missing and ev_s is None, rater=ev_r, rules=rules
    )
    dim_results["D7"] = {
        "raw_score": d7_raw,
        "effective_score": d7_eff,
        "evidence_level": d7_ev,
        "cap_reasons": d7_caps,
        "deduction_note": ev_note or ("；".join(d7_notes) or "未测"),
        "sample_insufficient": d7_insuff,
        "not_applicable": "D7" in not_applicable,
    }

    # --- D8: Build Variety ---
    d8_auto: Optional[float] = None
    d8_notes: List[str] = []
    b_ent = _as_float(summary.get("build_normalized_entropy"))
    if b_ent is not None:
        d8_auto = _score_band_higher_better(b_ent, {"5": 0.85, "4": 0.70, "3": 0.50, "2": 0.30})
        d8_notes.append(f"构筑归一化熵={b_ent:.2f}（{d8_auto:.0f}分档）")
    ev_s, ev_r, ev_note, _ = _override_from_ev_dims("D8")
    d8_raw = ev_s if ev_s is not None else d8_auto
    d8_ev = _get_ev_level("D8", "E3" if d8_auto is not None else "E0")
    d8_eff, d8_caps, d8_insuff = _apply_dimension_caps(
        "D8", d8_raw, d8_ev, calibrated, rater=ev_r, rules=rules
    )
    dim_results["D8"] = {
        "raw_score": d8_raw,
        "effective_score": d8_eff,
        "evidence_level": d8_ev,
        "cap_reasons": d8_caps,
        "deduction_note": ev_note or ("；".join(d8_notes) or "未测"),
        "sample_insufficient": d8_insuff,
        "not_applicable": "D8" in not_applicable,
    }

    # --- D9: Pacing & Duration ---
    d9_missing = False
    d9_auto: Optional[float] = None
    d9_notes: List[str] = []
    loss_p25 = _as_float(summary.get("loss_duration_p25_s"))
    win_p50 = _as_float(summary.get("win_duration_p50_s"))
    if win_p50 is None:
        v_ts, _, _, _ = _extract_evidence_metric(ev_metrics, ("target_session_s",))
        win_p50 = _as_float(v_ts)
    if loss_p25 is not None:
        d9_missing = win_p50 is None
        if win_p50 is not None and 15.0 <= win_p50 <= 75.0:
            ratio = loss_p25 / win_p50
            d9_auto = _score_band_higher_better(ratio, {"5": 0.75, "4": 0.60, "3": 0.40, "2": 0.25})
            d9_notes.append(
                f"短局比例分档：败局时长 P25={loss_p25:.1f}s / 胜局 P50={win_p50:.1f}s（占比 {ratio:.0%}，{d9_auto:.0f}分档）"
            )
        else:
            d9_auto = _score_band_higher_better(loss_p25, {"5": 90, "4": 60, "3": 35, "2": 15})
            d9_notes.append(f"败局时长 P25={loss_p25:.1f}s（{d9_auto:.0f}分档）")
    d9_tempo_cap: Optional[float] = None
    if bal_audit is not None:
        b5_entry = bal_dims.get("B5") if isinstance(bal_dims.get("B5"), Mapping) else {}
        b5_m = b5_entry.get("metrics") if isinstance(b5_entry.get("metrics"), Mapping) else {}
        b5_sc = _as_float(b5_entry.get("score"))
        has_tempo_fields = (
            _as_float(b5_m.get("tempo_contrast_ratio")) is not None
            or _as_float(b5_m.get("inter_wave_relief_p50_s")) is not None
        )
        if has_tempo_fields and b5_sc is not None:
            if d9_auto is not None:
                d9_auto = round_to_half((d9_auto + b5_sc) / 2.0)
            else:
                d9_auto = b5_sc
                d9_missing = True
            if "monotonic_exhaustion" in bal_path_codes:
                d9_tempo_cap = 3.5
                if d9_auto > d9_tempo_cap:
                    d9_auto = d9_tempo_cap
                d9_notes.append(f"快慢节奏健康度（B5={b5_sc:.1f}分：全程平推无喘息，扣分并封顶 3.5）")
            else:
                d9_notes.append(f"快慢节奏健康度（B5={b5_sc:.1f}分：{b5_entry.get('note') or ''}）")
    ev_s, ev_r, ev_note, _ = _override_from_ev_dims("D9")
    d9_raw = ev_s if ev_s is not None else d9_auto
    d9_ev = _get_ev_level("D9", "E3" if d9_auto is not None else "E0")
    d9_eff, d9_caps, d9_insuff = _apply_dimension_caps(
        "D9", d9_raw, d9_ev, calibrated, missing_submetric=d9_missing and ev_s is None, rater=ev_r, rules=rules
    )
    if ev_s is None and d9_tempo_cap is not None:
        d9_caps.append(f"全程平推无喘息（monotonic_exhaustion），D9 封顶 {d9_tempo_cap:.1f}")
    dim_results["D9"] = {
        "raw_score": d9_raw,
        "effective_score": d9_eff,
        "evidence_level": d9_ev,
        "cap_reasons": d9_caps,
        "deduction_note": ev_note or ("；".join(d9_notes) or "未测"),
        "sample_insufficient": d9_insuff,
        "not_applicable": "D9" in not_applicable,
    }

    # --- D10: Long-term Motivation (Subjective) ---
    ev_s, ev_r, ev_note, _ = _override_from_ev_dims("D10")
    d10_ev = _get_ev_level("D10", "E2" if ev_s is not None else "E0")
    d10_eff, d10_caps, d10_insuff = _apply_dimension_caps(
        "D10", ev_s, d10_ev, bool(dim_unlocks.get("D10", False)), rater=ev_r, rules=rules
    )
    dim_results["D10"] = {
        "raw_score": ev_s,
        "effective_score": d10_eff,
        "evidence_level": d10_ev,
        "cap_reasons": d10_caps,
        "deduction_note": ev_note or ("未测" if ev_s is None else ""),
        "sample_insufficient": d10_insuff,
        "not_applicable": "D10" in not_applicable,
    }

    # --- D11A: Art Quality (6 subanchors) ---
    d11a_in_subs = None
    if isinstance(ev_dims.get("D11A"), Mapping) and isinstance(ev_dims["D11A"].get("subanchors"), Mapping):
        d11a_in_subs = ev_dims["D11A"]["subanchors"]
    elif isinstance(ev.get("d11a_subanchors"), Mapping):
        d11a_in_subs = ev["d11a_subanchors"]

    d11a_cal_ok = bool(dim_unlocks.get("D11A", False))
    d11a_synth = synthesize_d11a(
        subanchors_input=d11a_in_subs,
        art_metrics=ev_metrics,
        calibrated=d11a_cal_ok,
        calibration_info=cal_info,
        require_evidence_refs=True,
    )
    ev_s, ev_r, ev_note, _ = _override_from_ev_dims("D11A")
    # Rule pack 02 L151: when all 6 subanchors A1-A6 are missing, D11A MUST be None (untested);
    # NEVER fall back to a bare D11A total score!
    d11a_base_raw = d11a_synth["raw_score"]
    d11a_base_eff = d11a_synth["effective_score"]
    if d11a_base_eff is None:
        d11a_ev = "E0"
        d11a_eff = None
        extra_caps = ["D11A 六子锚点 A1–A6 全部未测，严禁回退总分，按未测（None）处理"]
        extra_insuff = False
    else:
        d11a_ev = _get_ev_level("D11A", "E2")
        d11a_eff, extra_caps, extra_insuff = _apply_dimension_caps(
            "D11A",
            d11a_base_eff,
            d11a_ev,
            d11a_cal_ok,
            missing_submetric=bool(d11a_synth["missing_subanchors"]),
            rater=ev_r,
            rules=rules,
        )
    merged_d11a_caps = list(dict.fromkeys(d11a_synth["cap_reasons"] + extra_caps))
    dim_results["D11A"] = {
        "raw_score": d11a_base_raw,
        "effective_score": d11a_eff,
        "evidence_level": d11a_ev,
        "cap_reasons": merged_d11a_caps,
        "deduction_note": (
            "；".join(merged_d11a_caps)
            if d11a_base_eff is None
            else (ev_note or ("；".join(merged_d11a_caps) if merged_d11a_caps else ""))
        ),
        "sample_insufficient": d11a_synth["sample_insufficient"] or extra_insuff,
        "not_applicable": False,
        "subanchors": d11a_synth["subanchors"],
    }
    v_d11a = v_dim_ev.get("D11A") if isinstance(v_dim_ev.get("D11A"), Mapping) else None
    if v_d11a is not None and isinstance(v_d11a.get("A4"), Mapping):
        a4_sub = dim_results["D11A"]["subanchors"].get("A4")
        if isinstance(a4_sub, dict):
            a4_sub["video_evidence"] = dict(v_d11a["A4"])
            if v_d11a["A4"].get("genre_exemption") and not a4_sub.get("deduction_note"):
                a4_sub["deduction_note"] = str(v_d11a["A4"].get("deduction_note") or "")

    # --- D11B: Audio & Theme Text (Subjective) ---
    d11b_anc = anc_dims.get("D11B", {}) if isinstance(anc_dims, Mapping) else {}
    d11b_auto: Optional[float] = None
    d11b_notes: List[str] = []
    ttc_val, _, _, _ = _extract_evidence_metric(ev_metrics, ("theme_text_consistency",))
    ttc = _as_float(ttc_val)
    if ttc is not None:
        d11b_auto = _score_band_higher_better(
            ttc, d11b_anc.get("theme_text_consistency", {"5": 1.0, "4": 0.9, "3": 0.8, "2": 0.6})
        )
        d11b_notes.append(f"题材文案一致率={ttc:.2f}（{d11b_auto:.0f}分档）")
    if summary.get("audio_verified") is False:
        d11b_notes.append("无声轨，声音子项记未测")
    ev_s, ev_r, ev_note, _ = _override_from_ev_dims("D11B")
    d11b_raw = ev_s if ev_s is not None else d11b_auto
    d11b_ev = _get_ev_level("D11B", "E2" if d11b_raw is not None else "E0")
    d11b_eff, d11b_caps, d11b_insuff = _apply_dimension_caps(
        "D11B", d11b_raw, d11b_ev, bool(dim_unlocks.get("D11B", False)), rater=ev_r, rules=rules
    )
    dim_results["D11B"] = {
        "raw_score": d11b_raw,
        "effective_score": d11b_eff,
        "evidence_level": d11b_ev,
        "cap_reasons": d11b_caps,
        "deduction_note": ev_note or ("；".join(d11b_notes) or "未测"),
        "sample_insufficient": d11b_insuff,
        "not_applicable": "D11B" in not_applicable,
    }

    # --- D12: Stability & Tech ---
    d12_subs: List[float] = []
    d12_notes: List[str] = []
    d12_missing = False
    ft_max = _as_float(summary.get("frame_time_p95_max_ms"))
    if ft_max is not None:
        s_ft = _score_band_lower_better(ft_max, {"5": 16.7, "4": 20.0, "3": 28.0, "2": 40.0})
        d12_subs.append(s_ft)
        d12_notes.append(f"P95 帧时间最大={ft_max:.1f}ms（{s_ft:.0f}分档）")
    else:
        d12_missing = True

    if platform is not None and isinstance(platform, Mapping):
        plat_rate = _as_float(platform.get("pass_rate"))
        if plat_rate is None and isinstance(platform.get("passed"), bool):
            plat_rate = 1.0 if platform["passed"] else 0.0
        if plat_rate is not None:
            s_plat = _score_band_higher_better(plat_rate, {"5": 1.0, "4": 0.9, "3": 0.75, "2": 0.5})
            d12_subs.append(s_plat)
            d12_notes.append(f"平台硬检查通过率={plat_rate:.0%}（{s_plat:.0f}分档）")
        else:
            d12_missing = True
    else:
        d12_missing = True
        d12_notes.append("未提供平台硬检查结果，缺子指标封顶 4.0")

    if errors_under_normal_load == 0 and (summary.get("total_runs", 0) > 0 or "normal_load_errors" in ev_metrics):
        d12_subs.append(5.0)
        d12_notes.append("正常负载 0 报错")
    elif errors_under_normal_load > 0:
        d12_subs.append(1.5)
        d12_notes.append(f"正常负载 {errors_under_normal_load} 报错")

    ev_s, ev_r, ev_note, _ = _override_from_ev_dims("D12")
    d12_raw = ev_s if ev_s is not None else (round_to_half(sum(d12_subs) / len(d12_subs)) if d12_subs else None)
    d12_ev = _get_ev_level("D12", "E3" if d12_subs else "E0")
    d12_eff, d12_caps, d12_insuff = _apply_dimension_caps(
        "D12",
        d12_raw,
        d12_ev,
        calibrated,
        missing_submetric=d12_missing and ev_s is None,
        errors_under_normal_load=errors_under_normal_load,
        rater=ev_r,
        rules=rules,
    )
    dim_results["D12"] = {
        "raw_score": d12_raw,
        "effective_score": d12_eff,
        "evidence_level": d12_ev,
        "cap_reasons": d12_caps,
        "deduction_note": ev_note or ("；".join(d12_notes) or "未测"),
        "sample_insufficient": d12_insuff,
        "not_applicable": False,
    }

    v_d4 = v_dim_ev.get("D4") if isinstance(v_dim_ev.get("D4"), Mapping) else None
    if v_d4 is not None:
        dim_results["D4"]["video_evidence"] = dict(v_d4)
    v_d11b = v_dim_ev.get("D11B") if isinstance(v_dim_ev.get("D11B"), Mapping) else None
    if v_d11b is not None:
        dim_results["D11B"]["video_evidence"] = dict(v_d11b)
    v_d12 = v_dim_ev.get("D12") if isinstance(v_dim_ev.get("D12"), Mapping) else None
    if v_d12 is not None:
        dim_results["D12"]["video_evidence"] = dict(v_d12)
        if v_d12.get("blocking_defect"):
            v_msg = f"视频实测严重冻帧({v_d12.get('freeze_run_max_ms')}ms)或黑屏({v_d12.get('black_frame_count')}帧)"
            if v_msg not in dim_results["D12"]["cap_reasons"]:
                dim_results["D12"]["cap_reasons"].append(v_msg)
            if dim_results["D12"]["effective_score"] is not None:
                dim_results["D12"]["effective_score"] = min(float(dim_results["D12"]["effective_score"]), 2.0)
            dim_results["D12"]["deduction_note"] = (
                (dim_results["D12"]["deduction_note"] + "；" + v_msg).strip("；")
            )

    eff_map = {d: dim_results[d]["effective_score"] for d in ALL_DIMS}
    core_dims = get_core_dims(rules, genre=genre, config=cfg)
    weighted = compute_weighted_scores(
        eff_map,
        not_applicable=not_applicable,
        scoring_version=scoring_version,
        weights=gate_cfg.get("weights") if isinstance(gate_cfg.get("weights"), Mapping) else None,
        core_dims=core_dims,
    )

    out_doc: Dict[str, Any] = {
        "scoring_version": scoring_version,
        "genre": genre,
        "calibrated": calibrated,
        "calibration": cal_info,
        "bot_only_ceiling": BOT_ONLY_CEILING,
        "errors_under_normal_load": errors_under_normal_load,
        "dimensions": dim_results,
        "d11a": d11a_synth,
        "weighted": weighted,
        "group_scores": weighted["groups"],
        "legacy_equal_avg": weighted["legacy_equal_avg"],
    }
    if bal_audit is not None:
        out_doc["balance_audit"] = bal_audit
    if isinstance(video_eval, Mapping):
        out_doc["video_eval"] = {
            "schema_version": video_eval.get("schema_version", "1.1"),
            "source_video": video_eval.get("source_video", ""),
            "genre": video_eval.get("genre", genre),
            "calibrated": bool(video_eval.get("calibrated", False)),
            "passed": bool(video_eval.get("passed", True)),
            "dynamic_scorecard": video_eval.get("dynamic_scorecard"),
            "hit_feel_scorecard": video_eval.get("hit_feel_scorecard"),
            "evidence_patch": v_patch,
            "findings_drafts": list(video_eval.get("findings_drafts") or []),
            "blocking_redlines": list(video_eval.get("blocking_redlines") or []),
            "bridge_hints": list(video_eval.get("bridge_hints") or []),
        }
    return out_doc


def evaluate_payload(
    payload: Mapping[str, Any],
    rules: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Pure evaluation entrypoint aligned 100% with frontend PlaytestCore.evaluate (Contract C2).

    Accepts a compact or rich payload dict and the single-source rules dict, returning:
    - `dims`: per-dimension raw/effective scores, caps, deduction notes
    - `d11a`: D11A 6-subanchor synthesis detail
    - `weighted`: `{total, total_display, measured_avg, groups, effective_weights, incomplete, ...}`
    - `legacy_equal_avg`: reference 12-dim equal average
    - `bot_only_ceiling`: 4.51
    - `gates`: gate results across all 7 platform profiles
    - `gate`: target platform gate result (when `platform` is specified, else `internal`)
    """
    from .gate import evaluate_gate  # Lazy import to avoid circular module dependency

    rules_dict = dict(rules) if rules is not None else load_rules_json()
    scoring_version = str(
        payload.get("scoring_version") or rules_dict.get("scoring_version") or SCORING_VERSION_RULES
    )

    # Resolve calibration status strictly from validated records (NEVER bare boolean calibrated=True)
    raw_cal = payload.get("calibration")
    payload_round = str(payload.get("round") or "").strip() or None
    if payload.get("calibrated") is False:
        cal_info = evaluate_human_calibration(False)
    else:
        cal_info = evaluate_human_calibration(
            raw_cal if raw_cal is not None else payload.get("calibrated"),
            target_round=payload_round,
        )
    calibrated = bool(cal_info["valid"])
    dim_unlocks = (
        cal_info.get("subjective_dim_unlocks")
        if isinstance(cal_info.get("subjective_dim_unlocks"), Mapping)
        else {}
    )

    # Determine core dims & not_applicable
    raw_genre = payload.get("genre")
    genre = normalize_genre(str(raw_genre)) if raw_genre else None
    core_dims = get_core_dims(rules_dict, genre=genre) if genre else ("D1", "D2", "D11A", "D12")
    raw_na = payload.get("not_applicable") or []
    na_list = [str(d) for d in raw_na] if isinstance(raw_na, Sequence) and not isinstance(raw_na, str) else []

    dims_in = payload.get("dims") or payload.get("dimensions") or {}
    if isinstance(dims_in, Mapping):
        for d_name, d_entry in dims_in.items():
            if isinstance(d_entry, Mapping) and d_entry.get("not_applicable") is True:
                if str(d_name) not in na_list:
                    na_list.append(str(d_name))

    if genre and isinstance(rules_dict.get("genres"), Mapping):
        g_spec_p = rules_dict["genres"].get(genre)
        if isinstance(g_spec_p, Mapping) and isinstance(g_spec_p.get("default_not_applicable_dims"), Sequence):
            for d_na in g_spec_p["default_not_applicable_dims"]:
                d_str = str(d_na)
                if d_str in na_list:
                    continue
                entry_p = dims_in.get(d_str) if isinstance(dims_in, Mapping) else None
                has_score_p = False
                if isinstance(entry_p, Mapping):
                    ev_p = str(entry_p.get("evidence_level") or entry_p.get("evidence") or "").upper()
                    has_score_p = (_as_float(entry_p.get("score")) is not None) and (ev_p != "E0")
                elif entry_p is not None:
                    has_score_p = _as_float(entry_p) is not None
                if not has_score_p:
                    na_list.append(d_str)

    ev_obj = payload.get("evidence") if isinstance(payload.get("evidence"), Mapping) else None
    metrics_obj = payload.get("metrics") if isinstance(payload.get("metrics"), Mapping) else None
    art_metrics = (
        payload.get("art_metrics")
        if isinstance(payload.get("art_metrics"), Mapping)
        else (ev_obj.get("metrics") if isinstance(ev_obj, Mapping) and isinstance(ev_obj.get("metrics"), Mapping) else None)
    )
    errors_under_normal_load = _infer_errors_under_normal_load(metrics_obj, ev_obj, payload)

    # Check if D11A subanchors are provided
    d11a_entry = dims_in.get("D11A") if isinstance(dims_in, Mapping) else None
    d11a_subs_in = None
    if isinstance(d11a_entry, Mapping) and isinstance(d11a_entry.get("subanchors"), Mapping):
        d11a_subs_in = d11a_entry["subanchors"]
    elif isinstance(payload.get("d11a_subanchors"), Mapping):
        d11a_subs_in = payload["d11a_subanchors"]
    elif isinstance(payload.get("subanchors"), Mapping):
        d11a_subs_in = payload["subanchors"]

    d11a_cal_ok = bool(dim_unlocks.get("D11A", False))
    d11a_synth: Optional[Dict[str, Any]] = None
    if d11a_subs_in is not None or art_metrics is not None:
        d11a_synth = synthesize_d11a(
            subanchors_input=d11a_subs_in,
            art_metrics=art_metrics,
            calibrated=d11a_cal_ok,
            calibration_info=cal_info,
            require_evidence_refs=bool(payload.get("require_evidence_refs", False)),
            sub_weights=rules_dict.get("d11a_sub_weights", D11A_SUB_WEIGHTS),
        )

    dim_results: Dict[str, Dict[str, Any]] = {}
    eff_scores: Dict[str, Optional[float]] = {}
    base_weights = rules_dict.get("scheme_a_weights", WEIGHTS_SCHEME_A)

    target_dims = LEGACY_12_DIMS if scoring_version == SCORING_VERSION_EQUAL else ALL_DIMS

    for dim in target_dims:
        entry = dims_in.get(dim) if isinstance(dims_in, Mapping) else None
        if isinstance(entry, Mapping):
            raw_s = _as_float(entry.get("score"))
            ev_lvl = entry.get("evidence_level") or entry.get("evidence")
            miss_sub = bool(entry.get("missing_submetric", False))
            rater = entry.get("rater")
            note = _pick_first_text(entry, ("deduction_note", "reason", "note"))
        elif entry is not None:
            raw_s = _as_float(entry)
            ev_lvl = "E3" if raw_s is not None else "E0"
            miss_sub = False
            rater = None
            note = ""
        else:
            raw_s = None
            ev_lvl = "E0"
            miss_sub = False
            rater = None
            note = ""

        # If D11A was synthesized from subanchors and no explicit override or subanchors present
        dim_cal_ok = bool(dim_unlocks.get(dim, False)) if dim in SUBJECTIVE_DIMS else calibrated
        if dim == "D11A" and d11a_synth is not None and d11a_synth["effective_score"] is not None:
            raw_s = d11a_synth["raw_score"]
            eff_s, caps, insuff = _apply_dimension_caps(
                "D11A",
                d11a_synth["effective_score"],
                ev_lvl,
                dim_cal_ok,
                missing_submetric=miss_sub or bool(d11a_synth["missing_subanchors"]),
                errors_under_normal_load=errors_under_normal_load,
                rater=rater,
                rules=rules_dict,
            )
            all_caps = list(dict.fromkeys(d11a_synth["cap_reasons"] + caps))
            insuff = insuff or d11a_synth["sample_insufficient"]
            dim_entry_out: Dict[str, Any] = {
                "raw_score": raw_s,
                "effective_score": eff_s,
                "evidence_level": str(ev_lvl).upper() if ev_lvl else None,
                "weight": base_weights.get(dim, 0),
                "cap_reasons": all_caps,
                "deduction_note": note or ("；".join(all_caps) if all_caps else ""),
                "sample_insufficient": insuff,
                "not_applicable": False,
                "subanchors": d11a_synth["subanchors"],
            }
        else:
            eff_s, caps, insuff = _apply_dimension_caps(
                dim,
                raw_s,
                ev_lvl,
                dim_cal_ok,
                missing_submetric=miss_sub,
                errors_under_normal_load=errors_under_normal_load,
                rater=rater,
                rules=rules_dict,
            )
            dim_entry_out = {
                "raw_score": raw_s,
                "effective_score": eff_s,
                "evidence_level": str(ev_lvl).upper() if ev_lvl else None,
                "weight": base_weights.get(dim, 0),
                "cap_reasons": caps,
                "deduction_note": note or ("；".join(caps) if caps else ""),
                "sample_insufficient": insuff,
                "not_applicable": dim in na_list and dim not in core_dims,
            }
            if dim == "D11A" and d11a_synth is not None:
                dim_entry_out["subanchors"] = d11a_synth["subanchors"]

        dim_results[dim] = dim_entry_out
        eff_scores[dim] = dim_entry_out["effective_score"]

    weighted = compute_weighted_scores(
        eff_scores,
        not_applicable=na_list,
        scoring_version=scoring_version,
        weights=base_weights,
        core_dims=core_dims,
        legacy_d11=_as_float(payload.get("legacy_d11")),
    )

    for dim, d_out in dim_results.items():
        d_out["effective_weight"] = weighted["effective_weights"].get(dim, 0.0)

    # Assemble merged-compatible view for gate evaluation
    merged_view: Dict[str, Any] = {
        "scoring_version": scoring_version,
        "calibrated": calibrated,
        "calibration": cal_info,
        "dimensions": dim_results,
        "d11a": d11a_synth,
        "weighted": weighted,
        "group_scores": weighted["groups"],
        "legacy_equal_avg": weighted["legacy_equal_avg"],
        "errors_under_normal_load": errors_under_normal_load,
        "not_applicable": weighted["not_applicable"],
        "disputed": bool(payload.get("disputed", False)),
    }

    # Combine evidence sources for gate evaluation
    combined_evidence: Optional[Dict[str, Any]] = None
    has_explicit_evidence = any(
        k in payload
        for k in ("evidence", "veto", "vetoes", "steam_evidence", "wechat_evidence", "wechat")
    ) or bool(payload.get("strict_evidence", False))

    if has_explicit_evidence:
        combined_evidence = dict(ev_obj) if isinstance(ev_obj, Mapping) else {}
        if isinstance(payload.get("vetoes"), Mapping):
            merged_v = dict(payload["vetoes"])
            if isinstance(payload.get("veto"), Mapping):
                merged_v.update(payload["veto"])
            combined_evidence["veto"] = merged_v
        elif isinstance(payload.get("veto"), Mapping):
            combined_evidence["veto"] = dict(payload["veto"])
        if isinstance(payload.get("wechat_evidence"), Mapping):
            combined_evidence["wechat"] = dict(payload["wechat_evidence"])
        elif isinstance(payload.get("wechat"), Mapping):
            combined_evidence["wechat"] = dict(payload["wechat"])
        if isinstance(payload.get("steam_evidence"), Mapping):
            combined_evidence["steam"] = dict(payload["steam_evidence"])

    # If lookalike veto triggered in D11A, propagate into evidence veto
    if d11a_synth and d11a_synth.get("lookalike_veto"):
        if combined_evidence is None:
            combined_evidence = {}
        combined_evidence.setdefault("veto", {})
        combined_evidence["veto"]["lookalike_majority"] = True

    findings_obj = payload.get("findings")
    if d11a_synth and d11a_synth.get("p0_drafts"):
        existing = (
            list(findings_obj["items"])
            if isinstance(findings_obj, Mapping) and isinstance(findings_obj.get("items"), list)
            else (list(findings_obj) if isinstance(findings_obj, list) else [])
        )
        findings_obj = {"items": existing + list(d11a_synth["p0_drafts"])}

    steam_ev = payload.get("steam_evidence")
    if steam_ev is None and isinstance(combined_evidence, Mapping):
        steam_ev = combined_evidence.get("steam")

    strict_evidence = bool(payload.get("strict_evidence", has_explicit_evidence))

    target_platform = str(payload.get("platform") or "internal")
    gates_out: Dict[str, Dict[str, Any]] = {}
    platforms_spec = rules_dict.get("platforms", {})
    for plat_name in platforms_spec.keys():
        plat_cfg: Dict[str, Any] = {
            "scoring_version": scoring_version,
            "genre": genre,
            "gate": {
                "platform_profile": plat_name,
                "not_applicable": na_list,
            },
        }
        if plat_name.startswith("steam"):
            canonical_stage = platforms_spec[plat_name].get("platform_extras", {}).get("stage")
            if payload.get("stage") is not None and (plat_name == target_platform or payload.get("platform") is None):
                stage = payload.get("stage")
            else:
                stage = canonical_stage
            plat_cfg["profile"] = {"platform": "steam", "stage": stage, "weights_scheme": "A"}
        gates_out[plat_name] = evaluate_gate(
            metrics=metrics_obj or {"summary": {"errors_under_normal_load": errors_under_normal_load}},
            merged=merged_view,
            config=plat_cfg,
            evidence=combined_evidence,
            findings=findings_obj,
            calibration=cal_info,
            steam_evidence=steam_ev,
            rules=rules_dict,
            strict_evidence=strict_evidence,
        )

    active_gate = gates_out.get(target_platform)

    return {
        "scoring_version": scoring_version,
        "calibrated": calibrated,
        "calibration": cal_info,
        "bot_only_ceiling": BOT_ONLY_CEILING,
        "dims": dim_results,
        "d11a": d11a_synth,
        "weighted": weighted,
        "group_scores": weighted["groups"],
        "legacy_equal_avg": weighted["legacy_equal_avg"],
        "gates": gates_out,
        "gate": active_gate,
    }
