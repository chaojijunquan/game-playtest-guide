#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Single-pass O(1)-memory dual-track video forensic probe engine (Seam 2: VideoAnalyzer).

Pure Python 3.9+ standard library (zero numpy / Pillow / OpenCV / imageio dependencies):
- Track A: Cross-genre dynamic metrics (M1-M6 inputs: freeze/black frames, effective step rate,
  VFX bursts & WCAG 2.3.1 flash safety, 16x9 spatial static heatmap, camera/HUD stability, PCM audio).
- Track B: Action/combat hit-feel frame forensics (E1-E8 candidates: bright flash spikes,
  alignment-compensated hitstop runs, 1D projection cross-correlation camera shake,
  post-hitstop knockback displacement, and mono PCM audio-visual sync offset).
- Artifacts: Exports video-probe.json, timeline.csv, events.json, events.md, and native ffmpeg
  contact sheets (sheet_*.png + sidecar JSON) around critical anomalies / hit anchors.
"""

from __future__ import annotations

from array import array
import csv
import json
import math
from pathlib import Path
from typing import Any, Dict, Iterator, List, Mapping, Optional, Sequence, Tuple, Union

from playtest_eval import schema
from playtest_eval import video_io

# C-level sum-of-squares on 3.12+ (math.sumprod) avoids boxing every PCM sample;
# CPython 3.9-3.11 fall back to the generator expression.
_MATH_SUMPROD = getattr(math, "sumprod", None)


def _sum_squares(sub: Any) -> float:
    if _MATH_SUMPROD is not None:
        return float(_MATH_SUMPROD(sub, sub))
    return float(sum(x * x for x in sub))



SCHEMA_VERSION: str = "1.1"
GRID_COLS: int = 16
GRID_ROWS: int = 9
GRID_CELLS: int = GRID_COLS * GRID_ROWS

# Exact Rec.601 integer luma lookup tables (0.299 R + 0.587 G + 0.114 B)
_R_LUT: Tuple[int, ...] = tuple(int(round(0.299 * i)) for i in range(256))
_G_LUT: Tuple[int, ...] = tuple(int(round(0.587 * i)) for i in range(256))
_B_LUT: Tuple[int, ...] = tuple(int(round(0.114 * i)) for i in range(256))


def _percentile(values: Sequence[float], q: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    if len(ordered) == 1:
        return float(ordered[0])
    pos = max(0.0, min(1.0, q)) * float(len(ordered) - 1)
    lo = int(math.floor(pos))
    hi = min(len(ordered) - 1, lo + 1)
    frac = pos - float(lo)
    return float(ordered[lo]) * (1.0 - frac) + float(ordered[hi]) * frac


def _median(values: Sequence[float]) -> float:
    return _percentile(values, 0.5)


def _percentile_bounded(
    values: Sequence[float],
    q: float,
    *,
    lo: float = 0.0,
    hi: float = 1.0,
    bins: int = 2000,
    skip_le: Optional[float] = None,
) -> float:
    """Exact percentile for short series (<=4096), O(1)-memory histogram percentile for long streams."""
    n_total = len(values)
    if n_total == 0:
        return 0.0
    if n_total <= 4096:
        if skip_le is not None:
            filt = [float(v) for v in values if v > skip_le]
        else:
            filt = [float(v) for v in values]
        return _percentile(filt, q)
    hist = array("I", [0]) * (bins + 1)
    span = max(1e-9, hi - lo)
    inv_span = float(bins) / span
    count = 0
    for v in values:
        if skip_le is not None and v <= skip_le:
            continue
        if v <= lo:
            b = 0
        elif v >= hi:
            b = bins
        else:
            b = int((v - lo) * inv_span + 0.5)
        hist[b] += 1
        count += 1
    if count == 0:
        return 0.0
    target = max(0.0, min(1.0, q)) * float(count - 1)
    acc = 0
    for b in range(bins + 1):
        acc += hist[b]
        if float(acc - 1) >= target:
            return lo + (float(b) / float(bins)) * span
    return hi


_FLAG_BLACK: int = 1
_FLAG_FREEZE: int = 2

_TIMELINE_CSV_FIELDS: List[str] = [
    "frame",
    "t",
    "luma_mean",
    "luma_p95",
    "raw_diff",
    "aligned_diff",
    "changed_ratio",
    "non_flash_diff",
    "bright_ratio",
    "overexposed_ratio",
    "vfx_ratio",
    "dx",
    "dy",
    "hud_diff",
    "audio_rms",
    "is_black",
    "is_freeze",
]


class _CompactTimeline:
    """Columnar typed-array frame timeline keeping 10-minute 60fps clips under ~2.2 MiB."""

    __slots__ = (
        "fps",
        "luma_mean",
        "luma_p95",
        "raw_diff",
        "aligned_diff",
        "changed_ratio",
        "non_flash_diff",
        "non_flash_changed",
        "bright_ratio",
        "overexposed_ratio",
        "vfx_ratio",
        "hud_diff",
        "motion_cx",
        "motion_cy",
        "audio_rms",
        "dx",
        "dy",
        "flags",
    )

    def __init__(self, fps: float) -> None:
        self.fps = float(fps)
        self.luma_mean = array("f")
        self.luma_p95 = array("f")
        self.raw_diff = array("f")
        self.aligned_diff = array("f")
        self.changed_ratio = array("f")
        self.non_flash_diff = array("f")
        self.non_flash_changed = array("f")
        self.bright_ratio = array("f")
        self.overexposed_ratio = array("f")
        self.vfx_ratio = array("f")
        self.hud_diff = array("f")
        self.motion_cx = array("f")
        self.motion_cy = array("f")
        self.audio_rms = array("f")
        self.dx = array("h")
        self.dy = array("h")
        self.flags = bytearray()

    def append(
        self,
        *,
        luma_mean: float,
        luma_p95: float,
        raw_diff: float,
        aligned_diff: float,
        changed_ratio: float,
        non_flash_diff: float,
        non_flash_changed: float,
        bright_ratio: float,
        overexposed_ratio: float,
        vfx_ratio: float,
        dx: int,
        dy: int,
        hud_diff: float,
        motion_cx: Optional[float],
        motion_cy: Optional[float],
        is_black: bool,
        is_freeze: bool,
    ) -> None:
        self.luma_mean.append(float(luma_mean))
        self.luma_p95.append(float(luma_p95))
        self.raw_diff.append(float(raw_diff))
        self.aligned_diff.append(float(aligned_diff))
        self.changed_ratio.append(float(changed_ratio))
        self.non_flash_diff.append(float(non_flash_diff))
        self.non_flash_changed.append(float(non_flash_changed))
        self.bright_ratio.append(float(bright_ratio))
        self.overexposed_ratio.append(float(overexposed_ratio))
        self.vfx_ratio.append(float(vfx_ratio))
        self.hud_diff.append(float(hud_diff))
        self.motion_cx.append(float("nan") if motion_cx is None else float(motion_cx))
        self.motion_cy.append(float("nan") if motion_cy is None else float(motion_cy))
        self.audio_rms.append(0.0)
        self.dx.append(max(-32767, min(32767, int(dx))))
        self.dy.append(max(-32767, min(32767, int(dy))))
        fl = (_FLAG_BLACK if is_black else 0) | (_FLAG_FREEZE if is_freeze else 0)
        self.flags.append(fl)

    def __len__(self) -> int:
        return len(self.flags)

    def is_black(self, idx: int) -> bool:
        return bool(self.flags[idx] & _FLAG_BLACK)

    def is_freeze(self, idx: int) -> bool:
        return bool(self.flags[idx] & _FLAG_FREEZE)

    def set_audio_rms(self, rms_seq: Sequence[float]) -> None:
        n = min(len(self.audio_rms), len(rms_seq))
        for idx in range(n):
            self.audio_rms[idx] = float(rms_seq[idx])

    def csv_row(self, idx: int) -> Tuple[Any, ...]:
        fl = self.flags[idx]
        inv_fps = 1.0 / max(1e-6, self.fps)
        return (
            idx,
            round(float(idx) * inv_fps, 4),
            round(self.luma_mean[idx], 3),
            round(self.luma_p95[idx], 2),
            round(self.raw_diff[idx], 4),
            round(self.aligned_diff[idx], 4),
            round(self.changed_ratio[idx], 5),
            round(self.non_flash_diff[idx], 4),
            round(self.bright_ratio[idx], 5),
            round(self.overexposed_ratio[idx], 5),
            round(self.vfx_ratio[idx], 5),
            int(self.dx[idx]),
            int(self.dy[idx]),
            round(self.hud_diff[idx], 4),
            round(self.audio_rms[idx], 5),
            bool(fl & _FLAG_BLACK),
            bool(fl & _FLAG_FREEZE),
        )

    def iter_csv_rows(self) -> Iterator[Tuple[Any, ...]]:
        for idx in range(len(self.flags)):
            yield self.csv_row(idx)


def _clamp(val: float, lo: float, hi: float) -> float:
    if val < lo:
        return lo
    if val > hi:
        return hi
    return val


def _resolve_hit_feel_mode(genre: str, hit_feel: str) -> Tuple[bool, str]:
    flag = (hit_feel or "auto").strip().lower()
    g = schema.normalize_genre(genre, default="action")
    if flag == "off":
        return False, "off"
    if flag == "on":
        return True, "full"
    try:
        modes = (schema.load_rules_json().get("hit_feel_eval") or {}).get("genre_modes") or {}
        mode = str(modes.get(g, "full"))
    except Exception:
        if g in ("action", "platformer", "shooter", "survival-crafting", "pvp-party"):
            mode = "full"
        elif g in ("card-rpg", "tower-defense"):
            mode = "turnbased_four_beat"
        else:
            mode = "not_applicable"
    if mode in ("not_applicable", "off"):
        return False, "not_applicable"
    return True, mode


def _parse_roi(
    roi: Optional[Union[str, Sequence[int]]],
    src_w: int,
    src_h: int,
    ana_w: int,
    ana_h: int,
    hud_border_ratio: float = 0.10,
) -> Tuple[int, int, int, int]:
    """Return analysis-space (x0, y0, x1, y1) main viewport box."""
    if roi is not None:
        if isinstance(roi, str):
            parts = [int(float(tok.strip())) for tok in roi.split(",") if tok.strip()]
        else:
            parts = [int(v) for v in roi]
        if len(parts) == 4:
            rx, ry, rw, rh = parts
            sx = float(ana_w) / float(max(1, src_w))
            sy = float(ana_h) / float(max(1, src_h))
            x0 = max(0, min(ana_w - 4, int(round(rx * sx))))
            y0 = max(0, min(ana_h - 4, int(round(ry * sy))))
            x1 = max(x0 + 4, min(ana_w, int(round((rx + rw) * sx))))
            y1 = max(y0 + 4, min(ana_h, int(round((ry + rh) * sy))))
            return x0, y0, x1, y1

    hud_y = max(2, int(round(ana_h * hud_border_ratio)))
    margin_x = max(2, int(round(ana_w * 0.08)))
    margin_b = max(2, int(round(ana_h * 0.06)))
    x0 = min(margin_x, ana_w // 4)
    x1 = max(x0 + 8, ana_w - x0)
    y0 = min(hud_y, ana_h // 3)
    y1 = max(y0 + 8, ana_h - margin_b)
    return x0, y0, x1, y1


def _shift_thresholds_for_width(ana_w: int) -> Tuple[float, float, float, float]:
    """Smoothly adapt 1D shift energy/improvement and alignment residual thresholds for ana_w >= 160."""
    if ana_w <= 160:
        return 1.5, 0.30, 0.14, 0.35
    # Smooth linear interpolation from 160px -> 320px (clamped at 320px+)
    t = _clamp((float(ana_w) - 160.0) / 160.0, 0.0, 1.0)
    min_energy = 1.5 - 1.25 * t       # 1.50 @160 -> 0.25 @320
    min_improve = 0.30 - 0.24 * t     # 0.30 @160 -> 0.06 @320
    min_ratio = 0.14 + 0.04 * t       # 0.14 @160 -> 0.18 @320 (stricter relative ratio at low energy)
    residual_min = 0.35 - 0.27 * t    # 0.35 @160 -> 0.08 @320
    return min_energy, min_improve, min_ratio, residual_min


def _estimate_shift_1d_axis(
    prev_proj: Sequence[float],
    curr_proj: Sequence[float],
    max_shift: int,
    *,
    min_energy: float = 1.5,
    min_improve: float = 0.30,
    min_improve_ratio: float = 0.14,
) -> Tuple[int, float, float]:
    """Find integer lag d where curr_proj[i] best matches prev_proj[i - d] via zero-mean SAD."""
    n = len(prev_proj)
    if n < 6 or len(curr_proj) != n:
        return 0, 0.0, 0.0

    # Zero-mean normalization suppresses global brightness/flash offsets
    p_mean = sum(prev_proj) / float(n)
    c_mean = sum(curr_proj) / float(n)
    p_zm = [v - p_mean for v in prev_proj]
    c_zm = [v - c_mean for v in curr_proj]

    # Measure structural texture variance; flat projections cannot yield reliable shift
    p_energy = sum(abs(v) for v in p_zm) / float(n)
    c_energy = sum(abs(v) for v in c_zm) / float(n)
    if p_energy < min_energy or c_energy < min_energy:
        return 0, 0.0, 0.0

    limit = min(max_shift, max(1, n // 4))
    sad_zero = sum(abs(c_zm[i] - p_zm[i]) for i in range(n)) / float(n)
    best_lag = 0
    best_sad = sad_zero

    for lag in range(-limit, limit + 1):
        if lag == 0:
            continue
        if lag > 0:
            start = lag
            end = n
        else:
            start = 0
            end = n + lag
        overlap = end - start
        if overlap < max(4, n // 2):
            continue
        total = 0.0
        for idx in range(start, end):
            diff = c_zm[idx] - p_zm[idx - lag]
            total += diff if diff >= 0.0 else -diff
        sad = total / float(overlap)
        if sad < best_sad - 1e-6 or (abs(sad - best_sad) <= 1e-6 and abs(lag) < abs(best_lag)):
            best_sad = sad
            best_lag = lag

    # Reject noise shifts when improvement over lag=0 is marginal
    improvement = sad_zero - best_sad
    if best_lag != 0 and improvement < max(min_improve, min_improve_ratio * sad_zero):
        return 0, sad_zero, sad_zero
    return best_lag, sad_zero, best_sad


def estimate_shift_1d(
    prev_col_proj: Sequence[float],
    curr_col_proj: Sequence[float],
    prev_row_proj: Sequence[float],
    curr_row_proj: Sequence[float],
    max_shift: int = 12,
    *,
    ana_w: int = 160,
) -> Tuple[int, int]:
    """Pure-stdlib 1D projection cross-correlation global shift estimator (replaces np.fft.fft2)."""
    min_energy, min_improve, min_ratio, _ = _shift_thresholds_for_width(ana_w)
    dx, _, _ = _estimate_shift_1d_axis(
        prev_col_proj,
        curr_col_proj,
        max_shift,
        min_energy=min_energy,
        min_improve=min_improve,
        min_improve_ratio=min_ratio,
    )
    dy, _, _ = _estimate_shift_1d_axis(
        prev_row_proj,
        curr_row_proj,
        max_shift,
        min_energy=min_energy,
        min_improve=min_improve,
        min_improve_ratio=min_ratio,
    )
    return dx, dy


def _extract_frame_features(
    rgb: bytes,
    width: int,
    height: int,
    roi_box: Tuple[int, int, int, int],
    gx_table: Sequence[int],
    gy_table: Sequence[int],
) -> Tuple[bytearray, float, float, float, float, float, List[float], List[float], List[float]]:
    """Single-pass extraction of luma buffer, histogram quantiles, VFX ratio, 1D projections, and 16x9 cells."""
    n_pix = width * height
    luma = bytearray(n_pix)
    hist = [0] * 256
    cell_sums = [0] * GRID_CELLS
    rx0, ry0, rx1, ry1 = roi_box
    roi_w = rx1 - rx0
    roi_h = ry1 - ry0
    row_sums = [0] * roi_h
    row_cnts = [0] * roi_h
    col_sums = [0] * roi_w
    col_cnts = [0] * roi_w

    r_lut = _R_LUT
    g_lut = _G_LUT
    b_lut = _B_LUT

    luma_sum = 0
    vfx_count = 0
    bright_count = 0
    overexp_count = 0

    idx = 0
    p = 0
    for y in range(height):
        gy_off = gy_table[y] * GRID_COLS
        in_ry = ry0 <= y < ry1
        r_acc = 0
        r_cnt = 0
        ry_idx = y - ry0
        for x in range(width):
            r = rgb[p]
            g = rgb[p + 1]
            b = rgb[p + 2]
            p += 3

            yv = r_lut[r] + g_lut[g] + b_lut[b]
            if yv > 255:
                yv = 255
            luma[idx] = yv
            idx += 1

            luma_sum += yv
            hist[yv] += 1
            if yv > 235:
                bright_count += 1
                if yv > 240:
                    overexp_count += 1

            # High-saturation bright VFX check: V >= 0.5 (mx >= 128) & S > 0.65 ((mx - mn)/mx > 0.65)
            mx = r if r >= g else g
            if b > mx:
                mx = b
            if mx >= 128:
                mn = r if r <= g else g
                if b < mn:
                    mn = b
                if (mx - mn) * 20 > mx * 13:
                    vfx_count += 1

            cell_sums[gy_off + gx_table[x]] += yv
            if in_ry and rx0 <= x < rx1:
                # Exclude transient impact-flash white pixels (Y > 225) from 1D shift projections
                # so hit-flashes do not corrupt background camera-shake correlation.
                if yv <= 225:
                    r_acc += yv
                    r_cnt += 1
                    cx_i = x - rx0
                    col_sums[cx_i] += yv
                    col_cnts[cx_i] += 1
        if in_ry:
            row_sums[ry_idx] = r_acc
            row_cnts[ry_idx] = r_cnt

    # O(256) exact p95 luminance from histogram
    p95_target = int(math.ceil(0.95 * float(n_pix)))
    cum = 0
    luma_p95 = 255.0
    for level in range(256):
        cum += hist[level]
        if cum >= p95_target:
            luma_p95 = float(level)
            break

    inv_n = 1.0 / float(max(1, n_pix))
    luma_mean = float(luma_sum) * inv_n
    bright_ratio = float(bright_count) * inv_n
    overexp_ratio = float(overexp_count) * inv_n
    vfx_ratio = float(vfx_count) * inv_n

    row_proj = [
        (float(row_sums[i]) / float(row_cnts[i])) if row_cnts[i] > 0 else luma_mean
        for i in range(roi_h)
    ]
    col_proj = [
        (float(col_sums[i]) / float(col_cnts[i])) if col_cnts[i] > 0 else luma_mean
        for i in range(roi_w)
    ]

    return (
        luma,
        luma_mean,
        luma_p95,
        bright_ratio,
        overexp_ratio,
        vfx_ratio,
        row_proj,
        col_proj,
        [float(v) for v in cell_sums],
    )


# Freeze (duplicate-frame) thresholds. Mirrored in configs/video-eval.yaml ->
# safety_redlines (and its skill copy / the rules JSON); a drift test keeps them equal.
FREEZE_DIFF_MAX: float = 0.8
FREEZE_CHANGED_RATIO_MAX: float = 0.003
# Absolute floor of changed ROI pixels (d > 18) at the 160x90 analysis baseline. A small
# sprite moving on a static background changes only ~6-15 pixels per frame, far below
# the 0.3% ratio, so the ratio alone misread live small-sprite games as frozen.
FREEZE_MIN_CHANGED_PIXELS: int = 4
_FREEZE_BASELINE_AREA: int = 160 * 90


def _min_changed_pixels_for(ana_w: int, ana_h: int) -> int:
    """Scale the absolute changed-pixel floor with the analysis area (never below 1)."""
    scaled = float(FREEZE_MIN_CHANGED_PIXELS) * float(ana_w * ana_h) / float(_FREEZE_BASELINE_AREA)
    return max(1, int(round(scaled)))


def _is_static_pair(comp: Mapping[str, Any], min_changed_px: int) -> bool:
    """True when two consecutive frames are effectively identical (a frozen/duplicate frame)."""
    return bool(
        comp["raw_diff"] < FREEZE_DIFF_MAX
        and comp["changed_ratio"] < FREEZE_CHANGED_RATIO_MAX
        and int(comp.get("changed_pixels", 0)) < min_changed_px
    )


def _compare_luma_frames(
    prev_luma: bytearray,
    curr_luma: bytearray,
    width: int,
    height: int,
    roi_box: Tuple[int, int, int, int],
    hud_h: int,
    cand_dx: int,
    cand_dy: int,
) -> Dict[str, Any]:
    """Compare consecutive luma frames with optional shift alignment and residual verification."""
    n_pix = width * height
    rx0, ry0, rx1, ry1 = roi_box

    total_raw = 0
    hud_raw = 0
    hud_pixels = hud_h * width
    roi_raw = 0
    roi_pixels = 0
    raw_changed_roi = 0
    raw_nf_sum = 0
    raw_nf_changed = 0
    raw_nf_pixels = 0
    cx_sum = 0.0
    cy_sum = 0.0
    c_cnt = 0

    for y in range(height):
        row_base = y * width
        in_hud = y < hud_h
        in_ry = ry0 <= y < ry1
        for x in range(width):
            i = row_base + x
            pv = prev_luma[i]
            cv = curr_luma[i]
            d = cv - pv
            if d < 0:
                d = -d
            total_raw += d
            if in_hud:
                hud_raw += d
            if in_ry and rx0 <= x < rx1:
                roi_raw += d
                roi_pixels += 1
                if d > 18:
                    raw_changed_roi += 1
                    cx_sum += float(x)
                    cy_sum += float(y)
                    c_cnt += 1
                if pv <= 230 and cv <= 230:
                    raw_nf_sum += d
                    raw_nf_pixels += 1
                    if d > 18:
                        raw_nf_changed += 1

    raw_diff = float(total_raw) / float(max(1, n_pix))
    hud_diff = float(hud_raw) / float(max(1, hud_pixels))
    roi_raw_diff = float(roi_raw) / float(max(1, roi_pixels))

    final_dx = 0
    final_dy = 0
    aligned_diff = roi_raw_diff
    changed_ratio = float(raw_changed_roi) / float(max(1, roi_pixels))
    changed_pixels = raw_changed_roi
    nf_diff = float(raw_nf_sum) / float(max(1, raw_nf_pixels))
    nf_changed = float(raw_nf_changed) / float(max(1, raw_nf_pixels))
    motion_cx: Optional[float] = (cx_sum / float(c_cnt)) if c_cnt >= 6 else None
    motion_cy: Optional[float] = (cy_sum / float(c_cnt)) if c_cnt >= 6 else None

    if cand_dx != 0 or cand_dy != 0:
        al_sum = 0
        al_cnt = 0
        al_changed = 0
        al_nf_sum = 0
        al_nf_changed = 0
        al_nf_cnt = 0
        acx_sum = 0.0
        acy_sum = 0.0
        ac_cnt = 0

        y_start = max(ry0, ry0 + cand_dy)
        y_end = min(ry1, ry1 + cand_dy)
        x_start = max(rx0, rx0 + cand_dx)
        x_end = min(rx1, rx1 + cand_dx)
        for y in range(y_start, y_end):
            curr_base = y * width
            prev_base = (y - cand_dy) * width
            for x in range(x_start, x_end):
                cv = curr_luma[curr_base + x]
                pv = prev_luma[prev_base + (x - cand_dx)]
                d = cv - pv
                if d < 0:
                    d = -d
                al_sum += d
                al_cnt += 1
                if d > 18:
                    al_changed += 1
                    acx_sum += float(x)
                    acy_sum += float(y)
                    ac_cnt += 1
                if pv <= 230 and cv <= 230:
                    al_nf_sum += d
                    al_nf_cnt += 1
                    if d > 18:
                        al_nf_changed += 1

        if al_cnt >= max(16, roi_pixels // 2):
            cand_al_diff = float(al_sum) / float(al_cnt)
            cand_al_nf = float(al_nf_sum) / float(max(1, al_nf_cnt))
            # Alignment Residual Gate: accept global shift if shifting genuinely reduces
            # either full ROI residual or non-flash background residual.
            _, _, _, res_abs_min = _shift_thresholds_for_width(width)
            full_improved = cand_al_diff < roi_raw_diff * 0.88 and (roi_raw_diff - cand_al_diff) >= res_abs_min
            nf_improved = cand_al_nf < nf_diff * 0.85 and (nf_diff - cand_al_nf) >= res_abs_min
            if full_improved or nf_improved:
                final_dx = cand_dx
                final_dy = cand_dy
                aligned_diff = cand_al_diff
                changed_ratio = float(al_changed) / float(al_cnt)
                changed_pixels = al_changed
                nf_diff = cand_al_nf
                nf_changed = float(al_nf_changed) / float(max(1, al_nf_cnt))
                motion_cx = (acx_sum / float(ac_cnt)) if ac_cnt >= 6 else None
                motion_cy = (acy_sum / float(ac_cnt)) if ac_cnt >= 6 else None

    return {
        "raw_diff": raw_diff,
        "hud_diff": hud_diff,
        "roi_raw_diff": roi_raw_diff,
        "aligned_diff": aligned_diff,
        "changed_ratio": changed_ratio,
        "changed_pixels": changed_pixels,
        "non_flash_diff": nf_diff,
        "non_flash_changed": nf_changed,
        "dx": final_dx,
        "dy": final_dy,
        "motion_cx": motion_cx,
        "motion_cy": motion_cy,
    }


def _finalize_audio_from_frame_rms(
    frame_rms: "array[float]",
    frame_count: int,
    fps: float,
    total_samples: int,
    clipping_count: int,
) -> Tuple[Dict[str, Any], "array[float]", List[Dict[str, Any]]]:
    """Build Track A audio metrics and Track B onset transients from compact per-frame RMS array."""
    clipping_ratio = float(clipping_count) / float(max(1, total_samples))
    active_frames = 0
    dbfs_sum = 0.0
    peak_rms = 0.0
    # 120-bin histogram covering [-60.0 dBFS, 0.0 dBFS] at 0.5 dB precision (O(1) memory)
    dbfs_hist = array("I", [0]) * 121
    active_dbfs_count = 0
    active_dbfs_exact: Optional[List[float]] = [] if frame_count <= 4096 else None

    for f in range(frame_count):
        rms = float(frame_rms[f])
        if rms > peak_rms:
            peak_rms = rms
        dbfs = 20.0 * math.log10(rms) if rms > 1e-6 else -96.0
        dbfs_sum += dbfs
        if dbfs > -45.0:
            active_frames += 1
        if dbfs > -60.0:
            active_dbfs_count += 1
            if active_dbfs_exact is not None:
                active_dbfs_exact.append(dbfs)
            else:
                b = int(max(0, min(120, round((dbfs + 60.0) * 2.0))))
                dbfs_hist[b] += 1

    active_ratio = float(active_frames) / float(max(1, frame_count))
    rms_dbfs_mean = dbfs_sum / float(max(1, frame_count))
    if active_dbfs_exact is not None:
        if len(active_dbfs_exact) >= 2:
            dynamic_range_db = max(0.0, _percentile(active_dbfs_exact, 0.95) - _percentile(active_dbfs_exact, 0.10))
        else:
            dynamic_range_db = 0.0
    elif active_dbfs_count >= 2:
        def _hist_q(q: float) -> float:
            target = q * float(active_dbfs_count - 1)
            acc = 0
            for idx_b in range(121):
                acc += dbfs_hist[idx_b]
                if float(acc - 1) >= target:
                    return -60.0 + float(idx_b) * 0.5
            return 0.0
        dynamic_range_db = max(0.0, _hist_q(0.95) - _hist_q(0.10))
    else:
        dynamic_range_db = 0.0

    # Audio transient onset detection for Track B E5 AV sync (zero extra list copy)
    onsets: List[Dict[str, Any]] = []
    if peak_rms >= 0.01 and frame_count > 0:
        onset_thr = max(0.015, peak_rms * 0.12)
        min_rms_thr = max(0.02, peak_rms * 0.15)
        i = 0
        while i < frame_count:
            cur_r = float(frame_rms[i])
            prev_r = float(frame_rms[i - 1]) if i > 0 else 0.0
            delta_r = cur_r - prev_r if cur_r > prev_r else 0.0
            if delta_r >= onset_thr and cur_r >= min_rms_thr:
                j = i
                peak_f = i
                peak_val = cur_r
                while j + 1 < frame_count and j - i < 4:
                    nxt_r = float(frame_rms[j + 1])
                    nxt_d = nxt_r - float(frame_rms[j])
                    if nxt_r > peak_val or nxt_d >= onset_thr * 0.6:
                        j += 1
                        if nxt_r > peak_val:
                            peak_val = nxt_r
                            peak_f = j
                    else:
                        break
                start_f = i
                while start_f > 0 and start_f >= i - 1 and float(frame_rms[start_f - 1]) >= peak_val * 0.35:
                    start_f -= 1
                onsets.append(
                    {
                        "frame": start_f,
                        "peak_frame": peak_f,
                        "t": round(float(start_f) / fps, 4),
                        "peak_rms": round(peak_val, 5),
                        "delta_rms": round(delta_r, 5),
                    }
                )
                i = max(j + 1, i + 4)
            else:
                i += 1

    audio_summary = {
        "has_audio": True,
        "active_audio_ratio": round(active_ratio, 4),
        "clipping_count": clipping_count,
        "clipping_ratio": round(clipping_ratio, 6),
        "rms_dbfs_mean": round(rms_dbfs_mean, 2),
        "dynamic_range_db": round(dynamic_range_db, 2),
        "peak_rms": round(peak_rms, 5),
    }
    return audio_summary, frame_rms, onsets


def _analyze_audio_stream(
    adapter: video_io.MediaRuntimeAdapter,
    frame_count: int,
    fps: float,
    sample_rate: int = 16000,
) -> Tuple[Dict[str, Any], "array[float]", List[Dict[str, Any]]]:
    """Stream mono s16le PCM audio in fixed O(1)-memory chunks into per-frame RMS accumulators."""
    empty_rms = array("f", [0.0]) * frame_count
    empty_summary = {
        "has_audio": False,
        "active_audio_ratio": None,
        "clipping_count": None,
        "clipping_ratio": None,
        "rms_dbfs_mean": None,
        "dynamic_range_db": None,
        "peak_rms": None,
    }
    if frame_count <= 0:
        return empty_summary, empty_rms, []

    sq_sums = array("d", [0.0]) * frame_count
    counts = array("I", [0]) * frame_count
    inv_full_sq = 1.0 / (32768.0 * 32768.0)
    sr_f = float(max(1, sample_rate))
    total_samples = 0
    clipping_count = 0
    cur_f = 0
    # Next frame boundary in sample index coordinates
    next_bound = int(math.floor(float(cur_f + 1) * sr_f / fps))

    for chunk in adapter.iter_audio_chunks(sample_rate=sample_rate):
        c_len = len(chunk)
        if c_len == 0:
            continue
        # C-speed fast-path: only scan individual samples for clipping if chunk hits +/-32700
        if max(chunk) >= 32700 or min(chunk) <= -32700:
            for s in chunk:
                if s >= 32700 or s <= -32700:
                    clipping_count += 1

        chunk_start = total_samples
        chunk_end = chunk_start + c_len
        pos = chunk_start
        while pos < chunk_end and cur_f < frame_count:
            if next_bound <= pos:
                cur_f += 1
                if cur_f >= frame_count:
                    break
                next_bound = int(math.floor(float(cur_f + 1) * sr_f / fps))
                continue
            seg_end = next_bound if next_bound < chunk_end else chunk_end
            sub = chunk[pos - chunk_start : seg_end - chunk_start]
            if sub:
                sq_sums[cur_f] += _sum_squares(sub)
                counts[cur_f] += len(sub)
            pos = seg_end
            if pos >= next_bound:
                cur_f += 1
                if cur_f < frame_count:
                    next_bound = int(math.floor(float(cur_f + 1) * sr_f / fps))

        total_samples = chunk_end

    if total_samples == 0:
        return empty_summary, empty_rms, []

    frame_rms = array("f", [0.0]) * frame_count
    for f in range(frame_count):
        cnt = counts[f]
        if cnt > 0:
            frame_rms[f] = math.sqrt((sq_sums[f] * inv_full_sq) / float(cnt))
    return _finalize_audio_from_frame_rms(frame_rms, frame_count, fps, total_samples, clipping_count)


def _analyze_audio_stream_growing(
    adapter: video_io.MediaRuntimeAdapter,
    fps: float,
    sample_rate: int = 16000,
) -> Tuple["array[float]", "array[int]", int, int]:
    """Pre-scan O(1)-memory chunked audio aggregation for an unknown frame count.

    Returns (sq_sums, counts, total_samples, clipping_count): compact per-frame squared-sum
    and sample-count accumulators grown on demand, so the caller can derive per-frame RMS
    while the RGB scan is still running and finalize against the real frame count afterwards.
    """
    sq_sums = array("d")
    counts = array("I")
    sr_f = float(max(1, sample_rate))
    total_samples = 0
    clipping_count = 0
    cur_f = 0
    next_bound = int(math.floor(sr_f / fps))

    for chunk in adapter.iter_audio_chunks(sample_rate=sample_rate):
        c_len = len(chunk)
        if c_len == 0:
            continue
        # C-speed fast-path: only scan individual samples for clipping if chunk hits +/-32700
        if max(chunk) >= 32700 or min(chunk) <= -32700:
            for s in chunk:
                if s >= 32700 or s <= -32700:
                    clipping_count += 1

        chunk_start = total_samples
        chunk_end = chunk_start + c_len
        pos = chunk_start
        while pos < chunk_end:
            if next_bound <= pos:
                cur_f += 1
                next_bound = int(math.floor(float(cur_f + 1) * sr_f / fps))
                continue
            while cur_f >= len(sq_sums):
                sq_sums.append(0.0)
                counts.append(0)
            seg_end = next_bound if next_bound < chunk_end else chunk_end
            sub = chunk[pos - chunk_start : seg_end - chunk_start]
            if sub:
                sq_sums[cur_f] += _sum_squares(sub)
                counts[cur_f] += len(sub)
            pos = seg_end
            if pos >= next_bound:
                cur_f += 1
                next_bound = int(math.floor(float(cur_f + 1) * sr_f / fps))

        total_samples = chunk_end

    return sq_sums, counts, total_samples, clipping_count


def _analyze_audio_track(
    audio: Optional[video_io.AudioTrack],
    frame_count: int,
    fps: float,
) -> Tuple[Dict[str, Any], List[float], List[Dict[str, Any]]]:
    """Backwards-compatible wrapper analyzing an in-memory AudioTrack."""
    if audio is None or len(audio.samples) == 0:
        return (
            {
                "has_audio": False,
                "active_audio_ratio": None,
                "clipping_count": None,
                "clipping_ratio": None,
                "rms_dbfs_mean": None,
                "dynamic_range_db": None,
                "peak_rms": None,
            },
            [0.0] * frame_count,
            [],
        )
    samples = audio.samples
    total_samples = len(samples)
    sr = float(audio.sample_rate)
    inv_full = 1.0 / 32768.0
    clipping_count = sum(1 for s in samples if s >= 32700 or s <= -32700)
    frame_rms = array("f", [0.0]) * frame_count
    for f in range(frame_count):
        s0 = int(math.floor(float(f) * sr / fps))
        s1 = int(math.floor(float(f + 1) * sr / fps))
        if s1 <= s0:
            s1 = s0 + 1
        if s0 < total_samples:
            s1 = min(total_samples, s1)
            sq_sum = 0.0
            for i in range(s0, s1):
                v = float(samples[i]) * inv_full
                sq_sum += v * v
            frame_rms[f] = math.sqrt(sq_sum / float(max(1, s1 - s0)))
    summary, rms_arr, onsets = _finalize_audio_from_frame_rms(
        frame_rms, frame_count, fps, total_samples, clipping_count
    )
    return summary, list(rms_arr), onsets


def _detect_track_b_events(
    rows: "_CompactTimeline",
    fps: float,
    frame_rms: Sequence[float],
    audio_onsets: Sequence[Dict[str, Any]],
    has_audio: bool,
    ui_pause_frames: Optional[Sequence[int]] = None,
) -> Dict[str, Any]:
    """Detect hit-feel E1-E8 forensic candidates from compact O(1)-memory columnar timeline."""
    n = len(rows)
    ui_pause_set = set(int(f) for f in (ui_pause_frames or ()))
    if n < 2:
        return {
            "flash_candidates": [],
            "hitstop_candidates": [],
            "shake_events": [],
            "knockback_candidates": [],
            "audio_onsets": list(audio_onsets),
            "hit_events": [],
            "max_hitstop_ms": 0.0,
            "hitstop_rolling_max_ms_per_s": 0.0,
            "av_sync_offset_frames_median": None,
            "av_sync_abs_max_frames": None,
            "tier_spread": {
                "hit_count": 0,
                "flash_ratio_span": 0.0,
                "hitstop_ms_span": 0.0,
                "shake_mag_span": 0.0,
                "audio_rms_span": 0.0,
            },
        }

    bright_col = rows.bright_ratio
    dx_col = rows.dx
    dy_col = rows.dy
    nf_diff_col = rows.non_flash_diff
    nf_chg_col = rows.non_flash_changed
    chg_col = rows.changed_ratio
    cx_col = rows.motion_cx
    flags_col = rows.flags

    # 1. E1 Flash candidates
    flash_candidates: List[Dict[str, Any]] = []
    i = 1
    while i < n:
        prev_b = float(bright_col[i - 1])
        curr_b = float(bright_col[i])
        delta_b = curr_b - prev_b
        if delta_b > max(0.004, prev_b * 0.5):
            peak_b = curr_b
            j = i
            while j + 1 < n and j - i < 4 and float(bright_col[j + 1]) >= max(0.004, prev_b + delta_b * 0.5):
                j += 1
                nb = float(bright_col[j])
                if nb > peak_b:
                    peak_b = nb
            flash_candidates.append(
                {
                    "type": "flash?",
                    "frame": i,
                    "end_frame": j,
                    "t": round(float(i) / fps, 4),
                    "delta_bright": round(delta_b, 5),
                    "peak_bright": round(peak_b, 5),
                    "note": f"亮像素 {prev_b:.3f} -> {peak_b:.3f}",
                }
            )
            i = j + 1
        else:
            i += 1

    # 2. E3 Camera shake events from 1D projection (dx, dy)
    is_shake_frame = bytearray(n)
    flash_frames_set = {fc["frame"] for fc in flash_candidates}
    for idx_f in range(1, n):
        dx = int(dx_col[idx_f])
        dy = int(dy_col[idx_f])
        mag = abs(dx) + abs(dy)
        if mag >= 2 or abs(dy) >= 1:
            is_shake_frame[idx_f] = 1
        elif mag == 1:
            prev_dx = int(dx_col[idx_f - 1])
            next_dx = int(dx_col[idx_f + 1]) if idx_f + 1 < n else 0
            reverses = (prev_dx != 0 and dx != 0 and (dx > 0) != (prev_dx > 0)) or (
                next_dx != 0 and dx != 0 and (dx > 0) != (next_dx > 0)
            )
            near_fc = any((idx_f + off) in flash_frames_set for off in (-2, -1, 0, 1, 2))
            if reverses or near_fc:
                is_shake_frame[idx_f] = 1

    shake_events: List[Dict[str, Any]] = []
    i = 1
    while i < n:
        if is_shake_frame[i]:
            j = i
            peak_mag = 0
            peak_dx = 0
            peak_dy = 0
            sign_changes = 0
            last_nonzero_dx = 0
            last_nonzero_dy = 0
            mags: List[int] = []
            while j < n and (is_shake_frame[j] or (j + 1 < n and is_shake_frame[j + 1] and j > i)):
                dx = int(dx_col[j])
                dy = int(dy_col[j])
                mag = abs(dx) + abs(dy)
                mags.append(mag)
                if mag > peak_mag:
                    peak_mag = mag
                    peak_dx = dx
                    peak_dy = dy
                if dx != 0:
                    if last_nonzero_dx != 0 and (dx > 0) != (last_nonzero_dx > 0):
                        sign_changes += 1
                    last_nonzero_dx = dx
                if dy != 0:
                    if last_nonzero_dy != 0 and (dy > 0) != (last_nonzero_dy > 0):
                        sign_changes += 1
                    last_nonzero_dy = dy
                j += 1
            dur = j - i
            near_flash = any(i - 2 <= fc["frame"] <= j + 2 for fc in flash_candidates)
            if peak_mag >= 2 or sign_changes >= 1 or (near_flash and peak_mag >= 1):
                peak_idx = mags.index(peak_mag) if mags else 0
                tail = mags[peak_idx:]
                decay_monotone = len(tail) >= 2 and tail[-1] <= peak_mag
                shake_events.append(
                    {
                        "type": "shake?",
                        "frame": i,
                        "end_frame": j - 1,
                        "t": round(float(i) / fps, 4),
                        "duration_frames": dur,
                        "peak_dx": peak_dx,
                        "peak_dy": peak_dy,
                        "peak_mag": peak_mag,
                        "oscillating": sign_changes >= 1,
                        "decay_envelope": decay_monotone,
                        "note": f"持续 {dur} 帧，峰值位移 {peak_mag}px (dx={peak_dx}, dy={peak_dy})",
                    }
                )
            i = j
        else:
            i += 1

    # 3. E2 Hitstop (freeze-on-impact) candidates (O(1) histogram median for long clips)
    baseline_nf = _percentile_bounded(nf_diff_col, 0.5, lo=0.0, hi=64.0, bins=2000, skip_le=0.05)
    low_nf_thr = max(0.35, baseline_nf * 0.55) if baseline_nf > 0.0 else 0.35

    baseline_nfc = _percentile_bounded(nf_chg_col, 0.5, lo=0.0, hi=1.0, bins=2000, skip_le=0.001)
    low_nfc_thr = max(0.01, baseline_nfc * 0.55) if baseline_nfc > 0.0 else 0.01

    def _is_low_impact_motion(idx_r: int) -> bool:
        return bool(
            float(nf_diff_col[idx_r]) <= low_nf_thr
            or (baseline_nfc > 0.01 and float(nf_chg_col[idx_r]) <= low_nfc_thr)
        )

    hitstop_candidates: List[Dict[str, Any]] = []
    seen_hitstop_starts = set()

    # Channel A: Anchor-guided hitstop right at each flash candidate
    for fc in flash_candidates:
        anchor = fc["frame"]
        if anchor in ui_pause_set:
            continue
        start_f = anchor
        if start_f < n and not _is_low_impact_motion(start_f):
            if start_f + 1 < n and _is_low_impact_motion(start_f + 1):
                start_f = start_f + 1
        if start_f in ui_pause_set:
            continue
        j = start_f
        while j < n and (j - start_f) < 20 and not (flags_col[j] & _FLAG_BLACK) and (j not in ui_pause_set):
            if _is_low_impact_motion(j):
                j += 1
            else:
                break
        run_len = j - start_f
        if 1 <= run_len <= 18:
            seen_hitstop_starts.add(start_f)
            dur_ms = round(float(run_len) * 1000.0 / fps, 2)
            hitstop_candidates.append(
                {
                    "type": "hitstop?",
                    "frame": start_f,
                    "end_frame": j - 1,
                    "t": round(float(start_f) / fps, 4),
                    "frames": run_len,
                    "duration_ms": dur_ms,
                    "anchored_flash": anchor,
                    "note": f"{run_len} 帧顿帧候选（约 {dur_ms:.1f}ms，以拼图复核为准）",
                }
            )

    # Channel B: Generic low-motion after high-change frames
    motion_med = _percentile_bounded(chg_col, 0.5, lo=0.0, hi=1.0, bins=2000, skip_le=0.0)
    if motion_med > 0.0:
        low_c_thr = motion_med * 0.35
        i = 2
        while i < n:
            if i in ui_pause_set:
                i += 1
                continue
            if float(chg_col[i]) <= low_c_thr and float(chg_col[i - 1]) > motion_med:
                j = i
                while j < n and float(chg_col[j]) <= low_c_thr and (j - i) < 20 and (j not in ui_pause_set):
                    j += 1
                run_len = j - i
                if 1 <= run_len <= 15 and all(abs(i - s) > 3 for s in seen_hitstop_starts):
                    dur_ms = round(float(run_len) * 1000.0 / fps, 2)
                    hitstop_candidates.append(
                        {
                            "type": "low-motion?",
                            "frame": i,
                            "end_frame": j - 1,
                            "t": round(float(i) / fps, 4),
                            "frames": run_len,
                            "duration_ms": dur_ms,
                            "anchored_flash": None,
                            "note": f"{run_len} 帧低运动候选（约 {dur_ms:.1f}ms，以拼图复核为准）",
                        }
                    )
                    seen_hitstop_starts.add(i)
                i = max(j, i + 1)
            else:
                i += 1

    if ui_pause_set:
        hitstop_candidates = [
            hs
            for hs in hitstop_candidates
            if not any(f_idx in ui_pause_set for f_idx in range(hs["frame"], hs["end_frame"] + 1))
        ]
    hitstop_candidates.sort(key=lambda item: item["frame"])

    # Compute max single hitstop & 1s rolling hitstop total (compact bytearray)
    max_hitstop_ms = max((h["duration_ms"] for h in hitstop_candidates), default=0.0)
    win_frames = max(1, int(round(fps)))
    hitstop_flags = bytearray(n)
    for hs in hitstop_candidates:
        for f_idx in range(hs["frame"], min(n, hs["end_frame"] + 1)):
            hitstop_flags[f_idx] = 1
    rolling_max_frames = 0
    cur_sum = 0
    for f_idx in range(n):
        cur_sum += hitstop_flags[f_idx]
        if f_idx >= win_frames:
            cur_sum -= hitstop_flags[f_idx - win_frames]
        if cur_sum > rolling_max_frames:
            rolling_max_frames = cur_sum
    hitstop_rolling_max_ms_per_s = round(float(rolling_max_frames) * 1000.0 / fps, 2)

    # 4. Aggregate cohesive hit_events
    hit_events: List[Dict[str, Any]] = []
    knockback_candidates: List[Dict[str, Any]] = []
    anchors = [fc["frame"] for fc in flash_candidates]
    if not anchors:
        anchors = [se["frame"] for se in shake_events]

    merged_anchors: List[int] = []
    for af in sorted(anchors):
        if not merged_anchors or af - merged_anchors[-1] > 6:
            merged_anchors.append(af)

    sync_offsets: List[int] = []
    for idx_ev, anchor in enumerate(merged_anchors, start=1):
        fc = min(
            (e for e in flash_candidates if abs(e["frame"] - anchor) <= 4),
            key=lambda e: abs(e["frame"] - anchor),
            default=None,
        )
        hs = min(
            (e for e in hitstop_candidates if -1 <= (e["frame"] - anchor) <= 4),
            key=lambda e: abs(e["frame"] - anchor),
            default=None,
        )
        se = min(
            (e for e in shake_events if (e["frame"] - 2) <= anchor <= (e["end_frame"] + 2) or -2 <= (e["frame"] - anchor) <= 5),
            key=lambda e: abs(e["frame"] - anchor),
            default=None,
        )
        hs_frames = int(hs["frames"]) if hs else 0
        hs_ms = float(hs["duration_ms"]) if hs else 0.0

        kb_frame = min(n - 1, anchor + hs_frames)
        kb_peak_change = 0.0
        kb_delta_px = 0.0
        pre_cx_val = float(cx_col[max(0, anchor - 1)])
        has_pre_cx = not math.isnan(pre_cx_val)
        for kf in range(kb_frame, min(n, kb_frame + 4)):
            ch = float(chg_col[kf])
            if ch > kb_peak_change:
                kb_peak_change = ch
            cur_cx_val = float(cx_col[kf])
            if has_pre_cx and not math.isnan(cur_cx_val):
                kb_delta_px = max(kb_delta_px, abs(cur_cx_val - pre_cx_val))
        if kb_peak_change >= 0.015:
            knockback_candidates.append(
                {
                    "type": "knockback?",
                    "frame": kb_frame,
                    "t": round(float(kb_frame) / fps, 4),
                    "changed_ratio": round(kb_peak_change, 4),
                    "centroid_shift_px": round(kb_delta_px, 2),
                    "note": f"顿帧后局部变化 {kb_peak_change:.3f}，质心位移 {kb_delta_px:.1f}px（需拼图复核）",
                }
            )

        av_offset: Optional[int] = None
        audio_peak: Optional[float] = None
        if has_audio:
            matched_onset = min(
                (ao for ao in audio_onsets if abs(ao["frame"] - anchor) <= 6),
                key=lambda ao: abs(ao["frame"] - anchor),
                default=None,
            )
            if matched_onset is not None:
                av_offset = int(matched_onset["frame"] - anchor)
                audio_peak = float(matched_onset["peak_rms"])
                sync_offsets.append(av_offset)
            else:
                lo = max(0, anchor - 4)
                hi = min(n, anchor + 5)
                if lo < hi:
                    audio_peak = round(max(float(frame_rms[k]) for k in range(lo, hi)), 5)

        hit_events.append(
            {
                "event_id": f"H{idx_ev}",
                "frame": anchor,
                "t": round(float(anchor) / fps, 4),
                "flash_peak_bright": float(fc["peak_bright"]) if fc else 0.0,
                "flash_delta_bright": float(fc["delta_bright"]) if fc else 0.0,
                "hitstop_frames": hs_frames,
                "hitstop_ms": hs_ms,
                "shake_peak_mag": int(se["peak_mag"]) if se else 0,
                "shake_duration_frames": int(se["duration_frames"]) if se else 0,
                "shake_decay_envelope": bool(se["decay_envelope"]) if se else False,
                "knockback_changed_ratio": round(kb_peak_change, 4),
                "knockback_delta_px": round(kb_delta_px, 2),
                "audio_peak_rms": audio_peak,
                "av_sync_offset_frames": av_offset,
                "av_sync_offset_ms": round(float(av_offset) * 1000.0 / fps, 2) if av_offset is not None else None,
            }
        )

    av_sync_median: Optional[float] = round(_median([float(x) for x in sync_offsets]), 2) if sync_offsets else None
    av_sync_abs_max: Optional[int] = max((abs(x) for x in sync_offsets), default=None)

    if len(hit_events) >= 2:
        fl_vals = [h["flash_peak_bright"] for h in hit_events]
        hs_vals = [h["hitstop_ms"] for h in hit_events]
        sh_vals = [float(h["shake_peak_mag"]) for h in hit_events]
        au_vals = [float(h["audio_peak_rms"]) for h in hit_events if h["audio_peak_rms"] is not None]
        tier_spread = {
            "hit_count": len(hit_events),
            "flash_ratio_span": round(max(fl_vals) - min(fl_vals), 5),
            "hitstop_ms_span": round(max(hs_vals) - min(hs_vals), 2),
            "shake_mag_span": round(max(sh_vals) - min(sh_vals), 2),
            "audio_rms_span": round(max(au_vals) - min(au_vals), 5) if len(au_vals) >= 2 else 0.0,
        }
    else:
        tier_spread = {
            "hit_count": len(hit_events),
            "flash_ratio_span": 0.0,
            "hitstop_ms_span": 0.0,
            "shake_mag_span": 0.0,
            "audio_rms_span": 0.0,
        }

    return {
        "flash_candidates": flash_candidates,
        "hitstop_candidates": hitstop_candidates,
        "shake_events": shake_events,
        "knockback_candidates": knockback_candidates,
        "audio_onsets": list(audio_onsets),
        "hit_events": hit_events,
        "max_hitstop_ms": round(max_hitstop_ms, 2),
        "hitstop_rolling_max_ms_per_s": hitstop_rolling_max_ms_per_s,
        "av_sync_offset_frames_median": av_sync_median,
        "av_sync_abs_max_frames": av_sync_abs_max,
        "tier_spread": tier_spread,
    }


def _select_sheet_anchors(
    around_secs: Sequence[float],
    fps: float,
    frame_count: int,
    span: int,
    max_sheets: int,
    track_a: Mapping[str, Any],
    track_b: Mapping[str, Any],
    *,
    genre: str = "action",
    hit_feel: str = "auto",
    timeline: Optional["_CompactTimeline"] = None,
) -> List[Tuple[str, int]]:
    """Select prioritized contact sheet anchor frames without overlapping windows."""
    picks: List[Tuple[str, int]] = []
    used_centers: List[int] = []
    min_gap = max(8, span // 2)

    def _try_add(label: str, center_frame: int) -> None:
        if len(picks) >= max_sheets:
            return
        cf = max(0, min(max(0, frame_count - 1), int(center_frame)))
        if any(abs(cf - prev) < min_gap for prev in used_centers):
            return
        used_centers.append(cf)
        start = max(0, min(max(0, frame_count - span), cf - span // 3))
        picks.append((label, start))

    for sec in around_secs:
        _try_add(f"t{sec:.2f}s".replace(".", "_"), int(round(sec * fps)))

    # Priority 1: Severe WCAG flash / overexposure
    for fl_frame in (track_a.get("flash_transition_frames") or [])[:2]:
        _try_add(f"flash_f{fl_frame}", int(fl_frame))

    # Priority 2: Severe freeze / stutter
    for st in sorted(track_a.get("stutter_events") or [], key=lambda e: e["duration_ms"], reverse=True)[:2]:
        _try_add(f"freeze_f{st['start_frame']}", int(st["start_frame"]))

    # Priority 3: Hit-feel impact frames (E1-E8)
    for he in (track_b.get("hit_events") or [])[:4]:
        _try_add(f"hit_{he['event_id'].lower()}_f{he['frame']}", int(he["frame"]))

    # Priority 4 (P1-04): Guaranteed combat highlight contact sheet for action / hit_feel=on
    # when no hit_* sheet was selected yet, picking the peak active non-black/non-freeze frame.
    g_norm = str(genre or "").strip().lower()
    hf_norm = str(hit_feel or "auto").strip().lower()
    has_hit_sheet = any(label.startswith("hit_") for label, _ in picks)
    if (g_norm == "action" or hf_norm == "on") and (not has_hit_sheet) and len(picks) < max_sheets and frame_count > 0:
        ui_pause_frames = set()
        for up in track_a.get("ui_pause_events") or []:
            s_f = int(up.get("entry_frame", up.get("start_frame", 0)))
            e_f = int(up.get("end_frame", s_f))
            for k in range(s_f, e_f + 1):
                ui_pause_frames.add(k)
        best_f: Optional[int] = None
        best_score = -1.0
        if timeline is not None and len(timeline) > 0:
            limit_n = min(frame_count, len(timeline))
            flags_col = timeline.flags
            vfx_col = timeline.vfx_ratio
            chg_col = timeline.changed_ratio
            bright_col = timeline.bright_ratio
            diff_col = timeline.raw_diff
            for f_idx in range(1, limit_n):
                if (flags_col[f_idx] & (_FLAG_BLACK | _FLAG_FREEZE)) or (f_idx in ui_pause_frames):
                    continue
                if any(abs(f_idx - prev) < min_gap for prev in used_centers):
                    continue
                sc = (
                    float(vfx_col[f_idx]) * 2.5
                    + float(chg_col[f_idx]) * 1.5
                    + float(bright_col[f_idx]) * 0.5
                    + (float(diff_col[f_idx]) / 255.0) * 0.5
                )
                if sc > best_score:
                    best_score = sc
                    best_f = f_idx
        elif frame_count > 1:
            best_f = frame_count // 2
        if best_f is not None:
            _try_add(f"combat_peak_f{best_f}", best_f)

    # Fallback: Opening & mid-clip sample if no anomalies/hits found
    if not picks and frame_count > 0:
        _try_add("overview_f0", 0)

    return picks


def _write_artifacts(
    out_dir: Path,
    probe_result: Dict[str, Any],
    timeline: "_CompactTimeline",
    write_timeline_csv: bool = True,
) -> Dict[str, str]:
    """Write video-probe.json, timeline.csv, events.json, and events.md in UTF-8 LF (Py3.9+ safe).

    When probe_video already streamed timeline.csv incrementally during the frame scan,
    pass write_timeline_csv=False so the artifact is referenced but not rewritten.
    """
    out_dir.mkdir(parents=True, exist_ok=True)

    probe_json_path = out_dir / "video-probe.json"
    timeline_csv_path = out_dir / "timeline.csv"
    events_json_path = out_dir / "events.json"
    events_md_path = out_dir / "events.md"

    if write_timeline_csv:
        with timeline_csv_path.open("w", encoding="utf-8", newline="\n") as fh:
            writer = csv.writer(fh, lineterminator="\n")
            writer.writerow(_TIMELINE_CSV_FIELDS)
            for row_tuple in timeline.iter_csv_rows():
                writer.writerow(row_tuple)

    events_payload = {
        "schema_version": SCHEMA_VERSION,
        "source": probe_result["metadata"]["path"],
        "fps": probe_result["fps"],
        "frame_count": probe_result["frame_count"],
        "events": probe_result["events"],
        "hit_events": probe_result["track_b"]["hit_events"],
    }
    with events_json_path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(events_payload, ensure_ascii=False, indent=2) + "\n")

    ta = probe_result["track_a"]
    tb = probe_result["track_b"]
    md_lines = [
        f"# video-probe 逐帧取证报告：{Path(probe_result['metadata']['path']).name}",
        "",
        f"- 帧数：`{probe_result['frame_count']}` | 帧率：`{probe_result['fps']:.2f} fps` | 时长：`{probe_result['duration_s']:.2f}s` | 品类：`{probe_result['config']['genre']}`",
        f"- Track A 关键指标：最长冻帧 `{ta['max_freeze_sec']:.3f}s`、黑屏 `{ta['black_frame_count']}` 帧、有效步进 `{ta['effective_fps']:.2f} fps`、静止面积占比 `{ta['static_area_ratio']:.3f}`、最大频闪 `{ta['flashes_per_sec_max']} 次/秒`、过曝 p95 `{ta['overexposed_area_p95']:.3f}`",
        f"- Track B 打击感候选（mode=`{tb['mode']}`）：聚合命中 `{len(tb['hit_events'])}` 次、最长顿帧 `{tb['max_hitstop_ms']:.1f}ms`、音画最大偏差 `{tb['av_sync_abs_max_frames']}` 帧",
        "- 诚实边界：冻帧、黑屏、频闪、过曝与 16×9 静止比为机器客观实测；顿帧/闪白/击退/艺术风格步进属候选证据，须对照 `sheet_*.png` 拼图复核。",
        "",
        "## 候选事件明细",
        "",
        "| 轨道 | 类型 | 帧号 | 时间 | 说明 |",
        "|---|---|---|---|---|",
    ]
    for ev in probe_result["events"]:
        md_lines.append(
            f"| {ev.get('track', 'A')} | {ev.get('type', '-')} | {ev.get('frame', 0)} | {ev.get('t', 0.0):.3f}s | {ev.get('note', '')} |"
        )
    if not probe_result["events"]:
        md_lines.append("| - | none | - | - | 未检出显著异常或冲击事件 |")
    with events_md_path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(md_lines) + "\n")

    artifacts = {
        "video_probe_json": str(probe_json_path),
        "timeline_csv": str(timeline_csv_path),
        "events_json": str(events_json_path),
        "events_md": str(events_md_path),
    }
    probe_result["artifacts"] = artifacts
    with probe_json_path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(probe_result, ensure_ascii=False, indent=2) + "\n")
    return artifacts


def _as_finite_float(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        fval = float(val)
        return fval if math.isfinite(fval) else None
    return None


def _extract_record_error_count(rec: Mapping[str, Any]) -> int:
    total = 0
    sources: List[Mapping[str, Any]] = [rec]
    nested = rec.get("metrics")
    if isinstance(nested, Mapping):
        sources.append(nested)
    for src in sources:
        sub_total = 0
        for key in ("errors", "console_errors", "page_errors", "runtime_errors"):
            val = src.get(key)
            if isinstance(val, bool):
                sub_total += int(val)
            elif isinstance(val, (int, float)):
                sub_total += max(0, int(val))
            elif isinstance(val, list):
                sub_total += len(val)
        for key in ("error_count", "errors_under_normal_load"):
            val = src.get(key)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                sub_total = max(sub_total, max(0, int(val)))
        total = max(total, sub_total)
    return total


def _stream_runs_telemetry(runs_path: Union[str, Path]) -> Dict[str, Any]:
    """Stream-read runs.jsonl (or JSON array) to aggregate FPS, P95 frame time, and normal-load errors."""
    target = Path(runs_path)
    if not target.is_file():
        raise video_io.InvalidMediaError(f"runs_path does not exist: {target}")

    fps_vals: List[float] = []
    ft_p95_vals: List[float] = []
    normal_load_errors = 0
    runs_count = 0

    def _consume_record(obj: Any) -> None:
        nonlocal normal_load_errors, runs_count
        if not isinstance(obj, Mapping):
            return
        runs_count += 1
        nested = obj.get("metrics") if isinstance(obj.get("metrics"), Mapping) else {}
        fps_v = _as_finite_float(obj.get("fps_avg"))
        if fps_v is None and isinstance(nested, Mapping):
            fps_v = _as_finite_float(nested.get("fps_avg"))
        if fps_v is not None and fps_v > 0.0:
            fps_vals.append(fps_v)

        ft_v: Optional[float] = None
        for key in ("frame_time_p95_ms", "p95_frame_ms", "frame_ms_p95", "frame_time_ms"):
            ft_v = _as_finite_float(obj.get(key))
            if ft_v is None and isinstance(nested, Mapping):
                ft_v = _as_finite_float(nested.get(key))
            if ft_v is not None and ft_v >= 0.0:
                break
        if ft_v is not None:
            ft_p95_vals.append(ft_v)

        is_stress = bool(obj.get("stress") is True or obj.get("is_stress") is True)
        if not is_stress:
            normal_load_errors += _extract_record_error_count(obj)

    with target.open("r", encoding="utf-8", errors="replace") as fh:
        first_non_ws = ""
        for raw_line in fh:
            stripped = raw_line.strip()
            if stripped:
                first_non_ws = stripped
                break
        if first_non_ws.startswith("["):
            rest = fh.read()
            payload = json.loads(first_non_ws + "\n" + rest)
            if isinstance(payload, list):
                for item in payload:
                    _consume_record(item)
        elif first_non_ws:
            _consume_record(json.loads(first_non_ws))
            for raw_line in fh:
                line = raw_line.strip()
                if not line:
                    continue
                _consume_record(json.loads(line))

    return {
        "runs_path": str(target),
        "runs_count": runs_count,
        "telemetry_fps_median": round(_median(fps_vals), 2) if fps_vals else None,
        "telemetry_fps_min": round(min(fps_vals), 2) if fps_vals else None,
        "telemetry_frame_time_p95_ms": round(max(ft_p95_vals), 2) if ft_p95_vals else None,
        "normal_load_errors": int(normal_load_errors),
    }


def probe_video(
    source: Union[str, Path, video_io.MediaRuntimeAdapter],
    *,
    out_dir: Optional[Union[str, Path]] = None,
    genre: str = "action",
    hit_feel: str = "auto",
    fps: Optional[float] = None,
    width: int = 160,
    height: Optional[int] = None,
    roi: Optional[Union[str, Sequence[int]]] = None,
    around: Optional[Sequence[float]] = None,
    span: int = 24,
    max_sheets: int = 6,
    generate_sheets: bool = True,
    exclude_hud_border: bool = False,
    ffmpeg_bin: Optional[str] = None,
    runs_path: Optional[Union[str, Path]] = None,
) -> Dict[str, Any]:
    """Run single-pass O(1)-memory dual-track video analysis on a file path or MediaRuntimeAdapter."""
    if isinstance(source, video_io.MediaRuntimeAdapter):
        adapter = source
    else:
        adapter = video_io.FfmpegSubprocessAdapter(source, ffmpeg_bin=ffmpeg_bin)

    meta = adapter.probe_metadata()
    eff_fps = float(fps) if (fps is not None and fps > 0.0) else (meta.fps if meta.fps > 0.0 else 30.0)
    ana_w = max(16, int(width))
    if height is not None and height > 0:
        ana_h = max(9, int(height))
    else:
        ratio = float(meta.height) / float(max(1, meta.width))
        ana_h = max(9, int(round(ana_w * ratio)))
        if ana_h % 2 != 0:
            ana_h += 1

    hud_border_ratio = 0.10
    hud_h = max(2, int(round(ana_h * hud_border_ratio)))
    roi_box = _parse_roi(roi, meta.width, meta.height, ana_w, ana_h, hud_border_ratio=hud_border_ratio)
    max_shift = max(16, int(round(16.0 * float(ana_w) / 160.0)))
    min_changed_px = _min_changed_pixels_for(ana_w, ana_h)

    # Precompute 16x9 spatial cell index lookup tables & pixel counts per cell
    gx_table = [min(GRID_COLS - 1, (x * GRID_COLS) // ana_w) for x in range(ana_w)]
    gy_table = [min(GRID_ROWS - 1, (y * GRID_ROWS) // ana_h) for y in range(ana_h)]
    cell_pix_counts = [0] * GRID_CELLS
    for y in range(ana_h):
        gy_off = gy_table[y] * GRID_COLS
        for x in range(ana_w):
            cell_pix_counts[gy_off + gx_table[x]] += 1
    cell_inv = [1.0 / float(max(1, cnt)) for cnt in cell_pix_counts]

    # Online Welford accumulators for 16x9 spatial grid (O(1) memory)
    cell_mean = [0.0] * GRID_CELLS
    cell_m2 = [0.0] * GRID_CELLS
    cell_active_frames = [0] * GRID_CELLS
    prev_cell_means: Optional[List[float]] = None

    # O(1) frame buffer: strictly keep only previous frame + current frame
    prev_luma: Optional[bytearray] = None
    prev_row_proj: Optional[List[float]] = None
    prev_col_proj: Optional[List[float]] = None
    timeline = _CompactTimeline(eff_fps)

    # R2-P1-7: O(1)-memory streaming audio aggregation runs BEFORE the RGB scan so the
    # compact per-frame RMS accumulators are available while scanning, letting
    # timeline.csv be written incrementally (header first, then one row per frame
    # with periodic flushes) instead of a single write after the full scan.
    audio_sq, audio_counts, audio_total_samples, audio_clipping_count = _analyze_audio_stream_growing(
        adapter, eff_fps, sample_rate=16000
    )
    inv_full_sq = 1.0 / (32768.0 * 32768.0)

    csv_fh = None
    csv_writer = None
    if out_dir is not None:
        pre_out_dir = Path(out_dir)
        pre_out_dir.mkdir(parents=True, exist_ok=True)
        csv_fh = (pre_out_dir / "timeline.csv").open("w", encoding="utf-8", newline="\n")
        csv_writer = csv.writer(csv_fh, lineterminator="\n")
        csv_writer.writerow(_TIMELINE_CSV_FIELDS)
        csv_fh.flush()

    frame_count = 0
    try:
        for pkt in adapter.iter_rgb_frames(width=ana_w, height=ana_h, fps=fps):
            (
                curr_luma,
                luma_mean,
                luma_p95,
                bright_ratio,
                overexp_ratio,
                vfx_ratio,
                curr_row_proj,
                curr_col_proj,
                curr_cell_sums,
            ) = _extract_frame_features(pkt.rgb, ana_w, ana_h, roi_box, gx_table, gy_table)

            frame_count += 1
            curr_cell_means = [curr_cell_sums[c] * cell_inv[c] for c in range(GRID_CELLS)]

            # Update Welford variance & frame-to-frame cell activity
            inv_n = 1.0 / float(frame_count)
            for c in range(GRID_CELLS):
                val = curr_cell_means[c]
                delta = val - cell_mean[c]
                cell_mean[c] += delta * inv_n
                delta2 = val - cell_mean[c]
                cell_m2[c] += delta * delta2
                if prev_cell_means is not None and abs(val - prev_cell_means[c]) >= 2.0:
                    cell_active_frames[c] += 1

            is_black = bool(luma_mean < 12.0 and luma_p95 < 20.0)
            if prev_luma is None or prev_row_proj is None or prev_col_proj is None:
                comp = {
                    "raw_diff": 0.0,
                    "hud_diff": 0.0,
                    "roi_raw_diff": 0.0,
                    "aligned_diff": 0.0,
                    "changed_ratio": 0.0,
                    "changed_pixels": 0,
                    "non_flash_diff": 0.0,
                    "non_flash_changed": 0.0,
                    "dx": 0,
                    "dy": 0,
                    "motion_cx": None,
                    "motion_cy": None,
                }
            else:
                cand_dx, cand_dy = estimate_shift_1d(
                    prev_col_proj,
                    curr_col_proj,
                    prev_row_proj,
                    curr_row_proj,
                    max_shift=max_shift,
                    ana_w=ana_w,
                )
                comp = _compare_luma_frames(
                    prev_luma,
                    curr_luma,
                    ana_w,
                    ana_h,
                    roi_box,
                    hud_h,
                    cand_dx,
                    cand_dy,
                )

            is_freeze = bool(
                pkt.index > 0
                and (not is_black)
                and _is_static_pair(comp, min_changed_px)
            )
            timeline.append(
                luma_mean=luma_mean,
                luma_p95=luma_p95,
                raw_diff=comp["raw_diff"],
                aligned_diff=comp["aligned_diff"],
                changed_ratio=comp["changed_ratio"],
                non_flash_diff=comp["non_flash_diff"],
                non_flash_changed=comp["non_flash_changed"],
                bright_ratio=bright_ratio,
                overexposed_ratio=overexp_ratio,
                vfx_ratio=vfx_ratio,
                dx=int(comp["dx"]),
                dy=int(comp["dy"]),
                hud_diff=comp["hud_diff"],
                motion_cx=comp["motion_cx"],
                motion_cy=comp["motion_cy"],
                is_black=is_black,
                is_freeze=is_freeze,
            )

            # Align per-frame audio RMS onto the timeline row and stream the CSV row to disk
            scan_idx = frame_count - 1
            if scan_idx < len(audio_counts) and audio_counts[scan_idx] > 0:
                timeline.audio_rms[scan_idx] = math.sqrt(
                    (audio_sq[scan_idx] * inv_full_sq) / float(audio_counts[scan_idx])
                )
            if csv_writer is not None:
                csv_writer.writerow(timeline.csv_row(scan_idx))
                if frame_count == 1 or (frame_count % 100) == 0:
                    csv_fh.flush()

            prev_luma = curr_luma
            prev_row_proj = curr_row_proj
            prev_col_proj = curr_col_proj
            prev_cell_means = curr_cell_means
    finally:
        if csv_fh is not None:
            csv_fh.close()

    if frame_count == 0:
        raise video_io.InvalidMediaError(f"Decoded 0 video frames from source: {meta.path}")

    duration_s = float(frame_count) / eff_fps

    # Finalize per-frame RMS & audio summary against the real decoded frame count
    frame_rms = array("f", [0.0]) * frame_count
    rms_limit = min(frame_count, len(audio_counts))
    for f_idx in range(rms_limit):
        cnt_f = audio_counts[f_idx]
        if cnt_f > 0:
            frame_rms[f_idx] = math.sqrt((audio_sq[f_idx] * inv_full_sq) / float(cnt_f))
    if audio_total_samples == 0:
        audio_summary = {
            "has_audio": False,
            "active_audio_ratio": None,
            "clipping_count": None,
            "clipping_ratio": None,
            "rms_dbfs_mean": None,
            "dynamic_range_db": None,
            "peak_rms": None,
        }
        audio_onsets: List[Dict[str, Any]] = []
    else:
        audio_summary, frame_rms, audio_onsets = _finalize_audio_from_frame_rms(
            frame_rms, frame_count, eff_fps, audio_total_samples, audio_clipping_count
        )
    timeline.set_audio_rms(frame_rms)

    # ---------------- Track A Aggregation (columnar, O(1) working memory) ----------------
    comparable = max(1, frame_count - 1)
    flags_col = timeline.flags
    raw_diff_col = timeline.raw_diff
    chg_col = timeline.changed_ratio
    luma_mean_col = timeline.luma_mean
    bright_col = timeline.bright_ratio
    overexp_col = timeline.overexposed_ratio
    vfx_col = timeline.vfx_ratio
    hud_diff_col = timeline.hud_diff
    dx_col = timeline.dx
    dy_col = timeline.dy
    cx_col = timeline.motion_cx
    cy_col = timeline.motion_cy

    black_frame_count = 0
    first_black_frame: Optional[int] = None
    for idx_f in range(frame_count):
        if flags_col[idx_f] & _FLAG_BLACK:
            black_frame_count += 1
            if first_black_frame is None:
                first_black_frame = idx_f
    black_frame_ratio = float(black_frame_count) / float(frame_count)

    # Freeze runs, modal menu / card-pick ui_pause detection, & stutters
    freeze_runs: List[Dict[str, Any]] = []
    i = 1
    while i < frame_count:
        if flags_col[i] & _FLAG_FREEZE:
            j = i
            while j < frame_count and (flags_col[j] & _FLAG_FREEZE):
                j += 1
            run_len = j - i
            dur_s = float(run_len) / eff_fps
            dur_ms = dur_s * 1000.0
            freeze_runs.append(
                {
                    "start_frame": i,
                    "end_frame": j - 1,
                    "frames": run_len,
                    "duration_s": round(dur_s, 4),
                    "duration_ms": round(dur_ms, 2),
                    "t": round(float(i) / eff_fps, 4),
                }
            )
            i = j
        else:
            i += 1

    # Effective update rate & stepped animation detection (M2)
    non_dup_updates = 0
    for idx_f in range(1, frame_count):
        # Same criterion as the per-frame freeze flag (single source: _is_static_pair).
        if not (flags_col[idx_f] & (_FLAG_BLACK | _FLAG_FREEZE)):
            non_dup_updates += 1
    effective_fps = float(non_dup_updates + 1) / max(duration_s, 1e-6)
    active_frame_ratio = float(non_dup_updates) / float(comparable)

    # P1-03: Modal menu / card-pick ui_pause detection:
    # Non-black entry frame with large structural shift (changed_ratio >= 0.18) followed
    # immediately by >= max(8, round(0.25 * eff_fps)) static frames with 0 black frames in
    # the interval and adjacent frames (guarded against degenerate all-stepped clips like puppet_2fps).
    min_ui_pause_frames = max(8, int(round(0.25 * eff_fps)))
    ui_pause_events: List[Dict[str, Any]] = []
    ui_pause_frames: set = set()
    non_ui_freeze_runs: List[Dict[str, Any]] = []
    for run in freeze_runs:
        start_f = int(run["start_frame"])
        end_f = int(run["end_frame"])
        run_len = int(run["frames"])
        entry_f = start_f - 1
        is_ui_pause = False
        if run_len >= min_ui_pause_frames and entry_f >= 1:
            entry_chg = float(chg_col[entry_f])
            if entry_chg >= 0.18 and not (flags_col[entry_f] & _FLAG_BLACK):
                adj_lo = max(0, entry_f - 1)
                adj_hi = min(frame_count, end_f + 2)
                zero_black_window = all(not (flags_col[k] & _FLAG_BLACK) for k in range(adj_lo, adj_hi))
                if zero_black_window:
                    pre_freeze_len = 0
                    pf = entry_f - 1
                    while pf >= 1 and (flags_col[pf] & _FLAG_FREEZE):
                        pre_freeze_len += 1
                        pf -= 1
                    if not (pre_freeze_len >= min_ui_pause_frames and active_frame_ratio < 0.15):
                        is_ui_pause = True
        if is_ui_pause:
            ui_pause_events.append(
                {
                    "type": "ui_pause",
                    "entry_frame": entry_f,
                    "start_frame": start_f,
                    "end_frame": end_f,
                    "frames": run_len,
                    "duration_s": run["duration_s"],
                    "duration_ms": run["duration_ms"],
                    "t": round(float(entry_f) / eff_fps, 4),
                    "entry_changed_ratio": round(float(chg_col[entry_f]), 4),
                    "note": (
                        f"模态菜单/选卡静帧 {run_len} 帧（{run['duration_ms']:.1f}ms，"
                        f"进入帧变化 {float(chg_col[entry_f]) * 100:.1f}%，0 黑帧）"
                    ),
                }
            )
            for f_idx in range(entry_f, end_f + 1):
                ui_pause_frames.add(f_idx)
        else:
            non_ui_freeze_runs.append(run)

    ui_pause_frame_count = sum(int(e["frames"]) for e in ui_pause_events)
    freeze_frame_total = sum(int(r["frames"]) for r in non_ui_freeze_runs)
    freeze_ratio = float(freeze_frame_total) / float(comparable)
    max_freeze_sec = max((r["duration_s"] for r in non_ui_freeze_runs), default=0.0)
    freeze_run_max_ms = round(max_freeze_sec * 1000.0, 2)
    stutter_events = [r for r in non_ui_freeze_runs if r["duration_ms"] >= 150.0]
    freeze_events_per_min = round(float(len(stutter_events)) * 60.0 / max(duration_s, 1e-6), 2)

    stepped_hold_frames = sum(r["frames"] for r in non_ui_freeze_runs if r["frames"] >= 3)
    stepped_anim_ratio = float(stepped_hold_frames) / float(comparable)

    # P1-4: distinguish non-black pure still screen (e.g. puzzle thinking pause) from mid-motion technical freeze
    still_screen_candidate = bool(
        black_frame_count == 0
        and freeze_run_max_ms >= 150.0
        and active_frame_ratio < 0.02
    )
    for st_ev in stutter_events:
        st_ev["has_surrounding_motion"] = bool(non_dup_updates > 0)

    # Motion centroid smoothness & teleport jump detection (streaming, O(1) memory)
    prev_c_frame: Optional[int] = None
    prev_cx_f: float = 0.0
    prev_cy_f: float = 0.0
    prev_speed: Optional[float] = None
    jerk_arr = array("f")
    teleport_jump_events: List[Dict[str, Any]] = []
    for idx_f in range(frame_count):
        if flags_col[idx_f] & _FLAG_BLACK:
            continue
        cx_v = float(cx_col[idx_f])
        cy_v = float(cy_col[idx_f])
        if math.isnan(cx_v) or math.isnan(cy_v):
            continue
        if prev_c_frame is not None:
            dt_f = max(1, idx_f - prev_c_frame)
            dist = math.hypot(cx_v - prev_cx_f, cy_v - prev_cy_f)
            spd = dist / float(dt_f)
            if prev_speed is not None:
                jerk_arr.append(abs(spd - prev_speed))
            prev_speed = spd
            if dt_f >= 10 and dist >= float(ana_w) * 0.08:
                teleport_jump_events.append(
                    {
                        "frame": idx_f,
                        "t": round(float(idx_f) / eff_fps, 4),
                        "gap_frames": dt_f,
                        "jump_px": round(dist, 2),
                    }
                )
        prev_c_frame = idx_f
        prev_cx_f = cx_v
        prev_cy_f = cy_v
    motion_jerk_p95 = _percentile_bounded(jerk_arr, 0.95, lo=0.0, hi=float(ana_w), bins=1000) if len(jerk_arr) else 0.0

    # Scene cuts (sustained large shift, excluding transient 1-2 frame flashes and black frames)
    scene_cut_count = 0
    hard_cut_black_flashes = 0
    for idx_f in range(1, frame_count):
        cur_blk = bool(flags_col[idx_f] & _FLAG_BLACK)
        prv_blk = bool(flags_col[idx_f - 1] & _FLAG_BLACK)
        if cur_blk and not prv_blk:
            if idx_f + 2 < frame_count and not (flags_col[idx_f + 2] & _FLAG_BLACK):
                hard_cut_black_flashes += 1
        if (not cur_blk) and (not prv_blk) and float(raw_diff_col[idx_f]) > 45.0 and float(chg_col[idx_f]) > 0.75:
            bounced = False
            if idx_f + 2 < frame_count:
                if abs(float(luma_mean_col[idx_f + 2]) - float(luma_mean_col[idx_f - 1])) < 15.0:
                    bounced = True
            if not bounced:
                scene_cut_count += 1

    # WCAG 2.3.1 photosensitive flash transitions (1.0s sliding window)
    flash_transition_frames: List[int] = []
    for idx_f in range(1, frame_count):
        delta_y = float(luma_mean_col[idx_f]) - float(luma_mean_col[idx_f - 1])
        delta_b = float(bright_col[idx_f]) - float(bright_col[idx_f - 1])
        if delta_y >= 20.0 or delta_b >= 0.25:
            if not flash_transition_frames or idx_f - flash_transition_frames[-1] >= 2:
                flash_transition_frames.append(idx_f)

    win_1s = max(1, int(round(eff_fps)))
    flashes_per_sec_max = 0
    left = 0
    for right in range(len(flash_transition_frames)):
        while flash_transition_frames[right] - flash_transition_frames[left] >= win_1s:
            left += 1
        flashes_per_sec_max = max(flashes_per_sec_max, right - left + 1)

    overexposed_area_p95 = _percentile_bounded(overexp_col, 0.95, lo=0.0, hi=1.0, bins=2000)

    # VFX bursts (high-saturation bright energy)
    vfx_base = _percentile_bounded(vfx_col, 0.5, lo=0.0, hi=1.0, bins=2000)
    vfx_peak_coverage = max(vfx_col) if len(vfx_col) else 0.0
    vfx_burst_count = 0
    vfx_peak_energy = 0.0
    in_burst = False
    for val in vfx_col:
        excess = float(val) - vfx_base
        if excess > vfx_peak_energy:
            vfx_peak_energy = excess
        if excess >= 0.015:
            if not in_burst:
                vfx_burst_count += 1
                in_burst = True
        else:
            in_burst = False

    # Motion smoothness summary (0..1)
    fps_target = min(eff_fps, 30.0)
    fps_score = _clamp(effective_fps / max(1.0, fps_target), 0.0, 1.0)
    hold_score = _clamp(1.0 - stepped_anim_ratio, 0.0, 1.0)
    jerk_score = _clamp(1.0 - (motion_jerk_p95 / max(8.0, float(ana_w) * 0.12)), 0.0, 1.0)
    motion_smoothness = round(0.45 * fps_score + 0.40 * hold_score + 0.15 * jerk_score, 4)

    # 16x9 spatial static grid (M4 static_area_ratio)
    grid_16x9: List[List[float]] = []
    static_cells_all = 0
    static_cells_no_hud = 0
    total_cells_no_hud = 0
    denom_var = float(max(1, frame_count - 1))
    for gy in range(GRID_ROWS):
        row_vals: List[float] = []
        is_hud_row = gy == 0
        for gx in range(GRID_COLS):
            c = gy * GRID_COLS + gx
            var = cell_m2[c] / denom_var
            act_ratio = float(cell_active_frames[c]) / denom_var
            is_static = bool(act_ratio < 0.05 and var < 4.0)
            if is_static:
                static_cells_all += 1
            if not is_hud_row:
                total_cells_no_hud += 1
                if is_static:
                    static_cells_no_hud += 1
            activity = _clamp(0.5 * act_ratio + 0.5 * min(1.0, math.sqrt(max(0.0, var)) / 18.0), 0.0, 1.0)
            row_vals.append(round(activity, 4))
        grid_16x9.append(row_vals)

    static_ratio_all = float(static_cells_all) / float(GRID_CELLS)
    static_ratio_no_hud = float(static_cells_no_hud) / float(max(1, total_cells_no_hud))
    static_area_ratio = static_ratio_no_hud if exclude_hud_border else static_ratio_all

    # HUD edge stability & camera jitter (M5)
    hud_flicker_frames = 0
    for idx_f in range(1, frame_count):
        if (not (flags_col[idx_f] & _FLAG_BLACK)) and float(hud_diff_col[idx_f]) > 8.0 and float(raw_diff_col[idx_f]) <= 45.0:
            hud_flicker_frames += 1
    ui_flicker_ratio = float(hud_flicker_frames) / float(comparable)
    hud_edge_stability = round(_clamp(1.0 - ui_flicker_ratio * 5.0, 0.0, 1.0), 4)

    # ---------------- Track B Aggregation ----------------
    hit_feel_enabled, hit_feel_mode = _resolve_hit_feel_mode(genre, hit_feel)
    track_b_raw = _detect_track_b_events(
        timeline,
        eff_fps,
        frame_rms,
        audio_onsets,
        audio_summary["has_audio"],
        ui_pause_frames=sorted(ui_pause_frames),
    )
    track_b: Dict[str, Any] = {
        "enabled": hit_feel_enabled,
        "mode": hit_feel_mode,
        **track_b_raw,
    }

    # Unplanned camera jitter: shifts outside detected hit-event shake windows
    hit_shake_frames = set()
    for se in track_b["shake_events"]:
        for f_idx in range(se["frame"], se["end_frame"] + 1):
            hit_shake_frames.add(f_idx)
    unplanned_jitter_frames = 0
    for idx_f in range(1, frame_count):
        if (abs(int(dx_col[idx_f])) + abs(int(dy_col[idx_f])) >= 1) and (idx_f not in hit_shake_frames):
            unplanned_jitter_frames += 1
    unplanned_jitter_ratio = float(unplanned_jitter_frames) / float(comparable)
    camera_jitter_score = round(_clamp(1.0 - unplanned_jitter_ratio * 2.5, 0.0, 1.0), 4)

    # Optional runs.jsonl telemetry cross-check (P1-03)
    telemetry_cross_check: Optional[Dict[str, Any]] = None
    if runs_path is not None:
        t_sum = _stream_runs_telemetry(runs_path)
        t_fps_med = t_sum["telemetry_fps_median"]
        t_fps_min = t_sum["telemetry_fps_min"]
        t_ft_p95 = t_sum["telemetry_frame_time_p95_ms"]
        t_errs = int(t_sum["normal_load_errors"])
        game_smooth = bool(
            t_fps_med is not None
            and t_fps_med >= 55.0
            and (t_fps_min is None or t_fps_min >= 55.0)
            and t_errs == 0
            and (t_ft_p95 is None or t_ft_p95 <= 22.0)
        )
        video_step_symptoms = bool(
            black_frame_count == 0
            and freeze_run_max_ms < 500.0
            and (freeze_ratio > 0.35 or (150.0 <= freeze_run_max_ms < 500.0) or freeze_events_per_min >= 4.0)
        )
        capture_step_limited = bool(game_smooth and video_step_symptoms)
        if capture_step_limited and t_fps_med is not None:
            xc_note = (
                f"游戏内遥测 {t_fps_med:.1f} FPS 流畅 vs 录屏通道有效步进 {effective_fps:.1f} fps"
                "（通道采样步进受限，不判游戏卡顿）"
            )
        elif t_fps_med is not None:
            xc_note = f"游戏内遥测中位 {t_fps_med:.1f} FPS（最小 {t_fps_min:.1f} FPS） vs 录屏有效步进 {effective_fps:.1f} fps"
        else:
            xc_note = "runs.jsonl 未提供有效 fps_avg 遥测字段"
        telemetry_cross_check = {
            **t_sum,
            "video_effective_fps": round(effective_fps, 2),
            "video_drop_cadence_ratio": round(freeze_ratio, 4),
            "capture_step_limited": capture_step_limited,
            "note": xc_note,
        }

    track_a: Dict[str, Any] = {
        "freeze_ratio": round(freeze_ratio, 4),
        "max_freeze_sec": round(max_freeze_sec, 4),
        "freeze_run_max_ms": freeze_run_max_ms,
        "non_ui_pause_freeze_run_max_ms": freeze_run_max_ms,
        "freeze_events_per_min": freeze_events_per_min,
        "ui_pause_events": ui_pause_events,
        "ui_pause_frame_count": ui_pause_frame_count,
        "still_screen_candidate": still_screen_candidate,
        "effective_fps": round(effective_fps, 2),
        "effective_anim_fps": round(effective_fps, 2),
        "drop_cadence_ratio": round(freeze_ratio, 4),
        "stutter_events": stutter_events,
        "black_frame_count": black_frame_count,
        "black_frame_ratio": round(black_frame_ratio, 4),
        "scene_cut_count": scene_cut_count,
        "hard_cut_black_flashes": hard_cut_black_flashes,
        "motion_smoothness": motion_smoothness,
        "stepped_anim_ratio": round(stepped_anim_ratio, 4),
        "active_frame_ratio": round(active_frame_ratio, 4),
        "motion_jerk_p95": round(motion_jerk_p95, 3),
        "teleport_jump_events": teleport_jump_events,
        "vfx_burst_count": vfx_burst_count,
        "vfx_peak_energy": round(vfx_peak_energy, 5),
        "vfx_peak_coverage": round(vfx_peak_coverage, 5),
        "overexposed_area_p95": round(overexposed_area_p95, 4),
        "flashes_per_sec_max": int(flashes_per_sec_max),
        "flash_transition_frames": flash_transition_frames,
        "static_area_ratio": round(static_area_ratio, 4),
        "static_area_ratio_all": round(static_ratio_all, 4),
        "static_area_ratio_no_hud": round(static_ratio_no_hud, 4),
        "static_cell_count": static_cells_no_hud if exclude_hud_border else static_cells_all,
        "total_grid_cells": total_cells_no_hud if exclude_hud_border else GRID_CELLS,
        "grid_16x9": grid_16x9,
        "camera_jitter_score": camera_jitter_score,
        "unplanned_jitter_ratio": round(unplanned_jitter_ratio, 4),
        "ui_flicker_ratio": round(ui_flicker_ratio, 4),
        "hud_edge_stability": hud_edge_stability,
        "audio": audio_summary,
    }
    if telemetry_cross_check is not None:
        track_a["telemetry_cross_check"] = telemetry_cross_check

    # Combine unified chronological event list
    unified_events: List[Dict[str, Any]] = []
    for up in ui_pause_events:
        unified_events.append(
            {
                "track": "A",
                "type": "ui_pause",
                "frame": up["entry_frame"],
                "t": up["t"],
                "duration_ms": up["duration_ms"],
                "note": up["note"],
            }
        )
    for st in stutter_events:
        unified_events.append(
            {
                "track": "A",
                "type": "still_screen" if still_screen_candidate else "freeze",
                "frame": st["start_frame"],
                "t": st["t"],
                "duration_ms": st["duration_ms"],
                "note": (
                    f"静止等待候选 {st['frames']} 帧（{st['duration_ms']:.1f}ms，0 黑帧）"
                    if still_screen_candidate
                    else f"连续冻帧 {st['frames']} 帧（{st['duration_ms']:.1f}ms）"
                ),
            }
        )
    if black_frame_count > 0 and first_black_frame is not None:
        unified_events.append(
            {
                "track": "A",
                "type": "black_frame",
                "frame": first_black_frame,
                "t": round(float(first_black_frame) / eff_fps, 4),
                "count": black_frame_count,
                "note": f"检出 {black_frame_count} 帧黑屏（占比 {black_frame_ratio * 100:.2f}%）",
            }
        )
    if flashes_per_sec_max > 3:
        unified_events.append(
            {
                "track": "A",
                "type": "wcag_flash_redline",
                "frame": flash_transition_frames[0] if flash_transition_frames else 0,
                "t": round(float(flash_transition_frames[0]) / eff_fps, 4) if flash_transition_frames else 0.0,
                "flashes_per_sec_max": flashes_per_sec_max,
                "note": f"1 秒窗口闪光 {flashes_per_sec_max} 次（超过 WCAG 2.3.1 上限 3 次/秒）",
            }
        )
    if hit_feel_enabled:
        for fc in track_b["flash_candidates"]:
            unified_events.append({"track": "B", **fc})
        for hs in track_b["hitstop_candidates"]:
            unified_events.append({"track": "B", **hs})
        for se in track_b["shake_events"]:
            unified_events.append({"track": "B", **se})
        for kb in track_b["knockback_candidates"]:
            unified_events.append({"track": "B", **kb})
    unified_events.sort(key=lambda e: (int(e.get("frame", 0)), str(e.get("track", "A"))))

    # Contact sheet generation (only when out_dir is supplied & enabled)
    sheets: List[Dict[str, Any]] = []
    if out_dir is not None and generate_sheets and max_sheets > 0:
        out_path = Path(out_dir)
        out_path.mkdir(parents=True, exist_ok=True)
        anchors = _select_sheet_anchors(
            around_secs=list(around or ()),
            fps=eff_fps,
            frame_count=frame_count,
            span=max(1, int(span)),
            max_sheets=int(max_sheets),
            track_a=track_a,
            track_b=track_b,
            genre=genre,
            hit_feel=hit_feel,
            timeline=timeline,
        )
        cols = 6
        rows_cnt = max(1, int(math.ceil(float(span) / float(cols))))
        for label, start_f in anchors:
            png_target = out_path / f"sheet_{label}.png"
            try:
                sheet_meta = adapter.render_contact_sheet(
                    png_target,
                    start_frame=start_f,
                    count=min(int(span), max(1, frame_count - start_f)),
                    cols=cols,
                    rows=rows_cnt,
                    tile_width=240,
                    fps=fps,
                    annotate=True,
                )
                sheets.append(sheet_meta)
            except video_io.VideoIOError:
                continue

    result: Dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "metadata": meta.to_dict(),
        "config": {
            "genre": genre,
            "hit_feel": hit_feel,
            "analysis_width": ana_w,
            "analysis_height": ana_h,
            "roi": list(roi_box),
            "exclude_hud_border": bool(exclude_hud_border),
            "single_pass_o1_memory": True,
        },
        "frame_count": frame_count,
        "fps": round(eff_fps, 4),
        "duration_s": round(duration_s, 4),
        "track_a": track_a,
        "track_b": track_b,
        "events": unified_events,
        "sheets": sheets,
        "artifacts": {},
        "honest_boundaries": {
            "objective_machine_verified": [
                "freeze_run_max_ms / stutter_events / black_frame_count (M1)",
                "flashes_per_sec_max (WCAG 2.3.1) / overexposed_area_p95 (M3 & E8)",
                "static_area_ratio via 16x9 spatial grid (M4 -> D11A.A4)",
                "audio presence / active_audio_ratio / clipping_ratio (M6)",
                "av_sync_offset_frames via mono PCM onset alignment (E5)",
            ],
            "requires_sheet_or_human_verification": [
                "artistic 12fps hand-drawn animation vs unintended frame drop (M2)",
                "exact hitstop frame count under heavy particle clutter (E2)",
                "knockback direction & hit-stun readability (E4)",
                "input response / dropped keystrokes without input overlay or runs.jsonl (E6)",
                "subjective VFX/audio aesthetic quality (D3/M3/M6 Bot cap <= 4.0)",
            ],
        },
    }

    if out_dir is not None:
        _write_artifacts(Path(out_dir), result, timeline, write_timeline_csv=False)

    return result
