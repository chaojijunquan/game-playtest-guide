#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TDD suite for v1.2 Lane 1 fixes: P1-01, P1-02, P2-05, P2-06, P2-07."""

from __future__ import annotations

import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from playtest_eval import cli  # noqa: E402
from playtest_eval.config_loader import load_config  # noqa: E402
from playtest_eval.gate import evaluate_gate  # noqa: E402
from playtest_eval.metrics import compute_metrics  # noqa: E402
from playtest_eval.review import pack_review  # noqa: E402
from playtest_eval.scorer import score_evaluation, synthesize_d11a  # noqa: E402
from playtest_eval.whatif import run_whatif_batch, run_whatif_single  # noqa: E402


class TestP101PackReviewPartitionAndAttachments(unittest.TestCase):
    def test_runs_preserve_game_telemetry_while_stripping_review_fields(self) -> None:
        runs = [
            {
                "run_id": "run-01",
                "persona": "mid",
                "score": 12450,
                "final_score": 15800,
                "rank": "S",
                "status": "cleared",
                "type": "combat_wave",
                "events": [
                    {"t": 1.2, "type": "hit", "status": "crit", "score": 300, "severity": "P1"}
                ],
                # Review fields that MUST still be stripped from runs[]
                "raw_score": 4.2,
                "effective_score": 4.0,
                "primary_score": 4.0,
                "weighted": {"total": 4.02},
                "group_scores": {"art": 4.0},
                "severity": "P0",
                "priority_score": 0.9,
                "recommendation": "fix boss",
                "recommendations": ["fix boss"],
                "expected_gain": {"D3": 0.5},
                "whatif": {"set": {"D3": 4.5}},
                "verdict": "fail",
            }
        ]
        evidence = {
            "round": "r1",
            "dimensions": {
                "D1": {"score": 4.5, "reason": "fast hook"},
                "D11A": {"score": 4.0, "subanchors": {"A1": {"score": 4.0}}},
            },
            "metrics": {
                "custom_metric": {
                    "value": 10,
                    "score": 4.5,
                    "final_score": 4.5,
                    "rank": 1,
                    "status": "pass",
                    "type": "P1",
                }
            },
        }
        config = {"genre": "action", "score": 4.5, "rank": 1, "status": "pass", "type": "P0"}
        platform = {"platform_profile": "internal", "passed": True, "score": 5.0, "status": "pass"}

        pack = pack_review(runs, config, {}, evidence=evidence, platform=platform)

        r0 = pack["runs"][0]
        # Telemetry fields MUST be preserved on runs[]
        self.assertEqual(r0.get("score"), 12450)
        self.assertEqual(r0.get("final_score"), 15800)
        self.assertEqual(r0.get("rank"), "S")
        self.assertEqual(r0.get("status"), "cleared")
        self.assertEqual(r0.get("type"), "combat_wave")
        self.assertEqual(r0["events"][0].get("type"), "hit")
        self.assertEqual(r0["events"][0].get("status"), "crit")
        self.assertEqual(r0["events"][0].get("score"), 300)
        self.assertNotIn("severity", r0["events"][0])

        # Review fields MUST be stripped from runs[]
        for forbidden in (
            "raw_score",
            "effective_score",
            "primary_score",
            "weighted",
            "group_scores",
            "severity",
            "priority_score",
            "recommendation",
            "recommendations",
            "expected_gain",
            "whatif",
            "verdict",
        ):
            self.assertNotIn(forbidden, r0, f"{forbidden} should be stripped from runs[]")

        # evidence.dimensions completely stripped; evidence/config/platform still strip _STRIP_KEYS
        self.assertNotIn("dimensions", pack["evidence_facts"])
        ev_cm = pack["evidence_facts"]["metrics"]["custom_metric"]
        self.assertEqual(ev_cm.get("value"), 10)
        for stripped in ("score", "final_score", "rank", "status", "type"):
            self.assertNotIn(stripped, ev_cm)
            self.assertNotIn(stripped, pack["config"])
        self.assertNotIn("score", pack["platform_facts"])
        self.assertNotIn("status", pack["platform_facts"])

    def test_pack_review_attachments_cli_and_sanitization(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            runs_p = root / "runs.jsonl"
            runs_p.write_text(
                json.dumps({"run_id": "r1", "score": 900, "final_score": 900, "rank": "A"}) + "\n",
                encoding="utf-8",
            )
            att_json = root / "driver_summary.json"
            att_json.write_text(
                json.dumps(
                    {
                        "buffered_inputs": 42,
                        "shortcut_switches": 12,
                        "primary_score": 3.5,
                        "score": 4.2,
                        "recommendation": "secret",
                    }
                ),
                encoding="utf-8",
            )
            att_txt = root / "notes.txt"
            att_txt.write_text("driver probe raw log line 1\n", encoding="utf-8")

            out_dir = root / "blind-pack"
            rc = cli.main(
                [
                    "pack-review",
                    str(runs_p),
                    str(out_dir),
                    "--attachments",
                    str(att_json),
                    str(att_txt),
                ]
            )
            self.assertEqual(rc, 0)

            pack = json.loads((out_dir / "review-pack.json").read_text(encoding="utf-8"))
            self.assertIn("attachments", pack)
            names = [a["name"] for a in pack["attachments"]]
            self.assertEqual(names, ["driver_summary.json", "notes.txt"])

            copied_json = json.loads(
                (out_dir / "attachments" / "driver_summary.json").read_text(encoding="utf-8")
            )
            self.assertEqual(copied_json.get("buffered_inputs"), 42)
            self.assertEqual(copied_json.get("shortcut_switches"), 12)
            self.assertNotIn("primary_score", copied_json)
            self.assertNotIn("score", copied_json)
            self.assertNotIn("recommendation", copied_json)

            copied_txt = (out_dir / "attachments" / "notes.txt").read_text(encoding="utf-8")
            self.assertEqual(copied_txt, "driver probe raw log line 1\n")


class TestP102VetoAliasesScorerNotesAndTemplates(unittest.TestCase):
    def _passing_merged(self) -> dict:
        dims = {
            d: {"effective_score": 4.2, "raw_score": 4.2, "evidence_level": "E3"}
            for d in ("D1", "D2", "D3", "D4", "D5", "D6", "D7", "D8", "D9", "D10", "D11B", "D12")
        }
        dims["D11A"] = {
            "effective_score": 4.0,
            "raw_score": 4.0,
            "evidence_level": "E3",
            "subanchors": {
                k: {"effective_score": 4.0, "raw_score": 4.0}
                for k in ("A1", "A2", "A3", "A4", "A5", "A6")
            },
        }
        return {
            "scoring_version": "v2.1-art-first",
            "calibrated": False,
            "errors_under_normal_load": 0,
            "dimensions": dims,
            "weighted": {
                "total": 4.14,
                "measured_avg": 4.14,
                "incomplete": False,
                "groups": {"art": 4.04, "gameplay": 4.2, "uxtech": 4.2},
                "group_incomplete": {"art": False, "gameplay": False, "uxtech": False},
                "legacy_equal_avg": 4.18,
                "not_applicable": [],
            },
        }

    def test_gate_merges_veto_and_vetoes_with_singular_priority_and_unknown_warning(self) -> None:
        merged = self._passing_merged()
        metrics = {"summary": {"errors_under_normal_load": 0}}
        cfg = {
            "gate": {"platform_profile": "internal"},
            "vetoes": {"chinese_only_ui": True},
            "veto": {"chinese_only_ui": False},
        }
        evidence = {
            "veto": {"lookalike_majority": False},
            "vetoes": {
                "lookalike_majority": True,  # singular False must win!
                "ai_watermark_or_garbled_text": False,
                "v01_error_or_crash": False,  # known Steam alias -> NOT unknown
                "wechat_similar_code": False,  # known WeChat alias -> NOT unknown
                "typo_mystery_veto": False,  # unknown -> warning only, does not block pass
            },
        }

        res = evaluate_gate(metrics, merged, cfg, evidence=evidence)
        self.assertEqual(res["status"], "pass")
        self.assertEqual(res.get("unknown_veto_keys"), ["typo_mystery_veto"])
        warn_checks = [
            c for c in res["checks"] if c["status"] == "warning" and "typo_mystery_veto" in c["detail"]
        ]
        self.assertTrue(warn_checks, "unknown veto key must emit a warning check")

        # Plural-only vetoes hit should fail the gate
        ev_hit = {"vetoes": {"ai_watermark_or_garbled_text": True}}
        res_hit = evaluate_gate(metrics, merged, {"gate": {"platform_profile": "internal"}}, evidence=ev_hit)
        self.assertEqual(res_hit["status"], "fail")

    def test_scorer_accepts_reason_deduction_note_note_and_reference_citation_evidence_ref(self) -> None:
        d11a_subs = {
            "A1": {"score": 4.0, "evidence": "E3", "deduction_note": "调色板统一", "citation": "shots/a1.png"},
            "A2": {"score": 4.0, "evidence": "E3", "note": "剪影清晰", "evidence_ref": "shots/a2.png"},
            "A3": {"score": 4.0, "evidence": "E3", "reason": "无明显瑕疵", "reference": "shots/a3.png"},
            "A4": {"score": 4.0, "evidence": "E3", "deduction_note": "动效到位", "evidence_ref": "shots/a4.png"},
            "A5": {"score": 4.0, "evidence": "E3", "note": "UI 风格一致", "citation": "shots/a5.png"},
            "A6": {"score": 4.0, "evidence": "E3", "reason": "小图辨识好", "reference": "shots/a6.png"},
        }
        synth = synthesize_d11a(subanchors_input=d11a_subs, require_evidence_refs=True)
        self.assertEqual(synth["missing_subanchors"], [])
        self.assertEqual(synth["effective_score"], 4.0)

        ev = {
            "dimensions": {
                "D3": {"score": 3.5, "evidence": "E3", "deduction_note": "轻击反馈偏软", "citation": "rec/hit.mp4"},
                "D6": {"score": 4.0, "evidence": "E3", "note": "路线选择有取舍", "evidence_ref": "runs.jsonl#r2"},
                "D11A": {"evidence": "E3", "deduction_note": "美术整体稳定", "subanchors": d11a_subs},
            }
        }
        scored = score_evaluation({"summary": {"total_runs": 1, "errors_under_normal_load": 0}}, {}, {}, evidence=ev)
        self.assertEqual(scored["dimensions"]["D3"]["deduction_note"], "轻击反馈偏软")
        self.assertEqual(scored["dimensions"]["D6"]["deduction_note"], "路线选择有取舍")
        self.assertEqual(scored["dimensions"]["D11A"]["effective_score"], 4.0)
        self.assertEqual(scored["dimensions"]["D11A"]["deduction_note"], "美术整体稳定")

    def test_evidence_and_platform_example_templates_exist_identical_and_runnable(self) -> None:
        ev_paths = [
            REPO_ROOT / "templates" / "evidence.example.json",
            REPO_ROOT / "skills" / "game-playtest-eval" / "templates" / "evidence.example.json",
            REPO_ROOT / "skills" / "game-playtest-gate" / "templates" / "evidence.example.json",
        ]
        plat_paths = [
            REPO_ROOT / "templates" / "platform.example.json",
            REPO_ROOT / "skills" / "game-playtest-eval" / "templates" / "platform.example.json",
            REPO_ROOT / "skills" / "game-playtest-gate" / "templates" / "platform.example.json",
        ]
        for p in ev_paths + plat_paths:
            self.assertTrue(p.exists(), f"Missing template: {p}")
            raw = p.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF forbidden in {p}")
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM forbidden in {p}")

        ev_bytes = [p.read_bytes() for p in ev_paths]
        self.assertEqual(ev_bytes[0], ev_bytes[1])
        self.assertEqual(ev_bytes[0], ev_bytes[2])

        plat_bytes = [p.read_bytes() for p in plat_paths]
        self.assertEqual(plat_bytes[0], plat_bytes[1])
        self.assertEqual(plat_bytes[0], plat_bytes[2])

        ev_doc = json.loads(ev_bytes[0].decode("utf-8"))
        plat_doc = json.loads(plat_bytes[0].decode("utf-8"))

        self.assertIn("dimensions", ev_doc)
        self.assertIn("D11A", ev_doc["dimensions"])
        subs = ev_doc["dimensions"]["D11A"]["subanchors"]
        for sub in ("A1", "A2", "A3", "A4", "A5", "A6"):
            self.assertIn(sub, subs)
            self.assertTrue(subs[sub].get("reason"))
            self.assertTrue(subs[sub].get("reference"))
        self.assertIn("metrics", ev_doc)
        self.assertIn("veto", ev_doc)

        for key in ("platform_profile", "passed", "pass_rate", "checks"):
            self.assertIn(key, plat_doc)

        metrics = compute_metrics(str(REPO_ROOT / "fixtures" / "sample-action-r1" / "runs.jsonl"))
        cfg = load_config(str(REPO_ROOT / "configs" / "art-first-internal.yaml"))
        scored = score_evaluation(metrics, cfg, None, evidence=ev_doc, platform=plat_doc)
        self.assertIsNotNone(scored["dimensions"]["D11A"]["effective_score"])
        self.assertGreaterEqual(scored["dimensions"]["D12"]["effective_score"], 4.0)
        gate_res = evaluate_gate(metrics, scored, cfg, evidence=ev_doc)
        self.assertEqual(gate_res.get("unknown_veto_keys", []), [])


class TestP205CliUnifiedOutAndVideoProbeRuns(unittest.TestCase):
    def test_all_output_subcommands_accept_out_and_out_dir_aliases(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            fx_runs = REPO_ROOT / "fixtures" / "sample-action-r1" / "runs.jsonl"
            cfg_p = REPO_ROOT / "configs" / "art-first-internal.yaml"
            ev_p = REPO_ROOT / "templates" / "evidence.example.json"
            plat_p = REPO_ROOT / "templates" / "platform.example.json"
            concept_p = REPO_ROOT / "templates" / "art-concept.example.json"
            imp_p = REPO_ROOT / "templates" / "improvements.example.json"

            # 1. art-gate --out
            ag_out = root / "art-gate.json"
            self.assertEqual(cli.main(["art-gate", str(concept_p), "--out", str(ag_out)]), 0)
            self.assertTrue(ag_out.exists())

            # 2. metrics --out / --out-dir
            met_file = root / "metrics.json"
            self.assertEqual(cli.main(["metrics", str(fx_runs), "--out", str(met_file)]), 0)
            self.assertTrue(met_file.exists())
            met_dir = root / "metrics-dir"
            self.assertEqual(cli.main(["metrics", str(fx_runs), "--out-dir", str(met_dir)]), 0)
            self.assertTrue((met_dir / "metrics.json").exists())

            # 3. score --out
            prim_p = root / "primary.json"
            self.assertEqual(
                cli.main(
                    [
                        "score",
                        str(met_file),
                        "--config",
                        str(cfg_p),
                        "--evidence",
                        str(ev_p),
                        "--platform",
                        str(plat_p),
                        "--out",
                        str(prim_p),
                    ]
                ),
                0,
            )
            self.assertTrue(prim_p.exists())

            # 4. pack-review --out-dir & --out
            pr_dir = root / "review-pack-dir"
            self.assertEqual(
                cli.main(["pack-review", str(fx_runs), "--out-dir", str(pr_dir)]),
                0,
            )
            self.assertTrue((pr_dir / "review-pack.json").exists())

            # 5. merge --out
            rev_p = root / "review.json"
            rev_doc = {
                "blind": True,
                "verdict_text": "好玩",
                "dimensions": {
                    d: {"score": 4.0, "citation": "runs.jsonl#r1", "reason": "实测达标"}
                    for d in ("D1", "D2", "D3", "D4", "D5", "D6", "D7", "D8", "D9", "D10", "D11B", "D12")
                },
            }
            rev_doc["dimensions"]["D11A"] = {
                "score": 4.0,
                "citation": "shots/live-scene-01.png",
                "reason": "六子锚点均达标",
                "subanchors": {
                    s: {"score": 4.0, "citation": f"shots/{s}.png", "reason": "实测达标"}
                    for s in ("A1", "A2", "A3", "A4", "A5", "A6")
                },
            }
            rev_p.write_text(json.dumps(rev_doc, ensure_ascii=False), encoding="utf-8")
            mrg_p = root / "merged.json"
            self.assertEqual(
                cli.main(["merge", str(prim_p), "--review", str(rev_p), "--out", str(mrg_p)]),
                0,
            )
            self.assertTrue(mrg_p.exists())

            # 6. gate --out
            gt_p = root / "gate.json"
            self.assertEqual(
                cli.main(
                    [
                        "gate",
                        str(met_file),
                        str(mrg_p),
                        "--config",
                        str(cfg_p),
                        "--evidence",
                        str(ev_p),
                        "--out",
                        str(gt_p),
                    ]
                ),
                0,
            )
            self.assertTrue(gt_p.exists())

            # 7. whatif --out
            wf_p = root / "whatif.json"
            self.assertEqual(
                cli.main(
                    [
                        "whatif",
                        str(met_file),
                        str(prim_p),
                        "--config",
                        str(cfg_p),
                        "--set",
                        "D4=4.5",
                        "--out",
                        str(wf_p),
                    ]
                ),
                0,
            )
            self.assertTrue(wf_p.exists())

            # 8. advise --out-dir & --out
            adv_dir = root / "advise-dir"
            self.assertEqual(
                cli.main(
                    [
                        "advise",
                        str(met_file),
                        str(mrg_p),
                        "--config",
                        str(cfg_p),
                        "--out-dir",
                        str(adv_dir),
                    ]
                ),
                0,
            )
            self.assertTrue((adv_dir / "improvements.json").exists())

            # 9. tasks --out-dir, --out, and missing -> exit 2
            tk_dir = root / "tasks-dir"
            buf = io.StringIO()
            with redirect_stdout(buf):
                self.assertEqual(cli.main(["tasks", str(imp_p), "--out-dir", str(tk_dir)]), 0)
            self.assertTrue((tk_dir / "I001.md").exists())

            tk_dir2 = root / "tasks-dir-2"
            with redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(["tasks", str(imp_p), "--out", str(tk_dir2)]), 0)
            self.assertTrue((tk_dir2 / "I001.md").exists())

            with redirect_stdout(io.StringIO()):
                self.assertEqual(cli.main(["tasks", str(imp_p)]), 2)

            # 10. report --out
            rp_p = root / "report.md"
            self.assertEqual(
                cli.main(
                    [
                        "report",
                        str(met_file),
                        str(prim_p),
                        str(mrg_p),
                        str(gt_p),
                        "--out",
                        str(rp_p),
                    ]
                ),
                0,
            )
            self.assertTrue(rp_p.exists())

    def test_video_probe_runs_alias_and_dynamic_runs_path_forwarding(self) -> None:
        parser = cli.build_parser()
        ns = parser.parse_args(["video-probe", "--synthetic", "smooth_action", "--runs", "my_runs.jsonl"])
        self.assertEqual(ns.input_log, "my_runs.jsonl")

        captured = {}

        def fake_probe_with_runs_path(
            source,
            *,
            out_dir=None,
            genre="action",
            hit_feel="auto",
            fps=None,
            width=160,
            roi=None,
            around=None,
            span=24,
            max_sheets=6,
            generate_sheets=True,
            exclude_hud_border=False,
            ffmpeg_bin=None,
            runs_path=None,
        ):
            captured["runs_path"] = runs_path
            return {
                "schema_version": "1.1",
                "frame_count": 10,
                "fps": 60.0,
                "config": {},
                "artifacts": {},
                "sheets": [],
            }

        with mock.patch.object(cli.video_probe, "probe_video", new=fake_probe_with_runs_path):
            with redirect_stdout(io.StringIO()):
                rc = cli.main(
                    ["video-probe", "--synthetic", "smooth_action", "--runs", "sample_runs.jsonl"]
                )
        self.assertEqual(rc, 0)
        self.assertEqual(captured.get("runs_path"), "sample_runs.jsonl")

        # Also verify backward-compat when probe_video does not yet declare runs_path
        captured_legacy = {}

        def fake_probe_legacy(
            source,
            *,
            out_dir=None,
            genre="action",
            hit_feel="auto",
            fps=None,
            width=160,
            roi=None,
            around=None,
            span=24,
            max_sheets=6,
            generate_sheets=True,
            exclude_hud_border=False,
            ffmpeg_bin=None,
        ):
            captured_legacy["called"] = True
            return {
                "schema_version": "1.1",
                "frame_count": 10,
                "fps": 60.0,
                "config": {},
                "artifacts": {},
                "sheets": [],
            }

        with mock.patch.object(cli.video_probe, "probe_video", new=fake_probe_legacy):
            out_buf = io.StringIO()
            with redirect_stdout(out_buf):
                rc2 = cli.main(
                    ["video-probe", "--synthetic", "smooth_action", "--runs", "sample_runs.jsonl"]
                )
        self.assertEqual(rc2, 0)
        self.assertTrue(captured_legacy.get("called"))
        self.assertEqual(json.loads(out_buf.getvalue())["config"].get("input_log"), "sample_runs.jsonl")


class TestP206FindingsFactsLeakWarnings(unittest.TestCase):
    def test_pack_review_detects_score_severity_and_source_line_leaks(self) -> None:
        findings = {
            "items": [
                {
                    "id": "F001",
                    "fact": "主评给出低分，该项扣至 2.5 分",
                    "evidence": ["runs.jsonl#r1", "src/combat.js:128"],
                    "counter_evidence": "无反证，但判定为 P0 问题",
                },
                {
                    "id": "F002",
                    "fact": "局内第 3 波结算得分 12450，帧率 60fps，缓冲计数 67",
                    "evidence": "runs.jsonl#r3; shots/wave3.png",
                    "counter_evidence": "未发现反证",
                },
                {
                    "id": "F003",
                    "fact": "命中判定异常参考 player.ts#L45 与 boss.gd:210",
                    "evidence": "rec/hit.mp4#00:12",
                },
            ]
        }
        pack = pack_review([{"run_id": "r1"}], {}, {}, findings=findings)
        warnings = pack.get("leak_warnings")
        self.assertIsInstance(warnings, list)
        joined = "\n".join(warnings)
        self.assertIn("F001", joined)
        self.assertIn("主评", joined)
        self.assertIn("2.5", joined)
        self.assertIn("P0", joined)
        self.assertIn("src/combat.js:128", joined)
        self.assertIn("F003", joined)
        self.assertIn("player.ts#L45", joined)
        self.assertIn("boss.gd:210", joined)
        # Clean F002 must NOT trigger any false positive
        self.assertNotIn("F002", joined)

    def test_pack_review_cli_prints_stderr_and_enforces_strict_exit_code(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            runs_p = root / "runs.jsonl"
            runs_p.write_text(json.dumps({"run_id": "r1", "score": 100}) + "\n", encoding="utf-8")
            leaky_f = root / "findings_leaky.json"
            leaky_f.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "id": "F010",
                                "fact": "主评判定属于 P1 问题，见 core.py:42",
                                "evidence": "runs.jsonl#r1",
                            }
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            clean_f = root / "findings_clean.json"
            clean_f.write_text(
                json.dumps(
                    {
                        "items": [
                            {
                                "id": "F020",
                                "fact": "第 2 波 3 次冲刺未触发无敌帧",
                                "evidence": "rec/clip.mp4#00:15",
                            }
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            out_dir = root / "pack1"
            err_buf = io.StringIO()
            with redirect_stderr(err_buf):
                rc_default = cli.main(
                    ["pack-review", str(runs_p), str(out_dir), "--findings", str(leaky_f)]
                )
            self.assertEqual(rc_default, 0)
            self.assertIn("F010", err_buf.getvalue())
            saved = json.loads((out_dir / "review-pack.json").read_text(encoding="utf-8"))
            self.assertTrue(saved.get("leak_warnings"))

            out_dir2 = root / "pack2"
            err_buf2 = io.StringIO()
            with redirect_stderr(err_buf2):
                rc_strict = cli.main(
                    ["pack-review", str(runs_p), str(out_dir2), "--findings", str(leaky_f), "--strict"]
                )
            self.assertEqual(rc_strict, 2)
            self.assertIn("F010", err_buf2.getvalue())

            out_dir3 = root / "pack3"
            err_buf3 = io.StringIO()
            with redirect_stderr(err_buf3):
                rc_clean = cli.main(
                    ["pack-review", str(runs_p), str(out_dir3), "--findings", str(clean_f), "--strict"]
                )
            self.assertEqual(rc_clean, 0)
            self.assertEqual(err_buf3.getvalue().strip(), "")

    def test_findings_reference_doc_includes_blind_boundary_rule(self) -> None:
        doc_path = (
            REPO_ROOT / "skills" / "game-playtest-run" / "references" / "findings-ledger-and-blind-play.md"
        )
        text = doc_path.read_text(encoding="utf-8")
        self.assertIn("leak_warnings", text)
        self.assertIn("--strict", text)


class TestP207WhatIfD11ASubanchorsAndHint(unittest.TestCase):
    EXPECTED_HINT = (
        "提示：美术提分请在 expected_gain.dimensions 或 whatif.set 中直接填写子锚点 A1–A6（如 A3/A4/A5），"
        "而非只填母维度 D11A"
    )

    def _base_primary_with_subanchors(self, sub_score: float = 3.0) -> dict:
        dims = {
            d: {"raw_score": 4.0, "effective_score": 4.0, "evidence_level": "E3"}
            for d in ("D1", "D2", "D3", "D4", "D5", "D6", "D7", "D8", "D9", "D10", "D11B", "D12")
        }
        dims["D11A"] = {
            "raw_score": sub_score,
            "effective_score": sub_score,
            "evidence_level": "E2",
            "subanchors": {
                k: {"raw_score": sub_score, "effective_score": sub_score, "evidence_level": "E2"}
                for k in ("A1", "A2", "A3", "A4", "A5", "A6")
            },
        }
        return {
            "scoring_version": "v2.1-art-first",
            "calibrated": False,
            "errors_under_normal_load": 0,
            "dimensions": dims,
        }

    def test_expected_dim_deltas_supports_a1_to_a6_subanchors(self) -> None:
        primary = self._base_primary_with_subanchors(3.0)
        metrics = {"summary": {"errors_under_normal_load": 0}}
        sim = run_whatif_single(
            metrics,
            primary,
            expected_dim_deltas={"A3": 0.5, "A4": 0.5, "A5": 0.5},
            label="I002",
        )
        # Weights: A3=20, A4=15, A5=10 -> delta D11A = 0.5 * 45 / 100 = +0.225
        self.assertGreater(sim["weighted_delta"], 0.0)
        self.assertIn("D11A", sim["dimensions"])
        self.assertAlmostEqual(sim["dimensions"]["D11A"]["after"], 3.23, places=2)
        self.assertNotIn(self.EXPECTED_HINT, sim["cap_warnings"])

    def test_parent_d11a_expected_delta_or_zero_warning_appends_subanchor_hint(self) -> None:
        primary = self._base_primary_with_subanchors(3.0)
        metrics = {"summary": {"errors_under_normal_load": 0}}

        # Case 1: expected_dim_deltas only specifies parent D11A -> D11A does not move + hint appended
        sim_parent = run_whatif_single(
            metrics,
            primary,
            expected_dim_deltas={"D11A": 1.0},
            label="I-ART-PARENT",
        )
        self.assertAlmostEqual(sim_parent["weighted_delta"], 0.0, places=6)
        self.assertIn(self.EXPECTED_HINT, sim_parent["cap_warnings"])

        # Case 2: D11A already at Bot 4.0 cap -> whatif.set D11A=4.5 produces D11A +0 warning + hint
        primary_capped = self._base_primary_with_subanchors(4.0)
        sim_capped = run_whatif_single(
            metrics,
            primary_capped,
            set_overrides={"D11A": 4.5},
            label="I-ART-CAP",
        )
        self.assertIn(self.EXPECTED_HINT, sim_capped["cap_warnings"])

    def test_improvements_example_files_have_i002_subanchors_and_match_bytes(self) -> None:
        p1 = REPO_ROOT / "templates" / "improvements.example.json"
        p2 = REPO_ROOT / "skills" / "game-playtest-eval" / "templates" / "improvements.example.json"
        raw1 = p1.read_bytes()
        raw2 = p2.read_bytes()
        self.assertEqual(raw1, raw2)
        self.assertNotIn(b"\r\n", raw1)
        self.assertFalse(raw1.startswith(b"\xef\xbb\xbf"))

        doc = json.loads(raw1.decode("utf-8"))
        by_id = {it["id"]: it for it in doc.get("items", [])}
        self.assertIn("I002", by_id)
        dims_gain = by_id["I002"]["expected_gain"]["dimensions"]
        for sub in ("A3", "A4", "A5"):
            self.assertIn(sub, dims_gain)
            self.assertGreater(float(dims_gain[sub]), 0.0)
        self.assertNotIn("D11A", dims_gain)

        batch = run_whatif_batch(
            {"summary": {"errors_under_normal_load": 0}},
            self._base_primary_with_subanchors(3.0),
            doc,
        )
        res_by_id = {it["id"]: it for it in batch["items"]}
        self.assertGreater(res_by_id["I002"]["weighted_delta"], 0.0)

    def test_whatif_reference_doc_mentions_a1_a6_subanchors(self) -> None:
        doc_path = (
            REPO_ROOT / "skills" / "game-playtest-eval" / "references" / "whatif-and-cross-repo-bridge.md"
        )
        text = doc_path.read_text(encoding="utf-8")
        self.assertIn("A1–A6", text)
        self.assertIn("expected_gain.dimensions", text)


if __name__ == "__main__":
    unittest.main()
