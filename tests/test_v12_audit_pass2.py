#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TDD suite for v1.2 audit pass 2 fixes (items 1-8)."""

from __future__ import annotations

import importlib.util
import io
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stdout

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from playtest_eval import advice, cli, report, review, tasks, video_scorer  # noqa: E402
from playtest_eval.config_loader import load_config  # noqa: E402
from playtest_eval.metrics import compute_metrics  # noqa: E402
from playtest_eval.scorer import score_evaluation  # noqa: E402
from playtest_eval.whatif import run_whatif_single  # noqa: E402


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class TestItem1SkillConfigsSyncAndVerify(unittest.TestCase):
    """Item 1: skills/game-playtest-eval/configs 8 art-first*.yaml + sync_to_skills + verify_repo check_sync."""

    EXPECTED_ART_FIRST = (
        "art-first.yaml",
        "art-first-internal.yaml",
        "art-first-ios.yaml",
        "art-first-steam-defaults.yaml",
        "art-first-steam-demo.yaml",
        "art-first-steam-release.yaml",
        "art-first-wechat.yaml",
        "art-first-wechat-ua.yaml",
    )

    def test_eval_and_gate_skills_contain_all_8_art_first_configs_byte_identical(self) -> None:
        root_cfg = REPO_ROOT / "configs"
        for skill_name in ("game-playtest-eval", "game-playtest-gate"):
            skill_cfg = REPO_ROOT / "skills" / skill_name / "configs"
            for fname in self.EXPECTED_ART_FIRST:
                src = root_cfg / fname
                dst = skill_cfg / fname
                self.assertTrue(dst.is_file(), f"Missing {dst}")
                self.assertEqual(src.read_bytes(), dst.read_bytes(), f"Byte drift: {dst}")

    def test_bundle_sync_to_skills_syncs_configs_and_templates_skipping_minipxi(self) -> None:
        bundle_mod = _load_module("bundle_skill_cli_mod", REPO_ROOT / "tools" / "bundle_skill_cli.py")
        with tempfile.TemporaryDirectory() as td:
            fake_root = Path(td)
            (fake_root / "configs").mkdir(parents=True)
            (fake_root / "templates").mkdir(parents=True)
            (fake_root / "configs" / "art-first.yaml").write_bytes(b'{"v": "root-cfg"}\n')
            (fake_root / "configs" / "calibration.template.yaml").write_bytes(b"root-cal-yaml\n")
            (fake_root / "templates" / "evidence.example.json").write_bytes(b'{"v": "root-ev"}\n')
            (fake_root / "templates" / "miniPXI.md").write_bytes(b"root miniPXI\n")

            eval_skill = fake_root / "skills" / "game-playtest-eval"
            (eval_skill / "configs").mkdir(parents=True)
            (eval_skill / "templates").mkdir(parents=True)
            (eval_skill / "configs" / "art-first.yaml").write_bytes(b'{"v": "stale"}\n')
            (eval_skill / "templates" / "calibration.template.yaml").write_bytes(b"stale-cal\n")
            (eval_skill / "templates" / "evidence.example.json").write_bytes(b'{"v": "stale"}\n')

            run_skill = fake_root / "skills" / "game-playtest-run"
            (run_skill / "templates").mkdir(parents=True)
            (run_skill / "templates" / "miniPXI.md").write_bytes(b"custom-skill-minipxi\n")
            (run_skill / "templates" / "calibration.template.yaml").write_bytes(b"stale-cal-run\n")

            bundle_mod.sync_to_skills(b"# cli\n", repo_root=fake_root)

            self.assertEqual((eval_skill / "configs" / "art-first.yaml").read_bytes(), b'{"v": "root-cfg"}\n')
            self.assertEqual((eval_skill / "templates" / "calibration.template.yaml").read_bytes(), b"root-cal-yaml\n")
            self.assertEqual((eval_skill / "templates" / "evidence.example.json").read_bytes(), b'{"v": "root-ev"}\n')
            self.assertEqual((run_skill / "templates" / "calibration.template.yaml").read_bytes(), b"root-cal-yaml\n")
            # Intentionally customized relative link in game-playtest-run/templates/miniPXI.md must be preserved
            self.assertEqual((run_skill / "templates" / "miniPXI.md").read_bytes(), b"custom-skill-minipxi\n")

    def test_verify_repo_check_sync_catches_missing_art_first_and_template_drift(self) -> None:
        vr = _load_module("verify_repo_mod", REPO_ROOT / "source-notes" / "verify_repo.py")
        with tempfile.TemporaryDirectory() as td:
            fake_root = Path(td)
            # Minimal valid layout mirrored from real repo for check_sync
            for sub in ("code", "configs", "templates", "tools"):
                shutil.copytree(REPO_ROOT / sub, fake_root / sub)
            shutil.copytree(REPO_ROOT / "skills", fake_root / "skills")
            # Ensure baseline has all 8 art-first configs in eval before testing mutations
            for fname in self.EXPECTED_ART_FIRST:
                dst = fake_root / "skills" / "game-playtest-eval" / "configs" / fname
                if not dst.exists():
                    dst.write_bytes((fake_root / "configs" / fname).read_bytes())

            orig_root = vr.ROOT
            try:
                vr.ROOT = fake_root
                # 1. Remove one art-first yaml from eval -> must report error
                (fake_root / "skills" / "game-playtest-eval" / "configs" / "art-first-ios.yaml").unlink()
                errs_missing: list[str] = []
                vr.check_sync(errs_missing)
                self.assertTrue(
                    any("art-first-ios.yaml" in e for e in errs_missing),
                    f"Expected missing art-first-ios.yaml error, got {errs_missing}",
                )

                # Restore and introduce template drift -> must report error
                (fake_root / "skills" / "game-playtest-eval" / "configs" / "art-first-ios.yaml").write_bytes(
                    (fake_root / "configs" / "art-first-ios.yaml").read_bytes()
                )
                (fake_root / "skills" / "game-playtest-eval" / "templates" / "evidence.example.json").write_bytes(
                    b"{}\n"
                )
                errs_drift: list[str] = []
                vr.check_sync(errs_drift)
                self.assertTrue(
                    any("evidence.example.json" in e for e in errs_drift),
                    f"Expected template drift error, got {errs_drift}",
                )
            finally:
                vr.ROOT = orig_root


