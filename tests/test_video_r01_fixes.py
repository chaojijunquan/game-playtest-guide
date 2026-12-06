#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""TDD regression suite for V11-R01 audit fixes (B1, P1-1/2/3/4/7/9, P2-1/2/4)."""

from __future__ import annotations

from array import array
import ast
import contextlib
import copy
import io
import json
from pathlib import Path
import sys
import tempfile
import tracemalloc
from typing import Iterator, Optional
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from playtest_eval import cli  # noqa: E402
from playtest_eval import gate  # noqa: E402
from playtest_eval import review  # noqa: E402
from playtest_eval import schema  # noqa: E402
from playtest_eval import scorer  # noqa: E402
from playtest_eval import self_test  # noqa: E402
from playtest_eval import video_io  # noqa: E402
from playtest_eval import video_probe  # noqa: E402
from playtest_eval import video_recorder  # noqa: E402
from playtest_eval import video_scorer  # noqa: E402


class _StillPuzzleAdapter(video_io.MediaRuntimeAdapter):
    """2-second non-black silent static puzzle board (60 frames @ 30fps, 0 black frames)."""

    def __init__(self, width: int = 160, height: int = 90, frames: int = 60, fps: float = 30.0) -> None:
        self._width = width
        self._height = height
        self._frames = frames
        self._fps = fps
        # Bright beige chess/puzzle board (luma ~160, definitely not black)
        buf = bytearray(width * height * 3)
        for y in range(height):
            for x in range(width):
                checker = ((x // 16) + (y // 16)) % 2 == 0
                r, g, b = (195, 185, 165) if checker else (130, 125, 115)
                idx = (y * width + x) * 3
                buf[idx] = r
                buf[idx + 1] = g
                buf[idx + 2] = b
        self._rgb = bytes(buf)

    def probe_metadata(self) -> video_io.VideoMetadata:
        return video_io.VideoMetadata(
            path="synthetic://still_puzzle_2s.mp4",
            width=self._width,
            height=self._height,
            fps=self._fps,
            duration_s=float(self._frames) / self._fps,
            frame_count_est=self._frames,
            has_audio=False,
            codec="synthetic",
            audio_codec=None,
        )

    def iter_rgb_frames(
        self,
        width: Optional[int] = None,
        height: Optional[int] = None,
        fps: Optional[float] = None,
    ) -> Iterator[video_io.FramePacket]:
        w = width or self._width
        h = height or self._height
        rgb = self._rgb if (w == self._width and h == self._height) else bytes([160, 155, 145] * (w * h))
        for i in range(self._frames):
            yield video_io.FramePacket(
                index=i,
                timestamp_s=float(i) / self._fps,
                width=w,
                height=h,
                rgb=rgb,
            )

    def extract_audio_pcm(self, sample_rate: int = 16000) -> Optional[video_io.AudioTrack]:
        return None


class _TenMinuteStreamingAdapter(video_io.MediaRuntimeAdapter):
    """10-minute 60fps video (36,000 frames) + 10-minute 16kHz PCM audio streamed in O(1) memory."""

    def __init__(self, width: int = 64, height: int = 36, frames: int = 36000, fps: float = 60.0) -> None:
        self._width = width
        self._height = height
        self._frames = frames
        self._fps = fps
        # Two alternating RGB buffers so every frame registers motion without allocating per frame
        self._buf_a = bytes([90, 120, 150] * (width * height))
        self._buf_b = bytes([110, 140, 170] * (width * height))

    def probe_metadata(self) -> video_io.VideoMetadata:
        return video_io.VideoMetadata(
            path="synthetic://ten_minute_60fps.mp4",
            width=self._width,
            height=self._height,
            fps=self._fps,
            duration_s=float(self._frames) / self._fps,
            frame_count_est=self._frames,
            has_audio=True,
            codec="synthetic",
            audio_codec="pcm_s16le",
            audio_sample_rate=16000,
            audio_channels=1,
        )

    def iter_rgb_frames(
        self,
        width: Optional[int] = None,
        height: Optional[int] = None,
        fps: Optional[float] = None,
    ) -> Iterator[video_io.FramePacket]:
        w = width or self._width
        h = height or self._height
        ba = self._buf_a if (w == self._width and h == self._height) else bytes([90, 120, 150] * (w * h))
        bb = self._buf_b if (w == self._width and h == self._height) else bytes([110, 140, 170] * (w * h))
        for i in range(self._frames):
            yield video_io.FramePacket(
                index=i,
                timestamp_s=float(i) / self._fps,
                width=w,
                height=h,
                rgb=ba if (i & 1) == 0 else bb,
            )

    def iter_audio_chunks(self, sample_rate: int = 16000, chunk_samples: int = 4096) -> Iterator["array[int]"]:
        total = int(round((float(self._frames) / self._fps) * float(sample_rate)))
        chunk = array("h", [1200] * chunk_samples)
        emitted = 0
        while emitted < total:
            rem = total - emitted
            if rem >= chunk_samples:
                yield chunk
                emitted += chunk_samples
            else:
                yield array("h", [1200] * rem)
                emitted += rem

    def extract_audio_pcm(self, sample_rate: int = 16000) -> Optional[video_io.AudioTrack]:
        raise AssertionError("video_probe must stream audio via iter_audio_chunks, not extract_audio_pcm")


class _CsvWatchAdapter(_TenMinuteStreamingAdapter):
    """Streaming adapter that snapshots timeline.csv on-disk size mid-scan at chosen frame indices."""

    def __init__(self, csv_path, watch_frames=(), **kwargs) -> None:
        super().__init__(**kwargs)
        self._csv_path = Path(csv_path)
        self._watch = set(int(f) for f in watch_frames)
        self.sizes = {}

    def iter_rgb_frames(
        self,
        width: Optional[int] = None,
        height: Optional[int] = None,
        fps: Optional[float] = None,
    ) -> Iterator[video_io.FramePacket]:
        for pkt in super().iter_rgb_frames(width=width, height=height, fps=fps):
            if pkt.index in self._watch:
                self.sizes[pkt.index] = self._csv_path.stat().st_size if self._csv_path.is_file() else -1
            yield pkt


def _full_passing_s2_inputs():
    """Construct a fully passing Steam S2 evaluation payload using canonical self_test S2 schemas."""
    metrics = {
        "round": "r10",
        "summary": {
            "runs_total": 12,
            "runs_valid": 12,
            "errors_under_normal_load": 0,
            "max_death_cause_share": 0.25,
            "death_cause_types": 6,
            "build_normalized_entropy": 0.90,
            "loss_duration_p25_s": 120.0,
            "win_duration_p50_s": 240.0,
        },
    }
    rules = schema.load_rules_json()
    veto_keys = set()
    for bucket in (rules.get("vetoes") or {}).values():
        if isinstance(bucket, list):
            for entry in bucket:
                if isinstance(entry, dict) and entry.get("key"):
                    veto_keys.add(str(entry["key"]))
        elif isinstance(bucket, dict):
            veto_keys.update(str(k) for k in bucket.keys())
    veto_keys.update(str(k) for k in schema.STEAM_VETO_STAGE_APPLICABILITY.keys())
    veto_keys.update(
        {
            "lookalike_majority",
            "ai_watermark_or_garbled_text",
            "chinese_only_ui",
            "d11a_below_floor_or_core_untested",
            "ai_disclosure_missing_or_false",
            "capsule_disallowed_content",
            "screenshots_or_trailer_invalid",
            "store_build_mismatch",
            "install_launch_exit_fail",
            "review_prompt_ads_paid_demo",
            "blockchain_or_unlicensed_assets",
            "input_incomplete",
            "first_2h_softlock_or_retention_fail",
        }
    )

    dims = {
        d: {"score": 5.0, "evidence_level": "E3", "reference": f"runs.jsonl#{d}", "reason": "实测满档"}
        for d in schema.ALL_DIMS
        if d != "D11A"
    }
    dims["D11A"] = {
        "score": 5.0,
        "evidence_level": "E3",
        "reference": "art#D11A",
        "reason": "六子锚点满档",
        "subanchors": self_test._subanchors(5.0),
    }
    steam_bundle = self_test._steam_evidence("S2", include_st5_st6=True)
    veto_map = {k: False for k in sorted(veto_keys)}
    if isinstance(steam_bundle.get("veto"), dict):
        veto_map.update(steam_bundle["veto"])
    evidence = {
        "round": "r10",
        "evidence_levels": {d: "E3" for d in schema.ALL_DIMS},
        "dimensions": dims,
        "veto": veto_map,
    }
    calibration = self_test._owner_calibration("r10", 4.8, 4.8)
    return metrics, evidence, calibration, steam_bundle["steam"]


class TestR01Fixes(unittest.TestCase):
    """Strict TDD tests for all 10 V11-R01 defects."""

    def test_b1_merge_and_gate_preserve_confirmed_video_p0_on_clean_video_override(self) -> None:
        """B1: VF-WCAG-FLASH (P0) must survive merge AND remain blocking even when a clean --video is appended to gate."""
        flash_adapter = video_io.SyntheticVideoFactory.build_memory_adapter("flash_overexpose", width=160, height=90)
        flash_probe = video_probe.probe_video(flash_adapter, genre="action", generate_sheets=False)
        flash_score = video_scorer.score_video_probe(flash_probe, genre="action")
        self.assertTrue(any(d["code"] == "VF-WCAG-FLASH" for d in flash_score["findings_drafts"]))

        smooth_adapter = video_io.SyntheticVideoFactory.build_memory_adapter("smooth_action", width=160, height=90)
        smooth_probe = video_probe.probe_video(smooth_adapter, genre="action", generate_sheets=False)
        smooth_score = video_scorer.score_video_probe(
            smooth_probe,
            genre="action",
            manual_overrides={"accessibility_settings": True},
        )
        self.assertTrue(smooth_score["passed"])

        metrics, evidence, calibration, steam_ev = _full_passing_s2_inputs()
        primary = scorer.score_evaluation(
            metrics,
            config={"genre": "action", "round": "r10"},
            anchors={},
            evidence=evidence,
            calibration=calibration,
            video_eval=flash_score,
        )
        review_dims = {
            d: {"score": primary["dimensions"][d]["effective_score"], "citation": f"rev#{d}", "reason": "一致"}
            for d in primary["dimensions"]
        }
        review_dims["D11A"]["subanchors"] = self_test._subanchors(4.8)
        review_doc = {"round": "r10", "dimensions": review_dims}
        merged = review.merge_review(primary, review_doc, config={"genre": "action", "round": "r10"}, calibration=calibration)
        # 1. merge must preserve video_eval / video P0 findings
        merged_v_findings = merged.get("video_findings") or (merged.get("video_eval") or {}).get("findings_drafts") or []
        self.assertTrue(
            any(str(x.get("code") or x.get("id")) == "VF-WCAG-FLASH" for x in merged_v_findings),
            "merge_reviews dropped VF-WCAG-FLASH from primary video_eval",
        )

        # 2. Control: without flash P0, the exact same S2 setup with smooth_score passes (exit_code=0)
        s2_cfg = {"genre": "action", "round": "r10", "gate": {"platform_profile": "steam_release"}}
        primary_clean = scorer.score_evaluation(
            metrics,
            config={"genre": "action", "round": "r10"},
            anchors={},
            evidence=evidence,
            calibration=calibration,
            video_eval=smooth_score,
        )
        review_dims_clean = {
            d: {"score": primary_clean["dimensions"][d]["effective_score"], "citation": f"rev#{d}", "reason": "一致"}
            for d in primary_clean["dimensions"]
        }
        review_dims_clean["D11A"]["subanchors"] = self_test._subanchors(4.8)
        merged_clean = review.merge_review(
            primary_clean,
            {"round": "r10", "dimensions": review_dims_clean},
            config={"genre": "action", "round": "r10"},
            calibration=calibration,
        )
        gate_clean = gate.evaluate_gate(
            metrics,
            merged_clean,
            config=s2_cfg,
            evidence=evidence,
            calibration=calibration,
            steam_evidence=steam_ev,
            video_eval=smooth_score,
        )
        self.assertEqual(gate_clean["status"], "pass", f"S2 clean control failed: {gate_clean['blocking_reasons']}")

        # 3. gate with an appended clean --video must NOT erase the earlier confirmed VF-WCAG-FLASH P0
        gate_res = gate.evaluate_gate(
            metrics,
            merged,
            config=s2_cfg,
            evidence=evidence,
            calibration=calibration,
            steam_evidence=steam_ev,
            video_eval=smooth_score,
        )
        self.assertEqual(gate_res["status"], "fail")
        p0_chk = next(c for c in gate_res["checks"] if c["id"] == "active_p0_or_blocking_bug")
        self.assertEqual(p0_chk["status"], "fail")
        self.assertIn("VF-WCAG-FLASH", p0_chk["detail"])

        # 4. End-to-end CLI gate --require-pass returns 0 for clean S2 and 2 for flash-tainted S2 + clean --video
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            for name, obj in (
                ("metrics.json", metrics),
                ("merged_clean.json", merged_clean),
                ("merged_flash.json", merged),
                ("cfg.json", s2_cfg),
                ("ev.json", evidence),
                ("cal.json", calibration),
                ("steam.json", steam_ev),
                ("smooth_vid.json", smooth_score),
            ):
                with (td / name).open("w", encoding="utf-8", newline="\n") as fh:
                    json.dump(obj, fh)
            rc_clean = cli.main(
                [
                    "gate", str(td / "metrics.json"), str(td / "merged_clean.json"),
                    "--config", str(td / "cfg.json"),
                    "--evidence", str(td / "ev.json"),
                    "--calibration", str(td / "cal.json"),
                    "--steam-evidence", str(td / "steam.json"),
                    "--video", str(td / "smooth_vid.json"),
                    "--require-pass",
                ]
            )
            self.assertEqual(rc_clean, 0)
            rc_flash = cli.main(
                [
                    "gate", str(td / "metrics.json"), str(td / "merged_flash.json"),
                    "--config", str(td / "cfg.json"),
                    "--evidence", str(td / "ev.json"),
                    "--calibration", str(td / "cal.json"),
                    "--steam-evidence", str(td / "steam.json"),
                    "--video", str(td / "smooth_vid.json"),
                    "--require-pass",
                ]
            )
            self.assertEqual(rc_flash, 2)

    def test_p1_1_py39_compat_no_write_text_newline_and_artifacts_write(self) -> None:
        """P1-1: Zero Path.write_text(..., newline=...) anywhere under tools/playtest_eval/."""
        for py_file in sorted((REPO_ROOT / "tools" / "playtest_eval").glob("*.py")):
            src = py_file.read_text(encoding="utf-8")
            tree = ast.parse(src, filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "write_text":
                    kw_names = {kw.arg for kw in node.keywords}
                    self.assertNotIn("newline", kw_names, f"Py3.10+ write_text(newline=...) found in {py_file.name}:{node.lineno}")
                if hasattr(ast, "Match"):
                    self.assertNotIsInstance(node, ast.Match, f"Py3.10+ match syntax found in {py_file.name}")

        with tempfile.TemporaryDirectory() as tmp:
            adapter = video_io.SyntheticVideoFactory.build_memory_adapter("hitfeel_combat", width=160, height=90)
            res = video_probe.probe_video(adapter, out_dir=Path(tmp), genre="action", generate_sheets=False)
            for key in ("video_probe_json", "timeline_csv", "events_json", "events_md"):
                p = Path(res["artifacts"][key])
                self.assertTrue(p.is_file())
                raw = p.read_bytes()
                self.assertNotIn(b"\r\n", raw)

    def test_p1_2_empty_probe_rejected_never_passed(self) -> None:
        """P1-2: Empty {} or incomplete probe must never score M1=5.0 or return passed=True / CLI 0."""
        with self.assertRaises(video_io.VideoIOError) as ctx:
            video_scorer.score_video_probe({})
        self.assertEqual(ctx.exception.exit_code, 2)

        with tempfile.TemporaryDirectory() as tmp:
            empty_json = Path(tmp) / "empty.json"
            empty_json.write_text("{}\n", encoding="utf-8")
            rc = cli.main(["video-score", str(empty_json), "--require-pass"])
            self.assertEqual(rc, 2)
            rc2 = cli.main(["video-score", str(empty_json)])
            self.assertEqual(rc2, 2)

    def test_p1_3_exempt_genres_preserve_a4_measurement_without_action_cap(self) -> None:
        """P1-3: card-rpg/management/puzzle must still backfill static_area_ratio so A4 scores 5.0 (not None) without 3.0 cap."""
        adapter = video_io.SyntheticVideoFactory.build_memory_adapter("static_card_board", width=160, height=90)
        probe = video_probe.probe_video(adapter, genre="card-rpg", generate_sheets=False)
        for exempt_genre in ("card-rpg", "management", "puzzle"):
            v_score = video_scorer.score_video_probe(probe, genre=exempt_genre)
            ev = {
                "metrics": {
                    "art_motion_checklist": {"value": 5, "reference": "art#motion", "reason": "5/5 动效清单完整"},
                }
            }
            primary = scorer.score_evaluation(
                metrics={"summary": {"runs_valid": 5}},
                config={"genre": exempt_genre},
                anchors={},
                evidence=ev,
                video_eval=v_score,
            )
            a4 = primary["dimensions"]["D11A"]["subanchors"]["A4"]
            self.assertIsNotNone(a4["effective_score"], f"{exempt_genre} A4 became None after video backfill")
            self.assertEqual(a4["effective_score"], 5.0, f"{exempt_genre} A4 should stay 5.0 (exempt from 3.0 cap)")

        # Control: action genre with same static board MUST still cap A4 at 3.0
        v_act = video_scorer.score_video_probe(probe, genre="action")
        primary_act = scorer.score_evaluation(
            metrics={"summary": {"runs_valid": 5}},
            config={"genre": "action"},
            anchors={},
            evidence={"metrics": {"art_motion_checklist": {"value": 5, "reference": "art#motion", "reason": "5/5"}}},
            video_eval=v_act,
        )
        self.assertEqual(primary_act["dimensions"]["D11A"]["subanchors"]["A4"]["effective_score"], 3.0)

    def test_p1_4_still_puzzle_board_no_false_freeze_blocker_while_real_freeze_blocks(self) -> None:
        """P1-4: 2s non-black silent static puzzle screen must NOT emit blocking VF-FREEZE-BLACK (B); real freeze still blocks."""
        still = _StillPuzzleAdapter(frames=60, fps=30.0)
        probe = video_probe.probe_video(still, genre="puzzle", generate_sheets=False)
        scored = video_scorer.score_video_probe(probe, genre="puzzle")
        self.assertTrue(scored["passed"], f"Still puzzle screen falsely blocked: {scored['blocking_redlines']}")
        self.assertFalse(any(d["code"] == "VF-FREEZE-BLACK" for d in scored["findings_drafts"]))
        self.assertTrue(scored["evidence_patch"]["dimension_evidence"]["D11A"]["A4"]["genre_exemption"])
        self.assertFalse(scored["evidence_patch"]["dimension_evidence"]["D12"]["blocking_defect"])
        self.assertTrue(probe["track_a"].get("still_screen_candidate"))

        with tempfile.TemporaryDirectory() as tmp:
            p_file = Path(tmp) / "still_probe.json"
            with p_file.open("w", encoding="utf-8", newline="\n") as fh:
                json.dump(probe, fh)
            rc = cli.main(["video-score", str(p_file), "--genre", "puzzle", "--require-pass"])
            self.assertEqual(rc, 0)

        # Control: real freeze_stutter in action MUST still emit VF-FREEZE-BLACK (B) and fail --require-pass
        frz = video_io.SyntheticVideoFactory.build_memory_adapter("freeze_stutter", width=160, height=90)
        frz_probe = video_probe.probe_video(frz, genre="action", generate_sheets=False)
        frz_scored = video_scorer.score_video_probe(frz_probe, genre="action")
        self.assertFalse(frz_scored["passed"])
        self.assertTrue(any(d["code"] == "VF-FREEZE-BLACK" and d["severity"] == "B" for d in frz_scored["findings_drafts"]))

    def test_p1_7_full_production_entry_36000_frames_peak_memory_under_15_mib(self) -> None:
        """P1-7 [完整生产入口峰值内存]: full probe_video production entry on 600s/60fps (36,000 frames) + 10-min 16kHz PCM + out_dir artifacts must stay < 15 MiB peak."""
        adapter = _TenMinuteStreamingAdapter(width=16, height=9, frames=36000, fps=60.0)
        with tempfile.TemporaryDirectory() as tmp:
            tracemalloc.start()
            try:
                res = video_probe.probe_video(
                    adapter,
                    out_dir=Path(tmp),
                    genre="action",
                    width=16,
                    height=9,
                    generate_sheets=False,
                )
                _cur, peak_entry = tracemalloc.get_traced_memory()
            finally:
                tracemalloc.stop()
            self.assertEqual(res["frame_count"], 36000)
            self.assertTrue(res["track_a"]["audio"]["has_audio"])
            self.assertLess(
                peak_entry,
                15 * 1024 * 1024,
                f"full production entry 36k-frame peak {peak_entry / (1024 * 1024):.2f} MiB exceeded 15 MiB budget",
            )
            with Path(res["artifacts"]["timeline_csv"]).open("r", encoding="utf-8") as fh:
                self.assertEqual(sum(1 for _ in fh), 36001)

    def test_p1_7_long_sequence_streaming_analysis_peak_memory_under_15_mib(self) -> None:
        """P1-7 [长序列流式分析峰值内存]: columnar 36k-frame timeline + 9.6M-sample 16kHz PCM stream + CSV export (post-processing path) must stay < 15 MiB peak."""
        adapter_10m = _TenMinuteStreamingAdapter(width=32, height=18, frames=36000, fps=60.0)
        with tempfile.TemporaryDirectory() as tmp:
            tracemalloc.start()
            try:
                tl = video_probe._CompactTimeline(60.0)
                for _ in range(36000):
                    tl.append(
                        luma_mean=100.0, luma_p95=120.0, raw_diff=2.0, aligned_diff=1.5,
                        changed_ratio=0.1, non_flash_diff=1.5, non_flash_changed=0.1,
                        bright_ratio=0.01, overexposed_ratio=0.0, vfx_ratio=0.02,
                        dx=0, dy=0, hud_diff=0.0, motion_cx=16.0, motion_cy=9.0,
                        is_black=False, is_freeze=False,
                    )
                audio_sum, f_rms, onsets = video_probe._analyze_audio_stream(adapter_10m, 36000, 60.0, sample_rate=16000)
                tl.set_audio_rms(f_rms)
                tb = video_probe._detect_track_b_events(tl, 60.0, f_rms, onsets, audio_sum["has_audio"])
                fake_result = {
                    "schema_version": video_probe.SCHEMA_VERSION,
                    "metadata": adapter_10m.probe_metadata().to_dict(),
                    "config": {"genre": "action"},
                    "frame_count": 36000,
                    "fps": 60.0,
                    "duration_s": 600.0,
                    "track_a": {
                        "max_freeze_sec": 0.0,
                        "black_frame_count": 0,
                        "effective_fps": 60.0,
                        "static_area_ratio": 0.1,
                        "flashes_per_sec_max": 0,
                        "overexposed_area_p95": 0.0,
                        "audio": audio_sum,
                    },
                    "track_b": {"mode": "full", **tb},
                    "events": [],
                }
                arts = video_probe._write_artifacts(Path(tmp), fake_result, tl)
                _cur60, peak_10m = tracemalloc.get_traced_memory()
            finally:
                tracemalloc.stop()

            self.assertTrue(audio_sum["has_audio"])
            self.assertLess(
                peak_10m,
                15 * 1024 * 1024,
                f"10-minute 60fps (36k frames + 9.6M PCM) peak memory {peak_10m / (1024 * 1024):.2f} MiB exceeded 15 MiB budget",
            )
            with Path(arts["timeline_csv"]).open("r", encoding="utf-8") as fh:
                line_count = sum(1 for _ in fh)
            self.assertEqual(line_count, 36001)

    def test_r2_p1_7_timeline_csv_incrementally_flushed_during_frame_scan(self) -> None:
        """R2-P1-7: timeline.csv must already exist on disk and keep growing WHILE the RGB frame scan is still running (verified live at frames 100 and 500)."""
        with tempfile.TemporaryDirectory() as tmp:
            csv_path = Path(tmp) / "timeline.csv"
            adapter = _CsvWatchAdapter(
                csv_path,
                watch_frames=(100, 500),
                width=32,
                height=18,
                frames=600,
                fps=30.0,
            )
            res = video_probe.probe_video(
                adapter,
                out_dir=Path(tmp),
                genre="action",
                width=32,
                height=18,
                generate_sheets=False,
            )
            self.assertEqual(res["frame_count"], 600)
            self.assertIn(100, adapter.sizes)
            self.assertIn(500, adapter.sizes)
            self.assertGreater(
                adapter.sizes[100],
                0,
                "timeline.csv missing or empty on disk at frame 100 (rows only written after the full scan)",
            )
            self.assertGreater(
                adapter.sizes[500],
                adapter.sizes[100],
                "timeline.csv did not grow between frames 100 and 500 during the scan",
            )
            with csv_path.open("r", encoding="utf-8") as fh:
                lines = fh.read().splitlines()
            self.assertEqual(len(lines), 601)
            self.assertTrue(lines[0].startswith("frame,"))
            self.assertTrue(lines[-1].startswith("599,"))

    def test_p1_9_macos_linux_reject_window_capture(self) -> None:
        """P1-9: macOS and Linux must explicitly reject --source window / --window-title instead of silently capturing desktop."""
        with tempfile.TemporaryDirectory() as tmp:
            fake_ff = Path(tmp) / "ffmpeg"
            fake_ff.write_bytes(b"stub")
            for plat in ("darwin", "linux"):
                with self.assertRaises(video_recorder.RecordConfigError) as ctx1:
                    video_recorder.record_screen(
                        out_path=Path(tmp) / "out.mp4",
                        duration=5,
                        source="window",
                        window_title="MyGame",
                        platform_name=plat,
                        ffmpeg_bin=str(fake_ff),
                        dry_run=True,
                    )
                self.assertEqual(ctx1.exception.exit_code, 2)

                with self.assertRaises(video_recorder.RecordConfigError) as ctx2:
                    video_recorder.record_screen(
                        out_path=Path(tmp) / "out.mp4",
                        duration=5,
                        source="auto",
                        window_title="MyGame",
                        platform_name=plat,
                        ffmpeg_bin=str(fake_ff),
                        dry_run=True,
                    )
                self.assertEqual(ctx2.exception.exit_code, 2)

                rc = cli.main(
                    [
                        "record",
                        "--out",
                        str(Path(tmp) / "cli_out.mp4"),
                        "--source",
                        "window",
                        "--window-title",
                        "MyGame",
                        "--platform",
                        plat,
                        "--ffmpeg",
                        str(fake_ff),
                        "--dry-run",
                    ]
                )
                self.assertEqual(rc, 2)

    def test_r2_p1_9_window_param_validation_precedes_ffmpeg_discovery(self) -> None:
        """R2-P1-9: in an encoder-less isolated env, illegal macOS/Linux window args must deterministically exit 2 (param error), never 3 (ffmpeg missing)."""
        with mock.patch(
            "playtest_eval.video_io.resolve_ffmpeg",
            side_effect=video_io.FfmpegNotFoundError("isolated env: no usable ffmpeg encoder"),
        ):
            for plat in ("darwin", "linux"):
                with self.assertRaises(video_recorder.RecordConfigError) as ctx1:
                    video_recorder.record_screen(
                        out_path=Path("out.mp4"),
                        duration=5,
                        source="window",
                        window_title="MyGame",
                        platform_name=plat,
                        dry_run=True,
                    )
                self.assertEqual(ctx1.exception.exit_code, 2)

                with self.assertRaises(video_recorder.RecordConfigError) as ctx2:
                    video_recorder.record_screen(
                        out_path=Path("out.mp4"),
                        duration=5,
                        source="auto",
                        window_title="MyGame",
                        platform_name=plat,
                        dry_run=True,
                    )
                self.assertEqual(ctx2.exception.exit_code, 2)

                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = cli.main(
                        [
                            "record",
                            "--out",
                            "cli_out.mp4",
                            "--source",
                            "window",
                            "--window-title",
                            "MyGame",
                            "--platform",
                            plat,
                            "--dry-run",
                        ]
                    )
                self.assertEqual(rc, 2, f"{plat}: CLI must exit 2 (param error) before ffmpeg discovery, got {rc}")

                buf2 = io.StringIO()
                with contextlib.redirect_stdout(buf2):
                    rc2 = cli.main(
                        [
                            "record",
                            "--out",
                            "cli_out.mp4",
                            "--window-title",
                            "MyGame",
                            "--platform",
                            plat,
                            "--dry-run",
                        ]
                    )
                self.assertEqual(rc2, 2, f"{plat}: window-title-only CLI must exit 2 before ffmpeg discovery, got {rc2}")

    def test_p2_1_silent_video_cannot_be_forced_measured_by_manual_override(self) -> None:
        """P2-1: M6 and E5 must remain untested/None on silent videos even when --manual supplies M6/E5."""
        frames, fps, _audio = video_io.SyntheticVideoFactory.generate_preset_data("puppet_2fps", width=160, height=90)
        adapter = video_io.SyntheticFrameStreamAdapter(
            frames,
            width=160,
            height=90,
            fps=fps,
            audio=None,
            name="synthetic://puppet_2fps_silent.mp4",
        )
        probe = video_probe.probe_video(adapter, genre="action", hit_feel="on", generate_sheets=False)
        self.assertFalse(probe["track_a"]["audio"]["has_audio"])
        scored = video_scorer.score_video_probe(
            probe,
            genre="action",
            hit_feel="on",
            manual_overrides={"M6": 5.0, "E5": 5.0},
        )
        m6 = scored["dynamic_scorecard"]["metrics"]["M6"]
        e5 = scored["hit_feel_scorecard"]["items"]["E5"]
        self.assertEqual(m6["status"], "untested")
        self.assertIsNone(m6["score"])
        self.assertEqual(e5["status"], "untested")
        self.assertIsNone(e5["score"])
        ignored = scored.get("ignored_manual_overrides") or []
        self.assertTrue(any(item.get("key") == "M6" for item in ignored))
        self.assertTrue(any(item.get("key") == "E5" for item in ignored))

    def test_r3_p1_2_explicit_null_and_invalid_obs_never_score_full(self) -> None:
        """R3-P1: explicit null / bool / NaN / inf / str observations are untested; all-null core visuals exit 2."""
        import math as _math

        def _probe_with(mutate):
            adapter = video_io.SyntheticVideoFactory.build_memory_adapter("smooth_action", width=160, height=90)
            probe = json.loads(json.dumps(video_probe.probe_video(adapter, genre="action", generate_sheets=False)))
            mutate(probe["track_a"])
            return probe

        def _m4(scored):
            m4 = scored["dynamic_scorecard"]["metrics"]["M4"]
            return m4["score"], m4["status"]

        # 1) omitted static_area_ratio -> M4 untested, no art_static_area_ratio backfill
        omitted = video_scorer.score_video_probe(
            _probe_with(lambda ta: ta.pop("static_area_ratio", None)), genre="action"
        )
        self.assertEqual(_m4(omitted), (None, "untested"))
        self.assertNotIn("art_static_area_ratio", omitted["evidence_patch"]["metrics"])
        a4_omitted = omitted["evidence_patch"]["dimension_evidence"]["D11A"]["A4"]
        self.assertIsNone(a4_omitted["suggested_score"])
        self.assertIsNone(a4_omitted["static_area_ratio"])
        self.assertEqual(a4_omitted["evidence_level"], "E0")
        self.assertFalse(a4_omitted["a4_cap_triggered"])

        # 2) explicit null -> identical to omitted (never 5.0/measured, never A4 5.0)
        nulled = video_scorer.score_video_probe(
            _probe_with(lambda ta: ta.__setitem__("static_area_ratio", None)), genre="action"
        )
        self.assertEqual(_m4(nulled), (None, "untested"))
        self.assertNotIn("art_static_area_ratio", nulled["evidence_patch"]["metrics"])
        a4_nulled = nulled["evidence_patch"]["dimension_evidence"]["D11A"]["A4"]
        self.assertIsNone(a4_nulled["suggested_score"])
        self.assertIsNone(a4_nulled["static_area_ratio"])
        self.assertEqual(a4_nulled["evidence_level"], "E0")

        # 3) genuine measured 0.0 -> valid, M4 5.0 / measured
        zeroed = video_scorer.score_video_probe(
            _probe_with(lambda ta: ta.__setitem__("static_area_ratio", 0.0)), genre="action"
        )
        self.assertEqual(_m4(zeroed), (5.0, "measured"))
        self.assertEqual(zeroed["evidence_patch"]["metrics"]["art_static_area_ratio"]["value"], 0.0)
        a4_zeroed = zeroed["evidence_patch"]["dimension_evidence"]["D11A"]["A4"]
        self.assertEqual(a4_zeroed["static_area_ratio"], 0.0)
        self.assertEqual(a4_zeroed["evidence_level"], "E3")
        self.assertEqual(a4_zeroed["suggested_score"], 5.0)

        # 4) bool / NaN / inf / str are invalid observations -> untested, never 5.0
        for bad in (True, _math.nan, _math.inf, "0.1"):
            scored_bad = video_scorer.score_video_probe(
                _probe_with(lambda ta, v=bad: ta.__setitem__("static_area_ratio", v)), genre="action"
            )
            self.assertEqual(_m4(scored_bad), (None, "untested"), f"bad obs {bad!r} must be untested")
            self.assertNotIn("art_static_area_ratio", scored_bad["evidence_patch"]["metrics"])
            a4_bad = scored_bad["evidence_patch"]["dimension_evidence"]["D11A"]["A4"]
            self.assertIsNone(a4_bad["static_area_ratio"], f"bad obs {bad!r} must yield A4 static None")
            self.assertEqual(a4_bad["evidence_level"], "E0")

        # 5) all core visual observations null (fps/frame_count/audio kept) -> InvalidProbeInputError exit 2 + CLI 2
        def _null_all(ta):
            for key in video_scorer._CORE_VISUAL_OBS_KEYS:
                ta[key] = None

        with self.assertRaises(video_scorer.InvalidProbeInputError) as ctx:
            video_scorer.score_video_probe(_probe_with(_null_all), genre="action")
        self.assertEqual(getattr(ctx.exception, "exit_code", None), 2)

        with tempfile.TemporaryDirectory() as tmp:
            p_file = Path(tmp) / "null_probe.json"
            with p_file.open("w", encoding="utf-8", newline="\n") as fh:
                json.dump(_probe_with(_null_all), fh)
            self.assertEqual(cli.main(["video-score", str(p_file)]), 2)
            self.assertEqual(cli.main(["video-score", str(p_file), "--require-pass"]), 2)

    def test_p2_2_ffmpeg_discovery_filters_by_codec_capability_and_distinguishes_exit_3(self) -> None:
        """P2-2: resolve_ffmpeg must skip builds missing required encoder/decoder and raise exit_code=3 when none qualify."""
        with tempfile.TemporaryDirectory() as tmp:
            pw_root = Path(tmp) / "ms-playwright"
            ff_bad = pw_root / "ffmpeg-1013" / "ffmpeg-win64.exe"
            ff_good = pw_root / "ffmpeg-1010" / "ffmpeg-win64.exe"
            ff_bad.parent.mkdir(parents=True)
            ff_good.parent.mkdir(parents=True)
            ff_bad.write_bytes(b"bad")
            ff_good.write_bytes(b"good")

            caps_map = {
                str(ff_bad.resolve()): {"encoders": {"libvpx"}, "decoders": {"vp8"}},
                str(ff_good.resolve()): {"encoders": {"libx264", "mpeg4"}, "decoders": {"h264"}},
            }

            def _fake_probe(bin_path: str):
                return caps_map.get(str(Path(bin_path).resolve()))

            with mock.patch("playtest_eval.video_io._probe_ffmpeg_codecs", side_effect=_fake_probe):
                chosen = video_io.resolve_ffmpeg(
                    env={"PATH": ""},
                    search_paths=[pw_root],
                    allow_imageio=False,
                    require_encoder="libx264",
                )
                self.assertEqual(Path(chosen).resolve(), ff_good.resolve())

                with self.assertRaises(video_io.FfmpegNotFoundError) as ctx:
                    video_io.resolve_ffmpeg(
                        env={"PATH": ""},
                        search_paths=[pw_root],
                        allow_imageio=False,
                        require_encoder="libx265_nonexistent",
                    )
                self.assertEqual(ctx.exception.exit_code, 3)

    def test_p2_4_hitstop_budget_declaration_exempts_single_but_keeps_rolling_limit(self) -> None:
        """P2-4: Declared hitstop budget exempts single-hit >120ms up to budget, but NEVER exempts rolling >300ms/s."""
        adapter = video_io.SyntheticVideoFactory.build_memory_adapter("hitfeel_combat", width=160, height=90)
        base_probe = video_probe.probe_video(adapter, genre="action", hit_feel="on", generate_sheets=False)

        # Case A: Single hitstop 150ms > 120ms, rolling 150ms/s <= 300ms/s, NO budget declaration -> VF-HITSTOP-EXCEED
        p_single = copy.deepcopy(base_probe)
        p_single["track_b"]["max_hitstop_ms"] = 150.0
        p_single["track_b"]["hitstop_rolling_max_ms_per_s"] = 150.0
        s_no_decl = video_scorer.score_video_probe(p_single, genre="action", hit_feel="on")
        self.assertTrue(any(d["code"] == "VF-HITSTOP-EXCEED" for d in s_no_decl["findings_drafts"]))

        # Case B: Same probe WITH traceable budget declaration (160ms + reason) -> exempted
        s_with_decl = video_scorer.score_video_probe(
            p_single,
            genre="action",
            hit_feel="on",
            manual_overrides={
                "hitstop_budget_declared": True,
                "hitstop_budget_ms": 160.0,
                "hitstop_budget_reason": "Boss 终结技设计顿帧预算 160ms",
            },
        )
        self.assertFalse(any(d["code"] == "VF-HITSTOP-EXCEED" for d in s_with_decl["findings_drafts"]))

        # Case C: Rolling 360ms/s > 300ms/s EVEN WITH budget declaration -> STILL triggers VF-HITSTOP-EXCEED
        p_roll = copy.deepcopy(base_probe)
        p_roll["track_b"]["max_hitstop_ms"] = 150.0
        p_roll["track_b"]["hitstop_rolling_max_ms_per_s"] = 360.0
        s_roll = video_scorer.score_video_probe(
            p_roll,
            genre="action",
            hit_feel="on",
            manual_overrides={
                "hitstop_budget_declared": True,
                "hitstop_budget_ms": 180.0,
                "hitstop_budget_reason": "Boss 终结技设计顿帧预算",
            },
        )
        self.assertTrue(any(d["code"] == "VF-HITSTOP-EXCEED" for d in s_roll["findings_drafts"]))

    def test_r2_p2_4_hitstop_budget_exemption_requires_all_three_elements(self) -> None:
        """R2-P2-4: single-hit >120ms exemption requires ALL THREE of strict-bool declared=True + explicit positive finite budget_ms + non-empty reason; no rolling-cap auto-fill."""
        adapter = video_io.SyntheticVideoFactory.build_memory_adapter("hitfeel_combat", width=160, height=90)
        base_probe = video_probe.probe_video(adapter, genre="action", hit_feel="on", generate_sheets=False)

        p_single = copy.deepcopy(base_probe)
        p_single["track_b"]["max_hitstop_ms"] = 150.0
        p_single["track_b"]["hitstop_rolling_max_ms_per_s"] = 150.0

        # Invalid combo 1: declared=False + budget_ms=180 + reason -> must STILL trigger VF-HITSTOP-EXCEED
        s_bad1 = video_scorer.score_video_probe(
            p_single,
            genre="action",
            hit_feel="on",
            manual_overrides={
                "hitstop_budget_declared": False,
                "hitstop_budget_ms": 180.0,
                "hitstop_budget_reason": "未正式声明的设计预算",
            },
        )
        self.assertTrue(
            any(d["code"] == "VF-HITSTOP-EXCEED" for d in s_bad1["findings_drafts"]),
            "declared=False must never exempt the 150ms single-hit redline",
        )

        # Invalid combo 2: declared=True + reason but NO explicit budget_ms -> must STILL trigger (no 300ms auto-fill)
        s_bad2 = video_scorer.score_video_probe(
            p_single,
            genre="action",
            hit_feel="on",
            manual_overrides={
                "hitstop_budget_declared": True,
                "hitstop_budget_reason": "只有理由、缺少显式预算毫秒数",
            },
        )
        self.assertTrue(
            any(d["code"] == "VF-HITSTOP-EXCEED" for d in s_bad2["findings_drafts"]),
            "missing explicit hitstop_budget_ms must never be auto-filled from the rolling cap",
        )

        # Invalid combo 3: non-bool truthy declared ("yes") -> must STILL trigger
        s_bad3 = video_scorer.score_video_probe(
            p_single,
            genre="action",
            hit_feel="on",
            manual_overrides={
                "hitstop_budget_declared": "yes",
                "hitstop_budget_ms": 180.0,
                "hitstop_budget_reason": "非严格布尔声明",
            },
        )
        self.assertTrue(
            any(d["code"] == "VF-HITSTOP-EXCEED" for d in s_bad3["findings_drafts"]),
            "non-bool hitstop_budget_declared must never exempt the single-hit redline",
        )

        # Valid control: all three elements present -> single hit exempted (rolling still guarded separately)
        s_ok = video_scorer.score_video_probe(
            p_single,
            genre="action",
            hit_feel="on",
            manual_overrides={
                "hitstop_budget_declared": True,
                "hitstop_budget_ms": 160.0,
                "hitstop_budget_reason": "Boss 终结技设计顿帧预算 160ms",
            },
        )
        self.assertFalse(any(d["code"] == "VF-HITSTOP-EXCEED" for d in s_ok["findings_drafts"]))

    def test_r2_p1_2_partial_probe_without_visual_observations_never_defaults_to_pass(self) -> None:
        """R2-P1-2: fps/frame_count/audio-only probe must exit 2 (never M1=5.0/M4=5.0/passed=true); partially missing dims -> honest untested/None."""
        partial = {"fps": 60, "frame_count": 60, "track_a": {"audio": {"has_audio": False}}}
        with self.assertRaises(video_io.VideoIOError) as ctx:
            video_scorer.score_video_probe(partial)
        self.assertEqual(ctx.exception.exit_code, 2)

        with tempfile.TemporaryDirectory() as tmp:
            p_file = Path(tmp) / "partial_probe.json"
            with p_file.open("w", encoding="utf-8", newline="\n") as fh:
                json.dump(partial, fh)
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = cli.main(["video-score", str(p_file)])
            self.assertEqual(rc, 2, "video-score on audio-only probe must exit 2")
            self.assertNotIn('"passed": true', buf.getvalue())
            self.assertNotIn('"M1"', buf.getvalue())
            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc2 = cli.main(["video-score", str(p_file), "--require-pass"])
            self.assertEqual(rc2, 2, "video-score --require-pass on audio-only probe must exit 2")

        # Partial visual observations: missing M4 static_area_ratio -> M4 honestly untested/None (never default 5.0)
        probe_no_m4 = {
            "fps": 60,
            "frame_count": 60,
            "track_a": {
                "freeze_run_max_ms": 0.0,
                "effective_fps": 45.0,
                "black_frame_count": 0,
                "motion_smoothness": 0.6,
                "stepped_anim_ratio": 0.1,
                "flashes_per_sec_max": 0,
                "overexposed_area_p95": 0.0,
                "hud_edge_stability": 0.99,
                "camera_jitter_score": 0.98,
                "audio": {"has_audio": False},
            },
        }
        scored = video_scorer.score_video_probe(probe_no_m4, genre="action")
        m4 = scored["dynamic_scorecard"]["metrics"]["M4"]
        self.assertEqual(m4["status"], "untested")
        self.assertIsNone(m4["score"], "missing static_area_ratio must never default M4 to 5.0")
        self.assertIn("M4", scored["dynamic_scorecard"]["untested_metrics"])
        for key in ("M1", "M2", "M3", "M5"):
            self.assertEqual(
                scored["dynamic_scorecard"]["metrics"][key]["status"],
                "measured",
                f"{key} should stay measured when its own observations exist",
            )
        self.assertIsNotNone(scored["dynamic_scorecard"]["weighted_score"])

        # Missing M1 freeze/black observations -> M1 untested/None as well
        probe_no_m1 = copy.deepcopy(probe_no_m4)
        probe_no_m1["track_a"]["static_area_ratio"] = 0.2
        for k in ("freeze_run_max_ms", "max_freeze_sec", "effective_fps", "black_frame_count"):
            probe_no_m1["track_a"].pop(k, None)
        scored_no_m1 = video_scorer.score_video_probe(probe_no_m1, genre="action")
        m1 = scored_no_m1["dynamic_scorecard"]["metrics"]["M1"]
        self.assertEqual(m1["status"], "untested")
        self.assertIsNone(m1["score"], "missing freeze/black observations must never default M1 to 5.0")

    def test_r2_b1_same_source_status_conflict_closed_vs_active_is_order_independent(self) -> None:
        """R2-B1: same source+code VF-WCAG-FLASH with closed vs active must merge conservatively (active wins) in BOTH orders; only fully-resolved closures pass."""
        flash_adapter = video_io.SyntheticVideoFactory.build_memory_adapter("flash_overexpose", width=160, height=90)
        flash_probe = video_probe.probe_video(flash_adapter, genre="action", generate_sheets=False)
        flash_score = video_scorer.score_video_probe(flash_probe, genre="action")
        self.assertTrue(any(d["code"] == "VF-WCAG-FLASH" for d in flash_score["findings_drafts"]))

        smooth_adapter = video_io.SyntheticVideoFactory.build_memory_adapter("smooth_action", width=160, height=90)
        smooth_probe = video_probe.probe_video(smooth_adapter, genre="action", generate_sheets=False)
        smooth_score = video_scorer.score_video_probe(
            smooth_probe, genre="action", manual_overrides={"accessibility_settings": True}
        )
        self.assertTrue(smooth_score["passed"])

        metrics, evidence, calibration, steam_ev = _full_passing_s2_inputs()
        s2_cfg = {"genre": "action", "round": "r10", "gate": {"platform_profile": "steam_release"}}

        def _variant(status: str, **extra):
            doc = copy.deepcopy(flash_score)
            for coll in (doc.get("findings_drafts") or [], doc.get("blocking_redlines") or []):
                for d in coll:
                    d["status"] = status
                    d.update(extra)
            return doc

        closed_variant = _variant("closed")
        active_variant = _variant("active")
        resolved_variant = _variant(
            "closed",
            resolved_by="QA-Lead",
            resolution_evidence="fix#123 复测通过（显式解决记录）",
        )

        def _build_merged(primary_vid, review_findings):
            primary = scorer.score_evaluation(
                metrics,
                config={"genre": "action", "round": "r10"},
                anchors={},
                evidence=evidence,
                calibration=calibration,
                video_eval=primary_vid,
            )
            review_dims = {
                d: {"score": primary["dimensions"][d]["effective_score"], "citation": f"rev#{d}", "reason": "一致"}
                for d in primary["dimensions"]
            }
            review_dims["D11A"]["subanchors"] = self_test._subanchors(4.8)
            review_doc = {"round": "r10", "dimensions": review_dims}
            if review_findings is not None:
                review_doc["video_findings"] = review_findings
            return review.merge_review(
                primary, review_doc, config={"genre": "action", "round": "r10"}, calibration=calibration
            )

        def _review_side_entries(vid_doc):
            entries = []
            for d in vid_doc.get("findings_drafts") or []:
                e = copy.deepcopy(d)
                e["source_video"] = vid_doc.get("source_video") or ""
                e["round"] = "r10"
                entries.append(e)
            return entries

        def _run_gate(merged):
            return gate.evaluate_gate(
                metrics,
                merged,
                config=s2_cfg,
                evidence=evidence,
                calibration=calibration,
                steam_evidence=steam_ev,
                video_eval=smooth_score,
            )

        def _assert_blocked(merged, label, expect_conflict=True):
            vf = [
                x
                for x in (merged.get("video_findings") or [])
                if str(x.get("code") or x.get("id") or "") == "VF-WCAG-FLASH"
            ]
            self.assertTrue(vf, f"{label}: VF-WCAG-FLASH lost during merge")
            if expect_conflict:
                self.assertEqual(
                    str(vf[0].get("status") or "").strip().lower(),
                    "active",
                    f"{label}: closed entry swallowed the active one (order-sensitive merge)",
                )
                self.assertTrue(vf[0].get("status_conflict"), f"{label}: status_conflict marker missing")
            gate_res = _run_gate(merged)
            self.assertEqual(gate_res["status"], "fail", f"{label}: gate must fail on unresolved conflict")
            p0_chk = next(c for c in gate_res["checks"] if c["id"] == "active_p0_or_blocking_bug")
            self.assertEqual(p0_chk["status"], "fail")
            self.assertIn("VF-WCAG-FLASH", p0_chk["detail"])
            return merged

        # Order 1: primary closed + review active -> active must survive
        merged_1 = _assert_blocked(_build_merged(closed_variant, _review_side_entries(active_variant)), "order1(closed+active)")
        # Order 2: primary active + review closed -> active must survive
        merged_2 = _assert_blocked(_build_merged(active_variant, _review_side_entries(closed_variant)), "order2(active+closed)")
        # Order 3 (unverified closure, no active dissent): closed without resolution record still blocks at gate
        merged_3 = _assert_blocked(
            _build_merged(closed_variant, None), "order3(closed w/o resolution evidence)", expect_conflict=False
        )

        # Control: BOTH sides explicitly resolved (resolved_by + resolution_evidence, no active) -> pass
        merged_ok = _build_merged(resolved_variant, _review_side_entries(resolved_variant))
        vf_ok = [
            x
            for x in (merged_ok.get("video_findings") or [])
            if str(x.get("code") or x.get("id") or "") == "VF-WCAG-FLASH"
        ]
        self.assertTrue(vf_ok)
        self.assertEqual(str(vf_ok[0].get("status") or "").strip().lower(), "closed")
        gate_ok = _run_gate(merged_ok)
        self.assertEqual(gate_ok["status"], "pass", f"fully-resolved control must pass: {gate_ok['blocking_reasons']}")

        # End-to-end CLI: both conflict orders -> exit 2; fully-resolved control -> exit 0
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            payloads = {
                "metrics.json": metrics,
                "merged_1.json": merged_1,
                "merged_2.json": merged_2,
                "merged_ok.json": merged_ok,
                "cfg.json": s2_cfg,
                "ev.json": evidence,
                "cal.json": calibration,
                "steam.json": steam_ev,
                "smooth_vid.json": smooth_score,
            }
            for name, obj in payloads.items():
                with (td / name).open("w", encoding="utf-8", newline="\n") as fh:
                    json.dump(obj, fh)
            for merged_name, expected_rc in (("merged_1.json", 2), ("merged_2.json", 2), ("merged_ok.json", 0)):
                rc = cli.main(
                    [
                        "gate", str(td / "metrics.json"), str(td / merged_name),
                        "--config", str(td / "cfg.json"),
                        "--evidence", str(td / "ev.json"),
                        "--calibration", str(td / "cal.json"),
                        "--steam-evidence", str(td / "steam.json"),
                        "--video", str(td / "smooth_vid.json"),
                        "--require-pass",
                    ]
                )
                self.assertEqual(rc, expected_rc, f"CLI gate --require-pass on {merged_name} returned {rc}")


if __name__ == "__main__":
    unittest.main()
