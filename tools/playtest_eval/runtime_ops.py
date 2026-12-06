"""Runtime operations: cross-platform memory guard, Wilson sequential stopping, and static/repo probe.

Pure Python 3.9+ standard library (zero third-party dependencies).
"""

from __future__ import annotations

import ctypes
from datetime import datetime, timezone
import json
from pathlib import Path
import platform
import re
import subprocess
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple, Union

from .metrics import RunsInput, compute_metrics, validate_runs, wilson_interval
from .schema import round_half_up

PathLike = Union[str, Path]

_SKIP_DIRS = frozenset({".git", "node_modules", "__pycache__", ".venv", "venv", ".mypy_cache", ".pytest_cache"})
_WEB_EXTS = frozenset({".html", ".htm", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".css"})
_HEALTH_EXTS = frozenset({".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".sh", ".bash", ".ps1", ".yml", ".yaml"})

_EXT_URL_RE = re.compile(r"https?://[^\s'\"<>)\]]+", re.IGNORECASE)
_BENIGN_URL_PREFIXES = (
    "http://www.w3.org/",
    "https://www.w3.org/",
    "http://127.0.0.1",
    "http://localhost",
    "https://127.0.0.1",
    "https://localhost",
)

# Repo-health static flakiness patterns
_SWALLOW_EXIT_RES: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("swallow_exit_or_true", re.compile(r"\|\|\s*true\b")),
    ("swallow_exit_zero", re.compile(r"(?:\|\||;)\s*exit\s+0\b")),
    ("swallow_exit_colon", re.compile(r"\|\|\s*:(?:\s|$)")),
)
_NAKED_RANDOM_RES: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("unseeded_math_random", re.compile(r"\bMath\.random\s*\(")),
    (
        "unseeded_py_random",
        re.compile(r"\brandom\.(?:random|randint|randrange|choice|choices|uniform|shuffle|sample)\s*\("),
    ),
)
_SEED_HINT_RE = re.compile(r"\b(?:random\.seed|Random\s*\(|seedrandom|mulberry32|sfc32|xoshiro|seededRng)\b", re.IGNORECASE)
_SLEEP_RES: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("realtime_sleep_py", re.compile(r"\btime\.sleep\s*\(")),
    ("realtime_sleep_js", re.compile(r"\bsetTimeout\s*\(")),
    ("realtime_sleep_sh", re.compile(r"\b(?:sleep\s+\d+|Start-Sleep)\b")),
)
_CLOCK_RES: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("wall_clock_js", re.compile(r"\b(?:Date\.now\s*\(|new\s+Date\s*\()")),
    ("wall_clock_py", re.compile(r"\b(?:datetime\.now\s*\(|time\.time\s*\()")),
)


class _WindowsMemoryStatusEx(ctypes.Structure):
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


def get_available_memory_mb() -> Optional[float]:
    """Read currently available physical RAM in MiB using pure standard library."""
    sys_name = platform.system().lower()
    if sys_name == "windows":
        try:
            stat = _WindowsMemoryStatusEx()
            stat.dwLength = ctypes.sizeof(_WindowsMemoryStatusEx)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):  # type: ignore[attr-defined]
                return stat.ullAvailPhys / (1024.0 * 1024.0)
        except Exception:
            return None
        return None

    if sys_name == "linux":
        meminfo = Path("/proc/meminfo")
        if meminfo.is_file():
            vals: Dict[str, int] = {}
            for line in meminfo.read_text(encoding="utf-8", errors="ignore").splitlines():
                parts = line.split(":")
                if len(parts) == 2:
                    num = parts[1].strip().split()[0]
                    if num.isdigit():
                        vals[parts[0].strip()] = int(num)
            if "MemAvailable" in vals:
                return vals["MemAvailable"] / 1024.0
            if "MemFree" in vals:
                fallback = vals["MemFree"] + vals.get("Buffers", 0) + vals.get("Cached", 0)
                return fallback / 1024.0
        return None

    if sys_name == "darwin":
        try:
            out = subprocess.check_output(["vm_stat"], text=True, stderr=subprocess.DEVNULL)
            ps_match = re.search(r"page size of (\d+) bytes", out)
            page_size = int(ps_match.group(1)) if ps_match else 4096
            pages = 0
            for label in ("Pages free", "Pages inactive", "Pages speculative"):
                m = re.search(rf"{re.escape(label)}:\s+(\d+)\.", out)
                if m:
                    pages += int(m.group(1))
            if pages > 0:
                return (pages * page_size) / (1024.0 * 1024.0)
        except Exception:
            return None
    return None


