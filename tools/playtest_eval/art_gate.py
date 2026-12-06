"""Art-First Concept Gate and Live Implementation-Fade checker.

Implements:
- Concept gate validation: A1/A2/A3/A6 >= threshold + written approval (approved_by & approved_at)
- Concept normalized baseline score using 20:20:20:15 weights
- Live implementation fade comparison against merged live scores, generating
  `implementation_fade_p1_drafts[]` whenever drop >= drop_threshold (0.5).
"""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Tuple

from .schema import (
    ART_CONCEPT_ITEMS,
    ART_CONCEPT_WEIGHTS,
    BLOCKING_STATUSES,
    combine_statuses,
    round_half_up,
)


def _extract_numeric_score(entry: Any) -> Optional[float]:
    if entry is None or isinstance(entry, bool):
        return None
    if isinstance(entry, (int, float)):
        return float(entry)
    if isinstance(entry, Mapping):
        for key in ("effective_score", "final_score", "merged_score", "score"):
            val = entry.get(key)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return float(val)
    return None


def _extract_concept_items(concept: Mapping[str, Any]) -> Dict[str, Dict[str, Any]]:
    container = concept.get("items")
    if not isinstance(container, Mapping):
        container = concept.get("subanchors")
    if not isinstance(container, Mapping):
        container = concept

    extracted: Dict[str, Dict[str, Any]] = {}
    for item in ART_CONCEPT_ITEMS:
        raw = container.get(item)
        if isinstance(raw, Mapping):
            score = _extract_numeric_score(raw)
            extracted[item] = {
                "score": score,
                "reason": str(raw.get("reason") or "").strip(),
                "reference": str(raw.get("reference") or raw.get("evidence") or "").strip(),
            }
        else:
            score = _extract_numeric_score(raw)
            extracted[item] = {
                "score": score,
                "reason": "",
                "reference": "",
            }
    return extracted


def _extract_live_art_scores(
    live_merged: Mapping[str, Any],
) -> Tuple[Optional[float], Dict[str, Optional[float]]]:
    """Extract live D11A score and A1/A2/A3/A6 subanchor scores from merged/scored output."""
    d11a_score: Optional[float] = None
    sub_scores: Dict[str, Optional[float]] = {k: None for k in ART_CONCEPT_ITEMS}

    # Locate D11A container from common shapes
    d11a_obj: Any = None
    for root_key in ("dimensions", "dims"):
        dims_map = live_merged.get(root_key)
        if isinstance(dims_map, Mapping) and "D11A" in dims_map:
            d11a_obj = dims_map["D11A"]
            break
    if d11a_obj is None and "D11A" in live_merged:
        d11a_obj = live_merged["D11A"]
    if d11a_obj is None and isinstance(live_merged.get("d11a"), Mapping):
        d11a_obj = live_merged["d11a"]

    d11a_score = _extract_numeric_score(d11a_obj)

    # Locate subanchors container
    sub_containers: List[Mapping[str, Any]] = []
    if isinstance(d11a_obj, Mapping):
        for key in ("subanchors", "items", "sub_scores"):
            if isinstance(d11a_obj.get(key), Mapping):
                sub_containers.append(d11a_obj[key])
    if isinstance(live_merged.get("d11a"), Mapping):
        for key in ("subanchors", "items"):
            if isinstance(live_merged["d11a"].get(key), Mapping):
                sub_containers.append(live_merged["d11a"][key])
    for key in ("subanchors", "d11a_subanchors", "art_subanchors"):
        if isinstance(live_merged.get(key), Mapping):
            sub_containers.append(live_merged[key])
    sub_containers.append(live_merged)

    for item in ART_CONCEPT_ITEMS:
        for container in sub_containers:
            if item in container:
                val = _extract_numeric_score(container[item])
                if val is not None:
                    sub_scores[item] = val
                    break

    return d11a_score, sub_scores


