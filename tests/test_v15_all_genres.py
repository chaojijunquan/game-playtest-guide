#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TDD suite for game-playtest-guide v1.5 unified 10-genre coverage and D9 short-session banding.

Covers:
1. schema.VALID_GENRES (10 canonical genres aligned 100% with game-design-guide v1.2),
   schema.GENRE_ALIASES (30+ aliases), and schema.normalize_genre;
2. data/playtest-rules.v1.2.json genres, genre_aliases, video_dynamic_eval.genre_profiles,
   hit_feel_eval.genre_modes, configs/genre-*.yaml, configs/anchors-*.yaml, and skill mirrors;
3. scorer.py: genre alias resolution, D4 substitutes for tower-defense & narrative,
   default_not_applicable_dims for narrative (auto-exclude D3/D8 with renormalization, while
   preserving explicit evidence or applicable video_eval scores);
4. scorer.py: D9 short-session proportional banding (15 <= win_p50 <= 75 via win_duration_p50_s
   or evidence.metrics.target_session_s) with 100% backward compatibility for >75s / None;
5. video_scorer.py, video_probe.py, video_recorder.py, and advice.py across all 10 genres
   and aliases, including design_prescription_handoff canonical genre propagation.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from playtest_eval import advice  # noqa: E402
from playtest_eval import schema  # noqa: E402
from playtest_eval import scorer  # noqa: E402
from playtest_eval import video_io  # noqa: E402
from playtest_eval import video_probe  # noqa: E402
from playtest_eval import video_recorder  # noqa: E402
from playtest_eval import video_scorer  # noqa: E402

EXPECTED_10_GENRES = (
    "action",
    "platformer",
    "shooter",
    "card-rpg",
    "tower-defense",
    "management",
    "survival-crafting",
    "puzzle",
    "narrative",
    "pvp-party",
)


def _base_all_dims(score: float = 4.0) -> dict:
    dims = {
        d: {"evidence": "E3", "score": score}
        for d in ("D1", "D2", "D3", "D4", "D5", "D6", "D7", "D8", "D9", "D10", "D11B", "D12")
    }
    dims["D11A"] = {
        "evidence": "E3",
        "score": score,
        "reason": "ok",
        "reference": "shots/d11a.png",
        "subanchors": {
            k: {"evidence": "E3", "score": score, "reason": "ok", "reference": f"shots/{k}.png"}
            for k in ("A1", "A2", "A3", "A4", "A5", "A6")
        },
    }
    return dims


