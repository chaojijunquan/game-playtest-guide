#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""V12 advise: the guide must turn scores + findings into an improvement plan, not just a number.

Contract under test (tools/playtest_eval/advice.py + `advise` subcommand):
- every dimension below the platform line or the 4.0 quality bar gets a concrete,
  genre-aware improvement item (why / change / acceptance / effort / expected_gain / bridge);
- active P0 / blocking B findings become gate-blocking "fix first" items;
- Bot-capped subjective dims get an honest calibration item (+0 until humans score it);
- untested dims get an evidence item with no fabricated gain;
- L findings and strong dims become a keep list;
- items are ranked by the existing What-If engine and include path_to_gate;
- output is a drop-in improvements.json for whatif / tasks / report, plus advice.md.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from playtest_eval import advice  # noqa: E402
from playtest_eval import cli  # noqa: E402
from playtest_eval.config_loader import load_config  # noqa: E402
from playtest_eval.metrics import compute_metrics  # noqa: E402
from playtest_eval.report import generate_report  # noqa: E402
from playtest_eval.scorer import score_evaluation  # noqa: E402
from playtest_eval.tasks import generate_task_cards  # noqa: E402

FX = REPO_ROOT / "fixtures" / "sample-action-r1"


def _dims(**overrides):
    base = {d: {"evidence": "E3", "score": 4.5} for d in ("D1", "D2", "D3", "D4", "D5", "D6", "D7", "D8", "D9", "D10", "D11B", "D12")}
    base["D11A"] = {
        "evidence": "E3",
        "score": 4.0,
        "reason": "实机六子锚点",
        "reference": "shots/d11a.png",
        "subanchors": {k: {"evidence": "E3", "score": 4.5, "reason": "ok", "reference": f"shots/{k}.png"} for k in ("A1", "A2", "A3", "A4", "A5", "A6")},
    }
    for k, v in overrides.items():
        base[k] = v
    return {"dimensions": base}


def _findings(*extra):
    items = [
        {"id": "F-B-01", "type": "B", "blocking": True, "status": "active", "evidence_status": "confirmed",
         "dimensions": ["D12"], "route_bucket": "bug", "title": "暂停菜单偶发无法关闭", "reason": "run-mid-01 复现 2/2"},
        {"id": "F-L-01", "type": "L", "status": "active", "evidence_status": "confirmed",
         "dimensions": ["D5"], "route_bucket": "balance", "title": "连击节奏清晰", "reason": "高手局无伤通过第二波"},
    ]
    items.extend(extra)
    return {"items": items}


class _Base(unittest.TestCase):
    def setUp(self) -> None:
        self.metrics = compute_metrics(str(FX / "runs.jsonl"))
        self.config = load_config(str(REPO_ROOT / "configs" / "art-first-internal.yaml"))

    def _score(self, evidence):
        return score_evaluation(self.metrics, self.config, None, evidence=evidence)

    def _advise(self, evidence, findings=None, **kw):
        primary = self._score(evidence)
        return primary, advice.build_advice(
            self.metrics, primary, config=self.config, evidence=evidence, findings=findings, **kw
        )