def evaluate_art_gate(
    concept: Mapping[str, Any],
    live_merged: Optional[Mapping[str, Any]] = None,
    threshold: float = 4.0,
    drop_threshold: float = 0.5,
) -> Dict[str, Any]:
    """Evaluate the Art-First concept gate and optional live implementation-fade check.

    Parameters
    ----------
    concept:
        Concept art gate dictionary containing A1/A2/A3/A6 scores and written approval.
    live_merged:
        Optional merged live playtest evaluation dictionary for implementation-fade check.
    threshold:
        Minimum required score for each of A1/A2/A3/A6 (default 4.0).
    drop_threshold:
        Drop magnitude (concept - live >= drop_threshold) that triggers a P1 fade draft (default 0.5).
    """
    eff_threshold = (
        float(threshold)
        if threshold is not None
        else float(concept.get("concept_min", 4.0))
    )
    eff_drop = float(drop_threshold)

    items = _extract_concept_items(concept)
    checks: List[Dict[str, Any]] = []
    blocking_reasons: List[str] = []

    weighted_sum = 0.0
    measured_weight = 0
    concept_incomplete = False

    for key in ART_CONCEPT_ITEMS:
        entry = items[key]
        score = entry["score"]
        weight = ART_CONCEPT_WEIGHTS[key]
        if score is None:
            concept_incomplete = True
            st = "untested"
            detail = f"概念项 {key} 未测（缺失评分）"
        elif not entry["reference"] or not entry["reason"]:
            concept_incomplete = True
            st = "untested"
            missing_parts_item: List[str] = []
            if not entry["reference"]:
                missing_parts_item.append("reference/evidence")
            if not entry["reason"]:
                missing_parts_item.append("reason")
            detail = f"概念项 {key} 缺少图证引用或理由（缺失：{', '.join(missing_parts_item)}），按未测处理不放行"
        elif score + 1e-9 < eff_threshold:
            st = "fail"
            detail = f"概念项 {key}={score:.2f} < 门槛 {eff_threshold:.2f}"
            weighted_sum += score * weight
            measured_weight += weight
        else:
            st = "pass"
            detail = f"概念项 {key}={score:.2f} >= 门槛 {eff_threshold:.2f}"
            weighted_sum += score * weight
            measured_weight += weight

        checks.append(
            {
                "id": f"concept_{key}",
                "label": f"美术概念闸门 {key}",
                "status": st,
                "detail": detail,
                "section": "concept_gate",
            }
        )
        if st in BLOCKING_STATUSES:
            blocking_reasons.append(detail)

    concept_baseline_exact: Optional[float] = (
        weighted_sum / measured_weight if measured_weight > 0 else None
    )
    concept_baseline = round_half_up(concept_baseline_exact, 2)

    # Written approval check: approved_by (or approved_by_role if approved_by absent) + approved_at
    if "approved_by" in concept:
        approved_by = str(concept.get("approved_by") or "").strip()
    else:
        approved_by = str(concept.get("approved_by_role") or "").strip()
    approved_at = str(concept.get("approved_at") or "").strip()
    approval_ok = bool(approved_by and approved_at)

    if approval_ok:
        approval_status = "pass"
        approval_detail = f"已书面批准（{approved_by} @ {approved_at}）"
    else:
        approval_status = "fail"
        missing_parts: List[str] = []
        if not approved_by:
            missing_parts.append("approved_by")
        if not approved_at:
            missing_parts.append("approved_at")
        approval_detail = f"缺少书面批准记录（缺失：{', '.join(missing_parts)}）"
        blocking_reasons.append(approval_detail)

    checks.append(
        {
            "id": "concept_approval",
            "label": "美术概念闸门书面批准",
            "status": approval_status,
            "detail": approval_detail,
            "section": "concept_gate",
        }
    )

    concept_status = combine_statuses(c["status"] for c in checks)

    # Optional live implementation-fade comparison
    live_comparison: Optional[Dict[str, Any]] = None
    fade_drafts: List[Dict[str, Any]] = []
    live_statuses: List[str] = []

    if live_merged is not None:
        live_d11a, live_subs = _extract_live_art_scores(live_merged)
        item_comparisons: Dict[str, Dict[str, Any]] = {}

        for key in ART_CONCEPT_ITEMS:
            c_score = items[key]["score"]
            l_score = live_subs.get(key)
            if c_score is None or l_score is None:
                comp_status = "untested"
                drop_val = None
                detail = f"实机复核 {key} 缺失数据（概念={c_score}，实机={l_score}）"
            else:
                drop_val = round(c_score - l_score, 6)
                if drop_val + 1e-9 >= eff_drop:
                    comp_status = "warning"
                    detail = (
                        f"实机 {key} 实现掉色：概念 {c_score:.2f} -> 实机 {l_score:.2f}，"
                        f"掉分 {drop_val:.2f} >= {eff_drop:.2f}"
                    )
                    fade_drafts.append(
                        {
                            "id": f"F-ART-FADE-{key}",
                            "type": "P1",
                            "category": "implementation_fade",
                            "status": "active",
                            "item": key,
                            "dimensions": ["D11A"],
                            "submetrics": [key],
                            "concept_score": round_half_up(c_score, 2),
                            "live_score": round_half_up(l_score, 2),
                            "drop": round_half_up(drop_val, 2),
                            "threshold": eff_drop,
                            "title": f"实机实现掉色：{key} 较概念分下降 {round_half_up(drop_val, 2):.2f}",
                            "reason": detail,
                        }
                    )
                else:
                    comp_status = "pass"
                    detail = (
                        f"实机 {key} 未掉色：概念 {c_score:.2f} -> 实机 {l_score:.2f}，"
                        f"差值 {drop_val:+.2f}"
                    )

            item_comparisons[key] = {
                "concept_score": round_half_up(c_score, 2),
                "live_score": round_half_up(l_score, 2),
                "drop": round_half_up(drop_val, 2),
                "fade": bool(drop_val is not None and drop_val + 1e-9 >= eff_drop),
                "status": comp_status,
            }
            checks.append(
                {
                    "id": f"live_fade_{key}",
                    "label": f"实机掉色复核 {key}",
                    "status": comp_status,
                    "detail": detail,
                    "section": "live_fade",
                }
            )
            live_statuses.append(comp_status)
            if comp_status in BLOCKING_STATUSES:
                blocking_reasons.append(detail)

        # Compare concept baseline (20:20:20:15) vs live D11A
        if concept_baseline_exact is None or live_d11a is None:
            d11a_status = "untested"
            d11a_drop = None
            d11a_detail = (
                f"实机 D11A 掉色复核未测（概念基线={concept_baseline}，实机 D11A={live_d11a}）"
            )
        else:
            d11a_drop = round(concept_baseline_exact - live_d11a, 6)
            if d11a_drop + 1e-9 >= eff_drop:
                d11a_status = "warning"
                d11a_detail = (
                    f"实机 D11A 实现掉色：概念基线 {concept_baseline_exact:.2f} -> "
                    f"实机 D11A {live_d11a:.2f}，掉分 {d11a_drop:.2f} >= {eff_drop:.2f}"
                )
                fade_drafts.append(
                    {
                        "id": "F-ART-FADE-D11A",
                        "type": "P1",
                        "category": "implementation_fade",
                        "status": "active",
                        "item": "D11A",
                        "dimensions": ["D11A"],
                        "submetrics": ["D11A"],
                        "concept_score": round_half_up(concept_baseline_exact, 2),
                        "live_score": round_half_up(live_d11a, 2),
                        "drop": round_half_up(d11a_drop, 2),
                        "threshold": eff_drop,
                        "title": (
                            f"实机实现掉色：D11A 较概念基线下降 "
                            f"{round_half_up(d11a_drop, 2):.2f}"
                        ),
                        "reason": d11a_detail,
                    }
                )
            else:
                d11a_status = "pass"
                d11a_detail = (
                    f"实机 D11A 未掉色：概念基线 {concept_baseline_exact:.2f} -> "
                    f"实机 D11A {live_d11a:.2f}，差值 {d11a_drop:+.2f}"
                )

        checks.append(
            {
                "id": "live_fade_D11A",
                "label": "实机掉色复核 D11A 对比概念基线",
                "status": d11a_status,
                "detail": d11a_detail,
                "section": "live_fade",
            }
        )
        live_statuses.append(d11a_status)
        if d11a_status in BLOCKING_STATUSES:
            blocking_reasons.append(d11a_detail)

        live_comparison = {
            "concept_baseline": concept_baseline,
            "live_d11a": round_half_up(live_d11a, 2),
            "d11a_drop": round_half_up(d11a_drop, 2),
            "d11a_fade": bool(d11a_drop is not None and d11a_drop + 1e-9 >= eff_drop),
            "items": item_comparisons,
            "status": combine_statuses(live_statuses),
        }

    overall_status = combine_statuses(c["status"] for c in checks)

    return {
        "stage": "live_check" if live_merged is not None else "concept",
        "game": str(concept.get("game") or ""),
        "threshold": eff_threshold,
        "drop_threshold": eff_drop,
        "concept_items": items,
        "concept_weights": dict(ART_CONCEPT_WEIGHTS),
        "concept_baseline": concept_baseline,
        "concept_baseline_exact": concept_baseline_exact,
        "concept_incomplete": concept_incomplete,
        "approval": {
            "approved_by": approved_by,
            "approved_at": approved_at,
            "ok": approval_ok,
        },
        "concept_status": concept_status,
        "status": overall_status,
        "passed": overall_status == "pass",
        "live_comparison": live_comparison,
        "implementation_fade": len(fade_drafts) > 0,
        "implementation_fade_p1_drafts": fade_drafts,
        "checks": checks,
        "blocking_reasons": blocking_reasons,
    }