class TestSchemaAndRulesAll10Genres(unittest.TestCase):
    def test_schema_exports_10_genres_and_30_plus_aliases(self) -> None:
        self.assertEqual(schema.VALID_GENRES, EXPECTED_10_GENRES)
        self.assertGreaterEqual(len(schema.GENRE_ALIASES), 30)

        alias_cases = {
            "roguelite": "action",
            "bullet-heaven": "action",
            "metroidvania": "platformer",
            "precision-platformer": "platformer",
            "fps": "shooter",
            "twin-stick": "shooter",
            "deckbuilder": "card-rpg",
            "turn-based": "card-rpg",
            "td": "tower-defense",
            "auto-battler": "tower-defense",
            "auto_chess": "tower-defense",
            "simulation": "management",
            "city-builder": "management",
            "sandbox": "survival-crafting",
            "open-world-survival": "survival-crafting",
            "match-3": "puzzle",
            "sokoban": "puzzle",
            "visual-novel": "narrative",
            "vn": "narrative",
            "dating-sim": "narrative",
            "pvp": "pvp-party",
            "co-op": "pvp-party",
            "battle-royale": "pvp-party",
            "racing": "pvp-party",
        }
        for raw, expected in alias_cases.items():
            self.assertEqual(schema.normalize_genre(raw), expected, f"alias {raw!r} -> {expected!r}")
        for canonical in EXPECTED_10_GENRES:
            self.assertEqual(schema.normalize_genre(canonical), canonical)
            self.assertEqual(schema.normalize_genre(canonical.upper()), canonical)
        self.assertEqual(schema.normalize_genre(None), "action")
        self.assertEqual(schema.normalize_genre("unknown-genre"), "action")

    def test_rules_json_and_configs_cover_all_10_genres(self) -> None:
        rules = schema.load_rules_json()
        self.assertEqual(set(rules["genres"].keys()), set(EXPECTED_10_GENRES))
        self.assertGreaterEqual(len(rules.get("genre_aliases", {})), 30)
        self.assertEqual(
            set(rules["video_dynamic_eval"]["genre_profiles"].keys()),
            set(EXPECTED_10_GENRES),
        )
        self.assertEqual(
            set(rules["hit_feel_eval"]["genre_modes"].keys()),
            set(EXPECTED_10_GENRES),
        )

        # Narrative defaults
        nar = rules["genres"]["narrative"]
        self.assertEqual(nar["core_dims"], ["D1", "D6", "D9", "D11B"])
        self.assertEqual(nar["default_not_applicable_dims"], ["D3", "D8"])
        self.assertEqual(nar["d4_substitute"]["metric"], "choice_consequence_foreshadow_rate")
        self.assertEqual(rules["hit_feel_eval"]["genre_modes"]["narrative"], "not_applicable")
        self.assertEqual(rules["video_dynamic_eval"]["genre_profiles"]["narrative"]["static_area_ratio_max"], 0.85)

        # Tower-defense defaults
        td = rules["genres"]["tower-defense"]
        self.assertEqual(td["core_dims"], ["D1", "D5", "D6", "D9"])
        self.assertEqual(td["d4_substitute"]["metric"], "wave_preview_and_counter_readability")
        self.assertEqual(rules["hit_feel_eval"]["genre_modes"]["tower-defense"], "turnbased_four_beat")
        self.assertEqual(rules["video_dynamic_eval"]["genre_profiles"]["tower-defense"]["static_area_ratio_max"], 0.6)

        # Config files & skill mirrors exist and are valid JSON
        for genre in EXPECTED_10_GENRES:
            cfg_path = REPO_ROOT / "configs" / f"genre-{genre}.yaml"
            skill_cfg = REPO_ROOT / "skills" / "game-playtest-eval" / "configs" / f"genre-{genre}.yaml"
            self.assertTrue(cfg_path.is_file(), f"missing {cfg_path}")
            self.assertTrue(skill_cfg.is_file(), f"missing mirror {skill_cfg}")
            self.assertEqual(cfg_path.read_bytes(), skill_cfg.read_bytes())
            doc = json.loads(cfg_path.read_text(encoding="utf-8"))
            self.assertEqual(doc["genre"], genre)

        for anc_name in ("anchors-tower-defense.yaml", "anchors-narrative.yaml"):
            root_anc = REPO_ROOT / "configs" / anc_name
            skill_anc = REPO_ROOT / "skills" / "game-playtest-eval" / "configs" / anc_name
            self.assertTrue(root_anc.is_file(), f"missing {root_anc}")
            self.assertTrue(skill_anc.is_file(), f"missing mirror {skill_anc}")
            self.assertEqual(root_anc.read_bytes(), skill_anc.read_bytes())


