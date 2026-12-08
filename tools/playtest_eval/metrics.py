"""Playtest run validation, statistical metrics, Wilson CI, and SVG rendering.

Pure Python 3.9+ standard library (zero third-party dependencies).
"""

from __future__ import annotations

from collections import Counter
import copy
from html import escape
import json
import math
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple, Union

from .schema import round_half_up

RunsInput = Union[str, Path, Sequence[Mapping[str, Any]], Iterable[Mapping[str, Any]]]

NOVICE_PERSONAS = frozenset({"novice", "newbie", "beginner", "新手"})
MID_PERSONAS = frozenset({"mid", "medium", "intermediate", "中档"})
SKILLED_PERSONAS = frozenset({"serious", "skilled", "expert", "hardcore", "认真", "高玩"})
LEARNING_PERSONAS = frozenset({"learning", "learner", "学习"})
FORBIDDEN_CHEAT_FLAGS = (
    "god_mode",
    "invincible",
    "fast_forward",
    "time_scale_modified",
    "direct_api_call",
    "teleport",
    "state_mutated",
)


def load_runs(runs: RunsInput) -> List[Dict[str, Any]]:
    """Load run records from a JSONL/JSON path or an iterable of mappings."""
    if isinstance(runs, (str, Path)):
        path = Path(runs)
        text = path.read_text(encoding="utf-8")
        stripped = text.lstrip()
        if not stripped:
            return []
        if stripped.startswith("["):
            data = json.loads(text)
            if not isinstance(data, list):
                raise ValueError(f"Expected JSON array of runs in {path}")
            return [dict(item) for item in data if isinstance(item, Mapping)]
        records: List[Dict[str, Any]] = []
        for line_no, raw_line in enumerate(text.splitlines(), start=1):
            line = raw_line.strip()
            if not line:
                continue
            obj = json.loads(line)
            if not isinstance(obj, Mapping):
                raise ValueError(f"Run record at {path}:{line_no} is not an object")
            records.append(dict(obj))
        return records
    return [dict(item) for item in runs]


def _as_float(value: Any) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        if math.isnan(value) or math.isinf(value):
            return None
        return float(value)
    return None


def _extract_outcome_won(run: Mapping[str, Any]) -> Optional[bool]:
    if isinstance(run.get("won"), bool):
        return run["won"]
    if isinstance(run.get("win"), bool):
        return run["win"]
    if isinstance(run.get("cleared"), bool):
        return run["cleared"]
    outcome = run.get("outcome") or run.get("result")
    if isinstance(outcome, str):
        low = outcome.strip().lower()
        if low in ("win", "won", "victory", "clear", "cleared", "pass", "success"):
            return True
        if low in ("loss", "lose", "lost", "defeat", "death", "dead", "fail", "failed", "timeout"):
            return False
    return None


def _extract_error_count(run: Mapping[str, Any]) -> int:
    total = 0
    for key in ("errors", "console_errors", "page_errors", "runtime_errors"):
        val = run.get(key)
        if isinstance(val, bool):
            total += int(val)
        elif isinstance(val, (int, float)):
            total += max(0, int(val))
        elif isinstance(val, list):
            total += len(val)
    if "error_count" in run and isinstance(run["error_count"], (int, float)) and not isinstance(run["error_count"], bool):
        total = max(total, max(0, int(run["error_count"])))
    return total


def _extract_has_audio(run: Mapping[str, Any]) -> bool:
    rec = run.get("recording")
    if isinstance(rec, Mapping):
        if isinstance(rec.get("has_audio"), bool):
            return rec["has_audio"]
        if isinstance(rec.get("audio_track"), bool):
            return rec["audio_track"]
    if isinstance(run.get("has_audio"), bool):
        return run["has_audio"]
    if isinstance(run.get("audio_track"), bool):
        return run["audio_track"]
    return False


def _extract_first_success_s(run: Mapping[str, Any]) -> Optional[float]:
    for key in ("first_success_s", "first_meaningful_choice_s", "first_feedback_s"):
        val = _as_float(run.get(key))
        if val is not None:
            return val
    events = run.get("first_events")
    if isinstance(events, list):
        for ev in events:
            if not isinstance(ev, Mapping):
                continue
            cat = str(ev.get("category") or ev.get("name") or "").lower()
            if any(tok in cat for tok in ("success", "score", "kill", "goal", "choice", "reward", "first_action")):
                t = _as_float(ev.get("time_s") if "time_s" in ev else ev.get("t"))
                if t is not None:
                    return t
    return None


def _extract_input_delay_frames(run: Mapping[str, Any]) -> List[float]:
    vals: List[float] = []
    for key in ("input_to_feedback_frames", "input_delay_frames", "input_latency_frames"):
        raw = run.get(key)
        if isinstance(raw, list):
            for x in raw:
                fx = _as_float(x)
                if fx is not None:
                    vals.append(fx)
        else:
            fx = _as_float(raw)
            if fx is not None:
                vals.append(fx)
    if not vals:
        p95 = _as_float(run.get("input_to_feedback_p95_frames"))
        if p95 is not None:
            vals.append(p95)
    return vals


def _extract_frame_time_ms(run: Mapping[str, Any]) -> Optional[float]:
    for key in ("frame_time_p95_ms", "p95_frame_ms", "frame_ms_p95", "frame_time_ms"):
        val = _as_float(run.get(key))
        if val is not None:
            return val
    return None


def _extract_str_list(run: Mapping[str, Any], keys: Sequence[str]) -> List[str]:
    out: List[str] = []
    sources: List[Mapping[str, Any]] = [run]
    tel = run.get("telemetry")
    if isinstance(tel, Mapping):
        sources.append(tel)
    for src in sources:
        for key in keys:
            raw = src.get(key)
            if isinstance(raw, (list, tuple, set)):
                for item in raw:
                    if isinstance(item, str) and item.strip():
                        out.append(item.strip())
                    elif isinstance(item, Mapping):
                        name = item.get("id") or item.get("name") or item.get("type")
                        if isinstance(name, str) and name.strip():
                            out.append(name.strip())
    return out


def _check_readonly_and_invariants(run: Mapping[str, Any], run_id: str) -> Tuple[bool, List[str]]:
    issues: List[str] = []

    # Check read-only render_game_to_text observation
    rgt = run.get("render_game_to_text")
    if isinstance(rgt, Mapping):
        if rgt.get("readonly") is False or rgt.get("mutated") is True:
            issues.append(f"{run_id}: render_game_to_text 非只读（检测到状态修改）")
    elif rgt is False:
        issues.append(f"{run_id}: render_game_to_text 校验失败")

    if run.get("render_game_to_text_readonly") is False:
        issues.append(f"{run_id}: render_game_to_text_readonly=False")

    # Check invariants field
    if run.get("invariants_ok") is False:
        issues.append(f"{run_id}: invariants_ok=False")

    inv = run.get("invariants")
    if isinstance(inv, Mapping):
        for k, v in inv.items():
            if v is False:
                issues.append(f"{run_id}: 不变量 {k} 校验失败")
    elif isinstance(inv, list):
        for entry in inv:
            if isinstance(entry, Mapping) and entry.get("ok") is False:
                name = entry.get("name") or entry.get("id") or "unknown"
                issues.append(f"{run_id}: 不变量 {name} 校验失败")

    # Check forbidden cheat / mutation flags
    for flag in FORBIDDEN_CHEAT_FLAGS:
        if run.get(flag) is True:
            issues.append(f"{run_id}: 检测到违规标志 {flag}=True")

    cheat_flags = run.get("cheat_flags")
    if isinstance(cheat_flags, Mapping):
        for k, v in cheat_flags.items():
            if v is True:
                issues.append(f"{run_id}: 检测到违规标志 cheat_flags.{k}=True")
    elif isinstance(cheat_flags, list) and cheat_flags:
        issues.append(f"{run_id}: 检测到违规标志 cheat_flags={cheat_flags}")

    return len(issues) == 0, issues