class TestAdviceItems(_Base):
    def test_weak_dimensions_get_concrete_genre_aware_items(self) -> None:
        ev = _dims(D4={"evidence": "E3", "score": 2.5, "reason": "3/10 死亡无预兆", "reference": "runs.jsonl#r3"},
                   D1={"evidence": "E3", "score": 3.0, "reason": "首个成果 P50 28 秒", "reference": "runs.jsonl#novice"})
        _, adv = self._advise(ev, genre="action")
        by_dim = {d: it for it in adv["items"] for d in it.get("dimensions_targeted", [])}
        for dim in ("D4", "D1"):
            self.assertIn(dim, by_dim, f"no improvement item for weak {dim}")
            it = by_dim[dim]
            for key in ("id", "title", "why", "change", "acceptance", "effort", "expected_gain", "route_bucket", "bridge_skill"):
                self.assertTrue(it.get(key), f"{dim} item missing {key}")
            self.assertIn("then", it["acceptance"])
            self.assertIn(dim, it["expected_gain"]["dimensions"])
        self.assertIn("3/10 死亡无预兆", by_dim["D4"]["why"], "why must cite the evaluator's evidence")
        self.assertRegex(by_dim["D4"]["change"], "预兆|前摇|警示")

    def test_blocking_bug_and_p0_are_fix_first(self) -> None:
        p0 = {"id": "F-P0-01", "type": "P0", "status": "active", "evidence_status": "confirmed",
              "dimensions": ["D1"], "route_bucket": "design", "title": "开局 30 秒没有目标", "reason": "novice 迷路"}
        _, adv = self._advise(_dims(), findings=_findings(p0), genre="action")
        blocking = [it for it in adv["items"] if it.get("gate_blocking")]
        linked = {f for it in blocking for f in it.get("findings", [])}
        self.assertTrue({"F-B-01", "F-P0-01"} <= linked)
        self.assertTrue(adv["items"][0].get("gate_blocking"), "fix-first items must rank first")

    def test_bot_capped_subjective_dim_gets_honest_calibration_item(self) -> None:
        _, adv = self._advise(_dims(D3={"evidence": "E3", "score": 4.6}), genre="action")
        cal = [it for it in adv["items"] if it.get("route_bucket") == "calibration"]
        self.assertTrue(cal, "capped subjective dims need a human-calibration item")
        self.assertIn("D3", cal[0]["dimensions_targeted"])
        self.assertTrue(any("+0" in w or "封顶" in w for w in adv["cap_warnings"] + [cal[0]["why"]]))

    def test_untested_dimension_gets_evidence_item_without_fake_gain(self) -> None:
        ev = _dims()
        ev["dimensions"].pop("D6")
        _, adv = self._advise(ev, genre="action")
        evi = [it for it in adv["items"] if it.get("route_bucket") == "evidence" and "D6" in it["dimensions_targeted"]]
        self.assertTrue(evi, "untested D6 must produce an evidence item")
        self.assertFalse(evi[0].get("whatif", {}).get("set"), "no simulated score for an untested dim")

    def test_keep_list_and_ranking_and_path(self) -> None:
        ev = _dims(D4={"evidence": "E3", "score": 2.5})
        _, adv = self._advise(ev, findings=_findings(), genre="action")
        self.assertTrue(any("F-L-01" in k.get("source", "") or "连击节奏清晰" in k.get("title", "") for k in adv["keep"]))
        ranks = [it["computed_rank"] for it in adv["items"]]
        self.assertEqual(ranks, sorted(ranks))
        self.assertIn("path_to_gate", adv)
        self.assertEqual(adv["source"], "advise-auto-draft")

    def test_video_scorecard_sharpens_hitfeel_advice(self) -> None:
        video = {"hit_feel_scorecard": {"applicable": True, "items": {
            "E2": {"name": "顿帧", "score": 1.5, "status": "measured", "note": "未检出顿帧"},
            "E3": {"name": "震屏", "score": 1.5, "status": "measured", "note": "未检出震屏"}}},
            "dynamic_scorecard": {"metrics": {}}, "findings_drafts": []}
        ev = _dims(D3={"evidence": "E3", "score": 3.0, "reason": "命中只有数字"})
        _, adv = self._advise(ev, genre="action", video=video)
        d3 = [it for it in adv["items"] if "D3" in it["dimensions_targeted"] and it["route_bucket"] != "calibration"]
        self.assertTrue(d3)
        self.assertRegex(d3[0]["change"], "顿帧")
        self.assertRegex(d3[0]["change"], "震屏")
        self.assertIn("game-hit-feel", d3[0]["bridge_skill"])

    def test_strong_game_gets_no_fabricated_fixes(self) -> None:
        ev = _dims(D11A={"evidence": "E3", "score": 4.0, "subanchors": {k: {"evidence": "E3", "score": 4.8, "reference": "s.png", "reason": "ok"} for k in ("A1", "A2", "A3", "A4", "A5", "A6")}})
        _, adv = self._advise(ev, genre="action")
        self.assertFalse([it for it in adv["items"] if it["route_bucket"] not in ("calibration",)],
                         "no improvement items should be invented when every dim clears the bar")


