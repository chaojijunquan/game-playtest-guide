#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TDD suite for game-playtest-guide v1.6 balance telemetry, B1-B6 audit & multi-dim fusion.

Covers:
1. 100% backward compatibility for legacy runs.jsonl without combat telemetry (D6=None/E0, D3/D5/D9 unchanged);
2. metrics.py extraction of summary.balance_telemetry (HTK/TTK, weakpoint breakpoints, sponge/oneshot,
   mistakes_to_die, instant_melt, wave_survival_curve, wave_hazard_spike_max, tempo/relief/upgrade, hitfeel tiers);
3. balance_audit.py B1-B6 scoring, 6 pathologies, narrative/non-combat N/A, SVG output & CLI `balance-audit`;
4. scorer.py fusion into D5 / D6 / D9 / D3 with explicit caps & Chinese deduction notes;
5. advice.py direct prescription injection (game-design-balance (balance-curve) & game-hit-feel-add),
   rules JSON 10-genre balance_audit_targets, and 3-engine probe method & mirror sync.
"""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from playtest_eval import advice  # noqa: E402
from playtest_eval import balance_audit  # noqa: E402
from playtest_eval import cli  # noqa: E402
from playtest_eval import schema  # noqa: E402
from playtest_eval.metrics import compute_metrics  # noqa: E402
from playtest_eval.scorer import score_evaluation  # noqa: E402


def _base_run(
    idx: int,
    persona: str,
    won: bool,
    *,
    duration_s: float = 120.0,
    death_cause: str | None = None,
    combat_telemetry: dict | None = None,
    extra: dict | None = None,
) -> dict:
    row = {
        "run_id": f"v16-{persona}-{idx:02d}",
        "persona": persona,
        "won": won,
        "duration_s": duration_s,
        "fps_avg": 60.0,
        "error_count": 0,
        "has_audio": True,
        "render_game_to_text": {"readonly": True},
        "invariants": {"ok": True},
    }
    if death_cause is not None:
        row["death_cause"] = death_cause
    if combat_telemetry is not None:
        row["combat_telemetry"] = combat_telemetry
    if extra:
        row.update(extra)
    return row


def _healthy_combat_runs() -> list[dict]:
    """Build realistic multi-persona combat runs with healthy B1-B6 telemetry."""
    runs: list[dict] = []
    idx = 1
    configs = [
        ("novice", False, "charger", 85.0, 0.20, 4, False, 0.75),
        ("novice", False, "archer", 92.0, 0.25, 5, False, 0.75),
        ("novice", True, None, 130.0, 0.30, None, False, 0.75),
        ("mid", False, "elite_knight", 105.0, 0.45, 5, False, 0.70),
        ("mid", True, None, 145.0, 0.50, None, False, 0.70),
        ("mid", True, None, 150.0, 0.55, None, False, 0.70),
        ("serious", True, None, 135.0, 0.78, None, False, 0.65),
        ("serious", True, None, 132.0, 0.82, None, False, 0.65),
        ("serious", True, None, 128.0, 0.85, None, False, 0.65),
        ("learning", True, None, 140.0, 0.60, None, False, 0.70),
    ]
    for persona, won, cause, dur, wp_rate, mtd, melt, upg_scale in configs:
        kills = [
            {"tier": "fodder", "hits_to_kill": 4, "ttk_s": 1.8, "weakpoint": False, "upgrade_tier": 0},
            {"tier": "fodder", "hits_to_kill": 3, "ttk_s": 1.4, "weakpoint": False, "upgrade_tier": 0},
            {"tier": "fodder", "hits_to_kill": 2, "ttk_s": 0.9, "weakpoint": True, "upgrade_tier": 0},
            {"tier": "fodder", "hits_to_kill": round(4 * upg_scale, 2), "ttk_s": 1.3, "weakpoint": False, "upgrade_tier": 1},
            {"tier": "elite", "hits_to_kill": 12, "ttk_s": 8.5, "weakpoint": False, "upgrade_tier": 1},
            {"tier": "boss", "hits_to_kill": 45, "ttk_s": 72.0, "weakpoint": True, "upgrade_tier": 1},
        ]
        waves = [
            {"wave": 1, "cleared": True, "damage_taken": 12.0, "kill_count": 8, "duration_s": 22.0, "relief_s": 4.0, "intensity": 1.0},
            {"wave": 2, "cleared": True, "damage_taken": 20.0, "kill_count": 12, "duration_s": 26.0, "relief_s": 4.5, "intensity": 1.8},
            {"wave": 3, "cleared": won, "damage_taken": 32.0 if won else 65.0, "kill_count": 15, "duration_s": 30.0, "relief_s": 5.0, "intensity": 2.4},
        ]
        hitfeel = [
            {"tier": "light", "hitstop_ms": 20.0, "time_s": 1.0},
            {"tier": "medium", "hitstop_ms": 45.0, "time_s": 2.2},
            {"tier": "heavy", "hitstop_ms": 80.0, "time_s": 4.5},
            {"tier": "finisher", "hitstop_ms": 110.0, "time_s": 7.0},
        ]
        ct = {
            "enemy_kills": kills,
            "weakpoint_hit_rate": wp_rate,
            "boss_phases_seen": 3 if won else 1,
            "boss_stagger_windows": 2,
            "mistakes_to_die": mtd,
            "instant_melt_death": melt,
            "wave_summaries": waves,
            "tempo_contrast_ratio": 2.2,
            "hitfeel_events": hitfeel,
        }
        runs.append(_base_run(idx, persona, won, duration_s=dur, death_cause=cause, combat_telemetry=ct))
        idx += 1
    return runs


class TestBackwardCompatibilityV16(unittest.TestCase):
    def test_legacy_runs_no_telemetry_keeps_v15_scores_exact(self) -> None:
        fx_runs = REPO_ROOT / "fixtures" / "sample-action-r1" / "runs.jsonl"
        metrics = compute_metrics(str(fx_runs))
        bt = metrics["summary"]["balance_telemetry"]
        self.assertFalse(bt["available"])
        self.assertIsNone(bt["fodder_htk_p50"])
        self.assertIsNone(bt["weakpoint_htk_reduction_ratio"])
        self.assertIsNone(bt["wave_hazard_spike_max"])

        scored = score_evaluation(metrics, {"genre": "action"}, None)
        # D6 strictly None / E0 when no combat telemetry and no manual override
        self.assertIsNone(scored["dimensions"]["D6"]["raw_score"])
        self.assertIsNone(scored["dimensions"]["D6"]["effective_score"])
        self.assertEqual(scored["dimensions"]["D6"]["evidence_level"], "E0")
        # D3 strictly None / E0
        self.assertIsNone(scored["dimensions"]["D3"]["effective_score"])
        self.assertEqual(scored["dimensions"]["D3"]["evidence_level"], "E0")
        # D9 matches v1.5 exact banding for loss_duration_p25_s=95.0, win_duration_p50_s=145.0 -> 5.0
        self.assertEqual(scored["dimensions"]["D9"]["effective_score"], 5.0)
        # No balance_audit injected on legacy runs
        self.assertNotIn("balance_audit", scored)

    def test_legacy_multi_persona_d5_unchanged(self) -> None:
        runs = [
            _base_run(1, "novice", False, death_cause="laser", duration_s=70.0),
            _base_run(2, "novice", False, death_cause="orb", duration_s=80.0),
            _base_run(3, "novice", False, death_cause="dash", duration_s=75.0),
            _base_run(4, "novice", True, duration_s=120.0),
            _base_run(5, "mid", True, duration_s=125.0),
            _base_run(6, "mid", True, duration_s=130.0),
            _base_run(7, "mid", False, death_cause="pit", duration_s=90.0),
            _base_run(8, "serious", True, duration_s=115.0),
            _base_run(9, "serious", True, duration_s=118.0),
            _base_run(10, "serious", True, duration_s=122.0),
        ]
        metrics = compute_metrics(runs)
        self.assertFalse(metrics["summary"]["balance_telemetry"]["available"])
        scored = score_evaluation(metrics, {"genre": "action"}, None)
        # 4 deaths across 4 causes (1 each), 10 scored runs -> eff_dc = (1+1.5)/(4+4.5)=0.294 <= 0.35 -> s_dc=5.0
        # novice=25%, mid=67%, skilled=100% -> healthy full gradient -> s_grad=5.0 -> D5=5.0
        self.assertEqual(scored["dimensions"]["D5"]["effective_score"], 5.0)
        self.assertIsNone(scored["dimensions"]["D6"]["effective_score"])


class TestBalanceTelemetryExtraction(unittest.TestCase):
    def test_extracts_all_balance_telemetry_fields(self) -> None:
        metrics = compute_metrics(_healthy_combat_runs())
        bt = metrics["summary"]["balance_telemetry"]
        self.assertTrue(bt["available"])
        self.assertEqual(bt["runs_with_telemetry"], 10)
        self.assertIsNotNone(bt["fodder_htk_p50"])
        self.assertGreaterEqual(bt["fodder_htk_p50"], 3.0)
        self.assertLessEqual(bt["fodder_htk_p50"], 4.0)
        self.assertIsNotNone(bt["fodder_htk_p90"])
        self.assertIsNotNone(bt["fodder_ttk_p50_s"])
        self.assertAlmostEqual(bt["weakpoint_htk_p50"], 2.0, places=2)
        self.assertIsNotNone(bt["weakpoint_hit_rate"])
        self.assertGreater(bt["skilled_weakpoint_hit_rate"], bt["novice_weakpoint_hit_rate"])
        self.assertAlmostEqual(
            bt["weakpoint_htk_reduction_ratio"],
            1.0 - bt["weakpoint_htk_p50"] / bt["fodder_htk_p50"],
            places=4,
        )
        self.assertAlmostEqual(bt["elite_htk_p50"], 12.0, places=2)
        self.assertAlmostEqual(bt["elite_ttk_p50_s"], 8.5, places=2)
        self.assertAlmostEqual(bt["boss_ttk_p50_s"], 72.0, places=2)
        self.assertEqual(bt["boss_phases_seen_max"], 3)
        self.assertAlmostEqual(bt["boss_stagger_windows_p50"], 2.0, places=2)
        self.assertAlmostEqual(bt["sponge_encounter_ratio"], 0.0, places=4)
        self.assertAlmostEqual(bt["trivial_oneshot_ratio"], 0.0, places=4)
        self.assertGreaterEqual(bt["mistakes_to_die_p50"], 4.0)
        self.assertAlmostEqual(bt["instant_melt_death_ratio"], 0.0, places=4)
        self.assertEqual(len(bt["wave_survival_curve"]), 3)
        self.assertIsNotNone(bt["wave_hazard_spike_max"])
        self.assertLess(bt["wave_hazard_spike_max"], 0.45)
        self.assertAlmostEqual(bt["tempo_contrast_ratio"], 2.2, places=2)
        self.assertGreaterEqual(bt["inter_wave_relief_p50_s"], 4.0)
        self.assertGreater(bt["upgrade_htk_improvement_rate"], 0.10)
        self.assertEqual(bt["hitfeel_tier_counts"]["light"], 10)
        self.assertEqual(bt["hitfeel_tier_counts"]["finisher"], 10)
        self.assertTrue(bt["hitfeel_tier_separation"])
        self.assertLessEqual(bt["hitstop_ms_per_s_p95"], 150.0)


class TestBalanceAuditAndCli(unittest.TestCase):
    def test_healthy_audit_scores_high_and_renders_svg(self) -> None:
        metrics = compute_metrics(_healthy_combat_runs())
        res = balance_audit.audit_balance(metrics, genre="action")
        self.assertTrue(res["applicable"])
        self.assertEqual(res["status"], "evaluated")
        for bdim in ("B1", "B2", "B3", "B4", "B5", "B6"):
            self.assertIn(bdim, res["dimensions"])
            self.assertGreaterEqual(res["dimensions"][bdim]["score"], 4.0, f"{bdim} should be >= 4.0")
        self.assertGreaterEqual(res["composite_score"], 4.2)
        self.assertEqual(res["pathologies"], [])

        svg = balance_audit.render_balance_audit_svg(res)
        self.assertIn("<svg", svg)
        self.assertIn("</svg>", svg)
        for bdim in ("B1", "B2", "B3", "B4", "B5", "B6"):
            self.assertIn(bdim, svg)

    def test_all_six_pathologies_detected(self) -> None:
        # Construct runs triggering all 6 pathologies across two sets:
        # Set A: sponge_enemy + dead_weakpoint + difficulty_cliff + monotonic_exhaustion + hitfeel_desync
        bad_runs = []
        for i in range(1, 11):
            cleared_w3 = (i == 1)  # 90% fail on wave 3 vs 10% fail on wave 2 -> spike 0.80 > 0.70
            bad_runs.append(
                _base_run(
                    i,
                    "mid" if i <= 5 else "serious",
                    cleared_w3,
                    duration_s=90.0,
                    death_cause="wave3_wall" if not cleared_w3 else None,
                    combat_telemetry={
                        "enemy_kills": [
                            {"tier": "fodder", "hits_to_kill": 14, "ttk_s": 9.5, "weakpoint": False},
                            {"tier": "fodder", "hits_to_kill": 14, "ttk_s": 9.2, "weakpoint": True},
                            {"tier": "elite", "hits_to_kill": 36, "ttk_s": 38.0, "weakpoint": False},
                        ],
                        "weakpoint_hit_rate": 0.40,
                        "mistakes_to_die": 1,
                        "instant_melt_death": True,
                        "wave_summaries": [
                            {"wave": 1, "cleared": True, "damage_taken": 10.0, "kill_count": 6, "duration_s": 20.0, "relief_s": 0.2, "intensity": 2.0},
                            {"wave": 2, "cleared": i != 2, "damage_taken": 15.0, "kill_count": 8, "duration_s": 20.0, "relief_s": 0.3, "intensity": 2.1},
                            {"wave": 3, "cleared": cleared_w3, "damage_taken": 95.0, "kill_count": 2, "duration_s": 12.0, "relief_s": 0.2, "intensity": 2.15},
                        ],
                        "tempo_contrast_ratio": 1.08,
                        "hitfeel_events": [
                            {"tier": "light", "hitstop_ms": 180.0, "time_s": 1.0},
                            {"tier": "light", "hitstop_ms": 180.0, "time_s": 1.2},
                        ],
                    },
                )
            )
        res_a = balance_audit.audit_balance(compute_metrics(bad_runs), genre="action")
        codes_a = {p["code"] for p in res_a["pathologies"]}
        self.assertIn("sponge_enemy", codes_a)
        self.assertIn("dead_weakpoint", codes_a)
        self.assertIn("difficulty_cliff", codes_a)
        self.assertIn("monotonic_exhaustion", codes_a)
        self.assertIn("hitfeel_desync", codes_a)
        self.assertLessEqual(res_a["dimensions"]["B1"]["score"], 2.5)
        self.assertLessEqual(res_a["dimensions"]["B2"]["score"], 2.5)
        self.assertLessEqual(res_a["dimensions"]["B4"]["score"], 2.5)
        self.assertLessEqual(res_a["dimensions"]["B5"]["score"], 2.5)
        self.assertLessEqual(res_a["dimensions"]["B6"]["score"], 3.0)

        # Set B: trivial_oneshot
        oneshot_runs = [
            _base_run(
                i,
                "mid",
                True,
                combat_telemetry={
                    "enemy_kills": [
                        {"tier": "fodder", "hits_to_kill": 1, "ttk_s": 0.2, "weakpoint": False},
                        {"tier": "fodder", "hits_to_kill": 1, "ttk_s": 0.2, "weakpoint": False},
                        {"tier": "fodder", "hits_to_kill": 1, "ttk_s": 0.2, "weakpoint": False},
                    ]
                },
            )
            for i in range(1, 6)
        ]
        res_b = balance_audit.audit_balance(compute_metrics(oneshot_runs), genre="action")
        codes_b = {p["code"] for p in res_b["pathologies"]}
        self.assertIn("trivial_oneshot", codes_b)
        self.assertLessEqual(res_b["dimensions"]["B1"]["score"], 2.5)

    def test_narrative_genre_auto_not_applicable(self) -> None:
        res = balance_audit.audit_balance(compute_metrics(_healthy_combat_runs()), genre="narrative")
        self.assertFalse(res["applicable"])
        self.assertEqual(res["status"], "not_applicable")
        self.assertIsNone(res["composite_score"])
        for bdim in ("B1", "B2", "B3", "B4", "B5", "B6"):
            self.assertEqual(res["dimensions"][bdim]["status"], "not_applicable")
            self.assertIsNone(res["dimensions"][bdim]["score"])

    def test_cli_balance_audit_subcommand_accepts_runs_and_metrics_and_emits_svg(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tdir = Path(tmp)
            runs_p = tdir / "runs.jsonl"
            runs_p.write_text(
                "\n".join(json.dumps(r, ensure_ascii=False) for r in _healthy_combat_runs()) + "\n",
                encoding="utf-8",
            )
            out_json = tdir / "balance-audit.json"
            out_svg = tdir / "balance-audit.svg"
            rc = cli.main(
                [
                    "balance-audit",
                    str(runs_p),
                    "--config",
                    str(REPO_ROOT / "configs" / "genre-action.yaml"),
                    "--svg",
                    str(out_svg),
                    "--out",
                    str(out_json),
                ]
            )
            self.assertEqual(rc, 0)
            self.assertTrue(out_json.is_file())
            self.assertTrue(out_svg.is_file())
            doc = json.loads(out_json.read_text(encoding="utf-8"))
            self.assertEqual(doc["genre"], "action")
            self.assertTrue(doc["applicable"])
            self.assertIn("B6", doc["dimensions"])
            self.assertIn("<svg", out_svg.read_text(encoding="utf-8"))

            # Also accept precomputed metrics.json
            met_p = tdir / "metrics.json"
            met_p.write_text(json.dumps(compute_metrics(str(runs_p)), ensure_ascii=False), encoding="utf-8")
            out_json2 = tdir / "balance-audit-from-metrics.json"
            rc2 = cli.main(["balance-audit", str(met_p), "--out", str(out_json2)])
            self.assertEqual(rc2, 0)
            doc2 = json.loads(out_json2.read_text(encoding="utf-8"))
            self.assertEqual(doc2["composite_score"], doc["composite_score"])


class TestScorerMultiDimFusion(unittest.TestCase):
    def test_d5_d6_d9_d3_fusion_with_healthy_and_pathological_telemetry(self) -> None:
        # Healthy combat telemetry -> D6 auto E3 high score, D5/D9 high, D3 stays uncapped
        m_good = compute_metrics(_healthy_combat_runs())
        ev_d3 = {"dimensions": {"D3": {"score": 4.0, "evidence": "E2"}}}
        sc_good = score_evaluation(m_good, {"genre": "action"}, None, evidence=ev_d3)
        self.assertGreaterEqual(sc_good["dimensions"]["D5"]["effective_score"], 4.0)
        self.assertEqual(sc_good["dimensions"]["D6"]["evidence_level"], "E3")
        self.assertGreaterEqual(sc_good["dimensions"]["D6"]["effective_score"], 4.0)
        self.assertGreaterEqual(sc_good["dimensions"]["D9"]["effective_score"], 4.0)
        self.assertEqual(sc_good["dimensions"]["D3"]["effective_score"], 4.0)

        # Pathological telemetry: sponge + cliff + dead weakpoint + monotonic exhaustion + hitfeel desync
        bad_runs = []
        for i in range(1, 11):
            won = i in (7, 8, 9)
            bad_runs.append(
                _base_run(
                    i,
                    "novice" if i <= 3 else ("mid" if i <= 6 else "serious"),
                    won,
                    duration_s=100.0 if won else 95.0,
                    death_cause=["a", "b", "c", "d"][i % 4] if not won else None,
                    combat_telemetry={
                        "enemy_kills": [
                            {"tier": "fodder", "hits_to_kill": 13, "ttk_s": 8.0, "weakpoint": False},
                            {"tier": "fodder", "hits_to_kill": 13, "ttk_s": 7.9, "weakpoint": True},
                        ],
                        "weakpoint_hit_rate": 0.35,
                        "mistakes_to_die": 1,
                        "instant_melt_death": True,
                        "wave_summaries": [
                            {"wave": 1, "cleared": True, "damage_taken": 10.0, "kill_count": 5, "duration_s": 20.0, "relief_s": 0.2, "intensity": 2.0},
                            {"wave": 2, "cleared": False if i <= 8 else True, "damage_taken": 90.0, "kill_count": 2, "duration_s": 15.0, "relief_s": 0.2, "intensity": 2.05},
                        ],
                        "tempo_contrast_ratio": 1.05,
                        "hitfeel_events": [
                            {"tier": "light", "hitstop_ms": 170.0, "time_s": 1.0},
                            {"tier": "light", "hitstop_ms": 170.0, "time_s": 1.1},
                        ],
                    },
                )
            )
        m_bad = compute_metrics(bad_runs)
        sc_bad = score_evaluation(m_bad, {"genre": "action"}, None, evidence=ev_d3)

        # D5 clearly penalized with Chinese deduction note
        d5 = sc_bad["dimensions"]["D5"]
        self.assertLessEqual(d5["effective_score"], 3.0)
        self.assertTrue(any(tok in d5["deduction_note"] for tok in ("海绵", "陡墙", "数值曲线")))

        # D6 dead weakpoint -> low score / cap notice
        d6 = sc_bad["dimensions"]["D6"]
        self.assertEqual(d6["evidence_level"], "E3")
        self.assertLessEqual(d6["effective_score"], 2.5)
        self.assertIn("弱点", d6["deduction_note"])

        # D9 monotonic exhaustion -> clearly lower than baseline 5.0 (loss_p25=95s alone would be 5.0)
        d9 = sc_bad["dimensions"]["D9"]
        self.assertLessEqual(d9["effective_score"], 3.5)
        self.assertTrue(any(tok in d9["deduction_note"] for tok in ("平推", "喘息", "节奏")))

        # D3 hitfeel desync (hitstop > 300ms/s & single tier) -> capped at 3.5 with explicit warning
        d3 = sc_bad["dimensions"]["D3"]
        self.assertLessEqual(d3["effective_score"], 3.5)
        self.assertTrue(any(tok in d3["deduction_note"] for tok in ("顿帧", "档位", "打击感")))


class TestAdviceAndProbesAndRulesV16(unittest.TestCase):
    def test_advice_injects_balance_prescriptions_and_bridges(self) -> None:
        bad_runs = [
            _base_run(
                i,
                "mid",
                False,
                duration_s=60.0,
                death_cause="wall",
                combat_telemetry={
                    "enemy_kills": [
                        {"tier": "fodder", "hits_to_kill": 15, "ttk_s": 10.0, "weakpoint": False},
                        {"tier": "fodder", "hits_to_kill": 15, "ttk_s": 9.8, "weakpoint": True},
                    ],
                    "weakpoint_hit_rate": 0.30,
                    "mistakes_to_die": 1,
                    "instant_melt_death": True,
                    "wave_summaries": [
                        {"wave": 1, "cleared": True, "damage_taken": 10.0, "kill_count": 5, "duration_s": 20.0, "relief_s": 0.2, "intensity": 2.0},
                        {"wave": 2, "cleared": False, "damage_taken": 90.0, "kill_count": 1, "duration_s": 10.0, "relief_s": 0.2, "intensity": 2.05},
                    ],
                    "tempo_contrast_ratio": 1.05,
                    "hitfeel_events": [
                        {"tier": "light", "hitstop_ms": 200.0, "time_s": 1.0},
                        {"tier": "light", "hitstop_ms": 180.0, "time_s": 1.1},
                    ],
                },
            )
            for i in range(1, 6)
        ]
        metrics = compute_metrics(bad_runs)
        ev = {"dimensions": {"D3": {"score": 4.0, "evidence": "E2"}}}
        scores = score_evaluation(metrics, {"genre": "action"}, None, evidence=ev)

        adv = advice.build_advice(metrics, scores, genre="action")
        items = adv["items"]
        d5_items = [it for it in items if "D5" in (it.get("dimensions_targeted") or [])]
        d6_items = [it for it in items if "D6" in (it.get("dimensions_targeted") or [])]
        d3_items = [it for it in items if "D3" in (it.get("dimensions_targeted") or [])]
        self.assertTrue(d5_items, "expected D5 improvement item")
        self.assertTrue(d6_items, "expected D6 improvement item")
        self.assertTrue(d3_items, "expected D3 improvement item")

        self.assertIn("game-design-balance (balance-curve)", d5_items[0]["bridge_skill"])
        self.assertTrue(any(tok in d5_items[0]["change"] for tok in ("海绵", "HTK", "陡墙")))
        self.assertIn("game-design-balance (balance-curve)", d6_items[0]["bridge_skill"])
        self.assertIn("弱点", d6_items[0]["change"])
        self.assertIn("game-hit-feel-add", d3_items[0]["bridge_skill"])
        self.assertTrue(any(tok in d3_items[0]["change"] for tok in ("顿帧", "档位")))

        # Also works when metrics=None and balance_audit is embedded inside scores
        adv_from_scores = advice.build_advice(None, scores, genre="action")
        d5_s = [it for it in adv_from_scores["items"] if "D5" in (it.get("dimensions_targeted") or [])]
        self.assertTrue(d5_s and "game-design-balance (balance-curve)" in d5_s[0]["bridge_skill"])

    def test_rules_json_has_balance_audit_targets_for_all_10_genres(self) -> None:
        rules = schema.load_rules_json()
        for g in schema.VALID_GENRES:
            spec = rules["genres"][g]
            self.assertIn("balance_audit_targets", spec, f"missing balance_audit_targets for {g}")
            self.assertIn("applicable", spec["balance_audit_targets"])
        self.assertFalse(rules["genres"]["narrative"]["balance_audit_targets"]["applicable"])
        self.assertTrue(rules["genres"]["action"]["balance_audit_targets"]["applicable"])

    def test_three_engine_probes_have_balance_methods_and_byte_sync(self) -> None:
        mirrors = (
            ("godot/playtest_telemetry.gd", ("record_enemy_kill", "record_wave_summary", "record_hitfeel_event")),
            ("phaser/playtest-telemetry.js", ("record_enemy_kill", "record_wave_summary", "record_hitfeel_event")),
            ("unity/PlaytestTelemetry.cs", ("RecordEnemyKill", "RecordWaveSummary", "RecordHitfeelEvent")),
        )
        for rel, tokens in mirrors:
            src = REPO_ROOT / "code" / rel
            dst = REPO_ROOT / "skills" / "game-playtest-run" / "examples" / rel
            self.assertTrue(src.is_file(), f"missing {src}")
            self.assertTrue(dst.is_file(), f"missing {dst}")
            text = src.read_text(encoding="utf-8")
            for tok in tokens:
                self.assertIn(tok, text, f"{rel} missing {tok}")
            self.assertEqual(src.read_bytes(), dst.read_bytes(), f"mirror drift: {rel}")

        # Verify Phaser probe executes cleanly under Node and emits combat_telemetry
        phaser_path = (REPO_ROOT / "code" / "phaser" / "playtest-telemetry.js").as_uri()
        node_code = (
            f"import('{phaser_path}').then(({{ PlaytestTelemetry }}) => {{"
            "const t = new PlaytestTelemetry({ persona: 'mid' });"
            "t.beginRun('node-v16-1');"
            "t.recordFrameMs(16.6); t.recordFrameMs(16.7);"
            "t.record_enemy_kill('fodder', 3, 1.5, false);"
            "t.record_enemy_kill('fodder', 2, 0.9, true);"
            "t.record_wave_summary(1, true, 12, 8, 22, 4.0);"
            "t.record_hitfeel_event('heavy', 75, 3.2);"
            "console.log(t.endRun('win'));"
            "});"
        )
        proc = subprocess.run(["node", "-e", node_code], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        row = json.loads(proc.stdout.strip())
        self.assertIn("combat_telemetry", row)
        self.assertEqual(len(row["combat_telemetry"]["enemy_kills"]), 2)
        self.assertEqual(len(row["combat_telemetry"]["wave_summaries"]), 1)
        self.assertEqual(len(row["combat_telemetry"]["hitfeel_events"]), 1)


if __name__ == "__main__":
    unittest.main()
