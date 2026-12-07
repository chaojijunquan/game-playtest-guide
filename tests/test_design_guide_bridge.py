#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TDD contract tests for five-repo bridge with game-design-guide.

Covers:
1. `advice.build_advice` `playability_vs_fun` dual-axis diagnosis and top Markdown block;
2. `DIM_PLAYBOOK` cross-repo routing (`D1`, `D4/D6/D7/D8`, `D5/D9/D10`, active `P0`,
   while preserving `D3`, `D11A.A5`, `D12`);
3. `design_prescription_handoff` JSON field and Markdown handoff block;
4. `tasks.detect_bridge_hints` precision routing for `game-design-loop`,
   `game-design-balance`, `game-design-review`, without regressing `D3`/`D11A.A5`.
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
from playtest_eval import tasks  # noqa: E402
from playtest_eval.config_loader import load_config  # noqa: E402
from playtest_eval.metrics import compute_metrics  # noqa: E402
from playtest_eval.scorer import score_evaluation  # noqa: E402

FX = REPO_ROOT / "fixtures" / "sample-action-r1"


def _dims(**overrides):
    base = {
        d: {"evidence": "E3", "score": 4.5}
        for d in ("D1", "D2", "D3", "D4", "D5", "D6", "D7", "D8", "D9", "D10", "D11B", "D12")
    }
    base["D11A"] = {
        "evidence": "E3",
        "score": 4.5,
        "reason": "实机六子锚点",
        "reference": "shots/d11a.png",
        "subanchors": {
            k: {"evidence": "E3", "score": 4.5, "reason": "ok", "reference": f"shots/{k}.png"}
            for k in ("A1", "A2", "A3", "A4", "A5", "A6")
        },
    }
    for k, v in overrides.items():
        base[k] = v
    return {"dimensions": base}


