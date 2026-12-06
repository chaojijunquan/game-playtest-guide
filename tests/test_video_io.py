#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Contract and integration tests for v1.1 rules extension and playtest_eval.video_io."""

from __future__ import annotations

from array import array
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from playtest_eval import video_io  # noqa: E402


EXPECTED_PLATFORMS = (
    "internal",
    "poki",
    "ios",
    "wechat",
    "wechat_ua",
    "steam_demo",
    "steam_release",
)

EXPECTED_PRESETS = (
    "smooth_action",
    "freeze_stutter",
    "puppet_2fps",
    "static_card_board",
    "flash_overexpose",
    "hitfeel_combat",
)


class TestV11RulesAndConfig(unittest.TestCase):
    """Verify backward-compatible v1.1 rules extension and JSON-compatible YAML config."""

    def test_rules_json_preserves_v12_and_adds_v11_dynamic_sections(self) -> None:
        rules_path = REPO_ROOT / "data" / "playtest-rules.v1.2.json"
        rules = json.loads(rules_path.read_text(encoding="utf-8"))

        # Existing v1.2 contract must remain intact
        self.assertEqual(rules["rules_version"], "1.2")
        self.assertEqual(sum(rules["scheme_a_weights"].values()), 100)
        self.assertEqual(len(rules["scheme_a_weights"]), 13)
        self.assertEqual(sum(rules["d11a_sub_weights"].values()), 100)
        for plat in EXPECTED_PLATFORMS:
            self.assertIn(plat, rules["platforms"])

        # New v1.1 top-level keys
        self.assertEqual(rules.get("dynamic_eval_version"), "1.1")
        vde = rules.get("video_dynamic_eval")
        hfe = rules.get("hit_feel_eval")
        self.assertIsInstance(vde, dict)
        self.assertIsInstance(hfe, dict)

        # M1-M6 weights sum to 100
        m_weights = vde["metric_weights"]
        self.assertEqual(set(m_weights.keys()), {"M1", "M2", "M3", "M4", "M5", "M6"})
        self.assertEqual(sum(m_weights.values()), 100)
        self.assertEqual(m_weights["M1"], 25)
        self.assertEqual(m_weights["M4"], 15)

        # Genre adaptive thresholds protect non-action games from false positives
        genres = vde["genre_profiles"]
        self.assertAlmostEqual(genres["action"]["static_area_ratio_max"], 0.40)
        self.assertAlmostEqual(genres["card-rpg"]["static_area_ratio_max"], 0.65)
        self.assertAlmostEqual(genres["management"]["static_area_ratio_max"], 0.70)
        self.assertAlmostEqual(genres["puzzle"]["static_area_ratio_max"], 0.75)

        # Safety redlines
        redlines = vde["safety_redlines"]
        self.assertEqual(redlines["flashes_per_sec_max"], 3)
        self.assertAlmostEqual(redlines["overexposed_area_p95_max"], 0.35)

        # Hit-feel E1-E8 spec
        self.assertEqual(hfe["independent_items"], ["E6"])
        self.assertAlmostEqual(hfe["composite_weights"]["core_e1_to_e5_avg"], 0.5)
        self.assertAlmostEqual(hfe["composite_weights"]["E7"], 0.3)
        self.assertAlmostEqual(hfe["composite_weights"]["E8"], 0.2)
        self.assertAlmostEqual(hfe["caps"]["single_sample_max"], 3.5)
        self.assertAlmostEqual(hfe["caps"]["ai_scorecard_max"], 4.5)
        self.assertAlmostEqual(hfe["caps"]["scheme_a_d3_bot_max"], 4.0)
        self.assertEqual(hfe["genre_modes"]["action"], "full")
        self.assertEqual(hfe["genre_modes"]["card-rpg"], "turnbased_four_beat")
        self.assertEqual(hfe["genre_modes"]["management"], "not_applicable")
        self.assertEqual(hfe["genre_modes"]["puzzle"], "not_applicable")
        self.assertEqual(hfe["redlines"]["hitstop_max_ms"], 120)
        self.assertEqual(hfe["redlines"]["hitstop_rolling_ms_per_s"], 300)
        self.assertEqual(hfe["redlines"]["flashes_per_sec_max"], 3)
        self.assertEqual(hfe["redlines"]["av_sync_max_frames"], 1)

    def test_video_eval_yaml_is_valid_json_and_matches_rules_source(self) -> None:
        cfg_path = REPO_ROOT / "configs" / "video-eval.yaml"
        self.assertTrue(cfg_path.is_file(), "configs/video-eval.yaml must exist")
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        rules = json.loads((REPO_ROOT / "data" / "playtest-rules.v1.2.json").read_text(encoding="utf-8"))

        self.assertEqual(cfg["dynamic_eval_version"], rules["dynamic_eval_version"])
        self.assertEqual(cfg["video_dynamic_eval"], rules["video_dynamic_eval"])
        self.assertEqual(cfg["hit_feel_eval"], rules["hit_feel_eval"])


