#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TDD test suite for v1.2 Lane 2 improvements (P1-03, P1-04, P2-08)."""

from __future__ import annotations

import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest import mock
import zlib

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from playtest_eval import video_io  # noqa: E402
from playtest_eval import video_probe  # noqa: E402
from playtest_eval import video_recorder  # noqa: E402
from playtest_eval import video_scorer  # noqa: E402


class TestP104EncoderFallbackAndGdigrab(unittest.TestCase):
    """P1-04A: Ordered MP4 encoder fallback chain and Windows gdigrab non-ASCII hint."""

    def test_mp4_encoder_fallback_chain_constant_and_libopenh264_fallback(self) -> None:
        self.assertEqual(
            video_io.MP4_ENCODER_FALLBACK_CHAIN,
            (
                "libx264",
                "libopenh264",
                "h264_nvenc",
                "h264_qsv",
                "h264_mf",
                "h264_videotoolbox",
                "h264_vaapi",
                "mpeg4",
            ),
        )
        with tempfile.TemporaryDirectory() as tmp:
            krita_ff = Path(tmp) / "ffmpeg_krita.exe"
            krita_ff.write_bytes(b"stub")
            caps = {"encoders": {"libopenh264", "h264_qsv", "mpeg4"}, "decoders": {"h264"}}
            with mock.patch("playtest_eval.video_io._probe_ffmpeg_codecs", return_value=caps):
                ff_bin, vcodec, is_fb = video_io.resolve_ffmpeg_with_encoder_fallback(
                    explicit=str(krita_ff),
                )
            self.assertEqual(Path(ff_bin).resolve(), krita_ff.resolve())
            self.assertEqual(vcodec, "libopenh264")
            self.assertTrue(is_fb)

            # Dry-run record command uses fallback encoder and exposes vcodec + encoder_fallback
            with mock.patch("playtest_eval.video_io._probe_ffmpeg_codecs", return_value=caps):
                plan = video_recorder.build_record_command(
                    out_path=Path(tmp) / "out.mp4",
                    duration=5,
                    fps=60,
                    fmt="mp4",
                    source="desktop",
                    platform_name="win32",
                    ffmpeg_bin=str(krita_ff),
                )
            self.assertEqual(plan["vcodec"], "libopenh264")
            self.assertTrue(plan["encoder_fallback"])
            self.assertIn("libopenh264", plan["command"])
            self.assertNotIn("-crf", plan["command"])

    def test_mp4_encoder_fallback_prefers_libx264_and_exits_3_when_all_missing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            full_ff = Path(tmp) / "ffmpeg_full.exe"
            full_ff.write_bytes(b"stub")
            bad_ff = Path(tmp) / "ffmpeg_bad.exe"
            bad_ff.write_bytes(b"stub")

            with mock.patch(
                "playtest_eval.video_io._probe_ffmpeg_codecs",
                return_value={"encoders": {"libx264", "libopenh264", "mpeg4"}, "decoders": {"h264"}},
            ):
                _ff, vcodec, is_fb = video_io.resolve_ffmpeg_with_encoder_fallback(explicit=str(full_ff))
            self.assertEqual(vcodec, "libx264")
            self.assertFalse(is_fb)

            with mock.patch(
                "playtest_eval.video_io._probe_ffmpeg_codecs",
                return_value={"encoders": {"libvpx"}, "decoders": {"vp8"}},
            ):
                with self.assertRaises(video_io.FfmpegCapabilityError) as ctx:
                    video_io.resolve_ffmpeg_with_encoder_fallback(explicit=str(bad_ff))
            self.assertEqual(ctx.exception.exit_code, 3)

    def test_windows_gdigrab_non_ascii_title_emits_clear_hint(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_ff = Path(tmp) / "ffmpeg.exe"
            fake_ff.write_bytes(b"stub")
            plan = video_recorder.build_record_command(
                out_path=Path(tmp) / "win.mp4",
                duration=5,
                fps=60,
                fmt="mp4",
                source="window",
                window_title="测试动作游戏 / Sample Action Game",
                platform_name="win32",
                ffmpeg_bin=str(fake_ff),
            )
            warnings = plan.get("warnings") or []
            self.assertTrue(warnings, "Expected warning for non-ASCII Windows gdigrab title")
            joined = " ".join(warnings)
            self.assertIn("ASCII", joined)


def _encode_test_png(width: int, height: int, pixels: bytes, color_type: int, filter_type: int) -> bytes:
    """Build a valid 8-bit RGB(2) or RGBA(6) PNG using a chosen PNG scanline filter 0..4."""
    bpp = 3 if color_type == 2 else 4
    stride = width * bpp

    def _paeth(a: int, b: int, c: int) -> int:
        p = a + b - c
        pa = abs(p - a)
        pb = abs(p - b)
        pc = abs(p - c)
        if pa <= pb and pa <= pc:
            return a
        if pb <= pc:
            return b
        return c

    raw = bytearray()
    prev = bytes(stride)
    for y in range(height):
        row = pixels[y * stride : (y + 1) * stride]
        raw.append(filter_type)
        if filter_type == 0:
            raw.extend(row)
        elif filter_type == 1:
            for i in range(stride):
                left = row[i - bpp] if i >= bpp else 0
                raw.append((row[i] - left) & 0xFF)
        elif filter_type == 2:
            for i in range(stride):
                raw.append((row[i] - prev[i]) & 0xFF)
        elif filter_type == 3:
            for i in range(stride):
                left = row[i - bpp] if i >= bpp else 0
                raw.append((row[i] - ((left + prev[i]) // 2)) & 0xFF)
        elif filter_type == 4:
            for i in range(stride):
                left = row[i - bpp] if i >= bpp else 0
                up = prev[i]
                ul = prev[i - bpp] if i >= bpp else 0
                raw.append((row[i] - _paeth(left, up, ul)) & 0xFF)
        prev = row

    def _chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=6)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


class TestP104BitmapPngStamper(unittest.TestCase):
    """P1-04B: Stdlib 5x7 bitmap font PNG contact-sheet stamper (RGB/RGBA, filters 0..4)."""

    def test_stamp_contact_sheet_png_handles_rgb_and_rgba_all_five_filters(self) -> None:
        w, h = 244, 144  # 2x2 grid of ~119x69 tiles with margin=2, padding=2
        tiles = [
            {"slot": 0, "row": 0, "col": 0, "frame_index": 123, "timestamp_s": 2.05},
            {"slot": 1, "row": 0, "col": 1, "frame_index": 124, "timestamp_s": 2.0667},
            {"slot": 2, "row": 1, "col": 0, "frame_index": 125, "timestamp_s": 2.0833},
            {"slot": 3, "row": 1, "col": 1, "frame_index": 126, "timestamp_s": 2.1},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for color_type in (2, 6):
                bpp = 3 if color_type == 2 else 4
                # Gradient background (mid-blue/teal, definitely no pure white 255,255,255)
                px = bytearray(w * h * bpp)
                for y in range(h):
                    for x in range(w):
                        i = (y * w + x) * bpp
                        px[i] = 40 + (x % 60)
                        px[i + 1] = 80 + (y % 60)
                        px[i + 2] = 140
                        if bpp == 4:
                            px[i + 3] = 255
                for flt in (0, 1, 2, 3, 4):
                    png_path = Path(tmp) / f"ct{color_type}_f{flt}.png"
                    png_path.write_bytes(_encode_test_png(w, h, bytes(px), color_type, flt))
                    out_w, out_h = video_io.stamp_contact_sheet_png(
                        png_path, tiles=tiles, cols=2, rows=2, padding=2, margin=2
                    )
                    self.assertEqual((out_w, out_h), (w, h))
                    dec_w, dec_h, dec_ct, dec_buf = video_io._decode_png_image(png_path)
                    self.assertEqual((dec_w, dec_h, dec_ct), (w, h, color_type))
                    # Top-left badge of tile (0,0) must have crisp white glyph pixels
                    white_pixels = 0
                    for yy in range(2, 18):
                        for xx in range(2, 95):
                            idx = (yy * w + xx) * bpp
                            if dec_buf[idx] == 255 and dec_buf[idx + 1] == 255 and dec_buf[idx + 2] == 255:
                                white_pixels += 1
                    self.assertGreater(white_pixels, 20, f"Missing stamped glyph pixels for ct={color_type} flt={flt}")
                    # Pixel in center of tile (0,0) outside badge must remain untouched
                    mid_i = (50 * w + 60) * bpp
                    self.assertEqual(dec_buf[mid_i : mid_i + 3], px[mid_i : mid_i + 3])

    def test_ffmpeg_adapter_falls_back_to_python_bitmap_when_drawtext_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_vid = Path(tmp) / "clip.mp4"
            fake_vid.write_bytes(b"fake")
            fake_ff = Path(tmp) / "ffmpeg.exe"
            fake_ff.write_bytes(b"stub")
            out_png = Path(tmp) / "sheet.png"

            w, h = 244, 144
            plain_px = bytes([60, 90, 120] * (w * h))
            plain_png_bytes = _encode_test_png(w, h, plain_px, color_type=2, filter_type=0)

            call_count = {"n": 0}

            def _fake_run(cmd, **kwargs):
                call_count["n"] += 1
                if call_count["n"] == 1:
                    return mock.Mock(returncode=1, stdout="", stderr="No such filter: 'drawtext'")
                out_png.write_bytes(plain_png_bytes)
                return mock.Mock(returncode=0, stdout="", stderr="")

            meta = video_io.VideoMetadata(
                path=str(fake_vid), width=320, height=180, fps=60.0, duration_s=2.0, frame_count_est=120
            )
            adapter = video_io.FfmpegSubprocessAdapter(fake_vid, ffmpeg_bin=str(fake_ff))
            adapter._meta_cache = meta
            with mock.patch("playtest_eval.video_io.subprocess.run", side_effect=_fake_run):
                info = adapter.render_contact_sheet(
                    out_png, start_frame=10, count=4, cols=2, rows=2, tile_width=119, annotate=True
                )

            self.assertTrue(info["annotated"])
            self.assertEqual(info["annotation_backend"], "python_bitmap_fallback")
            sidecar = json.loads(Path(info["sidecar_json"]).read_text(encoding="utf-8"))
            self.assertTrue(sidecar["annotated"])
            self.assertEqual(sidecar["annotation_backend"], "python_bitmap_fallback")

    def test_synthetic_adapter_renders_annotated_png_with_bitmap_fallback(self) -> None:
        adapter = video_io.SyntheticVideoFactory.build_memory_adapter("smooth_action", width=160, height=90)
        with tempfile.TemporaryDirectory() as tmp:
            out_png = Path(tmp) / "syn_sheet.png"
            info = adapter.render_contact_sheet(
                out_png, start_frame=0, count=6, cols=3, rows=2, tile_width=120, annotate=True
            )
            self.assertTrue(out_png.is_file())
            self.assertEqual(Path(info["sheet_png"]).resolve(), out_png.resolve())
            self.assertTrue(info["annotated"])
            self.assertEqual(info["annotation_backend"], "python_bitmap_fallback")
            rw, rh = video_io.read_png_dimensions(out_png)
            self.assertGreater(rw, 300)
            self.assertGreater(rh, 100)


def _make_clean_action_vfx_adapter() -> video_io.SyntheticFrameStreamAdapter:
    """Healthy top-down action clip with moving entities and a saturated VFX burst at frame 60, no hits/freezes."""
    w, h, fps, n_frames = 160, 90, 60.0, 120
    base = video_io._make_background_frame(w, h, 0, (24, 30, 42), (38, 48, 66))
    frames = []
    for f in range(n_frames):
        buf = bytearray(base)
        # Smooth continuous sprite motion (no wraparound jump, no bright flash > 235)
        px = 25 + int(0.8 * f)
        video_io._fill_rect(buf, w, h, px, 40, px + 8, 52, (60, 150, 200))
        # Mid-clip combat VFX burst (high saturation cyan, luma <= 185) around frame 58..64
        if 58 <= f <= 64:
            video_io._fill_rect(buf, w, h, 70, 28, 108, 64, (18, 195, 185))
        frames.append(bytes(buf))
    return video_io.SyntheticFrameStreamAdapter(frames, width=w, height=h, fps=fps, name="synthetic://clean_action_vfx")


class TestP104ActionCombatPeakSheet(unittest.TestCase):
    """P1-04C: Action / hit_feel=on guarantees at least 1 combat_peak_f<N> sheet when no hit_* exists."""

    def test_clean_action_without_hit_events_generates_combat_peak_sheet(self) -> None:
        adapter = _make_clean_action_vfx_adapter()
        with tempfile.TemporaryDirectory() as tmp:
            res = video_probe.probe_video(
                adapter, out_dir=Path(tmp), genre="action", hit_feel="auto", generate_sheets=True, max_sheets=4
            )
            self.assertEqual(len(res["track_b"]["hit_events"]), 0)
            names = [Path(s["sheet_png"]).name for s in res["sheets"]]
            self.assertTrue(
                any(n.startswith("sheet_combat_peak_f") and n.endswith(".png") for n in names),
                f"Expected sheet_combat_peak_f<N>.png for clean action clip, got {names}",
            )
            self.assertTrue(all(s["annotated"] for s in res["sheets"]))

    def test_puzzle_auto_skips_combat_peak_but_hitfeel_on_enables_it(self) -> None:
        adapter = _make_clean_action_vfx_adapter()
        with tempfile.TemporaryDirectory() as tmp:
            res_puz = video_probe.probe_video(
                adapter, out_dir=Path(tmp) / "puz", genre="puzzle", hit_feel="auto", generate_sheets=True, max_sheets=4
            )
            puz_names = [Path(s["sheet_png"]).name for s in res_puz["sheets"]]
            self.assertFalse(any("combat_peak_f" in n for n in puz_names), f"Unexpected combat_peak for puzzle: {puz_names}")

            res_on = video_probe.probe_video(
                adapter, out_dir=Path(tmp) / "on", genre="card-rpg", hit_feel="on", generate_sheets=True, max_sheets=4
            )
            on_names = [Path(s["sheet_png"]).name for s in res_on["sheets"]]
            self.assertTrue(any(n.startswith("sheet_combat_peak_f") for n in on_names), f"Expected combat_peak for hit_feel=on: {on_names}")


def _make_wave_clear_ui_pause_adapter() -> video_io.SyntheticFrameStreamAdapter:
    """60fps action gameplay with a sudden WAVE CLEAR modal card screen (frames 40..63, 24 static frames, 0 black)."""
    w, h, fps, n_frames = 160, 90, 60.0, 120
    frames = []
    modal_frame = bytearray(bytes((34, 42, 64)) * (w * h))
    # Bright non-black card-pick overlay covering >50% of ROI (high structural change >= 0.18)
    video_io._fill_rect(modal_frame, w, h, 18, 16, 56, 76, (215, 195, 130))
    video_io._fill_rect(modal_frame, w, h, 62, 16, 100, 76, (130, 200, 225))
    video_io._fill_rect(modal_frame, w, h, 106, 16, 144, 76, (210, 140, 185))
    modal_bytes = bytes(modal_frame)

    for f in range(n_frames):
        if 40 <= f <= 63:
            frames.append(modal_bytes)
            continue
        buf = video_io._make_background_frame(w, h, f * 2, (24, 30, 44), (42, 54, 78))
        px = 24 + (f % 90)
        video_io._fill_rect(buf, w, h, px, 42, px + 10, 56, (225, 155, 55))
        frames.append(bytes(buf))
    return video_io.SyntheticFrameStreamAdapter(frames, width=w, height=h, fps=fps, name="synthetic://wave_clear_ui_pause")


class TestP103ProbeRunsAndUiPause(unittest.TestCase):
    """P1-03A: runs_path telemetry cross-check in probe_video and modal menu ui_pause detection."""

    def test_probe_video_streams_runs_path_into_telemetry_cross_check(self) -> None:
        adapter = video_io.SyntheticVideoFactory.build_memory_adapter("smooth_action", width=160, height=90)
        with tempfile.TemporaryDirectory() as tmp:
            runs_file = Path(tmp) / "runs.jsonl"
            lines = [
                json.dumps({"run_id": "r1", "fps_avg": 162.0, "frame_time_p95_ms": 6.4, "console_errors": 0, "page_errors": 0}),
                json.dumps({"run_id": "r2", "fps_avg": 165.0, "frame_time_p95_ms": 6.1, "console_errors": 0, "page_errors": 0}),
                json.dumps({"run_id": "r3", "fps_avg": 168.0, "frame_time_p95_ms": 6.8, "console_errors": 0, "page_errors": 0}),
            ]
            with runs_file.open("w", encoding="utf-8", newline="\n") as fh:
                fh.write("\n".join(lines) + "\n")

            res = video_probe.probe_video(
                adapter, genre="action", generate_sheets=False, runs_path=runs_file
            )
            xc = res["track_a"].get("telemetry_cross_check")
            self.assertIsInstance(xc, dict)
            self.assertAlmostEqual(xc["telemetry_fps_median"], 165.0, places=1)
            self.assertAlmostEqual(xc["telemetry_fps_min"], 162.0, places=1)
            self.assertAlmostEqual(xc["telemetry_frame_time_p95_ms"], 6.8, places=1)
            self.assertEqual(xc["normal_load_errors"], 0)

    def test_modal_menu_ui_pause_detected_and_excluded_from_track_b_hitstop(self) -> None:
        adapter = _make_wave_clear_ui_pause_adapter()
        res = video_probe.probe_video(adapter, genre="action", hit_feel="on", generate_sheets=False)
        ta = res["track_a"]
        tb = res["track_b"]

        ui_pauses = ta.get("ui_pause_events") or []
        self.assertEqual(len(ui_pauses), 1, f"Expected 1 ui_pause event, got {ui_pauses}")
        self.assertEqual(ui_pauses[0]["type"], "ui_pause")
        self.assertGreaterEqual(ui_pauses[0]["frames"], 15)
        self.assertEqual(ta["black_frame_count"], 0)
        # ui_pause frames must be excluded from Track B hitstop metrics -> no false >120ms hitstop
        self.assertLessEqual(tb["max_hitstop_ms"], 120.0)
        self.assertLessEqual(tb["hitstop_rolling_max_ms_per_s"], 300.0)
        for hs in tb["hitstop_candidates"]:
            self.assertTrue(
                hs["end_frame"] < 40 or hs["frame"] > 63,
                f"ui_pause frame leaked into hitstop_candidates: {hs}",
            )

        # Scoring this clean clip with modal ui_pause must NOT emit VF-HITSTOP-EXCEED or VF-FREEZE-BLACK
        scored = video_scorer.score_video_probe(res, genre="action", hit_feel="on")
        codes = {d["code"] for d in scored["findings_drafts"]}
        self.assertNotIn("VF-HITSTOP-EXCEED", codes)
        self.assertNotIn("VF-FREEZE-BLACK", codes)

    def test_freeze_stutter_and_puppet_2fps_not_misclassified_as_ui_pause(self) -> None:
        for preset in ("freeze_stutter", "puppet_2fps"):
            ad = video_io.SyntheticVideoFactory.build_memory_adapter(preset, width=160, height=90)
            res = video_probe.probe_video(ad, genre="action", generate_sheets=False)
            self.assertEqual(
                res["track_a"].get("ui_pause_events", []),
                [],
                f"{preset} must not be misclassified as ui_pause",
            )


def _make_cdp_24fps_in_60fps_with_ui_pause_adapter() -> video_io.SyntheticFrameStreamAdapter:
    """60fps container whose effective CDP capture cadence is ~24fps (~60% repeated frames) plus 1 WAVE CLEAR modal."""
    w, h, fps, n_frames = 160, 90, 60.0, 180
    modal_frame = bytearray(bytes((32, 40, 62)) * (w * h))
    video_io._fill_rect(modal_frame, w, h, 16, 16, 54, 76, (215, 195, 130))
    video_io._fill_rect(modal_frame, w, h, 60, 16, 98, 76, (130, 200, 225))
    video_io._fill_rect(modal_frame, w, h, 104, 16, 142, 76, (210, 140, 185))
    modal_bytes = bytes(modal_frame)

    frames = []
    cached = None
    # Simulate 24fps capture stepped into 60fps slots (updates every 2-3 frames, occasional 10-frame / 167ms CDP hiccup)
    for f in range(n_frames):
        if 70 <= f <= 95:
            frames.append(modal_bytes)
            continue
        if 120 <= f <= 129 and cached is not None:
            # 10-frame (167ms) short CDP capture stall (< 500ms)
            frames.append(cached)
            continue
        if cached is None or (f % 5) in (0, 2):
            buf = video_io._make_background_frame(w, h, f * 2, (24, 30, 44), (42, 54, 78))
            px = 20 + ((f * 2) % 100)
            video_io._fill_rect(buf, w, h, px, 42, px + 10, 54, (235, 165, 55))
            cached = bytes(buf)
        frames.append(cached)
    return video_io.SyntheticFrameStreamAdapter(frames, width=w, height=h, fps=fps, name="synthetic://cdp_24fps_60fps")


def _make_topdown_small_entity_micro_shake_adapter() -> video_io.SyntheticFrameStreamAdapter:
    """320x180 dark top-down arena with subtle 1px floor seams, small sprites, and 1-2px micro-shake at f=40..44 & f=80..84."""
    w, h, fps, n_frames = 320, 180, 60.0, 120
    hud_h = int(round(h * 0.10))
    # Subtle low-contrast dark arena floor (typical dark-mode top-down action game)
    base = bytearray(bytes((18, 22, 30)) * (w * h))
    for x in range(20, w, 40):
        video_io._fill_rect(base, w, h, x, hud_h, x + 1, h, (26, 31, 41))
    for y in range(hud_h + 20, h, 36):
        video_io._fill_rect(base, w, h, 0, y, w, y + 1, (26, 31, 41))
    # Top HUD strip (never shakes)
    video_io._fill_rect(base, w, h, 0, 0, w, hud_h, (14, 18, 26))
    video_io._fill_rect(base, w, h, 8, 4, 80, hud_h - 4, (55, 175, 115))

    shakes = {
        40: (1, 0),
        41: (-1, 0),
        42: (1, 0),
        43: (-1, 0),
        80: (0, 1),
        81: (0, -1),
        82: (0, 1),
        83: (0, -1),
    }
    frames = []
    for f in range(n_frames):
        buf = bytearray(base)
        # Small top-down hero & enemy sprites (~8x8 px at 320x180)
        hx = 90 + int((f * 0.4) % 40)
        video_io._fill_rect(buf, w, h, hx, 92, hx + 8, 100, (70, 140, 185))
        video_io._fill_rect(buf, w, h, 195, 92, 203, 100, (175, 70, 75))
        dx, dy = shakes.get(f, (0, 0))
        if dx != 0 or dy != 0:
            video_io._shift_region(buf, w, h, hud_h, dx, dy, fill=(18, 22, 30))
        frames.append(bytes(buf))
    return video_io.SyntheticFrameStreamAdapter(frames, width=w, height=h, fps=fps, name="synthetic://topdown_micro_shake_320")


class TestP103ScorerCrossCheckAnd320Shake(unittest.TestCase):
    """P1-03B: runs.jsonl FPS cross-check in video_scorer and --width 320 micro-shake detection."""

    def test_cdp_step_limited_video_with_smooth_runs_keeps_m1_ge_4_and_suppresses_false_hitstop(self) -> None:
        adapter = _make_cdp_24fps_in_60fps_with_ui_pause_adapter()
        probe = video_probe.probe_video(adapter, genre="action", hit_feel="on", generate_sheets=False)
        ta = probe["track_a"]
        self.assertGreater(ta["drop_cadence_ratio"], 0.35)
        self.assertEqual(ta["black_frame_count"], 0)
        self.assertEqual(len(ta["ui_pause_events"]), 1)

        # Control WITHOUT --runs: M1 stays penalized to <= 2.5 (100% consistent with existing tests)
        scored_no_runs = video_scorer.score_video_probe(probe, genre="action", hit_feel="on")
        self.assertLessEqual(scored_no_runs["dynamic_scorecard"]["metrics"]["M1"]["score"], 2.5)

        # WITH smooth runs.jsonl (165 FPS, P95 6.2ms, 0 errors): M1 >= 4.0, explicit note, no false VF-HITSTOP-EXCEED
        smooth_runs = [
            {"run_id": "r1", "fps_avg": 165.0, "frame_time_p95_ms": 6.2, "console_errors": 0, "page_errors": 0},
            {"run_id": "r2", "fps_avg": 164.0, "frame_time_p95_ms": 6.4, "console_errors": 0, "page_errors": 0},
        ]
        # Even if channel repetition inflated track_b hitstop rolling ms > 300ms/s, cross-check suppresses false alarm
        probe["track_b"]["max_hitstop_ms"] = 166.7
        probe["track_b"]["hitstop_rolling_max_ms_per_s"] = 380.0
        scored_with_runs = video_scorer.score_video_probe(
            probe, genre="action", hit_feel="on", runs_records=smooth_runs
        )
        m1 = scored_with_runs["dynamic_scorecard"]["metrics"]["M1"]
        self.assertGreaterEqual(m1["score"], 4.0)
        self.assertIn("游戏内遥测", m1["note"])
        self.assertIn("通道采样步进受限", m1["note"])

        xc = scored_with_runs.get("telemetry_cross_check")
        self.assertIsInstance(xc, dict)
        self.assertTrue(xc["capture_step_limited"])
        self.assertIn("游戏内遥测", xc["note"])
        codes = {d["code"] for d in scored_with_runs["findings_drafts"]}
        self.assertNotIn("VF-HITSTOP-EXCEED", codes)

        # Negative control: runs with high P95 frame time (> 22ms) must NOT exempt M1 or suppress VF-HITSTOP-EXCEED
        stuttering_runs = [
            {"run_id": "r1", "fps_avg": 58.0, "frame_time_p95_ms": 34.0, "console_errors": 0, "page_errors": 0},
        ]
        scored_bad_p95 = video_scorer.score_video_probe(
            probe, genre="action", hit_feel="on", runs_records=stuttering_runs
        )
        self.assertLessEqual(scored_bad_p95["dynamic_scorecard"]["metrics"]["M1"]["score"], 2.5)
        self.assertIn("VF-HITSTOP-EXCEED", {d["code"] for d in scored_bad_p95["findings_drafts"]})

    def test_width_320_detects_topdown_small_entity_micro_shake(self) -> None:
        adapter = _make_topdown_small_entity_micro_shake_adapter()
        probe = video_probe.probe_video(adapter, genre="action", hit_feel="on", width=320, generate_sheets=False)
        shakes = probe["track_b"]["shake_events"]
        self.assertGreaterEqual(
            len(shakes),
            2,
            f"Expected >= 2 micro-shake events at --width 320 on subtle top-down arena, got {shakes}",
        )
        self.assertGreaterEqual(probe["track_a"]["hud_edge_stability"], 0.90)

        # Control: identical dark top-down arena WITHOUT camera shake must emit 0 false shake events at --width 320
        w, h, fps, n_frames = 320, 180, 60.0, 60
        hud_h = int(round(h * 0.10))
        base = bytearray(bytes((18, 22, 30)) * (w * h))
        for x in range(20, w, 40):
            video_io._fill_rect(base, w, h, x, hud_h, x + 1, h, (26, 31, 41))
        for y in range(hud_h + 20, h, 36):
            video_io._fill_rect(base, w, h, 0, y, w, y + 1, (26, 31, 41))
        calm_frames = []
        for f in range(n_frames):
            buf = bytearray(base)
            hx = 90 + int(f * 0.4)
            video_io._fill_rect(buf, w, h, hx, 92, hx + 8, 100, (70, 140, 185))
            calm_frames.append(bytes(buf))
        calm_ad = video_io.SyntheticFrameStreamAdapter(calm_frames, width=w, height=h, fps=fps, name="synthetic://calm_320")
        calm_probe = video_probe.probe_video(calm_ad, genre="action", hit_feel="on", width=320, generate_sheets=False)
        self.assertEqual(calm_probe["track_b"]["shake_events"], [])

    def test_probe_runs_path_flows_into_video_scorer_without_redundant_runs_arg(self) -> None:
        adapter = _make_cdp_24fps_in_60fps_with_ui_pause_adapter()
        with tempfile.TemporaryDirectory() as tmp:
            runs_file = Path(tmp) / "runs.jsonl"
            with runs_file.open("w", encoding="utf-8", newline="\n") as fh:
                fh.write(json.dumps({"run_id": "r1", "fps_avg": 165.0, "frame_time_p95_ms": 6.2, "errors": 0}) + "\n")
            probe = video_probe.probe_video(
                adapter, genre="action", hit_feel="on", generate_sheets=False, runs_path=runs_file
            )
            self.assertTrue(probe["track_a"]["telemetry_cross_check"]["capture_step_limited"])
            scored = video_scorer.score_video_probe(probe, genre="action", hit_feel="on")
            self.assertGreaterEqual(scored["dynamic_scorecard"]["metrics"]["M1"]["score"], 4.0)
            self.assertTrue(scored["telemetry_cross_check"]["capture_step_limited"])


if __name__ == "__main__":
    unittest.main()