class TestItem2InstallScriptsAndReadme(unittest.TestCase):
    """Item 2: install_skills.{ps1,sh} + README 8 targets (Cursor & Grok) + eval advise duty."""

    def test_install_scripts_include_cursor_and_grok_with_utf8_no_bom_lf(self) -> None:
        ps1_path = REPO_ROOT / "scripts" / "install_skills.ps1"
        sh_path = REPO_ROOT / "scripts" / "install_skills.sh"
        for p in (ps1_path, sh_path):
            raw = p.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM forbidden in {p}")
            self.assertNotIn(b"\r\n", raw, f"CRLF forbidden in {p}")

        ps1_txt = ps1_path.read_text(encoding="utf-8")
        self.assertIn("(Join-Path $HOME '.cursor\\skills')", ps1_txt)
        self.assertIn("(Join-Path $HOME '.grok\\skills')", ps1_txt)

        sh_txt = sh_path.read_text(encoding="utf-8")
        self.assertIn('"${HOME}/.cursor/skills"', sh_txt)
        self.assertIn('"${HOME}/.grok/skills"', sh_txt)
        self.assertIn("默认的 8 个全局目录", sh_txt)
        self.assertNotIn("默认的 6 个全局目录", sh_txt)

    def test_readme_documents_eval_advise_and_eight_targets(self) -> None:
        readme_txt = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        eval_row = [line for line in readme_txt.splitlines() if "`game-playtest-eval`" in line and "|" in line]
        self.assertTrue(eval_row)
        self.assertIn("advise 排序改进方案与意见", eval_row[0])
        self.assertIn("八个全局技能目录", readme_txt)
        self.assertIn("~/.cursor/skills", readme_txt)
        self.assertIn("~/.grok/skills", readme_txt)


