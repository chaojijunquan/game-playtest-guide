#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""End-to-end CLI, --video backfill, G1-G6 zero-regression, and standalone bundle tests (V11-L1-S4)."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from playtest_eval import cli as eval_cli  # noqa: E402
from playtest_eval import self_test as eval_self_test  # noqa: E402
from playtest_eval import video_io  # noqa: E402
from playtest_eval.config_loader import load_rules  # noqa: E402
from playtest_eval.scorer import evaluate_payload  # noqa: E402


EXPECTED_SUBCOMMANDS = {
    "art-gate",
    "validate",
    "metrics",
    "score",
    "pack-review",
    "merge",
    "gate",
    "whatif",
    "tasks",
    "report",
    "calibration",
    "guard",
    "sequential",
    "probe",
    "record",
    "video-probe",
    "video-score",
    "advise",
    "balance-audit",
}


def _run_pkg_cli(args, cwd=None):
    env = dict(__import__("os").environ)
    env["PYTHONPATH"] = str(TOOLS_DIR)
    return subprocess.run(
        [sys.executable, "-B", "-m", "playtest_eval", *args],
        cwd=str(cwd or REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
        check=False,
    )


class TestCliSubcommandsAndG1G6Regression(unittest.TestCase):
    """Verify the exact 19-subcommand surface (v1.6 adds `balance-audit`) and G1-G6 zero regression without --video."""

    def test_parser_exposes_exact_subcommands(self) -> None:
        parser = eval_cli.build_parser()
        sub_actions = [a for a in parser._actions if getattr(a, "choices", None) and isinstance(a.choices, dict)]
        self.assertTrue(sub_actions, "Subparsers action not found")
        actual = set(sub_actions[0].choices.keys())
        self.assertEqual(len(actual), 19, f"Expected 19 subcommands, got {len(actual)}: {sorted(actual)}")
        self.assertEqual(actual, EXPECTED_SUBCOMMANDS)

    def test_g1_to_g6_golden_invariants_unchanged_without_video(self) -> None:
        rules = load_rules()
        got = {}
        for name, payload in eval_self_test.golden_payloads():
            got[name] = evaluate_payload(payload, rules)

        self.assertAlmostEqual(got["G1"]["weighted"]["total"], 4.20, places=4)
        self.assertEqual(got["G1"]["gates"]["poki"]["status"], "fail")
        self.assertAlmostEqual(got["G2"]["weighted"]["total"], 4.105, places=4)
        self.assertAlmostEqual(got["G3"]["weighted"]["total"], 4.51, places=4)
        self.assertEqual(got["G3"]["gates"]["steam_release"]["status"], "fail")
        self.assertAlmostEqual(got["G4"]["weighted"]["total"], 5.00, places=4)
        self.assertEqual(got["G4"]["gates"]["steam_release"]["status"], "untested")
        self.assertAlmostEqual(got["G5"]["weighted"]["total"], (6 * 5.0 + 89 * 4.0) / 95.0, places=6)
        self.assertIsNone(got["G6"]["weighted"]["complete_total"])
        self.assertAlmostEqual(got["G6"]["weighted"]["measured_avg"], 4.5, places=4)
        self.assertTrue(got["G6"]["weighted"]["incomplete"])


class TestVideoCliEndToEndPipeline(unittest.TestCase):
    """Test record --dry-run -> video-probe -> video-score -> score/gate/report --video."""

    def test_full_cli_pipeline_synthetic_and_real_mp4(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            eval_self_test.write_dataset(tmp_dir)

            # 1. record --dry-run (supports both --format h264|mpeg4|mpeg2 and --max-mb)
            fake_ff = tmp_dir / "fake_ffmpeg.exe"
            fake_ff.write_bytes(b"stub")
            rec_proc = _run_pkg_cli(
                [
                    "record",
                    "--out",
                    str(tmp_dir / "dry.mp4"),
                    "--format",
                    "h264",
                    "--fps",
                    "60",
                    "--duration",
                    "10",
                    "--max-mb",
                    "512",
                    "--genre",
                    "action",
                    "--ffmpeg",
                    str(fake_ff),
                    "--dry-run",
                ]
            )
            self.assertEqual(rec_proc.returncode, 0, rec_proc.stderr)
            rec_json = json.loads(rec_proc.stdout)
            self.assertTrue(rec_json["dry_run"])
            self.assertEqual(rec_json["fps"], 60)
            self.assertEqual(rec_json["format"], "mp4")

            # 2. Offline --synthetic video-probe -> video-score
            probe_dir = tmp_dir / "probe_syn"
            p_proc = _run_pkg_cli(
                [
                    "video-probe",
                    "--synthetic",
                    "hitfeel_combat",
                    "--out-dir",
                    str(probe_dir),
                    "--genre",
                    "action",
                    "--mode",
                    "hitfeel",
                ]
            )
            self.assertEqual(p_proc.returncode, 0, p_proc.stderr)
            probe_json_path = probe_dir / "video-probe.json"
            self.assertTrue(probe_json_path.is_file())
            self.assertTrue((probe_dir / "timeline.csv").is_file())
            self.assertTrue((probe_dir / "events.json").is_file())
            self.assertTrue((probe_dir / "events.md").is_file())

            vscore_path = tmp_dir / "video-score.json"
            s_proc = _run_pkg_cli(
                [
                    "video-score",
                    str(probe_json_path),
                    "--genre",
                    "action",
                    "--out",
                    str(vscore_path),
                ]
            )
            self.assertEqual(s_proc.returncode, 0, s_proc.stderr)
            vscore = json.loads(vscore_path.read_text(encoding="utf-8"))
            self.assertIn("dynamic_scorecard", vscore)
            self.assertIn("hit_feel_scorecard", vscore)
            self.assertIn("evidence_patch", vscore)
            self.assertLessEqual(vscore["evidence_patch"]["dimension_evidence"]["D3"]["suggested_score"], 4.0)

            # 3. score (without --video vs with --video) -> gate -> report --video
            fixtures_dir = tmp_dir / "fixtures"
            sample_dir = fixtures_dir / "sample-action-r1"
            met_path = tmp_dir / "metrics.json"
            m_proc = _run_pkg_cli(["metrics", str(sample_dir / "runs.jsonl"), str(met_path)])
            self.assertEqual(m_proc.returncode, 0, m_proc.stderr)

            prim_plain = tmp_dir / "primary_plain.json"
            sp_proc = _run_pkg_cli(
                [
                    "score",
                    str(met_path),
                    str(prim_plain),
                    "--config",
                    str(fixtures_dir / "config-internal.json"),
                    "--evidence",
                    str(sample_dir / "evidence.json"),
                ]
            )
            self.assertEqual(sp_proc.returncode, 0, sp_proc.stderr)
            plain_doc = json.loads(prim_plain.read_text(encoding="utf-8"))
            self.assertNotIn("video_eval", plain_doc)

            prim_vid = tmp_dir / "primary_vid.json"
            sv_proc = _run_pkg_cli(
                [
                    "score",
                    str(met_path),
                    str(prim_vid),
                    "--config",
                    str(fixtures_dir / "config-internal.json"),
                    "--evidence",
                    str(sample_dir / "evidence.json"),
                    "--video",
                    str(vscore_path),
                ]
            )
            self.assertEqual(sv_proc.returncode, 0, sv_proc.stderr)
            vid_doc = json.loads(prim_vid.read_text(encoding="utf-8"))
            self.assertIn("video_eval", vid_doc)
            self.assertLessEqual(vid_doc["dimensions"]["D3"]["effective_score"], 4.0)

            # Gate with redline video-score (WCAG flash P0) must block
            flash_probe_dir = tmp_dir / "probe_flash"
            fp = _run_pkg_cli(
                ["video-probe", "--synthetic", "flash_overexpose", "--out-dir", str(flash_probe_dir), "--genre", "action"]
            )
            self.assertEqual(fp.returncode, 0, fp.stderr)
            flash_score_path = tmp_dir / "flash-score.json"
            fs = _run_pkg_cli(
                ["video-score", str(flash_probe_dir / "video-probe.json"), str(flash_score_path), "--genre", "action", "--require-pass"]
            )
            self.assertEqual(fs.returncode, 2, "WCAG flash redline with --require-pass must exit 2")

            gate_out = tmp_dir / "gate_vid.json"
            g_proc = _run_pkg_cli(
                [
                    "gate",
                    str(met_path),
                    str(prim_vid),
                    str(gate_out),
                    "--config",
                    str(fixtures_dir / "config-internal.json"),
                    "--evidence",
                    str(sample_dir / "evidence.json"),
                    "--video",
                    str(flash_score_path),
                ]
            )
            self.assertEqual(g_proc.returncode, 0, g_proc.stderr)
            gate_doc = json.loads(gate_out.read_text(encoding="utf-8"))
            self.assertEqual(gate_doc["status"], "fail")
            self.assertTrue(any("VF-WCAG-FLASH" in r for r in gate_doc["blocking_reasons"]))

            # Report with --video renders M1-M6 and E1-E8 section & bridge hints
            rep_path = tmp_dir / "report_vid.md"
            r_proc = _run_pkg_cli(
                [
                    "report",
                    str(met_path),
                    str(prim_vid),
                    str(prim_vid),
                    str(gate_out),
                    str(rep_path),
                    "--video",
                    str(flash_score_path),
                ]
            )
            self.assertEqual(r_proc.returncode, 0, r_proc.stderr)
            rep_md = rep_path.read_text(encoding="utf-8")
            self.assertIn("M1", rep_md)
            self.assertIn("E1", rep_md)
            self.assertIn("VF-WCAG-FLASH", rep_md)
            self.assertIn("game-hit-feel", rep_md)

            # 4. Real synthetic MP4 end-to-end probe -> score when local ffmpeg exists
            try:
                ff_bin = video_io.resolve_ffmpeg()
            except video_io.FfmpegNotFoundError:
                ff_bin = None
            if ff_bin:
                real_mp4 = tmp_dir / "real_hitfeel.mp4"
                video_io.SyntheticVideoFactory(ffmpeg_bin=ff_bin).create_video("hitfeel_combat", real_mp4)
                real_probe_dir = tmp_dir / "real_probe_out"
                rp = _run_pkg_cli(
                    [
                        "video-probe",
                        str(real_mp4),
                        "--out-dir",
                        str(real_probe_dir),
                        "--genre",
                        "action",
                        "--ffmpeg",
                        ff_bin,
                    ]
                )
                self.assertEqual(rp.returncode, 0, rp.stderr)
                sheets = list(real_probe_dir.glob("sheet_*.png"))
                self.assertGreaterEqual(len(sheets), 1)
                rs = _run_pkg_cli(
                    ["video-score", "--probe", str(real_probe_dir / "video-probe.json"), "--genre", "action"]
                )
                self.assertEqual(rs.returncode, 0, rs.stderr)
                rs_doc = json.loads(rs.stdout)
                self.assertGreaterEqual(rs_doc["hit_feel_scorecard"]["composite"], 3.5)


class TestStandaloneBundledCliOutsideRepo(unittest.TestCase):
    """Copy bundled tools/playtest_eval_cli.py into an isolated temp dir and run --self-test & video commands."""

    def test_isolated_bundled_cli_runs_selftest_and_video_score(self) -> None:
        bundled_src = REPO_ROOT / "tools" / "playtest_eval_cli.py"
        self.assertTrue(bundled_src.is_file())
        with tempfile.TemporaryDirectory() as tmp:
            isolated_dir = Path(tmp) / "isolated"
            isolated_dir.mkdir()
            copied_cli = isolated_dir / "playtest_eval_cli.py"
            shutil.copy2(bundled_src, copied_cli)

            # Verify line 2 UTF-8 coding cookie
            head = copied_cli.read_bytes().splitlines()
            self.assertGreaterEqual(len(head), 2)
            self.assertEqual(head[1], b"# -*- coding: utf-8 -*-")

            # Run --self-test completely isolated from repo tree (empty PYTHONPATH)
            env = {k: v for k, v in __import__("os").environ.items() if k != "PYTHONPATH"}
            st_proc = subprocess.run(
                [sys.executable, "-B", str(copied_cli), "--self-test"],
                cwd=str(isolated_dir),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
                check=False,
            )
            self.assertEqual(st_proc.returncode, 0, st_proc.stdout + "\n" + st_proc.stderr)
            self.assertIn("SELF-TEST OK", st_proc.stdout)

            # Run video-probe --synthetic & video-score using embedded rules JSON
            probe_out = isolated_dir / "iso_probe"
            vp = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(copied_cli),
                    "video-probe",
                    "--synthetic",
                    "static_card_board",
                    "--out-dir",
                    str(probe_out),
                    "--genre",
                    "puzzle",
                ],
                cwd=str(isolated_dir),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
                check=False,
            )
            self.assertEqual(vp.returncode, 0, vp.stderr)

            vs = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(copied_cli),
                    "video-score",
                    str(probe_out / "video-probe.json"),
                    "--genre",
                    "puzzle",
                ],
                cwd=str(isolated_dir),
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
                check=False,
            )
            self.assertEqual(vs.returncode, 0, vs.stderr)
            vs_doc = json.loads(vs.stdout)
            self.assertEqual(vs_doc["hit_feel_scorecard"]["status"], "not_applicable")
            self.assertFalse(vs_doc["evidence_patch"]["dimension_evidence"]["D11A"]["A4"]["a4_cap_triggered"])


if __name__ == "__main__":
    unittest.main()
