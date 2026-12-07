"""What-If simulator, improvement priority sorter, and shortest path-to-gate solver.

Strictly reuses `scorer.py` and `gate.py` for every recalculation (single source of truth).
Pure Python 3.9+ standard library (zero third-party dependencies).
"""

from __future__ import annotations

import copy
import itertools
import json
import re
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .gate import evaluate_gate
from .schema import (
    ALL_DIMS,
    D11A_SUBANCHORS,
    SCORING_VERSION_SCHEME_A,
    get_core_dims,
    load_rules_json,
    round_half_up,
)
from .scorer import evaluate_payload, score_evaluation

CONFIDENCE_FACTORS: Dict[str, float] = {
    "高": 1.0,
    "中": 0.6,
    "低": 0.3,
    "high": 1.0,
    "medium": 0.6,
    "low": 0.3,
}

EFFORT_FACTORS: Dict[str, float] = {
    "S": 1.0,
    "M": 3.0,
    "L": 8.0,
}

_DELTA_RE = re.compile(r"([+-]?\d+(?:\.\d+)?)")

_D11A_SUBANCHOR_HINT = (
    "提示：美术提分请在 expected_gain.dimensions 或 whatif.set 中直接填写子锚点 A1–A6（如 A3/A4/A5），"
    "而非只填母维度 D11A"
)


def _as_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def parse_set_expr(expr: str) -> Tuple[str, Any]:
    """Parse a CLI `--set key=value` expression into typed `(key, value)`."""
    if "=" not in expr:
        raise ValueError(f"--set expression must be in key=value form: {expr!r}")
    key, raw_val = expr.split("=", 1)
    key = key.strip()
    raw_val = raw_val.strip()
    if not key:
        raise ValueError(f"--set key cannot be empty: {expr!r}")
    low = raw_val.lower()
    if low == "true":
        return key, True
    if low == "false":
        return key, False
    if low in ("null", "none"):
        return key, None
    try:
        return key, json.loads(raw_val)
    except json.JSONDecodeError:
        return key, raw_val


def _parse_expected_delta(val: Any) -> Optional[float]:
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        return float(val)
    if isinstance(val, str):
        m = _DELTA_RE.search(val.strip())
        if m:
            return float(m.group(1))
    return None


