"""Three-layer human calibration analyzer and CSV exporter.

Layers:
1. Human four mandatory questions (impatient, input_fatigue_or_errors, replay_intent, stuck_moments)
   — missing items are flagged incomplete and NEVER auto-filled.
2. miniPXI 11 constructs (-3..+3 numeric scores only; construct names without copyrighted item text).
3. D11A A1-A6 human scores & subjective dimension calibration (deduplicated by reviewer, owner first,
   else >=3 distinct humans mean), flagging |human - bot| >= 1.0 anchor adjustment recommendations.

Pure Python 3.9+ standard library (zero third-party dependencies).
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, Union

from .schema import ALL_DIMS, D11A_SUBANCHORS, SUBJECTIVE_DIMS, round_half_up
from .scorer import evaluate_human_calibration

PathLike = Union[str, Path]

FOUR_QUESTIONS_SPEC: Tuple[Tuple[str, str, str], ...] = (
    ("impatient", "Q1", "会不会不耐烦"),
    ("input_fatigue_or_errors", "Q2", "手上累不累 / 有没有操作失误"),
    ("replay_intent", "Q3", "想不想再来一局"),
    ("stuck_moments", "Q4", "有没有哪一刻被卡住"),
)

MINIPXI_CONSTRUCTS: Tuple[Tuple[str, str, str], ...] = (
    ("PX01", "Audiovisual Appeal", "视听吸引力"),
    ("PX02", "Clarity of Goals", "目标清晰"),
    ("PX03", "Challenge", "挑战"),
    ("PX04", "Ease of Control", "操控容易"),
    ("PX05", "Progress Feedback", "进度反馈"),
    ("PX06", "Autonomy", "自主"),
    ("PX07", "Curiosity", "好奇"),
    ("PX08", "Immersion", "沉浸"),
    ("PX09", "Mastery", "精通"),
    ("PX10", "Meaning", "意义"),
    ("PX11", "Enjoyment", "享受"),
)

_QUESTION_ALIASES: Dict[str, Tuple[str, ...]] = {
    "impatient": ("impatient", "Q1", "q1", "会不会不耐烦"),
    "input_fatigue_or_errors": ("input_fatigue_or_errors", "Q2", "q2", "手上累不累"),
    "replay_intent": ("replay_intent", "Q3", "q3", "想不想再来一局"),
    "stuck_moments": ("stuck_moments", "Q4", "q4", "有没有哪一刻被卡住"),
}


def _as_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _non_empty_answer(val: Any) -> Optional[str]:
    if val is None:
        return None
    if isinstance(val, bool):
        return "是" if val else "否"
    if isinstance(val, (int, float)):
        return str(val)
    if isinstance(val, str):
        s = val.strip()
        return s if s else None
    if isinstance(val, Mapping):
        for k in ("answer", "response", "value", "text", "note"):
            if k in val:
                ans = _non_empty_answer(val[k])
                if ans is not None:
                    return ans
    return None


def _parse_four_questions(data: Mapping[str, Any]) -> Dict[str, Any]:
    container = data.get("four_questions")
    if container is None:
        container = data.get("human_four_questions")

    answers: Dict[str, Optional[str]] = {k: None for k, _, _ in FOUR_QUESTIONS_SPEC}

    if isinstance(container, Mapping):
        for canonical, aliases in _QUESTION_ALIASES.items():
            for ak in aliases:
                if ak in container:
                    ans = _non_empty_answer(container[ak])
                    if ans is not None:
                        answers[canonical] = ans
                        break
    elif isinstance(container, Sequence) and not isinstance(container, (str, bytes)):
        for entry in container:
            if not isinstance(entry, Mapping):
                continue
            eid = str(entry.get("key") or entry.get("id") or "").strip()
            for canonical, aliases in _QUESTION_ALIASES.items():
                if eid in aliases:
                    ans = _non_empty_answer(entry)
                    if ans is not None:
                        answers[canonical] = ans
                    break

    # Also allow top-level keys directly
    for canonical, aliases in _QUESTION_ALIASES.items():
        if answers[canonical] is None:
            for ak in aliases:
                if ak in data:
                    ans = _non_empty_answer(data[ak])
                    if ans is not None:
                        answers[canonical] = ans
                        break

    missing = [k for k, v in answers.items() if v is None]
    return {
        "complete": len(missing) == 0,
        "answered_count": len(FOUR_QUESTIONS_SPEC) - len(missing),
        "total_count": len(FOUR_QUESTIONS_SPEC),
        "missing": missing,
        "answers": answers,
    }


def _parse_minipxi(data: Mapping[str, Any]) -> Dict[str, Any]:
    """Parse miniPXI 11 construct scores (-3..+3); never hardcode copyrighted question items."""
    scores_by_id: Dict[str, List[float]] = {cid: [] for cid, _, _ in MINIPXI_CONSTRUCTS}
    out_of_range: List[str] = []

    def _record_score(cid: str, raw: Any) -> None:
        val = _as_float(raw)
        if val is None:
            return
        if val < -3.0 or val > 3.0:
            out_of_range.append(f"{cid}={val} 超出 [-3, +3] 量表范围")
            return
        scores_by_id[cid].append(val)

    id_lookup: Dict[str, str] = {}
    for cid, en, zh in MINIPXI_CONSTRUCTS:
        id_lookup[cid] = cid
        id_lookup[cid.lower()] = cid
        id_lookup[en.lower()] = cid
        id_lookup[zh] = cid

    # Support `minipxi` dict, `minipxi_scores` dict, `minipxi_items` list, or `minipxi_responses` list
    for key in ("minipxi", "minipxi_scores", "minipxi_items", "minipxi_responses"):
        raw_block = data.get(key)
        if isinstance(raw_block, Mapping):
            for k, v in raw_block.items():
                cid = id_lookup.get(str(k).strip()) or id_lookup.get(str(k).strip().lower())
                if not cid:
                    continue
                if isinstance(v, Mapping):
                    _record_score(cid, v.get("score") if "score" in v else v.get("value"))
                elif isinstance(v, list):
                    for sub_v in v:
                        _record_score(cid, sub_v)
                else:
                    _record_score(cid, v)
        elif isinstance(raw_block, Sequence) and not isinstance(raw_block, (str, bytes)):
            for entry in raw_block:
                if not isinstance(entry, Mapping):
                    continue
                raw_id = str(entry.get("id") or entry.get("construct") or "").strip()
                cid = id_lookup.get(raw_id) or id_lookup.get(raw_id.lower())
                if cid:
                    sc = entry.get("score") if "score" in entry else entry.get("value")
                    _record_score(cid, sc)
                else:
                    # Respondent row dict containing PX01..PX11 keys
                    for rk, rv in entry.items():
                        rcid = id_lookup.get(str(rk).strip()) or id_lookup.get(str(rk).strip().lower())
                        if rcid:
                            _record_score(rcid, rv)

    constructs_out: Dict[str, Dict[str, Any]] = {}
    all_means: List[float] = []
    missing_constructs: List[str] = []

    for cid, en, zh in MINIPXI_CONSTRUCTS:
        vals = scores_by_id[cid]
        if vals:
            mean_v = sum(vals) / len(vals)
            all_means.append(mean_v)
            constructs_out[cid] = {
                "construct": en,
                "construct_zh": zh,
                "n": len(vals),
                "mean": round_half_up(mean_v, 2),
                "mean_exact": mean_v,
                "status": "measured",
            }
        else:
            missing_constructs.append(cid)
            constructs_out[cid] = {
                "construct": en,
                "construct_zh": zh,
                "n": 0,
                "mean": None,
                "mean_exact": None,
                "status": "untested",
            }

    overall_mean = (sum(all_means) / len(all_means)) if all_means else None
    return {
        "scale": "-3..+3",
        "measured_count": len(MINIPXI_CONSTRUCTS) - len(missing_constructs),
        "total_count": len(MINIPXI_CONSTRUCTS),
        "missing": missing_constructs,
        "overall_mean": round_half_up(overall_mean, 2),
        "out_of_range_warnings": out_of_range,
        "constructs": constructs_out,
    }


def _extract_bot_score_map(
    calibration_data: Mapping[str, Any],
    bot_scores: Optional[Mapping[str, Any]],
) -> Dict[str, float]:
    out: Dict[str, float] = {}
    sources: List[Mapping[str, Any]] = []
    if isinstance(calibration_data.get("bot_scores"), Mapping):
        sources.append(calibration_data["bot_scores"])
    if isinstance(bot_scores, Mapping):
        if isinstance(bot_scores.get("dimensions"), Mapping):
            sources.append(bot_scores["dimensions"])
        elif isinstance(bot_scores.get("dims"), Mapping):
            sources.append(bot_scores["dims"])
        sources.append(bot_scores)

    for src in sources:
        for key in list(ALL_DIMS) + list(D11A_SUBANCHORS):
            if key in src and key not in out:
                v = src[key]
                if isinstance(v, Mapping):
                    for sk in ("effective_score", "final_score", "score"):
                        fv = _as_float(v.get(sk))
                        if fv is not None:
                            out[key] = fv
                            break
                    if key == "D11A" and isinstance(v.get("subanchors"), Mapping):
                        for sub in D11A_SUBANCHORS:
                            se = v["subanchors"].get(sub)
                            if isinstance(se, Mapping):
                                fsv = _as_float(se.get("effective_score") if "effective_score" in se else se.get("score"))
                                if fsv is not None and sub not in out:
                                    out[sub] = fsv
                            else:
                                fsv = _as_float(se)
                                if fsv is not None and sub not in out:
                                    out[sub] = fsv
                else:
                    fv = _as_float(v)
                    if fv is not None:
                        out[key] = fv
    return out


def _extract_human_dim_scores(
    calibration_data: Mapping[str, Any],
    cal_eval: Mapping[str, Any],
) -> Dict[str, float]:
    """Aggregate human scores for D11A subanchors (via cal_eval) and subjective/other dims."""
    human_scores: Dict[str, float] = {}
    for sub, val in (cal_eval.get("subanchor_scores") or {}).items():
        fv = _as_float(val)
        if fv is not None:
            human_scores[sub] = fv

    # Compute D11A weighted mean from A1-A6 human scores if all present
    sub_weights = {"A1": 20, "A2": 20, "A3": 20, "A4": 15, "A5": 10, "A6": 15}
    w_sum = 0.0
    w_tot = 0
    for sub, w in sub_weights.items():
        if sub in human_scores:
            w_sum += human_scores[sub] * w
            w_tot += w
    if w_tot > 0:
        human_scores["D11A"] = w_sum / w_tot

    # Also aggregate per-dimension human scores from records (owner priority, deduplicated)
    records = calibration_data.get("records")
    if isinstance(records, list):
        owner_by_dim: Dict[str, List[float]] = {}
        human_by_dim: Dict[str, Dict[str, float]] = {}
        for rec in records:
            if not isinstance(rec, Mapping):
                continue
            reviewer = str(rec.get("reviewer") or "").strip()
            rtype = str(rec.get("reviewer_type") or "").strip().lower()
            if not reviewer or rtype not in ("owner", "human"):
                continue
            dims_in_rec = rec.get("dimensions") if isinstance(rec.get("dimensions"), Mapping) else {}
            for dim in ALL_DIMS:
                raw_d = dims_in_rec.get(dim) if dim in dims_in_rec else rec.get(dim)
                val = (
                    _as_float(raw_d.get("human_score") if "human_score" in raw_d else raw_d.get("score"))
                    if isinstance(raw_d, Mapping)
                    else _as_float(raw_d)
                )
                if val is None:
                    continue
                if rtype == "owner":
                    owner_by_dim.setdefault(dim, []).append(val)
                else:
                    human_by_dim.setdefault(dim, {}).setdefault(reviewer, val)

        for dim in ALL_DIMS:
            if dim in owner_by_dim:
                human_scores[dim] = sum(owner_by_dim[dim]) / len(owner_by_dim[dim])
            elif dim in human_by_dim and dim not in human_scores:
                vals = list(human_by_dim[dim].values())
                if vals:
                    human_scores[dim] = sum(vals) / len(vals)

    # Top-level `human_dimensions` override if present
    if isinstance(calibration_data.get("human_dimensions"), Mapping):
        for dim, raw_v in calibration_data["human_dimensions"].items():
            fv = _as_float(raw_v.get("score") if isinstance(raw_v, Mapping) else raw_v)
            if fv is not None and str(dim) not in human_scores:
                human_scores[str(dim)] = fv

    return human_scores


def analyze_calibration(
    calibration_data: Mapping[str, Any],
    *,
    bot_scores: Optional[Mapping[str, Any]] = None,
    min_reviewers: int = 3,
) -> Dict[str, Any]:
    """Analyze 3-layer human calibration and generate >=1.0 divergence anchor adjustment advice."""
    layer1 = _parse_four_questions(calibration_data)
    layer2 = _parse_minipxi(calibration_data)
    cal_eval = evaluate_human_calibration(calibration_data, min_reviewers=min_reviewers)
    human_scores = _extract_human_dim_scores(calibration_data, cal_eval)
    bot_map = _extract_bot_score_map(calibration_data, bot_scores)

    comparisons: Dict[str, Dict[str, Any]] = {}
    anchor_adjustments: List[Dict[str, Any]] = []

    for key in list(ALL_DIMS) + list(D11A_SUBANCHORS):
        h_s = human_scores.get(key)
        b_s = bot_map.get(key)
        if h_s is None and b_s is None:
            continue
        delta = (h_s - b_s) if (h_s is not None and b_s is not None) else None
        abs_delta = abs(delta) if delta is not None else None
        needs_adj = bool(abs_delta is not None and abs_delta + 1e-9 >= 1.0)
        comparisons[key] = {
            "bot_score": round_half_up(b_s, 2),
            "human_score": round_half_up(h_s, 2),
            "delta": round_half_up(delta, 2),
            "needs_anchor_adjustment": needs_adj,
        }
        if needs_adj and delta is not None and b_s is not None and h_s is not None:
            direction = "偏严（Bot 低估真人感受）" if delta > 0 else "偏松（Bot 高估真人感受）"
            anchor_adjustments.append(
                {
                    "dimension": key,
                    "bot_score": round_half_up(b_s, 2),
                    "human_score": round_half_up(h_s, 2),
                    "delta": round_half_up(delta, 2),
                    "abs_delta": round_half_up(abs_delta, 2),
                    "direction": direction,
                    "recommendation": (
                        f"维度 {key} 绝对偏差 {abs_delta:.2f} >= 1.0（{direction}）："
                        "本轮以真人分为准，并复核对应锚点档位与代理指标，变更须记录至口径变更台账。"
                    ),
                }
            )

    subjective_summary = {
        d: comparisons.get(d, {"bot_score": round_half_up(bot_map.get(d), 2), "human_score": round_half_up(human_scores.get(d), 2), "delta": None, "needs_anchor_adjustment": False})
        for d in SUBJECTIVE_DIMS
    }

    return {
        "layer1_four_questions": layer1,
        "layer2_minipxi": layer2,
        "layer3_d11a_and_subjective": {
            "calibration_valid": cal_eval["valid"],
            "has_owner": cal_eval["has_owner"],
            "qualifying_round": cal_eval["qualifying_round"],
            "owner_reviewers": cal_eval["owner_reviewers"],
            "human_reviewers": cal_eval["human_reviewers"],
            "min_reviewers": cal_eval["min_reviewers"],
            "reason": cal_eval["reason"],
            "human_scores": {k: round_half_up(v, 2) for k, v in human_scores.items()},
            "subjective_summary": subjective_summary,
        },
        "comparisons": comparisons,
        "anchor_adjustment_suggestions": anchor_adjustments,
    }


def write_calibration_csv(analysis: Mapping[str, Any], out_csv_path: PathLike) -> Path:
    """Write standardized UTF-8 (no BOM) + LF calibration.csv."""
    target = Path(out_csv_path)
    target.parent.mkdir(parents=True, exist_ok=True)

    rows: List[List[str]] = [
        ["layer", "item_id", "label", "bot_score", "human_score", "delta", "status", "note"]
    ]

    # Layer 1: four mandatory questions
    l1 = analysis.get("layer1_four_questions", {})
    l1_ans = l1.get("answers", {})
    for key, qid, zh_label in FOUR_QUESTIONS_SPEC:
        ans = l1_ans.get(key)
        rows.append(
            [
                "layer1_four_questions",
                qid,
                f"{key} ({zh_label})",
                "",
                "",
                "",
                "answered" if ans is not None else "incomplete",
                str(ans) if ans is not None else "未作答（严禁 AI 代填）",
            ]
        )

    # Layer 2: miniPXI 11 constructs
    l2 = analysis.get("layer2_minipxi", {})
    constructs = l2.get("constructs", {})
    for cid, en, zh in MINIPXI_CONSTRUCTS:
        c_obj = constructs.get(cid, {})
        mean_v = c_obj.get("mean")
        n_v = c_obj.get("n", 0)
        rows.append(
            [
                "layer2_minipxi",
                cid,
                f"{en} / {zh}",
                "",
                f"{mean_v:.2f}" if mean_v is not None else "",
                "",
                str(c_obj.get("status") or "untested"),
                f"n={n_v}, scale=-3..+3",
            ]
        )

    # Layer 3: D11A subanchors & dimensions comparison
    comps = analysis.get("comparisons", {})
    for key in list(ALL_DIMS) + list(D11A_SUBANCHORS):
        if key not in comps:
            continue
        c = comps[key]
        b_s = c.get("bot_score")
        h_s = c.get("human_score")
        d_s = c.get("delta")
        adj = bool(c.get("needs_anchor_adjustment"))
        rows.append(
            [
                "layer3_scores",
                key,
                key,
                f"{b_s:.2f}" if b_s is not None else "",
                f"{h_s:.2f}" if h_s is not None else "",
                f"{d_s:+.2f}" if d_s is not None else "",
                "adjust_anchor" if adj else "aligned",
                "绝对偏差 >= 1.0，建议核查并调整锚点" if adj else "",
            ]
        )

    with target.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerows(rows)

    return target
