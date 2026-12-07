#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Zero-heavy-dependency media runtime adapter and deterministic synthetic video factory.

Implements Seam 1 (MediaRuntimeAdapter) for playtest_eval v1.1:
- 4-level offline ffmpeg discovery (explicit/env -> PATH -> optional imageio_ffmpeg -> Playwright cache)
- Zero-ffprobe metadata probing via `ffmpeg -hide_banner -i` stderr parsing
- O(1)-memory streaming RGB24 frame decoding and mono s16le PCM extraction
- Native ffmpeg Contact Sheet PNG rendering (with drawtext fallback + sidecar frame index JSON)
- Pure-memory SyntheticFrameStreamAdapter (zero ffmpeg dependency)
- Deterministic 6-preset SyntheticVideoFactory for offline TDD and self-tests

Pure Python 3.9+ standard library (imageio_ffmpeg is strictly optional via lazy ImportError guard).
"""

from __future__ import annotations

from array import array
from dataclasses import dataclass
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import tempfile
from typing import Any, Dict, Iterable, Iterator, List, Mapping, Optional, Sequence, Tuple, Union
import zlib


EXIT_OK: int = 0
EXIT_INVALID_INPUT: int = 2
EXIT_MISSING_FFMPEG: int = 3

SUPPORTED_VIDEO_EXTS: Tuple[str, ...] = (
    ".mp4",
    ".mpg",
    ".mpeg",
    ".mkv",
    ".webm",
    ".mov",
    ".gif",
)

RECORDING_FORMAT_PROFILES: Dict[str, Dict[str, Any]] = {
    "mp4": {
        "ext": ".mp4",
        "vcodec": "libx264",
        "pix_fmt": "yuv420p",
        "acodec": "aac",
        "audio_rate": 48000,
        "audio_bitrate": "128k",
        "extra_args": ["-preset", "veryfast", "-crf", "20", "-movflags", "+faststart"],
    },
    "mpeg4": {
        "ext": ".mp4",
        "vcodec": "mpeg4",
        "pix_fmt": "yuv420p",
        "acodec": "aac",
        "audio_rate": 48000,
        "audio_bitrate": "128k",
        "extra_args": ["-qscale:v", "4", "-movflags", "+faststart"],
    },
    "mpeg2": {
        "ext": ".mpg",
        "vcodec": "mpeg2video",
        "pix_fmt": "yuv420p",
        "acodec": "mp2",
        "audio_rate": 48000,
        "audio_bitrate": "192k",
        "extra_args": ["-b:v", "6000k"],
    },
}

MP4_ENCODER_FALLBACK_CHAIN: Tuple[str, ...] = (
    "libx264",
    "libopenh264",
    "h264_nvenc",
    "h264_qsv",
    "h264_mf",
    "h264_videotoolbox",
    "h264_vaapi",
    "mpeg4",
)

MP4_ENCODER_EXTRA_ARGS: Dict[str, Tuple[str, ...]] = {
    "libx264": ("-preset", "veryfast", "-crf", "20", "-movflags", "+faststart"),
    "libopenh264": ("-b:v", "6000k", "-movflags", "+faststart"),
    "h264_nvenc": ("-b:v", "6000k", "-movflags", "+faststart"),
    "h264_qsv": ("-b:v", "6000k", "-movflags", "+faststart"),
    "h264_mf": ("-b:v", "6000k", "-movflags", "+faststart"),
    "h264_videotoolbox": ("-b:v", "6000k", "-movflags", "+faststart"),
    "h264_vaapi": ("-b:v", "6000k", "-movflags", "+faststart"),
    "mpeg4": ("-qscale:v", "4", "-movflags", "+faststart"),
}


def get_mp4_encoder_args(vcodec: str) -> List[str]:
    """Return ffmpeg extra video flags matched to the selected MP4 encoder."""
    key = (vcodec or "libx264").strip().lower()
    args = MP4_ENCODER_EXTRA_ARGS.get(key)
    if args is not None:
        return list(args)
    return ["-b:v", "6000k", "-movflags", "+faststart"]

_PLAYWRIGHT_FFMPEG_NAMES: Tuple[str, ...] = (
    "ffmpeg-win64.exe",
    "ffmpeg-win32.exe",
    "ffmpeg-win.exe",
    "ffmpeg-linux",
    "ffmpeg-mac",
    "ffmpeg.exe",
    "ffmpeg",
)

_INPUT_FORMAT_RE = re.compile(r"Input\s+#\d+,\s*([^,:\r\n]+(?:,[^,:\r\n]+)*?),\s*from\s+", re.IGNORECASE)
_DURATION_RE = re.compile(r"Duration:\s*(\d{2,}):(\d{2}):(\d{2}(?:\.\d+)?)", re.IGNORECASE)
_VIDEO_LINE_RE = re.compile(r"Stream\s+#\d+:\d+[^\r\n]*?:\s*Video:\s*([^\r\n]+)", re.IGNORECASE)
_AUDIO_LINE_RE = re.compile(r"Stream\s+#\d+:\d+[^\r\n]*?:\s*Audio:\s*([^\r\n]+)", re.IGNORECASE)
_DIM_RE = re.compile(r"(?:^|[,\s])(\d{2,5})x(\d{2,5})(?:[,\s\[]|$)")
_FPS_RE = re.compile(r"(\d+(?:\.\d+)?)\s*fps\b", re.IGNORECASE)
_TBR_RE = re.compile(r"(\d+(?:\.\d+)?)\s*tbr\b", re.IGNORECASE)
_AUDIO_HZ_RE = re.compile(r"(\d{4,6})\s*Hz\b", re.IGNORECASE)
_REV_NUM_RE = re.compile(r"(\d+)")


class VideoIOError(RuntimeError):
    """Structured media I/O error carrying a deterministic CLI exit code."""

    def __init__(self, message: str, exit_code: int = EXIT_INVALID_INPUT) -> None:
        super().__init__(message)
        self.exit_code = int(exit_code)


class FfmpegNotFoundError(VideoIOError):
    """Raised when none of the 4 offline ffmpeg discovery tiers locate a binary."""

    def __init__(self, message: str) -> None:
        super().__init__(message, exit_code=EXIT_MISSING_FFMPEG)


class FfmpegCapabilityError(FfmpegNotFoundError):
    """Raised when discovered ffmpeg binary lacks a required encoder or decoder (exit code 3)."""

    def __init__(self, message: str) -> None:
        super().__init__(message)


class InvalidMediaError(VideoIOError):
    """Raised when a media path is missing, unreadable, or lacks a valid video stream."""

    def __init__(self, message: str) -> None:
        super().__init__(message, exit_code=EXIT_INVALID_INPUT)


@dataclass(frozen=True)
class VideoMetadata:
    """Normalized metadata for a video container or synthetic frame stream."""

    path: str
    width: int
    height: int
    fps: float
    duration_s: float
    frame_count_est: int
    codec: str = "unknown"
    pix_fmt: str = "unknown"
    has_audio: bool = False
    audio_codec: Optional[str] = None
    audio_sample_rate: Optional[int] = None
    audio_channels: int = 0
    format_name: str = "unknown"
    probe_source: str = "ffmpeg-stderr"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "path": self.path,
            "width": self.width,
            "height": self.height,
            "fps": round(self.fps, 4),
            "duration_s": round(self.duration_s, 4),
            "frame_count_est": self.frame_count_est,
            "codec": self.codec,
            "pix_fmt": self.pix_fmt,
            "has_audio": self.has_audio,
            "audio_codec": self.audio_codec,
            "audio_sample_rate": self.audio_sample_rate,
            "audio_channels": self.audio_channels,
            "format_name": self.format_name,
            "probe_source": self.probe_source,
        }


@dataclass(frozen=True)
class FramePacket:
    """Single decoded RGB24 video frame emitted in O(1) streaming order."""

    index: int
    timestamp_s: float
    width: int
    height: int
    rgb: bytes


@dataclass(frozen=True)
class AudioTrack:
    """Mono 16-bit signed PCM audio buffer extracted from a video or synthetic clip."""

    sample_rate: int
    channels: int
    samples: "array[int]"

    @property
    def duration_s(self) -> float:
        if self.sample_rate <= 0:
            return 0.0
        return float(len(self.samples)) / float(self.sample_rate)


def _is_usable_binary(candidate: Union[str, Path, None]) -> Optional[str]:
    if not candidate:
        return None
    path = Path(str(candidate)).expanduser()
    if path.is_file():
        return str(path.resolve())
    return None


def _default_playwright_cache_dirs(env: Mapping[str, str]) -> List[Path]:
    dirs: List[Path] = []
    custom = env.get("PLAYWRIGHT_BROWSERS_PATH", "").strip()
    if custom and custom != "0":
        dirs.append(Path(custom).expanduser())
    local_app = env.get("LOCALAPPDATA", "").strip()
    if local_app:
        dirs.append(Path(local_app) / "ms-playwright")
    home = Path.home()
    dirs.append(home / "AppData" / "Local" / "ms-playwright")
    dirs.append(home / ".cache" / "ms-playwright")
    dirs.append(home / "Library" / "Caches" / "ms-playwright")
    deduped: List[Path] = []
    seen = set()
    for item in dirs:
        key = str(item)
        if key not in seen:
            seen.add(key)
            deduped.append(item)
    return deduped


def _discover_imageio_ffmpeg() -> Optional[str]:
    try:
        import imageio_ffmpeg  # type: ignore
    except Exception:
        return None
    try:
        exe = imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None
    return _is_usable_binary(exe)


def _playwright_revision_key(folder_name: str) -> Tuple[int, str]:
    nums = _REV_NUM_RE.findall(folder_name)
    rev = int(nums[-1]) if nums else -1
    return (rev, folder_name)


_FFMPEG_CODEC_CACHE: Dict[str, Optional[Dict[str, set]]] = {}
_CODEC_LINE_RE = re.compile(r"^\s*[A-Z\.]{6}\s+([A-Za-z0-9_\-]+)\b")


def _probe_ffmpeg_codecs(binary_path: str) -> Optional[Dict[str, set]]:
    """Query and cache supported encoders & decoders for an ffmpeg binary; return None if non-runnable."""
    key = str(Path(binary_path).resolve())
    if key in _FFMPEG_CODEC_CACHE:
        return _FFMPEG_CODEC_CACHE[key]
    encoders: set = set()
    decoders: set = set()
    try:
        for flag, bucket in (("-encoders", encoders), ("-decoders", decoders)):
            proc = subprocess.run(
                [key, "-hide_banner", flag],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
            )
            if proc.returncode != 0:
                _FFMPEG_CODEC_CACHE[key] = None
                return None
            for line in (proc.stdout or "").splitlines():
                m = _CODEC_LINE_RE.match(line)
                if m:
                    bucket.add(m.group(1).lower())
    except (OSError, subprocess.SubprocessError, TypeError):
        _FFMPEG_CODEC_CACHE[key] = None
        return None
    caps: Dict[str, set] = {"encoders": encoders, "decoders": decoders}
    _FFMPEG_CODEC_CACHE[key] = caps
    return caps


def _candidate_satisfies_codecs(
    binary_path: str,
    require_encoder: Optional[str],
    require_decoder: Optional[str],
    *,
    allow_unprobed_stub: bool = False,
) -> bool:
    if not require_encoder and not require_decoder:
        return True
    caps = _probe_ffmpeg_codecs(binary_path)
    if caps is None:
        return allow_unprobed_stub
    if require_encoder and require_encoder.strip().lower() not in caps.get("encoders", set()):
        return False
    if require_decoder and require_decoder.strip().lower() not in caps.get("decoders", set()):
        return False
    return True


def _discover_playwright_ffmpeg_candidates(search_paths: Sequence[Path]) -> List[str]:
    candidates: List[Tuple[Tuple[int, str], Path]] = []
    for root in search_paths:
        if not root.is_dir():
            continue
        try:
            entries = list(root.iterdir())
        except OSError:
            continue
        for entry in entries:
            if not entry.is_dir() or not entry.name.lower().startswith("ffmpeg"):
                continue
            for name in _PLAYWRIGHT_FFMPEG_NAMES:
                exe = entry / name
                if exe.is_file():
                    candidates.append((_playwright_revision_key(entry.name), exe))
                    break
    candidates.sort(key=lambda pair: pair[0], reverse=True)
    return [str(pair[1].resolve()) for pair in candidates]


def _discover_playwright_ffmpeg(search_paths: Sequence[Path]) -> Optional[str]:
    cands = _discover_playwright_ffmpeg_candidates(search_paths)
    return cands[0] if cands else None


def resolve_ffmpeg(
    explicit: Optional[str] = None,
    env: Optional[Mapping[str, str]] = None,
    search_paths: Optional[Sequence[Path]] = None,
    allow_imageio: bool = True,
    require_encoder: Optional[str] = None,
    require_decoder: Optional[str] = None,
) -> str:
    """Locate an offline ffmpeg executable via 4 deterministic tiers, filtering by required codec capabilities.

    1. Explicit path argument or PLAYTEST_FFMPEG / FFMPEG_BIN environment variables
    2. System PATH via shutil.which('ffmpeg')
    3. Optional imageio_ffmpeg package (lazy ImportError-guarded)
    4. Local Playwright browser cache (ms-playwright/ffmpeg-*)
    """
    active_env: Mapping[str, str] = os.environ if env is None else env

    # Tier 1a: Explicit CLI / caller override (never silently fall back if broken)
    if explicit is not None and str(explicit).strip():
        hit = _is_usable_binary(explicit) or shutil.which(str(explicit), path=active_env.get("PATH"))
        if hit and Path(hit).is_file():
            resolved = str(Path(hit).resolve())
            if not _candidate_satisfies_codecs(
                resolved,
                require_encoder,
                require_decoder,
                allow_unprobed_stub=True,
            ):
                need = ", ".join(x for x in (
                    f"encoder={require_encoder}" if require_encoder else "",
                    f"decoder={require_decoder}" if require_decoder else "",
                ) if x)
                raise FfmpegCapabilityError(
                    f"Explicit ffmpeg binary {resolved} lacks required capability ({need}). "
                    "Install a full ffmpeg build or pass --format mpeg4/mpeg2."
                )
            return resolved
        raise FfmpegNotFoundError(
            f"Explicit ffmpeg path not found: {explicit}. "
            "Pass a valid binary via --ffmpeg, set PLAYTEST_FFMPEG, or install ffmpeg on PATH."
        )

    ordered_candidates: List[str] = []
    seen_cands: set = set()

    def _add_cand(path_str: Optional[str]) -> None:
        if not path_str:
            return
        p = Path(path_str)
        if not p.is_file():
            return
        res = str(p.resolve())
        if res not in seen_cands:
            seen_cands.add(res)
            ordered_candidates.append(res)

    # Tier 1b: Environment variable override
    for env_key in ("PLAYTEST_FFMPEG", "FFMPEG_BIN"):
        raw = active_env.get(env_key, "").strip()
        if raw:
            _add_cand(_is_usable_binary(raw) or shutil.which(raw, path=active_env.get("PATH")))

    # Tier 2: System PATH
    _add_cand(shutil.which("ffmpeg", path=active_env.get("PATH")))

    # Tier 3: Optional imageio_ffmpeg
    if allow_imageio:
        _add_cand(_discover_imageio_ffmpeg())

    # Tier 4: Local Playwright cache (all revisions, newest first)
    pw_dirs = list(search_paths) if search_paths is not None else _default_playwright_cache_dirs(active_env)
    for pw_hit in _discover_playwright_ffmpeg_candidates(pw_dirs):
        _add_cand(pw_hit)

    if not ordered_candidates:
        raise FfmpegNotFoundError(
            "No usable ffmpeg binary discovered across all 4 offline tiers "
            "(1: --ffmpeg / PLAYTEST_FFMPEG / FFMPEG_BIN, 2: system PATH, "
            "3: optional imageio_ffmpeg, 4: local Playwright ms-playwright cache). "
            "Install ffmpeg on PATH, install imageio-ffmpeg, or set PLAYTEST_FFMPEG=/path/to/ffmpeg."
        )

    if not require_encoder and not require_decoder:
        return ordered_candidates[0]

    for cand in ordered_candidates:
        if _candidate_satisfies_codecs(cand, require_encoder, require_decoder, allow_unprobed_stub=False):
            return cand

    need = ", ".join(x for x in (
        f"encoder={require_encoder}" if require_encoder else "",
        f"decoder={require_decoder}" if require_decoder else "",
    ) if x)
    raise FfmpegCapabilityError(
        f"Discovered {len(ordered_candidates)} ffmpeg build(s) ({ordered_candidates[0]} ...), "
        f"but none support required capability ({need}). "
        "Install a full ffmpeg build (e.g. imageio-ffmpeg or system ffmpeg with libx264/h264) or set PLAYTEST_FFMPEG."
    )


def resolve_ffmpeg_with_encoder_fallback(
    explicit: Optional[str] = None,
    env: Optional[Mapping[str, str]] = None,
    search_paths: Optional[Sequence[Path]] = None,
    allow_imageio: bool = True,
    encoders: Sequence[str] = MP4_ENCODER_FALLBACK_CHAIN,
    require_decoder: Optional[str] = None,
) -> Tuple[str, str, bool]:
    """Resolve ffmpeg trying encoders in fallback order; returns (ffmpeg_bin, selected_vcodec, encoder_fallback).

    Prefers the first encoder in `encoders` (default: libx264). Only raises exit code 3
    (FfmpegCapabilityError / FfmpegNotFoundError) if no ffmpeg binary exists or none of the
    encoders in the fallback chain are supported.
    """
    chain = [str(e).strip() for e in encoders if str(e).strip()]
    if not chain:
        chain = list(MP4_ENCODER_FALLBACK_CHAIN)
    primary = chain[0]
    last_cap_err: Optional[FfmpegCapabilityError] = None
    for idx, vcodec in enumerate(chain):
        try:
            ff_bin = resolve_ffmpeg(
                explicit=explicit,
                env=env,
                search_paths=search_paths,
                allow_imageio=allow_imageio,
                require_encoder=vcodec,
                require_decoder=require_decoder,
            )
            return ff_bin, vcodec, (idx > 0 or vcodec != primary)
        except FfmpegCapabilityError as exc:
            last_cap_err = exc
            continue
    tried = ", ".join(chain)
    if last_cap_err is not None:
        raise FfmpegCapabilityError(
            f"No discovered ffmpeg build supports any encoder in fallback chain [{tried}]. "
            f"Last detail: {last_cap_err}"
        )
    raise FfmpegCapabilityError(
        f"No discovered ffmpeg build supports any encoder in fallback chain [{tried}]."
    )


def resolve_ffprobe(
    ffmpeg_bin: Optional[str] = None,
    env: Optional[Mapping[str, str]] = None,
) -> Optional[str]:
    """Optionally locate ffprobe next to ffmpeg or on PATH; returns None if absent."""
    active_env: Mapping[str, str] = os.environ if env is None else env
    if ffmpeg_bin:
        parent = Path(ffmpeg_bin).resolve().parent
        for name in ("ffprobe.exe", "ffprobe"):
            sibling = parent / name
            if sibling.is_file():
                return str(sibling)
    found = shutil.which("ffprobe", path=active_env.get("PATH"))
    if found and Path(found).is_file():
        return str(Path(found).resolve())
    return None


def parse_ffmpeg_probe_stderr(stderr_text: str, path: str = "") -> VideoMetadata:
    """Parse video/audio stream metadata directly from `ffmpeg -hide_banner -i` stderr."""
    video_match = _VIDEO_LINE_RE.search(stderr_text)
    if not video_match:
        raise InvalidMediaError(
            f"No decodable video stream found in media input: {path or '<stderr>'}"
        )
    video_desc = video_match.group(1).strip()

    dim_match = _DIM_RE.search(video_desc)
    if not dim_match:
        raise InvalidMediaError(
            f"Could not determine video dimensions from ffmpeg output for: {path or '<stderr>'}"
        )
    width = int(dim_match.group(1))
    height = int(dim_match.group(2))
    if width <= 0 or height <= 0:
        raise InvalidMediaError(f"Invalid video dimensions {width}x{height} for: {path}")

    parts = [segment.strip() for segment in video_desc.split(",") if segment.strip()]
    codec = parts[0].split()[0].lower() if parts else "unknown"
    pix_fmt = parts[1].split("(")[0].strip().lower() if len(parts) > 1 else "unknown"

    fps_match = _FPS_RE.search(video_desc) or _TBR_RE.search(video_desc)
    fps = float(fps_match.group(1)) if fps_match else 30.0
    if fps <= 0.0:
        fps = 30.0

    duration_s = 0.0
    dur_match = _DURATION_RE.search(stderr_text)
    if dur_match:
        hours = int(dur_match.group(1))
        minutes = int(dur_match.group(2))
        seconds = float(dur_match.group(3))
        duration_s = hours * 3600.0 + minutes * 60.0 + seconds

    fmt_match = _INPUT_FORMAT_RE.search(stderr_text)
    format_name = fmt_match.group(1).strip() if fmt_match else "unknown"

    audio_match = _AUDIO_LINE_RE.search(stderr_text)
    has_audio = audio_match is not None
    audio_codec: Optional[str] = None
    audio_sample_rate: Optional[int] = None
    audio_channels = 0
    if audio_match:
        audio_desc = audio_match.group(1).strip()
        audio_parts = [seg.strip() for seg in audio_desc.split(",") if seg.strip()]
        if audio_parts:
            audio_codec = audio_parts[0].split()[0].lower()
        hz_match = _AUDIO_HZ_RE.search(audio_desc)
        if hz_match:
            audio_sample_rate = int(hz_match.group(1))
        lower_audio = audio_desc.lower()
        if "mono" in lower_audio:
            audio_channels = 1
        elif "stereo" in lower_audio:
            audio_channels = 2
        else:
            audio_channels = 1

    frame_count_est = int(round(duration_s * fps)) if duration_s > 0.0 else 0
    return VideoMetadata(
        path=str(path),
        width=width,
        height=height,
        fps=fps,
        duration_s=duration_s,
        frame_count_est=frame_count_est,
        codec=codec,
        pix_fmt=pix_fmt,
        has_audio=has_audio,
        audio_codec=audio_codec,
        audio_sample_rate=audio_sample_rate,
        audio_channels=audio_channels,
        format_name=format_name,
        probe_source="ffmpeg-stderr",
    )


def _parse_ffprobe_rate(rate_text: str) -> float:
    raw = (rate_text or "").strip()
    if not raw or raw == "0/0":
        return 0.0
    if "/" in raw:
        num_s, den_s = raw.split("/", 1)
        try:
            den = float(den_s)
            return float(num_s) / den if den > 0.0 else 0.0
        except ValueError:
            return 0.0
    try:
        return float(raw)
    except ValueError:
        return 0.0


def _probe_with_ffprobe(ffprobe_bin: str, video_path: Path) -> Optional[VideoMetadata]:
    cmd = [
        ffprobe_bin,
        "-v",
        "error",
        "-show_format",
        "-show_streams",
        "-of",
        "json",
        str(video_path),
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
    except OSError:
        return None
    if proc.returncode != 0 or not proc.stdout.strip():
        return None
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return None

    streams = payload.get("streams") or []
    v_stream = next((s for s in streams if s.get("codec_type") == "video"), None)
    if not isinstance(v_stream, dict):
        return None
    a_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    fmt = payload.get("format") or {}

    width = int(v_stream.get("width") or 0)
    height = int(v_stream.get("height") or 0)
    if width <= 0 or height <= 0:
        return None

    fps = _parse_ffprobe_rate(str(v_stream.get("avg_frame_rate") or "")) or _parse_ffprobe_rate(
        str(v_stream.get("r_frame_rate") or "")
    )
    if fps <= 0.0:
        fps = 30.0

    dur_raw = v_stream.get("duration") or fmt.get("duration") or 0.0
    try:
        duration_s = float(dur_raw)
    except (TypeError, ValueError):
        duration_s = 0.0

    nb_frames_raw = v_stream.get("nb_frames")
    try:
        frame_count_est = int(nb_frames_raw) if nb_frames_raw else int(round(duration_s * fps))
    except (TypeError, ValueError):
        frame_count_est = int(round(duration_s * fps))

    has_audio = isinstance(a_stream, dict)
    audio_sr: Optional[int] = None
    audio_channels = 0
    audio_codec: Optional[str] = None
    if has_audio and isinstance(a_stream, dict):
        audio_codec = str(a_stream.get("codec_name") or "").lower() or None
        try:
            audio_sr = int(a_stream.get("sample_rate")) if a_stream.get("sample_rate") else None
        except (TypeError, ValueError):
            audio_sr = None
        try:
            audio_channels = int(a_stream.get("channels") or 1)
        except (TypeError, ValueError):
            audio_channels = 1

    return VideoMetadata(
        path=str(video_path),
        width=width,
        height=height,
        fps=fps,
        duration_s=duration_s,
        frame_count_est=frame_count_est,
        codec=str(v_stream.get("codec_name") or "unknown").lower(),
        pix_fmt=str(v_stream.get("pix_fmt") or "unknown").lower(),
        has_audio=has_audio,
        audio_codec=audio_codec,
        audio_sample_rate=audio_sr,
        audio_channels=audio_channels,
        format_name=str(fmt.get("format_name") or "unknown"),
        probe_source="ffprobe",
    )


def probe_video_metadata(
    video_path: Union[str, Path],
    ffmpeg_bin: Optional[str] = None,
    allow_ffprobe: bool = True,
) -> VideoMetadata:
    """Probe video metadata using optional ffprobe or zero-ffprobe ffmpeg stderr parsing."""
    target = Path(video_path)
    if not target.is_file() or target.stat().st_size == 0:
        raise InvalidMediaError(f"Video file does not exist or is empty: {target}")

    ff_bin = resolve_ffmpeg(explicit=ffmpeg_bin) if ffmpeg_bin else resolve_ffmpeg()
    if allow_ffprobe:
        probe_bin = resolve_ffprobe(ffmpeg_bin=ff_bin)
        if probe_bin:
            parsed = _probe_with_ffprobe(probe_bin, target)
            if parsed is not None:
                return parsed

    cmd = [ff_bin, "-hide_banner", "-i", str(target)]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            check=False,
        )
    except OSError as exc:
        raise InvalidMediaError(f"Failed to execute ffmpeg probe: {exc}") from exc

    return parse_ffmpeg_probe_stderr(proc.stderr or "", path=str(target))


def read_png_dimensions(png_path: Union[str, Path]) -> Tuple[int, int]:
    """Read (width, height) from a PNG IHDR chunk using pure stdlib."""
    raw = Path(png_path).read_bytes()
    if len(raw) < 24 or raw[:8] != b"\x89PNG\r\n\x1a\n" or raw[12:16] != b"IHDR":
        raise InvalidMediaError(f"Not a valid PNG image: {png_path}")
    width, height = struct.unpack(">II", raw[16:24])
    return int(width), int(height)


_PNG_SIG: bytes = b"\x89PNG\r\n\x1a\n"

# 5x7 crisp pixel bitmap font (each row is a 5-bit mask, MSB on the left)
_FONT_5X7: Dict[str, Tuple[int, ...]] = {
    "0": (0b01110, 0b10001, 0b10011, 0b10101, 0b11001, 0b10001, 0b01110),
    "1": (0b00100, 0b01100, 0b00100, 0b00100, 0b00100, 0b00100, 0b01110),
    "2": (0b01110, 0b10001, 0b00001, 0b00110, 0b01000, 0b10000, 0b11111),
    "3": (0b11110, 0b00001, 0b00001, 0b01110, 0b00001, 0b00001, 0b11110),
    "4": (0b00010, 0b00110, 0b01010, 0b10010, 0b11111, 0b00010, 0b00010),
    "5": (0b11111, 0b10000, 0b11110, 0b00001, 0b00001, 0b10001, 0b01110),
    "6": (0b01110, 0b10000, 0b11110, 0b10001, 0b10001, 0b10001, 0b01110),
    "7": (0b11111, 0b00001, 0b00010, 0b00100, 0b01000, 0b01000, 0b01000),
    "8": (0b01110, 0b10001, 0b10001, 0b01110, 0b10001, 0b10001, 0b01110),
    "9": (0b01110, 0b10001, 0b10001, 0b01111, 0b00001, 0b00010, 0b01100),
    "F": (0b11111, 0b10000, 0b10000, 0b11110, 0b10000, 0b10000, 0b10000),
    "f": (0b00110, 0b01001, 0b01000, 0b11100, 0b01000, 0b01000, 0b01000),
    "s": (0b00000, 0b00000, 0b01110, 0b10000, 0b01110, 0b00001, 0b11110),
    "S": (0b01111, 0b10000, 0b10000, 0b01110, 0b00001, 0b00001, 0b11110),
    ".": (0b00000, 0b00000, 0b00000, 0b00000, 0b00000, 0b01100, 0b01100),
    ":": (0b00000, 0b01100, 0b01100, 0b00000, 0b01100, 0b01100, 0b00000),
    "-": (0b00000, 0b00000, 0b00000, 0b11111, 0b00000, 0b00000, 0b00000),
    "/": (0b00001, 0b00010, 0b00100, 0b01000, 0b10000, 0b00000, 0b00000),
    " ": (0b00000, 0b00000, 0b00000, 0b00000, 0b00000, 0b00000, 0b00000),
}


def _paeth_predictor(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa = p - a if p >= a else a - p
    pb = p - b if p >= b else b - p
    pc = p - c if p >= c else c - p
    if pa <= pb and pa <= pc:
        return a
    if pb <= pc:
        return b
    return c


def _decode_png_image(png_path: Union[str, Path]) -> Tuple[int, int, int, bytearray]:
    """Decode an 8-bit non-interlaced RGB (2) or RGBA (6) PNG supporting all 5 filters (0..4)."""
    raw = Path(png_path).read_bytes()
    if len(raw) < 33 or raw[:8] != _PNG_SIG:
        raise InvalidMediaError(f"Not a valid PNG image: {png_path}")

    pos = 8
    width = 0
    height = 0
    bit_depth = 0
    color_type = -1
    interlace = 0
    idat_chunks: List[bytes] = []

    while pos + 12 <= len(raw):
        length = struct.unpack(">I", raw[pos : pos + 4])[0]
        ctype = raw[pos + 4 : pos + 8]
        data_start = pos + 8
        data_end = data_start + length
        if data_end + 4 > len(raw):
            raise InvalidMediaError(f"Truncated PNG chunk {ctype!r} in {png_path}")
        payload = raw[data_start:data_end]
        pos = data_end + 4

        if ctype == b"IHDR":
            if length < 13:
                raise InvalidMediaError(f"Malformed IHDR in {png_path}")
            width, height, bit_depth, color_type, compression, flt_method, interlace = struct.unpack(
                ">IIBBBBB", payload[:13]
            )
            if compression != 0 or flt_method != 0:
                raise InvalidMediaError(f"Unsupported PNG compression/filter method in {png_path}")
        elif ctype == b"IDAT":
            idat_chunks.append(payload)
        elif ctype == b"IEND":
            break

    if width <= 0 or height <= 0 or bit_depth != 8 or color_type not in (2, 6) or interlace != 0:
        raise InvalidMediaError(
            f"Unsupported PNG format ({width}x{height}, depth={bit_depth}, ct={color_type}, interlace={interlace})"
        )
    if not idat_chunks:
        raise InvalidMediaError(f"PNG missing IDAT payload: {png_path}")

    try:
        decompressed = zlib.decompress(b"".join(idat_chunks))
    except zlib.error as exc:
        raise InvalidMediaError(f"Corrupt PNG IDAT stream in {png_path}: {exc}") from exc

    bpp = 3 if color_type == 2 else 4
    stride = width * bpp
    expected = height * (stride + 1)
    if len(decompressed) < expected:
        raise InvalidMediaError(
            f"PNG scanline data shorter than expected ({len(decompressed)} < {expected}) in {png_path}"
        )

    out = bytearray(height * stride)
    in_off = 0
    for y in range(height):
        flt = decompressed[in_off]
        in_off += 1
        row_off = y * stride
        prev_off = (y - 1) * stride

        if flt == 0:
            out[row_off : row_off + stride] = decompressed[in_off : in_off + stride]
        elif flt == 1:
            for i in range(stride):
                left = out[row_off + i - bpp] if i >= bpp else 0
                out[row_off + i] = (decompressed[in_off + i] + left) & 0xFF
        elif flt == 2:
            if y == 0:
                out[row_off : row_off + stride] = decompressed[in_off : in_off + stride]
            else:
                for i in range(stride):
                    out[row_off + i] = (decompressed[in_off + i] + out[prev_off + i]) & 0xFF
        elif flt == 3:
            for i in range(stride):
                left = out[row_off + i - bpp] if i >= bpp else 0
                up = out[prev_off + i] if y > 0 else 0
                out[row_off + i] = (decompressed[in_off + i] + ((left + up) >> 1)) & 0xFF
        elif flt == 4:
            for i in range(stride):
                left = out[row_off + i - bpp] if i >= bpp else 0
                up = out[prev_off + i] if y > 0 else 0
                ul = out[prev_off + i - bpp] if (y > 0 and i >= bpp) else 0
                out[row_off + i] = (decompressed[in_off + i] + _paeth_predictor(left, up, ul)) & 0xFF
        else:
            raise InvalidMediaError(f"Unknown PNG scanline filter {flt} at row {y} in {png_path}")
        in_off += stride

    return width, height, color_type, out


def _png_chunk(tag: bytes, payload: bytes) -> bytes:
    crc = zlib.crc32(tag)
    crc = zlib.crc32(payload, crc) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)


def _encode_png_image(width: int, height: int, pixels: Union[bytes, bytearray], color_type: int = 2) -> bytes:
    """Encode an 8-bit RGB (2) or RGBA (6) pixel buffer into a valid PNG byte string."""
    bpp = 3 if color_type == 2 else 4
    stride = width * bpp
    raw = bytearray(height * (stride + 1))
    mv = memoryview(pixels)
    dst = 0
    for y in range(height):
        raw[dst] = 0
        dst += 1
        src = y * stride
        raw[dst : dst + stride] = mv[src : src + stride]
        dst += stride
    ihdr = struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0)
    idat = zlib.compress(bytes(raw), level=6)
    return _PNG_SIG + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", idat) + _png_chunk(b"IEND", b"")


def _draw_bitmap_label(
    buf: bytearray,
    img_w: int,
    img_h: int,
    bpp: int,
    tx: int,
    ty: int,
    tile_w: int,
    tile_h: int,
    label: str,
    scale: int = 1,
) -> None:
    """Blend a dark top-left badge and draw crisp white 5x7 bitmap text onto an RGB/RGBA buffer."""
    sc = max(1, int(scale))
    glyph_w = 5 * sc
    glyph_h = 7 * sc
    char_step = 6 * sc
    pad_x = 3 * sc
    pad_y = 3 * sc
    text_w = max(0, len(label) * char_step - sc)
    bar_w = min(tile_w, text_w + 2 * pad_x)
    bar_h = min(tile_h, glyph_h + 2 * pad_y)
    if bar_w <= 0 or bar_h <= 0:
        return

    x0 = max(0, tx)
    y0 = max(0, ty)
    x1 = min(img_w, tx + bar_w)
    y1 = min(img_h, ty + bar_h)
    stride = img_w * bpp

    # Semi-transparent dark banner (65% black overlay)
    for y in range(y0, y1):
        row_base = y * stride
        for x in range(x0, x1):
            p = row_base + x * bpp
            buf[p] = (buf[p] * 35) // 100
            buf[p + 1] = (buf[p + 1] * 35) // 100
            buf[p + 2] = (buf[p + 2] * 35) // 100

    # Crisp pure white 5x7 pixel font glyphs
    cur_x = tx + pad_x
    base_y = ty + pad_y
    clip_x1 = min(img_w, tx + tile_w)
    clip_y1 = min(img_h, ty + tile_h)
    for ch in label:
        glyph = _FONT_5X7.get(ch) or _FONT_5X7.get(ch.upper()) or _FONT_5X7[" "]
        for gy, row_mask in enumerate(glyph):
            if row_mask == 0:
                continue
            for gx in range(5):
                if row_mask & (1 << (4 - gx)):
                    px0 = cur_x + gx * sc
                    py0 = base_y + gy * sc
                    for sy in range(sc):
                        py = py0 + sy
                        if py < y0 or py >= clip_y1:
                            continue
                        r_base = py * stride
                        for sx in range(sc):
                            px = px0 + sx
                            if px < x0 or px >= clip_x1:
                                continue
                            p = r_base + px * bpp
                            buf[p] = 255
                            buf[p + 1] = 255
                            buf[p + 2] = 255
                            if bpp == 4:
                                buf[p + 3] = 255
        cur_x += char_step
        if cur_x >= clip_x1:
            break


def stamp_contact_sheet_png(
    png_path: Union[str, Path],
    tiles: Sequence[Mapping[str, Any]],
    cols: int,
    rows: int,
    *,
    padding: int = 2,
    margin: int = 2,
    scale: int = 1,
) -> Tuple[int, int]:
    """Stamp `F0123 2.05s` top-left frame badges onto an 8-bit RGB/RGBA contact-sheet PNG via pure stdlib."""
    target = Path(png_path)
    img_w, img_h, color_type, buf = _decode_png_image(target)
    bpp = 3 if color_type == 2 else 4
    c_cnt = max(1, int(cols))
    r_cnt = max(1, int(rows))
    pad = max(0, int(padding))
    mar = max(0, int(margin))
    tile_w = max(1, (img_w - 2 * mar - max(0, c_cnt - 1) * pad) // c_cnt)
    tile_h = max(1, (img_h - 2 * mar - max(0, r_cnt - 1) * pad) // r_cnt)

    for idx, tile in enumerate(tiles):
        row = int(tile.get("row", idx // c_cnt))
        col = int(tile.get("col", idx % c_cnt))
        if row < 0 or row >= r_cnt or col < 0 or col >= c_cnt:
            continue
        frame_idx = int(tile.get("frame_index", idx))
        ts = float(tile.get("timestamp_s", 0.0))
        label = f"F{frame_idx:04d} {ts:.2f}s"
        tx = mar + col * (tile_w + pad)
        ty = mar + row * (tile_h + pad)
        _draw_bitmap_label(buf, img_w, img_h, bpp, tx, ty, tile_w, tile_h, label, scale=scale)

    encoded = _encode_png_image(img_w, img_h, buf, color_type=color_type)
    target.write_bytes(encoded)
    return img_w, img_h


def _read_exact(stream: Any, size: int) -> bytes:
    chunks: List[bytes] = []
    remaining = size
    while remaining > 0:
        block = stream.read(remaining)
        if not block:
            break
        chunks.append(block)
        remaining -= len(block)
    return b"".join(chunks)


def _terminate_process_safely(proc: subprocess.Popen[Any]) -> None:
    try:
        if proc.stdout is not None:
            proc.stdout.close()
    except OSError:
        pass
    try:
        if proc.stderr is not None:
            proc.stderr.close()
    except OSError:
        pass
    if proc.poll() is None:
        try:
            proc.terminate()
            proc.wait(timeout=2.0)
        except Exception:
            try:
                proc.kill()
                proc.wait(timeout=2.0)
            except Exception:
                pass
    else:
        try:
            proc.wait(timeout=1.0)
        except Exception:
            pass


def _find_system_font_file() -> Optional[str]:
    candidates: List[Path] = []
    windir = os.environ.get("WINDIR", "").strip()
    if windir:
        fonts_dir = Path(windir) / "Fonts"
        candidates.extend(
            [
                fonts_dir / "consola.ttf",
                fonts_dir / "arial.ttf",
                fonts_dir / "segoeui.ttf",
            ]
        )
    candidates.extend(
        [
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"),
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
            Path("/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf"),
            Path("/System/Library/Fonts/Menlo.ttc"),
            Path("/System/Library/Fonts/Helvetica.ttc"),
        ]
    )
    for path in candidates:
        if path.is_file():
            return str(path)
    return None


def _escape_ffmpeg_filter_path(path_str: str) -> str:
    return path_str.replace("\\", "/").replace(":", "\\:").replace("'", "\\'")


class MediaRuntimeAdapter:
    """Seam 1 interface for streaming video frames, PCM audio, and contact sheets."""

    def probe_metadata(self) -> VideoMetadata:
        raise NotImplementedError

    def iter_rgb_frames(
        self,
        width: int = 160,
        height: int = 90,
        fps: Optional[float] = None,
        max_frames: Optional[int] = None,
    ) -> Iterator[FramePacket]:
        raise NotImplementedError

    def extract_audio_pcm(self, sample_rate: int = 16000) -> Optional[AudioTrack]:
        raise NotImplementedError

    def iter_audio_chunks(
        self,
        sample_rate: int = 16000,
        chunk_samples: int = 4096,
    ) -> Iterator["array[int]"]:
        """Stream mono s16le PCM audio in bounded O(1)-memory chunks."""
        track = self.extract_audio_pcm(sample_rate=sample_rate)
        if track is None or not track.samples:
            return
        step = max(256, int(chunk_samples))
        total = len(track.samples)
        for off in range(0, total, step):
            yield track.samples[off : off + step]

    def render_contact_sheet(
        self,
        out_png: Union[str, Path],
        start_frame: int = 0,
        count: int = 24,
        cols: int = 6,
        rows: int = 4,
        tile_width: int = 240,
        fps: Optional[float] = None,
        annotate: bool = True,
        sidecar_json: Optional[Union[str, Path]] = None,
    ) -> Dict[str, Any]:
        raise NotImplementedError


class FfmpegSubprocessAdapter(MediaRuntimeAdapter):
    """Real ffmpeg subprocess adapter with O(1) streaming decode and native contact sheets."""

    def __init__(
        self,
        video_path: Union[str, Path],
        ffmpeg_bin: Optional[str] = None,
    ) -> None:
        self.video_path = Path(video_path)
        req_dec = "h264" if self.video_path.suffix.lower() in (".mp4", ".mov", ".m4v") else None
        self.ffmpeg_bin = resolve_ffmpeg(explicit=ffmpeg_bin, require_decoder=req_dec)
        self._meta_cache: Optional[VideoMetadata] = None

    def probe_metadata(self) -> VideoMetadata:
        if self._meta_cache is None:
            self._meta_cache = probe_video_metadata(
                self.video_path,
                ffmpeg_bin=self.ffmpeg_bin,
                allow_ffprobe=True,
            )
        return self._meta_cache

    def iter_rgb_frames(
        self,
        width: int = 160,
        height: int = 90,
        fps: Optional[float] = None,
        max_frames: Optional[int] = None,
    ) -> Iterator[FramePacket]:
        if width <= 0 or height <= 0:
            raise InvalidMediaError(f"Invalid decode dimensions: {width}x{height}")
        meta = self.probe_metadata()
        effective_fps = float(fps) if (fps is not None and fps > 0.0) else meta.fps
        if effective_fps <= 0.0:
            effective_fps = 30.0

        filters = [f"scale={width}:{height}:flags=bilinear"]
        if fps is not None and fps > 0.0:
            filters.insert(0, f"fps={fps:g}")

        cmd = [
            self.ffmpeg_bin,
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(self.video_path),
            "-vf",
            ",".join(filters),
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "pipe:1",
        ]
        frame_bytes = width * height * 3
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=frame_bytes * 2,
        )
        idx = 0
        try:
            assert proc.stdout is not None
            while True:
                if max_frames is not None and idx >= max_frames:
                    break
                buf = _read_exact(proc.stdout, frame_bytes)
                if len(buf) < frame_bytes:
                    break
                yield FramePacket(
                    index=idx,
                    timestamp_s=float(idx) / effective_fps,
                    width=width,
                    height=height,
                    rgb=buf,
                )
                idx += 1
        finally:
            _terminate_process_safely(proc)

    def iter_audio_chunks(
        self,
        sample_rate: int = 16000,
        chunk_samples: int = 4096,
    ) -> Iterator["array[int]"]:
        """Stream mono s16le PCM audio from ffmpeg stdout in fixed-size O(1)-memory chunks."""
        meta = self.probe_metadata()
        if not meta.has_audio:
            return
        if sample_rate <= 0:
            raise InvalidMediaError(f"Invalid sample_rate: {sample_rate}")
        step = max(256, int(chunk_samples))
        chunk_bytes = step * 2
        cmd = [
            self.ffmpeg_bin,
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(self.video_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            str(int(sample_rate)),
            "-f",
            "s16le",
            "pipe:1",
        ]
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        try:
            assert proc.stdout is not None
            carry = b""
            while True:
                raw = proc.stdout.read(chunk_bytes)
                if not raw:
                    break
                if carry:
                    raw = carry + raw
                    carry = b""
                rem = len(raw) % 2
                if rem:
                    carry = raw[-1:]
                    raw = raw[:-1]
                if not raw:
                    continue
                pcm = array("h")
                pcm.frombytes(raw)
                if sys.byteorder != "little":
                    pcm.byteswap()
                yield pcm
        finally:
            _terminate_process_safely(proc)

    def extract_audio_pcm(self, sample_rate: int = 16000) -> Optional[AudioTrack]:
        meta = self.probe_metadata()
        if not meta.has_audio:
            return None
        pcm = array("h")
        for chunk in self.iter_audio_chunks(sample_rate=sample_rate):
            pcm.extend(chunk)
        if not pcm:
            return None
        return AudioTrack(sample_rate=int(sample_rate), channels=1, samples=pcm)

    def render_contact_sheet(
        self,
        out_png: Union[str, Path],
        start_frame: int = 0,
        count: int = 24,
        cols: int = 6,
        rows: int = 4,
        tile_width: int = 240,
        fps: Optional[float] = None,
        annotate: bool = True,
        sidecar_json: Optional[Union[str, Path]] = None,
    ) -> Dict[str, Any]:
        meta = self.probe_metadata()
        out_path = Path(out_png)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        sidecar_path = Path(sidecar_json) if sidecar_json else out_path.with_suffix(".json")

        safe_start = max(0, int(start_frame))
        max_tiles = max(1, int(cols) * int(rows))
        safe_count = max(1, min(int(count), max_tiles))
        end_frame = safe_start + safe_count - 1
        eff_fps = float(fps) if (fps is not None and fps > 0.0) else meta.fps
        if eff_fps <= 0.0:
            eff_fps = 30.0

        def _build_vf(with_text: bool) -> str:
            chain: List[str] = []
            if fps is not None and fps > 0.0:
                chain.append(f"fps={fps:g}")
            chain.append(f"select='between(n\\,{safe_start}\\,{end_frame})'")
            chain.append("setpts=N/FRAME_RATE/TB")
            chain.append(f"scale={int(tile_width)}:-2:flags=bilinear")
            if with_text:
                chain.append("drawbox=x=0:y=0:w=iw:h=18:color=black@0.65:t=fill")
                font_file = _find_system_font_file()
                font_opt = (
                    f"fontfile='{_escape_ffmpeg_filter_path(font_file)}':"
                    if font_file
                    else ""
                )
                label_expr = f"f%{{eif\\:n+{safe_start}\\:d}}"
                chain.append(
                    f"drawtext={font_opt}text='{label_expr}':x=4:y=3:fontsize=12:fontcolor=white"
                )
            chain.append(f"tile={int(cols)}x{int(rows)}:padding=2:margin=2:color=black")
            return ",".join(chain)

        def _run_ffmpeg_sheet(with_text: bool) -> Tuple[int, str]:
            cmd = [
                self.ffmpeg_bin,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(self.video_path),
                "-vf",
                _build_vf(with_text),
                "-frames:v",
                "1",
                str(out_path),
            ]
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=60,
                check=False,
            )
            return proc.returncode, (proc.stderr or "").strip()

        used_annotate = bool(annotate)
        annotation_backend = "ffmpeg_drawtext" if used_annotate else "none"
        fallback_reason: Optional[str] = None
        drawtext_failed = False
        rc, err = _run_ffmpeg_sheet(with_text=used_annotate)
        if rc != 0 and used_annotate:
            fallback_reason = err or "drawtext unavailable"
            drawtext_failed = True
            used_annotate = False
            annotation_backend = "none"
            rc, err = _run_ffmpeg_sheet(with_text=False)

        if rc != 0 or not out_path.is_file() or out_path.stat().st_size == 0:
            raise InvalidMediaError(
                f"Failed to render contact sheet {out_path}: {err or 'empty output'}"
            )

        png_w, png_h = read_png_dimensions(out_path)
        tiles: List[Dict[str, Any]] = []
        for idx in range(safe_count):
            frame_idx = safe_start + idx
            tiles.append(
                {
                    "slot": idx,
                    "row": idx // int(cols),
                    "col": idx % int(cols),
                    "frame_index": frame_idx,
                    "timestamp_s": round(float(frame_idx) / eff_fps, 4),
                }
            )
        if annotate and drawtext_failed:
            try:
                png_w, png_h = stamp_contact_sheet_png(
                    out_path,
                    tiles=tiles,
                    cols=int(cols),
                    rows=int(rows),
                    padding=2,
                    margin=2,
                )
                used_annotate = True
                annotation_backend = "python_bitmap_fallback"
            except InvalidMediaError:
                used_annotate = False
                annotation_backend = "none"

        sidecar_payload: Dict[str, Any] = {
            "source_video": str(self.video_path),
            "sheet_png": str(out_path),
            "width": png_w,
            "height": png_h,
            "cols": int(cols),
            "rows": int(rows),
            "start_frame": safe_start,
            "end_frame": end_frame,
            "fps": round(eff_fps, 4),
            "annotated": used_annotate,
            "annotation_backend": annotation_backend,
            "fallback_reason": fallback_reason,
            "tiles": tiles,
        }
        with sidecar_path.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(sidecar_payload, ensure_ascii=False, indent=2) + "\n")
        return {
            "sheet_png": str(out_path),
            "sidecar_json": str(sidecar_path),
            "width": png_w,
            "height": png_h,
            "tile_count": len(tiles),
            "start_frame": safe_start,
            "end_frame": end_frame,
            "annotated": used_annotate,
            "annotation_backend": annotation_backend,
            "fallback_reason": fallback_reason,
        }


def _resize_rgb_nearest(
    rgb: bytes,
    src_w: int,
    src_h: int,
    dst_w: int,
    dst_h: int,
) -> bytes:
    if src_w == dst_w and src_h == dst_h:
        return rgb
    out = bytearray(dst_w * dst_h * 3)
    x_map = [min(src_w - 1, (x * src_w) // dst_w) * 3 for x in range(dst_w)]
    for y in range(dst_h):
        sy = min(src_h - 1, (y * src_h) // dst_h)
        src_row_base = sy * src_w * 3
        dst_row_base = y * dst_w * 3
        for x, sx_off in enumerate(x_map):
            s_idx = src_row_base + sx_off
            d_idx = dst_row_base + x * 3
            out[d_idx : d_idx + 3] = rgb[s_idx : s_idx + 3]
    return bytes(out)


class SyntheticFrameStreamAdapter(MediaRuntimeAdapter):
    """Pure in-memory MediaRuntimeAdapter requiring zero ffmpeg installation."""

    def __init__(
        self,
        frames: Sequence[bytes],
        width: int,
        height: int,
        fps: float = 60.0,
        audio: Optional[AudioTrack] = None,
        name: str = "synthetic",
    ) -> None:
        if width <= 0 or height <= 0:
            raise InvalidMediaError(f"Invalid synthetic dimensions: {width}x{height}")
        if not frames:
            raise InvalidMediaError("SyntheticFrameStreamAdapter requires at least 1 frame")
        expected = width * height * 3
        for idx, frame in enumerate(frames):
            if len(frame) != expected:
                raise InvalidMediaError(
                    f"Synthetic frame {idx} length {len(frame)} != expected {expected}"
                )
        self._frames = list(frames)
        self._width = int(width)
        self._height = int(height)
        self._fps = float(fps) if fps > 0.0 else 60.0
        self._audio = audio
        self._name = name

    def probe_metadata(self) -> VideoMetadata:
        duration_s = float(len(self._frames)) / self._fps
        return VideoMetadata(
            path=self._name,
            width=self._width,
            height=self._height,
            fps=self._fps,
            duration_s=duration_s,
            frame_count_est=len(self._frames),
            codec="rawvideo",
            pix_fmt="rgb24",
            has_audio=self._audio is not None,
            audio_codec="pcm_s16le" if self._audio is not None else None,
            audio_sample_rate=self._audio.sample_rate if self._audio is not None else None,
            audio_channels=self._audio.channels if self._audio is not None else 0,
            format_name="synthetic-memory",
            probe_source="memory",
        )

    def iter_rgb_frames(
        self,
        width: int = 160,
        height: int = 90,
        fps: Optional[float] = None,
        max_frames: Optional[int] = None,
    ) -> Iterator[FramePacket]:
        target_w = int(width) if width > 0 else self._width
        target_h = int(height) if height > 0 else self._height
        step = 1
        out_fps = self._fps
        if fps is not None and fps > 0.0 and fps < self._fps:
            step = max(1, int(round(self._fps / fps)))
            out_fps = self._fps / float(step)
        emitted = 0
        for raw_idx in range(0, len(self._frames), step):
            if max_frames is not None and emitted >= max_frames:
                break
            rgb = _resize_rgb_nearest(
                self._frames[raw_idx],
                self._width,
                self._height,
                target_w,
                target_h,
            )
            yield FramePacket(
                index=emitted,
                timestamp_s=float(emitted) / out_fps,
                width=target_w,
                height=target_h,
                rgb=rgb,
            )
            emitted += 1

    def extract_audio_pcm(self, sample_rate: int = 16000) -> Optional[AudioTrack]:
        if self._audio is None:
            return None
        if sample_rate == self._audio.sample_rate:
            return self._audio
        src = self._audio.samples
        src_rate = self._audio.sample_rate
        dst_len = max(1, int(round(len(src) * float(sample_rate) / float(src_rate))))
        resampled = array("h", [0] * dst_len)
        ratio = float(len(src)) / float(dst_len)
        for i in range(dst_len):
            s_idx = min(len(src) - 1, int(i * ratio))
            resampled[i] = src[s_idx]
        return AudioTrack(sample_rate=int(sample_rate), channels=1, samples=resampled)

    def render_contact_sheet(
        self,
        out_png: Union[str, Path],
        start_frame: int = 0,
        count: int = 24,
        cols: int = 6,
        rows: int = 4,
        tile_width: int = 240,
        fps: Optional[float] = None,
        annotate: bool = True,
        sidecar_json: Optional[Union[str, Path]] = None,
    ) -> Dict[str, Any]:
        out_path = Path(out_png)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        sidecar_path = Path(sidecar_json) if sidecar_json else out_path.with_suffix(".json")
        sidecar_path.parent.mkdir(parents=True, exist_ok=True)

        c_cnt = max(1, int(cols))
        r_cnt = max(1, int(rows))
        safe_start = max(0, min(len(self._frames) - 1, int(start_frame)))
        safe_count = max(1, min(int(count), c_cnt * r_cnt, len(self._frames) - safe_start))
        eff_fps = float(fps) if (fps is not None and fps > 0.0) else self._fps
        if eff_fps <= 0.0:
            eff_fps = 30.0

        tile_w = max(16, int(tile_width))
        tile_h = max(9, int(round(float(tile_w) * float(self._height) / float(max(1, self._width)))))
        if tile_h % 2 != 0:
            tile_h += 1
        padding = 2
        margin = 2
        sheet_w = 2 * margin + c_cnt * tile_w + max(0, c_cnt - 1) * padding
        sheet_h = 2 * margin + r_cnt * tile_h + max(0, r_cnt - 1) * padding
        canvas = bytearray(sheet_w * sheet_h * 3)
        sheet_stride = sheet_w * 3
        tile_stride = tile_w * 3

        tiles: List[Dict[str, Any]] = []
        for idx in range(safe_count):
            frame_idx = safe_start + idx
            row = idx // c_cnt
            col = idx % c_cnt
            tiles.append(
                {
                    "slot": idx,
                    "row": row,
                    "col": col,
                    "frame_index": frame_idx,
                    "timestamp_s": round(float(frame_idx) / eff_fps, 4),
                }
            )
            resized = _resize_rgb_nearest(self._frames[frame_idx], self._width, self._height, tile_w, tile_h)
            tx = margin + col * (tile_w + padding)
            ty = margin + row * (tile_h + padding)
            for y in range(tile_h):
                dst_off = (ty + y) * sheet_stride + tx * 3
                src_off = y * tile_stride
                canvas[dst_off : dst_off + tile_stride] = resized[src_off : src_off + tile_stride]

        out_path.write_bytes(_encode_png_image(sheet_w, sheet_h, canvas, color_type=2))
        used_annotate = False
        annotation_backend = "none"
        fallback_reason: Optional[str] = "in-memory renderer"
        if annotate:
            stamp_contact_sheet_png(
                out_path,
                tiles=tiles,
                cols=c_cnt,
                rows=r_cnt,
                padding=padding,
                margin=margin,
            )
            used_annotate = True
            annotation_backend = "python_bitmap_fallback"
            fallback_reason = "in-memory adapter using python bitmap fallback"

        payload = {
            "source_video": self._name,
            "sheet_png": str(out_path),
            "width": sheet_w,
            "height": sheet_h,
            "cols": c_cnt,
            "rows": r_cnt,
            "start_frame": safe_start,
            "end_frame": safe_start + safe_count - 1,
            "fps": round(eff_fps, 4),
            "annotated": used_annotate,
            "annotation_backend": annotation_backend,
            "fallback_reason": fallback_reason,
            "tiles": tiles,
        }
        with sidecar_path.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(json.dumps(payload, ensure_ascii=False, indent=2) + "\n")
        return {
            "sheet_png": str(out_path),
            "sidecar_json": str(sidecar_path),
            "width": sheet_w,
            "height": sheet_h,
            "tile_count": len(tiles),
            "start_frame": safe_start,
            "end_frame": safe_start + safe_count - 1,
            "annotated": used_annotate,
            "annotation_backend": annotation_backend,
            "fallback_reason": fallback_reason,
        }


def _fill_rect(
    buf: bytearray,
    width: int,
    height: int,
    x0: int,
    y0: int,
    x1: int,
    y1: int,
    color: Tuple[int, int, int],
) -> None:
    cx0 = max(0, min(width, x0))
    cx1 = max(0, min(width, x1))
    cy0 = max(0, min(height, y0))
    cy1 = max(0, min(height, y1))
    if cx1 <= cx0 or cy1 <= cy0:
        return
    span = cx1 - cx0
    row_bytes = bytes(color) * span
    stride = width * 3
    for y in range(cy0, cy1):
        base = y * stride + cx0 * 3
        buf[base : base + span * 3] = row_bytes


def _shift_region(
    buf: bytearray,
    width: int,
    height: int,
    y_start: int,
    dx: int,
    dy: int,
    fill: Tuple[int, int, int] = (20, 24, 32),
) -> None:
    if dx == 0 and dy == 0:
        return
    stride = width * 3
    region_h = height - y_start
    if region_h <= 0:
        return
    snap = bytes(buf[y_start * stride : height * stride])
    blank_row = bytes(fill) * width
    for row in range(region_h):
        src_row = row - dy
        dst_base = (y_start + row) * stride
        if src_row < 0 or src_row >= region_h:
            buf[dst_base : dst_base + stride] = blank_row
            continue
        src_base = src_row * stride
        if dx == 0:
            buf[dst_base : dst_base + stride] = snap[src_base : src_base + stride]
        elif dx > 0:
            shift = min(width, dx)
            keep = width - shift
            buf[dst_base : dst_base + shift * 3] = bytes(fill) * shift
            if keep > 0:
                buf[dst_base + shift * 3 : dst_base + stride] = snap[src_base : src_base + keep * 3]
        else:
            shift = min(width, -dx)
            keep = width - shift
            if keep > 0:
                buf[dst_base : dst_base + keep * 3] = snap[src_base + shift * 3 : src_base + stride]
            buf[dst_base + keep * 3 : dst_base + stride] = bytes(fill) * shift


def _make_background_frame(
    width: int,
    height: int,
    scroll_x: int,
    base_rgb: Tuple[int, int, int],
    stripe_rgb: Tuple[int, int, int],
    hud_ratio: float = 0.10,
) -> bytearray:
    buf = bytearray(bytes(base_rgb) * (width * height))
    hud_h = max(4, int(round(height * hud_ratio)))
    step_x = max(12, width // 10)
    bar_w = max(4, step_x // 3)
    offset = scroll_x % step_x
    for x in range(-step_x, width + step_x, step_x):
        _fill_rect(buf, width, height, x + offset, hud_h, x + offset + bar_w, height, stripe_rgb)
    # Horizontal horizon band for vertical 1D projection tracking
    mid_y = hud_h + (height - hud_h) // 2
    _fill_rect(buf, width, height, 0, mid_y - 3, width, mid_y + 3, (base_rgb[0] + 24, base_rgb[1] + 28, base_rgb[2] + 34))
    # Stable top HUD strip
    _fill_rect(buf, width, height, 0, 0, width, hud_h, (18, 22, 30))
    _fill_rect(buf, width, height, 6, 3, max(12, width // 4), max(5, hud_h - 3), (60, 190, 120))
    _fill_rect(buf, width, height, width - max(18, width // 5), 3, width - 6, max(5, hud_h - 3), (210, 170, 60))
    return buf


def _add_sine_burst(
    samples: "array[int]",
    sample_rate: int,
    start_s: float,
    dur_s: float,
    freq_hz: float,
    amplitude: int,
    decay: bool = True,
) -> None:
    start_i = max(0, int(round(start_s * sample_rate)))
    count = max(1, int(round(dur_s * sample_rate)))
    end_i = min(len(samples), start_i + count)
    two_pi_f = 2.0 * math.pi * freq_hz / float(sample_rate)
    for i in range(start_i, end_i):
        t = float(i - start_i) / float(max(1, count))
        env = math.exp(-4.5 * t) if decay else 1.0
        val = samples[i] + int(round(amplitude * env * math.sin(two_pi_f * (i - start_i))))
        if val > 32000:
            val = 32000
        elif val < -32000:
            val = -32000
        samples[i] = val


class SyntheticVideoFactory:
    """Deterministic procedural generator for the 6 canonical v1.1 test clips."""

    PRESETS: Tuple[str, ...] = (
        "smooth_action",
        "freeze_stutter",
        "puppet_2fps",
        "static_card_board",
        "flash_overexpose",
        "hitfeel_combat",
    )

    def __init__(self, ffmpeg_bin: Optional[str] = None) -> None:
        self._ffmpeg_bin = ffmpeg_bin

    @classmethod
    def generate_preset_data(
        cls,
        preset: str,
        width: int = 320,
        height: int = 180,
        audio_sample_rate: int = 16000,
    ) -> Tuple[List[bytes], float, AudioTrack]:
        """Generate deterministic RGB24 frames, fps, and synced mono PCM for a preset."""
        if preset not in cls.PRESETS:
            raise InvalidMediaError(f"Unknown synthetic video preset: {preset}")

        if preset == "smooth_action":
            fps = 60.0
            n_frames = 120
            frames: List[bytes] = []
            for f in range(n_frames):
                buf = _make_background_frame(width, height, f * 2, (28, 36, 52), (44, 58, 82))
                cx = int(width * 0.15 + (width * 0.65) * (f / float(n_frames - 1)))
                cy = int(height * 0.52 + math.sin(f * 0.25) * (height * 0.12))
                rw = max(12, width // 11)
                rh = max(16, height // 5)
                _fill_rect(buf, width, height, cx - rw // 2, cy - rh // 2, cx + rw // 2, cy + rh // 2, (235, 165, 55))
                if 35 <= f <= 42 or 85 <= f <= 92:
                    vx = cx + rw // 2 + 8
                    _fill_rect(buf, width, height, vx, cy - rh // 2, vx + rw, cy + rh // 2, (20, 225, 215))
                frames.append(bytes(buf))
            total_samples = int(round((n_frames / fps) * audio_sample_rate))
            pcm = array("h", [0] * total_samples)
            for beat in (0.15, 0.58, 1.05, 1.42):
                _add_sine_burst(pcm, audio_sample_rate, beat, 0.28, 440.0, 9000, decay=True)
            return frames, fps, AudioTrack(audio_sample_rate, 1, pcm)

        if preset == "freeze_stutter":
            fps = 60.0
            n_frames = 120
            frames = []
            frozen_frame: Optional[bytes] = None
            black_frame = bytes((2, 2, 2)) * (width * height)
            for f in range(n_frames):
                if 30 <= f <= 59 and frozen_frame is not None:
                    frames.append(frozen_frame)
                    continue
                if 60 <= f <= 62:
                    frames.append(black_frame)
                    continue
                buf = _make_background_frame(width, height, f * 2, (30, 38, 54), (48, 60, 86))
                cx = int(width * 0.15 + (width * 0.65) * (f / float(n_frames - 1)))
                cy = int(height * 0.55)
                rw = max(12, width // 11)
                rh = max(16, height // 5)
                _fill_rect(buf, width, height, cx - rw // 2, cy - rh // 2, cx + rw // 2, cy + rh // 2, (220, 110, 75))
                raw = bytes(buf)
                if f == 29:
                    frozen_frame = raw
                frames.append(raw)
            total_samples = int(round((n_frames / fps) * audio_sample_rate))
            pcm = array("h", [0] * total_samples)
            _add_sine_burst(pcm, audio_sample_rate, 0.05, 0.35, 360.0, 8000, decay=True)
            _add_sine_burst(pcm, audio_sample_rate, 1.25, 0.45, 360.0, 8000, decay=True)
            return frames, fps, AudioTrack(audio_sample_rate, 1, pcm)

        if preset == "puppet_2fps":
            fps = 60.0
            n_frames = 120
            frames = []
            cached: Optional[bytes] = None
            for f in range(n_frames):
                if f % 30 == 0 or cached is None:
                    step_idx = f // 30
                    buf = _make_background_frame(width, height, step_idx * 18, (32, 34, 48), (52, 56, 76))
                    cx = int(width * (0.20 + 0.18 * step_idx))
                    cy = int(height * 0.56)
                    rw = max(14, width // 10)
                    rh = max(18, height // 5)
                    _fill_rect(buf, width, height, cx - rw // 2, cy - rh // 2, cx + rw // 2, cy + rh // 2, (190, 140, 235))
                    cached = bytes(buf)
                frames.append(cached)
            total_samples = int(round((n_frames / fps) * audio_sample_rate))
            pcm = array("h", [0] * total_samples)
            for beat in (0.0, 0.5, 1.0, 1.5):
                _add_sine_burst(pcm, audio_sample_rate, beat, 0.12, 300.0, 7000, decay=True)
            return frames, fps, AudioTrack(audio_sample_rate, 1, pcm)

        if preset == "static_card_board":
            fps = 30.0
            n_frames = 90
            frames = []
            # Completely static board covering >75% of the 16x9 grid
            static_board = _make_background_frame(width, height, 0, (24, 52, 42), (30, 66, 54))
            # Static card slots along left/right edges
            _fill_rect(static_board, width, height, 8, height // 4, width // 6, (height * 3) // 4, (58, 86, 72))
            _fill_rect(static_board, width, height, (width * 5) // 6, height // 4, width - 8, (height * 3) // 4, (58, 86, 72))
            board_bytes = bytes(static_board)
            center_x0 = int(width * 0.40)
            center_x1 = int(width * 0.60)
            center_y0 = int(height * 0.36)
            center_y1 = int(height * 0.64)
            card_w = max(10, (center_x1 - center_x0) // 2)
            card_h = max(12, (center_y1 - center_y0) // 2)
            for f in range(n_frames):
                buf = bytearray(board_bytes)
                phase = (f % 30) / 29.0
                cx = int(center_x0 + (center_x1 - center_x0 - card_w) * phase)
                cy = int(center_y0 + (center_y1 - center_y0 - card_h) * (0.5 + 0.4 * math.sin(phase * math.pi)))
                tone = (235, 205, 110) if (f % 30) < 15 else (110, 210, 240)
                _fill_rect(buf, width, height, cx, cy, cx + card_w, cy + card_h, tone)
                frames.append(bytes(buf))
            total_samples = int(round((n_frames / fps) * audio_sample_rate))
            pcm = array("h", [0] * total_samples)
            for beat in (0.1, 1.1, 2.1):
                _add_sine_burst(pcm, audio_sample_rate, beat, 0.18, 520.0, 7500, decay=True)
            return frames, fps, AudioTrack(audio_sample_rate, 1, pcm)

        if preset == "flash_overexpose":
            fps = 60.0
            n_frames = 120
            frames = []
            flash_starts = (10, 18, 26, 34, 42, 50)
            flash_set = set()
            for st in flash_starts:
                flash_set.add(st)
                flash_set.add(st + 1)
            white_frame = bytes((252, 252, 252)) * (width * height)
            for f in range(n_frames):
                if f in flash_set:
                    frames.append(white_frame)
                    continue
                buf = _make_background_frame(width, height, f, (22, 26, 36), (34, 40, 56))
                cx = int(width * 0.2 + (width * 0.5) * (f / float(n_frames - 1)))
                cy = int(height * 0.55)
                _fill_rect(buf, width, height, cx, cy - 12, cx + 22, cy + 12, (200, 90, 90))
                frames.append(bytes(buf))
            total_samples = int(round((n_frames / fps) * audio_sample_rate))
            pcm = array("h", [0] * total_samples)
            for st in flash_starts:
                _add_sine_burst(pcm, audio_sample_rate, st / fps, 0.08, 880.0, 18000, decay=True)
            return frames, fps, AudioTrack(audio_sample_rate, 1, pcm)

        # preset == "hitfeel_combat"
        fps = 60.0
        n_frames = 180
        frames = []
        hud_h = max(4, int(round(height * 0.10)))
        hits: Tuple[Dict[str, Any], ...] = (
            {
                "start": 30,
                "hitstop": 2,
                "flash_radius": max(10, width // 14),
                "shake": [(2, 0), (-1, 0)],
                "knockback": 8,
                "amp": 9000,
                "freq": 320.0,
            },
            {
                "start": 85,
                "hitstop": 4,
                "flash_radius": max(16, width // 9),
                "shake": [(4, -2), (-3, 2), (2, -1), (-2, 1), (1, 0), (0, 0)],
                "knockback": 18,
                "amp": 16500,
                "freq": 220.0,
            },
            {
                "start": 140,
                "hitstop": 6,
                "flash_radius": max(24, width // 6),
                "shake": [(7, -4), (-6, 3), (5, -3), (-4, 2), (3, -2), (-2, 1), (1, -1), (0, 0)],
                "knockback": 30,
                "amp": 26000,
                "freq": 140.0,
            },
        )
        enemy_x_offset = 0
        frozen_actor_phase = 0.0
        for f in range(n_frames):
            in_hitstop = False
            active_flash_r = 0
            shake_dx = 0
            shake_dy = 0
            for hit in hits:
                rel_f = f - hit["start"]
                if 0 <= rel_f < hit["hitstop"]:
                    in_hitstop = True
                if rel_f in (0, 1):
                    active_flash_r = max(active_flash_r, hit["flash_radius"])
                if 0 <= rel_f < len(hit["shake"]):
                    shake_dx, shake_dy = hit["shake"][rel_f]
                if rel_f == hit["hitstop"]:
                    enemy_x_offset += hit["knockback"]
            if not in_hitstop:
                frozen_actor_phase += 1.0

            scroll = int(frozen_actor_phase)
            buf = _make_background_frame(width, height, scroll, (26, 32, 46), (48, 58, 80), hud_ratio=0.10)
            # Add distinct arena pillars for strong 1D projection features
            for px in (width // 4, width // 2, (width * 3) // 4):
                _fill_rect(buf, width, height, px - 5, hud_h + 6, px + 5, height - 8, (64, 78, 108))

            hero_x = int(width * 0.28 + math.sin(frozen_actor_phase * 0.14) * 10)
            hero_y = int(height * 0.58)
            enemy_x = min(width - 26, int(width * 0.56) + enemy_x_offset)
            enemy_y = int(height * 0.58)
            actor_w = max(12, width // 14)
            actor_h = max(20, height // 4)
            _fill_rect(
                buf,
                width,
                height,
                hero_x - actor_w // 2,
                hero_y - actor_h // 2,
                hero_x + actor_w // 2,
                hero_y + actor_h // 2,
                (70, 180, 240),
            )
            enemy_color = (248, 248, 248) if active_flash_r > 0 else (225, 78, 78)
            _fill_rect(
                buf,
                width,
                height,
                enemy_x - actor_w // 2,
                enemy_y - actor_h // 2,
                enemy_x + actor_w // 2,
                enemy_y + actor_h // 2,
                enemy_color,
            )
            if active_flash_r > 0:
                fx = (hero_x + enemy_x) // 2 + actor_w // 3
                fy = enemy_y
                _fill_rect(
                    buf,
                    width,
                    height,
                    fx - active_flash_r,
                    max(hud_h + 1, fy - active_flash_r // 2),
                    fx + active_flash_r,
                    min(height - 1, fy + active_flash_r // 2),
                    (250, 244, 210),
                )
            # Apply camera shake strictly below top HUD so HUD stays rock-solid
            if shake_dx != 0 or shake_dy != 0:
                _shift_region(buf, width, height, hud_h, shake_dx, shake_dy)
            frames.append(bytes(buf))

        total_samples = int(round((n_frames / fps) * audio_sample_rate))
        pcm = array("h", [0] * total_samples)
        for hit in hits:
            _add_sine_burst(
                pcm,
                audio_sample_rate,
                hit["start"] / fps,
                0.16,
                hit["freq"],
                hit["amp"],
                decay=True,
            )
        return frames, fps, AudioTrack(audio_sample_rate, 1, pcm)

    @classmethod
    def build_memory_adapter(
        cls,
        preset: str,
        width: int = 160,
        height: int = 90,
        audio_sample_rate: int = 16000,
    ) -> SyntheticFrameStreamAdapter:
        """Build a zero-ffmpeg in-memory adapter for any of the 6 canonical presets."""
        frames, fps, audio = cls.generate_preset_data(
            preset,
            width=width,
            height=height,
            audio_sample_rate=audio_sample_rate,
        )
        return SyntheticFrameStreamAdapter(
            frames=frames,
            width=width,
            height=height,
            fps=fps,
            audio=audio,
            name=f"synthetic://{preset}",
        )

    def create_video(
        self,
        preset: str,
        out_path: Union[str, Path],
        fmt: str = "mp4",
        width: int = 320,
        height: int = 180,
        include_audio: bool = True,
    ) -> Dict[str, Any]:
        """Encode a deterministic synthetic preset into a real playable video file via ffmpeg."""
        if fmt not in RECORDING_FORMAT_PROFILES:
            raise InvalidMediaError(f"Unsupported format profile: {fmt}")
        profile = RECORDING_FORMAT_PROFILES[fmt]
        if fmt == "mp4":
            ff_bin, selected_vcodec, encoder_fallback = resolve_ffmpeg_with_encoder_fallback(
                explicit=self._ffmpeg_bin,
                encoders=MP4_ENCODER_FALLBACK_CHAIN,
            )
            extra_args = get_mp4_encoder_args(selected_vcodec)
        else:
            selected_vcodec = str(profile["vcodec"])
            encoder_fallback = False
            ff_bin = resolve_ffmpeg(explicit=self._ffmpeg_bin, require_encoder=selected_vcodec)
            extra_args = list(profile["extra_args"])
        frames, fps, audio = self.generate_preset_data(
            preset,
            width=width,
            height=height,
            audio_sample_rate=int(profile["audio_rate"]),
        )
        target = Path(out_path)
        target.parent.mkdir(parents=True, exist_ok=True)

        pcm_tmp_path: Optional[Path] = None
        try:
            cmd: List[str] = [
                ff_bin,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-s",
                f"{width}x{height}",
                "-r",
                f"{fps:g}",
                "-i",
                "pipe:0",
            ]
            if include_audio:
                with tempfile.NamedTemporaryFile(suffix=".pcm", delete=False) as tf:
                    pcm_tmp_path = Path(tf.name)
                    pcm_out = array("h", audio.samples)
                    if sys.byteorder != "little":
                        pcm_out.byteswap()
                    tf.write(pcm_out.tobytes())
                cmd.extend(
                    [
                        "-f",
                        "s16le",
                        "-ar",
                        str(audio.sample_rate),
                        "-ac",
                        "1",
                        "-i",
                        str(pcm_tmp_path),
                    ]
                )
            cmd.extend(
                [
                    "-c:v",
                    selected_vcodec,
                    "-pix_fmt",
                    str(profile["pix_fmt"]),
                ]
            )
            cmd.extend(extra_args)
            if include_audio:
                cmd.extend(
                    [
                        "-c:a",
                        str(profile["acodec"]),
                        "-b:a",
                        str(profile["audio_bitrate"]),
                        "-shortest",
                    ]
                )
            else:
                cmd.append("-an")
            cmd.append(str(target))

            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            try:
                assert proc.stdin is not None
                for frame in frames:
                    proc.stdin.write(frame)
                proc.stdin.close()
                _out, err = proc.communicate(timeout=60)
            except Exception:
                _terminate_process_safely(proc)
                raise

            if proc.returncode != 0 or not target.is_file() or target.stat().st_size == 0:
                err_text = (err or b"").decode("utf-8", errors="replace").strip()
                raise InvalidMediaError(
                    f"Synthetic ffmpeg encode failed for preset={preset} fmt={fmt}: {err_text}"
                )
        finally:
            if pcm_tmp_path is not None and pcm_tmp_path.exists():
                try:
                    pcm_tmp_path.unlink()
                except OSError:
                    pass

        return {
            "preset": preset,
            "path": str(target),
            "format": fmt,
            "vcodec": selected_vcodec,
            "encoder_fallback": encoder_fallback,
            "width": width,
            "height": height,
            "fps": fps,
            "frame_count": len(frames),
            "include_audio": include_audio,
            "size_bytes": target.stat().st_size,
        }


def iter_rgb_frames(
    video_path: Union[str, Path],
    width: int = 160,
    height: int = 90,
    fps: Optional[float] = None,
    max_frames: Optional[int] = None,
    ffmpeg_bin: Optional[str] = None,
) -> Iterator[FramePacket]:
    """Convenience wrapper streaming RGB24 frames from a video file."""
    adapter = FfmpegSubprocessAdapter(video_path, ffmpeg_bin=ffmpeg_bin)
    return adapter.iter_rgb_frames(width=width, height=height, fps=fps, max_frames=max_frames)


def extract_audio_pcm(
    video_path: Union[str, Path],
    sample_rate: int = 16000,
    ffmpeg_bin: Optional[str] = None,
) -> Optional[AudioTrack]:
    """Convenience wrapper extracting mono s16le PCM audio (or None if silent)."""
    adapter = FfmpegSubprocessAdapter(video_path, ffmpeg_bin=ffmpeg_bin)
    return adapter.extract_audio_pcm(sample_rate=sample_rate)


def render_contact_sheet(
    video_path: Union[str, Path],
    out_png: Union[str, Path],
    start_frame: int = 0,
    count: int = 24,
    cols: int = 6,
    rows: int = 4,
    tile_width: int = 240,
    fps: Optional[float] = None,
    annotate: bool = True,
    sidecar_json: Optional[Union[str, Path]] = None,
    ffmpeg_bin: Optional[str] = None,
) -> Dict[str, Any]:
    """Convenience wrapper rendering a native ffmpeg Contact Sheet PNG + sidecar JSON."""
    adapter = FfmpegSubprocessAdapter(video_path, ffmpeg_bin=ffmpeg_bin)
    return adapter.render_contact_sheet(
        out_png=out_png,
        start_frame=start_frame,
        count=count,
        cols=cols,
        rows=rows,
        tile_width=tile_width,
        fps=fps,
        annotate=annotate,
        sidecar_json=sidecar_json,
    )