class TestItem3AdviceAndWhatIfD11AAndAliases(unittest.TestCase):
    """Item 3: advice.py _ev_reason aliases, D11A missing/sub-floor closure; whatif.py missing_submetric & vetoes."""

    def _base_metrics(self) -> dict:
        return compute_metrics(str(REPO_ROOT / "fixtures" / "sample-action-r1" / "runs.jsonl"))

    def _base_dims(self, d11a_entry: dict) -> dict:
        dims = {
            d: {"evidence": "E3", "score": 4.5, "reason": "ok", "reference": "runs.jsonl#r1"}
            for d in ("D1", "D2", "D3", "D4", "D5", "D6", "D7", "D8", "D9", "D10", "D11B", "D12")
        }
        dims["D11A"] = d11a_entry
        return {"dimensions": dims}

    def test_ev_reason_reads_alias_priority_order(self) -> None:
        ev = {
            "dimensions": {
                "D1": {"deduction_note": "来自 deduction_note", "citation": "shots/d1.png"},
                "D2": {"note": "来自 note", "evidence_ref": "runs.jsonl#d2"},
                "D3": {
                    "reason": "优先 reason",
                    "deduction_note": "次级 deduction_note",
                    "reference": "优先 ref",
                    "citation": "次级 cite",
                },
            }
        }
        self.assertEqual(advice._ev_reason(ev, "D1"), "来自 deduction_note；shots/d1.png")
        self.assertEqual(advice._ev_reason(ev, "D2"), "来自 note；runs.jsonl#d2")
        self.assertEqual(advice._ev_reason(ev, "D3"), "优先 reason；优先 ref")

    def test_advice_d11a_missing_subanchor_emits_evidence_item_and_never_bare_d11a(self) -> None:
        metrics = self._base_metrics()
        cfg = load_config(str(REPO_ROOT / "configs" / "art-first.yaml"))  # Poki: d11a_min=4.0
        subs = {
            "A1": {"evidence": "E3", "score": 4.2, "reason": "ok", "reference": "shots/a1.png"},
            "A2": {"evidence": "E3", "score": 4.2, "reason": "ok", "reference": "shots/a2.png"},
            "A3": {"evidence": "E3", "score": 3.2, "deduction_note": "边缘锯齿", "citation": "shots/a3.png"},
            "A4": {"evidence": "E3", "score": 4.2, "reason": "ok", "reference": "shots/a4.png"},
            "A5": {"evidence": "E3", "score": 4.2, "reason": "ok", "reference": "shots/a5.png"},
            # A6 intentionally missing
        }
        ev = self._base_dims({"evidence": "E3", "subanchors": subs})
        primary = score_evaluation(metrics, cfg, None, evidence=ev)
        # Missing A6 caps D11A at 3.5 (< 4.0 Poki line)
        self.assertLessEqual(primary["dimensions"]["D11A"]["effective_score"], 3.5)

        adv = advice.build_advice(metrics, primary, config=cfg, evidence=ev, genre="action")
        # Must emit A3 subanchor item with aliased evidence reason
        a3_items = [it for it in adv["items"] if it.get("subanchor") == "A3"]
        self.assertTrue(a3_items, "Measured weak A3 must still produce a subanchor item")
        self.assertIn("边缘锯齿", a3_items[0]["why"])
        self.assertIn("shots/a3.png", a3_items[0]["why"])

        # Must emit 1 evidence item for missing A6 without fabricated whatif.set
        miss_items = [it for it in adv["items"] if "补测 D11A 未取证子锚点（A6）" in it.get("title", "")]
        self.assertEqual(len(miss_items), 1)
        self.assertEqual(miss_items[0]["dimensions_targeted"], ["D11A"])
        self.assertIsNone(miss_items[0]["subanchor"])
        self.assertEqual(miss_items[0]["route_bucket"], "evidence")
        self.assertEqual(miss_items[0]["expected_gain"], {"dimensions": {}, "confidence": "低"})
        self.assertFalse(miss_items[0].get("whatif"))
        self.assertTrue(miss_items[0]["gate_blocking"])

        # Must NEVER fall back to a bare D11A improvement item with whatif.set={"D11A": ...}
        bare_d11a = [
            it
            for it in adv["items"]
            if "D11A" in (it.get("whatif") or {}).get("set", {}) and it.get("route_bucket") != "calibration"
        ]
        self.assertEqual(bare_d11a, [], f"Must not emit bare D11A item: {bare_d11a}")

    def test_advice_d11a_all_subs_at_4_0_under_steam_s2_4_2_emits_subanchor_items_not_bare_d11a(self) -> None:
        metrics = self._base_metrics()
        cfg = load_config(str(REPO_ROOT / "configs" / "art-first-steam-release.yaml"))  # d11a_min=4.2, a_sub_min=3.5
        subs = {
            sk: {"evidence": "E3", "score": 4.0, "reason": f"{sk} 达 4.0", "reference": f"shots/{sk}.png"}
            for sk in ("A1", "A2", "A3", "A4", "A5", "A6")
        }
        ev = self._base_dims({"evidence": "E3", "subanchors": subs})
        primary = score_evaluation(metrics, cfg, None, evidence=ev)
        adv = advice.build_advice(metrics, primary, config=cfg, evidence=ev, genre="action")

        sub_items = [it for it in adv["items"] if it.get("subanchor") in ("A1", "A2", "A3", "A4", "A5", "A6")]
        self.assertEqual({it["subanchor"] for it in sub_items}, {"A1", "A2", "A3", "A4", "A5", "A6"})
        bare_d11a = [
            it
            for it in adv["items"]
            if "D11A" in (it.get("whatif") or {}).get("set", {}) and it.get("route_bucket") != "calibration"
        ]
        self.assertEqual(bare_d11a, [], f"Must not fall back to bare D11A under Steam S2: {bare_d11a}")

    def test_whatif_filling_missing_a6_unlocks_3_5_cap_and_vetoes_alias_works(self) -> None:
        metrics = {"summary": {"errors_under_normal_load": 0}}
        dims = {
            d: {"raw_score": 4.2, "effective_score": 4.2, "evidence_level": "E3"}
            for d in ("D1", "D2", "D3", "D4", "D5", "D6", "D7", "D8", "D9", "D10", "D11B", "D12")
        }
        dims["D11A"] = {
            "raw_score": 4.0,
            "effective_score": 3.5,
            "evidence_level": "E3",
            "cap_reasons": ["缺少子锚点 (A6)，按已测权重归一并封顶 3.5"],
            "subanchors": {
                "A1": {"raw_score": 4.0, "effective_score": 4.0, "evidence_level": "E3"},
                "A2": {"raw_score": 4.0, "effective_score": 4.0, "evidence_level": "E3"},
                "A3": {"raw_score": 4.0, "effective_score": 4.0, "evidence_level": "E3"},
                "A4": {"raw_score": 4.0, "effective_score": 4.0, "evidence_level": "E3"},
                "A5": {"raw_score": 4.0, "effective_score": 4.0, "evidence_level": "E3"},
                "A6": {"raw_score": None, "effective_score": None, "evidence_level": "E0"},
            },
        }
        primary = {
            "scoring_version": "v2.1-art-first",
            "calibrated": False,
            "errors_under_normal_load": 0,
            "dimensions": dims,
        }
        sim = run_whatif_single(metrics, primary, set_overrides={"A6": 4.0}, label="FILL-A6")
        self.assertAlmostEqual(sim["dimensions"]["D11A"]["before"], 3.5, places=2)
        self.assertAlmostEqual(sim["dimensions"]["D11A"]["after"], 4.0, places=2)
        self.assertGreater(sim["weighted_delta"], 0.1)

        # evidence_set with plural "vetoes" must unblock a gate previously blocked by evidence["vetoes"]
        ev_blocked = {"vetoes": {"ai_watermark_or_garbled_text": True}}
        cfg = {"gate": {"platform_profile": "internal"}}
        # Give all 6 subanchors so D11A passes internal gate
        primary_passable = json.loads(json.dumps(primary))
        primary_passable["dimensions"]["D11A"]["effective_score"] = 4.0
        primary_passable["dimensions"]["D11A"]["cap_reasons"] = []
        primary_passable["dimensions"]["D11A"]["subanchors"]["A6"] = {
            "raw_score": 4.0,
            "effective_score": 4.0,
            "evidence_level": "E3",
        }
        sim_veto = run_whatif_single(
            metrics,
            primary_passable,
            evidence_set={"vetoes": {"ai_watermark_or_garbled_text": False}},
            config=cfg,
            evidence=ev_blocked,
            label="CLEAR-VETOES",
        )
        self.assertEqual(sim_veto["before_gate_status"], "fail")
        self.assertEqual(sim_veto["after_gate_status"], "pass")
        self.assertTrue(sim_veto["gate_unblocked"])


