"""Unified argparse CLI for playtest_eval (package & standalone bundled CLI).

Pure Python 3.9+ standard library (zero third-party dependencies).
"""

from __future__ import annotations

import argparse
import inspect
import json
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional, Sequence

from .art_gate import evaluate_art_gate
from .balance_audit import audit_balance, render_balance_audit_svg
from .calibration import analyze_calibration, write_calibration_csv
from .config_loader import load_config, load_json_or_yaml, load_rules
from .gate import evaluate_gate
from .metrics import compute_metrics, load_runs, render_metrics_svg, validate_runs
from .report import generate_report
from .review import merge_review, pack_review
from .runtime_ops import guard_memory, probe_target, sequential_check
from .schema import (
    D11A_SUB_WEIGHTS,
    VALID_GENRES,
    WEIGHTS_SCHEME_A,
    combine_statuses,
    normalize_genre,
    round_half_up,
)
from .scorer import evaluate_payload, score_evaluation
from .tasks import generate_task_cards
from . import video_io
from . import video_probe
from . import video_recorder
from . import video_scorer
from .whatif import parse_set_expr, run_whatif_batch, run_whatif_single
from .advice import build_advice, render_advice_markdown


def _write_json(data: Any, out_path: Optional[str]) -> None:
    text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if out_path:
        p = Path(out_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
    else:
        sys.stdout.write(text)


def _write_text(text: str, out_path: Optional[str]) -> None:
    content = text if text.endswith("\n") else text + "\n"
    if out_path:
        p = Path(out_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
    else:
        sys.stdout.write(content)


def _load_optional_doc(path: Optional[str], is_config: bool = False) -> Optional[Any]:
    if not path:
        return None
    return load_config(path) if is_config else load_json_or_yaml(path)


def _run_self_test() -> int:
    try:
        from . import self_test as st_mod  # type: ignore[attr-defined]
    except ImportError:
        st_mod = None

    if st_mod is not None:
        if hasattr(st_mod, "run_self_test"):
            res = st_mod.run_self_test()
            return int(res) if isinstance(res, int) else (0 if res else 1)
        if hasattr(st_mod, "main"):
            return int(st_mod.main([]))

    # Built-in minimal smoke self-test when self_test.py is not yet present
    assert sum(WEIGHTS_SCHEME_A.values()) == 100
    assert sum(D11A_SUB_WEIGHTS.values()) == 100
    assert round_half_up(2.675, 2) == 2.68
    assert combine_statuses(["pass", "warning", "not_applicable"]) == "pass"
    assert combine_statuses(["pass", "untested"]) == "untested"
    assert combine_statuses(["untested", "fail"]) == "fail"

    rules = load_rules()
    all5 = {d: {"score": 5.0, "evidence": "E3"} for d in WEIGHTS_SCHEME_A}
    res_bot = evaluate_payload({"dims": all5, "calibrated": False, "platform": "steam_release"}, rules)
    assert abs(res_bot["weighted"]["total"] - 4.51) < 1e-6
    assert res_bot["gates"]["steam_release"]["status"] == "fail"

    g5_dims = {d: {"score": (5.0 if d == "D2" else 4.0), "evidence": "E3"} for d in WEIGHTS_SCHEME_A}
    res_g5 = evaluate_payload(
        {"dims": g5_dims, "not_applicable": ["D4"], "calibrated": True, "platform": "internal"},
        rules,
    )
    assert abs(res_g5["weighted"]["total"] - ((6 * 5.0 + 89 * 4.0) / 95.0)) < 1e-6

    g_mem = guard_memory(min_available_mb=1.0)
    assert g_mem["exit_code"] == 0

    print(
        "SELF-TEST SMOKE OK (built-in minimal suite; full golden self_test.py not installed yet): "
        f"bot_ceiling={res_bot['weighted']['total']}, g5={round(res_g5['weighted']['total'], 4)}"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="playtest_eval",
        description="Game Playtest Evaluation Toolkit v1.6 (Scheme A Art-First, 10 genres, B1-B6 balance-audit, zero dependencies).",
    )
    parser.add_argument(
        "--self-test",
        action="store_true",
        help="Run built-in or full self-test suite and exit.",
    )

    sub = parser.add_subparsers(dest="command", metavar="<subcommand>")

    # 1. art-gate
    p_ag = sub.add_parser("art-gate", help="Evaluate Art-First concept gate and optional live fade.")
    p_ag.add_argument("concept", help="Concept art gate JSON/YAML file.")
    p_ag.add_argument("out", nargs="?", default=None, help="Output JSON path (stdout if omitted).")
    p_ag.add_argument("--out", dest="out_opt", default=None, help="Output JSON path (named alias).")
    p_ag.add_argument("--live", default=None, help="Merged live scores JSON/YAML for fade check.")
    p_ag.add_argument("--threshold", type=float, default=4.0, help="Concept minimum per item (default 4.0).")
    p_ag.add_argument("--drop-threshold", type=float, default=0.5, help="Fade drop threshold (default 0.5).")
    p_ag.add_argument("--require-pass", action="store_true", help="Exit non-zero if gate does not pass.")

    # 2. validate
    p_val = sub.add_parser("validate", help="Validate per-run JSONL/JSON logs.")
    p_val.add_argument("runs", help="Runs JSONL/JSON file.")
    p_val.add_argument("--min-fps", type=float, default=55.0, help="Minimum average FPS for scoring.")
    p_val.add_argument("--out", default=None, help="Output JSON path.")

    # 3. metrics
    p_met = sub.add_parser("metrics", help="Compute persona metrics, Wilson 95%% CIs, and optional SVG.")
    p_met.add_argument("runs", help="Runs JSONL/JSON file.")
    p_met.add_argument("out_dir", nargs="?", default=None, help="Output directory or JSON file.")
    p_met.add_argument(
        "--out",
        "--out-dir",
        dest="out_dir_opt",
        default=None,
        help="Output directory or JSON file (named alias).",
    )
    p_met.add_argument("--config", default=None, help="Config YAML/JSON file.")
    p_met.add_argument("--previous", default=None, help="Previous metrics JSON for Wilson comparison.")
    p_met.add_argument("--svg", action="store_true", help="Also emit metrics.svg chart.")

    # 4. score
    p_sc = sub.add_parser("score", help="Compute Scheme A primary dimension scores.")
    p_sc.add_argument("metrics", help="Metrics JSON file.")
    p_sc.add_argument("out", nargs="?", default=None, help="Output primary scores JSON path.")
    p_sc.add_argument("--out", dest="out_opt", default=None, help="Output primary scores JSON path (named alias).")
    p_sc.add_argument("--config", default=None, help="Config YAML/JSON file.")
    p_sc.add_argument("--anchors", default=None, help="Anchors YAML/JSON file.")
    p_sc.add_argument("--evidence", default=None, help="Evidence YAML/JSON file.")
    p_sc.add_argument("--platform", default=None, help="Platform check JSON file.")
    p_sc.add_argument("--calibration", default=None, help="Human calibration YAML/JSON file.")
    p_sc.add_argument("--video", default=None, help="Optional video-score.json for v1.1 dynamic/hit-feel backfill.")

    # 5. pack-review
    p_pr = sub.add_parser("pack-review", help="Build anonymous blind review pack.")
    p_pr.add_argument("runs", help="Runs JSONL/JSON file.")
    p_pr.add_argument("out_dir", nargs="?", default=None, help="Output directory (or stdout if omitted).")
    p_pr.add_argument(
        "--out",
        "--out-dir",
        dest="out_dir_opt",
        default=None,
        help="Output directory (named alias).",
    )
    p_pr.add_argument("--config", default=None, help="Config YAML/JSON file.")
    p_pr.add_argument("--anchors", default=None, help="Anchors YAML/JSON file.")
    p_pr.add_argument("--evidence", default=None, help="Evidence YAML/JSON file.")
    p_pr.add_argument("--platform", default=None, help="Platform check JSON file.")
    p_pr.add_argument("--findings", default=None, help="Findings JSON file (facts only kept).")
    p_pr.add_argument(
        "--attachments",
        nargs="*",
        action="extend",
        default=[],
        help="Optional extra evidence files to copy/sanitize into out_dir/attachments/.",
    )
    p_pr.add_argument(
        "--strict",
        action="store_true",
        help="Exit code 2 if leak_warnings is non-empty.",
    )

    # 6. merge
    p_mg = sub.add_parser("merge", help="Conservatively merge primary and blind review scores.")
    p_mg.add_argument("primary", help="Primary scores JSON file.")
    p_mg.add_argument("out", nargs="?", default=None, help="Output merged JSON path.")
    p_mg.add_argument("--out", dest="out_opt", default=None, help="Output merged JSON path (named alias).")
    p_mg.add_argument("--review", required=True, help="Independent review YAML/JSON file.")
    p_mg.add_argument("--config", default=None, help="Config YAML/JSON file.")
    p_mg.add_argument("--calibration", default=None, help="Human calibration YAML/JSON file.")
    p_mg.add_argument(
        "--require-citations",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Require evidence citations in review reasons (default: True).",
    )

    # 7. gate
    p_gt = sub.add_parser("gate", help="Evaluate 7-profile platform release gate.")
    p_gt.add_argument("metrics", help="Metrics JSON file.")
    p_gt.add_argument("merged", help="Merged (or primary) scores JSON file.")
    p_gt.add_argument("out", nargs="?", default=None, help="Output gate result JSON path.")
    p_gt.add_argument("--out", dest="out_opt", default=None, help="Output gate result JSON path (named alias).")
    p_gt.add_argument("--config", default=None, help="Platform config YAML/JSON file.")
    p_gt.add_argument("--evidence", default=None, help="Evidence YAML/JSON file.")
    p_gt.add_argument("--findings", default=None, help="Findings JSON file.")
    p_gt.add_argument("--calibration", default=None, help="Human calibration YAML/JSON file.")
    p_gt.add_argument("--steam-evidence", default=None, help="Optional Steam evidence JSON/YAML.")
    p_gt.add_argument("--video", default=None, help="Optional video-score.json to merge video redline blockers.")
    p_gt.add_argument("--require-pass", action="store_true", help="Exit code 2 if gate status != pass.")

    # 8. whatif
    p_wf = sub.add_parser("whatif", help="Run single or batch what-if simulation and path-to-gate solver.")
    p_wf.add_argument("metrics", help="Metrics JSON file.")
    p_wf.add_argument("primary", help="Primary scores JSON file.")
    p_wf.add_argument("out", nargs="?", default=None, help="Output whatif JSON path.")
    p_wf.add_argument("--out", dest="out_opt", default=None, help="Output whatif JSON path (named alias).")
    p_wf.add_argument("--config", default=None, help="Config YAML/JSON file.")
    p_wf.add_argument("--anchors", default=None, help="Anchors YAML/JSON file.")
    p_wf.add_argument("--evidence", default=None, help="Evidence YAML/JSON file.")
    p_wf.add_argument("--platform", default=None, help="Platform check JSON file.")
    p_wf.add_argument("--findings", default=None, help="Findings JSON file.")
    p_wf.add_argument("--calibration", default=None, help="Human calibration YAML/JSON file.")
    p_wf.add_argument("--improvements", default=None, help="Improvements JSON file for batch simulation.")
    p_wf.add_argument("--set", dest="set_exprs", action="append", default=[], help="Single override k=v (repeatable).")

    # 8b. advise (v1.2): draft the improvement plan from scores + findings (+ video)
    p_ad = sub.add_parser("advise", help="Draft a ranked improvement plan (improvements.json + advice.md).")
    p_ad.add_argument("metrics", help="Metrics JSON file.")
    p_ad.add_argument("scores", help="Primary or merged scores JSON file.")
    p_ad.add_argument("out_dir", nargs="?", default=None, help="Output dir for improvements.json and advice.md (stdout JSON if omitted).")
    p_ad.add_argument(
        "--out",
        "--out-dir",
        dest="out_dir_opt",
        default=None,
        help="Output dir for improvements.json and advice.md (named alias).",
    )
    p_ad.add_argument("--config", default=None, help="Platform config YAML/JSON file (sets the platform line).")
    p_ad.add_argument("--evidence", default=None, help="Evidence YAML/JSON file (reasons are cited in each item).")
    p_ad.add_argument("--findings", default=None, help="Findings JSON file.")
    p_ad.add_argument("--calibration", default=None, help="Human calibration YAML/JSON file.")
    p_ad.add_argument("--video", default=None, help="Optional video-score.json to sharpen hit-feel/dynamic advice.")
    p_ad.add_argument("--gate", default=None, help="Optional gate result JSON (computed from --config when omitted).")
    p_ad.add_argument("--genre", default=None, help=f"Genre profile ({'/'.join(VALID_GENRES)} or alias).")
    p_ad.add_argument("--quality-bar", type=float, default=4.0, help="Advise on any dimension below this bar (default 4.0).")
    p_ad.add_argument("--max-items", type=int, default=15, help="Maximum ranked items to keep (default 15).")

    # 9. tasks
    p_tk = sub.add_parser("tasks", help="Generate sanitized improvement task cards (tasks/Ixx.md).")
    p_tk.add_argument("improvements", help="Improvements JSON file.")
    p_tk.add_argument("out_dir", nargs="?", default=None, help="Output directory for task cards.")
    p_tk.add_argument(
        "--out",
        "--out-dir",
        dest="out_dir_opt",
        default=None,
        help="Output directory for task cards (named alias).",
    )
    p_tk.add_argument("--whatif", default=None, help="Optional whatif-batch.json for real gain data.")
    p_tk.add_argument("--findings", default=None, help="Optional findings.json for L highlights & P0 bridging.")
    p_tk.add_argument("--project", default="<project-dir>", help="Sanitized project directory placeholder.")
    p_tk.add_argument("--force", action="store_true", help="Overwrite existing task card files.")

    # 10. report
    p_rp = sub.add_parser("report", help="Generate 10-section Markdown evaluation report.")
    p_rp.add_argument("metrics", help="Metrics JSON file.")
    p_rp.add_argument("primary", help="Primary scores JSON file.")
    p_rp.add_argument("merged", help="Merged scores JSON file.")
    p_rp.add_argument("gate", help="Gate result JSON file.")
    p_rp.add_argument("out", nargs="?", default=None, help="Output Markdown path (stdout if omitted).")
    p_rp.add_argument("--out", dest="out_opt", default=None, help="Output Markdown path (named alias).")
    p_rp.add_argument("--art-gate", default=None, help="Art-gate JSON file.")
    p_rp.add_argument("--brief", default=None, help="Brief JSON file.")
    p_rp.add_argument("--findings", default=None, help="Findings JSON file.")
    p_rp.add_argument("--improvements", default=None, help="Improvements JSON file.")
    p_rp.add_argument("--whatif", default=None, help="What-If batch JSON file.")
    p_rp.add_argument("--previous-merged", default=None, help="Previous round merged JSON for delta.")
    p_rp.add_argument("--previous-improvements", default=None, help="Previous round improvements JSON.")
    p_rp.add_argument("--calibration", default=None, help="Analyzed or raw calibration JSON/YAML.")
    p_rp.add_argument("--notes", default=None, help="Optional notes YAML/JSON.")
    p_rp.add_argument("--tier", default=None, help="Override evaluation tier (L0/L1/L2).")
    p_rp.add_argument("--video", default=None, help="Optional video-score.json for M1-M6 & E1-E8 report section.")

    # 11. calibration
    p_cal = sub.add_parser("calibration", help="Analyze 3-layer human calibration and export CSV.")
    p_cal.add_argument("calibration", help="Calibration YAML/JSON file.")
    p_cal.add_argument("out_csv", nargs="?", default=None, help="Output calibration.csv path.")
    p_cal.add_argument(
        "--out",
        "--out-csv",
        dest="out_csv_opt",
        default=None,
        help="Output calibration.csv path (named alias).",
    )
    p_cal.add_argument("--out-json", default=None, help="Optional output analysis JSON path.")
    p_cal.add_argument("--bot-scores", default=None, help="Optional primary/merged JSON for Bot vs Human diff.")
    p_cal.add_argument("--min-reviewers", type=int, default=3, help="Minimum distinct human reviewers (default 3).")

    # 12. guard
    p_gd = sub.add_parser("guard", help="Cross-platform available memory guard (exit 0=ok, 3=low).")
    p_gd.add_argument("--min-available-mb", type=float, default=None, help="Minimum available RAM in MiB (default 3000).")
    p_gd.add_argument("--wait", action="store_true", help="Wait until memory becomes available.")
    p_gd.add_argument("--poll-s", type=float, default=30.0, help="Polling interval in seconds when waiting.")
    p_gd.add_argument("--timeout-s", type=float, default=0.0, help="Timeout in seconds (0=no timeout).")
    p_gd.add_argument("--journal", default=None, help="Optional journal.log file to append status.")
    p_gd.add_argument("--config", default=None, help="Optional config YAML/JSON containing guard settings.")
    p_gd.add_argument("--out", default=None, help="Optional output JSON path.")

    # 13. sequential
    p_sq = sub.add_parser("sequential", help="Wilson 95%% CI sequential stopping check (exit 0=stop, 10=continue).")
    p_sq.add_argument("runs", help="Runs JSONL/JSON file.")
    p_sq.add_argument("--config", default=None, help="Config YAML/JSON file.")
    p_sq.add_argument("--out", default=None, help="Optional output JSON path.")

    # 14. probe
    p_pb = sub.add_parser("probe", help="Static Web/log defect probe and optional repo-health flakiness scan.")
    p_pb.add_argument("target", help="Target game build or repository path.")
    p_pb.add_argument("--runs", default=None, help="Optional runs JSONL/JSON file for log/invariant check.")
    p_pb.add_argument("--platform", default=None, help="Optional platform profile (poki/ios/wechat/steam).")
    p_pb.add_argument("--repo-health", action="store_true", help="Enable static test/source flakiness scan.")
    p_pb.add_argument("--out", default=None, help="Output JSON path.")

    # 15. record
    p_rc = sub.add_parser("record", help="Record desktop/window gameplay video via native ffmpeg.")
    p_rc.add_argument("--out", required=True, help="Output video path (.mp4 or .mpg).")
    p_rc.add_argument("--duration", type=float, default=30.0, help="Recording duration in seconds (default 30).")
    p_rc.add_argument("--fps", type=int, default=None, help="Capture frame rate (default 60 action / 30 general).")
    p_rc.add_argument("--genre", default=None, help=f"Optional genre hint for default FPS ({'/'.join(VALID_GENRES)} or alias).")
    p_rc.add_argument("--source", choices=("auto", "desktop", "window"), default="auto", help="Capture source mode.")
    p_rc.add_argument("--window", "--window-title", dest="window_title", default=None, help="Target window title.")
    p_rc.add_argument(
        "--format",
        dest="fmt",
        choices=("mp4", "h264", "mpeg4", "mpeg2"),
        default="mp4",
        help="Encoding format profile (default mp4/h264).",
    )
    p_rc.add_argument("--audio", choices=("none", "auto"), default="none", help="Audio capture mode.")
    p_rc.add_argument("--audio-device", default=None, help="Optional platform audio device name.")
    p_rc.add_argument("--max-size-mb", "--max-mb", dest="max_size_mb", type=float, default=1024.0, help="Max output size MB.")
    p_rc.add_argument("--min-available-mb", type=float, default=3000.0, help="Minimum available RAM MB.")
    p_rc.add_argument("--platform", dest="platform_name", default=None, help="Optional OS override for --dry-run.")
    p_rc.add_argument("--ffmpeg", dest="ffmpeg_bin", default=None, help="Optional explicit ffmpeg binary path.")
    p_rc.add_argument("--dry-run", action="store_true", help="Print planned command JSON without launching ffmpeg.")

    # 16. video-probe
    p_vp = sub.add_parser("video-probe", help="Single-pass O(1)-memory dual-track video forensic probe.")
    p_vp.add_argument("video", nargs="?", default=None, help="Input video file (.mp4/.mpg/.mkv/.webm/.mov/.gif).")
    p_vp.add_argument(
        "--synthetic",
        default=None,
        choices=video_io.SyntheticVideoFactory.PRESETS,
        help="Offline synthetic clip preset (zero external video required).",
    )
    p_vp.add_argument("--out-dir", default=None, help="Output directory for video-probe.json, timeline.csv, events, sheets.")
    p_vp.add_argument("--out", default=None, help="Optional single JSON output path when --out-dir is omitted.")
    p_vp.add_argument("--genre", default="action", help=f"Game genre ({'/'.join(VALID_GENRES)} or alias).")
    p_vp.add_argument("--mode", choices=("auto", "general", "hitfeel"), default="auto", help="Analysis track mode.")
    p_vp.add_argument("--hit-feel", dest="hit_feel", choices=("auto", "on", "off"), default=None, help="Hit-feel track toggle.")
    p_vp.add_argument("--fps", type=float, default=None, help="Optional decode FPS override.")
    p_vp.add_argument("--width", type=int, default=160, help="Analysis width (default 160).")
    p_vp.add_argument("--roi", default=None, help="Optional analysis ROI: x,y,w,h in source coordinates.")
    p_vp.add_argument("--around", type=float, action="append", default=[], help="Anchor timestamp(s) for contact sheets.")
    p_vp.add_argument("--span", type=int, default=24, help="Frames per contact sheet (default 24).")
    p_vp.add_argument("--max-sheets", type=int, default=6, help="Maximum contact sheets to render (default 6).")
    p_vp.add_argument("--contact-sheet", action="store_true", help="Explicitly enable contact sheet rendering.")
    p_vp.add_argument("--no-sheets", action="store_true", help="Disable contact sheet rendering.")
    p_vp.add_argument("--exclude-hud-border", action="store_true", help="Exclude top HUD row from static_area_ratio.")
    p_vp.add_argument(
        "--input-log",
        "--runs",
        dest="input_log",
        default=None,
        help="Optional runs.jsonl input telemetry reference path.",
    )
    p_vp.add_argument("--ffmpeg", dest="ffmpeg_bin", default=None, help="Optional explicit ffmpeg binary path.")

    # 17. video-score
    p_vs = sub.add_parser("video-score", help="Compute M1-M6 dynamic + E1-E8 hit-feel scorecards & Scheme A patch.")
    p_vs.add_argument("probe_pos", nargs="?", default=None, help="Input video-probe.json file.")
    p_vs.add_argument("out_pos", nargs="?", default=None, help="Optional output video-score.json path.")
    p_vs.add_argument("--probe", dest="probe_opt", default=None, help="Input video-probe.json file (named alias).")
    p_vs.add_argument("--out", dest="out_opt", default=None, help="Output video-score.json path (named alias).")
    p_vs.add_argument("--genre", default=None, help=f"Genre profile ({'/'.join(VALID_GENRES)} or alias).")
    p_vs.add_argument("--hit-feel", dest="hit_feel", choices=("auto", "on", "off"), default=None, help="Hit-feel mode toggle.")
    p_vs.add_argument("--runs", default=None, help="Optional runs.jsonl for input drop/latency correlation.")
    p_vs.add_argument("--manual", default=None, help="Optional manual overrides JSON/YAML file.")
    p_vs.add_argument("--reference", default=None, help="Optional custom evidence reference tag.")
    p_vs.add_argument("--calibrated", action="store_true", help="Mark scorecard as human-calibrated.")
    p_vs.add_argument("--require-pass", action="store_true", help="Exit code 2 if blocking video redlines exist.")

    # 18. balance-audit (v1.6)
    p_ba = sub.add_parser(
        "balance-audit",
        help="Audit B1-B6 combat balance & sawtooth difficulty curve from runs.jsonl or metrics.json.",
    )
    p_ba.add_argument("input_path", help="Runs JSONL/JSON or precomputed metrics.json file.")
    p_ba.add_argument("out", nargs="?", default=None, help="Output balance-audit JSON path (stdout if omitted).")
    p_ba.add_argument("--out", dest="out_opt", default=None, help="Output balance-audit JSON path (named alias).")
    p_ba.add_argument("--config", default=None, help="Config YAML/JSON file.")
    p_ba.add_argument("--genre", default=None, help=f"Genre profile ({'/'.join(VALID_GENRES)} or alias).")
    p_ba.add_argument("--svg", default=None, help="Optional output SVG chart path.")

    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.self_test:
        return _run_self_test()

    if not args.command:
        parser.print_help()
        return 0

    cmd = args.command

    if cmd == "art-gate":
        concept = load_json_or_yaml(args.concept)
        live = _load_optional_doc(args.live)
        res = evaluate_art_gate(
            concept,
            live_merged=live,
            threshold=args.threshold,
            drop_threshold=args.drop_threshold,
        )
        _write_json(res, args.out_opt or args.out)
        if args.require_pass and res["status"] != "pass":
            return 2
        return 0

    if cmd == "validate":
        res = validate_runs(args.runs, min_fps=args.min_fps)
        _write_json(res, args.out)
        return 0 if res["valid"] else 1

    if cmd == "metrics":
        cfg = _load_optional_doc(args.config, is_config=True)
        prev = _load_optional_doc(args.previous)
        res = compute_metrics(args.runs, config=cfg, previous=prev)
        out_dir_arg = args.out_dir_opt or args.out_dir
        if out_dir_arg:
            out_p = Path(out_dir_arg)
            if out_p.suffix.lower() == ".json":
                _write_json(res, str(out_p))
                if args.svg:
                    _write_text(render_metrics_svg(res), str(out_p.with_suffix(".svg")))
            else:
                out_p.mkdir(parents=True, exist_ok=True)
                _write_json(res, str(out_p / "metrics.json"))
                if args.svg:
                    _write_text(render_metrics_svg(res), str(out_p / "metrics.svg"))
        else:
            _write_json(res, None)
        return 0

    if cmd == "score":
        met = load_json_or_yaml(args.metrics)
        cfg = _load_optional_doc(args.config, is_config=True)
        anc = _load_optional_doc(args.anchors, is_config=True)
        ev = _load_optional_doc(args.evidence)
        plat = _load_optional_doc(args.platform)
        cal = _load_optional_doc(args.calibration)
        vid = _load_optional_doc(args.video)
        res = score_evaluation(met, cfg, anc, evidence=ev, platform=plat, calibration=cal, video_eval=vid)
        _write_json(res, args.out_opt or args.out)
        return 0

    if cmd == "pack-review":
        cfg = _load_optional_doc(args.config, is_config=True)
        anc = _load_optional_doc(args.anchors, is_config=True)
        ev = _load_optional_doc(args.evidence)
        plat = _load_optional_doc(args.platform)
        fnd = _load_optional_doc(args.findings)
        out_dir_arg = args.out_dir_opt or args.out_dir
        pack = pack_review(
            args.runs,
            cfg,
            anc,
            evidence=ev,
            platform=plat,
            findings=fnd,
            attachments=args.attachments or None,
            out_dir=out_dir_arg,
        )
        if out_dir_arg:
            out_dir = Path(out_dir_arg)
            out_dir.mkdir(parents=True, exist_ok=True)
            _write_json(pack, str(out_dir / "review-pack.json"))
            _write_json(pack["findings_facts"], str(out_dir / "findings-facts.json"))
            _write_json(pack["review_template"], str(out_dir / "review-template.json"))
            _write_text(pack["review_instructions"], str(out_dir / "review-instructions.md"))
        else:
            _write_json(pack, None)
        leak_warnings = pack.get("leak_warnings") or []
        for warn in leak_warnings:
            sys.stderr.write(f"[pack-review leak-warning] {warn}\n")
        if args.strict and leak_warnings:
            return 2
        return 0

    if cmd == "merge":
        prim = load_json_or_yaml(args.primary)
        rev = load_json_or_yaml(args.review)
        cfg = _load_optional_doc(args.config, is_config=True)
        cal = _load_optional_doc(args.calibration)
        res = merge_review(prim, rev, cfg, calibration=cal, require_citations=args.require_citations)
        _write_json(res, args.out_opt or args.out)
        return 0

    if cmd == "gate":
        met = load_json_or_yaml(args.metrics)
        mrg = load_json_or_yaml(args.merged)
        cfg = _load_optional_doc(args.config, is_config=True)
        ev = _load_optional_doc(args.evidence)
        fnd = _load_optional_doc(args.findings)
        cal = _load_optional_doc(args.calibration)
        sev = _load_optional_doc(args.steam_evidence)
        vid = _load_optional_doc(args.video)
        res = evaluate_gate(
            met,
            mrg,
            cfg,
            evidence=ev,
            findings=fnd,
            calibration=cal,
            steam_evidence=sev,
            video_eval=vid,
        )
        _write_json(res, args.out_opt or args.out)
        if args.require_pass and res["status"] != "pass":
            return 2
        return 0

    if cmd == "whatif":
        met = load_json_or_yaml(args.metrics)
        prim = load_json_or_yaml(args.primary)
        cfg = _load_optional_doc(args.config, is_config=True)
        anc = _load_optional_doc(args.anchors, is_config=True)
        ev = _load_optional_doc(args.evidence)
        plat = _load_optional_doc(args.platform)
        fnd = _load_optional_doc(args.findings)
        cal = _load_optional_doc(args.calibration)
        if args.improvements:
            imp = load_json_or_yaml(args.improvements)
            res = run_whatif_batch(
                met,
                prim,
                imp,
                config=cfg,
                anchors=anc,
                evidence=ev,
                platform_data=plat,
                findings=fnd,
                calibration=cal,
            )
        else:
            set_map: Dict[str, Any] = {}
            for expr in args.set_exprs:
                k, v = parse_set_expr(expr)
                set_map[k] = v
            res = run_whatif_single(
                met,
                prim,
                set_overrides=set_map,
                config=cfg,
                anchors=anc,
                evidence=ev,
                platform_data=plat,
                findings=fnd,
                calibration=cal,
            )
        _write_json(res, args.out_opt or args.out)
        return 0

    if cmd == "advise":
        met = load_json_or_yaml(args.metrics)
        sc = load_json_or_yaml(args.scores)
        cfg = _load_optional_doc(args.config, is_config=True)
        ev = _load_optional_doc(args.evidence)
        fnd = _load_optional_doc(args.findings)
        cal = _load_optional_doc(args.calibration)
        vid = _load_optional_doc(args.video)
        gt = _load_optional_doc(args.gate)
        if gt is None and cfg is not None:
            gt = evaluate_gate(met, sc, cfg, evidence=ev, findings=fnd, calibration=cal, video_eval=vid)
        res = build_advice(
            met, sc, config=cfg, evidence=ev, findings=fnd, calibration=cal, video=vid, gate=gt,
            genre=args.genre, quality_bar=args.quality_bar, max_items=args.max_items,
        )
        out_dir_arg = args.out_dir_opt or args.out_dir
        if out_dir_arg:
            out_dir = Path(out_dir_arg)
            out_dir.mkdir(parents=True, exist_ok=True)
            _write_json(res, str(out_dir / "improvements.json"))
            _write_text(render_advice_markdown(res), str(out_dir / "advice.md"))
        else:
            _write_json(res, None)
        return 0

    if cmd == "tasks":
        out_dir_arg = args.out_dir_opt or args.out_dir
        if not out_dir_arg:
            _write_json({"error": "Provide <out_dir> or --out/--out-dir for task cards.", "exit_code": 2}, None)
            return 2
        imp = load_json_or_yaml(args.improvements)
        wf = _load_optional_doc(args.whatif)
        fnd = _load_optional_doc(args.findings)
        res = generate_task_cards(
            imp,
            out_dir_arg,
            whatif=wf,
            findings=fnd,
            project_dir=args.project,
            force=args.force,
        )
        _write_json(res, None)
        return 0

    if cmd == "report":
        met = load_json_or_yaml(args.metrics)
        prim = load_json_or_yaml(args.primary)
        mrg = load_json_or_yaml(args.merged)
        gt_doc = load_json_or_yaml(args.gate)
        ag_doc = _load_optional_doc(args.art_gate)
        br_doc = _load_optional_doc(args.brief)
        fn_doc = _load_optional_doc(args.findings)
        im_doc = _load_optional_doc(args.improvements)
        wf_doc = _load_optional_doc(args.whatif)
        pm_doc = _load_optional_doc(args.previous_merged)
        pi_doc = _load_optional_doc(args.previous_improvements)
        cal_doc = _load_optional_doc(args.calibration)
        if isinstance(cal_doc, dict) and "layer1_four_questions" not in cal_doc:
            cal_doc = analyze_calibration(cal_doc, bot_scores=mrg)
        notes_doc = _load_optional_doc(args.notes)
        vid_doc = _load_optional_doc(args.video)
        md = generate_report(
            metrics=met,
            primary=prim,
            merged=mrg,
            gate=gt_doc,
            art_gate=ag_doc,
            brief=br_doc,
            findings=fn_doc,
            improvements=im_doc,
            whatif=wf_doc,
            previous_merged=pm_doc,
            previous_improvements=pi_doc,
            calibration=cal_doc,
            notes=notes_doc,
            tier=args.tier,
            video_eval=vid_doc,
        )
        _write_text(md, args.out_opt or args.out)
        return 0

    if cmd == "calibration":
        cal_raw = load_json_or_yaml(args.calibration)
        bot_s = _load_optional_doc(args.bot_scores)
        res = analyze_calibration(cal_raw, bot_scores=bot_s, min_reviewers=args.min_reviewers)
        out_csv_path = args.out_csv_opt or args.out_csv
        if out_csv_path:
            write_calibration_csv(res, out_csv_path)
        if args.out_json:
            _write_json(res, args.out_json)
        elif not out_csv_path:
            _write_json(res, None)
        return 0

    if cmd == "guard":
        min_mb = args.min_available_mb
        if min_mb is None:
            cfg = _load_optional_doc(args.config, is_config=True) or {}
            guard_cfg = cfg.get("guard") if isinstance(cfg.get("guard"), dict) else {}
            min_mb = float(guard_cfg.get("min_available_mb", 3000.0))
        res = guard_memory(
            min_available_mb=min_mb,
            wait=args.wait,
            poll_s=args.poll_s,
            timeout_s=args.timeout_s,
            journal=args.journal,
        )
        _write_json(res, args.out)
        return int(res["exit_code"])

    if cmd == "sequential":
        cfg = _load_optional_doc(args.config, is_config=True)
        res = sequential_check(args.runs, config=cfg)
        _write_json(res, args.out)
        return int(res["exit_code"])

    if cmd == "probe":
        res = probe_target(
            args.target,
            runs_path=args.runs,
            platform_name=args.platform,
            repo_health=args.repo_health,
        )
        _write_json(res, args.out)
        return 0

    if cmd == "record":
        fmt_norm = "mp4" if args.fmt == "h264" else args.fmt
        try:
            res = video_recorder.record_screen(
                out_path=args.out,
                duration=args.duration,
                fps=args.fps,
                genre=args.genre,
                source=args.source,
                window_title=args.window_title,
                fmt=fmt_norm,
                audio=args.audio,
                audio_device=args.audio_device,
                max_size_mb=args.max_size_mb,
                min_available_mb=args.min_available_mb,
                platform_name=args.platform_name,
                ffmpeg_bin=args.ffmpeg_bin,
                dry_run=args.dry_run,
            )
        except video_io.VideoIOError as exc:
            _write_json({"error": str(exc), "exit_code": exc.exit_code}, None)
            return int(exc.exit_code)
        _write_json(res, None)
        return 0

    if cmd == "video-probe":
        if not args.video and not args.synthetic:
            _write_json({"error": "Provide a <video> path or --synthetic <preset>.", "exit_code": 2}, None)
            return 2
        hf_flag = args.hit_feel
        if hf_flag is None:
            if args.mode == "general":
                hf_flag = "off"
            elif args.mode == "hitfeel":
                hf_flag = "on"
            else:
                hf_flag = "auto"
        gen_sheets = (not args.no_sheets) and (args.out_dir is not None or args.contact_sheet)
        genre_norm = normalize_genre(args.genre, default="action")
        try:
            source_obj: Any = (
                video_io.SyntheticVideoFactory.build_memory_adapter(args.synthetic, width=args.width)
                if args.synthetic
                else args.video
            )
            probe_kwargs: Dict[str, Any] = {
                "out_dir": args.out_dir,
                "genre": genre_norm,
                "hit_feel": hf_flag,
                "fps": args.fps,
                "width": args.width,
                "roi": args.roi,
                "around": args.around,
                "span": args.span,
                "max_sheets": args.max_sheets,
                "generate_sheets": gen_sheets,
                "exclude_hud_border": args.exclude_hud_border,
                "ffmpeg_bin": args.ffmpeg_bin,
            }
            if args.input_log and "runs_path" in inspect.signature(video_probe.probe_video).parameters:
                probe_kwargs["runs_path"] = args.input_log
            res = video_probe.probe_video(source_obj, **probe_kwargs)
            if args.input_log:
                res["config"]["input_log"] = str(args.input_log)
        except video_io.VideoIOError as exc:
            _write_json({"error": str(exc), "exit_code": exc.exit_code}, None)
            return int(exc.exit_code)
        if args.out_dir and not args.out:
            _write_json(
                {
                    "schema_version": res["schema_version"],
                    "frame_count": res["frame_count"],
                    "fps": res["fps"],
                    "artifacts": res.get("artifacts", {}),
                    "sheets_count": len(res.get("sheets") or []),
                },
                None,
            )
        else:
            _write_json(res, args.out)
        return 0

    if cmd == "video-score":
        probe_path = args.probe_opt or args.probe_pos
        if not probe_path:
            _write_json({"error": "Provide <video-probe.json> or --probe <path>.", "exit_code": 2}, None)
            return 2
        out_path = args.out_opt or args.out_pos
        probe_doc = load_json_or_yaml(probe_path)
        runs_recs = load_runs(args.runs) if args.runs else None
        manual_doc = _load_optional_doc(args.manual)
        genre_arg = normalize_genre(args.genre, default="action") if args.genre else None
        try:
            res = video_scorer.score_video_probe(
                probe_doc,
                genre=genre_arg,
                hit_feel=args.hit_feel,
                runs_records=runs_recs,
                manual_overrides=manual_doc if isinstance(manual_doc, dict) else None,
                calibrated=bool(args.calibrated),
            )
        except video_io.VideoIOError as exc:
            _write_json({"error": str(exc), "exit_code": exc.exit_code}, None)
            return int(exc.exit_code)
        if args.reference:
            res["evidence_patch"]["reference"] = str(args.reference)
        _write_json(res, out_path)
        if args.require_pass and not res.get("passed", True):
            return 2
        return 0

    if cmd == "balance-audit":
        cfg = _load_optional_doc(args.config, is_config=True)
        res = audit_balance(args.input_path, config=cfg, genre=args.genre)
        if args.svg:
            _write_text(render_balance_audit_svg(res), args.svg)
        _write_json(res, args.out_opt or args.out)
        return 0

    parser.print_help()
    return 1