def _extract_improvements_list(
    improvements: Any,
) -> Tuple[List[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """Extract improvement items and optional declared `path_to_gate` block."""
    declared_path: Optional[Dict[str, Any]] = None
    raw_items: List[Any] = []

    if isinstance(improvements, Mapping):
        if isinstance(improvements.get("path_to_gate"), Mapping):
            declared_path = dict(improvements["path_to_gate"])
        if isinstance(improvements.get("items"), list):
            raw_items = list(improvements["items"])
    elif isinstance(improvements, Sequence) and not isinstance(improvements, (str, bytes)):
        raw_items = list(improvements)

    items: List[Dict[str, Any]] = []
    for entry in raw_items:
        if not isinstance(entry, Mapping):
            continue
        if "path_to_gate" in entry and "id" not in entry:
            if isinstance(entry["path_to_gate"], Mapping):
                declared_path = dict(entry["path_to_gate"])
            continue
        items.append(copy.deepcopy(dict(entry)))
    return items, declared_path


def _build_payload_from_primary(
    primary: Mapping[str, Any],
    metrics: Optional[Mapping[str, Any]],
    config: Optional[Mapping[str, Any]],
    evidence: Optional[Mapping[str, Any]],
    findings: Optional[Any],
    calibration: Optional[Any],
) -> Dict[str, Any]:
    """Convert a primary evaluation dict into an `evaluate_payload`-compatible base dict."""
    cfg = config if isinstance(config, Mapping) else {}
    gate_cfg = cfg.get("gate") if isinstance(cfg.get("gate"), Mapping) else {}
    profile_cfg = cfg.get("profile") if isinstance(cfg.get("profile"), Mapping) else {}
    p_dims = primary.get("dimensions") or primary.get("dims") or {}

    dims_payload: Dict[str, Dict[str, Any]] = {}
    for dim in ALL_DIMS:
        entry = p_dims.get(dim) if isinstance(p_dims, Mapping) else None
        if isinstance(entry, Mapping):
            # Prefer raw_score when available so caps are cleanly re-evaluated by scorer.py
            raw_s = _as_float(entry.get("raw_score"))
            if raw_s is None:
                raw_s = _as_float(entry.get("effective_score"))
            if raw_s is None:
                raw_s = _as_float(entry.get("score"))
            ev_lvl = entry.get("evidence_level") or entry.get("evidence") or (
                "E3" if raw_s is not None else "E0"
            )
            d_obj: Dict[str, Any] = {
                "score": raw_s,
                "evidence": ev_lvl,
                "not_applicable": bool(entry.get("not_applicable", False)),
            }
            if isinstance(entry.get("subanchors"), Mapping):
                subs_out: Dict[str, Any] = {}
                for sub in D11A_SUBANCHORS:
                    se = entry["subanchors"].get(sub)
                    if isinstance(se, Mapping):
                        s_raw = _as_float(se.get("raw_score"))
                        if s_raw is None:
                            s_raw = _as_float(se.get("effective_score"))
                        if s_raw is None:
                            s_raw = _as_float(se.get("score"))
                        subs_out[sub] = {
                            "score": s_raw,
                            "evidence": se.get("evidence_level") or se.get("evidence"),
                        }
                    else:
                        subs_out[sub] = {"score": _as_float(se)}
                d_obj["subanchors"] = subs_out
            # Preserve missing-submetric flag only when subanchors are absent;
            # when subanchors exist, scorer.py recomputes missing-subanchor caps live.
            cap_list = entry.get("cap_reasons") or []
            if "subanchors" not in d_obj and any(
                "缺少子指标" in str(c) or "缺少子锚点" in str(c) for c in cap_list
            ):
                d_obj["missing_submetric"] = True
            dims_payload[dim] = d_obj
        elif entry is not None:
            fv = _as_float(entry)
            dims_payload[dim] = {"score": fv, "evidence": "E3" if fv is not None else "E0"}

    platform = str(gate_cfg.get("platform_profile") or "internal")
    if platform == "internal" and profile_cfg.get("platform") == "steam":
        platform = "steam_release" if profile_cfg.get("stage") == "S2" else "steam_demo"

    na_list: List[str] = list(primary.get("not_applicable") or [])
    if isinstance(gate_cfg.get("not_applicable"), Sequence) and not isinstance(
        gate_cfg.get("not_applicable"), str
    ):
        for d in gate_cfg["not_applicable"]:
            if str(d) not in na_list:
                na_list.append(str(d))

    cal_val = calibration if calibration is not None else primary.get("calibration")

    err_candidates: List[int] = []
    if isinstance(metrics, Mapping):
        msum = metrics.get("summary") if isinstance(metrics.get("summary"), Mapping) else metrics
        for ek in ("errors_under_normal_load", "normal_load_errors"):
            e_v = msum.get(ek)
            if isinstance(e_v, (int, float)) and not isinstance(e_v, bool):
                err_candidates.append(max(0, int(e_v)))
    if isinstance(primary.get("errors_under_normal_load"), (int, float)) and not isinstance(
        primary.get("errors_under_normal_load"), bool
    ):
        err_candidates.append(max(0, int(primary["errors_under_normal_load"])))
    err_count: Optional[int] = max(err_candidates) if err_candidates else None

    eval_round = next(
        (
            str(r).strip()
            for r in (
                primary.get("round"),
                metrics.get("round") if isinstance(metrics, Mapping) else None,
                (metrics.get("summary") or {}).get("round")
                if isinstance(metrics, Mapping) and isinstance(metrics.get("summary"), Mapping)
                else None,
                evidence.get("round") if isinstance(evidence, Mapping) else None,
                cfg.get("round"),
            )
            if isinstance(r, str) and r.strip()
        ),
        None,
    )

    payload: Dict[str, Any] = {
        "scoring_version": primary.get("scoring_version")
        or cfg.get("scoring_version")
        or SCORING_VERSION_SCHEME_A,
        "genre": primary.get("genre") or cfg.get("genre"),
        "platform": platform,
        "stage": profile_cfg.get("stage"),
        "dims": dims_payload,
        "not_applicable": na_list,
        "strict_evidence": True,
    }
    if eval_round:
        payload["round"] = eval_round
    if err_count is not None:
        payload["errors_under_normal_load"] = err_count
    if cal_val is not None:
        payload["calibration"] = cal_val
    else:
        payload["calibrated"] = False

    if evidence is not None:
        payload["evidence"] = copy.deepcopy(dict(evidence))
    if findings is not None:
        payload["findings"] = copy.deepcopy(findings)
    if metrics is not None:
        payload["metrics"] = copy.deepcopy(dict(metrics))
    return payload


def _apply_overrides(
    metrics: Optional[Mapping[str, Any]],
    primary: Mapping[str, Any],
    evidence: Optional[Mapping[str, Any]],
    platform_data: Optional[Mapping[str, Any]],
    set_map: Optional[Mapping[str, Any]] = None,
    evidence_set: Optional[Mapping[str, Any]] = None,
    expected_dim_deltas: Optional[Mapping[str, Any]] = None,
) -> Tuple[
    Dict[str, Any],
    Dict[str, Any],
    Dict[str, Any],
    Optional[Dict[str, Any]],
    List[str],
]:
    """Return cloned `(metrics, primary, evidence, platform_data, touched_targets)` with overrides applied."""
    m_copy = copy.deepcopy(dict(metrics)) if isinstance(metrics, Mapping) else {"summary": {}}
    if "summary" not in m_copy or not isinstance(m_copy["summary"], dict):
        m_copy = {"summary": m_copy}
    p_copy = copy.deepcopy(dict(primary))
    ev_copy: Optional[Dict[str, Any]] = copy.deepcopy(dict(evidence)) if isinstance(evidence, Mapping) else None
    plat_copy = copy.deepcopy(dict(platform_data)) if isinstance(platform_data, Mapping) else None

    def _ensure_ev() -> Dict[str, Any]:
        nonlocal ev_copy
        if ev_copy is None:
            ev_copy = {}
        return ev_copy

    touched: List[str] = []

    # 1. Apply metric / dim / subanchor `--set` overrides
    if isinstance(set_map, Mapping):
        for key, val in set_map.items():
            k = str(key).strip()
            touched.append(k)
            if k in ALL_DIMS:
                p_dims = p_copy.setdefault("dimensions", {})
                entry = dict(p_dims.get(k) or {}) if isinstance(p_dims.get(k), Mapping) else {}
                new_fv = _as_float(val)
                entry["raw_score"] = new_fv
                entry["effective_score"] = new_fv
                if (
                    k == "D11A"
                    and new_fv is not None
                    and isinstance(entry.get("subanchors"), Mapping)
                    and not any(str(sk).strip() in D11A_SUBANCHORS for sk in set_map.keys())
                ):
                    new_subs: Dict[str, Any] = {}
                    for sub_k, sub_v in entry["subanchors"].items():
                        if isinstance(sub_v, Mapping):
                            sub_copy = dict(sub_v)
                            sub_copy["raw_score"] = new_fv
                            sub_copy["effective_score"] = new_fv
                            sub_copy["score"] = new_fv
                            new_subs[sub_k] = sub_copy
                        else:
                            new_subs[sub_k] = new_fv
                    entry["subanchors"] = new_subs
                p_dims[k] = entry
                if ev_copy is not None and isinstance(ev_copy.get("dimensions"), Mapping):
                    ev_copy["dimensions"][k] = {
                        **(ev_copy["dimensions"].get(k) or {}),
                        "score": new_fv,
                    }
            elif k in D11A_SUBANCHORS:
                p_dims = p_copy.setdefault("dimensions", {})
                d11a = dict(p_dims.get("D11A") or {})
                subs = dict(d11a.get("subanchors") or {})
                sub_entry = dict(subs.get(k) or {}) if isinstance(subs.get(k), Mapping) else {}
                new_fv = _as_float(val)
                sub_entry["raw_score"] = new_fv
                sub_entry["effective_score"] = new_fv
                sub_entry["score"] = new_fv
                if new_fv is not None and str(
                    sub_entry.get("evidence_level") or sub_entry.get("evidence") or ""
                ).upper() in ("", "E0"):
                    sub_entry["evidence_level"] = "E3"
                    sub_entry["evidence"] = "E3"
                subs[k] = sub_entry
                d11a["subanchors"] = subs
                p_dims["D11A"] = d11a
                ev_d = _ensure_ev().setdefault("dimensions", {})
                ev_d11a = ev_d.setdefault("D11A", {})
                ev_subs = ev_d11a.setdefault("subanchors", {})
                ev_subs[k] = {
                    "score": _as_float(val),
                    "reference": "whatif_override",
                    "reason": "whatif 试算设定值",
                }
            elif k in ("errors_under_normal_load", "normal_load_errors"):
                int_val = max(0, int(val)) if isinstance(val, (int, float)) else 0
                m_copy["summary"]["errors_under_normal_load"] = int_val
                m_copy["summary"]["normal_load_errors"] = int_val
                p_copy["errors_under_normal_load"] = int_val
                if ev_copy is not None and isinstance(ev_copy.get("metrics"), Mapping):
                    ev_copy["metrics"]["normal_load_errors"] = {
                        "value": int_val,
                        "reference": "whatif_override",
                        "reason": "whatif 试算设定值",
                    }
            else:
                m_copy["summary"][k] = val
                _ensure_ev().setdefault("metrics", {})[k] = {
                    "value": val,
                    "reference": "whatif_override",
                    "reason": "whatif 试算设定值",
                }

    # 2. Apply `evidence_set` overrides
    if isinstance(evidence_set, Mapping):
        for key, val in evidence_set.items():
            k = str(key).strip()
            touched.append(f"evidence.{k}")
            ev_tgt = _ensure_ev()
            if k in ("veto", "vetoes") and isinstance(val, Mapping):
                patch_v = copy.deepcopy(dict(val))
                ev_tgt.setdefault("veto", {}).update(patch_v)
                if isinstance(ev_tgt.get("vetoes"), Mapping):
                    ev_tgt["vetoes"] = {**dict(ev_tgt["vetoes"]), **copy.deepcopy(patch_v)}
            elif k == "evidence_levels" and isinstance(val, Mapping):
                ev_tgt.setdefault("evidence_levels", {}).update(
                    {str(dk): str(dv).upper() for dk, dv in val.items()}
                )
                p_dims = p_copy.setdefault("dimensions", {})
                for dk, dv in val.items():
                    if dk in p_dims and isinstance(p_dims[dk], Mapping):
                        p_dims[dk] = {**p_dims[dk], "evidence_level": str(dv).upper()}
            elif k in ("screenshot_review", "recording", "wechat", "steam"):
                ev_tgt[k] = copy.deepcopy(val)
            elif k in ALL_DIMS:
                if isinstance(val, Mapping):
                    ev_tgt.setdefault("dimensions", {})[k] = copy.deepcopy(dict(val))
                    sc = _as_float(val.get("score"))
                    p_dims = p_copy.setdefault("dimensions", {})
                    entry = dict(p_dims.get(k) or {}) if isinstance(p_dims.get(k), Mapping) else {}
                    if sc is not None:
                        entry["raw_score"] = sc
                        entry["effective_score"] = sc
                    if val.get("evidence_level") or val.get("evidence"):
                        entry["evidence_level"] = str(val.get("evidence_level") or val.get("evidence")).upper()
                    p_dims[k] = entry
                else:
                    sc = _as_float(val)
                    ev_tgt.setdefault("dimensions", {})[k] = {"score": sc}
            else:
                if isinstance(val, Mapping) and "value" in val:
                    ev_tgt.setdefault("metrics", {})[k] = copy.deepcopy(dict(val))
                else:
                    ev_tgt.setdefault("metrics", {})[k] = {
                        "value": val,
                        "reference": "whatif_override",
                        "reason": "whatif 试算证据设定",
                    }

    # 3. Fallback when an improvement item only provides `expected_gain.dimensions`
    if not set_map and not evidence_set and isinstance(expected_dim_deltas, Mapping):
        p_dims = p_copy.setdefault("dimensions", {})
        for dim, delta_spec in expected_dim_deltas.items():
            d_key = str(dim).strip()
            if d_key in D11A_SUBANCHORS:
                delta_val = _parse_expected_delta(delta_spec)
                if delta_val is None:
                    continue
                touched.append(d_key)
                d11a = dict(p_dims.get("D11A") or {}) if isinstance(p_dims.get("D11A"), Mapping) else {}
                subs = dict(d11a.get("subanchors") or {}) if isinstance(d11a.get("subanchors"), Mapping) else {}
                raw_sub = subs.get(d_key)
                sub_entry = dict(raw_sub) if isinstance(raw_sub, Mapping) else {}
                base_s = _as_float(sub_entry.get("raw_score"))
                if base_s is None:
                    base_s = _as_float(sub_entry.get("effective_score"))
                if base_s is None:
                    base_s = _as_float(sub_entry.get("score"))
                if base_s is None and not isinstance(raw_sub, Mapping):
                    base_s = _as_float(raw_sub)
                if base_s is None:
                    base_s = 0.0
                new_raw = max(0.0, min(5.0, base_s + delta_val))
                sub_entry["raw_score"] = new_raw
                sub_entry["effective_score"] = new_raw
                sub_entry["score"] = new_raw
                subs[d_key] = sub_entry
                d11a["subanchors"] = subs
                p_dims["D11A"] = d11a
                ev_d = _ensure_ev().setdefault("dimensions", {})
                ev_d11a = ev_d.setdefault("D11A", {})
                ev_subs = ev_d11a.setdefault("subanchors", {})
                ev_subs[d_key] = {
                    "score": new_raw,
                    "reference": "whatif_override",
                    "reason": "whatif 试算子锚点增量",
                }
                continue
            if d_key not in ALL_DIMS:
                continue
            delta_val = _parse_expected_delta(delta_spec)
            if delta_val is None:
                continue
            touched.append(d_key)
            entry = dict(p_dims.get(d_key) or {}) if isinstance(p_dims.get(d_key), Mapping) else {}
            base_s = _as_float(entry.get("raw_score"))
            if base_s is None:
                base_s = _as_float(entry.get("effective_score"))
            if base_s is None:
                base_s = _as_float(entry.get("score"))
            if base_s is None:
                base_s = 0.0
            new_raw = max(0.0, min(5.0, base_s + delta_val))
            entry["raw_score"] = new_raw
            entry["effective_score"] = new_raw
            p_dims[d_key] = entry

    return m_copy, p_copy, ev_copy, plat_copy, touched


def _recompute_state(
    metrics: Optional[Mapping[str, Any]],
    primary: Mapping[str, Any],
    config: Optional[Mapping[str, Any]],
    anchors: Optional[Mapping[str, Any]],
    evidence: Optional[Mapping[str, Any]],
    platform_data: Optional[Mapping[str, Any]],
    findings: Optional[Any],
    calibration: Optional[Any],
    steam_evidence: Optional[Mapping[str, Any]],
    rules: Mapping[str, Any],
    use_metric_rescore: bool,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Recalculate scores via `scorer.py` and gate status via `gate.py`."""
    if use_metric_rescore and anchors is not None:
        scored = score_evaluation(
            metrics=metrics,
            config=config,
            anchors=anchors,
            evidence=evidence,
            platform=platform_data,
            calibration=calibration if calibration is not None else primary.get("calibration"),
        )
        # Preserve any primary dimensions that score_evaluation left untested
        base_dims = primary.get("dimensions") or primary.get("dims") or {}
        for dim in ALL_DIMS:
            if scored["dimensions"][dim]["effective_score"] is None and isinstance(base_dims.get(dim), Mapping):
                b_raw = _as_float(base_dims[dim].get("raw_score"))
                b_eff = _as_float(base_dims[dim].get("effective_score"))
                if b_eff is not None or b_raw is not None:
                    scored["dimensions"][dim] = copy.deepcopy(dict(base_dims[dim]))
        # Re-run through evaluate_payload so all caps & weighting remain 100% consistent
        payload = _build_payload_from_primary(
            scored, metrics, config, evidence, findings, calibration
        )
        evaluated = evaluate_payload(payload, rules)
    else:
        payload = _build_payload_from_primary(
            primary, metrics, config, evidence, findings, calibration
        )
        evaluated = evaluate_payload(payload, rules)

    merged_view: Dict[str, Any] = {
        "scoring_version": evaluated["scoring_version"],
        "genre": (config or {}).get("genre") or primary.get("genre"),
        "calibrated": evaluated["calibrated"],
        "calibration": evaluated["calibration"],
        "dimensions": evaluated["dims"],
        "d11a": evaluated["d11a"],
        "weighted": evaluated["weighted"],
        "group_scores": evaluated["group_scores"],
        "legacy_equal_avg": evaluated["legacy_equal_avg"],
        "not_applicable": evaluated["weighted"]["not_applicable"],
    }
    if "errors_under_normal_load" in payload:
        merged_view["errors_under_normal_load"] = payload["errors_under_normal_load"]
    if payload.get("round"):
        merged_view["round"] = payload["round"]
    gate_res = evaluate_gate(
        metrics=metrics,
        merged=merged_view,
        config=config,
        evidence=evidence,
        findings=findings,
        calibration=evaluated["calibration"],
        steam_evidence=steam_evidence,
        rules=rules,
        strict_evidence=True,
    )
    return evaluated, gate_res


def _detect_cap_warnings(
    item_label: str,
    before_eval: Mapping[str, Any],
    after_eval: Mapping[str, Any],
    touched: Sequence[str],
    expected_dim_deltas: Optional[Mapping[str, Any]] = None,
) -> List[str]:
    warnings: List[str] = []
    before_total = before_eval["weighted"]["total"] or 0.0
    after_total = after_eval["weighted"]["total"] or 0.0
    weighted_delta = after_total - before_total

    # Check each touched/expected dimension for cap suppression
    check_dims: List[str] = []
    for t in touched:
        if t in ALL_DIMS and t not in check_dims:
            check_dims.append(t)
    if isinstance(expected_dim_deltas, Mapping):
        for dk in expected_dim_deltas.keys():
            if dk in ALL_DIMS and dk not in check_dims:
                check_dims.append(dk)

    for dim in check_dims:
        b_d = before_eval["dims"].get(dim, {})
        a_d = after_eval["dims"].get(dim, {})
        b_eff = _as_float(b_d.get("effective_score"))
        a_eff = _as_float(a_d.get("effective_score"))
        a_raw = _as_float(a_d.get("raw_score"))
        a_caps = list(a_d.get("cap_reasons") or [])
        if a_eff is not None and a_raw is not None and a_raw - a_eff > 1e-9:
            if b_eff is None or abs(a_eff - b_eff) <= 1e-9:
                cap_txt = "；".join(a_caps) if a_caps else "受封顶限制"
                warnings.append(
                    f"⚠️ {item_label} 目标维度 {dim} 被封顶压住（原始 {a_raw:.2f} -> 有效 {a_eff:.2f}），"
                    f"实际提分 +0（{cap_txt}）"
                )
        elif b_eff is not None and a_eff is not None and abs(a_eff - b_eff) <= 1e-9 and a_caps:
            warnings.append(
                f"⚠️ {item_label} 维度 {dim} 受封顶限制（{'；'.join(a_caps)}），实际提分 +0"
            )

    if touched and weighted_delta <= 1e-9 and not warnings:
        warnings.append(
            f"⚠️ {item_label} 重算后加权总分变化 +0（涉及：{', '.join(touched)}），"
            "请检查是否被 Bot 4.0 主观封顶、证据封顶、缺子指标封顶压住或指标键未命中评分逻辑"
        )

    has_parent_d11a_only = (
        isinstance(expected_dim_deltas, Mapping)
        and "D11A" in expected_dim_deltas
        and not any(sub in expected_dim_deltas for sub in D11A_SUBANCHORS)
    )
    has_d11a_zero_warning = any(("D11A" in w and "+0" in w) for w in warnings)
    if (has_parent_d11a_only or has_d11a_zero_warning) and _D11A_SUBANCHOR_HINT not in warnings:
        warnings.append(_D11A_SUBANCHOR_HINT)
    return warnings


def run_whatif_single(
    metrics: Optional[Mapping[str, Any]],
    primary: Mapping[str, Any],
    set_overrides: Optional[Mapping[str, Any]] = None,
    evidence_set: Optional[Mapping[str, Any]] = None,
    *,
    config: Optional[Mapping[str, Any]] = None,
    anchors: Optional[Mapping[str, Any]] = None,
    evidence: Optional[Mapping[str, Any]] = None,
    platform_data: Optional[Mapping[str, Any]] = None,
    findings: Optional[Any] = None,
    calibration: Optional[Any] = None,
    steam_evidence: Optional[Mapping[str, Any]] = None,
    label: str = "single",
    expected_dim_deltas: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Run a single what-if recalculation using `scorer.py` and `gate.py`."""
    rules = load_rules_json()
    use_rescore = bool(
        anchors is not None
        and any(
            k not in ALL_DIMS and k not in D11A_SUBANCHORS
            for k in (set_overrides or {}).keys()
        )
        or (anchors is not None and bool(evidence_set))
    )

    before_eval, before_gate = _recompute_state(
        metrics, primary, config, anchors, evidence, platform_data, findings, calibration, steam_evidence, rules, False
    )

    m_new, p_new, ev_new, plat_new, touched = _apply_overrides(
        metrics, primary, evidence, platform_data, set_overrides, evidence_set, expected_dim_deltas
    )
    after_eval, after_gate = _recompute_state(
        m_new, p_new, config, anchors, ev_new, plat_new, findings, calibration, steam_evidence, rules, use_rescore
    )

    dim_deltas: Dict[str, Dict[str, Any]] = {}
    for dim in ALL_DIMS:
        b_s = _as_float(before_eval["dims"].get(dim, {}).get("effective_score"))
        a_s = _as_float(after_eval["dims"].get(dim, {}).get("effective_score"))
        delta = (a_s - b_s) if (a_s is not None and b_s is not None) else None
        if delta is not None and abs(delta) > 1e-9 or dim in touched:
            dim_deltas[dim] = {
                "before": round_half_up(b_s, 2),
                "after": round_half_up(a_s, 2),
                "delta": round_half_up(delta, 2),
                "cap_reasons": list(after_eval["dims"].get(dim, {}).get("cap_reasons") or []),
            }

    b_total = before_eval["weighted"]["total"]
    a_total = after_eval["weighted"]["total"]
    w_delta = (a_total - b_total) if (a_total is not None and b_total is not None) else 0.0

    cap_warnings = _detect_cap_warnings(label, before_eval, after_eval, touched, expected_dim_deltas)

    return {
        "label": label,
        "basis": "相对主评",
        "before_weighted": b_total,
        "before_weighted_display": round_half_up(b_total, 2),
        "after_weighted": a_total,
        "after_weighted_display": round_half_up(a_total, 2),
        "weighted_delta": w_delta,
        "weighted_delta_display": round_half_up(w_delta, 4),
        "before_gate_status": before_gate["status"],
        "after_gate_status": after_gate["status"],
        "gate_unblocked": before_gate["status"] != "pass" and after_gate["status"] == "pass",
        "before_blocking_count": len(before_gate["blocking_reasons"]),
        "after_blocking_count": len(after_gate["blocking_reasons"]),
        "dimensions": dim_deltas,
        "cap_warnings": cap_warnings,
    }


def sort_improvements(
    evaluated_items: Sequence[Mapping[str, Any]],
) -> List[Dict[str, Any]]:
    """Sort improvement items: gate_blocking first, then priority_score desc; effort '?' last."""

    def _sort_key(item: Mapping[str, Any]) -> Tuple[int, int, float, float, str]:
        blocking_rank = 0 if item.get("gate_blocking") else 1
        ps = item.get("priority_score")
        unknown_effort_rank = 1 if (ps is None or item.get("effort_unknown")) else 0
        ps_val = -float(ps) if ps is not None else 0.0
        gain_val = -float(item.get("weighted_delta") or 0.0)
        return (blocking_rank, unknown_effort_rank, ps_val, gain_val, str(item.get("id") or ""))

    ordered = [copy.deepcopy(dict(x)) for x in sorted(evaluated_items, key=_sort_key)]
    for idx, entry in enumerate(ordered, start=1):
        entry["computed_rank"] = idx
    return ordered


def _eval_combo(
    combo_ids: Sequence[str],
    item_by_id: Mapping[str, Mapping[str, Any]],
    metrics: Optional[Mapping[str, Any]],
    primary: Mapping[str, Any],
    config: Optional[Mapping[str, Any]],
    anchors: Optional[Mapping[str, Any]],
    evidence: Optional[Mapping[str, Any]],
    platform_data: Optional[Mapping[str, Any]],
    findings: Optional[Any],
    calibration: Optional[Any],
    steam_evidence: Optional[Mapping[str, Any]],
    rules: Mapping[str, Any],
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    merged_set: Dict[str, Any] = {}
    merged_ev_set: Dict[str, Any] = {}
    merged_exp_deltas: Dict[str, float] = {}
    for cid in combo_ids:
        item = item_by_id.get(cid)
        if not item:
            continue
        wf = item.get("whatif") if isinstance(item.get("whatif"), Mapping) else {}
        if isinstance(wf.get("set"), Mapping):
            merged_set.update(wf["set"])
        if isinstance(wf.get("evidence_set"), Mapping):
            merged_ev_set.update(wf["evidence_set"])
        if not wf.get("set") and not wf.get("evidence_set"):
            eg = item.get("expected_gain") if isinstance(item.get("expected_gain"), Mapping) else {}
            if isinstance(eg.get("dimensions"), Mapping):
                for dk, dv in eg["dimensions"].items():
                    dval = _parse_expected_delta(dv)
                    if dval is not None:
                        merged_exp_deltas[str(dk)] = merged_exp_deltas.get(str(dk), 0.0) + dval

    m_new, p_new, ev_new, plat_new, _ = _apply_overrides(
        metrics, primary, evidence, platform_data, merged_set, merged_ev_set, merged_exp_deltas
    )
    use_rescore = bool(
        anchors is not None
        and (
            any(k not in ALL_DIMS and k not in D11A_SUBANCHORS for k in merged_set.keys())
            or bool(merged_ev_set)
        )
    )
    return _recompute_state(
        m_new, p_new, config, anchors, ev_new, plat_new, findings, calibration, steam_evidence, rules, use_rescore
    )


def solve_path_to_gate(
    sorted_items: Sequence[Mapping[str, Any]],
    metrics: Optional[Mapping[str, Any]],
    primary: Mapping[str, Any],
    *,
    config: Optional[Mapping[str, Any]] = None,
    anchors: Optional[Mapping[str, Any]] = None,
    evidence: Optional[Mapping[str, Any]] = None,
    platform_data: Optional[Mapping[str, Any]] = None,
    findings: Optional[Any] = None,
    calibration: Optional[Any] = None,
    steam_evidence: Optional[Mapping[str, Any]] = None,
    declared_path: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Verify declared combo or solve the shortest subset reaching the platform gate."""
    rules = load_rules_json()
    item_by_id = {str(it["id"]): it for it in sorted_items if it.get("id")}
    ordered_ids = [str(it["id"]) for it in sorted_items if it.get("id")]

    def _effort_cost(cids: Sequence[str]) -> float:
        total = 0.0
        for cid in cids:
            eff = str(item_by_id.get(cid, {}).get("effort") or "").strip().upper()
            total += EFFORT_FACTORS.get(eff, 10.0)
        return total

    def _default_retest(cids: Sequence[str], reached: bool) -> str:
        if declared_path and isinstance(declared_path.get("retest"), str) and declared_path["retest"].strip():
            return declared_path["retest"].strip()
        effs = {str(item_by_id.get(cid, {}).get("effort") or "").upper() for cid in cids}
        if reached and len(cids) <= 2 and effs.issubset({"S"}):
            return "L0 冒烟复测，达标后补跑 L1 完整确认"
        return "合并后跑 L1 标准评测（交平台前跑 L2）"

    # Evaluate declared combo if supplied
    declared_eval: Optional[Dict[str, Any]] = None
    if declared_path and isinstance(declared_path.get("combo"), list) and declared_path["combo"]:
        dec_ids = [str(x) for x in declared_path["combo"] if str(x) in item_by_id]
        if dec_ids:
            ev_res, g_res = _eval_combo(
                dec_ids, item_by_id, metrics, primary, config, anchors, evidence, platform_data, findings, calibration, steam_evidence, rules
            )
            declared_eval = {
                "combo": dec_ids,
                "expected_weighted": round_half_up(ev_res["weighted"]["total"], 2),
                "expected_weighted_exact": ev_res["weighted"]["total"],
                "gate_status": g_res["status"],
                "reached": g_res["status"] == "pass",
                "blocking_reasons": list(g_res["blocking_reasons"]),
                "retest": _default_retest(dec_ids, g_res["status"] == "pass"),
            }
            if declared_eval["reached"]:
                return declared_eval

    # Check if baseline already passes
    base_eval, base_gate = _recompute_state(
        metrics, primary, config, anchors, evidence, platform_data, findings, calibration, steam_evidence, rules, False
    )
    if base_gate["status"] == "pass":
        return {
            "combo": [],
            "expected_weighted": round_half_up(base_eval["weighted"]["total"], 2),
            "expected_weighted_exact": base_eval["weighted"]["total"],
            "gate_status": "pass",
            "reached": True,
            "blocking_reasons": [],
            "retest": "当前已达门槛，无需额外改进组合",
        }

    # Exact shortest-subset search for <= 12 items; greedy fallback for > 12
    best_combo: List[str] = []
    best_eval: Optional[Dict[str, Any]] = None
    best_gate: Optional[Dict[str, Any]] = None

    if len(ordered_ids) <= 12:
        for size in range(1, len(ordered_ids) + 1):
            reaching_candidates: List[Tuple[float, float, List[str], Dict[str, Any], Dict[str, Any]]] = []
            for subset in itertools.combinations(ordered_ids, size):
                ev_res, g_res = _eval_combo(
                    subset, item_by_id, metrics, primary, config, anchors, evidence, platform_data, findings, calibration, steam_evidence, rules
                )
                if g_res["status"] == "pass":
                    reaching_candidates.append(
                        (
                            _effort_cost(subset),
                            -(ev_res["weighted"]["total"] or 0.0),
                            list(subset),
                            ev_res,
                            g_res,
                        )
                    )
            if reaching_candidates:
                reaching_candidates.sort(key=lambda x: (x[0], x[1]))
                _, _, best_combo, best_eval, best_gate = reaching_candidates[0]
                break
    else:
        acc: List[str] = []
        for cid in ordered_ids:
            acc.append(cid)
            ev_res, g_res = _eval_combo(
                acc, item_by_id, metrics, primary, config, anchors, evidence, platform_data, findings, calibration, steam_evidence, rules
            )
            best_combo, best_eval, best_gate = list(acc), ev_res, g_res
            if g_res["status"] == "pass":
                break

    if best_eval is None or best_gate is None:
        if declared_eval is not None:
            return declared_eval
        if ordered_ids:
            best_combo = list(ordered_ids)
            best_eval, best_gate = _eval_combo(
                best_combo, item_by_id, metrics, primary, config, anchors, evidence, platform_data, findings, calibration, steam_evidence, rules
            )
        else:
            best_eval, best_gate = base_eval, base_gate

    reached = best_gate["status"] == "pass"
    return {
        "combo": best_combo,
        "expected_weighted": round_half_up(best_eval["weighted"]["total"], 2),
        "expected_weighted_exact": best_eval["weighted"]["total"],
        "gate_status": best_gate["status"],
        "reached": reached,
        "blocking_reasons": list(best_gate["blocking_reasons"]),
        "retest": _default_retest(best_combo, reached),
        "declared_combo_check": declared_eval,
    }


def run_whatif_batch(
    metrics: Optional[Mapping[str, Any]],
    primary: Mapping[str, Any],
    improvements: Any,
    *,
    config: Optional[Mapping[str, Any]] = None,
    anchors: Optional[Mapping[str, Any]] = None,
    evidence: Optional[Mapping[str, Any]] = None,
    platform_data: Optional[Mapping[str, Any]] = None,
    findings: Optional[Any] = None,
    calibration: Optional[Any] = None,
    steam_evidence: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Batch what-if evaluation over `improvements.json` with priority ranking & path_to_gate."""
    rules = load_rules_json()
    raw_items, declared_path = _extract_improvements_list(improvements)

    # Identify blocking findings & failing core dims for auto gate_blocking detection
    p0_or_blocking_ids: set[str] = set()
    f_list = (
        findings["items"]
        if isinstance(findings, Mapping) and isinstance(findings.get("items"), list)
        else (list(findings) if isinstance(findings, list) else [])
    )
    for f in f_list:
        if not isinstance(f, Mapping):
            continue
        ft = str(f.get("type") or "").upper()
        if ft == "P0" or (ft == "B" and f.get("blocking") is True):
            if f.get("id"):
                p0_or_blocking_ids.add(str(f["id"]))

    core_dims = set(get_core_dims(rules, genre=(config or {}).get("genre"), config=config))

    base_eval, base_gate = _recompute_state(
        metrics, primary, config, anchors, evidence, platform_data, findings, calibration, steam_evidence, rules, False
    )

    evaluated_items: List[Dict[str, Any]] = []
    all_cap_warnings: List[str] = []

    for idx, item in enumerate(raw_items, start=1):
        iid = str(item.get("id") or f"I{idx:03d}")
        wf = item.get("whatif") if isinstance(item.get("whatif"), Mapping) else {}
        eg = item.get("expected_gain") if isinstance(item.get("expected_gain"), Mapping) else {}

        sim = run_whatif_single(
            metrics=metrics,
            primary=primary,
            set_overrides=wf.get("set") if isinstance(wf.get("set"), Mapping) else None,
            evidence_set=wf.get("evidence_set") if isinstance(wf.get("evidence_set"), Mapping) else None,
            config=config,
            anchors=anchors,
            evidence=evidence,
            platform_data=platform_data,
            findings=findings,
            calibration=calibration,
            steam_evidence=steam_evidence,
            label=iid,
            expected_dim_deltas=eg.get("dimensions") if isinstance(eg.get("dimensions"), Mapping) else None,
        )

        # Confidence & effort factors
        raw_conf = str(eg.get("confidence") or item.get("confidence") or "中").strip()
        conf_factor = CONFIDENCE_FACTORS.get(raw_conf, CONFIDENCE_FACTORS.get(raw_conf.lower(), 0.6))

        raw_effort = str(item.get("effort") or "?").strip().upper()
        effort_factor = EFFORT_FACTORS.get(raw_effort)
        effort_unknown = effort_factor is None

        w_gain = max(0.0, float(sim["weighted_delta"]))
        priority_score: Optional[float] = (
            (w_gain * conf_factor) / effort_factor if effort_factor is not None else None
        )

        # Gate blocking detection
        linked_findings = {str(fid) for fid in (item.get("findings") or [])}
        touches_core = any(d in core_dims for d in sim["dimensions"].keys())
        gate_blocking = bool(
            item.get("gate_blocking") is True
            or bool(linked_findings & p0_or_blocking_ids)
            or sim["gate_unblocked"]
            or (touches_core and base_gate["status"] != "pass" and sim["after_blocking_count"] < sim["before_blocking_count"])
        )

        all_cap_warnings.extend(sim["cap_warnings"])

        evaluated_items.append(
            {
                **item,
                "id": iid,
                "gate_blocking": gate_blocking,
                "effort": raw_effort,
                "effort_unknown": effort_unknown,
                "confidence": raw_conf,
                "confidence_factor": conf_factor,
                "effort_factor": effort_factor,
                "weighted_delta": sim["weighted_delta"],
                "weighted_delta_display": sim["weighted_delta_display"],
                "priority_score": round_half_up(priority_score, 4),
                "priority_score_exact": priority_score,
                "before_weighted": sim["before_weighted_display"],
                "after_weighted": sim["after_weighted_display"],
                "gate_unblocked": sim["gate_unblocked"],
                "dimensions": sim["dimensions"],
                "cap_warnings": sim["cap_warnings"],
            }
        )

    ranked = sort_improvements(evaluated_items)

    path_to_gate = solve_path_to_gate(
        ranked,
        metrics=metrics,
        primary=primary,
        config=config,
        anchors=anchors,
        evidence=evidence,
        platform_data=platform_data,
        findings=findings,
        calibration=calibration,
        steam_evidence=steam_evidence,
        declared_path=declared_path,
    )

    return {
        "basis": "相对主评",
        "baseline": {
            "weighted": base_eval["weighted"]["total"],
            "weighted_display": base_eval["weighted"]["total_display"],
            "gate_status": base_gate["status"],
            "platform_profile": base_gate["platform_profile"],
            "blocking_reasons": list(base_gate["blocking_reasons"]),
        },
        "items": ranked,
        "cap_warnings": all_cap_warnings,
        "path_to_gate": path_to_gate,
    }