class TestItem4VideoScorerIdleStaticHoldExemption(unittest.TestCase):
    """Item 4: telemetry 60fps smooth + 0 black frames exempts VF-FREEZE-BLACK into non-blocking VF-IDLE-STATIC-HOLD."""

    def _freeze_probe(self, *, black_cnt: int = 0, black_ratio: float = 0.0) -> dict:
        return {
            "schema_version": "1.1",
            "frame_count": 300,
            "fps": 60.0,
            "metadata": {"path": "capture_idle_hold.mp4"},
            "config": {"genre": "action", "hit_feel": "auto"},
            "track_a": {
                "freeze_run_max_ms": 1200.0,
                "freeze_events_per_min": 6.0,
                "drop_cadence_ratio": 0.45,
                "black_frame_count": black_cnt,
                "black_frame_ratio": black_ratio,
                "effective_fps": 30.0,
                "stepped_anim_ratio": 0.10,
                "motion_smoothness": 0.85,
                "flashes_per_sec_max": 0,
                "overexposed_area_p95": 0.02,
                "static_area_ratio": 0.25,
                "hud_edge_stability": 0.98,
                "camera_jitter_score": 0.95,
                "active_frame_ratio": 0.65,
                "stutter_events": [{"start_frame": 12, "frames": 72, "duration_ms": 1200.0}],
                "audio": {"has_audio": False},
            },
            "track_b": {"hit_events": []},
        }

    def test_smooth_telemetry_zero_black_exempts_blocking_freeze_to_p2_review_and_m1_3_5(self) -> None:
        probe = self._freeze_probe(black_cnt=0, black_ratio=0.0)
        smooth_runs = [
            {"run_id": "r1", "fps_avg": 60.2, "frame_time_p95_ms": 16.4, "errors": 0},
            {"run_id": "r2", "fps_avg": 60.0, "frame_time_p95_ms": 16.5, "errors": 0},
        ]
        scored = video_scorer.score_video_probe(probe, genre="action", runs_records=smooth_runs)

        xc = scored["telemetry_cross_check"]
        self.assertTrue(xc["idle_or_capture_hold_exempt"])
        self.assertIn("已排除 D12 主线程卡死阻断", xc["note"])

        m1 = scored["dynamic_scorecard"]["metrics"]["M1"]
        self.assertEqual(m1["score"], 3.5)
        self.assertIn("已排除 D12 主线程卡死阻断", m1["note"])

        codes = {d["code"]: d for d in scored["findings_drafts"]}
        self.assertNotIn("VF-FREEZE-BLACK", codes)
        self.assertIn("VF-IDLE-STATIC-HOLD", codes)
        idle_f = codes["VF-IDLE-STATIC-HOLD"]
        self.assertEqual(idle_f["severity"], "P2")
        self.assertEqual(idle_f["dimension"], "D9/M1")
        self.assertEqual(idle_f["verification"], "requires_sheet_confirmation")
        self.assertFalse(idle_f["blocking"])
        self.assertEqual(idle_f["remediation_bridge"], "design-game")

        self.assertFalse(scored["evidence_patch"]["dimension_evidence"]["D12"]["blocking_defect"])

    def test_negative_controls_preserve_blocking_vf_freeze_black(self) -> None:
        # Control A: no --runs -> remains blocking VF-FREEZE-BLACK
        probe = self._freeze_probe()
        no_runs = video_scorer.score_video_probe(probe, genre="action")
        self.assertIn("VF-FREEZE-BLACK", {d["code"] for d in no_runs["findings_drafts"]})
        self.assertTrue(no_runs["evidence_patch"]["dimension_evidence"]["D12"]["blocking_defect"])
        self.assertLessEqual(no_runs["dynamic_scorecard"]["metrics"]["M1"]["score"], 1.5)

        # Control B: low FPS (<55) -> remains blocking
        low_fps = [{"run_id": "r1", "fps_avg": 48.0, "frame_time_p95_ms": 16.0, "errors": 0}]
        sc_low = video_scorer.score_video_probe(probe, genre="action", runs_records=low_fps)
        self.assertFalse(sc_low["telemetry_cross_check"]["idle_or_capture_hold_exempt"])
        self.assertIn("VF-FREEZE-BLACK", {d["code"] for d in sc_low["findings_drafts"]})
        self.assertTrue(sc_low["evidence_patch"]["dimension_evidence"]["D12"]["blocking_defect"])

        # Control C: high P95 (>22ms) -> remains blocking
        high_ft = [{"run_id": "r1", "fps_avg": 60.0, "frame_time_p95_ms": 28.0, "errors": 0}]
        sc_ft = video_scorer.score_video_probe(probe, genre="action", runs_records=high_ft)
        self.assertFalse(sc_ft["telemetry_cross_check"]["idle_or_capture_hold_exempt"])
        self.assertIn("VF-FREEZE-BLACK", {d["code"] for d in sc_ft["findings_drafts"]})

        # Control D: normal_load_errors > 0 -> remains blocking
        with_err = [{"run_id": "r1", "fps_avg": 60.0, "frame_time_p95_ms": 16.0, "console_errors": 1}]
        sc_err = video_scorer.score_video_probe(probe, genre="action", runs_records=with_err)
        self.assertFalse(sc_err["telemetry_cross_check"]["idle_or_capture_hold_exempt"])
        self.assertIn("VF-FREEZE-BLACK", {d["code"] for d in sc_err["findings_drafts"]})

        # Control E: black frames > 0 -> remains blocking even with smooth runs
        probe_blk = self._freeze_probe(black_cnt=1, black_ratio=0.003)
        smooth_runs = [{"run_id": "r1", "fps_avg": 60.0, "frame_time_p95_ms": 16.0, "errors": 0}]
        sc_blk = video_scorer.score_video_probe(probe_blk, genre="action", runs_records=smooth_runs)
        self.assertFalse(sc_blk["telemetry_cross_check"]["idle_or_capture_hold_exempt"])
        self.assertIn("VF-FREEZE-BLACK", {d["code"] for d in sc_blk["findings_drafts"]})
        self.assertTrue(sc_blk["evidence_patch"]["dimension_evidence"]["D12"]["blocking_defect"])


