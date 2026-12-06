#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Contract and integration tests for playtest_eval.video_scorer and video_recorder."""

from __future__ import annotations

import ast
import copy
import io
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from playtest_eval import video_io  # noqa: E402
from playtest_eval import video_probe  # noqa: E402
from playtest_eval import video_recorder  # noqa: E402
from playtest_eval import video_scorer  # noqa: E402


class TestScorerAndRecorderStaticGuards(unittest.TestCase):
    """Verify encoding, headers, Py3.9 syntax, and zero heavy dependencies."""

    def test_files_follow_encoding_and_zero_heavy_deps(self) -> None:
        forbidden = {"numpy", "PIL", "Pillow", "cv2", "scipy", "torch", "imageio", "psutil", "yaml"}
        for rel in ("tools/playtest_eval/video_scorer.py", "tools/playtest_eval/video_recorder.py"):
            path = REPO_ROOT / rel
            raw = path.read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"{rel} has UTF-8 BOM")
            self.assertNotIn(b"\r\n", raw, f"{rel} has CRLF")
            text = raw.decode("utf-8")
            lines = text.splitlines()
            self.assertEqual(lines[0], "#!/usr/bin/env python3")
            self.assertEqual(lines[1], "# -*- coding: utf-8 -*-")
            tree = ast.parse(text, filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        self.assertNotIn(alias.name.split(".")[0], forbidden)
                elif isinstance(node, ast.ImportFrom) and node.module:
                    self.assertNotIn(node.module.split(".")[0], forbidden)
                if hasattr(ast, "Match"):
                    self.assertNotIsInstance(node, ast.Match)


class TestVideoScorerGenreAdaptation(unittest.TestCase):
    """Verify 4-genre M1-M6 adaptation and anti-false-positive static_area_ratio guard."""

    def test_static_card_board_caps_a4_in_action_but_exempts_card_rpg_and_puzzle(self) -> None:
        adapter = video_io.SyntheticVideoFactory.build_memory_adapter("static_card_board", width=160, height=90)
        probe = video_probe.probe_video(adapter, genre="card-rpg", generate_sheets=False)

        # Action genre: static_area_ratio > 0.40 triggers A4 3.0 cap
        res_action = video_scorer.score_video_probe(probe, genre="action", hit_feel="auto")
        a4_action = res_action["evidence_patch"]["dimension_evidence"]["D11A"]["A4"]
        self.assertTrue(a4_action["a4_cap_triggered"])
        self.assertAlmostEqual(a4_action["a4_cap_value"], 3.0)
        self.assertFalse(a4_action["genre_exemption"])
        self.assertLessEqual(res_action["dynamic_scorecard"]["metrics"]["M4"]["score"], 3.0)
        self.assertTrue(res_action["hit_feel_scorecard"]["applicable"])
        self.assertEqual(res_action["hit_feel_scorecard"]["mode"], "full")

        # Card-RPG genre: no false A4 3.0 cap; hit-feel uses turnbased_four_beat
        res_card = video_scorer.score_video_probe(probe, genre="card-rpg", hit_feel="auto")
        a4_card = res_card["evidence_patch"]["dimension_evidence"]["D11A"]["A4"]
        self.assertFalse(a4_card["a4_cap_triggered"])
        self.assertIsNone(a4_card["a4_cap_value"])
        self.assertTrue(a4_card["genre_exemption"])
        self.assertGreaterEqual(res_card["dynamic_scorecard"]["metrics"]["M4"]["score"], 3.5)
        self.assertEqual(res_card["hit_feel_scorecard"]["mode"], "turnbased_four_beat")

        # Puzzle & management genres: no A4 3.0 cap AND hit-feel is not_applicable
        for non_combat in ("puzzle", "management"):
            res_nc = video_scorer.score_video_probe(probe, genre=non_combat, hit_feel="auto")
            a4_nc = res_nc["evidence_patch"]["dimension_evidence"]["D11A"]["A4"]
            self.assertFalse(a4_nc["a4_cap_triggered"])
            self.assertTrue(a4_nc["genre_exemption"])
            hf = res_nc["hit_feel_scorecard"]
            self.assertFalse(hf["applicable"])
            self.assertEqual(hf["status"], "not_applicable")
            self.assertIsNone(hf["composite"])


class TestVideoScorerHitFeelFormulaAndCaps(unittest.TestCase):
    """Verify exact E1-E8 formula, E6 independence, single-sample cap, silent untested, and D3 4.0 cap."""

    def test_hitfeel_combat_end_to_end_and_d3_bot_cap(self) -> None:
        adapter = video_io.SyntheticVideoFactory.build_memory_adapter("hitfeel_combat", width=160, height=90)
        probe = video_probe.probe_video(adapter, genre="action", hit_feel="on", generate_sheets=False)

        # Uncalibrated (AI-only): hit_feel composite <= 4.5, Scheme A D3 back-fill <= 4.0
        res_ai = video_scorer.score_video_probe(
            probe,
            genre="action",
            hit_feel="on",
            manual_overrides={"accessibility_settings": True},
            calibrated=False,
        )
        hf_ai = res_ai["hit_feel_scorecard"]
        self.assertTrue(hf_ai["applicable"])
        self.assertIsNotNone(hf_ai["composite"])
        self.assertGreaterEqual(hf_ai["composite"], 4.0)
        self.assertLessEqual(hf_ai["composite"], 4.5)
        self.assertEqual(hf_ai["items"]["E6"]["status"], "untested")
        self.assertIsNone(hf_ai["items"]["E6"]["score"])

        d3_ai = res_ai["evidence_patch"]["dimension_evidence"]["D3"]
        self.assertTrue(d3_ai["bot_cap_applied"])
        self.assertLessEqual(d3_ai["suggested_score"], 4.0)

        # Calibrated (human-confirmed): unlocks D3 above 4.0
        res_cal = video_scorer.score_video_probe(
            probe,
            genre="action",
            hit_feel="on",
            manual_overrides={"accessibility_settings": True},
            calibrated=True,
        )
        d3_cal = res_cal["evidence_patch"]["dimension_evidence"]["D3"]
        self.assertFalse(d3_cal["bot_cap_applied"])
        self.assertGreater(d3_cal["suggested_score"], 4.0)

        # Verify all expected evidence_patch dimension slots exist
        dim_ev = res_ai["evidence_patch"]["dimension_evidence"]
        for dim in ("D11A", "D3", "D4", "D12", "D11B"):
            self.assertIn(dim, dim_ev)

    def test_exact_e1_to_e8_formula_and_e6_independence(self) -> None:
        adapter = video_io.SyntheticVideoFactory.build_memory_adapter("hitfeel_combat", width=160, height=90)
        probe = video_probe.probe_video(adapter, genre="action", hit_feel="on", generate_sheets=False)

        # avg(4.0, 4.5, 4.0, 4.0, 4.5) = 4.2
        # 0.5*4.2 + 0.3*4.5 + 0.2*4.0 = 2.1 + 1.35 + 0.8 = 4.25 -> round_to_half = 4.5
        overrides_base = {
            "E1": 4.0,
            "E2": 4.5,
            "E3": 4.0,
            "E4": 4.0,
            "E5": 4.5,
            "E7": 4.5,
            "E8": 4.0,
            "accessibility_settings": True,
        }
        res_a = video_scorer.score_video_probe(
            probe, genre="action", hit_feel="on", manual_overrides={**overrides_base, "E6": 1.0}
        )
        res_b = video_scorer.score_video_probe(
            probe, genre="action", hit_feel="on", manual_overrides={**overrides_base, "E6": 5.0}
        )
        self.assertAlmostEqual(res_a["hit_feel_scorecard"]["composite"], 4.5)
        self.assertAlmostEqual(res_b["hit_feel_scorecard"]["composite"], 4.5)
        self.assertAlmostEqual(res_a["hit_feel_scorecard"]["items"]["E6"]["score"], 1.0)
        self.assertAlmostEqual(res_b["hit_feel_scorecard"]["items"]["E6"]["score"], 5.0)

    def test_single_sample_capped_at_3_5(self) -> None:
        adapter = video_io.SyntheticVideoFactory.build_memory_adapter("hitfeel_combat", width=160, height=90)
        probe = video_probe.probe_video(adapter, genre="action", hit_feel="on", generate_sheets=False)
        one_hit_probe = copy.deepcopy(probe)
        one_hit_probe["track_b"]["hit_events"] = one_hit_probe["track_b"]["hit_events"][:1]
        one_hit_probe["track_b"]["tier_spread"]["hit_count"] = 1

        res = video_scorer.score_video_probe(
            one_hit_probe,
            genre="action",
            hit_feel="on",
            manual_overrides={"accessibility_settings": True},
        )
        hf = res["hit_feel_scorecard"]
        self.assertTrue(hf["sample_insufficient"])
        self.assertLessEqual(hf["composite"], 3.5)
        self.assertLessEqual(hf["items"]["E7"]["score"], 3.5)

    def test_silent_video_marks_m6_and_e5_untested_and_renormalizes_weights(self) -> None:
        raw_frames, fps, _ = video_io.SyntheticVideoFactory.generate_preset_data("hitfeel_combat", width=160, height=90)
        silent_ad = video_io.SyntheticFrameStreamAdapter(raw_frames, width=160, height=90, fps=fps, audio=None)
        probe = video_probe.probe_video(silent_ad, genre="action", hit_feel="on", generate_sheets=False)

        res = video_scorer.score_video_probe(probe, genre="action", hit_feel="on")
        dyn = res["dynamic_scorecard"]
        self.assertEqual(dyn["metrics"]["M6"]["status"], "untested")
        self.assertIsNone(dyn["metrics"]["M6"]["score"])
        self.assertIn("M6", dyn["untested_metrics"])
        self.assertEqual(dyn["effective_weight_sum"], 90)
        self.assertIsNotNone(dyn["weighted_score"])

        hf = res["hit_feel_scorecard"]
        self.assertEqual(hf["items"]["E5"]["status"], "untested")
        self.assertIsNone(hf["items"]["E5"]["score"])


class TestVideoScorerRedlinesAndDrafts(unittest.TestCase):
    """Verify automatic P0/P1/B finding drafts on safety and hit-feel redline violations."""

    def test_wcag_flash_overexpose_generates_p0_draft(self) -> None:
        adapter = video_io.SyntheticVideoFactory.build_memory_adapter("flash_overexpose", width=160, height=90)
        probe = video_probe.probe_video(adapter, genre="action", hit_feel="on", generate_sheets=False)
        res = video_scorer.score_video_probe(probe, genre="action", hit_feel="on")

        self.assertLessEqual(res["dynamic_scorecard"]["metrics"]["M3"]["score"], 2.0)
        self.assertLessEqual(res["hit_feel_scorecard"]["items"]["E8"]["score"], 1.5)
        drafts = res["findings_drafts"]
        p0_flash = [d for d in drafts if d["code"] == "VF-WCAG-FLASH"]
        self.assertEqual(len(p0_flash), 1)
        self.assertEqual(p0_flash[0]["severity"], "P0")
        self.assertTrue(len(res["blocking_redlines"]) >= 1)

    def test_hitstop_over_120ms_and_input_drop_generate_redline_drafts(self) -> None:
        adapter = video_io.SyntheticVideoFactory.build_memory_adapter("hitfeel_combat", width=160, height=90)
        probe = video_probe.probe_video(adapter, genre="action", hit_feel="on", generate_sheets=False)
        bad_probe = copy.deepcopy(probe)
        bad_probe["track_b"]["max_hitstop_ms"] = 166.7
        bad_probe["track_b"]["hitstop_rolling_max_ms_per_s"] = 350.0

        res = video_scorer.score_video_probe(
            bad_probe,
            genre="action",
            hit_feel="on",
            manual_overrides={"input_drops": 2},
        )
        self.assertLessEqual(res["hit_feel_scorecard"]["items"]["E2"]["score"], 2.5)
        codes = {d["code"]: d["severity"] for d in res["findings_drafts"]}
        self.assertEqual(codes.get("VF-HITSTOP-EXCEED"), "P1")
        self.assertEqual(codes.get("VF-INPUT-DROP"), "P0")
        self.assertTrue(any("game-hit-feel" in hint for hint in res["bridge_hints"]))

    def test_freeze_stutter_generates_d12_technical_draft(self) -> None:
        adapter = video_io.SyntheticVideoFactory.build_memory_adapter("freeze_stutter", width=160, height=90)
        probe = video_probe.probe_video(adapter, genre="action", generate_sheets=False)
        res = video_scorer.score_video_probe(probe, genre="action")

        self.assertLessEqual(res["dynamic_scorecard"]["metrics"]["M1"]["score"], 1.5)
        codes = {d["code"]: d["severity"] for d in res["findings_drafts"]}
        self.assertIn("VF-FREEZE-BLACK", codes)
        self.assertTrue(res["evidence_patch"]["dimension_evidence"]["D12"]["blocking_defect"])


class TestVideoRecorderCrossPlatformDryRunAndGuards(unittest.TestCase):
    """Verify Windows/macOS/Linux ffmpeg command construction and zero-byte/max-size guards."""

    def test_dry_run_commands_across_three_platforms_and_formats(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_ff = Path(tmp) / "ffmpeg.exe"
            fake_ff.write_bytes(b"stub")

            # Windows desktop MP4 @ 60fps (action default)
            win_plan = video_recorder.record_screen(
                out_path=Path(tmp) / "cap.mp4",
                duration=15,
                genre="action",
                fmt="mp4",
                source="desktop",
                platform_name="win32",
                ffmpeg_bin=str(fake_ff),
                dry_run=True,
            )
            self.assertTrue(win_plan["dry_run"])
            self.assertEqual(win_plan["fps"], 60)
            self.assertIn("gdigrab", win_plan["command"])
            self.assertIn("desktop", win_plan["command"])
            self.assertIn("libx264", win_plan["command"])
            self.assertIn("yuv420p", win_plan["command"])

            # Windows named window capture in MPEG-2 (.mpg)
            win_win = video_recorder.record_screen(
                out_path=Path(tmp) / "win_cap.mpg",
                duration=10,
                fps=30,
                fmt="mpeg2",
                source="window",
                window_title="MyGameWindow",
                platform_name="win32",
                ffmpeg_bin=str(fake_ff),
                dry_run=True,
            )
            self.assertIn("title=MyGameWindow", win_win["command"])
            self.assertIn("mpeg2video", win_win["command"])

            # macOS avfoundation (general default 30fps, mpeg4)
            mac_plan = video_recorder.record_screen(
                out_path=Path(tmp) / "mac_cap.mp4",
                duration=12,
                genre="puzzle",
                fmt="mpeg4",
                audio="auto",
                platform_name="darwin",
                ffmpeg_bin=str(fake_ff),
                dry_run=True,
            )
            self.assertEqual(mac_plan["fps"], 30)
            self.assertIn("avfoundation", mac_plan["command"])
            self.assertIn("1:0", mac_plan["command"])
            self.assertIn("mpeg4", mac_plan["command"])

            # Linux x11grab + pulse audio
            lin_plan = video_recorder.record_screen(
                out_path=Path(tmp) / "lin_cap.mp4",
                duration=8,
                fps=60,
                audio="auto",
                platform_name="linux",
                ffmpeg_bin=str(fake_ff),
                dry_run=True,
            )
            self.assertIn("x11grab", lin_plan["command"])
            self.assertIn(":0.0", lin_plan["command"])
            self.assertIn("pulse", lin_plan["command"])

    def test_empty_and_oversized_file_guards_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            empty_file = Path(tmp) / "empty.mp4"
            empty_file.write_bytes(b"")
            with self.assertRaises(video_recorder.RecordingGuardError) as ctx_empty:
                video_recorder.validate_recorded_file(empty_file, max_size_mb=1)
            self.assertEqual(ctx_empty.exception.reason, "empty_recording")
            self.assertEqual(ctx_empty.exception.exit_code, 2)

            big_file = Path(tmp) / "oversized.mp4"
            big_file.write_bytes(b"x" * (2 * 1024 * 1024))
            with self.assertRaises(video_recorder.RecordingGuardError) as ctx_big:
                video_recorder.validate_recorded_file(big_file, max_size_mb=1)
            self.assertEqual(ctx_big.exception.reason, "size_limit_exceeded")

    def test_runtime_size_guard_sends_graceful_q_and_cleans_up_process(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_ff = Path(tmp) / "ffmpeg"
            fake_ff.write_bytes(b"stub")
            out_file = Path(tmp) / "runaway.mp4"
            # Pre-seed file > 1MB to trigger immediate runtime size circuit breaker
            out_file.write_bytes(b"0" * (2 * 1024 * 1024))

            class _RecordingStream:
                def __init__(self) -> None:
                    self.written = bytearray()
                    self.closed = False

                def write(self, data: bytes) -> int:
                    self.written.extend(data)
                    return len(data)

                def flush(self) -> None:
                    pass

                def close(self) -> None:
                    self.closed = True

            class _MockProc:
                def __init__(self) -> None:
                    self.stdin = _RecordingStream()
                    self.stdout = io.BytesIO()
                    self.stderr = io.BytesIO(b"")
                    self._polled = False
                    self.returncode = 0
                    self.terminated = False

                def poll(self):
                    return 0 if self._polled else None

                def wait(self, timeout=None):
                    self._polled = True
                    return 0

                def terminate(self):
                    self.terminated = True
                    self._polled = True

                def kill(self):
                    self.terminated = True
                    self._polled = True

            mock_proc = _MockProc()
            with mock.patch("playtest_eval.video_recorder.subprocess.Popen", return_value=mock_proc):
                with mock.patch("playtest_eval.video_recorder.check_available_memory_mb", return_value=8192.0):
                    with self.assertRaises(video_recorder.RecordingGuardError) as ctx:
                        video_recorder.record_screen(
                            out_path=out_file,
                            duration=5,
                            fps=30,
                            max_size_mb=1,
                            platform_name="linux",
                            ffmpeg_bin=str(fake_ff),
                            dry_run=False,
                        )
            self.assertEqual(ctx.exception.reason, "size_limit_exceeded")
            self.assertIn(b"q\n", bytes(mock_proc.stdin.written))
            self.assertTrue(mock_proc.stdin.closed)


if __name__ == "__main__":
    unittest.main()