class TestScorerNewGenresAndD9ShortSession(unittest.TestCase):
    def test_d4_substitute_for_tower_defense_and_narrative_via_aliases(self) -> None:
        ev_td = {
            "metrics": {
                "wave_preview_and_counter_readability": {
                    "value": 0.96,
                    "reference": "shots/wave-preview.png",
                    "reason": "96% waves previewed",
                }
            }
        }
        res_td = scorer.score_evaluation({"summary": {}}, {"genre": "auto-battler"}, None, evidence=ev_td)
        self.assertEqual(res_td["genre"], "tower-defense")
        self.assertEqual(res_td["dimensions"]["D4"]["effective_score"], 5.0)

        ev_nar = {
            "metrics": {
                "choice_consequence_foreshadow_rate": {
                    "value": 0.80,
                    "reference": "script/ch1.md",
                    "reason": "80% foreshadowed",
                }
            }
        }
        res_nar = scorer.score_evaluation({"summary": {}}, {"genre": "vn"}, None, evidence=ev_nar)
        self.assertEqual(res_nar["genre"], "narrative")
        self.assertEqual(res_nar["dimensions"]["D4"]["effective_score"], 4.0)

    def test_narrative_default_not_applicable_dims_and_hybrid_override(self) -> None:
        dims = _base_all_dims(4.0)
        del dims["D3"]
        del dims["D8"]
        res = scorer.score_evaluation({"summary": {}}, {"genre": "visual-novel"}, None, evidence={"dimensions": dims})
        self.assertEqual(res["genre"], "narrative")
        self.assertTrue(res["dimensions"]["D3"]["not_applicable"])
        self.assertTrue(res["dimensions"]["D8"]["not_applicable"])
        self.assertIn("D3", res["weighted"]["not_applicable"])
        self.assertIn("D8", res["weighted"]["not_applicable"])
        self.assertEqual(res["weighted"]["applicable_weight"], 88)
        self.assertFalse(res["weighted"]["incomplete"])
        self.assertAlmostEqual(res["weighted"]["total"], 4.0, places=4)

        # Hybrid VN with explicit D8 score keeps D8 active while D3 stays N/A
        dims_hybrid = _base_all_dims(4.0)
        del dims_hybrid["D3"]
        dims_hybrid["D8"] = {"evidence": "E3", "score": 5.0}
        res_hybrid = scorer.score_evaluation(
            {"summary": {}}, {"genre": "narrative"}, None, evidence={"dimensions": dims_hybrid}
        )
        self.assertTrue(res_hybrid["dimensions"]["D3"]["not_applicable"])
        self.assertFalse(res_hybrid["dimensions"]["D8"]["not_applicable"])
        self.assertEqual(res_hybrid["weighted"]["applicable_weight"], 92)
        self.assertAlmostEqual(res_hybrid["weighted"]["total"], (88 * 4.0 + 4 * 5.0) / 92.0, places=4)

        # Hybrid VN with applicable video_eval hit_feel_scorecard keeps D3 active
        video_hit = {
            "hit_feel_scorecard": {"applicable": True, "mode": "full", "composite": 3.5},
            "evidence_patch": {
                "dimension_evidence": {
                    "D3": {
                        "suggested_score": 3.5,
                        "raw_hit_feel_composite": 3.5,
                        "hit_feel_mode": "full",
                        "evidence_level": "E2",
                        "reference": "clip.mp4#f0-f120",
                    }
                }
            },
        }
        res_vid = scorer.score_evaluation(
            {"summary": {}},
            {"genre": "narrative"},
            None,
            evidence={"dimensions": dims},
            video_eval=video_hit,
        )
        self.assertFalse(res_vid["dimensions"]["D3"]["not_applicable"])
        self.assertEqual(res_vid["dimensions"]["D3"]["effective_score"], 3.5)

    def test_d9_short_session_ratio_banding_and_regular_compat(self) -> None:
        # 60s target session (via win_duration_p50_s): loss_p25 = 48s -> ratio 0.80 >= 0.75 -> 5.0
        r5 = scorer.score_evaluation(
            {"summary": {"loss_duration_p25_s": 48.0, "win_duration_p50_s": 60.0}},
            {"genre": "action"},
            None,
        )["dimensions"]["D9"]
        self.assertEqual(r5["effective_score"], 5.0)
        self.assertIn("短局", r5["deduction_note"])
        self.assertIn("80%", r5["deduction_note"])

        # 60s target session via evidence.metrics.target_session_s: loss_p25 = 38s -> ratio 0.633 >= 0.60 -> 4.0
        r4 = scorer.score_evaluation(
            {"summary": {"loss_duration_p25_s": 38.0}},
            {"genre": "pvp-party"},
            None,
            evidence={"metrics": {"target_session_s": {"value": 60.0, "reference": "brief.json", "reason": "60s mode"}}},
        )["dimensions"]["D9"]
        self.assertEqual(r4["effective_score"], 4.0)
        self.assertFalse(any("缺少子指标" in c for c in r4["cap_reasons"]))

        # 60s target session: loss_p25 = 24s -> ratio 0.40 -> 3.0; 15s -> 0.25 -> 2.0; 10s -> 0.167 -> 1.0
        for loss_s, expected in ((24.0, 3.0), (15.0, 2.0), (10.0, 1.0)):
            d9 = scorer.score_evaluation(
                {"summary": {"loss_duration_p25_s": loss_s, "win_duration_p50_s": 60.0}},
                {"genre": "action"},
                None,
            )["dimensions"]["D9"]
            self.assertEqual(d9["effective_score"], expected, f"loss={loss_s}s/60s -> {expected}")

        # Regular session >75s preserves original absolute banding (48s -> 3.0, not 4.0/5.0)
        reg = scorer.score_evaluation(
            {"summary": {"loss_duration_p25_s": 48.0, "win_duration_p50_s": 120.0}},
            {"genre": "action"},
            None,
        )["dimensions"]["D9"]
        self.assertEqual(reg["effective_score"], 3.0)
        self.assertNotIn("短局", reg["deduction_note"])

        # Missing win_duration_p50_s still applies 4.5 missing-submetric cap
        miss = scorer.score_evaluation(
            {"summary": {"loss_duration_p25_s": 95.0}},
            {"genre": "action"},
            None,
        )["dimensions"]["D9"]
        self.assertEqual(miss["raw_score"], 5.0)
        self.assertEqual(miss["effective_score"], 4.5)


