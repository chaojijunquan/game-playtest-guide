#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TDD suite for game-playtest-guide v1.4 empirical refinements.

Covers:
1. D5 small-death Bayesian shrinkage (zero relaxation for <10 runs, low win rate, or >=10 deaths)
   and four-persona skill gradient dual-submetric scoring;
2. D7 encountered enemy archetypes & upgrade/event telemetry recognition (with backward-compatible
   missing-submetric 4.5 cap when only death_cause_types exists);
3. Cross-repo design_prescription_handoff video & brief arguments when video is supplied.
"""

from __future__ import annotations

from pathlib import Path
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from playtest_eval import advice  # noqa: E402
from playtest_eval.config_loader import load_config  # noqa: E402
from playtest_eval.metrics import compute_metrics  # noqa: E402
from playtest_eval.scorer import score_evaluation  # noqa: E402


def _make_run(
    idx: int,
    persona: str,
    won: bool,
    *,
    death_cause: str | None = None,
    duration_s: float = 120.0,
    extra: dict | None = None,
) -> dict:
    row = {
        "run_id": f"r-{persona}-{idx:02d}",
        "persona": persona,
        "won": won,
        "duration_s": duration_s,
        "fps_avg": 60,
        "error_count": 0,
        "has_audio": True,
        "render_game_to_text": {"readonly": True},
        "invariants": {"ok": True},
    }
    if death_cause is not None:
        row["death_cause"] = death_cause
    if extra:
        row.update(extra)
    return row


class TestD5BayesianShrinkageAndGradient(unittest.TestCase):
    def test_small_death_sample_bayesian_shrinkage_and_compat(self) -> None:
        # 20 scored runs, 18 wins, 2 deaths (both from boss_laser) -> overall_win_rate = 0.90 >= 0.25
        runs = []
        idx = 1
        for _ in range(18):
            runs.append(_make_run(idx, "mid", True))
            idx += 1
        for _ in range(2):
            runs.append(_make_run(idx, "mid", False, death_cause="boss_laser"))
            idx += 1

        metrics = compute_metrics(runs)
        summary = metrics["summary"]

        # Backward compatibility: raw max_death_cause_share remains 1.0
        self.assertAlmostEqual(summary["max_death_cause_share"], 1.0, places=6)
        self.assertAlmostEqual(summary["max_death_cause_run_share"], 2 / 20, places=6)
        self.assertTrue(summary["death_sample_small"])

        expected_eff = max(2 / 20, (2 + 1.5) / (2 + 4.5))  # 3.5 / 6.5 ~= 0.53846
        self.assertAlmostEqual(summary["effective_max_death_cause_share"], expected_eff, places=6)

        scored = score_evaluation(metrics, {"genre": "action"}, None)
        d5 = scored["dimensions"]["D5"]
        # 0.53846 <= 0.60 -> 3.0 band (without shrinkage 1.0 would have been 1.0)
        self.assertEqual(d5["effective_score"], 3.0)
        self.assertIn("100.00%", d5["deduction_note"])
        self.assertIn("53.85%", d5["deduction_note"])

    def test_zero_relaxation_for_few_runs_wipeout_or_large_deaths(self) -> None:
        # Case A: scored_runs < 10 -> zero relaxation
        few_runs = [_make_run(i, "mid", True) for i in range(1, 7)] + [
            _make_run(7, "mid", False, death_cause="spike")
        ]
        m_few = compute_metrics(few_runs)["summary"]
        self.assertFalse(m_few["death_sample_small"])
        self.assertAlmostEqual(m_few["effective_max_death_cause_share"], 1.0, places=6)

        # Case B: overall_win_rate < 0.25 (e.g., 10 runs, 1 win, 9 deaths all same cause) -> zero relaxation
        wipe_runs = [_make_run(1, "mid", True)] + [
            _make_run(i, "mid", False, death_cause="spike") for i in range(2, 11)
        ]
        m_wipe = compute_metrics(wipe_runs)["summary"]
        self.assertTrue(m_wipe["death_sample_small"])
        self.assertAlmostEqual(m_wipe["effective_max_death_cause_share"], 1.0, places=6)

        # Case C: global_total_deaths >= 10 -> zero relaxation
        large_death_runs = [_make_run(i, "mid", True) for i in range(1, 11)] + [
            _make_run(i, "mid", False, death_cause="spike") for i in range(11, 21)
        ]
        m_large = compute_metrics(large_death_runs)["summary"]
        self.assertFalse(m_large["death_sample_small"])
        self.assertAlmostEqual(m_large["effective_max_death_cause_share"], 1.0, places=6)

        # Case D: scored_runs >= 10 and global_total_deaths == 0 -> effective_max_death_cause_share = 0.0
        zero_death_runs = [_make_run(i, "mid", True) for i in range(1, 11)]
        m_zero = compute_metrics(zero_death_runs)["summary"]
        self.assertEqual(m_zero["effective_max_death_cause_share"], 0.0)

    def test_persona_skill_gradient_detection_and_scoring_branches(self) -> None:
        # Healthy full gradient using Chinese/English aliases:
        # 新手 1/5 (20%), 中档 3/5 (60%), 高玩 4/5 (80%), 学习 3/5 (60%)
        # Total deaths = 9 across 4 causes (max 3/9) -> small sample shrinkage
        runs = []
        idx = 1
        causes = ["laser", "dash", "orb", "pit"]
        c_i = 0

        def add_group(name: str, wins: int, losses: int) -> None:
            nonlocal idx, c_i
            for _ in range(wins):
                runs.append(_make_run(idx, name, True))
                idx += 1
            for _ in range(losses):
                runs.append(_make_run(idx, name, False, death_cause=causes[c_i % len(causes)]))
                c_i += 1

        add_group("新手", 1, 4)     # 0.20
        add_group("中档", 3, 2)     # 0.60
        add_group("高玩", 4, 1)     # 0.80
        add_group("学习", 3, 2)     # 0.60

        metrics = compute_metrics(runs)
        grad = metrics["summary"]["persona_skill_gradient"]
        self.assertTrue(grad["available"])
        self.assertAlmostEqual(grad["novice_win_rate"], 0.20, places=6)
        self.assertAlmostEqual(grad["mid_win_rate"], 0.60, places=6)
        self.assertAlmostEqual(grad["skilled_win_rate"], 0.80, places=6)
        self.assertAlmostEqual(grad["learning_win_rate"], 0.60, places=6)
        self.assertAlmostEqual(grad["spread"], 0.60, places=6)
        self.assertTrue(grad["monotonic_ok"])
        self.assertFalse(grad["upper_ceiling_saturated"])
        self.assertFalse(grad["wipeout"])
        self.assertFalse(grad["trivial_all_win"])

        # s_dc: top_cnt=3, deaths=9 -> eff = max(3/20, 4.5/13.5)=0.3333 <= 0.35 -> 5.0
        # s_grad: full healthy gradient -> 5.0 => d5_auto = 5.0
        scored = score_evaluation(metrics, {"genre": "action"}, None)
        self.assertEqual(scored["dimensions"]["D5"]["effective_score"], 5.0)

    def test_persona_skill_gradient_all_branches(self) -> None:
        def _score_with_grad(grad_dict: dict, eff_dc: float = 0.30) -> float:
            fake_metrics = {
                "summary": {
                    "max_death_cause_share": eff_dc,
                    "effective_max_death_cause_share": eff_dc,
                    "persona_skill_gradient": grad_dict,
                }
            }
            return score_evaluation(fake_metrics, {"genre": "action"}, None)["dimensions"]["D5"]["effective_score"]

        # s_dc = 5.0 (0.30 <= 0.35)
        # 1. Inverted: novice > skilled + 0.10 -> s_grad = 1.5 -> avg(5.0, 1.5)=3.25 -> round_to_half=3.5
        self.assertEqual(
            _score_with_grad({
                "available": True, "novice_win_rate": 0.60, "mid_win_rate": 0.40,
                "skilled_win_rate": 0.30, "spread": -0.30, "monotonic_ok": False,
                "upper_ceiling_saturated": False, "wipeout": False, "trivial_all_win": False,
            }),
            3.5,
        )
        # 2. Wipeout -> s_grad = 2.0 -> avg(5.0, 2.0)=3.5
        self.assertEqual(
            _score_with_grad({
                "available": True, "novice_win_rate": 0.0, "mid_win_rate": 0.0,
                "skilled_win_rate": 0.0, "spread": 0.0, "monotonic_ok": False,
                "upper_ceiling_saturated": False, "wipeout": True, "trivial_all_win": False,
            }),
            3.5,
        )
        # 3. Trivial all win -> s_grad = 2.5 -> avg(5.0, 2.5)=3.75 -> 4.0
        self.assertEqual(
            _score_with_grad({
                "available": True, "novice_win_rate": 0.95, "mid_win_rate": 1.0,
                "skilled_win_rate": 1.0, "spread": 0.05, "monotonic_ok": True,
                "upper_ceiling_saturated": True, "wipeout": False, "trivial_all_win": True,
            }),
            4.0,
        )
        # 4. Upper ceiling saturated (mid=100%, skilled=100%, novice=20%) -> s_grad = 3.5 -> avg(5.0, 3.5)=4.25 -> 4.5
        self.assertEqual(
            _score_with_grad({
                "available": True, "novice_win_rate": 0.20, "mid_win_rate": 1.0,
                "skilled_win_rate": 1.0, "spread": 0.80, "monotonic_ok": True,
                "upper_ceiling_saturated": True, "wipeout": False, "trivial_all_win": False,
            }),
            4.5,
        )
        # 5. Healthy gradient outside optimal band (novice=0.0 < 0.05) -> s_grad = 4.5 -> avg(5.0, 4.5)=4.75 -> 5.0
        # Use eff_dc=0.50 (s_dc=3.0) so avg(3.0, 4.5)=3.75 -> 4.0 vs 5.0 -> avg(3.0, 5.0)=4.0;
        # Better: use eff_dc=0.40 (s_dc=4.0): 4.5 -> avg(4.0, 4.5)=4.25 -> 4.5; 5.0 -> avg(4.0, 5.0)=4.5.
        # Use eff_dc=0.70 (s_dc=2.0): s_grad=4.5 -> avg=3.25 -> 3.5; s_grad=5.0 -> avg=3.5.
        # Direct check with no s_dc (None): isolates exact s_grad!
        def _grad_only(grad_dict: dict) -> float:
            fake_metrics = {"summary": {"persona_skill_gradient": grad_dict}}
            return score_evaluation(fake_metrics, {"genre": "action"}, None)["dimensions"]["D5"]["effective_score"]

        self.assertEqual(
            _grad_only({
                "available": True, "novice_win_rate": 0.0, "mid_win_rate": 0.50,
                "skilled_win_rate": 0.80, "spread": 0.80, "monotonic_ok": True,
                "upper_ceiling_saturated": False, "wipeout": False, "trivial_all_win": False,
            }),
            4.5,
        )
        # 6. Mild positive gradient (spread < 0.35) -> s_grad = 3.0
        self.assertEqual(
            _grad_only({
                "available": True, "novice_win_rate": 0.40, "mid_win_rate": 0.50,
                "skilled_win_rate": 0.65, "spread": 0.25, "monotonic_ok": True,
                "upper_ceiling_saturated": False, "wipeout": False, "trivial_all_win": False,
            }),
            3.0,
        )


class TestD7TelemetryDiversity(unittest.TestCase):
    def test_metrics_extracts_enemy_archetypes_and_upgrades_aliases(self) -> None:
        runs = [
            _make_run(1, "novice", False, death_cause="slime", extra={
                "enemy_archetypes_seen": ["slime", "archer", "charger"],
                "upgrades_picked": ["dash_cd", "pierce_shot"],
                "build_archetype": "kiting",
            }),
            _make_run(2, "mid", True, extra={
                "archetypes_seen": ["archer", "shielder", "boss_eye"],
                "events_seen": ["elite_wave", "pierce_shot", "trap_room"],
                "build_archetype": "burst",
            }),
            _make_run(3, "serious", True, extra={
                "unique_enemies_seen": ["bomber", "slime"],
                "upgrades": ["shield_nova", "crit_stack", "lifesteal"],
                "build_archetype": "tank",
            }),
        ]
        summary = compute_metrics(runs)["summary"]
        self.assertEqual(summary["encountered_enemy_types"], 6)
        self.assertEqual(
            summary["encountered_enemies"],
            ["archer", "bomber", "boss_eye", "charger", "shielder", "slime"],
        )
        self.assertEqual(summary["distinct_upgrades_seen"], 7)
        self.assertEqual(summary["distinct_builds_count"], 3)

        # D7: threat_types = max(1, 6) = 6 -> 5.0; event_variety = 6 + 7 = 13 >= 11 -> 5.0; d7_missing = False!
        scored = score_evaluation({"summary": summary}, {"genre": "action"}, None)
        d7 = scored["dimensions"]["D7"]
        self.assertEqual(d7["effective_score"], 5.0)
        self.assertFalse(any("缺少子指标" in r for r in d7["cap_reasons"]))

    def test_d7_evidence_new_events_and_backward_compat_cap(self) -> None:
        # Backward compat: only death_cause_types=5, no enemies/upgrades/events -> still capped at 4.5
        legacy_metrics = {"summary": {"death_cause_types": 5}}
        legacy_d7 = score_evaluation(legacy_metrics, {"genre": "action"}, None)["dimensions"]["D7"]
        self.assertEqual(legacy_d7["raw_score"], 5.0)
        self.assertEqual(legacy_d7["effective_score"], 4.5)
        self.assertTrue(any("缺少子指标" in r for r in legacy_d7["cap_reasons"]))

        # With evidence.metrics.new_events_first_5min = 8 -> 5.0, threat=5.0 -> 5.0 uncapped
        ev = {"metrics": {"new_events_first_5min": {"value": 8, "reference": "video#1", "reason": "8 events"}}}
        ev_d7 = score_evaluation(legacy_metrics, {"genre": "action"}, None, evidence=ev)["dimensions"]["D7"]
        self.assertEqual(ev_d7["effective_score"], 5.0)
        self.assertFalse(any("缺少子指标" in r for r in ev_d7["cap_reasons"]))

        # With evidence.metrics.new_events_per_min = 1.0 -> 5 events in 5min -> 4.0; threat=5.0 -> round_to_half(4.5)=4.5, uncapped
        ev_pm = {"metrics": {"new_events_per_min": {"value": 1.0, "reference": "video#2", "reason": "1/min"}}}
        ev_pm_d7 = score_evaluation(legacy_metrics, {"genre": "action"}, None, evidence=ev_pm)["dimensions"]["D7"]
        self.assertEqual(ev_pm_d7["effective_score"], 4.5)
        self.assertFalse(any("缺少子指标" in r for r in ev_pm_d7["cap_reasons"]))


class TestAdviceVideoHandoff(unittest.TestCase):
    def test_handoff_command_includes_video_and_brief_when_video_present(self) -> None:
        fx = REPO_ROOT / "fixtures" / "sample-action-r1"
        metrics = compute_metrics(str(fx / "runs.jsonl"))
        cfg = load_config(str(REPO_ROOT / "configs" / "art-first-internal.yaml"))
        ev = {
            "dimensions": {
                **{d: {"evidence": "E3", "score": 4.5} for d in ("D1", "D2", "D3", "D4", "D5", "D7", "D8", "D9", "D10", "D11B", "D12")},
                "D6": {"evidence": "E3", "score": 2.5},
                "D11A": {
                    "evidence": "E3",
                    "score": 4.5,
                    "reason": "ok",
                    "reference": "shots/d11a.png",
                    "subanchors": {
                        k: {"evidence": "E3", "score": 4.5, "reason": "ok", "reference": f"shots/{k}.png"}
                        for k in ("A1", "A2", "A3", "A4", "A5", "A6")
                    },
                },
            }
        }
        primary = score_evaluation(metrics, cfg, None, evidence=ev)
        video = {
            "hit_feel_scorecard": {"applicable": True, "items": {}},
            "dynamic_scorecard": {"metrics": {}},
            "blocking_redlines": [],
        }

        adv_with_video = advice.build_advice(metrics, primary, config=cfg, evidence=ev, video=video, genre="action")
        cmd_v = adv_with_video["design_prescription_handoff"]["command"]
        self.assertIn("prescribe", cmd_v)
        self.assertIn("--playtest-scores", cmd_v)
        self.assertIn("--playtest-metrics", cmd_v)
        self.assertIn("--playtest-findings", cmd_v)
        self.assertIn("--playtest-video video-score.json", cmd_v)
        self.assertIn("--playtest-brief brief.json", cmd_v)

        adv_no_video = advice.build_advice(metrics, primary, config=cfg, evidence=ev, genre="action")
        cmd_plain = adv_no_video["design_prescription_handoff"]["command"]
        self.assertNotIn("--playtest-video", cmd_plain)


if __name__ == "__main__":
    unittest.main()