class TestItem5TasksAndReportConsumeAdviseOutput(unittest.TestCase):
    """Item 5: tasks.py & report.py seamlessly consume advise output without a separate --whatif."""

    def test_tasks_detects_dimensions_targeted_subanchor_and_renders_inline_whatif(self) -> None:
        item = {
            "id": "A001",
            "title": "提升界面一致性",
            "dimensions_targeted": ["D3"],
            "subanchor": "A5",
            "why": "操作反馈与界面需对齐",
            "change": "补充反馈与状态切换",
            "effort": "S",
            "before_weighted": 3.85,
            "after_weighted": 4.12,
            "weighted_delta_display": 0.27,
            "priority_score": 0.162,
            "cap_warnings": ["⚠️ A001 封顶测试告警"],
        }
        bridges = tasks.detect_bridge_hints(item)
        triggers = [b["trigger"] for b in bridges]
        self.assertTrue(any("D3" in t for t in triggers), f"Missing D3 bridge from dimensions_targeted: {triggers}")
        self.assertTrue(any("A5" in t for t in triggers), f"Missing A5 bridge from subanchor: {triggers}")

        card = tasks.render_task_card(item, whatif_entry=None)
        self.assertIn("What-If 实算加权变化（相对主评）：3.85 -> 4.12（+0.2700）", card)
        self.assertIn("优先分：0.1620", card)
        self.assertIn("⚠️ A001 封顶测试告警", card)

    def test_report_falls_back_to_improvements_path_to_gate_and_cap_warnings(self) -> None:
        adv_doc = {
            "items": [
                {
                    "id": "A001",
                    "change": "补齐前摇预警",
                    "dimensions_targeted": ["D4"],
                    "weighted_delta_display": 0.15,
                    "effort": "S",
                    "priority_score": 0.15,
                    "gate_blocking": True,
                }
            ],
            "path_to_gate": {
                "combo": ["A001"],
                "expected_weighted": 4.25,
                "reached": True,
                "retest": "L1 复测",
            },
            "cap_warnings": ["⚠️ A002 受 Bot 4.0 封顶限制，实际提分 +0"],
        }
        md = report.generate_report(
            metrics={"summary": {"total_runs": 1}},
            primary={"dimensions": {}},
            merged={"dimensions": {}},
            gate={"status": "fail", "platform_profile": "internal", "blocking_reasons": []},
            improvements=adv_doc,
            whatif=None,
        )
        self.assertIn("`A001` -> 预计加权分 4.25", md)
        self.assertNotIn("待通过 `whatif` 试算生成", md)
        self.assertIn("**What-If 封顶告警**", md)
        self.assertIn("⚠️ A002 受 Bot 4.0 封顶限制", md)