class TestVideoAndAdviceAll10Genres(unittest.TestCase):
    def test_video_scorer_and_recorder_support_all_10_genres(self) -> None:
        self.assertEqual(video_scorer.VALID_GENRES, EXPECTED_10_GENRES)
        adapter = video_io.SyntheticVideoFactory.build_memory_adapter("static_card_board", width=160, height=90)
        probe = video_probe.probe_video(adapter, genre="narrative", generate_sheets=False)

        # Narrative: static_max=0.85, exempt from A4 3.0 cap, hit-feel not_applicable
        res_nar = video_scorer.score_video_probe(probe, genre="visual-novel", hit_feel="auto")
        self.assertEqual(res_nar["genre"], "narrative")
        self.assertFalse(res_nar["hit_feel_scorecard"]["applicable"])
        self.assertTrue(res_nar["evidence_patch"]["dimension_evidence"]["D11A"]["A4"]["genre_exemption"])

        # Platformer / shooter / pvp-party: 60fps default, hit_feel full, A4 cap active
        for g_alias, canonical in (("metroidvania", "platformer"), ("fps", "shooter"), ("co-op", "pvp-party")):
            res_g = video_scorer.score_video_probe(probe, genre=g_alias, hit_feel="auto")
            self.assertEqual(res_g["genre"], canonical)
            self.assertEqual(res_g["hit_feel_scorecard"]["mode"], "full")
            self.assertFalse(res_g["evidence_patch"]["dimension_evidence"]["D11A"]["A4"]["genre_exemption"])
            self.assertEqual(video_recorder.default_fps_for_genre(g_alias), 60)

        # Tower-defense: 30fps default, turnbased_four_beat, exempt from A4 cap
        res_td = video_scorer.score_video_probe(probe, genre="td", hit_feel="auto")
        self.assertEqual(res_td["genre"], "tower-defense")
        self.assertEqual(res_td["hit_feel_scorecard"]["mode"], "turnbased_four_beat")
        self.assertTrue(res_td["evidence_patch"]["dimension_evidence"]["D11A"]["A4"]["genre_exemption"])
        self.assertEqual(video_recorder.default_fps_for_genre("td"), 30)

        # Survival-crafting: 30fps default, hit_feel full, exempt from A4 40% cap
        res_sc = video_scorer.score_video_probe(probe, genre="sandbox", hit_feel="auto")
        self.assertEqual(res_sc["genre"], "survival-crafting")
        self.assertEqual(res_sc["hit_feel_scorecard"]["mode"], "full")
        self.assertTrue(res_sc["evidence_patch"]["dimension_evidence"]["D11A"]["A4"]["genre_exemption"])
        self.assertEqual(video_recorder.default_fps_for_genre("sandbox"), 30)

    def test_advice_covers_10_genres_and_handoff_canonical_genre(self) -> None:
        self.assertEqual(advice.GENRES, EXPECTED_10_GENRES)
        ev = {"dimensions": _base_all_dims(4.5)}
        ev["dimensions"]["D1"] = {"evidence": "E3", "score": 2.5}
        ev["dimensions"]["D6"] = {"evidence": "E3", "score": 2.5}
        for raw_alias, canonical in (
            ("metroidvania", "platformer"),
            ("fps", "shooter"),
            ("td", "tower-defense"),
            ("sandbox", "survival-crafting"),
            ("vn", "narrative"),
            ("party", "pvp-party"),
        ):
            primary = scorer.score_evaluation({"summary": {}}, {"genre": raw_alias}, None, evidence=ev)
            adv = advice.build_advice({"summary": {}}, primary, evidence=ev, genre=raw_alias)
            self.assertEqual(adv["genre"], canonical)
            self.assertIn(f"--genre {canonical}", adv["design_prescription_handoff"]["command"])
            # Ensure genre-specific playbook exists for D1/D6
            self.assertIn(canonical, advice.DIM_PLAYBOOK["D1"])


if __name__ == "__main__":
    unittest.main()
