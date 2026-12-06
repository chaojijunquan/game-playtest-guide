#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Contract, algorithm, and real-MP4 integration tests for playtest_eval.video_probe."""

from __future__ import annotations

import ast
import csv
import json
from pathlib import Path
import sys
import tempfile
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from playtest_eval import video_io  # noqa: E402
from playtest_eval import video_probe  # noqa: E402


class _SinglePassGuardAdapter(video_io.MediaRuntimeAdapter):
    """Wraps an adapter and fails if iter_rgb_frames is called more than once."""

    def __init__(self, inner: video_io.MediaRuntimeAdapter) -> None:
        self._inner = inner
        self.iter_calls = 0

    def probe_metadata(self) -> video_io.VideoMetadata:
        return self._inner.probe_metadata()

    def iter_rgb_frames(
        self,
        width: int = 160,
        height: int = 90,
        fps=None,
        max_frames=None,
    ):
        self.iter_calls += 1
        if self.iter_calls > 1:
            raise AssertionError("video_probe must be strictly single-pass over frames")
        return self._inner.iter_rgb_frames(width=width, height=height, fps=fps, max_frames=max_frames)

    def extract_audio_pcm(self, sample_rate: int = 16000):
        return self._inner.extract_audio_pcm(sample_rate=sample_rate)

    def render_contact_sheet(self, *args, **kwargs):
        return self._inner.render_contact_sheet(*args, **kwargs)


