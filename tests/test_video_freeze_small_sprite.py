#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""V11-FIX-3: small-sprite motion must not be misread as a frozen frame.

Real-world evidence (2026-12-06 Web recording, 1280x720 @ 60fps): a 30px sprite moving
continuously on a static background changed only ~10 analysis pixels per frame (d > 18 at
160x90). The old freeze rule required >= 0.3% of ROI pixels (~35 px) to change, so the
probe reported ~1s freezes and a blocking VF-FREEZE-BLACK (B) on a perfectly live game.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from playtest_eval import video_io  # noqa: E402
from playtest_eval import video_probe  # noqa: E402
from playtest_eval import video_scorer  # noqa: E402

W, H, FPS, N = 160, 90, 60.0, 120


def _static_background() -> bytearray:
    buf = bytearray(W * H * 3)
    for y in range(H):
        for x in range(W):
            i = (y * W + x) * 3
            buf[i] = 30 + (x * 40) // W
            buf[i + 1] = 40 + (y * 30) // H
            buf[i + 2] = 60
    return buf


def _put_sprite(buf: bytearray, x0: int, y0: int, size: int = 3) -> None:
    for y in range(y0, y0 + size):
        for x in range(x0, x0 + size):
            i = (y * W + x) * 3
            buf[i], buf[i + 1], buf[i + 2] = 240, 220, 60


def _adapter(frames) -> video_io.SyntheticFrameStreamAdapter:
    return video_io.SyntheticFrameStreamAdapter(frames=frames, width=W, height=H, fps=FPS, name="synthetic://small-sprite")


def _small_sprite_frames():
    base = bytes(_static_background())
    frames = []
    for f in range(N):
        buf = bytearray(base)
        _put_sprite(buf, 30 + f // 1 % 100, 45)
        frames.append(bytes(buf))
    return frames


def _frozen_frames():
    buf = bytearray(_static_background())
    _put_sprite(buf, 70, 45)
    return [bytes(buf)] * N


def _codec_noise_frames():
    """Static picture with low-amplitude (<= 6 luma) speckle, like lossy re-encode noise."""
    base = _static_background()
    _put_sprite(base, 70, 45)
    frames = []
    for f in range(N):
        buf = bytearray(base)
        for k in range(40):
            px = (k * 37 + f * 11) % (W * H)
            i = px * 3
            for c in range(3):
                buf[i + c] = min(255, buf[i + c] + 6)
        frames.append(bytes(buf))
    return frames


class TestSmallSpriteFreeze(unittest.TestCase):
    def test_small_sprite_continuous_motion_is_not_a_freeze(self) -> None:
        probe = video_probe.probe_video(_adapter(_small_sprite_frames()), genre="action", generate_sheets=False)
        ta = probe["track_a"]
        self.assertLess(ta["max_freeze_sec"], 0.15, f"small sprite misread as freeze: {ta['max_freeze_sec']}s")
        self.assertGreaterEqual(ta["effective_fps"], 50.0)

    def test_small_sprite_does_not_emit_blocking_freeze_redline(self) -> None:
        probe = video_probe.probe_video(_adapter(_small_sprite_frames()), genre="action", generate_sheets=False)
        scored = video_scorer.score_video_probe(probe, genre="action")
        self.assertFalse(any(d["code"] == "VF-FREEZE-BLACK" for d in scored["findings_drafts"]))

    def test_truly_frozen_frames_still_detected(self) -> None:
        probe = video_probe.probe_video(_adapter(_frozen_frames()), genre="action", generate_sheets=False)
        self.assertGreaterEqual(probe["track_a"]["max_freeze_sec"], 1.9)

    def test_low_amplitude_codec_noise_is_still_a_freeze(self) -> None:
        probe = video_probe.probe_video(_adapter(_codec_noise_frames()), genre="action", generate_sheets=False)
        self.assertGreaterEqual(probe["track_a"]["max_freeze_sec"], 1.9)


class TestFreezeThresholdSingleSource(unittest.TestCase):
    """Probe thresholds must match configs/video-eval.yaml, its skill copy and the rules JSON."""

    KEYS = ("freeze_diff_max", "freeze_changed_ratio_max", "freeze_min_changed_pixels")

    def _redlines(self, path: Path) -> dict:
        data = json.loads(path.read_text(encoding="utf-8"))
        stack = [data]
        while stack:
            node = stack.pop()
            if isinstance(node, dict):
                if "safety_redlines" in node and "freeze_diff_max" in node["safety_redlines"]:
                    return node["safety_redlines"]
                stack.extend(node.values())
            elif isinstance(node, list):
                stack.extend(node)
        self.fail(f"safety_redlines not found in {path}")

    def test_probe_constants_match_every_config_copy(self) -> None:
        expected = {
            "freeze_diff_max": video_probe.FREEZE_DIFF_MAX,
            "freeze_changed_ratio_max": video_probe.FREEZE_CHANGED_RATIO_MAX,
            "freeze_min_changed_pixels": video_probe.FREEZE_MIN_CHANGED_PIXELS,
        }
        for rel in (
            "configs/video-eval.yaml",
            "skills/game-playtest-eval/configs/video-eval.yaml",
            "data/playtest-rules.v1.2.json",
        ):
            red = self._redlines(REPO_ROOT / rel)
            for key in self.KEYS:
                self.assertIn(key, red, f"{rel} missing {key}")
                self.assertEqual(red[key], expected[key], f"{rel} {key} drifted from video_probe")


if __name__ == "__main__":
    unittest.main()