def _append_journal(journal: Optional[PathLike], message: str) -> None:
    if not journal:
        return
    jpath = Path(journal)
    jpath.parent.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with jpath.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(f"{ts}\t{message}\n")


def guard_memory(
    min_available_mb: float = 3000.0,
    wait: bool = False,
    poll_s: float = 30.0,
    timeout_s: float = 0.0,
    journal: Optional[PathLike] = None,
) -> Dict[str, Any]:
    """Check available system memory; returns exit_code 0 if sufficient, else 3."""
    start = time.monotonic()
    attempts = 0
    while True:
        attempts += 1
        avail = get_available_memory_mb()
        if avail is not None and avail >= float(min_available_mb):
            msg = f"guard PASS: available={avail:.1f}MB >= min={float(min_available_mb):.1f}MB"
            _append_journal(journal, msg)
            return {
                "ok": True,
                "exit_code": 0,
                "available_mb": round_half_up(avail, 1),
                "min_available_mb": float(min_available_mb),
                "attempts": attempts,
                "platform": platform.system(),
                "message": msg,
            }

        avail_txt = f"{avail:.1f}MB" if avail is not None else "unknown"
        msg = f"guard BLOCK: available={avail_txt} < min={float(min_available_mb):.1f}MB"
        _append_journal(journal, msg)

        if not wait:
            return {
                "ok": False,
                "exit_code": 3,
                "available_mb": round_half_up(avail, 1) if avail is not None else None,
                "min_available_mb": float(min_available_mb),
                "attempts": attempts,
                "platform": platform.system(),
                "message": msg,
            }

        elapsed = time.monotonic() - start
        if timeout_s > 0 and elapsed >= timeout_s:
            timeout_msg = f"guard TIMEOUT after {elapsed:.1f}s ({msg})"
            _append_journal(journal, timeout_msg)
            return {
                "ok": False,
                "exit_code": 3,
                "available_mb": round_half_up(avail, 1) if avail is not None else None,
                "min_available_mb": float(min_available_mb),
                "attempts": attempts,
                "platform": platform.system(),
                "message": timeout_msg,
            }
        sleep_dur = max(0.05, float(poll_s))
        if timeout_s > 0:
            sleep_dur = min(sleep_dur, max(0.05, timeout_s - elapsed))
        time.sleep(sleep_dur)


def _resolve_persona_band(
    persona: str,
    config: Optional[Mapping[str, Any]],
) -> Optional[Tuple[float, float]]:
    if not isinstance(config, Mapping):
        return None
    metrics_cfg = config.get("metrics") if isinstance(config.get("metrics"), Mapping) else {}
    win_band = config.get("win_band") if isinstance(config.get("win_band"), Mapping) else {}

    p_low = persona.strip().lower()
    # Explicit `<persona>_band`
    for candidate_key in (f"{persona}_band", f"{p_low}_band"):
        b = metrics_cfg.get(candidate_key)
        if isinstance(b, Sequence) and not isinstance(b, str) and len(b) == 2:
            return (float(b[0]), float(b[1]))

    if p_low in ("mid", "medium", "中档"):
        b = metrics_cfg.get("medium_first_band") or metrics_cfg.get("mid_band")
        if isinstance(b, Sequence) and not isinstance(b, str) and len(b) == 2:
            return (float(b[0]), float(b[1]))
        if "mid_first_clear_min" in win_band and "mid_first_clear_max" in win_band:
            return (float(win_band["mid_first_clear_min"]), float(win_band["mid_first_clear_max"]))
        if "gate_first_clear_min" in win_band and "gate_first_clear_max" in win_band:
            return (float(win_band["gate_first_clear_min"]), float(win_band["gate_first_clear_max"]))
        if "mid_first_goal_min" in win_band:
            return (float(win_band["mid_first_goal_min"]), 1.0)
        if "mid_first_level_clear_min" in win_band:
            return (float(win_band["mid_first_level_clear_min"]), 1.0)

    if p_low in ("serious", "认真打"):
        b = metrics_cfg.get("serious_band")
        if isinstance(b, Sequence) and not isinstance(b, str) and len(b) == 2:
            return (float(b[0]), float(b[1]))

    return None