def validate_runs(runs: RunsInput, min_fps: float = 55.0) -> Dict[str, Any]:
    """Validate per-run fields, FPS exclusion (<55), audio track presence, and read-only invariants."""
    raw_runs = load_runs(runs)
    annotated: List[Dict[str, Any]] = []
    errors: List[str] = []
    warnings: List[str] = []
    invariant_violations: List[str] = []

    seen_ids: set[str] = set()
    scored_count = 0
    excluded_count = 0
    audio_untested_count = 0

    for idx, raw in enumerate(raw_runs):
        item = copy.deepcopy(raw)
        run_id = str(item.get("run_id") or item.get("id") or f"run-{idx + 1}")
        item["run_id"] = run_id

        if run_id in seen_ids:
            errors.append(f"{run_id}: 重复的 run_id")
        seen_ids.add(run_id)

        persona = item.get("persona") or item.get("profile")
        if not isinstance(persona, str) or not persona.strip():
            errors.append(f"{run_id}: 缺少有效的 persona/profile 字段")
            persona = "unknown"
        item["persona"] = persona.strip()

        duration_s = _as_float(item.get("duration_s"))
        if duration_s is None:
            warnings.append(f"{run_id}: 缺少 duration_s 字段")
        elif duration_s < 0:
            errors.append(f"{run_id}: duration_s 不能为负数 ({duration_s})")

        fps_avg = _as_float(item.get("fps_avg"))
        excluded = bool(item.get("excluded_from_scoring", False))
        exclude_reasons: List[str] = list(item.get("exclude_reasons") or [])

        if fps_avg is not None and fps_avg < min_fps:
            excluded = True
            if "fps_avg_below_55" not in exclude_reasons:
                exclude_reasons.append("fps_avg_below_55")
            warnings.append(
                f"{run_id}: fps_avg={fps_avg:.2f} < {min_fps:.0f}，默认排除出计分 (excluded_from_scoring=True)"
            )

        has_audio = _extract_has_audio(item)
        audio_untested = not has_audio
        if audio_untested:
            audio_untested_count += 1

        inv_ok, inv_issues = _check_readonly_and_invariants(item, run_id)
        if not inv_ok:
            invariant_violations.extend(inv_issues)
            errors.extend(inv_issues)

        item["excluded_from_scoring"] = excluded
        item["exclude_reasons"] = exclude_reasons
        item["audio_untested"] = audio_untested
        item["invariant_ok"] = inv_ok
        item["error_count_resolved"] = _extract_error_count(item)

        if excluded:
            excluded_count += 1
        else:
            scored_count += 1

        annotated.append(item)

    return {
        "valid": len(errors) == 0,
        "total_runs": len(annotated),
        "scored_runs_count": scored_count,
        "excluded_runs_count": excluded_count,
        "audio_untested_count": audio_untested_count,
        "audio_verified": scored_count > 0 and audio_untested_count < len(annotated),
        "invariant_ok": len(invariant_violations) == 0,
        "invariant_violations": invariant_violations,
        "errors": errors,
        "warnings": warnings,
        "runs": annotated,
    }


def wilson_interval(
    successes: int,
    total: int,
    z: float = 1.959964,
) -> Tuple[float, float]:
    """Compute the Wilson score confidence interval (lo, hi) for a binomial proportion."""
    if total < 0:
        raise ValueError(f"total must be >= 0, got {total}")
    if successes < 0 or successes > total:
        raise ValueError(f"successes must be in [0, {total}], got {successes}")
    if total == 0:
        return (0.0, 1.0)

    p = successes / total
    z2 = z * z
    denom = 1.0 + z2 / total
    center = (p + z2 / (2.0 * total)) / denom
    margin = (z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * total)) / total)) / denom
    lo = max(0.0, center - margin)
    hi = min(1.0, center + margin)
    return (lo, hi)


def percentile(values: Sequence[float], p: float) -> Optional[float]:
    """Compute linear-interpolated percentile p in [0, 100]."""
    if not values:
        return None
    if p < 0 or p > 100:
        raise ValueError(f"Percentile p must be in [0, 100], got {p}")
    ordered = sorted(float(v) for v in values)
    n = len(ordered)
    if n == 1:
        return ordered[0]
    rank = (p / 100.0) * (n - 1)
    lo_idx = int(math.floor(rank))
    hi_idx = int(math.ceil(rank))
    if lo_idx == hi_idx:
        return ordered[lo_idx]
    frac = rank - lo_idx
    return ordered[lo_idx] + frac * (ordered[hi_idx] - ordered[lo_idx])


def _quantiles(values: Sequence[float]) -> Dict[str, Optional[float]]:
    return {
        "n": len(values),
        "p25": percentile(values, 25.0),
        "p50": percentile(values, 50.0),
        "p95": percentile(values, 95.0),
        "min": min(values) if values else None,
        "max": max(values) if values else None,
    }


def normalized_entropy(counts: Mapping[str, int]) -> Optional[float]:
    """Compute normalized Shannon entropy H / log(K) in [0, 1]."""
    positive = [c for c in counts.values() if c > 0]
    total = sum(positive)
    if total == 0:
        return None
    k = len(positive)
    if k <= 1:
        return 0.0
    h = 0.0
    for c in positive:
        prob = c / total
        h -= prob * math.log(prob)
    return h / math.log(k)


def _compare_wilson(
    curr_ci: Optional[Sequence[float]],
    prev_ci: Optional[Sequence[float]],
) -> str:
    """Strictly non-overlapping Wilson 95% interval comparison."""
    if not curr_ci or not prev_ci or len(curr_ci) != 2 or len(prev_ci) != 2:
        return "untested"
    c_lo, c_hi = float(curr_ci[0]), float(curr_ci[1])
    p_lo, p_hi = float(prev_ci[0]), float(prev_ci[1])
    if c_lo > p_hi:
        return "improved"
    if c_hi < p_lo:
        return "regressed"
    return "indeterminate"


def _norm_enemy_tier(raw: Any) -> str:
    tok = str(raw or "").strip().lower()
    if tok in ("boss", "final_boss", "raid_boss"):
        return "boss"
    if tok in ("elite", "miniboss", "mini_boss", "heavy", "champion", "lieutenant"):
        return "elite"
    return "fodder"


def _norm_hitfeel_tier(raw: Any) -> Optional[str]:
    tok = str(raw or "").strip().lower()
    if tok in ("light", "small", "weak", "tap", "轻", "小"):
        return "light"
    if tok in ("medium", "mid", "normal", "med", "中"):
        return "medium"
    if tok in ("heavy", "strong", "hard", "big", "重", "大"):
        return "heavy"
    if tok in ("finisher", "kill", "final", "execute", "crit_kill", "fatal", "终结"):
        return "finisher"
    return None