class TestDesignGuideBridge(unittest.TestCase):
    def setUp(self) -> None:
        self.metrics = compute_metrics(str(FX / "runs.jsonl"))
        self.config = load_config(str(REPO_ROOT / "configs" / "art-first-internal.yaml"))

    def _advise(self, evidence, findings=None, genre="action"):
        primary = score_evaluation(self.metrics, self.config, None, evidence=evidence)
        return advice.build_advice(
            self.metrics,
            primary,
            config=self.config,
            evidence=evidence,
            findings=findings,
            genre=genre,
        )

    def test_playability_vs_fun_fix_playability_blockers_first(self) -> None:
        ev = _dims(
            D1={"evidence": "E3", "score": 2.5},
            D12={"evidence": "E3", "score": 2.5},
            D6={"evidence": "E3", "score": 2.5},
        )
        adv = self._advise(ev, genre="action")
        axis = adv.get("playability_vs_fun")
        self.assertIsInstance(axis, dict, "advice must include playability_vs_fun")
        self.assertEqual(axis["stage_verdict"], "fix_playability_blockers_first")
        # D1=2.5, D2=4.5, D4=4.5, D12=2.5 -> avg 3.5
        self.assertAlmostEqual(axis["playability_score"], 3.5, places=2)
        # D3=4.0(capped), D5=4.5, D6=2.5, D7=4.5, D8=4.5, D9=4.5, D10=4.0(capped) -> avg ~4.07
        self.assertIsNotNone(axis["fun_depth_score"])
        self.assertLess(axis["playability_score"], 4.0)

        md = advice.render_advice_markdown(adv)
        top = md.split("## 1.")[0]
        self.assertIn("可玩度 vs 好玩度双轴诊断", top)
        self.assertIn("fix_playability_blockers_first", top)

    def test_playability_vs_fun_deepen_fun_via_design_guide(self) -> None:
        ev = _dims(
            D6={"evidence": "E3", "score": 2.5, "reason": "存在明显支配策略"},
            D8={"evidence": "E3", "score": 2.5, "reason": "局内构筑只有数值加减"},
            D5={"evidence": "E3", "score": 3.0, "reason": "中段陡坡"},
        )
        adv = self._advise(ev, genre="card-rpg")
        axis = adv.get("playability_vs_fun")
        self.assertIsInstance(axis, dict)
        self.assertEqual(axis["stage_verdict"], "playability_ok_deepen_fun_via_design_guide")
        self.assertAlmostEqual(axis["playability_score"], 4.5, places=2)
        self.assertLess(axis["fun_depth_score"], 4.0)

        md = advice.render_advice_markdown(adv)
        top = md.split("## 1.")[0]
        self.assertIn("可玩度 vs 好玩度双轴诊断", top)

    def test_playability_vs_fun_healthy_polish_and_human_calibration(self) -> None:
        adv = self._advise(_dims(), genre="action")
        axis = adv.get("playability_vs_fun")
        self.assertIsInstance(axis, dict)
        self.assertEqual(axis["stage_verdict"], "healthy_polish_and_human_calibration")
        self.assertAlmostEqual(axis["playability_score"], 4.5, places=2)
        self.assertGreaterEqual(axis["fun_depth_score"], 4.0)

    def test_dim_playbook_and_p0_five_repo_routing(self) -> None:
        self.assertEqual(advice.DIM_PLAYBOOK["D1"]["bridge"], "game-design-brief -> game-design-loop")
        for dim in ("D4", "D6", "D7", "D8"):
            self.assertEqual(advice.DIM_PLAYBOOK[dim]["bridge"], "game-design-loop", f"{dim} bridge mismatch")
        for dim in ("D5", "D9", "D10"):
            self.assertEqual(advice.DIM_PLAYBOOK[dim]["bridge"], "game-design-balance", f"{dim} bridge mismatch")
        # Unchanged routes
        self.assertEqual(advice.DIM_PLAYBOOK["D3"]["bridge"], "game-hit-feel-brief -> game-hit-feel-add")
        self.assertEqual(advice.SUB_PLAYBOOK["A5"]["bridge"], "game-ui-eval -> game-ui-add")
        self.assertEqual(advice.DIM_PLAYBOOK["D12"]["bridge"], "diagnosing-bugs")

        p0 = {
            "id": "F-P0-99",
            "type": "P0",
            "status": "active",
            "evidence_status": "confirmed",
            "dimensions": ["D6"],
            "route_bucket": "design",
            "title": "核心循环存在无解假选择",
            "reason": "三选一永远选第一项",
        }
        adv = self._advise(_dims(), findings={"items": [p0]}, genre="action")
        p0_items = [it for it in adv["items"] if "F-P0-99" in (it.get("findings") or [])]
        self.assertTrue(p0_items, "active P0 must generate an improvement item")
        self.assertEqual(p0_items[0]["bridge_skill"], "game-design-review")

    def test_design_prescription_handoff_json_and_markdown(self) -> None:
        ev = _dims(
            D1={"evidence": "E3", "score": 3.0},
            D6={"evidence": "E3", "score": 2.5},
            D5={"evidence": "E3", "score": 3.0},
        )
        p0 = {
            "id": "F-P0-02",
            "type": "P0",
            "status": "active",
            "evidence_status": "confirmed",
            "dimensions": ["D8"],
            "route_bucket": "design",
            "title": "构筑路径自相矛盾",
            "reason": "build A 锁死主流程",
        }
        adv = self._advise(ev, findings={"items": [p0]}, genre="card-rpg")
        handoff = adv.get("design_prescription_handoff")
        self.assertIsInstance(handoff, dict, "advice must include design_prescription_handoff")
        skills = handoff.get("recommended_skills") or []
        for expected in ("game-design-brief", "game-design-loop", "game-design-balance", "game-design-review"):
            self.assertIn(expected, skills)
        expected_cmd = (
            "python scripts/design_eval_cli.py prescribe "
            "--playtest-scores merged.json --playtest-metrics metrics.json "
            "--playtest-findings findings.json --genre card-rpg --out-dir design_prescription/"
        )
        self.assertEqual(handoff.get("command"), expected_cmd)

        md = advice.render_advice_markdown(adv)
        self.assertIn("下一步：用游戏设计指南开具玩法改进处方", md)
        self.assertIn(expected_cmd, md)

    def test_detect_bridge_hints_precise_design_guide_routing(self) -> None:
        for dim in ("D1", "D4", "D6", "D7", "D8"):
            hints = tasks.detect_bridge_hints(
                {
                    "id": f"A-{dim}",
                    "dimensions_targeted": [dim],
                    "route_bucket": "design",
                    "title": f"提升 {dim}",
                    "why": "玩法体验偏弱",
                    "change": "按策略重构选项",
                }
            )
            bridges = [h["bridge"] for h in hints]
            self.assertTrue(
                any("game-design-loop" in b for b in bridges),
                f"{dim} must emit game-design-loop hint, got {bridges}",
            )
            self.assertFalse(
                any("game-design-balance" in b for b in bridges),
                f"{dim} should not emit game-design-balance hint, got {bridges}",
            )
            self.assertFalse(
                any("game-design-review" in b for b in bridges),
                f"non-P0 {dim} should not emit game-design-review hint, got {bridges}",
            )

        for dim in ("D5", "D9", "D10"):
            hints = tasks.detect_bridge_hints(
                {
                    "id": f"A-{dim}",
                    "dimensions_targeted": [dim],
                    "route_bucket": "balance",
                    "title": f"提升 {dim}",
                    "why": "曲线节奏偏弱",
                    "change": "小步调参并验证",
                }
            )
            bridges = [h["bridge"] for h in hints]
            self.assertTrue(
                any("game-design-balance" in b for b in bridges),
                f"{dim} must emit game-design-balance hint, got {bridges}",
            )
            self.assertFalse(
                any("game-design-loop" in b for b in bridges),
                f"{dim} should not emit game-design-loop hint, got {bridges}",
            )

        p0_findings = {
            "F-P0-01": {
                "id": "F-P0-01",
                "type": "P0",
                "dimensions": ["D6"],
                "route_bucket": "design",
                "title": "核心循环假选择",
            }
        }
        p0_hints = tasks.detect_bridge_hints(
            {
                "id": "A-P0",
                "findings": ["F-P0-01"],
                "title": "修复 P0",
                "why": "结构性问题",
                "change": "先做设计评审",
            },
            findings_index=p0_findings,
        )
        p0_bridges = [h["bridge"] for h in p0_hints]
        self.assertTrue(
            any("game-design-review" in b for b in p0_bridges),
            f"P0 must emit game-design-review hint, got {p0_bridges}",
        )

        # Preserve D3 and D11A.A5 hints
        d3_a5_hints = tasks.detect_bridge_hints(
            {
                "id": "A-MIX",
                "dimensions_targeted": ["D3", "D11A"],
                "subanchor": "A5",
                "title": "命中反馈与 HUD",
                "why": "缺少顿帧且字号偏小",
                "change": "补顿帧并调大 HUD 字号",
            }
        )
        d3_a5_bridges = [h["bridge"] for h in d3_a5_hints]
        self.assertTrue(any("game-hit-feel-eval" in b for b in d3_a5_bridges))
        self.assertTrue(any("game-ui-eval" in b for b in d3_a5_bridges))


if __name__ == "__main__":
    unittest.main()