class TestItem6ReviewLeakScanExtended(unittest.TestCase):
    """Item 6: pack_review leak scan extends to evidence_facts and structured attachments with 0 FP on template."""

    def test_scan_catches_leaks_in_evidence_facts_and_structured_attachments(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            att_json = root / "summary.json"
            att_json.write_text(
                json.dumps(
                    {
                        "comment": "该缺陷属于 P1 级别，主评已扣至 3.0 分，源码在 player.py:88",
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            leaky_evidence = {
                "round": "r1",
                "metrics": {
                    "latency": {
                        "value": 3.5,
                        "reason": "主评判定 P0 问题，见 engine/input.js:42",
                    }
                },
            }
            pack = review.pack_review(
                [{"run_id": "r1"}],
                {},
                {},
                evidence=leaky_evidence,
                attachments=[att_json],
                out_dir=root / "out",
            )
            joined = "\n".join(pack["leak_warnings"])
            self.assertIn("[evidence_facts.metrics.latency.reason]", joined)
            self.assertIn("engine/input.js:42", joined)
            self.assertIn("[attachment:summary.json]", joined)
            self.assertIn("player.py:88", joined)

    def test_evidence_example_template_triggers_zero_leak_warnings(self) -> None:
        ev_doc = json.loads((REPO_ROOT / "templates" / "evidence.example.json").read_text(encoding="utf-8"))
        pack = review.pack_review([{"run_id": "r1"}], {}, {}, evidence=ev_doc)
        self.assertEqual(pack["leak_warnings"], [], f"False positive leak warnings: {pack['leak_warnings']}")


class TestItem7CliCalibrationAndGuardOut(unittest.TestCase):
    """Item 7: calibration --out/--out-csv and guard --out."""

    def test_calibration_out_and_out_csv_aliases(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cal_p = REPO_ROOT / "configs" / "calibration.template.yaml"
            csv1 = root / "cal1.csv"
            csv2 = root / "cal2.csv"
            self.assertEqual(cli.main(["calibration", str(cal_p), "--out", str(csv1)]), 0)
            self.assertTrue(csv1.is_file())
            self.assertEqual(cli.main(["calibration", str(cal_p), "--out-csv", str(csv2)]), 0)
            self.assertTrue(csv2.is_file())

    def test_guard_out_writes_json_file_and_omitting_writes_stdout(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            out_p = Path(td) / "guard.json"
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli.main(["guard", "--min-available-mb", "1", "--out", str(out_p)])
            self.assertEqual(rc, 0)
            self.assertTrue(out_p.is_file())
            self.assertEqual(buf.getvalue().strip(), "")
            data = json.loads(out_p.read_text(encoding="utf-8"))
            self.assertEqual(data["exit_code"], 0)

            buf2 = io.StringIO()
            with redirect_stdout(buf2):
                rc2 = cli.main(["guard", "--min-available-mb", "1"])
            self.assertEqual(rc2, 0)
            data2 = json.loads(buf2.getvalue())
            self.assertEqual(data2["exit_code"], 0)


class TestItem8GuideAndSkillDocsSync(unittest.TestCase):
    """Item 8: Guide 14.6 bitmap fallback wording + run/eval SKILL.md optional flags and <=35 lines."""

    def test_guide_14_6_mentions_bitmap_fallback_not_plain_degradation(self) -> None:
        guide_txt = (REPO_ROOT / "游戏试玩评测指南.md").read_text(encoding="utf-8")
        self.assertIn("纯标准库 5×7 位图字体直接在 PNG 左上角烙印帧号与时间戳角标，并附同名 JSON 索引", guide_txt)
        self.assertNotIn("自动降级为纯拼图加同名 JSON 帧号索引", guide_txt)

    def test_run_and_eval_skills_include_width_and_runs_flags_and_stay_compact(self) -> None:
        run_skill = (REPO_ROOT / "skills" / "game-playtest-run" / "SKILL.md").read_text(encoding="utf-8")
        eval_skill = (REPO_ROOT / "skills" / "game-playtest-eval" / "SKILL.md").read_text(encoding="utf-8")

        self.assertLessEqual(len(run_skill.splitlines()), 35)
        self.assertLessEqual(len(eval_skill.splitlines()), 35)
        self.assertNotIn("../../", run_skill)
        self.assertNotIn("../../", eval_skill)

        self.assertIn("[--width 320]", run_skill)
        self.assertIn("[--runs runs.jsonl]", run_skill)
        self.assertIn("[--runs runs.jsonl]", eval_skill)


if __name__ == "__main__":
    unittest.main()
