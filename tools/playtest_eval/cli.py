"""Unified argparse CLI for playtest_eval (package & standalone bundled CLI).

Pure Python 3.9+ standard library (zero third-party dependencies).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional, Sequence

from .art_gate import evaluate_art_gate
from .calibration import analyze_calibration, write_calibration_csv
from .config_loader import load_config, load_json_or_yaml, load_rules
from .gate import evaluate_gate
from .metrics import compute_metrics, render_metrics_svg, validate_runs
from .report import generate_report
from .review import merge_review, pack_review
from .runtime_ops import guard_memory, probe_target, sequential_check
from .schema import (
    D11A_SUB_WEIGHTS,
    WEIGHTS_SCHEME_A,
    combine_statuses,
    round_half_up,
)
from .scorer import evaluate_payload, score_evaluation
from .tasks import generate_task_cards
from .whatif import parse_set_expr, run_whatif_batch, run_whatif_single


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
        description="Game Playtest Evaluation Toolkit v2.1 (Scheme A Art-First, zero dependencies).",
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
    p_met.add_argument("--config", default=None, help="Config YAML/JSON file.")
    p_met.add_argument("--previous", default=None, help="Previous metrics JSON for Wilson comparison.")
    p_met.add_argument("--svg", action="store_true", help="Also emit metrics.svg chart.")

    # 4. score
    p_sc = sub.add_parser("score", help="Compute Scheme A primary dimension scores.")
    p_sc.add_argument("metrics", help="Metrics JSON file.")
    p_sc.add_argument("out", nargs="?", default=None, help="Output primary scores JSON path.")
    p_sc.add_argument("--config", default=None, help="Config YAML/JSON file.")
    p_sc.add_argument("--anchors", default=None, help="Anchors YAML/JSON file.")
    p_sc.add_argument("--evidence", default=None, help="Evidence YAML/JSON file.")
    p_sc.add_argument("--platform", default=None, help="Platform check JSON file.")
    p_sc.add_argument("--calibration", default=None, help="Human calibration YAML/JSON file.")

    # 5. pack-review
    p_pr = sub.add_parser("pack-review", help="Build anonymous blind review pack.")
    p_pr.add_argument("runs", help="Runs JSONL/JSON file.")
    p_pr.add_argument("out_dir", nargs="?", default=None, help="Output directory (or stdout if omitted).")
    p_pr.add_argument("--config", default=None, help="Config YAML/JSON file.")
    p_pr.add_argument("--anchors", default=None, help="Anchors YAML/JSON file.")
    p_pr.add_argument("--evidence", default=None, help="Evidence YAML/JSON file.")
    p_pr.add_argument("--platform", default=None, help="Platform check JSON file.")
    p_pr.add_argument("--findings", default=None, help="Findings JSON file (facts only kept).")

    # 6. merge
    p_mg = sub.add_parser("merge", help="Conservatively merge primary and blind review scores.")
    p_mg.add_argument("primary", help="Primary scores JSON file.")
    p_mg.add_argument("out", nargs="?", default=None, help="Output merged JSON path.")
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
    p_gt.add_argument("--config", default=None, help="Platform config YAML/JSON file.")
    p_gt.add_argument("--evidence", default=None, help="Evidence YAML/JSON file.")
    p_gt.add_argument("--findings", default=None, help="Findings JSON file.")
    p_gt.add_argument("--calibration", default=None, help="Human calibration YAML/JSON file.")
    p_gt.add_argument("--steam-evidence", default=None, help="Optional Steam evidence JSON/YAML.")
    p_gt.add_argument("--require-pass", action="store_true", help="Exit code 2 if gate status != pass.")

    # 8. whatif
    p_wf = sub.add_parser("whatif", help="Run single or batch what-if simulation and path-to-gate solver.")
    p_wf.add_argument("metrics", help="Metrics JSON file.")
    p_wf.add_argument("primary", help="Primary scores JSON file.")
    p_wf.add_argument("out", nargs="?", default=None, help="Output whatif JSON path.")
    p_wf.add_argument("--config", default=None, help="Config YAML/JSON file.")
    p_wf.add_argument("--anchors", default=None, help="Anchors YAML/JSON file.")
    p_wf.add_argument("--evidence", default=None, help="Evidence YAML/JSON file.")
    p_wf.add_argument("--platform", default=None, help="Platform check JSON file.")
    p_wf.add_argument("--findings", default=None, help="Findings JSON file.")
    p_wf.add_argument("--calibration", default=None, help="Human calibration YAML/JSON file.")
    p_wf.add_argument("--improvements", default=None, help="Improvements JSON file for batch simulation.")
    p_wf.add_argument("--set", dest="set_exprs", action="append", default=[], help="Single override k=v (repeatable).")

    # 9. tasks
    p_tk = sub.add_parser("tasks", help="Generate sanitized improvement task cards (tasks/Ixx.md).")
    p_tk.add_argument("improvements", help="Improvements JSON file.")
    p_tk.add_argument("out_dir", help="Output directory for task cards.")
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

    # 11. calibration
    p_cal = sub.add_parser("calibration", help="Analyze 3-layer human calibration and export CSV.")
    p_cal.add_argument("calibration", help="Calibration YAML/JSON file.")
    p_cal.add_argument("out_csv", nargs="?", default=None, help="Output calibration.csv path.")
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
        _write_json(res, args.out)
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
        if args.out_dir:
            out_p = Path(args.out_dir)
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
        res = score_evaluation(met, cfg, anc, evidence=ev, platform=plat, calibration=cal)
        _write_json(res, args.out)
        return 0

    if cmd == "pack-review":
        cfg = _load_optional_doc(args.config, is_config=True)
        anc = _load_optional_doc(args.anchors, is_config=True)
        ev = _load_optional_doc(args.evidence)
        plat = _load_optional_doc(args.platform)
        fnd = _load_optional_doc(args.findings)
        pack = pack_review(args.runs, cfg, anc, evidence=ev, platform=plat, findings=fnd)
        if args.out_dir:
            out_dir = Path(args.out_dir)
            out_dir.mkdir(parents=True, exist_ok=True)
            _write_json(pack, str(out_dir / "review-pack.json"))
            _write_json(pack["findings_facts"], str(out_dir / "findings-facts.json"))
            _write_json(pack["review_template"], str(out_dir / "review-template.json"))
            _write_text(pack["review_instructions"], str(out_dir / "review-instructions.md"))
        else:
            _write_json(pack, None)
        return 0

    if cmd == "merge":
        prim = load_json_or_yaml(args.primary)
        rev = load_json_or_yaml(args.review)
        cfg = _load_optional_doc(args.config, is_config=True)
        cal = _load_optional_doc(args.calibration)
        res = merge_review(prim, rev, cfg, calibration=cal, require_citations=args.require_citations)
        _write_json(res, args.out)
        return 0

    if cmd == "gate":
        met = load_json_or_yaml(args.metrics)
        mrg = load_json_or_yaml(args.merged)
        cfg = _load_optional_doc(args.config, is_config=True)
        ev = _load_optional_doc(args.evidence)
        fnd = _load_optional_doc(args.findings)
        cal = _load_optional_doc(args.calibration)
        sev = _load_optional_doc(args.steam_evidence)
        res = evaluate_gate(
            met,
            mrg,
            cfg,
            evidence=ev,
            findings=fnd,
            calibration=cal,
            steam_evidence=sev,
        )
        _write_json(res, args.out)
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
        _write_json(res, args.out)
        return 0

    if cmd == "tasks":
        imp = load_json_or_yaml(args.improvements)
        wf = _load_optional_doc(args.whatif)
        fnd = _load_optional_doc(args.findings)
        res = generate_task_cards(
            imp,
            args.out_dir,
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
        )
        _write_text(md, args.out)
        return 0

    if cmd == "calibration":
        cal_raw = load_json_or_yaml(args.calibration)
        bot_s = _load_optional_doc(args.bot_scores)
        res = analyze_calibration(cal_raw, bot_scores=bot_s, min_reviewers=args.min_reviewers)
        if args.out_csv:
            write_calibration_csv(res, args.out_csv)
        if args.out_json:
            _write_json(res, args.out_json)
        elif not args.out_csv:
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
        _write_json(res, None)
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

    parser.print_help()
    return 1
