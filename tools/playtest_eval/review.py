"""Blind independent review packer and conservative min-merge engine.

Implements:
- `pack_review(...)`: strips primary scores, severities, and recommendations to build
  an anonymous review pack with `findings_facts`, `review_template`, and `review_instructions`.
- `merge_review(...)`: enforces citation requirement (uncited -> None/untested), takes
  element-wise minimum `min(primary, review)` (NEVER averages), enforces caps, and flags
  `disputed=True` when mean delta > 0.3 or any item delta > 1.0.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
import re
from typing import AbstractSet, Any, Dict, List, Mapping, Optional, Sequence, Tuple, Union

from .config_loader import load_json_or_yaml
from .metrics import RunsInput, load_runs
from .schema import (
    ALL_DIMS,
    BOT_ONLY_CEILING,
    BOT_SUBJECTIVE_CAP,
    D11A_SUB_WEIGHTS,
    D11A_SUBANCHORS,
    EVIDENCE_CAPS,
    MISSING_SUBMETRIC_CAPS,
    REVIEW_DELTA_ITEM_MAX,
    REVIEW_DELTA_MEAN_MAX,
    SCORING_VERSION_SCHEME_A,
    SUBJECTIVE_DIMS,
    get_core_dims,
    load_rules_json,
    round_half_up,
)
from .scorer import compute_weighted_scores, evaluate_human_calibration

_STRIP_KEYS = frozenset(
    {
        "score",
        "raw_score",
        "effective_score",
        "final_score",
        "primary_score",
        "primary",
        "weighted",
        "group_scores",
        "legacy_equal_avg",
        "severity",
        "type",
        "status",
        "confidence",
        "evidence_status",
        "route_bucket",
        "blocking",
        "priority",
        "priority_score",
        "rank",
        "change",
        "alternatives",
        "suggestion",
        "suggestions",
        "recommendation",
        "recommendations",
        "expected_gain",
        "verdict",
        "owner_tool",
        "whatif",
    }
)

_RUN_TELEMETRY_PRESERVE_KEYS = frozenset(
    {
        "score",
        "final_score",
        "rank",
        "status",
        "type",
    }
)

_RUN_STRIP_KEYS = _STRIP_KEYS - _RUN_TELEMETRY_PRESERVE_KEYS

_STRUCTURED_ATTACHMENT_EXTS = frozenset({".json", ".yaml", ".yml"})

_FINDING_FACT_FIELDS = (
    "id",
    "location",
    "fact",
    "evidence",
    "dimensions",
    "submetrics",
    "counter_evidence",
)

_CITATION_RE = re.compile(
    r"("
    r"[\w./\\-]+\.(?:png|jpe?g|webp|gif|svg|webm|mp4|mov|json|jsonl|ya?ml|csv|log|md|txt|wav|mp3|ogg|pdf)"
    r"|[\w./\\-]+#[\w.-]+"
    r"|(?:shots|rec|recordings|clips|runs|logs|templates|evidence|platform|videos|captures|frames)/[\w./-]+"
    r"|\bF-[A-Z0-9-]+\b"
    r"|\bF\d{2,4}\b"
    r"|\b(?:run|session|trial)[-_][a-z0-9]+(?:[-_][a-z0-9]+)*\b"
    r"|\b[a-z]+-[a-z0-9]+-\d{2,}\b"
    r"|\b\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?\b"
    r"|(?:t=|@)\d+(?:\.\d+)?s\b"
    r"|\b(?:frame|line)\s*#?\d+\b"
    r")",
    re.IGNORECASE,
)

_BARE_EVIDENCE_LEVEL_RE = re.compile(r"^\s*E[0-3]\s*$", re.IGNORECASE)

_LEAK_SCAN_FIELDS = ("fact", "evidence", "counter_evidence")

_LEAK_RULES: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    (
        "泄分",
        re.compile(
            r"(主评|(?:扣至|压至|评为|封顶至?)\s*\d+(?:\.\d+)?\s*分|"
            r"(?:primary[_\s-]*score|effective[_\s-]*score|weighted[_\s-]*score)\s*[:=]\s*\d)",
            re.IGNORECASE,
        ),
    ),
    (
        "泄级",
        re.compile(r"(?<![A-Za-z0-9_-])(?:P0|P1|P2)(?![A-Za-z0-9_-])"),
    ),
    (
        "源码行号",
        re.compile(r"(?<![A-Za-z0-9_])[\w./\\-]+\.(?:js|mjs|ts|py|cs|gd)(?:#L?|:)\d+\b", re.IGNORECASE),
    ),
)


def _iter_text_values(val: Any) -> List[str]:
    if isinstance(val, str):
        return [val] if val.strip() else []
    if isinstance(val, Mapping):
        out: List[str] = []
        for v in val.values():
            out.extend(_iter_text_values(v))
        return out
    if isinstance(val, Sequence) and not isinstance(val, (str, bytes)):
        out = []
        for item in val:
            out.extend(_iter_text_values(item))
        return out
    return []


def _iter_text_leaves(val: Any, path: str = "") -> List[Tuple[str, str]]:
    if isinstance(val, str):
        return [(path, val)] if val.strip() else []
    if isinstance(val, Mapping):
        out: List[Tuple[str, str]] = []
        for k, v in val.items():
            key_s = str(k)
            child = f"{path}.{key_s}" if path else key_s
            out.extend(_iter_text_leaves(v, child))
        return out
    if isinstance(val, Sequence) and not isinstance(val, (str, bytes)):
        out = []
        for idx, item in enumerate(val):
            child = f"{path}[{idx}]" if path else f"[{idx}]"
            out.extend(_iter_text_leaves(item, child))
        return out
    return []


def _scan_findings_facts_leaks(findings_facts: Sequence[Mapping[str, Any]]) -> List[str]:
    """Detect primary score, severity label, or source file:line leaks inside findings_facts."""
    warnings: List[str] = []
    for entry in findings_facts:
        fid = str(entry.get("id") or "F???")
        for field_name in _LEAK_SCAN_FIELDS:
            if field_name not in entry:
                continue
            for text in _iter_text_values(entry[field_name]):
                for category, pattern in _LEAK_RULES:
                    matches = list(dict.fromkeys(m.group(0) for m in pattern.finditer(text)))
                    if matches:
                        joined_hits = ", ".join(matches)
                        warnings.append(
                            f"[{fid}.{field_name}] 疑似{category}（命中：{joined_hits}）："
                            "findings_facts 严禁泄露主评分数、问题级别或源码行号"
                        )
    return warnings


def _scan_evidence_facts_leaks(evidence_facts: Mapping[str, Any]) -> List[str]:
    """Detect primary score, severity label, or source file:line leaks inside evidence_facts."""
    warnings: List[str] = []
    for path, text in _iter_text_leaves(evidence_facts):
        label = f"evidence_facts.{path}" if path else "evidence_facts"
        for category, pattern in _LEAK_RULES:
            matches = list(dict.fromkeys(m.group(0) for m in pattern.finditer(text)))
            if matches:
                joined_hits = ", ".join(matches)
                warnings.append(
                    f"[{label}] 疑似{category}（命中：{joined_hits}）："
                    "evidence_facts 严禁泄露主评分数、问题级别或源码行号"
                )
    return warnings


def _scan_structured_attachment_leaks(
    structured_attachments: Sequence[Tuple[str, Any]],
) -> List[str]:
    """Detect primary score, severity label, or source file:line leaks inside sanitized structured attachments."""
    warnings: List[str] = []
    for att_name, payload in structured_attachments:
        for _path, text in _iter_text_leaves(payload):
            for category, pattern in _LEAK_RULES:
                matches = list(dict.fromkeys(m.group(0) for m in pattern.finditer(text)))
                if matches:
                    joined_hits = ", ".join(matches)
                    warnings.append(
                        f"[attachment:{att_name}] 疑似{category}（命中：{joined_hits}）："
                        "结构化附件严禁泄露主评分数、问题级别或源码行号"
                    )
    return warnings


def _is_valid_citation_text(text: str) -> bool:
    """Return True only when text contains a concrete verifiable citation (not bare E0-E3)."""
    s = text.strip()
    if not s or _BARE_EVIDENCE_LEVEL_RE.match(s):
        return False
    return bool(_CITATION_RE.search(s))


def _as_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    return None


def _strip_primary_fields(obj: Any, strip_keys: AbstractSet[str] = _STRIP_KEYS) -> Any:
    if isinstance(obj, Mapping):
        cleaned: Dict[str, Any] = {}
        for k, v in obj.items():
            if str(k) in strip_keys:
                continue
            cleaned[str(k)] = _strip_primary_fields(v, strip_keys=strip_keys)
        return cleaned
    if isinstance(obj, list):
        return [_strip_primary_fields(item, strip_keys=strip_keys) for item in obj]
    return copy.deepcopy(obj)


def _extract_findings_items(findings: Any) -> List[Mapping[str, Any]]:
    if findings is None:
        return []
    if isinstance(findings, Mapping) and isinstance(findings.get("items"), list):
        return [item for item in findings["items"] if isinstance(item, Mapping)]
    if isinstance(findings, Sequence) and not isinstance(findings, (str, bytes)):
        return [item for item in findings if isinstance(item, Mapping)]
    return []


def has_valid_citation(entry: Mapping[str, Any]) -> bool:
    """Return True if a review dimension entry cites a concrete evidence file, run ID, timestamp, or finding ID."""
    for key in ("citation", "reference", "evidence"):
        val = entry.get(key)
        if isinstance(val, str) and _is_valid_citation_text(val):
            return True
        if isinstance(val, Sequence) and not isinstance(val, (str, bytes)):
            if any(isinstance(x, str) and _is_valid_citation_text(x) for x in val):
                return True
    reason = entry.get("reason")
    if isinstance(reason, str) and _is_valid_citation_text(reason):
        return True
    return False


def pack_review(
    runs: RunsInput,
    config: Optional[Mapping[str, Any]],
    anchors: Optional[Mapping[str, Any]],
    evidence: Optional[Mapping[str, Any]] = None,
    platform: Optional[Mapping[str, Any]] = None,
    findings: Optional[Any] = None,
    attachments: Optional[Sequence[Union[str, Path]]] = None,
    out_dir: Optional[Union[str, Path]] = None,
) -> Dict[str, Any]:
    """Build a blind independent review pack with primary scores/severities/suggestions stripped."""
    loaded_runs = load_runs(runs) if runs is not None else []
    sanitized_runs = [_strip_primary_fields(r, strip_keys=_RUN_STRIP_KEYS) for r in loaded_runs]

    sanitized_config = _strip_primary_fields(config or {})
    sanitized_anchors = copy.deepcopy(dict(anchors)) if isinstance(anchors, Mapping) else {}

    evidence_facts: Dict[str, Any] = {}
    if isinstance(evidence, Mapping):
        for k, v in evidence.items():
            # Strip any primary dimension scores stored under evidence.dimensions
            if k in ("dimensions", "primary", "scores", "result"):
                continue
            evidence_facts[k] = _strip_primary_fields(v)

    platform_facts = _strip_primary_fields(platform) if isinstance(platform, Mapping) else None

    attachments_manifest: List[Dict[str, Any]] = []
    structured_attachments: List[Tuple[str, Any]] = []
    if attachments:
        used_names: set[str] = set()
        att_root = (Path(out_dir) / "attachments") if out_dir is not None else None
        if att_root is not None:
            att_root.mkdir(parents=True, exist_ok=True)
        for raw_att in attachments:
            src_path = Path(raw_att)
            if not src_path.exists() or not src_path.is_file():
                raise FileNotFoundError(f"Attachment file not found: {src_path}")
            base_name = src_path.name
            target_name = base_name
            if target_name in used_names:
                stem = src_path.stem
                suffix = src_path.suffix
                idx = 2
                while f"{stem}_{idx}{suffix}" in used_names:
                    idx += 1
                target_name = f"{stem}_{idx}{suffix}"
            used_names.add(target_name)
            is_structured = src_path.suffix.lower() in _STRUCTURED_ATTACHMENT_EXTS
            sanitized_att: Any = None
            if is_structured:
                parsed = load_json_or_yaml(src_path)
                sanitized_att = _strip_primary_fields(parsed)
                structured_attachments.append((target_name, sanitized_att))
            if att_root is not None:
                dest_path = att_root / target_name
                if is_structured:
                    text = json.dumps(sanitized_att, ensure_ascii=False, indent=2) + "\n"
                    with dest_path.open("w", encoding="utf-8", newline="\n") as fh:
                        fh.write(text)
                else:
                    dest_path.write_bytes(src_path.read_bytes())
            attachments_manifest.append(
                {
                    "name": target_name,
                    "rel_path": f"attachments/{target_name}",
                    "sanitized": is_structured,
                }
            )

    findings_facts: List[Dict[str, Any]] = []
    findings_opinion_template: Dict[str, Dict[str, str]] = {}
    for item in _extract_findings_items(findings):
        fact_entry: Dict[str, Any] = {}
        for field in _FINDING_FACT_FIELDS:
            if field in item:
                fact_entry[field] = copy.deepcopy(item[field])
        fid = str(fact_entry.get("id") or f"F{len(findings_facts) + 1:03d}")
        fact_entry["id"] = fid
        findings_facts.append(fact_entry)
        findings_opinion_template[fid] = {
            "opinion": "",
            "evidence": "",
            "counter": "",
        }

    dim_template: Dict[str, Any] = {}
    for dim in ALL_DIMS:
        if dim == "D11A":
            dim_template[dim] = {
                "score": None,
                "citation": "",
                "reason": "",
                "subanchors": {
                    sub: {"score": None, "citation": "", "reason": ""}
                    for sub in D11A_SUBANCHORS
                },
            }
        else:
            dim_template[dim] = {
                "score": None,
                "citation": "",
                "reason": "",
            }

    review_template: Dict[str, Any] = {
        "blind": True,
        "verdict_text": "",
        "findings_opinion": findings_opinion_template,
        "pairwise": {},
        "dimensions": dim_template,
    }

    review_instructions = (
        "# 独立盲评说明（v2.1 美术优先）\n\n"
        "1. **盲评隔离**：本复评包已剥离主评分数、问题级别（P0/P1/P2/B/L）与改进建议，仅保留原始局日志、指标、锚点与事实证据。\n"
        "2. **先文字、后分数**：先在 `verdict_text` 中写出不带分数的总体判断（好玩 / 勉强 / 不好玩），并列明最强正证据与最强负证据。\n"
        "3. **强制引证**：每个维度的评分必须在 `citation` 或 `reason` 中明确引用证据包内的文件名、局号或截图名；无引证的评分在合并时按 `null`（未测）处理。\n"
        "4. **D11A 六子锚点**：请分别对 A1–A6（20/20/20/15/10/15）逐项引证打分。\n"
        "5. **发现事实复核**：对 `findings_facts` 每条事实在 `findings_opinion` 中给出 `agree` / `disagree` / `insufficient_evidence`；若不同意须写明反证。\n"
        "6. **保守合并规则**：主评与复评逐维取较低分 `min(primary, review)`，绝不取平均；若均值差 > 0.3 或任一单项差 > 1.0，将标记 `disputed=True` 并阻断放行，须针对争议点补测。\n"
    )

    leak_warnings = (
        _scan_findings_facts_leaks(findings_facts)
        + _scan_evidence_facts_leaks(evidence_facts)
        + _scan_structured_attachment_leaks(structured_attachments)
    )

    return {
        "blind": True,
        "runs": sanitized_runs,
        "config": sanitized_config,
        "anchors": sanitized_anchors,
        "evidence_facts": evidence_facts,
        "platform_facts": platform_facts,
        "findings_facts": findings_facts,
        "attachments": attachments_manifest,
        "leak_warnings": leak_warnings,
        "review_template": review_template,
        "review_instructions": review_instructions,
    }


def _extract_dim_map(doc: Mapping[str, Any]) -> Mapping[str, Any]:
    for key in ("dimensions", "dims"):
        val = doc.get(key)
        if isinstance(val, Mapping):
            return val
    return doc


def _extract_score_from_primary(entry: Any) -> Tuple[Optional[float], Optional[str], Dict[str, Any]]:
    if isinstance(entry, Mapping):
        score = None
        for k in ("effective_score", "final_score", "score", "primary"):
            s = _as_float(entry.get(k))
            if s is not None:
                score = s
                break
        ev = entry.get("evidence_level") or entry.get("evidence")
        ev_str = str(ev).upper() if isinstance(ev, str) and ev.strip() else None
        return score, ev_str, dict(entry)
    return _as_float(entry), None, {}


def _extract_score_from_review(
    entry: Any,
    require_citations: bool,
) -> Tuple[Optional[float], bool, str, Optional[str]]:
    """Return (score_or_none, citation_missing, reason_text, citation_text)."""
    if entry is None:
        return None, False, "", None
    if isinstance(entry, Mapping):
        raw_s = None
        for k in ("score", "review", "effective_score"):
            s = _as_float(entry.get(k))
            if s is not None:
                raw_s = s
                break
        reason = str(entry.get("reason") or "")
        citation = str(entry.get("citation") or entry.get("reference") or "").strip() or None
        if raw_s is None:
            return None, False, reason, citation
        if require_citations and not has_valid_citation(entry):
            return None, True, reason, citation
        return raw_s, False, reason, citation

    # Raw numeric without wrapper mapping cannot carry a citation
    raw_s = _as_float(entry)
    if raw_s is None:
        return None, False, "", None
    if require_citations:
        return None, True, "", None
    return raw_s, False, "", None


def merge_review(
    primary: Mapping[str, Any],
    review: Mapping[str, Any],
    config: Optional[Mapping[str, Any]] = None,
    calibration: Optional[Any] = None,
    require_citations: bool = True,
) -> Dict[str, Any]:
    """Merge primary and independent review scores using conservative element-wise min.

    Rules:
    - Uncited review entries (when `require_citations=True`) become `None` (untested).
    - Element-wise `min(primary, review)` — NEVER averages.
    - Enforces evidence cap & Bot subjective cap (unless valid calibration unlocks).
    - Flags `disputed=True` if mean delta > 0.3 or any item delta > 1.0, listing `disputes[]`.
    """
    cfg = config if isinstance(config, Mapping) else {}
    gate_cfg = cfg.get("gate") if isinstance(cfg.get("gate"), Mapping) else {}
    rules = load_rules_json()

    cfg_rd = cfg.get("review_delta") if isinstance(cfg.get("review_delta"), Mapping) else {}
    gate_rd = gate_cfg.get("review_delta") if isinstance(gate_cfg.get("review_delta"), Mapping) else {}

    def _pick_delta_limit(rd_key: str, flat_key: str, default_val: float) -> float:
        for cand in (
            gate_rd.get(rd_key),
            cfg_rd.get(rd_key),
            gate_cfg.get(flat_key),
            cfg.get(flat_key),
            rules.get("review_delta", {}).get(rd_key),
        ):
            fv = _as_float(cand)
            if fv is not None:
                return fv
        return float(default_val)

    # Strictly read review delta thresholds from project/platform config or rules (NEVER from review.json)
    mean_max = _pick_delta_limit("mean_max", "mean_delta_max", REVIEW_DELTA_MEAN_MAX)
    item_max = _pick_delta_limit("item_max", "item_delta_max", REVIEW_DELTA_ITEM_MAX)

    min_reviewers = int(gate_cfg.get("human_calibration_min_reviewers", 3))
    target_round = next(
        (
            str(r).strip()
            for r in (primary.get("round"), review.get("round"), cfg.get("round"))
            if isinstance(r, str) and r.strip()
        ),
        None,
    )
    cal_input = calibration if calibration is not None else primary.get("calibration")
    cal_info = evaluate_human_calibration(cal_input, min_reviewers=min_reviewers, target_round=target_round)
    calibrated = bool(cal_info["valid"])
    dim_unlocks = cal_info.get("subjective_dim_unlocks") if isinstance(cal_info.get("subjective_dim_unlocks"), Mapping) else {}

    p_dims = _extract_dim_map(primary)
    r_dims = _extract_dim_map(review)

    scoring_version = str(
        primary.get("scoring_version") or cfg.get("scoring_version") or SCORING_VERSION_SCHEME_A
    )
    genre = primary.get("genre") or cfg.get("genre")

    not_applicable: List[str] = list(primary.get("not_applicable") or [])
    if isinstance(gate_cfg.get("not_applicable"), Sequence) and not isinstance(gate_cfg.get("not_applicable"), str):
        for d in gate_cfg["not_applicable"]:
            if str(d) not in not_applicable:
                not_applicable.append(str(d))

    # Determine which dimensions to process
    dim_keys: List[str] = list(ALL_DIMS)
    for k in list(p_dims.keys()) + list(r_dims.keys()):
        if str(k) not in dim_keys and str(k).startswith("D"):
            dim_keys.append(str(k))

    merged_dims: Dict[str, Dict[str, Any]] = {}
    disputes: List[Dict[str, Any]] = []
    citation_missing_dims: List[str] = []

    compared_primary: List[float] = []
    compared_review: List[float] = []
    compared_abs_deltas: List[float] = []
    max_item_delta = 0.0

    for dim in dim_keys:
        p_raw_entry = p_dims.get(dim)
        r_raw_entry = r_dims.get(dim)

        p_score, ev_lvl, p_meta = _extract_score_from_primary(p_raw_entry)
        r_score, cite_missing, r_reason, r_cite = _extract_score_from_review(
            r_raw_entry, require_citations=require_citations
        )

        notes: List[str] = []
        cap_reasons: List[str] = list(p_meta.get("cap_reasons") or [])

        if cite_missing:
            citation_missing_dims.append(dim)
            notes.append("复评理由未引证，按未测（None）处理")

        # Handle D11A subanchors if present in either primary or review
        merged_subanchors: Optional[Dict[str, Dict[str, Any]]] = None
        if dim == "D11A":
            p_subs = p_meta.get("subanchors") if isinstance(p_meta.get("subanchors"), Mapping) else {}
            r_subs = (
                r_raw_entry.get("subanchors")
                if isinstance(r_raw_entry, Mapping) and isinstance(r_raw_entry.get("subanchors"), Mapping)
                else {}
            )
            if p_subs or r_subs:
                merged_subanchors = {}
                for sub in D11A_SUBANCHORS:
                    ps, p_sub_ev, _ = _extract_score_from_primary(p_subs.get(sub))
                    rs, s_cite_miss, _, s_cite = _extract_score_from_review(
                        r_subs.get(sub), require_citations=require_citations
                    )
                    if s_cite_miss:
                        citation_missing_dims.append(f"D11A.{sub}")
                    if ps is not None and rs is not None:
                        ms: Optional[float] = min(ps, rs)
                        s_delta = abs(ps - rs)
                        if s_delta > item_max + 1e-9:
                            disputes.append(
                                {
                                    "dimension": f"D11A.{sub}",
                                    "primary": round_half_up(ps, 2),
                                    "review": round_half_up(rs, 2),
                                    "delta": round_half_up(s_delta, 2),
                                    "reason": f"单项差 {s_delta:.2f} > {item_max:.2f}",
                                }
                            )
                    else:
                        ms = None
                    if ms is not None and p_sub_ev is not None:
                        if p_sub_ev == "E0":
                            ms = None
                        elif p_sub_ev in EVIDENCE_CAPS and EVIDENCE_CAPS[p_sub_ev] is not None:
                            ms = min(ms, float(EVIDENCE_CAPS[p_sub_ev]))
                    merged_subanchors[sub] = {
                        "primary_score": ps,
                        "review_score": rs,
                        "effective_score": ms,
                        "evidence_level": p_sub_ev,
                        "citation_missing": s_cite_miss,
                        "citation": s_cite,
                    }

        # Conservative merge: strictly min(primary, review); if either is None -> None (untested)
        delta: Optional[float] = None
        if p_score is not None and r_score is not None:
            merged_score: Optional[float] = min(p_score, r_score)
            delta = abs(p_score - r_score)
            compared_primary.append(p_score)
            compared_review.append(r_score)
            compared_abs_deltas.append(delta)
            if delta > max_item_delta:
                max_item_delta = delta
            if delta > item_max + 1e-9:
                disputes.append(
                    {
                        "dimension": dim,
                        "primary": round_half_up(p_score, 2),
                        "review": round_half_up(r_score, 2),
                        "delta": round_half_up(delta, 2),
                        "reason": f"单项差 {delta:.2f} > {item_max:.2f}（绝不取平均，须补测）",
                    }
                )
        else:
            merged_score = None

        # P1-4: For D11A with merged A1-A6 subanchors, MUST recompute D11A conservatively from
        # the element-wise min subanchors (20/20/20/15/10/15), NEVER trust stale parent min alone!
        if dim == "D11A" and merged_subanchors is not None:
            sub_weights_map = rules.get("d11a_sub_weights", D11A_SUB_WEIGHTS)
            sub_w_sum = 0.0
            sub_w_measured = 0
            sub_missing: List[str] = []
            for sub in D11A_SUBANCHORS:
                sv = merged_subanchors[sub]["effective_score"]
                if sv is None:
                    sub_missing.append(sub)
                else:
                    w_sub = int(sub_weights_map.get(sub, D11A_SUB_WEIGHTS[sub]))
                    sub_w_sum += float(sv) * w_sub
                    sub_w_measured += w_sub
            if sub_w_measured == 0:
                merged_score = None
                cap_reasons.append("合并后 D11A 六子锚点 A1–A6 全部未测，D11A 按未测（None）处理")
            else:
                sub_synth = sub_w_sum / float(sub_w_measured)
                if sub_missing:
                    m_cap = float(MISSING_SUBMETRIC_CAPS["D11A"])
                    if sub_synth > m_cap:
                        sub_synth = m_cap
                    cap_reasons.append(
                        f"合并后 D11A 缺少子锚点 ({', '.join(sub_missing)})，按已测权重归一并封顶 {m_cap:.1f}"
                    )
                if merged_score is None:
                    merged_score = sub_synth
                elif sub_synth < merged_score:
                    merged_score = sub_synth

        # Enforce evidence cap & Bot subjective cap on merged score
        if merged_score is not None:
            if ev_lvl == "E0":
                merged_score = None
                cap_reasons.append("证据等级 E0 -> 未测")
            elif ev_lvl in EVIDENCE_CAPS and EVIDENCE_CAPS[ev_lvl] is not None:
                e_cap = float(EVIDENCE_CAPS[ev_lvl])
                if merged_score > e_cap:
                    merged_score = e_cap
                    cap_reasons.append(f"合并后受证据等级 {ev_lvl} 封顶 {e_cap:.1f}")
            if merged_score is not None and dim in SUBJECTIVE_DIMS and not bool(dim_unlocks.get(dim, False)):
                if merged_score > BOT_SUBJECTIVE_CAP:
                    merged_score = BOT_SUBJECTIVE_CAP
                    cap_reasons.append(f"主观维 {dim} 无真人校准，Bot 硬封顶 {BOT_SUBJECTIVE_CAP:.1f}")

        dim_entry: Dict[str, Any] = {
            "primary_score": p_score,
            "review_score": r_score,
            "effective_score": merged_score,
            "final_score": merged_score,
            "delta": round_half_up(delta, 2),
            "evidence_level": ev_lvl,
            "citation_missing": cite_missing,
            "review_citation": r_cite,
            "review_reason": r_reason,
            "cap_reasons": list(dict.fromkeys(cap_reasons)),
            "deduction_note": p_meta.get("deduction_note", ""),
            "notes": notes,
            "not_applicable": bool(p_meta.get("not_applicable", dim in not_applicable)),
        }
        if merged_subanchors is not None:
            dim_entry["subanchors"] = merged_subanchors
        merged_dims[dim] = dim_entry

    # Compute mean delta across compared dimensions
    if compared_primary and compared_review:
        p_mean = sum(compared_primary) / len(compared_primary)
        r_mean = sum(compared_review) / len(compared_review)
        mean_delta = abs(p_mean - r_mean)
        mean_abs_delta = sum(compared_abs_deltas) / len(compared_abs_deltas)
    else:
        p_mean = None
        r_mean = None
        mean_delta = 0.0
        mean_abs_delta = 0.0

    if mean_delta > mean_max + 1e-9:
        disputes.append(
            {
                "dimension": "MEAN",
                "primary": round_half_up(p_mean, 3),
                "review": round_half_up(r_mean, 3),
                "delta": round_half_up(mean_delta, 3),
                "reason": f"主复评均值差 {mean_delta:.3f} > {mean_max:.2f}（绝不取平均，须针对核心争议点补测）",
            }
        )

    disputed = len(disputes) > 0

    eff_map = {d: merged_dims[d]["effective_score"] for d in ALL_DIMS if d in merged_dims}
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
        "errors_under_normal_load": (
            int(primary["errors_under_normal_load"])
            if isinstance(primary.get("errors_under_normal_load"), (int, float))
            and not isinstance(primary.get("errors_under_normal_load"), bool)
            else None
        ),
        "require_citations": require_citations,
        "mean_delta_max": mean_max,
        "item_delta_max": item_max,
        "primary_mean": round_half_up(p_mean, 3),
        "review_mean": round_half_up(r_mean, 3),
        "mean_delta": round_half_up(mean_delta, 3),
        "mean_abs_delta": round_half_up(mean_abs_delta, 3),
        "max_item_delta": round_half_up(max_item_delta, 2),
        "disputed": disputed,
        "disputes": disputes,
        "citation_missing_dims": citation_missing_dims,
        "dimensions": merged_dims,
        "weighted": weighted,
        "group_scores": weighted["groups"],
        "legacy_equal_avg": weighted["legacy_equal_avg"],
        "not_applicable": weighted["not_applicable"],
        "verdict_text": str(review.get("verdict_text") or ""),
        "findings_opinion": copy.deepcopy(review.get("findings_opinion") or {}),
        "pairwise": copy.deepcopy(review.get("pairwise") or {}),
    }
    # Preserve & aggregate unresolved video redline findings across primary and review (B1)
    def _extract_video_findings(doc: Mapping[str, Any], default_round: Optional[str]) -> List[Dict[str, Any]]:
        collected: List[Dict[str, Any]] = []
        raw_list = doc.get("video_findings")
        if isinstance(raw_list, Sequence) and not isinstance(raw_list, (str, bytes)):
            for item in raw_list:
                if isinstance(item, Mapping):
                    collected.append(copy.deepcopy(dict(item)))
        ve = doc.get("video_eval")
        if isinstance(ve, Mapping):
            src_vid = str(ve.get("source_video") or "")
            for draft in (ve.get("findings_drafts") or []):
                if not isinstance(draft, Mapping):
                    continue
                entry = copy.deepcopy(dict(draft))
                if src_vid and not entry.get("source_video"):
                    entry["source_video"] = src_vid
                if default_round and not entry.get("round"):
                    entry["round"] = default_round
                collected.append(entry)
        return collected

    _VF_CLOSED_STATUSES = frozenset({"closed", "resolved", "fixed"})

    def _vf_status(entry: Mapping[str, Any]) -> str:
        return str(entry.get("status") or "active").strip().lower()

    def _vf_has_explicit_resolution(entry: Mapping[str, Any]) -> bool:
        if str(entry.get("verification") or "").strip().lower() == "resolved":
            return True
        resolved_by = str(entry.get("resolved_by") or "").strip()
        resolution_evidence = str(entry.get("resolution_evidence") or "").strip()
        return bool(resolved_by and resolution_evidence)

    def _merge_vf_status_conflict(existing: Dict[str, Any], incoming: Dict[str, Any]) -> Dict[str, Any]:
        """Order-independent conservative merge: any active mention wins; closure requires explicit resolution on every mention."""
        ex_closed = _vf_status(existing) in _VF_CLOSED_STATUSES
        in_closed = _vf_status(incoming) in _VF_CLOSED_STATUSES
        if not (ex_closed and in_closed):
            merged = copy.deepcopy(incoming if ex_closed else existing)
            merged["status"] = "active"
            if ex_closed != in_closed:
                merged["status_conflict"] = True
            return merged
        if _vf_has_explicit_resolution(existing) and _vf_has_explicit_resolution(incoming):
            merged = copy.deepcopy(existing)
            for res_key in ("resolved_by", "resolution_evidence"):
                if not str(merged.get(res_key) or "").strip() and str(incoming.get(res_key) or "").strip():
                    merged[res_key] = incoming[res_key]
            return merged
        merged = copy.deepcopy(existing)
        merged["status"] = "active"
        merged["closure_unverified"] = True
        return merged

    combined_video_findings: List[Dict[str, Any]] = []
    vf_index_by_key: Dict[Any, int] = {}
    for doc_src in (primary, review):
        if not isinstance(doc_src, Mapping):
            continue
        doc_round = str(doc_src.get("round") or target_round or "") or None
        for vf in _extract_video_findings(doc_src, doc_round):
            code = str(vf.get("code") or vf.get("id") or "VF-REDLINE")
            sev = str(vf.get("severity") or vf.get("type") or "").upper()
            src_key = str(vf.get("source_video") or vf.get("evidence_ref") or vf.get("round") or "")
            dedup_key = (src_key, code, sev)
            if dedup_key not in vf_index_by_key:
                vf_index_by_key[dedup_key] = len(combined_video_findings)
                combined_video_findings.append(vf)
            else:
                slot = vf_index_by_key[dedup_key]
                combined_video_findings[slot] = _merge_vf_status_conflict(combined_video_findings[slot], vf)

    preserved_video_eval = (
        copy.deepcopy(dict(primary["video_eval"]))
        if isinstance(primary.get("video_eval"), Mapping)
        else (
            copy.deepcopy(dict(review["video_eval"]))
            if isinstance(review.get("video_eval"), Mapping)
            else None
        )
    )
    if preserved_video_eval is not None:
        if combined_video_findings:
            preserved_video_eval["findings_drafts"] = copy.deepcopy(combined_video_findings)
            preserved_video_eval["blocking_redlines"] = [
                d
                for d in combined_video_findings
                if (d.get("blocking") or str(d.get("severity") or d.get("type") or "").upper() in ("P0", "B"))
                and not (_vf_status(d) in _VF_CLOSED_STATUSES and _vf_has_explicit_resolution(d))
            ]
            preserved_video_eval["passed"] = len(preserved_video_eval["blocking_redlines"]) == 0
        out_doc["video_eval"] = preserved_video_eval
    if combined_video_findings:
        out_doc["video_findings"] = combined_video_findings

    if target_round:
        out_doc["round"] = target_round
    return out_doc