class TestAdvicePlatformLines(_Base):
    def test_platform_subanchor_line_is_advised_even_when_d11a_total_passes(self) -> None:
        """Poki needs A6 >= 4.0; D11A total passing must not hide a failing sub-anchor."""
        ev = _dims()
        ev["dimensions"]["D11A"]["subanchors"]["A6"] = {"evidence": "E3", "score": 3.8, "reason": "128 缩略图看不清主角", "reference": "shots/a6.png"}
        p1 = {"id": "F-P1-01", "type": "P1", "status": "active", "dimensions": ["D11A"], "submetrics": ["A6"],
              "route_bucket": "polish", "title": "缩略图实机掉色", "reason": "概念 4.6 实机 3.8"}
        poki = load_config(str(REPO_ROOT / "configs" / "art-first.yaml"))
        primary = score_evaluation(self.metrics, poki, None, evidence=ev)
        adv = advice.build_advice(self.metrics, primary, config=poki, evidence=ev, findings={"items": [p1]}, genre="action")
        a6 = [it for it in adv["items"] if it.get("subanchor") == "A6"]
        self.assertTrue(a6, "A6 below the Poki sub-anchor line needs its own item")
        self.assertIn("缩略图", a6[0]["change"])
        self.assertIn("F-P1-01", a6[0]["findings"], "the A6 finding should be attached, not duplicated")
        self.assertTrue(a6[0]["gate_blocking"], "below the platform line blocks the gate even if the weighted gain is +0")
        self.assertIn("A6", advice.render_advice_markdown(adv).split("## 1.")[0], "diagnosis must name the failing sub-anchor")
        self.assertTrue(all(it["change"] for it in adv["items"]), "no item may have an empty change")


class TestAdviceIntegration(_Base):
    def test_output_feeds_tasks_and_report(self) -> None:
        ev = _dims(D4={"evidence": "E3", "score": 2.5})
        primary, adv = self._advise(ev, findings=_findings(), genre="action")
        with tempfile.TemporaryDirectory() as tmp:
            res = generate_task_cards(adv, tmp, findings=_findings())
            self.assertTrue(list(Path(tmp).glob("*.md")), f"tasks wrote nothing: {res}")
        md = advice.render_advice_markdown(adv)
        for head in ("必须先修", "提分最快", "逐维意见", "保持项", "机器给不了的", "下一轮验证"):
            self.assertIn(head, md)
        gate = {"status": "fail", "blocking_reasons": [], "checks": [], "platform_profile": "internal"}
        report = generate_report(metrics=self.metrics, primary=primary, merged=primary, gate=gate, improvements=adv)
        self.assertNotIn("本轮未提供改进清单", report)

    def test_cli_advise_writes_improvements_and_markdown(self) -> None:
        ev = _dims(D4={"evidence": "E3", "score": 2.5})
        primary = self._score(ev)
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            (t / "metrics.json").write_text(json.dumps(self.metrics, ensure_ascii=False), encoding="utf-8")
            (t / "primary.json").write_text(json.dumps(primary, ensure_ascii=False), encoding="utf-8")
            (t / "evidence.json").write_text(json.dumps(ev, ensure_ascii=False), encoding="utf-8")
            (t / "findings.json").write_text(json.dumps(_findings(), ensure_ascii=False), encoding="utf-8")
            rc = cli.main([
                "advise", str(t / "metrics.json"), str(t / "primary.json"), str(t / "out"),
                "--config", str(REPO_ROOT / "configs" / "art-first-internal.yaml"),
                "--evidence", str(t / "evidence.json"), "--findings", str(t / "findings.json"), "--genre", "action",
            ])
            self.assertEqual(rc, 0)
            imp = json.loads((t / "out" / "improvements.json").read_text(encoding="utf-8"))
            self.assertTrue(imp["items"])
            self.assertIn("逐维意见", (t / "out" / "advice.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
