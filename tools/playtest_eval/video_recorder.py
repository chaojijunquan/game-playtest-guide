#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Cross-platform native ffmpeg desktop/window recorder with anti-orphan & size guards.

Supports:
- Windows: `gdigrab` (`desktop` or `title=<window_title>`) + optional `dshow` audio
- macOS: `avfoundation` (`<screen>:none` or `<screen>:0`)
- Linux: `x11grab` (`:0.0`) + optional `pulse` audio
- Formats: `mp4` (default H.264 yuv420p), `mpeg4` (.mp4/.mpg), `mpeg2` (.mpg)
- `--dry-run`: builds and returns full executable command metadata without launching ffmpeg
- Runtime guards: memory headroom check, zero-byte empty recording guard, max-size circuit
  breaker, and graceful `q\\n` shutdown in `try/finally` to flush MP4 `moov` atom cleanly.

Pure Python 3.9+ standard library (zero third-party dependencies).
"""

from __future__ import annotations

import ctypes
from pathlib import Path
import shlex
import subprocess
import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Union

from playtest_eval import schema
from playtest_eval import video_io


EXIT_OK: int = 0
EXIT_RECORD_ERROR: int = 2
EXIT_RUNTIME_UNAVAILABLE: int = 3


class RecordConfigError(video_io.VideoIOError):
    """Raised on invalid recording arguments or unsupported platform/format combinations."""

    def __init__(self, message: str, exit_code: int = EXIT_RECORD_ERROR) -> None:
        super().__init__(message, exit_code=exit_code)


class RecordingGuardError(video_io.VideoIOError):
    """Raised when empty-recording, max-size, or low-memory safety guards trip."""

    def __init__(
        self,
        message: str,
        *,
        reason: str,
        exit_code: int = EXIT_RECORD_ERROR,
    ) -> None:
        super().__init__(message, exit_code=exit_code)
        self.reason = reason


def default_fps_for_genre(genre: Optional[str] = None, hit_feel: Optional[str] = None) -> int:
    """Select default capture FPS from genre profile (60fps for action/platformer/shooter/pvp-party, 30fps otherwise)."""
    hf = (hit_feel or "auto").strip().lower()
    if hf == "on":
        return 60
    if not genre:
        return 30
    g = schema.normalize_genre(genre, default="action")
    try:
        profiles = (schema.load_rules_json().get("video_dynamic_eval") or {}).get("genre_profiles") or {}
        prof = profiles.get(g)
        if isinstance(prof, dict) and prof.get("default_record_fps") is not None:
            return int(prof["default_record_fps"])
    except Exception:
        pass
    if g in ("action", "platformer", "shooter", "pvp-party"):
        return 60
    return 30


def check_available_memory_mb(platform_name: Optional[str] = None) -> Optional[float]:
    """Best-effort stdlib-only check of available system RAM in MB (returns None if unavailable)."""
    plat = (platform_name or sys.platform).lower()
    if plat.startswith("win"):
        try:
            class _MemoryStatusEx(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = _MemoryStatusEx()
            stat.dwLength = ctypes.sizeof(_MemoryStatusEx)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):  # type: ignore[attr-defined]
                return round(float(stat.ullAvailPhys) / (1024.0 * 1024.0), 1)
        except Exception:
            return None
        return None

    if plat.startswith("linux"):
        meminfo = Path("/proc/meminfo")
        if meminfo.is_file():
            try:
                for line in meminfo.read_text(encoding="utf-8", errors="replace").splitlines():
                    if line.startswith("MemAvailable:"):
                        parts = line.split()
                        if len(parts) >= 2:
                            return round(float(parts[1]) / 1024.0, 1)
            except OSError:
                return None
        return None

    return None


def validate_recorded_file(
    out_path: Union[str, Path],
    *,
    max_size_mb: float = 1024.0,
    min_bytes: int = 1,
) -> Dict[str, Any]:
    """Validate that a recorded video exists, is non-empty, and respects the max-size cap."""
    target = Path(out_path)
    if not target.is_file():
        raise RecordingGuardError(
            f"Recorded output file missing: {target}",
            reason="empty_recording",
            exit_code=EXIT_RECORD_ERROR,
        )
    size_bytes = target.stat().st_size
    if size_bytes < int(min_bytes):
        raise RecordingGuardError(
            f"Empty 0-byte recording detected: {target}",
            reason="empty_recording",
            exit_code=EXIT_RECORD_ERROR,
        )
    limit_bytes = int(max(1.0, float(max_size_mb)) * 1024.0 * 1024.0)
    if size_bytes > limit_bytes:
        raise RecordingGuardError(
            f"Recorded file {target} ({size_bytes} bytes) exceeded max_size_mb={max_size_mb}",
            reason="size_limit_exceeded",
            exit_code=EXIT_RECORD_ERROR,
        )
    return {
        "ok": True,
        "path": str(target),
        "size_bytes": size_bytes,
        "size_mb": round(float(size_bytes) / (1024.0 * 1024.0), 4),
    }


def _format_command_for_display(cmd: Sequence[str]) -> str:
    return " ".join(shlex.quote(str(tok)) for tok in cmd)


def build_record_command(
    out_path: Union[str, Path],
    *,
    duration: float = 30.0,
    fps: Optional[int] = None,
    genre: Optional[str] = None,
    hit_feel: Optional[str] = None,
    source: str = "auto",
    window_title: Optional[str] = None,
    fmt: str = "mp4",
    audio: str = "none",
    audio_device: Optional[str] = None,
    display: str = ":0.0",
    screen_index: str = "1",
    platform_name: Optional[str] = None,
    ffmpeg_bin: Optional[str] = None,
) -> Dict[str, Any]:
    """Construct a cross-platform native ffmpeg screen-capture command without executing it."""
    fmt_key = (fmt or "mp4").strip().lower()
    if fmt_key not in video_io.RECORDING_FORMAT_PROFILES:
        raise RecordConfigError(
            f"Unsupported recording format: {fmt_key}. Allowed: mp4, mpeg4, mpeg2."
        )
    if duration is not None and float(duration) <= 0.0:
        raise RecordConfigError(f"Recording duration must be > 0, got {duration}")
    if fps is not None and (isinstance(fps, bool) or int(fps) <= 0):
        raise RecordConfigError(f"Recording fps must be > 0, got {fps}")

    capture_fps = int(fps) if (fps is not None and int(fps) > 0) else default_fps_for_genre(genre, hit_feel)
    src_mode = (source or "auto").strip().lower()
    if src_mode not in ("auto", "desktop", "window"):
        raise RecordConfigError(f"Unsupported capture source: {src_mode}. Allowed: auto, desktop, window.")
    audio_mode = (audio or "none").strip().lower()
    if audio_mode not in ("none", "auto"):
        raise RecordConfigError(f"Unsupported audio mode: {audio_mode}. Allowed: none, auto.")

    plat = (platform_name or sys.platform).strip().lower()
    profile = video_io.RECORDING_FORMAT_PROFILES[fmt_key]

    # R2-P1-9: platform & parameter legality checks strictly precede ffmpeg/encoder discovery,
    # so illegal window-capture arguments deterministically exit 2 even in encoder-less environments.
    if plat.startswith("win"):
        platform_label = "windows"
        if src_mode == "window" and (not window_title or not str(window_title).strip()):
            raise RecordConfigError("Windows window capture requires --window-title <title>.")
    elif plat == "darwin" or plat.startswith("mac"):
        platform_label = "macos"
        if src_mode == "window" or (window_title is not None and str(window_title).strip()):
            raise RecordConfigError(
                "macOS (avfoundation) does not support single-window capture (--source window / --window-title); "
                "use --source desktop explicitly or capture a named window on Windows (gdigrab)."
            )
    elif plat.startswith("linux"):
        platform_label = "linux"
        if src_mode == "window" or (window_title is not None and str(window_title).strip()):
            raise RecordConfigError(
                "Linux (x11grab) does not support single-window capture by title (--source window / --window-title); "
                "use --source desktop explicitly or capture a named window on Windows (gdigrab)."
            )
    else:
        raise RecordConfigError(f"Unsupported platform for screen recording: {plat}")

    if fmt_key == "mp4":
        resolved_ff, selected_vcodec, encoder_fallback = video_io.resolve_ffmpeg_with_encoder_fallback(
            explicit=ffmpeg_bin,
            encoders=video_io.MP4_ENCODER_FALLBACK_CHAIN,
        )
        vcodec_extra_args = video_io.get_mp4_encoder_args(selected_vcodec)
    else:
        selected_vcodec = str(profile["vcodec"])
        encoder_fallback = False
        resolved_ff = video_io.resolve_ffmpeg(explicit=ffmpeg_bin, require_encoder=selected_vcodec)
        vcodec_extra_args = list(profile["extra_args"])
    target = Path(out_path)

    cmd: List[str] = [resolved_ff, "-hide_banner", "-loglevel", "warning", "-y"]
    has_audio_input = False
    warnings: List[str] = []

    if plat.startswith("win"):
        if src_mode == "window":
            title_clean = str(window_title).strip()
            grab_target = f"title={title_clean}"
        elif src_mode == "auto" and window_title and str(window_title).strip():
            title_clean = str(window_title).strip()
            grab_target = f"title={title_clean}"
        else:
            title_clean = ""
            grab_target = "desktop"
        if title_clean and any(ord(ch) > 127 for ch in title_clean):
            warnings.append(
                "Windows gdigrab 窗口标题包含非 ASCII 字符，实测易匹配失败（退出码 2）；"
                "建议改为纯 ASCII 窗口标题，或对 Web 游戏优先使用浏览器驱动录屏（playtest_driver.mjs）。"
            )
        cmd.extend(["-f", "gdigrab", "-framerate", str(capture_fps), "-i", grab_target])
        if audio_mode == "auto" and audio_device and str(audio_device).strip():
            cmd.extend(["-f", "dshow", "-i", f"audio={str(audio_device).strip()}"])
            has_audio_input = True
    elif plat == "darwin" or plat.startswith("mac"):
        a_sel = "0" if audio_mode == "auto" else "none"
        cmd.extend(["-f", "avfoundation", "-framerate", str(capture_fps), "-i", f"{screen_index}:{a_sel}"])
        has_audio_input = audio_mode == "auto"
    else:
        cmd.extend(["-f", "x11grab", "-framerate", str(capture_fps), "-i", display])
        if audio_mode == "auto":
            cmd.extend(["-f", "pulse", "-i", str(audio_device or "default")])
            has_audio_input = True

    if duration is not None:
        cmd.extend(["-t", f"{float(duration):g}"])

    cmd.extend(["-c:v", selected_vcodec, "-pix_fmt", str(profile["pix_fmt"])])
    cmd.extend(vcodec_extra_args)
    if has_audio_input:
        cmd.extend(
            [
                "-c:a",
                str(profile["acodec"]),
                "-ar",
                str(profile["audio_rate"]),
                "-b:a",
                str(profile["audio_bitrate"]),
            ]
        )
    else:
        cmd.append("-an")
    cmd.append(str(target))

    return {
        "command": cmd,
        "command_str": _format_command_for_display(cmd),
        "platform": platform_label,
        "out_path": str(target),
        "format": fmt_key,
        "vcodec": selected_vcodec,
        "encoder_fallback": encoder_fallback,
        "pix_fmt": str(profile["pix_fmt"]),
        "fps": capture_fps,
        "duration_s": float(duration),
        "source": src_mode,
        "window_title": window_title,
        "has_audio_input": has_audio_input,
        "ffmpeg_bin": resolved_ff,
        "warnings": warnings,
    }


def _graceful_stop_ffmpeg(proc: Any, wait_sec: float = 3.0) -> None:
    """Send 'q\\n' to ffmpeg stdin so MP4 moov atom finalizes cleanly; escalate to terminate/kill on timeout."""
    if proc.poll() is not None:
        return
    stdin = getattr(proc, "stdin", None)
    if stdin is not None:
        try:
            stdin.write(b"q\n")
            stdin.flush()
        except Exception:
            pass
    try:
        proc.wait(timeout=wait_sec)
        return
    except Exception:
        pass
    try:
        proc.terminate()
        proc.wait(timeout=2.0)
    except Exception:
        try:
            proc.kill()
            proc.wait(timeout=2.0)
        except Exception:
            pass


def record_screen(
    out_path: Union[str, Path],
    *,
    duration: float = 30.0,
    fps: Optional[int] = None,
    genre: Optional[str] = None,
    hit_feel: Optional[str] = None,
    source: str = "auto",
    window_title: Optional[str] = None,
    fmt: str = "mp4",
    audio: str = "none",
    audio_device: Optional[str] = None,
    display: str = ":0.0",
    screen_index: str = "1",
    max_size_mb: float = 1024.0,
    min_available_mb: float = 3000.0,
    platform_name: Optional[str] = None,
    ffmpeg_bin: Optional[str] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """Record desktop/window video via native ffmpeg with anti-orphan and size circuit breakers."""
    try:
        size_limit_val = float(max_size_mb)
    except (TypeError, ValueError):
        raise RecordConfigError(f"max_size_mb must be a positive number, got {max_size_mb!r}")
    if isinstance(max_size_mb, bool) or size_limit_val <= 0.0:
        raise RecordConfigError(f"max_size_mb must be > 0, got {max_size_mb!r}")
    plan = build_record_command(
        out_path=out_path,
        duration=duration,
        fps=fps,
        genre=genre,
        hit_feel=hit_feel,
        source=source,
        window_title=window_title,
        fmt=fmt,
        audio=audio,
        audio_device=audio_device,
        display=display,
        screen_index=screen_index,
        platform_name=platform_name,
        ffmpeg_bin=ffmpeg_bin,
    )
    plan["max_size_mb"] = float(max_size_mb)
    plan["min_available_mb"] = float(min_available_mb)
    if dry_run:
        plan["dry_run"] = True
        return plan

    avail_mb = check_available_memory_mb(platform_name=platform_name)
    if avail_mb is not None and avail_mb < float(min_available_mb):
        raise RecordingGuardError(
            f"Available memory {avail_mb:.1f} MB is below min_available_mb={min_available_mb:.1f} MB.",
            reason="low_memory",
            exit_code=EXIT_RUNTIME_UNAVAILABLE,
        )

    target = Path(out_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    limit_bytes = int(max(1.0, float(max_size_mb)) * 1024.0 * 1024.0)
    hard_timeout = float(duration) + 15.0

    proc = subprocess.Popen(
        plan["command"],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    start_ts = time.monotonic()
    size_tripped = False
    timed_out = False
    stderr_tail = ""
    try:
        while proc.poll() is None:
            if target.is_file():
                try:
                    if target.stat().st_size > limit_bytes:
                        size_tripped = True
                        _graceful_stop_ffmpeg(proc, wait_sec=3.0)
                        break
                except OSError:
                    pass
            if (time.monotonic() - start_ts) > hard_timeout:
                timed_out = True
                _graceful_stop_ffmpeg(proc, wait_sec=3.0)
                break
            time.sleep(0.25)
    finally:
        _graceful_stop_ffmpeg(proc, wait_sec=3.0)
        st_err = getattr(proc, "stderr", None)
        if st_err is not None:
            try:
                raw_err = st_err.read()
                if isinstance(raw_err, bytes):
                    stderr_tail = raw_err.decode("utf-8", errors="replace").strip()[-400:]
                elif isinstance(raw_err, str):
                    stderr_tail = raw_err.strip()[-400:]
            except Exception:
                pass
        for stream_name in ("stdin", "stdout", "stderr"):
            st = getattr(proc, stream_name, None)
            if st is not None:
                try:
                    st.close()
                except Exception:
                    pass

    if size_tripped:
        raise RecordingGuardError(
            f"Recording stopped by max_size_mb={max_size_mb} circuit breaker: {target}",
            reason="size_limit_exceeded",
            exit_code=EXIT_RECORD_ERROR,
        )
    if timed_out:
        raise RecordingGuardError(
            f"Recording exceeded hard timeout ({hard_timeout:.1f}s) and was gracefully stopped: {target}",
            reason="timeout",
            exit_code=EXIT_RECORD_ERROR,
        )

    try:
        validation = validate_recorded_file(target, max_size_mb=max_size_mb, min_bytes=1)
    except RecordingGuardError as exc:
        if plan["platform"] == "windows" and plan.get("window_title"):
            hint = (
                "提示：Windows gdigrab 窗口匹配对含非 ASCII 字符或浏览器后缀的标题易失败；"
                "建议使用纯 ASCII 窗口标题，或对 Web 游戏改用浏览器驱动录屏（playtest_driver.mjs）。"
            )
            detail = f" ffmpeg stderr: {stderr_tail}" if stderr_tail else ""
            raise RecordingGuardError(
                f"{exc}。{hint}{detail}",
                reason=exc.reason,
                exit_code=exc.exit_code,
            ) from exc
        raise
    probed = video_io.probe_video_metadata(target, ffmpeg_bin=plan["ffmpeg_bin"])
    plan["dry_run"] = False
    plan["size_bytes"] = validation["size_bytes"]
    plan["size_mb"] = validation["size_mb"]
    plan["metadata"] = probed.to_dict()
    return plan