def sequential_check(
    runs: RunsInput,
    config: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Wilson 95% CI sequential stopping check (default 6..10 runs; exit 0=all stop, 10=continue)."""
    cfg = config if isinstance(config, Mapping) else {}
    seq_cfg = cfg.get("sequential") if isinstance(cfg.get("sequential"), Mapping) else {}
    min_runs = int(seq_cfg.get("min_runs", 6))
    max_runs = int(seq_cfg.get("max_runs", 10))

    metrics_res = compute_metrics(runs, config=cfg)
    personas_data = metrics_res.get("personas", {})

    persona_decisions: Dict[str, Dict[str, Any]] = {}
    all_stop = bool(personas_data)

    for persona, pdata in sorted(personas_data.items()):
        n = int(pdata.get("scored_runs", 0))
        outcomes = int(pdata.get("outcomes", 0))
        wins = int(pdata.get("wins", 0))
        goal_outcomes = int(pdata.get("goal_outcomes", 0))
        goals = int(pdata.get("goal_achieved", 0))

        # Use goal_rate when win outcomes absent (management/puzzle)
        if outcomes > 0:
            succ, tot = wins, outcomes
        else:
            succ, tot = goals, goal_outcomes

        lo, hi = wilson_interval(succ, tot) if tot > 0 else (0.0, 1.0)
        band = _resolve_persona_band(persona, cfg)

        if n < min_runs:
            can_stop = False
            decision = "continue"
            reason = f"已计分 {n} 局 < 最少局数 {min_runs}，须继续采样"
        elif n >= max_runs:
            can_stop = True
            decision = "stop_max_runs"
            reason = f"已达最大局数上限 {max_runs}，停止采样"
        elif band is None:
            can_stop = True
            decision = "stop_no_band"
            reason = f"无目标胜率带且已满最少局数 {min_runs}，可停止"
        else:
            b_lo, b_hi = band
            if lo >= b_lo - 1e-9 and hi <= b_hi + 1e-9:
                can_stop = True
                decision = "stop_inside_band"
                reason = f"Wilson 95% 区间 [{lo:.3f}, {hi:.3f}] 整体落在目标带 [{b_lo:.2f}, {b_hi:.2f}] 内，可提前停止"
            elif hi < b_lo - 1e-9 or lo > b_hi + 1e-9:
                can_stop = True
                decision = "stop_outside_band"
                reason = f"Wilson 95% 区间 [{lo:.3f}, {hi:.3f}] 整体落在目标带 [{b_lo:.2f}, {b_hi:.2f}] 外，可提前停止"
            else:
                can_stop = False
                decision = "continue_straddling"
                reason = f"Wilson 95% 区间 [{lo:.3f}, {hi:.3f}] 跨目标带 [{b_lo:.2f}, {b_hi:.2f}] 边界，需继续加局至上限 {max_runs}"

        if not can_stop:
            all_stop = False

        persona_decisions[persona] = {
            "scored_runs": n,
            "successes": succ,
            "total_outcomes": tot,
            "rate": round_half_up(succ / tot, 4) if tot > 0 else None,
            "wilson_95_ci": [round_half_up(lo, 4), round_half_up(hi, 4)],
            "target_band": list(band) if band is not None else None,
            "can_stop": can_stop,
            "decision": decision,
            "reason": reason,
        }

    exit_code = 0 if all_stop else 10
    return {
        "min_runs": min_runs,
        "max_runs": max_runs,
        "all_can_stop": all_stop,
        "exit_code": exit_code,
        "personas": persona_decisions,
    }


def _iter_files(target: Path) -> List[Path]:
    if target.is_file():
        return [target]
    out: List[Path] = []
    for p in sorted(target.rglob("*")):
        if any(part in _SKIP_DIRS for part in p.parts):
            continue
        if p.is_file():
            out.append(p)
    return out


def _check_localstorage_guarded(text: str) -> Tuple[int, int]:
    """Return (total_localstorage_refs, unguarded_estimate) using lightweight brace/window heuristic."""
    matches = list(re.finditer(r"\blocalStorage\b", text))
    if not matches:
        return 0, 0
    unguarded = 0
    for m in matches:
        start = max(0, m.start() - 320)
        end = min(len(text), m.end() + 320)
        window = text[start:end]
        has_try = bool(re.search(r"\btry\s*\{", window[: m.start() - start]))
        has_catch = bool(re.search(r"\bcatch\b", window[m.end() - start :]))
        if not (has_try and has_catch):
            unguarded += 1
    return len(matches), unguarded


def _parse_history_outcome(rec: Mapping[str, Any]) -> Optional[bool]:
    for key in ("passed", "pass", "ok", "success"):
        val = rec.get(key)
        if isinstance(val, bool):
            return val
    for key in ("status", "outcome", "result"):
        val = rec.get(key)
        if isinstance(val, str):
            norm = val.strip().lower()
            if norm in ("pass", "passed", "ok", "success", "green"):
                return True
            if norm in ("fail", "failed", "error", "timeout", "flaky", "red"):
                return False
    return None


def _scan_test_history(target: Path, history_dir: Optional[PathLike] = None) -> Dict[str, Any]:
    """Inspect `<target>/qa/test-history/` (or explicit `history_dir`) for historical pass-rate flakiness."""
    hist_path = Path(history_dir) if history_dir is not None else (target / "qa" / "test-history")
    if not hist_path.is_dir():
        return {
            "found": False,
            "history_dir": str(hist_path),
            "files_scanned": 0,
            "records_parsed": 0,
            "cases_evaluated": 0,
            "flaky_cases": [],
            "verdict": None,
        }

    case_stats: Dict[str, Dict[str, Any]] = {}
    files_scanned = 0
    records_parsed = 0

    def _record_case(name: str, passed: Optional[bool], run_tag: str, confirmed_flag: bool = False) -> None:
        nonlocal records_parsed
        if not name or passed is None:
            return
        records_parsed += 1
        st = case_stats.setdefault(
            name,
            {
                "passes": 0,
                "failures": 0,
                "fail_runs": set(),
                "pass_runs": set(),
                "confirmed_flag": False,
            },
        )
        if passed:
            st["passes"] += 1
            st["pass_runs"].add(run_tag)
        else:
            st["failures"] += 1
            st["fail_runs"].add(run_tag)
        if confirmed_flag:
            st["confirmed_flag"] = True

    def _ingest_entry(entry: Any, default_run_tag: str) -> None:
        nonlocal records_parsed
        if not isinstance(entry, Mapping):
            return
        run_tag = str(entry.get("run_id") or entry.get("build_id") or entry.get("cycle") or default_run_tag)
        # Nested list containers
        for list_key in ("tests", "cases", "results", "runs", "records"):
            sub_list = entry.get(list_key)
            if isinstance(sub_list, list):
                for sub_item in sub_list:
                    _ingest_entry(sub_item, run_tag)
                return

        name = str(
            entry.get("test")
            or entry.get("test_id")
            or entry.get("case")
            or entry.get("name")
            or entry.get("id")
            or entry.get("title")
            or ""
        ).strip()
        if not name:
            return

        confirmed_flag = bool(entry.get("confirmed") is True or str(entry.get("flaky_status") or "").upper() == "CONFIRMED FLAKY")

        # Support outcome array per test case
        outcomes = entry.get("outcomes") or entry.get("history")
        if isinstance(outcomes, list) and outcomes:
            for idx, item in enumerate(outcomes):
                if isinstance(item, bool):
                    _record_case(name, item, f"{run_tag}#{idx}", confirmed_flag=confirmed_flag)
                elif isinstance(item, str):
                    _record_case(name, _parse_history_outcome({"status": item}), f"{run_tag}#{idx}", confirmed_flag=confirmed_flag)
                elif isinstance(item, Mapping):
                    _record_case(
                        name,
                        _parse_history_outcome(item),
                        str(item.get("run_id") or f"{run_tag}#{idx}"),
                        confirmed_flag=confirmed_flag,
                    )
            return

        # Support pre-aggregated pass/fail counts
        p_cnt = entry.get("passes") if "passes" in entry else entry.get("pass_count")
        f_cnt = entry.get("failures") if "failures" in entry else entry.get("fail_count")
        if isinstance(p_cnt, int) and isinstance(f_cnt, int) and not isinstance(p_cnt, bool) and not isinstance(f_cnt, bool):
            for idx in range(max(0, p_cnt)):
                _record_case(name, True, f"{run_tag}#p{idx}", confirmed_flag=confirmed_flag)
            for idx in range(max(0, f_cnt)):
                _record_case(name, False, f"{run_tag}#f{idx}", confirmed_flag=confirmed_flag)
            return

        passed = _parse_history_outcome(entry)
        _record_case(name, passed, run_tag, confirmed_flag=confirmed_flag)

    for fpath in sorted(hist_path.rglob("*")):
        if not fpath.is_file() or fpath.suffix.lower() not in (".json", ".jsonl"):
            continue
        files_scanned += 1
        try:
            text = fpath.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if fpath.suffix.lower() == ".jsonl":
            for idx, raw_line in enumerate(text.splitlines(), start=1):
                line = raw_line.strip()
                if not line:
                    continue
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError:
                    continue
                _ingest_entry(obj, f"{fpath.name}:{idx}")
        else:
            try:
                obj = json.loads(text)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, list):
                for idx, item in enumerate(obj):
                    _ingest_entry(item, f"{fpath.name}:{idx}")
            elif isinstance(obj, Mapping):
                _ingest_entry(obj, fpath.name)

    if records_parsed == 0:
        return {
            "found": False,
            "history_dir": str(hist_path),
            "files_scanned": files_scanned,
            "records_parsed": 0,
            "cases_evaluated": 0,
            "flaky_cases": [],
            "verdict": None,
        }

    flaky_cases: List[Dict[str, Any]] = []
    has_confirmed = False
    for name, st in sorted(case_stats.items()):
        total = int(st["passes"]) + int(st["failures"])
        if total <= 0:
            continue
        pass_rate = st["passes"] / float(total)
        alternating = st["passes"] > 0 and st["failures"] > 0
        if pass_rate + 1e-9 < 0.95 and alternating:
            is_confirmed = bool(st["confirmed_flag"] or (st["failures"] >= 2 and len(st["fail_runs"]) >= 2))
            if is_confirmed:
                has_confirmed = True
            flaky_cases.append(
                {
                    "test": name,
                    "passes": st["passes"],
                    "failures": st["failures"],
                    "total": total,
                    "pass_rate": round_half_up(pass_rate, 4),
                    "classification": "CONFIRMED FLAKY" if is_confirmed else "SUSPECT",
                }
            )

    if has_confirmed:
        hist_verdict = "CONFIRMED FLAKY"
    elif flaky_cases:
        hist_verdict = "SUSPECT"
    else:
        hist_verdict = "NO FLAKINESS"

    return {
        "found": True,
        "history_dir": str(hist_path),
        "files_scanned": files_scanned,
        "records_parsed": records_parsed,
        "cases_evaluated": len(case_stats),
        "flaky_cases": flaky_cases,
        "verdict": hist_verdict,
    }


def _scan_repo_health(target: Path, history_dir: Optional[PathLike] = None) -> Dict[str, Any]:
    """Flakiness & swallowed-exit-code scanner: checks test history first, then static source scan."""
    history_summary = _scan_test_history(target, history_dir=history_dir)
    hits: List[Dict[str, Any]] = []
    counts: Dict[str, int] = {
        "swallowed_exit_code": 0,
        "unseeded_random": 0,
        "realtime_sleep": 0,
        "wall_clock": 0,
    }

    for fpath in _iter_files(target):
        if fpath.suffix.lower() not in _HEALTH_EXTS:
            continue
        try:
            text = fpath.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue

        rel = str(fpath.relative_to(target)) if target.is_dir() else fpath.name
        is_test_or_script = any(
            tok in rel.lower()
            for tok in ("test", "spec", "qa", "ci", "workflow", "script", ".sh", ".ps1")
        )
        has_seed_in_file = bool(_SEED_HINT_RE.search(text))

        for line_no, line in enumerate(text.splitlines(), start=1):
            stripped = line.strip()
            if not stripped or stripped.startswith(("#", "//", "/*", "*")):
                continue

            for sub_cat, pat in _SWALLOW_EXIT_RES:
                if pat.search(line):
                    counts["swallowed_exit_code"] += 1
                    hits.append(
                        {
                            "file": rel,
                            "line": line_no,
                            "category": "swallowed_exit_code",
                            "rule": sub_cat,
                            "severity": "high",
                            "snippet": stripped[:140],
                        }
                    )

            if not has_seed_in_file:
                for sub_cat, pat in _NAKED_RANDOM_RES:
                    if pat.search(line):
                        counts["unseeded_random"] += 1
                        hits.append(
                            {
                                "file": rel,
                                "line": line_no,
                                "category": "unseeded_random",
                                "rule": sub_cat,
                                "severity": "high" if is_test_or_script else "medium",
                                "snippet": stripped[:140],
                            }
                        )

            for sub_cat, pat in _SLEEP_RES:
                if pat.search(line):
                    counts["realtime_sleep"] += 1
                    hits.append(
                        {
                            "file": rel,
                            "line": line_no,
                            "category": "realtime_sleep",
                            "rule": sub_cat,
                            "severity": "high" if is_test_or_script else "low",
                            "snippet": stripped[:140],
                        }
                    )

            for sub_cat, pat in _CLOCK_RES:
                if pat.search(line):
                    counts["wall_clock"] += 1
                    hits.append(
                        {
                            "file": rel,
                            "line": line_no,
                            "category": "wall_clock",
                            "rule": sub_cat,
                            "severity": "medium" if is_test_or_script else "low",
                            "snippet": stripped[:140],
                        }
                    )

    high_hits = [h for h in hits if h["severity"] == "high"]
    active_cats = sum(1 for c in counts.values() if c > 0)

    if not hits:
        static_verdict = "NO FLAKINESS"
    elif counts["swallowed_exit_code"] > 0 or len(high_hits) > 0 or active_cats >= 3:
        static_verdict = "FLAKINESS RISK"
    else:
        static_verdict = "SUSPECT"

    # Prioritize historical pass-rate evidence when test history exists and shows flaky alternation
    if history_summary["found"] and history_summary["flaky_cases"]:
        verdict = str(history_summary["verdict"])
        verdict_source = "test_history"
    elif history_summary["found"] and static_verdict == "NO FLAKINESS":
        verdict = "NO FLAKINESS"
        verdict_source = "test_history"
    else:
        verdict = static_verdict
        verdict_source = "static_scan"

    return {
        "verdict": verdict,
        "verdict_source": verdict_source,
        "static_verdict": static_verdict,
        "history_summary": history_summary,
        "total_hits": len(hits),
        "counts_by_category": counts,
        "hits": hits,
    }


def probe_target(
    target_path: PathLike,
    runs_path: Optional[PathLike] = None,
    platform_name: Optional[str] = None,
    repo_health: bool = False,
    history_dir: Optional[PathLike] = None,
) -> Dict[str, Any]:
    """Run zero-dependency static Web/log defect probe and optional `--repo-health` flakiness scan."""
    target = Path(target_path)
    if not target.exists():
        raise FileNotFoundError(f"Probe target does not exist: {target}")

    all_files = _iter_files(target)
    total_bytes = sum(f.stat().st_size for f in all_files)
    total_mb = total_bytes / (1024.0 * 1024.0)

    html_files = [f for f in all_files if f.suffix.lower() in (".html", ".htm")]
    web_files = [f for f in all_files if f.suffix.lower() in _WEB_EXTS]

    has_viewport = False
    has_dpr = False
    has_resize = False
    external_urls: List[Dict[str, Any]] = []
    ls_total = 0
    ls_unguarded = 0

    for f in web_files:
        try:
            text = f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        rel = str(f.relative_to(target)) if target.is_dir() else f.name

        if f in html_files:
            if re.search(r'<meta[^>]+name=["\']viewport["\']', text, re.IGNORECASE):
                has_viewport = True

        if "devicePixelRatio" in text:
            has_dpr = True
        if re.search(r"addEventListener\s*\(\s*['\"]resize['\"]|onresize\b|ResizeObserver\b", text):
            has_resize = True

        t_ls, u_ls = _check_localstorage_guarded(text)
        ls_total += t_ls
        ls_unguarded += u_ls

        for url_m in _EXT_URL_RE.finditer(text):
            url = url_m.group(0).rstrip(".,;:")
            if any(url.lower().startswith(pref) for pref in _BENIGN_URL_PREFIXES):
                continue
            external_urls.append({"file": rel, "url": url})

    machine_checked: List[Dict[str, Any]] = [
        {
            "id": "package_budget",
            "status": (
                "fail"
                if (
                    (platform_name in ("wechat", "wechat_ua") and total_mb > 4.0)
                    or (platform_name == "poki" and total_mb > 8.0)
                )
                else "pass"
            ),
            "detail": f"扫描文件 {len(all_files)} 个，总大小 {total_mb:.2f} MB",
        },
        {
            "id": "html_viewport_meta",
            "status": "pass" if (has_viewport or not html_files) else "fail",
            "detail": (
                "检测到 <meta name='viewport'>"
                if has_viewport
                else ("目标不含 HTML 文件（跳过）" if not html_files else "HTML 缺少 <meta name='viewport'>")
            ),
        },
        {
            "id": "dpr_and_resize_listener",
            "status": "pass" if (has_dpr and has_resize) else ("warning" if (has_dpr or has_resize) else "fail"),
            "detail": f"devicePixelRatio={'有' if has_dpr else '缺'}，resize 监听={'有' if has_resize else '缺'}",
        },
        {
            "id": "external_urls_scan",
            "status": "fail" if (external_urls and platform_name in ("poki", "ios", "wechat", "wechat_ua")) else ("warning" if external_urls else "pass"),
            "detail": f"检出 {len(external_urls)} 处外部 HTTP/HTTPS URL",
        },
        {
            "id": "localstorage_try_catch",
            "status": "pass" if ls_unguarded == 0 else "warning",
            "detail": (
                "未使用 localStorage"
                if ls_total == 0
                else f"localStorage 共 {ls_total} 处，疑似未包 try/catch {ls_unguarded} 处"
            ),
        },
    ]

    runs_probe: Optional[Dict[str, Any]] = None
    if runs_path is not None:
        v_res = validate_runs(runs_path)
        m_res = compute_metrics(runs_path)
        msum = m_res["summary"]
        runs_probe = {
            "valid": v_res["valid"],
            "total_runs": msum["total_runs"],
            "excluded_low_fps_runs": msum["excluded_runs"],
            "errors_under_normal_load": msum["errors_under_normal_load"],
            "audio_verified": msum["audio_verified"],
            "invariant_ok": v_res["invariant_ok"],
            "invariant_violations": v_res["invariant_violations"],
        }
        machine_checked.append(
            {
                "id": "runs_errors_fps_invariants",
                "status": (
                    "fail"
                    if (msum["errors_under_normal_load"] > 0 or not v_res["invariant_ok"])
                    else ("warning" if msum["excluded_runs"] > 0 or not msum["audio_verified"] else "pass")
                ),
                "detail": (
                    f"正常负载报错={msum['errors_under_normal_load']}，低FPS排除={msum['excluded_runs']}，"
                    f"声轨={'已核验' if msum['audio_verified'] else '未测'}，不变量={'通过' if v_res['invariant_ok'] else '违规'}"
                ),
            }
        )

    requires_live_browser_or_device: List[str] = [
        "13 尺寸实机视口裁切、黑边与 UI 溢出检查（需真实浏览器/设备截图核对）",
        "渲染像素级非文字对比度 >= 3:1 与文字对比度 >= 4.5:1 核验（含阴影与伪元素）",
        "真实键鼠/触屏/手柄输入到首帧反馈 P95 帧数与吞键检测",
        "真机/最低配置实时 FPS、P95 帧时间与内存峰值采样",
        "真实录屏音轨播放与同级音效 LUFS 响度均衡核查",
        "Poki 隐身模式 / AdBlock 可玩性与 Steam Shift+Tab 覆盖层实测",
    ]

    repo_health_result = _scan_repo_health(target, history_dir=history_dir) if repo_health else None

    return {
        "target": str(target),
        "platform": platform_name,
        "summary": {
            "file_count": len(all_files),
            "total_size_mb": round_half_up(total_mb, 3),
            "html_count": len(html_files),
            "external_url_count": len(external_urls),
            "localstorage_refs": ls_total,
            "localstorage_unguarded": ls_unguarded,
        },
        "external_urls": external_urls[:50],
        "runs_probe": runs_probe,
        "machine_checked": machine_checked,
        "requires_live_browser_or_device": requires_live_browser_or_device,
        "repo_health": repo_health_result,
    }
