#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""v1.6 Multi-dimensional combat balance & difficulty-curve audit engine (B1-B6).

Pure Python 3.9+ standard library (zero third-party dependencies).
Extracts/consumes `summary.balance_telemetry` and evaluates:
  - B1: Layered kill granularity (fodder HTK/TTK, elite/boss pacing, sponge & trivial-oneshot guard)
  - B2: Weakpoint & skill breakpoint payoff (HTK reduction ratio, skilled vs novice weakpoint rate)
  - B3: Survivability tolerance & lethal fairness (mistakes_to_die, instant_melt, unfair_death_ratio)
  - B4: Sawtooth wave difficulty curve (wave_survival_curve & wave_hazard_spike_max)
  - B5: Tempo contrast & upgrade feel (tempo_contrast_ratio, inter_wave_relief, upgrade HTK gain)
  - B6: Numeric x Hit-feel 4-tier coupling (tier separation >=3 & hitstop_ms_per_s_p95 <=300ms)
"""

from __future__ import annotations

from html import escape
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, Union

from .metrics import compute_metrics, load_runs
from .schema import load_rules_json, normalize_genre, round_half_up, round_to_half

BALANCE_AUDIT_VERSION = "1.6"

B_DIM_META: Dict[str, Dict[str, str]] = {
    "B1": {"name": "分层击杀颗粒度", "scheme_a_dim": "D5"},
    "B2": {"name": "弱点与技巧断点", "scheme_a_dim": "D6"},
    "B3": {"name": "容错与致死公平", "scheme_a_dim": "D5"},
    "B4": {"name": "锯齿波次难度曲线", "scheme_a_dim": "D5"},
    "B5": {"name": "快慢节奏与升级体感", "scheme_a_dim": "D9"},
    "B6": {"name": "数值×打击感四档耦合", "scheme_a_dim": "D3"},
}

B_DIM_ORDER: Tuple[str, ...] = ("B1", "B2", "B3", "B4", "B5", "B6")

DEFAULT_TARGETS: Dict[str, Any] = {
    "applicable": True,
    "fodder_htk_band": [2, 5],
    "fodder_ttk_s_band": [0.8, 4.0],
    "sponge_htk_threshold": 10.0,
    "sponge_elite_ttk_s": 30.0,
    "weakpoint_htk_reduction_min": 0.25,
    "elite_htk_band": [6, 18],
    "elite_ttk_s_band": [4.0, 18.0],
    "boss_ttk_s_band": [35.0, 180.0],
    "mistakes_to_die_band": [3, 7],
    "instant_melt_max": 0.08,
    "wave_hazard_spike_max": 0.45,
    "tempo_contrast_min": 1.6,
    "inter_wave_relief_s_band": [2.5, 10.0],
    "upgrade_htk_improvement_min": 0.15,
    "hitfeel_min_tiers": 3,
    "hitstop_ms_per_s_p95_max": 300.0,
}


def _num(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        if math.isnan(val) or math.isinf(val):
            return None
        return float(val)
    return None


def _clamp_score(val: float) -> float:
    return max(1.0, min(5.0, float(round_to_half(val) or 1.0)))


def _resolve_metrics_and_telemetry(
    runs_or_metrics: Union[str, Path, Mapping[str, Any], Sequence[Mapping[str, Any]]],
    config: Optional[Mapping[str, Any]] = None,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Accept runs path/list, metrics dict, or raw balance_telemetry dict."""
    if isinstance(runs_or_metrics, (str, Path)):
        path = Path(runs_or_metrics)
        text = path.read_text(encoding="utf-8")
        stripped = text.lstrip()
        if stripped.startswith("{"):
            try:
                parsed = json.loads(text)
            except json.JSONDecodeError:
                parsed = None
            if isinstance(parsed, dict) and ("summary" in parsed or "balance_telemetry" in parsed or "fodder_htk_p50" in parsed):
                return _resolve_metrics_and_telemetry(parsed, config=config)
        runs = load_runs(path)
        metrics = compute_metrics(runs, config=config)
        return metrics, dict(metrics.get("summary", {}).get("balance_telemetry") or {})

    if isinstance(runs_or_metrics, Mapping):
        if isinstance(runs_or_metrics.get("summary"), Mapping):
            summary = dict(runs_or_metrics["summary"])
            bt = summary.get("balance_telemetry")
            if isinstance(bt, Mapping):
                return dict(runs_or_metrics), dict(bt)
            return dict(runs_or_metrics), {"available": False}
        if isinstance(runs_or_metrics.get("balance_telemetry"), Mapping):
            bt = dict(runs_or_metrics["balance_telemetry"])
            return {"summary": dict(runs_or_metrics)}, bt
        if "available" in runs_or_metrics or "fodder_htk_p50" in runs_or_metrics or "wave_hazard_spike_max" in runs_or_metrics:
            bt = dict(runs_or_metrics)
            if "available" not in bt:
                bt["available"] = True
            return {"summary": {"balance_telemetry": bt}}, bt
        return {"summary": dict(runs_or_metrics)}, {"available": False}

    runs = load_runs(runs_or_metrics)
    metrics = compute_metrics(runs, config=config)
    return metrics, dict(metrics.get("summary", {}).get("balance_telemetry") or {})


