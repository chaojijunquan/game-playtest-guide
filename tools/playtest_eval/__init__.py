"""playtest_eval: Pure standard-library game playtest scoring, review & 7-profile gate toolkit."""

from __future__ import annotations

from .art_gate import evaluate_art_gate
from . import balance_audit
from .balance_audit import audit_balance, render_balance_audit_svg
from .calibration import analyze_calibration, write_calibration_csv
from .cli import build_parser, main as cli_main
from .config_loader import deep_merge, load_config, load_json_or_yaml, load_rules
from .gate import evaluate_gate
from .metrics import (
    compute_metrics,
    load_runs,
    normalized_entropy,
    percentile,
    render_metrics_svg,
    validate_runs,
    wilson_interval,
)
from .report import generate_report
from .review import has_valid_citation, merge_review, pack_review
from .runtime_ops import (
    get_available_memory_mb,
    guard_memory,
    probe_target,
    sequential_check,
)
from .schema import (
    ALL_DIMS,
    ART_CONCEPT_ITEMS,
    ART_CONCEPT_WEIGHTS,
    BOT_ONLY_CEILING,
    BOT_SUBJECTIVE_CAP,
    D11A_SUB_WEIGHTS,
    D11A_SUBANCHORS,
    EVIDENCE_CAPS,
    GROUPS_SCHEME_A,
    MISSING_SUBMETRIC_CAPS,
    PLATFORM_PROFILES,
    RULES_VERSION,
    SCORING_VERSION_EQUAL,
    SCORING_VERSION_RULES,
    SCORING_VERSION_SCHEME_A,
    STATUS_ENUM,
    STEAM_STAGES,
    SUBJECTIVE_DIMS,
    WEIGHTS_SCHEME_A,
    combine_statuses,
    round_half_up,
)
from .scorer import (
    compute_weighted_scores,
    evaluate_human_calibration,
    evaluate_payload,
    score_evaluation,
    synthesize_d11a,
)
from .tasks import detect_bridge_hints, generate_task_cards, render_task_card
from .video_io import (
    FfmpegSubprocessAdapter,
    SyntheticFrameStreamAdapter,
    SyntheticVideoFactory,
    probe_video_metadata,
    resolve_ffmpeg,
)
from .video_probe import probe_video
from .video_recorder import build_record_command, record_screen
from .video_scorer import score_video_probe
from .whatif import (
    parse_set_expr,
    run_whatif_batch,
    run_whatif_single,
    solve_path_to_gate,
    sort_improvements,
)

__version__ = "2.1.0"

__all__ = [
    "__version__",
    "ALL_DIMS",
    "ART_CONCEPT_ITEMS",
    "ART_CONCEPT_WEIGHTS",
    "BOT_ONLY_CEILING",
    "BOT_SUBJECTIVE_CAP",
    "D11A_SUB_WEIGHTS",
    "D11A_SUBANCHORS",
    "EVIDENCE_CAPS",
    "GROUPS_SCHEME_A",
    "MISSING_SUBMETRIC_CAPS",
    "PLATFORM_PROFILES",
    "RULES_VERSION",
    "SCORING_VERSION_EQUAL",
    "SCORING_VERSION_RULES",
    "SCORING_VERSION_SCHEME_A",
    "STATUS_ENUM",
    "STEAM_STAGES",
    "SUBJECTIVE_DIMS",
    "WEIGHTS_SCHEME_A",
    "analyze_calibration",
    "audit_balance",
    "balance_audit",
    "build_parser",
    "cli_main",
    "combine_statuses",
    "compute_metrics",
    "compute_weighted_scores",
    "deep_merge",
    "detect_bridge_hints",
    "evaluate_art_gate",
    "evaluate_gate",
    "evaluate_human_calibration",
    "evaluate_payload",
    "generate_report",
    "generate_task_cards",
    "get_available_memory_mb",
    "guard_memory",
    "has_valid_citation",
    "load_config",
    "load_json_or_yaml",
    "load_rules",
    "load_runs",
    "merge_review",
    "normalized_entropy",
    "pack_review",
    "parse_set_expr",
    "percentile",
    "probe_target",
    "render_balance_audit_svg",
    "render_metrics_svg",
    "render_task_card",
    "round_half_up",
    "run_whatif_batch",
    "run_whatif_single",
    "score_evaluation",
    "sequential_check",
    "solve_path_to_gate",
    "sort_improvements",
    "synthesize_d11a",
    "FfmpegSubprocessAdapter",
    "SyntheticFrameStreamAdapter",
    "SyntheticVideoFactory",
    "build_record_command",
    "probe_video",
    "probe_video_metadata",
    "record_screen",
    "resolve_ffmpeg",
    "score_video_probe",
    "validate_runs",
    "wilson_interval",
    "write_calibration_csv",
]