class TestVideoProbeStaticGuards(unittest.TestCase):
    """Verify zero heavy deps and header/encoding conventions."""

    def test_zero_heavy_dependencies_and_utf8_header(self) -> None:
        probe_path = REPO_ROOT / "tools" / "playtest_eval" / "video_probe.py"
        raw = probe_path.read_bytes()
        self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), "UTF-8 BOM is forbidden")
        self.assertNotIn(b"\r\n", raw, "CRLF is forbidden; must use LF")
        text = raw.decode("utf-8")
        lines = text.splitlines()
        self.assertEqual(lines[0], "#!/usr/bin/env python3")
        self.assertEqual(lines[1], "# -*- coding: utf-8 -*-")

        tree = ast.parse(text, filename=str(probe_path))
        forbidden = {"numpy", "PIL", "Pillow", "cv2", "scipy", "torch", "imageio"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    self.assertNotIn(top, forbidden, f"Forbidden import: {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                self.assertNotIn(top, forbidden, f"Forbidden from-import: {node.module}")
            if hasattr(ast, "Match"):
                self.assertNotIsInstance(node, ast.Match, "Python 3.10 match/case is forbidden")


class TestVideoProbeSixSyntheticPresets(unittest.TestCase):
    """Deterministic zero-ffmpeg algorithm verification across all 6 synthetic clips."""

    def test_smooth_action_metrics(self) -> None:
        inner = video_io.SyntheticVideoFactory.build_memory_adapter("smooth_action", width=160, height=90)
        guarded = _SinglePassGuardAdapter(inner)
        result = video_probe.probe_video(guarded, genre="action", hit_feel="auto", generate_sheets=False)

        self.assertEqual(guarded.iter_calls, 1)
        ta = result["track_a"]
        self.assertLess(ta["max_freeze_sec"], 0.10)
        self.assertEqual(ta["black_frame_count"], 0)
        self.assertEqual(len(ta["stutter_events"]), 0)
        self.assertGreaterEqual(ta["effective_fps"], 40.0)
        self.assertGreaterEqual(ta["motion_smoothness"], 0.70)
        self.assertLess(ta["static_area_ratio"], 0.35)
        self.assertLessEqual(ta["flashes_per_sec_max"], 1)
        self.assertLess(ta["overexposed_area_p95"], 0.10)
        self.assertGreaterEqual(ta["vfx_burst_count"], 1)
        self.assertTrue(ta["audio"]["has_audio"])
        self.assertGreater(ta["audio"]["active_audio_ratio"], 0.25)
        self.assertEqual(ta["audio"]["clipping_count"], 0)

    def test_freeze_stutter_detects_500ms_freeze_and_black_frames(self) -> None:
        adapter = video_io.SyntheticVideoFactory.build_memory_adapter("freeze_stutter", width=160, height=90)
        result = video_probe.probe_video(adapter, genre="action", generate_sheets=False)

        ta = result["track_a"]
        self.assertGreaterEqual(ta["max_freeze_sec"], 0.42)
        self.assertLessEqual(ta["max_freeze_sec"], 0.58)
        self.assertGreaterEqual(len(ta["stutter_events"]), 1)
        self.assertEqual(ta["black_frame_count"], 3)
        self.assertGreater(ta["black_frame_ratio"], 0.02)

    def test_puppet_2fps_detects_low_effective_step_rate(self) -> None:
        adapter = video_io.SyntheticVideoFactory.build_memory_adapter("puppet_2fps", width=160, height=90)
        result = video_probe.probe_video(adapter, genre="action", generate_sheets=False)

        ta = result["track_a"]
        self.assertLessEqual(ta["effective_fps"], 6.0)
        self.assertGreaterEqual(ta["stepped_anim_ratio"], 0.80)
        self.assertLessEqual(ta["motion_smoothness"], 0.35)

    def test_static_card_board_detects_high_static_area_ratio(self) -> None:
        adapter = video_io.SyntheticVideoFactory.build_memory_adapter("static_card_board", width=160, height=90)
        result = video_probe.probe_video(adapter, genre="card-rpg", generate_sheets=False)

        ta = result["track_a"]
        self.assertGreaterEqual(ta["static_area_ratio"], 0.70)
        self.assertLess(ta["static_area_ratio"], 1.0)
        self.assertEqual(len(ta["stutter_events"]), 0)
        self.assertLess(ta["max_freeze_sec"], 0.15)
        self.assertGreaterEqual(ta["effective_fps"], 10.0)
        grid = ta["grid_16x9"]
        self.assertEqual(len(grid), 9)
        self.assertTrue(all(len(row) == 16 for row in grid))

        # Exact calibrated 70% static / 30% active (43/144 active cells -> 101/144 = 0.7014 static)
        w, h = 160, 90
        base = bytearray(bytes((30, 50, 40)) * (w * h))
        frames = []
        for f in range(30):
            buf = bytearray(base)
            # Activate 43 cells: rows 3..6 (4 rows) x cols 3..12 (10 cols) = 40 cells + 3 cells on row 7
            tone = (200, 180, 90) if (f % 2 == 0) else (60, 90, 210)
            row_bytes_10 = bytes(tone) * 100
            for y in range(30, 70):
                off = y * w * 3 + 30 * 3
                buf[off : off + 300] = row_bytes_10
            row_bytes_3 = bytes(tone) * 30
            for y in range(70, 80):
                off = y * w * 3 + 30 * 3
                buf[off : off + 90] = row_bytes_3
            frames.append(bytes(buf))
        exact_adapter = video_io.SyntheticFrameStreamAdapter(frames, width=w, height=h, fps=30.0)
        exact_res = video_probe.probe_video(exact_adapter, genre="card-rpg", generate_sheets=False)
        self.assertAlmostEqual(exact_res["track_a"]["static_area_ratio"], 101.0 / 144.0, places=3)

    def test_flash_overexpose_detects_wcag_flashes_and_overexposure(self) -> None:
        adapter = video_io.SyntheticVideoFactory.build_memory_adapter("flash_overexpose", width=160, height=90)
        result = video_probe.probe_video(adapter, genre="action", generate_sheets=False)

        ta = result["track_a"]
        self.assertGreaterEqual(ta["flashes_per_sec_max"], 5)
        self.assertGreaterEqual(ta["overexposed_area_p95"], 0.50)

    def test_hitfeel_combat_detects_three_tiers_shake_hitstop_and_av_sync(self) -> None:
        adapter = video_io.SyntheticVideoFactory.build_memory_adapter("hitfeel_combat", width=160, height=90)
        result = video_probe.probe_video(adapter, genre="action", hit_feel="on", generate_sheets=False)

        ta = result["track_a"]
        tb = result["track_b"]
        self.assertTrue(tb["enabled"])
        self.assertGreaterEqual(ta["hud_edge_stability"], 0.85)

        hits = tb["hit_events"]
        self.assertGreaterEqual(len(hits), 3, f"Expected >= 3 hit events, got {hits}")

        # Verify flashes, hitstops, 1D projection camera shake, and tier progression
        flashes = [h["flash_peak_bright"] for h in hits[:3]]
        hitstops = [h["hitstop_frames"] for h in hits[:3]]
        shakes = [h["shake_peak_mag"] for h in hits[:3]]
        audios = [h["audio_peak_rms"] for h in hits[:3]]

        self.assertGreater(flashes[2], flashes[0], f"Heavy flash should exceed light flash: {flashes}")
        self.assertGreaterEqual(hitstops[0], 1)
        self.assertGreater(hitstops[2], hitstops[0], f"Heavy hitstop should exceed light hitstop: {hitstops}")
        self.assertLessEqual(tb["max_hitstop_ms"], 120.0)
        self.assertGreaterEqual(shakes[1], 1, f"Medium hit must produce measurable 1D shake: {shakes}")
        self.assertGreater(shakes[2], shakes[0], f"Heavy shake must exceed light shake: {shakes}")
        self.assertGreater(audios[2], audios[0], f"Heavy audio peak must exceed light audio: {audios}")

        # Verify AV sync offset within +/- 1 frame
        for h in hits[:3]:
            self.assertIsNotNone(h["av_sync_offset_frames"])
            self.assertLessEqual(abs(h["av_sync_offset_frames"]), 1)
        self.assertLessEqual(tb["av_sync_abs_max_frames"], 1)

    def test_silent_stream_reports_none_for_audio_metrics(self) -> None:
        raw_frames, fps, _ = video_io.SyntheticVideoFactory.generate_preset_data("smooth_action", width=160, height=90)
        silent_adapter = video_io.SyntheticFrameStreamAdapter(
            frames=raw_frames,
            width=160,
            height=90,
            fps=fps,
            audio=None,
            name="synthetic://silent_action",
        )
        result = video_probe.probe_video(silent_adapter, genre="action", generate_sheets=False)
        audio_m = result["track_a"]["audio"]
        self.assertFalse(audio_m["has_audio"])
        self.assertIsNone(audio_m["active_audio_ratio"])
        self.assertIsNone(audio_m["clipping_count"])
        self.assertIsNone(audio_m["rms_dbfs_mean"])
        self.assertIsNone(result["track_b"]["av_sync_abs_max_frames"])


class TestVideoProbeRealMp4AndArtifacts(unittest.TestCase):
    """End-to-end probe on real H.264 MP4 files and full artifact export verification."""

    @classmethod
    def setUpClass(cls) -> None:
        try:
            cls.ffmpeg_bin = video_io.resolve_ffmpeg()
        except video_io.FfmpegNotFoundError:
            cls.ffmpeg_bin = None

    def setUp(self) -> None:
        if not self.ffmpeg_bin:
            self.skipTest("No local ffmpeg runtime discovered for real-MP4 probe test")

    def test_real_mp4_hitfeel_and_freeze_export_all_artifacts(self) -> None:
        factory = video_io.SyntheticVideoFactory(ffmpeg_bin=self.ffmpeg_bin)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)

            # 1. Real MP4 hitfeel_combat with full artifact export
            hit_mp4 = tmp_dir / "hitfeel_combat.mp4"
            factory.create_video("hitfeel_combat", hit_mp4, fmt="mp4")
            out_dir = tmp_dir / "hit_probe_out"
            hit_res = video_probe.probe_video(
                hit_mp4,
                out_dir=out_dir,
                genre="action",
                hit_feel="on",
                ffmpeg_bin=self.ffmpeg_bin,
                generate_sheets=True,
                max_sheets=3,
            )

            self.assertGreaterEqual(len(hit_res["track_b"]["hit_events"]), 3)
            self.assertIsNotNone(hit_res["track_b"]["av_sync_abs_max_frames"])
            self.assertLessEqual(hit_res["track_b"]["av_sync_abs_max_frames"], 1)

            probe_json = out_dir / "video-probe.json"
            timeline_csv = out_dir / "timeline.csv"
            events_json = out_dir / "events.json"
            events_md = out_dir / "events.md"
            for artifact in (probe_json, timeline_csv, events_json, events_md):
                self.assertTrue(artifact.is_file(), f"Missing artifact: {artifact}")
                self.assertGreater(artifact.stat().st_size, 10)

            # Validate timeline.csv schema & row count
            with timeline_csv.open("r", encoding="utf-8", newline="") as fh:
                rows = list(csv.DictReader(fh))
            self.assertGreaterEqual(len(rows), 150)
            for col in ("frame", "t", "raw_diff", "aligned_diff", "bright_ratio", "dx", "dy", "audio_rms"):
                self.assertIn(col, rows[0])

            # Validate events.json and events.md
            ev_data = json.loads(events_json.read_text(encoding="utf-8"))
            self.assertGreaterEqual(len(ev_data["events"]), 3)
            md_text = events_md.read_text(encoding="utf-8")
            self.assertIn("video-probe", md_text.lower())

            # Validate at least 1 real contact sheet PNG + sidecar JSON
            self.assertGreaterEqual(len(hit_res["sheets"]), 1)
            first_sheet = Path(hit_res["sheets"][0]["sheet_png"])
            self.assertTrue(first_sheet.is_file())
            w, h = video_io.read_png_dimensions(first_sheet)
            self.assertGreater(w, 0)
            self.assertGreater(h, 0)
            self.assertTrue(Path(hit_res["sheets"][0]["sidecar_json"]).is_file())

            # 2. Real MP4 freeze_stutter verifies lossy H.264 resilience
            freeze_mp4 = tmp_dir / "freeze_stutter.mp4"
            factory.create_video("freeze_stutter", freeze_mp4, fmt="mp4")
            freeze_res = video_probe.probe_video(
                freeze_mp4,
                genre="action",
                ffmpeg_bin=self.ffmpeg_bin,
                generate_sheets=False,
            )
            self.assertGreaterEqual(freeze_res["track_a"]["max_freeze_sec"], 0.40)
            self.assertGreaterEqual(freeze_res["track_a"]["black_frame_count"], 2)


if __name__ == "__main__":
    unittest.main()