def _score_range_band(val: float, lo: float, hi: float, pad_lo: float, pad_hi: float) -> float:
    if lo <= val <= hi:
        return 5.0
    if val < lo:
        if val >= pad_lo:
            return 3.5
        return 2.0
    if val <= pad_hi:
        return 3.5
    return 2.0


def audit_balance(
    runs_or_metrics: Union[str, Path, Mapping[str, Any], Sequence[Mapping[str, Any]]],
    *,
    config: Optional[Mapping[str, Any]] = None,
    genre: Optional[str] = None,
    rules: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Compute B1-B6 balance & difficulty-curve scores, composite score, and pathologies."""
    cfg = config if isinstance(config, Mapping) else {}
    rules_doc = dict(rules) if isinstance(rules, Mapping) else load_rules_json()
    raw_genre = genre or cfg.get("genre") or "action"
    canon_genre = normalize_genre(str(raw_genre), default="action")

    genre_spec = (
        (rules_doc.get("genres") or {}).get(canon_genre, {})
        if isinstance(rules_doc.get("genres"), Mapping)
        else {}
    )
    raw_targets = genre_spec.get("balance_audit_targets") if isinstance(genre_spec, Mapping) else None
    targets = dict(DEFAULT_TARGETS)
    if isinstance(raw_targets, Mapping):
        targets.update(raw_targets)
    if isinstance(cfg.get("balance_audit_targets"), Mapping):
        targets.update(cfg["balance_audit_targets"])

    metrics_doc, bt = _resolve_metrics_and_telemetry(runs_or_metrics, config=cfg)
    summary = metrics_doc.get("summary") if isinstance(metrics_doc.get("summary"), Mapping) else {}

    if targets.get("applicable") is False:
        na_reason = str(targets.get("reason") or f"品类 `{canon_genre}` 默认不适用战斗数值与难度曲线审计")
        dims_na = {
            k: {
                "code": k,
                "name": B_DIM_META[k]["name"],
                "scheme_a_dim": B_DIM_META[k]["scheme_a_dim"],
                "score": None,
                "status": "not_applicable",
                "note": na_reason,
                "metrics": {},
            }
            for k in B_DIM_ORDER
        }
        return {
            "audit_version": BALANCE_AUDIT_VERSION,
            "genre": canon_genre,
            "applicable": False,
            "status": "not_applicable",
            "reason": na_reason,
            "composite_score": None,
            "dimensions": dims_na,
            "pathologies": [],
            "balance_telemetry": bt,
            "targets": targets,
        }

    if not bt.get("available"):
        dims_untested = {
            k: {
                "code": k,
                "name": B_DIM_META[k]["name"],
                "scheme_a_dim": B_DIM_META[k]["scheme_a_dim"],
                "score": None,
                "status": "untested",
                "note": "未采集到战斗数值遥测（balance_telemetry.available=False）",
                "metrics": {},
            }
            for k in B_DIM_ORDER
        }
        return {
            "audit_version": BALANCE_AUDIT_VERSION,
            "genre": canon_genre,
            "applicable": True,
            "status": "untested",
            "reason": "未提供 combat_telemetry / balance_telemetry 字段，六维记未测",
            "composite_score": None,
            "dimensions": dims_untested,
            "pathologies": [],
            "balance_telemetry": bt,
            "targets": targets,
        }

    pathologies: List[Dict[str, Any]] = []
    dims_out: Dict[str, Dict[str, Any]] = {}

    # --- B1: Layered Kill Granularity ---
    f_htk = _num(bt.get("fodder_htk_p50"))
    f_htk_p90 = _num(bt.get("fodder_htk_p90"))
    f_ttk = _num(bt.get("fodder_ttk_p50_s"))
    e_htk = _num(bt.get("elite_htk_p50"))
    e_ttk = _num(bt.get("elite_ttk_p50_s"))
    b_ttk = _num(bt.get("boss_ttk_p50_s"))
    sponge_r = _num(bt.get("sponge_encounter_ratio"))
    oneshot_r = _num(bt.get("trivial_oneshot_ratio"))

    htk_lo, htk_hi = float(targets["fodder_htk_band"][0]), float(targets["fodder_htk_band"][1])
    ttk_lo, ttk_hi = float(targets["fodder_ttk_s_band"][0]), float(targets["fodder_ttk_s_band"][1])
    sponge_thr = float(targets.get("sponge_htk_threshold", 10.0))
    sponge_elite_thr = float(targets.get("sponge_elite_ttk_s", 30.0))

    b1_parts: List[float] = []
    b1_notes: List[str] = []
    b1_cap: Optional[float] = None

    if f_htk is not None:
        if f_htk > sponge_thr:
            s_fh = 1.5
            b1_cap = min(b1_cap, 2.0) if b1_cap is not None else 2.0
            b1_notes.append(f"小怪 HTK P50={f_htk:.1f} > {sponge_thr:.0f}（海绵怪）")
        elif f_htk <= 1.0 + 1e-9 and htk_lo > 1.0:
            s_fh = 2.0
            b1_cap = min(b1_cap, 2.5) if b1_cap is not None else 2.5
            b1_notes.append(f"小怪非弱点 HTK P50={f_htk:.1f}（假一击必杀）")
        else:
            s_fh = _score_range_band(f_htk, htk_lo, htk_hi, max(1.0, htk_lo - 1.0), htk_hi + 3.0)
            b1_notes.append(f"小怪 HTK P50={f_htk:.1f}（目标 {htk_lo:.0f}–{htk_hi:.0f}）")
        b1_parts.append(s_fh)
    if f_ttk is not None:
        s_ft = _score_range_band(f_ttk, ttk_lo, ttk_hi, ttk_lo * 0.5, ttk_hi * 1.8)
        b1_parts.append(s_ft)
        b1_notes.append(f"小怪 TTK P50={f_ttk:.2f}s")
    if e_ttk is not None:
        e_lo, e_hi = float(targets["elite_ttk_s_band"][0]), float(targets["elite_ttk_s_band"][1])
        if e_ttk > sponge_elite_thr:
            b1_parts.append(1.5)
            b1_cap = min(b1_cap, 2.0) if b1_cap is not None else 2.0
            b1_notes.append(f"精英 TTK P50={e_ttk:.1f}s > {sponge_elite_thr:.0f}s（海绵精英）")
        else:
            b1_parts.append(_score_range_band(e_ttk, e_lo, e_hi, e_lo * 0.5, sponge_elite_thr))
            b1_notes.append(f"精英 TTK P50={e_ttk:.1f}s")
    elif e_htk is not None:
        eh_lo, eh_hi = float(targets["elite_htk_band"][0]), float(targets["elite_htk_band"][1])
        b1_parts.append(_score_range_band(e_htk, eh_lo, eh_hi, eh_lo * 0.6, eh_hi * 1.5))
    if b_ttk is not None:
        b_lo, b_hi = float(targets["boss_ttk_s_band"][0]), float(targets["boss_ttk_s_band"][1])
        b1_parts.append(_score_range_band(b_ttk, b_lo, b_hi, b_lo * 0.5, b_hi * 1.4))

    is_sponge = (
        (f_htk is not None and f_htk > sponge_thr)
        or (e_ttk is not None and e_ttk > sponge_elite_thr)
        or (sponge_r is not None and sponge_r >= 0.25)
    )
    if is_sponge:
        b1_cap = min(b1_cap, 2.0) if b1_cap is not None else 2.0
        pathologies.append(
            {
                "code": "sponge_enemy",
                "severity": "P0" if (f_htk is not None and f_htk > 12.0) else "P1",
                "dimension": "D5",
                "b_dim": "B1",
                "title": "海绵怪 / 刮痧数值膨胀（sponge_enemy）",
                "evidence": (
                    f"fodder_htk_p50={f_htk}, elite_ttk_p50_s={e_ttk}, "
                    f"sponge_encounter_ratio={sponge_r}"
                ),
                "bridge": "game-design-balance (balance-curve)",
                "prescription": (
                    f"将常规小怪 HTK 回调至 {htk_lo:.0f}–{htk_hi:.0f} 击（精英 TTK 控在 "
                    f"{targets['elite_ttk_s_band'][0]:.0f}–{targets['elite_ttk_s_band'][1]:.0f}s），"
                    "优先通过机制/走位提压而非单纯翻倍血量"
                ),
            }
        )

    is_oneshot = (
        (oneshot_r is not None and oneshot_r >= 0.60 and htk_lo > 1.0)
        or (f_htk is not None and f_htk <= 1.0 + 1e-9 and htk_lo > 1.0)
    )
    if is_oneshot:
        b1_cap = min(b1_cap, 2.5) if b1_cap is not None else 2.5
        pathologies.append(
            {
                "code": "trivial_oneshot",
                "severity": "P1",
                "dimension": "D5",
                "b_dim": "B1",
                "title": "假一击必杀 / 战斗颗粒度过薄（trivial_oneshot）",
                "evidence": f"fodder_htk_p50={f_htk}, trivial_oneshot_ratio={oneshot_r}",
                "bridge": "game-design-balance (balance-curve)",
                "prescription": (
                    f"提高基础小怪血量使非弱点普通击杀落在 {htk_lo:.0f}–{htk_hi:.0f} 击，"
                    "把一击必杀保留给弱点/蓄力重击/升级断点奖励"
                ),
            }
        )

    b1_score: Optional[float] = None
    if b1_parts:
        b1_score = _clamp_score(sum(b1_parts) / len(b1_parts))
        if b1_cap is not None:
            b1_score = min(b1_score, b1_cap)
    dims_out["B1"] = {
        "code": "B1",
        "name": B_DIM_META["B1"]["name"],
        "scheme_a_dim": "D5",
        "score": b1_score,
        "status": "evaluated" if b1_score is not None else "untested",
        "note": "；".join(b1_notes) or "未测",
        "metrics": {
            "fodder_htk_p50": f_htk,
            "fodder_htk_p90": f_htk_p90,
            "fodder_ttk_p50_s": f_ttk,
            "elite_htk_p50": e_htk,
            "elite_ttk_p50_s": e_ttk,
            "boss_ttk_p50_s": b_ttk,
            "sponge_encounter_ratio": sponge_r,
            "trivial_oneshot_ratio": oneshot_r,
        },
    }

    # --- B2: Weakpoint & Skill Breakpoint ---
    wp_red = _num(bt.get("weakpoint_htk_reduction_ratio"))
    wp_rate = _num(bt.get("weakpoint_hit_rate"))
    sk_wp = _num(bt.get("skilled_weakpoint_hit_rate"))
    nv_wp = _num(bt.get("novice_weakpoint_hit_rate"))
    wp_min = float(targets.get("weakpoint_htk_reduction_min", 0.25))

    b2_parts: List[float] = []
    b2_notes: List[str] = []
    b2_cap: Optional[float] = None
    if wp_red is not None:
        if wp_red <= 0.05:
            b2_parts.append(1.5)
            b2_cap = 2.0
            b2_notes.append(f"弱点 HTK 缩减={wp_red:.1%} ≤5%（无离散断点收益）")
            pathologies.append(
                {
                    "code": "dead_weakpoint",
                    "severity": "P1",
                    "dimension": "D6",
                    "b_dim": "B2",
                    "title": "弱点无离散收益 / 技巧断点失效（dead_weakpoint）",
                    "evidence": f"weakpoint_htk_reduction_ratio={wp_red:.4f} (<=0.05)",
                    "bridge": "game-design-balance (balance-curve)",
                    "prescription": (
                        f"调整弱点倍率使命中弱点至少减少 ≥{int(wp_min * 100)}% 击杀次数"
                        "（例如普通 4 击 → 弱点 2 击），确保瞄准/背刺/破盾形成真实离散断点"
                    ),
                }
            )
        elif wp_red >= wp_min + 0.10:
            b2_parts.append(5.0)
            b2_notes.append(f"弱点 HTK 缩减={wp_red:.0%}（显著断点）")
        elif wp_red >= wp_min:
            b2_parts.append(4.5)
            b2_notes.append(f"弱点 HTK 缩减={wp_red:.0%}（达标断点）")
        elif wp_red >= 0.15:
            b2_parts.append(3.5)
            b2_notes.append(f"弱点 HTK 缩减={wp_red:.0%}（偏弱断点）")
        else:
            b2_parts.append(2.5)
            b2_notes.append(f"弱点 HTK 缩减={wp_red:.0%}（过弱）")

    if sk_wp is not None and nv_wp is not None:
        wp_gap = sk_wp - nv_wp
        if wp_gap >= 0.30:
            b2_parts.append(5.0)
        elif wp_gap >= 0.15:
            b2_parts.append(4.0)
        elif wp_gap > 0.0:
            b2_parts.append(3.0)
        else:
            b2_parts.append(2.0)
        b2_notes.append(f"弱点命中率梯度 高玩 {sk_wp:.0%} vs 新手 {nv_wp:.0%}")
    elif wp_rate is not None:
        if 0.15 <= wp_rate <= 0.80:
            b2_parts.append(4.0)
        else:
            b2_parts.append(3.0)
        b2_notes.append(f"整体弱点命中率={wp_rate:.0%}")

    b2_score: Optional[float] = None
    if b2_parts:
        b2_score = _clamp_score(sum(b2_parts) / len(b2_parts))
        if b2_cap is not None:
            b2_score = min(b2_score, b2_cap)
    dims_out["B2"] = {
        "code": "B2",
        "name": B_DIM_META["B2"]["name"],
        "scheme_a_dim": "D6",
        "score": b2_score,
        "status": "evaluated" if b2_score is not None else "untested",
        "note": "；".join(b2_notes) or "未测",
        "metrics": {
            "weakpoint_htk_p50": _num(bt.get("weakpoint_htk_p50")),
            "weakpoint_htk_reduction_ratio": wp_red,
            "weakpoint_hit_rate": wp_rate,
            "skilled_weakpoint_hit_rate": sk_wp,
            "novice_weakpoint_hit_rate": nv_wp,
        },
    }

    # --- B3: Survivability Tolerance & Lethal Fairness ---
    mtd = _num(bt.get("mistakes_to_die_p50"))
    melt_r = _num(bt.get("instant_melt_death_ratio"))
    udr = _num(summary.get("unfair_death_ratio"))
    mtd_lo, mtd_hi = float(targets["mistakes_to_die_band"][0]), float(targets["mistakes_to_die_band"][1])
    melt_max = float(targets.get("instant_melt_max", 0.08))

    b3_parts: List[float] = []
    b3_notes: List[str] = []
    b3_cap: Optional[float] = None
    if mtd is not None:
        if mtd <= 1.5:
            b3_parts.append(1.5)
            b3_cap = 2.5
            b3_notes.append(f"容错失误次数 P50={mtd:.1f}（极易秒杀）")
        else:
            s_m = _score_range_band(mtd, mtd_lo, mtd_hi, 2.0, mtd_hi + 4.0)
            b3_parts.append(s_m)
            b3_notes.append(f"容错失误次数 P50={mtd:.1f}（目标 {mtd_lo:.0f}–{mtd_hi:.0f}）")
    if melt_r is not None:
        if melt_r <= melt_max * 0.5:
            b3_parts.append(5.0)
        elif melt_r <= melt_max:
            b3_parts.append(4.0)
        elif melt_r <= 0.20:
            b3_parts.append(3.0)
        else:
            b3_parts.append(1.5)
            b3_cap = min(b3_cap, 2.5) if b3_cap is not None else 2.5
        b3_notes.append(f"瞬间融化死亡占比={melt_r:.0%}")
    if udr is not None and (mtd is not None or melt_r is not None):
        if udr <= 0.02:
            b3_parts.append(5.0)
        elif udr <= 0.05:
            b3_parts.append(4.0)
        elif udr <= 0.15:
            b3_parts.append(3.0)
        else:
            b3_parts.append(2.0)

    b3_score: Optional[float] = None
    if b3_parts:
        b3_score = _clamp_score(sum(b3_parts) / len(b3_parts))
        if b3_cap is not None:
            b3_score = min(b3_score, b3_cap)
    dims_out["B3"] = {
        "code": "B3",
        "name": B_DIM_META["B3"]["name"],
        "scheme_a_dim": "D5",
        "score": b3_score,
        "status": "evaluated" if b3_score is not None else "untested",
        "note": "；".join(b3_notes) or "未测",
        "metrics": {
            "mistakes_to_die_p50": mtd,
            "instant_melt_death_ratio": melt_r,
            "unfair_death_ratio": udr,
        },
    }

    # --- B4: Sawtooth Wave Difficulty Curve ---
    spike_max = _num(bt.get("wave_hazard_spike_max"))
    wave_curve = bt.get("wave_survival_curve") if isinstance(bt.get("wave_survival_curve"), list) else []
    spike_ok = float(targets.get("wave_hazard_spike_max", 0.45))

    b4_score: Optional[float] = None
    b4_notes: List[str] = []
    if spike_max is not None:
        if spike_max > 0.70:
            b4_score = 1.5
            b4_notes.append(f"单波淘汰陡增峰值={spike_max:.0%} > 70%（断崖陡墙）")
            pathologies.append(
                {
                    "code": "difficulty_cliff",
                    "severity": "P0" if spike_max >= 0.80 else "P1",
                    "dimension": "D5",
                    "b_dim": "B4",
                    "title": "单波断崖难度陡墙（difficulty_cliff）",
                    "evidence": f"wave_hazard_spike_max={spike_max:.4f} (>0.70)",
                    "bridge": "game-design-balance (balance-curve)",
                    "prescription": (
                        "定位陡增波次并拆成「过渡波 + 压力波」锯齿递进，单波刷新量/伤害增幅控在 10–15%，"
                        "并把单波淘汰陡增压到 ≤45%"
                    ),
                }
            )
        elif spike_max > spike_ok:
            b4_score = 3.0
            b4_notes.append(f"单波淘汰陡增峰值={spike_max:.0%}（略高于目标 {spike_ok:.0%}）")
        elif spike_max >= 0.10:
            b4_score = 4.5 if spike_max <= 0.35 else 4.0
            b4_notes.append(f"单波淘汰陡增峰值={spike_max:.0%}（健康锯齿递进）")
        else:
            # Extremely flat curve (<10% hazard across waves)
            b4_score = 3.5 if len(wave_curve) >= 3 else 4.0
            b4_notes.append(f"单波淘汰陡增峰值={spike_max:.0%}（波次压力偏平缓）")

    dims_out["B4"] = {
        "code": "B4",
        "name": B_DIM_META["B4"]["name"],
        "scheme_a_dim": "D5",
        "score": b4_score,
        "status": "evaluated" if b4_score is not None else "untested",
        "note": "；".join(b4_notes) or "未测",
        "metrics": {
            "wave_hazard_spike_max": spike_max,
            "waves_count": len(wave_curve),
            "wave_survival_curve": wave_curve,
        },
    }

    # --- B5: Tempo Contrast & Upgrade Feel ---
    tempo_c = _num(bt.get("tempo_contrast_ratio"))
    relief_s = _num(bt.get("inter_wave_relief_p50_s"))
    upg_imp = _num(bt.get("upgrade_htk_improvement_rate"))
    tempo_min = float(targets.get("tempo_contrast_min", 1.6))
    rel_lo, rel_hi = float(targets["inter_wave_relief_s_band"][0]), float(targets["inter_wave_relief_s_band"][1])
    upg_min = float(targets.get("upgrade_htk_improvement_min", 0.15))

    b5_parts: List[float] = []
    b5_notes: List[str] = []
    b5_cap: Optional[float] = None
    is_monotonic = False

    if tempo_c is not None:
        if tempo_c < 1.20:
            b5_parts.append(2.0)
            b5_cap = 2.5
            is_monotonic = True
            b5_notes.append(f"快慢节奏对比度={tempo_c:.2f} < 1.20（全程平推无起伏）")
        elif tempo_c >= tempo_min:
            b5_parts.append(5.0 if tempo_c >= tempo_min + 0.3 else 4.5)
            b5_notes.append(f"快慢节奏对比度={tempo_c:.2f}（张弛分明）")
        else:
            b5_parts.append(3.5)
            b5_notes.append(f"快慢节奏对比度={tempo_c:.2f}（起伏偏弱）")

    if relief_s is not None:
        if relief_s < 1.0:
            b5_parts.append(2.0)
            b5_cap = min(b5_cap, 2.5) if b5_cap is not None else 2.5
            is_monotonic = True
            b5_notes.append(f"波间喘息 P50={relief_s:.1f}s < 1.0s（无喘息疲劳）")
        else:
            s_rel = _score_range_band(relief_s, rel_lo, rel_hi, 1.5, rel_hi + 6.0)
            b5_parts.append(s_rel)
            b5_notes.append(f"波间喘息 P50={relief_s:.1f}s")

    if upg_imp is not None:
        if upg_imp >= upg_min + 0.10:
            b5_parts.append(5.0)
        elif upg_imp >= upg_min:
            b5_parts.append(4.5)
        elif upg_imp >= 0.08:
            b5_parts.append(3.5)
        else:
            b5_parts.append(2.5)
        b5_notes.append(f"升级后 HTK 改善={upg_imp:.0%}")

    if is_monotonic:
        pathologies.append(
            {
                "code": "monotonic_exhaustion",
                "severity": "P1",
                "dimension": "D9",
                "b_dim": "B5",
                "title": "全程平推无喘息 / 单调疲劳（monotonic_exhaustion）",
                "evidence": f"tempo_contrast_ratio={tempo_c}, inter_wave_relief_p50_s={relief_s}",
                "bridge": "game-design-balance (balance-curve)",
                "prescription": (
                    f"在高压波之间插入 {rel_lo:.1f}–{min(rel_hi, 6.0):.1f}s 拾取/升级喘息窗，"
                    f"将高低压节奏对比度拉升至 ≥{tempo_min:.1f}，形成「高压→释放→奖励」锯齿循环"
                ),
            }
        )

    b5_score: Optional[float] = None
    if b5_parts:
        b5_score = _clamp_score(sum(b5_parts) / len(b5_parts))
        if b5_cap is not None:
            b5_score = min(b5_score, b5_cap)
    dims_out["B5"] = {
        "code": "B5",
        "name": B_DIM_META["B5"]["name"],
        "scheme_a_dim": "D9",
        "score": b5_score,
        "status": "evaluated" if b5_score is not None else "untested",
        "note": "；".join(b5_notes) or "未测",
        "metrics": {
            "tempo_contrast_ratio": tempo_c,
            "inter_wave_relief_p50_s": relief_s,
            "upgrade_htk_improvement_rate": upg_imp,
        },
    }

    # --- B6: Numeric x Hit-Feel 4-Tier Coupling ---
    hf_sep = bt.get("hitfeel_tier_separation")
    hf_counts = bt.get("hitfeel_tier_counts") if isinstance(bt.get("hitfeel_tier_counts"), Mapping) else {}
    hs_p95 = _num(bt.get("hitstop_ms_per_s_p95"))
    hs_max = float(targets.get("hitstop_ms_per_s_p95_max", 300.0))

    b6_parts: List[float] = []
    b6_notes: List[str] = []
    b6_cap: Optional[float] = None
    hf_desync = False

    if isinstance(hf_sep, bool):
        active_tiers = sum(1 for v in hf_counts.values() if isinstance(v, (int, float)) and v > 0)
        if hf_sep:
            b6_parts.append(5.0 if active_tiers >= 4 else 4.5)
            b6_notes.append(f"打击感档位拉开 {active_tiers}/4 档")
        else:
            b6_parts.append(2.0)
            b6_cap = 3.0
            hf_desync = True
            b6_notes.append(f"轻/中/重/终结仅覆盖 {active_tiers}/4 档（同档无区分）")

    if hs_p95 is not None:
        if hs_p95 > hs_max:
            b6_parts.append(2.0)
            b6_cap = min(b6_cap, 2.5) if b6_cap is not None else 2.5
            hf_desync = True
            b6_notes.append(f"每秒累计顿帧 P95={hs_p95:.0f}ms > {hs_max:.0f}ms（顿帧过载发闷）")
        elif hs_p95 <= 220.0:
            b6_parts.append(5.0)
            b6_notes.append(f"每秒累计顿帧 P95={hs_p95:.0f}ms（清爽无积压）")
        else:
            b6_parts.append(4.0)
            b6_notes.append(f"每秒累计顿帧 P95={hs_p95:.0f}ms（接近红线）")

    if hf_desync:
        pathologies.append(
            {
                "code": "hitfeel_desync",
                "severity": "P1",
                "dimension": "D3",
                "b_dim": "B6",
                "title": "数值×打击感四档耦合失调（hitfeel_desync）",
                "evidence": f"hitfeel_tier_separation={hf_sep}, hitstop_ms_per_s_p95={hs_p95}",
                "bridge": "game-hit-feel-add",
                "prescription": (
                    "在 FeedbackDirector 按轻/中/重/终结四档拉开顿帧、震屏与音色梯度（至少覆盖 3 档），"
                    "并加每秒顿帧预算上限 ≤300ms/s 防止高频命中连环卡闷"
                ),
            }
        )

    b6_score: Optional[float] = None
    if b6_parts:
        b6_score = _clamp_score(sum(b6_parts) / len(b6_parts))
        if b6_cap is not None:
            b6_score = min(b6_score, b6_cap)
    dims_out["B6"] = {
        "code": "B6",
        "name": B_DIM_META["B6"]["name"],
        "scheme_a_dim": "D3",
        "score": b6_score,
        "status": "evaluated" if b6_score is not None else "untested",
        "note": "；".join(b6_notes) or "未测",
        "metrics": {
            "hitfeel_tier_counts": dict(hf_counts),
            "hitfeel_tier_separation": hf_sep,
            "hitstop_ms_per_s_p95": hs_p95,
        },
    }

    measured_scores = [dims_out[k]["score"] for k in B_DIM_ORDER if dims_out[k]["score"] is not None]
    composite = round_half_up(sum(measured_scores) / len(measured_scores), 2) if measured_scores else None

    return {
        "audit_version": BALANCE_AUDIT_VERSION,
        "genre": canon_genre,
        "applicable": True,
        "status": "evaluated" if measured_scores else "untested",
        "composite_score": composite,
        "measured_count": len(measured_scores),
        "dimensions": dims_out,
        "pathologies": pathologies,
        "balance_telemetry": bt,
        "targets": targets,
    }


def render_balance_audit_svg(audit: Mapping[str, Any], width: int = 760) -> str:
    """Render a zero-dependency pure-SVG B1-B6 scorecard and wave survival curve."""
    dims = audit.get("dimensions") if isinstance(audit.get("dimensions"), Mapping) else {}
    bt = audit.get("balance_telemetry") if isinstance(audit.get("balance_telemetry"), Mapping) else {}
    waves = bt.get("wave_survival_curve") if isinstance(bt.get("wave_survival_curve"), list) else []
    pathologies = audit.get("pathologies") if isinstance(audit.get("pathologies"), list) else []
    genre = str(audit.get("genre") or "action")
    applicable = bool(audit.get("applicable", True))
    comp = audit.get("composite_score")

    bar_top = 64
    row_h = 30
    bars_h = len(B_DIM_ORDER) * row_h + 18
    wave_h = 165 if waves else 76
    foot_h = 66
    height = bar_top + bars_h + wave_h + foot_h

    left_x = 185
    right_x = width - 90
    bar_w = max(140, right_x - left_x)

    comp_txt = f"{comp:.2f} / 5.00" if isinstance(comp, (int, float)) else ("N/A" if not applicable else "Untested")
    lines: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="Balance and Difficulty Curve Audit">',
        f'  <rect width="{width}" height="{height}" rx="10" fill="#0f1424" />',
        f'  <text x="20" y="30" fill="#f3f6ff" font-family="sans-serif" font-size="16" font-weight="700">'
        f"Balance &amp; Difficulty Curve Audit (v{BALANCE_AUDIT_VERSION}) — {escape(genre)}</text>",
        f'  <text x="{width - 20}" y="30" text-anchor="end" fill="#5ce1e6" font-family="monospace" font-size="13">'
        f"Composite: {escape(comp_txt)}</text>",
    ]

    # Grid 0..5 for B1-B6
    for tick in range(0, 6):
        gx = left_x + (tick / 5.0) * bar_w
        lines.append(
            f'  <line x1="{gx:.1f}" y1="{bar_top - 6}" x2="{gx:.1f}" y2="{bar_top + bars_h - 14}" '
            'stroke="#23304f" stroke-dasharray="3,3" stroke-width="1" />'
        )
        lines.append(
            f'  <text x="{gx:.1f}" y="{bar_top - 12}" text-anchor="middle" fill="#8ea0c8" '
            f'font-family="monospace" font-size="10">{tick}.0</text>'
        )

    for idx, bkey in enumerate(B_DIM_ORDER):
        entry = dims.get(bkey) if isinstance(dims.get(bkey), Mapping) else {}
        sc = _num(entry.get("score"))
        cy = bar_top + idx * row_h + 15
        label = f"{bkey} {B_DIM_META[bkey]['name']}"
        lines.append(
            f'  <text x="{left_x - 10}" y="{cy + 4}" text-anchor="end" fill="#dce5ff" '
            f'font-family="sans-serif" font-size="11">{escape(label)}</text>'
        )
        lines.append(
            f'  <rect x="{left_x}" y="{cy - 8}" width="{bar_w:.1f}" height="15" rx="3" fill="#18223a" />'
        )
        if sc is not None:
            fill = "#5eead4" if sc >= 4.0 else ("#f5cc6a" if sc >= 3.0 else "#f87171")
            w_px = max(2.0, (sc / 5.0) * bar_w)
            lines.append(
                f'  <rect x="{left_x}" y="{cy - 8}" width="{w_px:.1f}" height="15" rx="3" fill="{fill}" />'
            )
            val_txt = f"{sc:.1f}"
        else:
            val_txt = "N/A" if not applicable else "—"
        lines.append(
            f'  <text x="{right_x + 10}" y="{cy + 4}" fill="#f3f6ff" font-family="monospace" font-size="11">'
            f"{escape(val_txt)}</text>"
        )

    # Wave survival & hazard curve section
    wy = bar_top + bars_h + 10
    lines.append(
        f'  <rect x="20" y="{wy}" width="{width - 40}" height="{wave_h - 14}" rx="8" fill="#151d33" />'
    )
    lines.append(
        f'  <text x="34" y="{wy + 20}" fill="#c9d7f8" font-family="sans-serif" font-size="12" font-weight="700">'
        "Sawtooth Wave Survival Curve (Clear Rate vs Hazard Spike)</text>"
    )
    if waves:
        px0, px1 = 60.0, float(width - 54)
        py0, py1 = float(wy + 34), float(wy + wave_h - 34)
        pw = max(100.0, px1 - px0)
        ph = max(40.0, py1 - py0)
        n_w = len(waves)
        clear_pts: List[str] = []
        spike_pts: List[str] = []
        for idx_w, w in enumerate(waves):
            cx = px0 + (0.5 if n_w == 1 else idx_w / (n_w - 1)) * pw
            cr = max(0.0, min(1.0, float(_num(w.get("clear_rate")) or 0.0)))
            sp = max(0.0, min(1.0, float(_num(w.get("hazard_spike")) or 0.0)))
            cy_c = py1 - cr * ph
            cy_s = py1 - sp * ph
            clear_pts.append(f"{cx:.1f},{cy_c:.1f}")
            spike_pts.append(f"{cx:.1f},{cy_s:.1f}")
            lines.append(
                f'  <text x="{cx:.1f}" y="{py1 + 14:.1f}" text-anchor="middle" fill="#8ea0c8" '
                f'font-family="monospace" font-size="10">W{escape(str(w.get("wave")))}</text>'
            )
        lines.append(
            f'  <polyline fill="none" stroke="#5eead4" stroke-width="2.2" points="{" ".join(clear_pts)}" />'
        )
        lines.append(
            f'  <polyline fill="none" stroke="#f87171" stroke-width="2" stroke-dasharray="4,3" '
            f'points="{" ".join(spike_pts)}" />'
        )
        for pt in clear_pts:
            cx_s, cy_s = pt.split(",")
            lines.append(f'  <circle cx="{cx_s}" cy="{cy_s}" r="3.5" fill="#5eead4" />')
    else:
        msg = (
            f"Genre '{genre}' marked not_applicable for combat balance audit."
            if not applicable
            else "No wave_summaries telemetry recorded in this round."
        )
        lines.append(
            f'  <text x="{width / 2:.1f}" y="{wy + 46}" text-anchor="middle" fill="#8ea0c8" '
            f'font-family="sans-serif" font-size="12">{escape(msg)}</text>'
        )

    # Pathology footer
    fy = wy + wave_h
    lines.append(
        f'  <rect x="20" y="{fy}" width="{width - 40}" height="50" rx="6" fill="#172038" />'
    )
    if pathologies:
        p_codes = ", ".join(str(p.get("code")) for p in pathologies)
        foot_l1 = f"Pathologies Detected ({len(pathologies)}): {p_codes}"
        foot_l2 = str(pathologies[0].get("prescription") or "")[:92]
        col = "#fca5a5"
    else:
        foot_l1 = "Pathologies Detected (0): none" if applicable else "Status: not_applicable"
        foot_l2 = f"Fodder HTK P50: {bt.get('fodder_htk_p50')} | Spike Max: {bt.get('wave_hazard_spike_max')} | Tempo: {bt.get('tempo_contrast_ratio')}"
        col = "#86efac"
    lines.append(
        f'  <text x="34" y="{fy + 20}" fill="{col}" font-family="monospace" font-size="11">'
        f"{escape(foot_l1)}</text>"
    )
    lines.append(
        f'  <text x="34" y="{fy + 39}" fill="#c9d7f8" font-family="sans-serif" font-size="11">'
        f"{escape(foot_l2)}</text>"
    )
    lines.append("</svg>")
    return "\n".join(lines)