class TestResolveFfmpegDiscoveryChain(unittest.TestCase):
    """Test 4-level offline ffmpeg discovery and structured failure."""

    def test_level1_explicit_and_env(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_bin = Path(tmp) / "fake_ffmpeg.exe"
            fake_bin.write_bytes(b"stub")

            found = video_io.resolve_ffmpeg(explicit=str(fake_bin), env={}, allow_imageio=False)
            self.assertEqual(Path(found).resolve(), fake_bin.resolve())

            found_env = video_io.resolve_ffmpeg(
                explicit=None,
                env={"PLAYTEST_FFMPEG": str(fake_bin)},
                search_paths=[],
                allow_imageio=False,
            )
            self.assertEqual(Path(found_env).resolve(), fake_bin.resolve())

            with self.assertRaises(video_io.FfmpegNotFoundError) as ctx:
                video_io.resolve_ffmpeg(explicit=str(Path(tmp) / "missing_ffmpeg"), env={}, allow_imageio=False)
            self.assertEqual(ctx.exception.exit_code, video_io.EXIT_MISSING_FFMPEG)

    def test_level2_system_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_bin = Path(tmp) / "ffmpeg"
            fake_bin.write_bytes(b"stub")
            with mock.patch("playtest_eval.video_io.shutil.which", return_value=str(fake_bin)):
                found = video_io.resolve_ffmpeg(env={}, search_paths=[], allow_imageio=False)
            self.assertEqual(Path(found).resolve(), fake_bin.resolve())

    def test_level3_optional_imageio_ffmpeg(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_bin = Path(tmp) / "imageio_ffmpeg.exe"
            fake_bin.write_bytes(b"stub")
            fake_mod = types.SimpleNamespace(get_ffmpeg_exe=lambda: str(fake_bin))
            with mock.patch("playtest_eval.video_io.shutil.which", return_value=None):
                with mock.patch.dict(sys.modules, {"imageio_ffmpeg": fake_mod}):
                    found = video_io.resolve_ffmpeg(env={}, search_paths=[], allow_imageio=True)
            self.assertEqual(Path(found).resolve(), fake_bin.resolve())

    def test_level4_playwright_cache_prefers_highest_revision(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "ms-playwright"
            older = root / "ffmpeg-1009" / "ffmpeg-win64.exe"
            newer = root / "ffmpeg-1012" / "ffmpeg-win64.exe"
            older.parent.mkdir(parents=True)
            newer.parent.mkdir(parents=True)
            older.write_bytes(b"old")
            newer.write_bytes(b"new")

            with mock.patch("playtest_eval.video_io.shutil.which", return_value=None):
                found = video_io.resolve_ffmpeg(env={}, search_paths=[root], allow_imageio=False)
            self.assertEqual(Path(found).resolve(), newer.resolve())

    def test_all_four_levels_missing_raises_exit3_error(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            empty_dir = Path(tmp) / "empty_pw"
            empty_dir.mkdir()
            with mock.patch("playtest_eval.video_io.shutil.which", return_value=None):
                with self.assertRaises(video_io.FfmpegNotFoundError) as ctx:
                    video_io.resolve_ffmpeg(env={}, search_paths=[empty_dir], allow_imageio=False)
            self.assertEqual(ctx.exception.exit_code, 3)
            self.assertIn("PLAYTEST_FFMPEG", str(ctx.exception))


class TestFfmpegStderrParser(unittest.TestCase):
    """Test zero-ffprobe stderr metadata parser."""

    def test_parse_h264_mp4_with_aac(self) -> None:
        sample = (
            "Input #0, mov,mp4,m4a,3gp,3g2,mj2, from 'demo.mp4':\n"
            "  Duration: 00:00:03.00, start: 0.000000, bitrate: 320 kb/s\n"
            "  Stream #0:0[0x1](und): Video: h264 (High) (avc1 / 0x31637661), "
            "yuv420p(tv, progressive), 320x180 [SAR 1:1 DAR 16:9], 240 kb/s, 60 fps, 60 tbr, 15360 tbn\n"
            "  Stream #0:1[0x2](und): Audio: aac (LC) (mp4a / 0x6134706D), 48000 Hz, mono, fltp, 64 kb/s\n"
        )
        meta = video_io.parse_ffmpeg_probe_stderr(sample, path="demo.mp4")
        self.assertEqual(meta.width, 320)
        self.assertEqual(meta.height, 180)
        self.assertAlmostEqual(meta.fps, 60.0)
        self.assertAlmostEqual(meta.duration_s, 3.0)
        self.assertEqual(meta.codec, "h264")
        self.assertTrue(meta.has_audio)
        self.assertEqual(meta.audio_sample_rate, 48000)
        self.assertEqual(meta.audio_codec, "aac")

    def test_parse_mpeg2_silent_with_tbr_fallback(self) -> None:
        sample = (
            "Input #0, mpeg, from 'clip.mpg':\n"
            "  Duration: 00:00:02.50, start: 0.500000, bitrate: 2100 kb/s\n"
            "  Stream #0:0[0x1e0]: Video: mpeg2video (Main), yuv420p(tv), 640x360, 29.97 tbr, 90k tbn\n"
        )
        meta = video_io.parse_ffmpeg_probe_stderr(sample, path="clip.mpg")
        self.assertEqual(meta.width, 640)
        self.assertEqual(meta.height, 360)
        self.assertAlmostEqual(meta.fps, 29.97, places=2)
        self.assertAlmostEqual(meta.duration_s, 2.5)
        self.assertEqual(meta.codec, "mpeg2video")
        self.assertFalse(meta.has_audio)
        self.assertIsNone(meta.audio_sample_rate)

    def test_parse_invalid_stderr_raises(self) -> None:
        with self.assertRaises(video_io.InvalidMediaError) as ctx:
            video_io.parse_ffmpeg_probe_stderr("not_a_video.txt: Invalid data found when processing input\n")
        self.assertEqual(ctx.exception.exit_code, video_io.EXIT_INVALID_INPUT)


class TestSyntheticFrameStreamAdapter(unittest.TestCase):
    """Pure in-memory frame/PCM adapter works with zero ffmpeg dependency."""

    def test_all_six_presets_stream_in_memory(self) -> None:
        self.assertEqual(tuple(video_io.SyntheticVideoFactory.PRESETS), EXPECTED_PRESETS)
        for preset in EXPECTED_PRESETS:
            adapter = video_io.SyntheticVideoFactory.build_memory_adapter(preset, width=160, height=90)
            meta = adapter.probe_metadata()
            self.assertEqual((meta.width, meta.height), (160, 90))
            self.assertGreater(meta.fps, 0.0)
            self.assertGreater(meta.duration_s, 0.0)

            frames = list(adapter.iter_rgb_frames(width=160, height=90))
            self.assertGreaterEqual(len(frames), 60)
            expected_bytes = 160 * 90 * 3
            prev_ts = -1.0
            for idx, pkt in enumerate(frames):
                self.assertEqual(pkt.index, idx)
                self.assertEqual(len(pkt.rgb), expected_bytes)
                self.assertGreater(pkt.timestamp_s, prev_ts)
                prev_ts = pkt.timestamp_s

            audio = adapter.extract_audio_pcm(sample_rate=16000)
            self.assertIsNotNone(audio)
            assert audio is not None
            self.assertEqual(audio.sample_rate, 16000)
            self.assertGreater(len(audio.samples), 8000)

    def test_memory_adapter_rescaling_and_silent_audio(self) -> None:
        raw_frame = bytes([10, 20, 30] * (32 * 18))
        adapter = video_io.SyntheticFrameStreamAdapter(
            frames=[raw_frame, raw_frame],
            width=32,
            height=18,
            fps=30.0,
            audio=None,
        )
        self.assertFalse(adapter.probe_metadata().has_audio)
        self.assertIsNone(adapter.extract_audio_pcm())
        scaled = list(adapter.iter_rgb_frames(width=16, height=9))
        self.assertEqual(len(scaled), 2)
        self.assertEqual(len(scaled[0].rgb), 16 * 9 * 3)
        self.assertEqual(scaled[0].rgb[:3], bytes([10, 20, 30]))


class TestRealFfmpegIntegration(unittest.TestCase):
    """End-to-end real ffmpeg encoding, zero-ffprobe probing, streaming, PCM, and contact sheet."""

    @classmethod
    def setUpClass(cls) -> None:
        try:
            cls.ffmpeg_bin = video_io.resolve_ffmpeg()
        except video_io.FfmpegNotFoundError:
            cls.ffmpeg_bin = None

    def setUp(self) -> None:
        if not self.ffmpeg_bin:
            self.skipTest("No local ffmpeg runtime discovered for integration test")

    def test_factory_mp4_mpeg2_mpeg4_and_adapter_end_to_end(self) -> None:
        factory = video_io.SyntheticVideoFactory(ffmpeg_bin=self.ffmpeg_bin)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)

            # 1. Generate all 6 presets as H.264 MP4 and verify zero-ffprobe probe
            mp4_paths = {}
            for preset in EXPECTED_PRESETS:
                out_mp4 = tmp_dir / f"{preset}.mp4"
                info = factory.create_video(preset, out_mp4, fmt="mp4")
                self.assertTrue(out_mp4.is_file())
                self.assertGreater(out_mp4.stat().st_size, 1024)
                self.assertEqual(info["preset"], preset)
                meta = video_io.probe_video_metadata(out_mp4, ffmpeg_bin=self.ffmpeg_bin, allow_ffprobe=False)
                self.assertEqual((meta.width, meta.height), (320, 180))
                self.assertGreater(meta.duration_s, 1.0)
                self.assertTrue(meta.has_audio)
                mp4_paths[preset] = out_mp4

            # 2. Verify MPEG-2 (.mpg) and MPEG-4 (.mp4) encoding
            out_mpg = tmp_dir / "smooth_action.mpg"
            factory.create_video("smooth_action", out_mpg, fmt="mpeg2")
            self.assertTrue(out_mpg.is_file())
            mpg_meta = video_io.probe_video_metadata(out_mpg, ffmpeg_bin=self.ffmpeg_bin, allow_ffprobe=False)
            self.assertEqual((mpg_meta.width, mpg_meta.height), (320, 180))
            self.assertIn("mpeg2", mpg_meta.codec.lower())

            out_mp4_m4 = tmp_dir / "smooth_action_m4.mp4"
            factory.create_video("smooth_action", out_mp4_m4, fmt="mpeg4")
            m4_meta = video_io.probe_video_metadata(out_mp4_m4, ffmpeg_bin=self.ffmpeg_bin, allow_ffprobe=False)
            self.assertEqual((m4_meta.width, m4_meta.height), (320, 180))

            # 3. Verify silent video returns None from extract_audio_pcm
            silent_mp4 = tmp_dir / "silent.mp4"
            factory.create_video("smooth_action", silent_mp4, fmt="mp4", include_audio=False)
            silent_adapter = video_io.FfmpegSubprocessAdapter(silent_mp4, ffmpeg_bin=self.ffmpeg_bin)
            self.assertFalse(silent_adapter.probe_metadata().has_audio)
            self.assertIsNone(silent_adapter.extract_audio_pcm())

            # 4. Verify streaming RGB24 decode, early break cleanup, and PCM extraction
            adapter = video_io.FfmpegSubprocessAdapter(mp4_paths["hitfeel_combat"], ffmpeg_bin=self.ffmpeg_bin)
            sample_frames = []
            for pkt in adapter.iter_rgb_frames(width=160, height=90):
                sample_frames.append(pkt)
                if len(sample_frames) >= 12:
                    break
            self.assertEqual(len(sample_frames), 12)
            self.assertEqual(len(sample_frames[0].rgb), 160 * 90 * 3)

            pcm = adapter.extract_audio_pcm(sample_rate=16000)
            self.assertIsNotNone(pcm)
            assert pcm is not None
            self.assertIsInstance(pcm.samples, array)
            self.assertGreater(len(pcm.samples), 16000)

            # 5. Verify native ffmpeg Contact Sheet PNG (annotated + plain fallback)
            sheet_png = tmp_dir / "sheet_hit.png"
            sheet_info = adapter.render_contact_sheet(
                sheet_png,
                start_frame=24,
                count=24,
                cols=6,
                rows=4,
                tile_width=240,
                annotate=True,
            )
            self.assertTrue(sheet_png.is_file())
            raw = sheet_png.read_bytes()
            self.assertTrue(raw.startswith(b"\x89PNG\r\n\x1a\n"))
            w, h = video_io.read_png_dimensions(sheet_png)
            self.assertGreaterEqual(w, 1200)
            self.assertGreaterEqual(h, 400)
            sidecar = Path(sheet_info["sidecar_json"])
            self.assertTrue(sidecar.is_file())
            sidecar_data = json.loads(sidecar.read_text(encoding="utf-8"))
            self.assertEqual(len(sidecar_data["tiles"]), 24)
            self.assertEqual(sidecar_data["tiles"][0]["frame_index"], 24)

            plain_png = tmp_dir / "sheet_plain.png"
            plain_info = adapter.render_contact_sheet(
                plain_png,
                start_frame=0,
                count=12,
                cols=4,
                rows=3,
                tile_width=160,
                annotate=False,
            )
            self.assertTrue(plain_png.is_file())
            self.assertFalse(plain_info["annotated"])
            pw, ph = video_io.read_png_dimensions(plain_png)
            self.assertGreater(pw, 0)
            self.assertGreater(ph, 0)


if __name__ == "__main__":
    unittest.main()