def _extend_floats(target: List[float], raw: Any) -> None:
    if isinstance(raw, (list, tuple)):
        for item in raw:
            fv = _as_float(item)
            if fv is not None:
                target.append(fv)
    else:
        fv = _as_float(raw)
        if fv is not None:
            target.append(fv)


def _extract_balance_telemetry(scored_runs: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """Aggregate v1.6 combat & difficulty-curve telemetry across scored runs.

    Returns `{available: False, ...}` when no run carries combat/balance telemetry,
    guaranteeing 100% backward compatibility with legacy runs.jsonl inputs.
    """
    fodder_htks: List[float] = []
    fodder_non_wp_htks: List[float] = []
    fodder_ttks: List[float] = []
    weakpoint_htks: List[float] = []
    elite_htks: List[float] = []
    elite_ttks: List[float] = []
    boss_ttks: List[float] = []
    boss_phases: List[int] = []
    boss_staggers: List[float] = []

    sponge_hits = 0
    sponge_total = 0
    oneshot_hits = 0
    oneshot_total = 0

    wp_rates_all: List[float] = []
    wp_rates_skilled: List[float] = []
    wp_rates_novice: List[float] = []

    mistakes_to_die_vals: List[float] = []
    instant_melt_deaths = 0
    melt_death_denom = 0

    wave_buckets: Dict[int, Dict[str, Any]] = {}
    wave_runs_count = 0
    tempo_contrast_vals: List[float] = []
    relief_vals: List[float] = []
    upgrade_imp_vals: List[float] = []
    pre_upgrade_htks: List[float] = []
    post_upgrade_htks: List[float] = []

    hitfeel_counts: Dict[str, int] = {"light": 0, "medium": 0, "heavy": 0, "finisher": 0}
    hitstop_per_s_samples: List[float] = []

    runs_with_telemetry = 0

    for run in scored_runs:
        ct_raw = run.get("combat_telemetry")
        ct: Mapping[str, Any] = ct_raw if isinstance(ct_raw, Mapping) else {}
        tel_raw = run.get("telemetry")
        tel: Mapping[str, Any] = tel_raw if isinstance(tel_raw, Mapping) else {}
        sources: Tuple[Mapping[str, Any], ...] = (ct, run, tel)

        persona_low = str(run.get("persona") or "").strip().lower()
        is_skilled = persona_low in SKILLED_PERSONAS
        is_novice = persona_low in NOVICE_PERSONAS
        run_had_data = False

        def _first_present(keys: Sequence[str]) -> Any:
            for src in sources:
                for k in keys:
                    if k in src and src[k] is not None:
                        return src[k]
            return None

        # 1. Enemy kill records
        kills_raw = _first_present(("enemy_kills", "kills"))
        run_wp_hits = 0
        run_total_hits = 0
        if isinstance(kills_raw, list) and kills_raw:
            run_had_data = True
            for rec in kills_raw:
                if not isinstance(rec, Mapping):
                    continue
                tier = _norm_enemy_tier(rec.get("tier") or rec.get("enemy_tier") or rec.get("role") or rec.get("kind"))
                htk = _as_float(rec.get("hits_to_kill") if "hits_to_kill" in rec else rec.get("htk"))
                ttk = _as_float(rec.get("ttk_s") if "ttk_s" in rec else rec.get("time_to_kill_s"))
                is_wp = bool(
                    rec.get("weakpoint")
                    or rec.get("weakpoint_hit")
                    or rec.get("is_weakpoint")
                    or rec.get("crit")
                )
                wp_h = _as_float(rec.get("weakpoint_hits"))
                tot_h = _as_float(rec.get("total_hits"))
                if wp_h is not None and tot_h is not None and tot_h > 0:
                    run_wp_hits += int(wp_h)
                    run_total_hits += int(tot_h)
                elif htk is not None and htk > 0:
                    run_total_hits += 1
                    if is_wp:
                        run_wp_hits += 1

                upg_tier = _as_float(rec.get("upgrade_tier") if "upgrade_tier" in rec else rec.get("player_level"))
                post_upg = bool(rec.get("post_upgrade")) or (upg_tier is not None and upg_tier >= 1.0)
                pre_upg = (upg_tier is not None and upg_tier <= 0.0) or (rec.get("post_upgrade") is False)

                if tier == "fodder":
                    if ttk is not None and ttk >= 0:
                        fodder_ttks.append(ttk)
                    if htk is not None and htk > 0:
                        if is_wp:
                            weakpoint_htks.append(htk)
                        else:
                            fodder_htks.append(htk)
                            fodder_non_wp_htks.append(htk)
                            oneshot_total += 1
                            if htk <= 1.0 + 1e-9:
                                oneshot_hits += 1
                            if pre_upg:
                                pre_upgrade_htks.append(htk)
                            elif post_upg:
                                post_upgrade_htks.append(htk)
                        sponge_total += 1
                        if htk > 10.0:
                            sponge_hits += 1
                elif tier == "elite":
                    if htk is not None and htk > 0:
                        elite_htks.append(htk)
                    if ttk is not None and ttk >= 0:
                        elite_ttks.append(ttk)
                        sponge_total += 1
                        if ttk > 30.0:
                            sponge_hits += 1
                    elif htk is not None and htk > 0:
                        sponge_total += 1
                        if htk > 35.0:
                            sponge_hits += 1
                elif tier == "boss":
                    if ttk is not None and ttk >= 0:
                        boss_ttks.append(ttk)

        # Direct pre-aggregated kill / HTK / TTK fields
        for keys, target in (
            (("fodder_htk", "fodder_htk_samples", "fodder_htk_p50"), fodder_htks),
            (("fodder_ttk_s", "fodder_ttk_samples", "fodder_ttk_p50_s"), fodder_ttks),
            (("weakpoint_htk", "weakpoint_htk_samples", "weakpoint_htk_p50"), weakpoint_htks),
            (("elite_htk", "elite_htk_samples", "elite_htk_p50"), elite_htks),
            (("elite_ttk_s", "elite_ttk_samples", "elite_ttk_p50_s"), elite_ttks),
            (("boss_ttk_s", "boss_ttk_samples", "boss_ttk_p50_s"), boss_ttks),
            (("boss_stagger_windows", "boss_stagger_windows_p50"), boss_staggers),
        ):
            before = len(target)
            raw_v = _first_present(keys)
            if raw_v is not None:
                _extend_floats(target, raw_v)
                if len(target) > before:
                    run_had_data = True

        # Check sponge / oneshot from direct fodder_htk if no kill list was provided
        if not kills_raw:
            direct_fodder = _first_present(("fodder_htk", "fodder_htk_samples", "fodder_htk_p50"))
            if direct_fodder is not None:
                tmp_f: List[float] = []
                _extend_floats(tmp_f, direct_fodder)
                for fv in tmp_f:
                    sponge_total += 1
                    if fv > 10.0:
                        sponge_hits += 1
                    oneshot_total += 1
                    if fv <= 1.0 + 1e-9:
                        oneshot_hits += 1
            direct_elite_ttk = _first_present(("elite_ttk_s", "elite_ttk_samples", "elite_ttk_p50_s"))
            if direct_elite_ttk is not None:
                tmp_e: List[float] = []
                _extend_floats(tmp_e, direct_elite_ttk)
                for ev in tmp_e:
                    sponge_total += 1
                    if ev > 30.0:
                        sponge_hits += 1

        bp_raw = _first_present(("boss_phases_seen", "boss_phases_seen_max"))
        bp_f = _as_float(bp_raw)
        if bp_f is not None:
            boss_phases.append(int(bp_f))
            run_had_data = True

        # 2. Weakpoint hit rate
        wp_rate_v = _as_float(_first_present(("weakpoint_hit_rate",)))
        if wp_rate_v is None:
            wph_d = _as_float(_first_present(("weakpoint_hits",)))
            th_d = _as_float(_first_present(("total_hits",)))
            if wph_d is not None and th_d is not None and th_d > 0:
                wp_rate_v = max(0.0, min(1.0, wph_d / th_d))
            elif run_total_hits > 0 and weakpoint_htks:
                wp_rate_v = max(0.0, min(1.0, run_wp_hits / run_total_hits))
        if wp_rate_v is not None:
            run_had_data = True
            wp_rates_all.append(wp_rate_v)
            if is_skilled:
                wp_rates_skilled.append(wp_rate_v)
            if is_novice:
                wp_rates_novice.append(wp_rate_v)

        # 3. Survivability / Mistakes to die / Instant melt
        mtd_raw = _first_present(("mistakes_to_die", "hits_to_die"))
        if mtd_raw is not None:
            before = len(mistakes_to_die_vals)
            _extend_floats(mistakes_to_die_vals, mtd_raw)
            if len(mistakes_to_die_vals) > before:
                run_had_data = True

        imd_raw = _first_present(("instant_melt_death", "instant_melt_deaths", "deaths_instant_melt"))
        won = _extract_outcome_won(run)
        run_died = (won is False) or bool(run.get("death_cause")) or bool(run.get("died"))
        if isinstance(imd_raw, bool):
            run_had_data = True
            if run_died or imd_raw:
                melt_death_denom += 1
                if imd_raw:
                    instant_melt_deaths += 1
        elif isinstance(imd_raw, (int, float)):
            run_had_data = True
            run_d = max(1, int(run.get("deaths") or 1)) if run_died else max(0, int(imd_raw))
            melt_death_denom += run_d
            instant_melt_deaths += max(0, int(imd_raw))
        elif mtd_raw is not None and run_died:
            melt_death_denom += 1
            mtd_f = _as_float(mtd_raw)
            if mtd_f is not None and mtd_f <= 1.0 + 1e-9:
                instant_melt_deaths += 1

        # 4. Wave survival curve & tempo / relief
        waves_raw = _first_present(("wave_summaries", "waves"))
        run_intensities: List[float] = []
        if isinstance(waves_raw, list) and waves_raw:
            run_had_data = True
            wave_runs_count += 1
            for idx_w, wrec in enumerate(waves_raw, start=1):
                if not isinstance(wrec, Mapping):
                    continue
                w_num_f = _as_float(wrec.get("wave") if "wave" in wrec else wrec.get("wave_index"))
                w_num = int(w_num_f) if w_num_f is not None else idx_w
                reached = wrec.get("reached", True) is not False
                cleared = bool(wrec.get("cleared") if "cleared" in wrec else (wrec.get("passed") or wrec.get("won")))
                dmg = _as_float(wrec.get("damage_taken") if "damage_taken" in wrec else wrec.get("player_damage_taken"))
                kc = _as_float(wrec.get("kill_count") if "kill_count" in wrec else wrec.get("kills"))
                wdur = _as_float(wrec.get("duration_s"))
                kr = _as_float(wrec.get("kills_per_s") if "kills_per_s" in wrec else wrec.get("kill_rate"))
                if kr is None and kc is not None and wdur is not None and wdur > 0:
                    kr = kc / wdur
                rel_s = _as_float(
                    wrec.get("relief_s")
                    if "relief_s" in wrec
                    else (wrec.get("inter_wave_relief_s") if "inter_wave_relief_s" in wrec else wrec.get("rest_s"))
                )
                if rel_s is not None and rel_s >= 0:
                    relief_vals.append(rel_s)
                inten = _as_float(
                    wrec.get("intensity")
                    if "intensity" in wrec
                    else (wrec.get("pressure") if "pressure" in wrec else wrec.get("dps_pressure"))
                )
                if inten is not None and inten > 0:
                    run_intensities.append(inten)

                b = wave_buckets.setdefault(
                    w_num,
                    {"reached": 0, "cleared": 0, "damages": [], "kill_rates": []},
                )
                if reached:
                    b["reached"] += 1
                    if cleared:
                        b["cleared"] += 1
                if dmg is not None:
                    b["damages"].append(dmg)
                if kr is not None:
                    b["kill_rates"].append(kr)

        tc_raw = _first_present(("tempo_contrast_ratio",))
        tc_f = _as_float(tc_raw)
        if tc_f is not None and tc_f > 0:
            tempo_contrast_vals.append(tc_f)
            run_had_data = True
        elif len(run_intensities) >= 2 and min(run_intensities) > 0:
            tempo_contrast_vals.append(max(run_intensities) / min(run_intensities))

        rel_direct = _first_present(("inter_wave_relief_s", "inter_wave_relief_p50_s"))
        if rel_direct is not None:
            before = len(relief_vals)
            _extend_floats(relief_vals, rel_direct)
            if len(relief_vals) > before:
                run_had_data = True

        upg_imp_raw = _first_present(("upgrade_htk_improvement_rate",))
        upg_imp_f = _as_float(upg_imp_raw)
        if upg_imp_f is not None:
            upgrade_imp_vals.append(upg_imp_f)
            run_had_data = True
        pre_u = _as_float(_first_present(("pre_upgrade_htk",)))
        post_u = _as_float(_first_present(("post_upgrade_htk",)))
        if pre_u is not None and pre_u > 0 and post_u is not None and post_u > 0:
            pre_upgrade_htks.append(pre_u)
            post_upgrade_htks.append(post_u)
            run_had_data = True

        # 5. Hit-feel tier coupling & hitstop_ms_per_s
        hf_events = _first_present(("hitfeel_events", "hitfeel"))
        if isinstance(hf_events, list) and hf_events:
            run_had_data = True
            timed_stops: List[Tuple[float, float]] = []
            untimed_stops: List[float] = []
            for ev in hf_events:
                if not isinstance(ev, Mapping):
                    continue
                t_norm = _norm_hitfeel_tier(ev.get("tier") or ev.get("hit_tier"))
                if t_norm is not None:
                    hitfeel_counts[t_norm] += 1
                hs_ms = _as_float(ev.get("hitstop_ms"))
                if hs_ms is None:
                    hs_fr = _as_float(ev.get("hitstop_frames"))
                    if hs_fr is not None:
                        hs_ms = hs_fr * (1000.0 / 60.0)
                hs_ps = _as_float(ev.get("hitstop_ms_per_s"))
                if hs_ps is not None:
                    hitstop_per_s_samples.append(hs_ps)
                elif hs_ms is not None and hs_ms >= 0:
                    ev_t = _as_float(ev.get("time_s") if "time_s" in ev else ev.get("t"))
                    if ev_t is not None:
                        timed_stops.append((ev_t, hs_ms))
                    else:
                        untimed_stops.append(hs_ms)
            if timed_stops:
                timed_stops.sort(key=lambda pair: pair[0])
                for i_s, (t0, _) in enumerate(timed_stops):
                    win_sum = 0.0
                    for t1, ms1 in timed_stops[i_s:]:
                        if t1 - t0 < 1.0 - 1e-9:
                            win_sum += ms1
                        else:
                            break
                    hitstop_per_s_samples.append(win_sum)
            elif untimed_stops:
                hitstop_per_s_samples.extend(untimed_stops)

        hf_counts_direct = _first_present(("hitfeel_tier_counts",))
        if isinstance(hf_counts_direct, Mapping) and hf_counts_direct:
            run_had_data = True
            for k_t, v_t in hf_counts_direct.items():
                t_norm = _norm_hitfeel_tier(k_t)
                fv = _as_float(v_t)
                if t_norm is not None and fv is not None and fv > 0:
                    hitfeel_counts[t_norm] += int(fv)

        hs_p95_direct = _first_present(("hitstop_ms_per_s_p95", "hitstop_ms_per_s_samples"))
        if hs_p95_direct is not None:
            before = len(hitstop_per_s_samples)
            _extend_floats(hitstop_per_s_samples, hs_p95_direct)
            if len(hitstop_per_s_samples) > before:
                run_had_data = True

        if run_had_data:
            runs_with_telemetry += 1

    if runs_with_telemetry == 0:
        return {
            "available": False,
            "runs_with_telemetry": 0,
            "fodder_htk_p50": None,
            "fodder_htk_p90": None,
            "fodder_ttk_p50_s": None,
            "weakpoint_htk_p50": None,
            "weakpoint_hit_rate": None,
            "skilled_weakpoint_hit_rate": None,
            "novice_weakpoint_hit_rate": None,
            "weakpoint_htk_reduction_ratio": None,
            "elite_htk_p50": None,
            "elite_ttk_p50_s": None,
            "boss_ttk_p50_s": None,
            "boss_phases_seen_max": None,
            "boss_stagger_windows_p50": None,
            "sponge_encounter_ratio": None,
            "trivial_oneshot_ratio": None,
            "mistakes_to_die_p50": None,
            "instant_melt_death_ratio": None,
            "wave_survival_curve": [],
            "wave_hazard_spike_max": None,
            "tempo_contrast_ratio": None,
            "inter_wave_relief_p50_s": None,
            "upgrade_htk_improvement_rate": None,
            "hitfeel_tier_counts": {},
            "hitfeel_tier_separation": None,
            "hitstop_ms_per_s_p95": None,
        }

    fodder_htk_p50 = percentile(fodder_htks, 50.0)
    fodder_htk_p90 = percentile(fodder_htks, 90.0)
    weakpoint_htk_p50 = percentile(weakpoint_htks, 50.0)
    wp_reduction: Optional[float] = None
    if fodder_htk_p50 is not None and fodder_htk_p50 > 0 and weakpoint_htk_p50 is not None:
        wp_reduction = 1.0 - (weakpoint_htk_p50 / fodder_htk_p50)

    # Wave curve & hazard spike
    wave_curve: List[Dict[str, Any]] = []
    wave_spike_max: Optional[float] = None
    prev_fail_rate: Optional[float] = None
    for w_idx in sorted(wave_buckets.keys()):
        b = wave_buckets[w_idx]
        reached_c = int(b["reached"])
        cleared_c = int(b["cleared"])
        reach_rate = (reached_c / wave_runs_count) if wave_runs_count > 0 else 0.0
        clear_rate = (cleared_c / reached_c) if reached_c > 0 else 0.0
        fail_rate = 1.0 - clear_rate
        avg_dmg = (sum(b["damages"]) / len(b["damages"])) if b["damages"] else None
        avg_kr = (sum(b["kill_rates"]) / len(b["kill_rates"])) if b["kill_rates"] else None
        spike = fail_rate if prev_fail_rate is None else max(0.0, fail_rate - prev_fail_rate)
        if wave_spike_max is None or spike > wave_spike_max:
            wave_spike_max = spike
        prev_fail_rate = fail_rate
        wave_curve.append(
            {
                "wave": w_idx,
                "reached_count": reached_c,
                "cleared_count": cleared_c,
                "reach_rate": round_half_up(reach_rate, 4),
                "clear_rate": round_half_up(clear_rate, 4),
                "fail_rate": round_half_up(fail_rate, 4),
                "hazard_spike": round_half_up(spike, 4),
                "avg_damage_taken": round_half_up(avg_dmg, 2) if avg_dmg is not None else None,
                "avg_kill_rate": round_half_up(avg_kr, 3) if avg_kr is not None else None,
            }
        )

    # Upgrade HTK improvement rate
    upg_rate: Optional[float] = None
    if upgrade_imp_vals:
        upg_rate = percentile(upgrade_imp_vals, 50.0)
    elif pre_upgrade_htks and post_upgrade_htks:
        pre_p50 = percentile(pre_upgrade_htks, 50.0)
        post_p50 = percentile(post_upgrade_htks, 50.0)
        if pre_p50 is not None and pre_p50 > 0 and post_p50 is not None:
            upg_rate = 1.0 - (post_p50 / pre_p50)

    total_hf_events = sum(hitfeel_counts.values())
    hf_sep: Optional[bool] = (
        sum(1 for cnt in hitfeel_counts.values() if cnt > 0) >= 3
        if total_hf_events > 0
        else None
    )

    def _mean_opt(vals: Sequence[float]) -> Optional[float]:
        return (sum(vals) / len(vals)) if vals else None

    return {
        "available": True,
        "runs_with_telemetry": runs_with_telemetry,
        "fodder_htk_p50": fodder_htk_p50,
        "fodder_htk_p90": fodder_htk_p90,
        "fodder_ttk_p50_s": percentile(fodder_ttks, 50.0),
        "weakpoint_htk_p50": weakpoint_htk_p50,
        "weakpoint_hit_rate": _mean_opt(wp_rates_all),
        "skilled_weakpoint_hit_rate": _mean_opt(wp_rates_skilled),
        "novice_weakpoint_hit_rate": _mean_opt(wp_rates_novice),
        "weakpoint_htk_reduction_ratio": wp_reduction,
        "elite_htk_p50": percentile(elite_htks, 50.0),
        "elite_ttk_p50_s": percentile(elite_ttks, 50.0),
        "boss_ttk_p50_s": percentile(boss_ttks, 50.0),
        "boss_phases_seen_max": max(boss_phases) if boss_phases else None,
        "boss_stagger_windows_p50": percentile(boss_staggers, 50.0),
        "sponge_encounter_ratio": (sponge_hits / sponge_total) if sponge_total > 0 else None,
        "trivial_oneshot_ratio": (oneshot_hits / oneshot_total) if oneshot_total > 0 else None,
        "mistakes_to_die_p50": percentile(mistakes_to_die_vals, 50.0),
        "instant_melt_death_ratio": (instant_melt_deaths / melt_death_denom) if melt_death_denom > 0 else None,
        "wave_survival_curve": wave_curve,
        "wave_hazard_spike_max": wave_spike_max,
        "tempo_contrast_ratio": percentile(tempo_contrast_vals, 50.0),
        "inter_wave_relief_p50_s": percentile(relief_vals, 50.0),
        "upgrade_htk_improvement_rate": upg_rate,
        "hitfeel_tier_counts": dict(hitfeel_counts) if total_hf_events > 0 else {},
        "hitfeel_tier_separation": hf_sep,
        "hitstop_ms_per_s_p95": percentile(hitstop_per_s_samples, 95.0),
    }


def compute_metrics(
    runs: RunsInput,
    config: Optional[Mapping[str, Any]] = None,
    previous: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Compute per-persona and global playtest metrics with Wilson 95% CIs and quantiles."""
    min_fps = 55.0
    if config and isinstance(config.get("metrics"), Mapping):
        cfg_fps = _as_float(config["metrics"].get("min_fps_avg"))
        if cfg_fps is not None:
            min_fps = cfg_fps

    validation = validate_runs(runs, min_fps=min_fps)
    all_runs = validation["runs"]
    scored_runs = [r for r in all_runs if not r["excluded_from_scoring"]]

    # Group by persona
    by_persona_all: Dict[str, List[Dict[str, Any]]] = {}
    by_persona_scored: Dict[str, List[Dict[str, Any]]] = {}
    for r in all_runs:
        p = r["persona"]
        by_persona_all.setdefault(p, []).append(r)
        if not r["excluded_from_scoring"]:
            by_persona_scored.setdefault(p, []).append(r)

    personas_out: Dict[str, Dict[str, Any]] = {}

    global_first_success: List[float] = []
    global_novice_survival: List[float] = []
    global_input_delays: List[float] = []
    global_frame_times: List[float] = []
    global_loss_durations: List[float] = []
    global_win_durations: List[float] = []
    global_death_causes: Counter[str] = Counter()
    global_builds: Counter[str] = Counter()
    global_encountered_enemies: set[str] = set()
    global_upgrades_seen: set[str] = set()

    global_wins = 0
    global_outcome_n = 0
    global_total_deaths = 0
    global_unfair_deaths = 0
    global_normal_load_errors = 0
    global_zero_error_runs = 0

    # Count normal-load errors across all runs (even excluded low-FPS runs if normal load)
    for r in all_runs:
        if r.get("load_type", "normal") == "normal":
            err_c = int(r["error_count_resolved"])
            global_normal_load_errors += err_c
            if err_c == 0:
                global_zero_error_runs += 1

    for persona, p_all in sorted(by_persona_all.items()):
        p_scored = by_persona_scored.get(persona, [])
        p_wins = 0
        p_outcome_n = 0
        p_goals = 0
        p_goal_n = 0
        p_first_success: List[float] = []
        p_durations: List[float] = []
        p_loss_durations: List[float] = []
        p_win_durations: List[float] = []
        p_input_delays: List[float] = []
        p_frame_times: List[float] = []
        p_fps: List[float] = []
        p_deaths = 0
        p_unfair = 0
        p_death_causes: Counter[str] = Counter()
        p_errors = 0

        is_novice = persona.lower() in NOVICE_PERSONAS

        for r in p_scored:
            p_errors += int(r["error_count_resolved"])
            won = _extract_outcome_won(r)
            dur = _as_float(r.get("duration_s"))
            if dur is not None:
                p_durations.append(dur)
                if is_novice:
                    global_novice_survival.append(dur)

            if won is not None:
                p_outcome_n += 1
                global_outcome_n += 1
                if won:
                    p_wins += 1
                    global_wins += 1
                    if dur is not None:
                        p_win_durations.append(dur)
                        global_win_durations.append(dur)
                else:
                    if dur is not None:
                        p_loss_durations.append(dur)
                        global_loss_durations.append(dur)

            if isinstance(r.get("goal_achieved"), bool):
                p_goal_n += 1
                if r["goal_achieved"]:
                    p_goals += 1
            elif isinstance(r.get("first_level_clear"), bool):
                p_goal_n += 1
                if r["first_level_clear"]:
                    p_goals += 1

            fs = _extract_first_success_s(r)
            if fs is not None:
                p_first_success.append(fs)
                global_first_success.append(fs)

            delays = _extract_input_delay_frames(r)
            if delays:
                p_input_delays.extend(delays)
                global_input_delays.extend(delays)

            ft = _extract_frame_time_ms(r)
            if ft is not None:
                p_frame_times.append(ft)
                global_frame_times.append(ft)

            fps_val = _as_float(r.get("fps_avg"))
            if fps_val is not None:
                p_fps.append(fps_val)

            # Deaths and unfair deaths
            death_cause = r.get("death_cause")
            died = (won is False) or bool(death_cause) or bool(r.get("died"))
            if isinstance(r.get("deaths"), int) and r["deaths"] > 0:
                run_deaths = r["deaths"]
            else:
                run_deaths = 1 if died else 0
            p_deaths += run_deaths
            global_total_deaths += run_deaths

            if isinstance(r.get("unfair_deaths"), int) and not isinstance(r["unfair_deaths"], bool):
                run_unfair = max(0, r["unfair_deaths"])
            elif r.get("unfair_death") is True:
                run_unfair = 1
            else:
                run_unfair = 0
            p_unfair += run_unfair
            global_unfair_deaths += run_unfair

            if isinstance(death_cause, str) and death_cause.strip():
                cause_key = death_cause.strip()
                p_death_causes[cause_key] += 1
                global_death_causes[cause_key] += 1

            build_id = r.get("build_archetype") or r.get("build") or r.get("archetype")
            if isinstance(build_id, str) and build_id.strip():
                global_builds[build_id.strip()] += 1

            for enemy_id in _extract_str_list(
                r, ("enemy_archetypes_seen", "archetypes_seen", "unique_enemies_seen")
            ):
                global_encountered_enemies.add(enemy_id)
            for upg_id in _extract_str_list(
                r, ("upgrades_picked", "events_seen", "upgrades")
            ):
                global_upgrades_seen.add(upg_id)

        win_rate = (p_wins / p_outcome_n) if p_outcome_n > 0 else None
        win_ci = list(wilson_interval(p_wins, p_outcome_n)) if p_outcome_n > 0 else None
        goal_rate = (p_goals / p_goal_n) if p_goal_n > 0 else None
        goal_ci = list(wilson_interval(p_goals, p_goal_n)) if p_goal_n > 0 else None

        p_max_cause: Optional[str] = None
        p_max_cause_share: Optional[float] = None
        if p_death_causes:
            p_max_cause, top_c = p_death_causes.most_common(1)[0]
            denom = sum(p_death_causes.values())
            p_max_cause_share = top_c / denom if denom > 0 else None

        personas_out[persona] = {
            "total_runs": len(p_all),
            "scored_runs": len(p_scored),
            "excluded_runs": len(p_all) - len(p_scored),
            "wins": p_wins,
            "outcomes": p_outcome_n,
            "win_rate": win_rate,
            "win_rate_ci": win_ci,
            "goal_achieved": p_goals,
            "goal_outcomes": p_goal_n,
            "goal_rate": goal_rate,
            "goal_rate_ci": goal_ci,
            "first_success_s": _quantiles(p_first_success),
            "duration_s": _quantiles(p_durations),
            "loss_duration_s": _quantiles(p_loss_durations),
            "win_duration_s": _quantiles(p_win_durations),
            "input_delay_frames": _quantiles(p_input_delays),
            "frame_time_p95_ms": _quantiles(p_frame_times),
            "fps_avg": _quantiles(p_fps),
            "total_deaths": p_deaths,
            "unfair_deaths": p_unfair,
            "unfair_death_ratio": (p_unfair / p_deaths) if p_deaths > 0 else (0.0 if p_outcome_n > 0 else None),
            "death_causes": dict(p_death_causes),
            "max_death_cause": p_max_cause,
            "max_death_cause_share": p_max_cause_share,
            "errors": p_errors,
        }

    # Global death cause share
    scored_runs_count = validation["scored_runs_count"]
    g_max_cause: Optional[str] = None
    g_max_cause_share: Optional[float] = None
    g_max_cause_top_cnt = 0
    if global_death_causes:
        g_max_cause, g_max_cause_top_cnt = global_death_causes.most_common(1)[0]
        g_max_cause_share = g_max_cause_top_cnt / sum(global_death_causes.values())

    overall_win_rate = (global_wins / global_outcome_n) if global_outcome_n > 0 else None
    overall_win_ci = (
        list(wilson_interval(global_wins, global_outcome_n))
        if global_outcome_n > 0
        else None
    )

    # v1.4: Small-death Bayesian shrinkage (zero relaxation when <10 runs, >=10 deaths, or low win rate)
    max_death_cause_run_share: Optional[float] = None
    if scored_runs_count > 0:
        if global_death_causes:
            max_death_cause_run_share = g_max_cause_top_cnt / scored_runs_count
        elif global_total_deaths == 0:
            max_death_cause_run_share = 0.0

    death_sample_small = bool(0 < global_total_deaths < 10 and scored_runs_count >= 10)
    if scored_runs_count >= 10 and global_total_deaths == 0:
        effective_max_death_cause_share: Optional[float] = 0.0
    elif (
        scored_runs_count >= 10
        and 0 < global_total_deaths < 10
        and (overall_win_rate or 0.0) >= 0.25
        and g_max_cause_share is not None
        and max_death_cause_run_share is not None
    ):
        smoothed_share = (g_max_cause_top_cnt + 1.5) / (global_total_deaths + 4.5)
        effective_max_death_cause_share = max(max_death_cause_run_share, smoothed_share)
    else:
        effective_max_death_cause_share = g_max_cause_share

    # v1.4: Four-persona skill gradient
    def _group_win_rate(group_names: frozenset[str]) -> Optional[float]:
        wins_g = 0
        outcomes_g = 0
        for pname, pdata in personas_out.items():
            if pname.strip().lower() in group_names:
                wins_g += int(pdata.get("wins", 0))
                outcomes_g += int(pdata.get("outcomes", 0))
        return (wins_g / outcomes_g) if outcomes_g > 0 else None

    novice_wr = _group_win_rate(NOVICE_PERSONAS)
    mid_wr = _group_win_rate(MID_PERSONAS)
    skilled_wr = _group_win_rate(SKILLED_PERSONAS)
    learning_wr = _group_win_rate(LEARNING_PERSONAS)
    grad_available = bool(
        novice_wr is not None and skilled_wr is not None and scored_runs_count >= 8
    )
    grad_spread = (
        (skilled_wr - novice_wr)
        if (novice_wr is not None and skilled_wr is not None)
        else None
    )
    if novice_wr is not None and skilled_wr is not None:
        if mid_wr is not None:
            grad_monotonic_ok = bool(novice_wr <= mid_wr <= skilled_wr and novice_wr < skilled_wr)
        else:
            grad_monotonic_ok = bool(novice_wr < skilled_wr)
    else:
        grad_monotonic_ok = False
    grad_upper_sat = bool(
        mid_wr is not None and skilled_wr is not None and mid_wr >= 0.95 and skilled_wr >= 0.95
    )
    grad_wipeout = bool(overall_win_rate == 0.0)
    grad_trivial_all_win = bool(
        novice_wr is not None and novice_wr >= 0.90 and (overall_win_rate or 0.0) >= 0.95
    )
    persona_skill_gradient: Dict[str, Any] = {
        "available": grad_available,
        "novice_win_rate": novice_wr,
        "mid_win_rate": mid_wr,
        "skilled_win_rate": skilled_wr,
        "learning_win_rate": learning_wr,
        "spread": grad_spread,
        "monotonic_ok": grad_monotonic_ok,
        "upper_ceiling_saturated": grad_upper_sat,
        "wipeout": grad_wipeout,
        "trivial_all_win": grad_trivial_all_win,
    }

    normal_load_runs_count = sum(1 for r in all_runs if r.get("load_type", "normal") == "normal")
    zero_error_rate = (
        global_zero_error_runs / normal_load_runs_count
        if normal_load_runs_count > 0
        else None
    )
    balance_telemetry = _extract_balance_telemetry(scored_runs)

    summary: Dict[str, Any] = {
        "total_runs": validation["total_runs"],
        "scored_runs": validation["scored_runs_count"],
        "excluded_runs": validation["excluded_runs_count"],
        "audio_verified": validation["audio_verified"],
        "audio_untested_runs": validation["audio_untested_count"],
        "invariant_ok": validation["invariant_ok"],
        "overall_win_rate": overall_win_rate,
        "overall_win_rate_ci": overall_win_ci,
        "first_success_p25_s": percentile(global_first_success, 25.0),
        "first_success_p50_s": percentile(global_first_success, 50.0),
        "first_success_p95_s": percentile(global_first_success, 95.0),
        "novice_survival_p25_s": percentile(global_novice_survival, 25.0),
        "novice_survival_p50_s": percentile(global_novice_survival, 50.0),
        "novice_survival_p95_s": percentile(global_novice_survival, 95.0),
        "input_to_feedback_p25_frames": percentile(global_input_delays, 25.0),
        "input_to_feedback_p50_frames": percentile(global_input_delays, 50.0),
        "input_to_feedback_p95_frames": percentile(global_input_delays, 95.0),
        "frame_time_p25_ms": percentile(global_frame_times, 25.0),
        "frame_time_p50_ms": percentile(global_frame_times, 50.0),
        "frame_time_p95_ms": percentile(global_frame_times, 95.0),
        "frame_time_p95_max_ms": max(global_frame_times) if global_frame_times else None,
        "loss_duration_p25_s": percentile(global_loss_durations, 25.0),
        "loss_duration_p50_s": percentile(global_loss_durations, 50.0),
        "loss_duration_p95_s": percentile(global_loss_durations, 95.0),
        "win_duration_p50_s": percentile(global_win_durations, 50.0),
        "total_deaths": global_total_deaths,
        "unfair_deaths": global_unfair_deaths,
        "unfair_death_ratio": (
            global_unfair_deaths / global_total_deaths
            if global_total_deaths > 0
            else (0.0 if global_outcome_n > 0 else None)
        ),
        "death_cause_counts": dict(global_death_causes),
        "death_cause_types": len(global_death_causes),
        "max_death_cause": g_max_cause,
        "max_death_cause_share": g_max_cause_share,
        "max_death_cause_run_share": max_death_cause_run_share,
        "death_sample_small": death_sample_small,
        "effective_max_death_cause_share": effective_max_death_cause_share,
        "persona_skill_gradient": persona_skill_gradient,
        "encountered_enemy_types": len(global_encountered_enemies),
        "encountered_enemies": sorted(global_encountered_enemies),
        "distinct_upgrades_seen": len(global_upgrades_seen),
        "distinct_builds_count": len(global_builds),
        "build_counts": dict(global_builds),
        "build_normalized_entropy": normalized_entropy(global_builds),
        "normal_load_errors": global_normal_load_errors,
        "errors_under_normal_load": global_normal_load_errors,
        "zero_error_runs": global_zero_error_runs,
        "zero_error_rate": zero_error_rate,
        "balance_telemetry": balance_telemetry,
    }

    comparison: Optional[Dict[str, Any]] = None
    if previous is not None:
        prev_personas = previous.get("personas", {})
        prev_summary = previous.get("summary", {})
        persona_cmp: Dict[str, Dict[str, Any]] = {}
        for persona, curr_data in personas_out.items():
            prev_data = prev_personas.get(persona) if isinstance(prev_personas, Mapping) else None
            prev_ci = prev_data.get("win_rate_ci") if isinstance(prev_data, Mapping) else None
            curr_ci = curr_data.get("win_rate_ci")
            verdict = _compare_wilson(curr_ci, prev_ci)
            persona_cmp[persona] = {
                "previous_win_rate": prev_data.get("win_rate") if isinstance(prev_data, Mapping) else None,
                "current_win_rate": curr_data.get("win_rate"),
                "previous_ci": prev_ci,
                "current_ci": curr_ci,
                "verdict": verdict,
            }
        overall_verdict = _compare_wilson(
            overall_win_ci,
            prev_summary.get("overall_win_rate_ci") if isinstance(prev_summary, Mapping) else None,
        )
        comparison = {
            "method": "wilson_95_non_overlapping",
            "overall": {
                "previous_win_rate": prev_summary.get("overall_win_rate") if isinstance(prev_summary, Mapping) else None,
                "current_win_rate": overall_win_rate,
                "previous_ci": prev_summary.get("overall_win_rate_ci") if isinstance(prev_summary, Mapping) else None,
                "current_ci": overall_win_ci,
                "verdict": overall_verdict,
            },
            "personas": persona_cmp,
        }

    return {
        "validation": {
            "valid": validation["valid"],
            "errors": validation["errors"],
            "warnings": validation["warnings"],
            "invariant_violations": validation["invariant_violations"],
        },
        "summary": summary,
        "personas": personas_out,
        "comparison": comparison,
    }


def render_metrics_svg(metrics: Mapping[str, Any], width: int = 720) -> str:
    """Render a lightweight pure-SVG chart of persona win rates (Wilson 95% CI) and key quantiles."""
    personas = metrics.get("personas", {})
    summary = metrics.get("summary", {})

    persona_rows: List[Tuple[str, float, float, float, int]] = []
    if isinstance(personas, Mapping):
        for name, data in sorted(personas.items()):
            if not isinstance(data, Mapping):
                continue
            wr = data.get("win_rate")
            ci = data.get("win_rate_ci")
            n = int(data.get("scored_runs", 0))
            if isinstance(wr, (int, float)) and isinstance(ci, Sequence) and len(ci) == 2:
                persona_rows.append((str(name), float(wr), float(ci[0]), float(ci[1]), n))

    row_h = 34
    top_pad = 54
    chart_h = max(1, len(persona_rows)) * row_h + 24
    footer_h = 84
    height = top_pad + chart_h + footer_h
    left_x = 130
    right_x = width - 90
    bar_w = max(120, right_x - left_x)

    lines: List[str] = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-label="Playtest Metrics Distribution">',
        f'  <rect width="{width}" height="{height}" rx="10" fill="#0f1424" />',
        '  <text x="20" y="30" fill="#f3f6ff" font-family="sans-serif" font-size="16" font-weight="700">'
        "Playtest Metrics — Persona Win Rate (Wilson 95% CI)</text>",
    ]

    # Grid lines at 0%, 25%, 50%, 75%, 100%
    for pct in (0, 25, 50, 75, 100):
        gx = left_x + (pct / 100.0) * bar_w
        lines.append(
            f'  <line x1="{gx:.1f}" y1="{top_pad - 6}" x2="{gx:.1f}" y2="{top_pad + chart_h - 14}" '
            'stroke="#23304f" stroke-dasharray="3,3" stroke-width="1" />'
        )
        lines.append(
            f'  <text x="{gx:.1f}" y="{top_pad - 12}" text-anchor="middle" fill="#8ea0c8" '
            f'font-family="monospace" font-size="10">{pct}%</text>'
        )

    if not persona_rows:
        lines.append(
            f'  <text x="{width / 2:.1f}" y="{top_pad + 30}" text-anchor="middle" fill="#9fb0d6" '
            'font-family="sans-serif" font-size="13">No scored persona win-rate data</text>'
        )
    else:
        for idx, (name, wr, lo, hi, n) in enumerate(persona_rows):
            cy = top_pad + idx * row_h + 18
            x_wr = left_x + wr * bar_w
            x_lo = left_x + lo * bar_w
            x_hi = left_x + hi * bar_w
            lines.append(
                f'  <text x="{left_x - 10}" y="{cy + 4}" text-anchor="end" fill="#dce5ff" '
                f'font-family="sans-serif" font-size="12">{escape(name)} (n={n})</text>'
            )
            lines.append(
                f'  <rect x="{left_x}" y="{cy - 7}" width="{max(0.0, x_wr - left_x):.1f}" height="14" '
                'rx="3" fill="#3a7bd5" fill-opacity="0.45" />'
            )
            lines.append(
                f'  <line x1="{x_lo:.1f}" y1="{cy}" x2="{x_hi:.1f}" y2="{cy}" '
                'stroke="#5ce1e6" stroke-width="2.5" />'
            )
            lines.append(
                f'  <line x1="{x_lo:.1f}" y1="{cy - 5}" x2="{x_lo:.1f}" y2="{cy + 5}" '
                'stroke="#5ce1e6" stroke-width="2" />'
            )
            lines.append(
                f'  <line x1="{x_hi:.1f}" y1="{cy - 5}" x2="{x_hi:.1f}" y2="{cy + 5}" '
                'stroke="#5ce1e6" stroke-width="2" />'
            )
            lines.append(
                f'  <circle cx="{x_wr:.1f}" cy="{cy}" r="4" fill="#f5cc6a" />'
            )
            lines.append(
                f'  <text x="{right_x + 10}" y="{cy + 4}" fill="#f3f6ff" font-family="monospace" '
                f'font-size="11">{wr * 100:.1f}%</text>'
            )

    # Key summary strip
    fy = top_pad + chart_h + 12
    fs50 = summary.get("first_success_p50_s")
    ns50 = summary.get("novice_survival_p50_s")
    ft95 = summary.get("frame_time_p95_max_ms")
    udr = summary.get("unfair_death_ratio")
    errs = summary.get("errors_under_normal_load", 0)
    ent = summary.get("build_normalized_entropy")

    def _fmt(v: Any, suffix: str = "", pct_mode: bool = False) -> str:
        if v is None:
            return "N/A"
        if pct_mode:
            return f"{round_half_up(float(v) * 100.0, 1):.1f}%"
        return f"{round_half_up(float(v), 2):.2f}{suffix}"

    summary_line_1 = (
        f"FirstSuccess P50: {_fmt(fs50, 's')} | "
        f"NoviceSurv P50: {_fmt(ns50, 's')} | "
        f"FrameP95 Max: {_fmt(ft95, 'ms')}"
    )
    summary_line_2 = (
        f"UnfairDeath: {_fmt(udr, pct_mode=True)} | "
        f"BuildEntropy: {_fmt(ent)} | "
        f"NormalLoadErrors: {errs}"
    )

    lines.append(
        f'  <rect x="20" y="{fy}" width="{width - 40}" height="54" rx="6" fill="#172038" />'
    )
    lines.append(
        f'  <text x="34" y="{fy + 21}" fill="#c9d7f8" font-family="monospace" font-size="11">'
        f"{escape(summary_line_1)}</text>"
    )
    lines.append(
        f'  <text x="34" y="{fy + 41}" fill="#9fb5e8" font-family="monospace" font-size="11">'
        f"{escape(summary_line_2)}</text>"
    )
    lines.append("</svg>")
    return "\n".join(lines)
