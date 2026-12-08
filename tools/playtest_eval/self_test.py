"""Full end-to-end self-test for playtest_eval.

Runs inside a temporary directory. Golden G1-G6 numbers are recomputed in
process so a copied single-file CLI still passes without the repo tree.
When source-notes/fixtures is reachable, those files are checked too.
"""

from __future__ import annotations

import contextlib
import copy
import io
import json
from pathlib import Path
import tempfile
import traceback
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .art_gate import evaluate_art_gate
from .cli import main
from .config_loader import load_rules
from .gate import evaluate_gate
from .review import has_valid_citation, merge_review
from .runtime_ops import probe_target
from .schema import (
    ALL_DIMS,
    BOT_ONLY_CEILING,
    BOT_SUBJECTIVE_CAP,
    D11A_SUB_WEIGHTS,
    D11A_SUBANCHORS,
    STEAM_VETO_STAGE_APPLICABILITY,
    WEIGHTS_SCHEME_A,
)
from .scorer import evaluate_human_calibration, evaluate_payload, score_evaluation, synthesize_d11a
from .whatif import run_whatif_single


def _write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


def _write_text(path: Path, text: str) -> None:
    if not text.endswith("\n"):
        text += "\n"
    _write_bytes(path, text.encode("utf-8"))


def _write_json(path: Path, obj: Any) -> None:
    text = json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    _write_bytes(path, text.encode("utf-8"))


def _subanchors(score: float) -> Dict[str, Dict[str, Any]]:
    out: Dict[str, Dict[str, Any]] = {}
    for key in D11A_SUBANCHORS:
        out[key] = {
            "evidence": "E3",
            "reason": "金样例子锚点取证",
            "reference": "shots/{0}.png".format(key.lower()),
            "score": score,
        }
    return out


def _dim(score: float, evidence: str = "E3") -> Dict[str, Any]:
    return {"evidence": evidence, "score": score}


def _owner_calibration(round_name: str, sub_score: float, subj_score: float) -> Dict[str, Any]:
    rec: Dict[str, Any] = {
        "dimensions": {
            "D10": subj_score,
            "D11A": sub_score,
            "D11B": subj_score,
            "D3": subj_score,
        },
        "evidence": "shots/{0}-calibration.png".format(round_name),
        "reason": "同轮完整逐维真人校准记录",
        "reviewer": "owner-lin",
        "reviewer_type": "owner",
        "round": round_name,
    }
    for key in D11A_SUBANCHORS:
        rec[key] = sub_score
    return {"records": [rec]}


def golden_payloads() -> List[Tuple[str, Dict[str, Any]]]:
    """Compact Contract C2 payloads. Expected files are evaluate_payload dumps."""
    others = [dim for dim in ALL_DIMS if dim != "D11A"]

    g1_dims = {dim: _dim(4.5) for dim in others}
    g1_dims["D11A"] = {
        "evidence": "E3",
        "score": 3.5,
        "subanchors": _subanchors(3.5),
    }
    g1 = {
        "calibrated": True,
        "calibration": _owner_calibration("g1", 3.5, 4.5),
        "dims": g1_dims,
        "platform": "poki",
    }

    g2 = {"calibrated": False, "dims": copy.deepcopy(g1_dims), "platform": "poki"}

    g3_dims = {dim: _dim(5.0) for dim in ALL_DIMS}
    g3_dims["D11A"] = {
        "evidence": "E3",
        "score": 5.0,
        "subanchors": _subanchors(5.0),
    }
    g3 = {"calibrated": False, "dims": g3_dims, "platform": "steam_release"}

    g4 = {
        "calibration": _owner_calibration("g4", 5, 5),
        "dims": copy.deepcopy(g3_dims),
        "platform": "steam_release",
        "stage": "S2",
        "steam_evidence": {},
        "strict_evidence": True,
    }

    g5_dims = {dim: _dim(4.0) for dim in ALL_DIMS}
    g5_dims["D2"] = _dim(5.0)
    g5 = {
        "calibrated": True,
        "calibration": _owner_calibration("g5", 4.0, 4.0),
        "dims": g5_dims,
        "not_applicable": ["D4"],
        "platform": "internal",
    }

    g6_dims = {dim: _dim(4.5) for dim in ALL_DIMS}
    g6_dims["D2"] = _dim(4.5, "E0")
    g6 = {
        "calibrated": True,
        "calibration": _owner_calibration("g6", 4.5, 4.5),
        "dims": g6_dims,
        "genre": "action",
        "platform": "internal",
    }

    return [("G1", g1), ("G2", g2), ("G3", g3), ("G4", g4), ("G5", g5), ("G6", g6)]


def _steam_store_assets() -> Dict[str, Any]:
    def asset(width: int, height: int, hero: bool = False, small_capsule: bool = False) -> Dict[str, Any]:
        item = {
            "height": height,
            "pg13_ok": True,
            "present": True,
            "text_violation": False,
            "width": width,
        }
        if hero:
            item["safe_area_ok"] = True
        if small_capsule:
            item["capsule_small_120x45_legible"] = True
        return item

    return {
        "description_matches_build": True,
        "english_text_filled": True,
        "header_capsule": asset(920, 430),
        "library_capsule": asset(600, 900),
        "library_header": asset(920, 430),
        "library_hero": asset(3840, 1240, hero=True),
        "library_logo": {
            "has_alpha": True,
            "height": 720,
            "present": True,
            "width": 1280,
        },
        "main_capsule": asset(1232, 706),
        "screenshots": {
            "all_ages_count": 4,
            "all_gameplay": True,
            "count": 5,
            "min_height": 1080,
            "min_width": 1920,
        },
        "small_capsule": asset(462, 174, small_capsule=True),
        "tags_count": 5,
        "trailer": {
            "audio_khz": 48,
            "bitrate_kbps": 8000,
            "container": "mp4",
            "fps": 30,
            "gameplay_first": True,
            "height": 1080,
            "present": True,
            "width": 1920,
        },
        "vertical_capsule": asset(748, 896),
    }


def _steam_evidence(stage: str, *, include_st5_st6: bool) -> Dict[str, Any]:
    build_id = "build-demo-s1" if stage == "S1" else "build-release-s2"
    veto_keys = STEAM_VETO_STAGE_APPLICABILITY["S1" if stage == "S1" else "S2"]
    build: Dict[str, Any] = {
        "build_id": build_id,
        "clean_install_runs": 10,
        "clean_install_win64_ok": True,
        "crash_count": 0,
        "error_count": 0,
        "languages_in_build": ["english", "schinese"],
        "languages_listed": ["english", "schinese"],
        "launched_via_steam_5min": True,
        "menu_exit_ok": True,
        "min_spec": "Windows 10 x64, 8 GB RAM",
        "min_spec_fps_avg_1080p": 60,
        "min_spec_p95_frame_ms": 16,
        "platforms": ["windows_x64"],
        "redistributables_ok": True,
        "steam_overlay_ok": True,
        "third_party_installer": False,
    }
    steam_input: Dict[str, Any] = {
        "deck": {"declared": False, "min_text_px_1280x800": 14},
        "kbm_full": True,
        "kbm_rebinding": True,
    }
    if stage == "S2":
        build["local_save_ok"] = True
        build["steam_cloud_declared"] = False
        steam_input["controller_default_config_all_content"] = True
        steam_input["controller_full"] = True
        steam_input["gamepad_text_input_ok"] = True
        steam_input["glyphs_match_device"] = True

    steam: Dict[str, Any] = {
        "ai_disclosure": {
            "ledger_matches_survey": True,
            "ledger_path": "notes/ai-ledger.md",
            "rights_cleared": True,
            "uses_live_generated_ai": False,
            "uses_pregenerated_ai": False,
            "watermark_or_prompt_residue": False,
        },
        "build": build,
        "content_survey": {
            "general_done": True,
            "has_mature_content": True,
            "mature_done": True,
            "reviewer_access_path": "builds/reviewer-access.txt",
        },
        "input": steam_input,
        "store_assets": _steam_store_assets(),
    }
    if stage == "S1":
        steam["demo"] = {
            "asks_for_review": False,
            "capsule_marked_demo": True,
            "ends_with_hook": True,
            "has_ads": False,
            "has_iap": False,
            "is_free": True,
            "is_part_of_full_game": True,
            "median_playtime_min": 45,
            "tester_count": 3,
        }
    if stage == "S2":
        if include_st5_st6:
            steam["playtest_5h"] = {
                "testers": [
                    {
                        "build_id": build_id,
                        "finished": True,
                        "hours_played": 5.2,
                        "last_new_content_at_h": 4.6,
                        "log_path": "logs/t1.json",
                        "recording_path": "recordings/t1.webm",
                        "tester_id": "t1",
                    },
                    {
                        "build_id": build_id,
                        "finished": True,
                        "hours_played": 5.5,
                        "last_new_content_at_h": 4.8,
                        "log_path": "logs/t2.json",
                        "recording_path": "recordings/t2.webm",
                        "tester_id": "t2",
                    },
                    {
                        "build_id": build_id,
                        "finished": True,
                        "hours_played": 6.0,
                        "last_new_content_at_h": 5.0,
                        "log_path": "logs/t3.json",
                        "recording_path": "recordings/t3.webm",
                        "tester_id": "t3",
                    },
                ]
            }
            steam["retention_2h"] = {
                "testers": [
                    {
                        "continue_at_2h": True,
                        "recording_path": "recordings/r{0}-2h.webm".format(idx),
                        "save_loss": False,
                        "softlock": False,
                        "tester_id": "r{0}".format(idx),
                    }
                    for idx in range(1, 5)
                ]
            }
        else:
            steam["playtest_5h"] = {"testers": []}
            steam["retention_2h"] = {"testers": []}

    return {
        "stage": stage,
        "steam": steam,
        "veto": {key: False for key in veto_keys},
    }


def _runs_jsonl() -> str:
    rows = [
        {
            "duration_s": 95,
            "error_count": 0,
            "fps_avg": 60,
            "has_audio": True,
            "invariants": {"parser_matches_renderer": True},
            "persona": "novice",
            "render_game_to_text": {
                "readonly": True,
                "summary": "新手局：角色在起点，血量满，敌人未生成",
            },
            "run_id": "run-novice-01",
            "won": False,
        },
        {
            "duration_s": 130,
            "error_count": 0,
            "fps_avg": 58,
            "has_audio": True,
            "invariants": {"parser_matches_renderer": True},
            "persona": "mid",
            "render_game_to_text": {
                "readonly": True,
                "summary": "中级局：第二波已清，暂停菜单可关闭",
            },
            "run_id": "run-mid-01",
            "won": True,
        },
        {
            "duration_s": 160,
            "error_count": 0,
            "fps_avg": 62,
            "has_audio": True,
            "invariants": {"parser_matches_renderer": True},
            "persona": "serious",
            "render_game_to_text": {
                "readonly": True,
                "summary": "高手局：无伤通过第二波",
            },
            "run_id": "run-serious-01",
            "won": True,
        },
        {
            "duration_s": 40,
            "error_count": 0,
            "fps_avg": 42,
            "has_audio": True,
            "invariants": {"parser_matches_renderer": True},
            "persona": "mid",
            "render_game_to_text": {
                "readonly": True,
                "summary": "低帧样本，不计入分",
            },
            "run_id": "run-lowfps-01",
            "won": False,
        },
    ]
    return "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows)


def _action_dataset() -> Dict[str, Any]:
    concept = {
        "approved_at": "2026-11-30T12:00:00Z",
        "approved_by": "项目负责人",
        "game": "示例动作游戏",
        "items": {
            "A1": {"reason": "缩略图下剪影仍可辨", "reference": "concept-a1.png", "score": 4.6},
            "A2": {"reason": "配色与参照板区分明确", "reference": "concept-a2.png", "score": 4.5},
            "A3": {"reason": "主视觉层级清楚", "reference": "concept-a3.png", "score": 4.4},
            "A6": {"reason": "128 缩略图主体居中", "reference": "concept-a6.png", "score": 4.6},
        },
        "round": "r1",
    }
    live_subs = {
        "A1": {"evidence": "E3", "reason": "实机剪影保持", "reference": "shots/a1.png", "score": 4.6},
        "A2": {"evidence": "E3", "reason": "实机配色保持", "reference": "shots/a2.png", "score": 4.5},
        "A3": {"evidence": "E3", "reason": "实机层级保持", "reference": "shots/a3.png", "score": 4.4},
        "A4": {"evidence": "E3", "reason": "动区占比达标", "reference": "shots/a4.png", "score": 4.2},
        "A5": {"evidence": "E3", "reason": "界面不像设置表单", "reference": "shots/a5.png", "score": 4.1},
        "A6": {
            "evidence": "E3",
            "reason": "缩略图实机掉色",
            "reference": "shots/a6.png",
            "score": 3.8,
        },
    }
    evidence_dims = {dim: _dim(4.5) for dim in ALL_DIMS if dim != "D11A"}
    evidence_dims["D11A"] = {
        "evidence": "E3",
        "reason": "实机六子锚点",
        "reference": "shots/d11a.png",
        "score": 4.0,
        "subanchors": live_subs,
    }
    evidence = {
        "dimensions": evidence_dims,
        "live_fade": {"concept_score": 4.6, "drop": 0.8, "item": "A6", "live_score": 3.8},
    }
    findings = {
        "items": [
            {
                "confidence": "高",
                "dimensions": ["D1"],
                "evidence_status": "confirmed",
                "id": "F-P0-01",
                "reason": "run-novice-01 在首个成果前没有目标提示",
                "route_bucket": "design",
                "status": "active",
                "title": "开局 30 秒没有可理解的目标",
                "type": "P0",
            },
            {
                "confidence": "中",
                "dimensions": ["D11A"],
                "evidence_status": "confirmed",
                "id": "F-P1-01",
                "reason": "概念 4.6 实机 3.8，掉分 0.8",
                "route_bucket": "polish",
                "status": "active",
                "submetrics": ["A6"],
                "title": "缩略图实机掉色",
                "type": "P1",
            },
            {
                "blocking": True,
                "confidence": "高",
                "dimensions": ["D12"],
                "evidence_status": "confirmed",
                "id": "F-B-01",
                "reason": "run-mid-01 暂停菜单无法关闭，已确认",
                "route_bucket": "bug",
                "status": "active",
                "title": "暂停菜单偶发无法关闭",
                "type": "B",
            },
            {
                "confidence": "高",
                "dimensions": ["D5"],
                "evidence_status": "confirmed",
                "id": "F-L-01",
                "reason": "高手局无伤通过第二波",
                "route_bucket": "balance",
                "status": "active",
                "title": "连击节奏清晰",
                "type": "L",
            },
        ]
    }
    improvements = {
        "items": [
            {
                "bridge_skill": "game-hit-feel-add",
                "change": "补命中顿帧与闪白",
                "confidence": "高",
                "dimensions": ["D3"],
                "effort": "S",
                "expected_gain": {"confidence": "高", "dimensions": {"D3": 1.0}},
                "id": "I-D3-CAP",
                "route_bucket": "polish",
                "title": "抬高打击反馈",
                "whatif": {"set": {"D3": 5.0}},
                "why": "主观打击感已被 Bot 4.0 封顶，名义加分不会进加权",
            },
            {
                "bridge_skill": "game-ui-add",
                "change": "按概念稿回拉实机对比",
                "confidence": "高",
                "dimensions": ["D11A"],
                "effort": "S",
                "expected_gain": {"confidence": "高", "dimensions": {"D11A": 1.5}},
                "id": "I-ART",
                "title": "补齐美术子锚点",
                "whatif": {"set": {"D11A": 5.0}},
                "why": "D11A 低于内部底线",
            },
            {
                "bridge_skill": "game-playtest-gate",
                "change": "给第一分钟一个可验证目标",
                "confidence": "中",
                "dimensions": ["D1"],
                "effort": "M",
                "expected_gain": {"confidence": "中", "dimensions": {"D8": 0.3}},
                "id": "I-DESIGN",
                "route_bucket": "design",
                "title": "澄清核心循环目标",
                "whatif": {"set": {"D8": 4.8}},
                "why": "开局目标结构性不清",
            },
        ],
        "path_to_gate": {"combo": ["I-ART"], "retest": "L1"},
    }
    review = {
        "dimensions": {
            "D1": {
                "citation": "runs.jsonl#run-novice-01",
                "reason": "首分钟目标提示偏晚，见 run-novice-01",
                "score": 4.0,
            },
            "D2": {
                "citation": "shots/input-delay.png",
                "reason": "输入到反馈落在可接受档",
                "score": 4.5,
            },
            "D3": {"reason": "手感不错但没有引用任何局号或截图", "score": 5.0},
        }
    }
    calibration = {
        "bot_scores": {"D10": 4.0, "D11A": 4.0, "D11B": 4.0, "D3": 4.5},
        "four_questions": {
            "impatient": "前 30 秒略急，进入连击后顺下来",
            "input_fatigue_or_errors": "连打不累，偶发空击",
            "replay_intent": "想再来一局",
            "stuck_moments": "第二波精英曾卡住约 20 秒",
        },
        "minipxi": {
            "PX01": 2,
            "PX02": 1,
            "PX03": 0,
            "PX04": 1,
            "PX05": 2,
            "PX06": 1,
            "PX07": 2,
            "PX08": 1,
            "PX09": 0,
            "PX10": 1,
            "PX11": 2,
        },
        "records": [
            {
                "A1": 4.0,
                "A2": 4.0,
                "A3": 4.0,
                "A4": 4.0,
                "A5": 4.0,
                "A6": 4.0,
                "dimensions": {"D10": 4.0, "D11B": 4.0, "D3": 3.0},
                "evidence": "shots/r1-owner-cal.png",
                "reason": "同轮 owner 校准美术六子锚点与主观四维",
                "reviewer": "owner-lin",
                "reviewer_type": "owner",
                "round": "r1",
            },
            {
                "dimensions": {"D3": 3.5},
                "evidence": "recordings/kai-r1.webm",
                "reason": "连击反馈略弱于预期",
                "reviewer": "human-kai",
                "reviewer_type": "human",
                "round": "r1",
            },
            {
                "dimensions": {"D3": 3.2},
                "evidence": "recordings/ren-r1.webm",
                "reason": "受击顿帧节奏偏轻",
                "reviewer": "human-ren",
                "reviewer_type": "human",
                "round": "r1",
            },
        ],
        "round": "r1",
    }
    whatif_dims = {}
    for dim in ALL_DIMS:
        whatif_dims[dim] = {"effective_score": 4.5, "evidence_level": "E3", "raw_score": 4.5}
    for dim in ("D3", "D10", "D11B"):
        whatif_dims[dim] = {"effective_score": 4.0, "evidence_level": "E3", "raw_score": 4.0}
    whatif_dims["D11A"] = {
        "effective_score": 3.0,
        "evidence_level": "E3",
        "raw_score": 3.0,
        "subanchors": _subanchors(3.0),
    }
    whatif_primary = {
        "calibrated": False,
        "dimensions": whatif_dims,
        "genre": "action",
        "scoring_version": "v2.1-art-first",
    }
    merge_dims = {
        dim: {"effective_score": 4.5, "evidence_level": "E3", "raw_score": 4.5} for dim in ALL_DIMS
    }
    merge_primary = {
        "calibrated": True,
        "calibration": _owner_calibration("r1", 4.5, 4.5),
        "dimensions": merge_dims,
        "genre": "action",
        "scoring_version": "v2.1-art-first",
    }
    steam_dims = {
        dim: {"effective_score": 5.0, "evidence_level": "E3", "raw_score": 5.0, "score": 5.0}
        for dim in ALL_DIMS
    }
    steam_dims["D11A"]["subanchors"] = {key: {"score": 5.0} for key in D11A_SUBANCHORS}
    steam_merged = {
        "calibrated": True,
        "calibration": _owner_calibration("s2", 5.0, 5.0),
        "dimensions": steam_dims,
        "genre": "action",
        "scoring_version": "v2.1-art-first",
    }
    return {
        "calibration.json": calibration,
        "concept.json": concept,
        "evidence.json": evidence,
        "findings.json": findings,
        "improvements.json": improvements,
        "independent-review.json": review,
        "merge-primary.json": merge_primary,
        "previous-improvements.json": {
            "items": [
                {
                    "change": "上轮已收紧受击硬直",
                    "expected_gain": {"dimensions": {"D3": 0.5}},
                    "id": "I-PREV",
                }
            ]
        },
        "previous-merged.json": {
            "dimensions": {
                "D1": {"effective_score": 5.0},
                "D2": {"effective_score": 4.5},
                "D3": {"effective_score": 4.5},
            },
            "scoring_version": "v2.1-art-first",
        },
        "steam-merged.json": steam_merged,
        "whatif-primary.json": whatif_primary,
    }


def write_dataset(root: Path) -> Path:
    """Write the clean fixture tree under ``root/fixtures``."""
    base = root / "fixtures" / "sample-action-r1"
    docs = _action_dataset()
    for name, obj in docs.items():
        _write_json(base / name, obj)
    _write_text(base / "runs.jsonl", _runs_jsonl().rstrip("\n"))
    _write_json(
        base / "brief.json",
        {
            "core_experience_result": "首分钟连击反馈兑现，第二波节奏偏赶",
            "game": "示例动作游戏",
            "genre": "action",
            "recommendation": "改一轮后再测",
            "round": "r1",
            "tier": "L1",
            "verdict": "核心手感成立，美术实机掉色需返工",
        },
    )
    _write_text(
        base / "sample-web" / "index.html",
        (
            "<!DOCTYPE html>\n"
            "<html lang=\"zh-CN\">\n"
            "<head><meta charset=\"utf-8\"><title>示例动作游戏离线探针页</title></head>\n"
            "<body><p>离线静态页，无远程脚本。</p></body>\n"
            "</html>\n"
        ),
    )
    health = base / "sample-repo-health"
    _write_text(health / "bad_test.sh", "#!/bin/sh\nnpm test || true\n")
    _write_text(health / "flaky.js", "const roll = Math.random();\n")

    steam = root / "fixtures" / "sample-steam-s2"
    _write_json(steam / "demo-s1-pass.json", _steam_evidence("S1", include_st5_st6=False))
    _write_json(steam / "release-s2-untested.json", _steam_evidence("S2", include_st5_st6=False))
    _write_json(steam / "release-s2-pass.json", _steam_evidence("S2", include_st5_st6=True))

    _write_json(
        root / "fixtures" / "shell-metrics.json",
        {"summary": {"errors_under_normal_load": 0}},
    )
    _write_json(
        root / "fixtures" / "config-internal.json",
        {
            "gate": {"platform_profile": "internal"},
            "genre": "action",
            "scoring_version": "v2.1-art-first",
        },
    )
    _write_json(
        root / "fixtures" / "config-steam-s1.json",
        {
            "gate": {"platform_profile": "steam_demo"},
            "genre": "action",
            "profile": {"platform": "steam", "stage": "S1"},
            "scoring_version": "v2.1-art-first",
        },
    )
    _write_json(
        root / "fixtures" / "config-steam-s2.json",
        {
            "gate": {"platform_profile": "steam_release"},
            "genre": "action",
            "profile": {"platform": "steam", "stage": "S2"},
            "scoring_version": "v2.1-art-first",
        },
    )
    return root / "fixtures"


def materialize_repo_assets(repo_root: Path) -> None:
    """Write whitelist fixtures and golden expected files. Not used by --self-test."""
    repo = Path(repo_root)
    write_dataset(repo)
    rules = load_rules()
    out = repo / "source-notes" / "fixtures"
    out.mkdir(parents=True, exist_ok=True)
    for name, payload in golden_payloads():
        _write_json(out / "{0}.json".format(name), payload)
        _write_json(out / "{0}.expected.json".format(name), evaluate_payload(payload, rules))


def _discover_repo_root() -> Optional[Path]:
    seeds = [Path(__file__).resolve(), Path.cwd().resolve()]
    seen = set()
    for seed in seeds:
        for candidate in [seed, *seed.parents]:
            key = str(candidate)
            if key in seen:
                continue
            seen.add(key)
            golden = candidate / "source-notes" / "fixtures" / "G1.json"
            rules = candidate / "data" / "playtest-rules.v1.2.json"
            if golden.is_file() and rules.is_file():
                return candidate
    return None


def _same(left: Any, right: Any, path: str = "$") -> None:
    if isinstance(left, bool) or isinstance(right, bool):
        if left != right:
            raise AssertionError("{0}: {1!r} != {2!r}".format(path, left, right))
        return
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        if abs(float(left) - float(right)) >= 1e-6:
            raise AssertionError("{0}: {1!r} != {2!r}".format(path, left, right))
        return
    if left is None or right is None:
        if left is not right:
            raise AssertionError("{0}: {1!r} != {2!r}".format(path, left, right))
        return
    if isinstance(left, str) or isinstance(right, str):
        if left != right:
            raise AssertionError("{0}: {1!r} != {2!r}".format(path, left, right))
        return
    if isinstance(left, list) and isinstance(right, list):
        if len(left) != len(right):
            raise AssertionError("{0}: len {1} != {2}".format(path, len(left), len(right)))
        for idx, (item_l, item_r) in enumerate(zip(left, right)):
            _same(item_l, item_r, "{0}[{1}]".format(path, idx))
        return
    if isinstance(left, dict) and isinstance(right, dict):
        if set(left) != set(right):
            missing = sorted(set(left) ^ set(right))
            raise AssertionError("{0}: key mismatch {1}".format(path, missing[:12]))
        for key in left:
            _same(left[key], right[key], "{0}.{1}".format(path, key))
        return
    raise AssertionError("{0}: unsupported {1!r} vs {2!r}".format(path, type(left), type(right)))


def _check_status(result: Mapping[str, Any], platform: str) -> str:
    gate = result["gates"][platform]
    return str(gate["status"])


def _blocker_text(result: Mapping[str, Any], platform: str) -> str:
    return "\n".join(result["gates"][platform]["blocking_reasons"])


def _check_row(result: Mapping[str, Any], platform: str, check_id: str) -> Mapping[str, Any]:
    for row in result["gates"][platform]["checks"]:
        if row.get("id") == check_id:
            return row
    raise AssertionError("missing check {0} on {1}".format(check_id, platform))


def _assert_golden_contract(name: str, result: Mapping[str, Any]) -> str:
    weighted = result["weighted"]
    total = weighted["total"]
    display = weighted["total_display"]
    if name == "G1":
        if abs(float(total) - 4.20) >= 1e-6 or abs(float(display) - 4.20) >= 1e-6:
            raise AssertionError("G1 weighted {0} display {1}".format(total, display))
        if _check_status(result, "poki") != "fail":
            raise AssertionError("G1 poki status " + _check_status(result, "poki"))
        text = _blocker_text(result, "poki")
        if "D11A" not in text or "A6" not in text:
            raise AssertionError("G1 blockers missing D11A/A6: " + text)
        return "G1 total=4.20 display=4.20 poki=fail"
    if name == "G2":
        if abs(float(total) - 4.105) >= 1e-6 or abs(float(display) - 4.11) >= 1e-6:
            raise AssertionError("G2 weighted {0} display {1}".format(total, display))
        for dim in ("D3", "D10", "D11B"):
            eff = result["dims"][dim]["effective_score"]
            if abs(float(eff) - 4.0) >= 1e-6:
                raise AssertionError("G2 {0} effective {1}".format(dim, eff))
        return "G2 total=4.105 display=4.11 subjective_cap=4.0"
    if name == "G3":
        if abs(float(total) - 4.51) >= 1e-6 or abs(float(result["bot_only_ceiling"]) - 4.51) >= 1e-6:
            raise AssertionError("G3 weighted {0}".format(total))
        if abs(float(result["dims"]["D11A"]["effective_score"]) - 4.0) >= 1e-6:
            raise AssertionError("G3 D11A not capped")
        if _check_status(result, "steam_release") != "fail":
            raise AssertionError("G3 steam_release " + _check_status(result, "steam_release"))
        if "D11A" not in _blocker_text(result, "steam_release"):
            raise AssertionError("G3 blockers missing D11A")
        return "G3 total=4.51 display=4.51 steam_release=fail D11A=4.0"
    if name == "G4":
        if abs(float(total) - 5.0) >= 1e-6 or abs(float(display) - 5.0) >= 1e-6:
            raise AssertionError("G4 weighted {0} display {1}".format(total, display))
        row = _check_row(result, "steam_release", "d11a_min")
        if row["status"] != "pass":
            raise AssertionError("G4 D11A row " + str(row))
        if _check_status(result, "steam_release") != "untested":
            text = _blocker_text(result, "steam_release")
            raise AssertionError("G4 steam_release not untested: " + text)
        return "G4 total=5.00 display=5.00 d11a=pass steam_release=untested"
    if name == "G5":
        expect = (6 * 5.0 + 89 * 4.0) / 95.0
        if abs(float(total) - expect) >= 1e-6 or abs(float(display) - 4.06) >= 1e-6:
            raise AssertionError("G5 weighted {0} display {1}".format(total, display))
        if "D4" not in weighted["not_applicable"]:
            raise AssertionError("G5 missing D4 not_applicable")
        return "G5 total={0:.6f} display=4.06 na=D4".format(float(total))
    if name == "G6":
        if weighted["complete_total"] is not None or weighted["incomplete"] is not True:
            raise AssertionError("G6 complete_total/incomplete " + str(weighted))
        if weighted["measured_avg"] is None:
            raise AssertionError("G6 missing measured_avg")
        if _check_status(result, "internal") != "untested":
            raise AssertionError("G6 gate " + _check_status(result, "internal"))
        if "D2" not in _blocker_text(result, "internal"):
            raise AssertionError("G6 blockers missing D2")
        return "G6 complete_total=null incomplete=true measured_avg={0} internal=untested".format(
            weighted["measured_avg"]
        )
    raise AssertionError("unknown golden " + name)


def _assert_weights(rules: Mapping[str, Any]) -> None:
    if sum(WEIGHTS_SCHEME_A.values()) != 100 or sum(D11A_SUB_WEIGHTS.values()) != 100:
        raise AssertionError("schema weights are not 100")
    if sum(rules["scheme_a_weights"].values()) != 100 or sum(rules["d11a_sub_weights"].values()) != 100:
        raise AssertionError("rules weights are not 100")
    if abs(float(BOT_ONLY_CEILING) - 4.51) >= 1e-9 or abs(float(BOT_SUBJECTIVE_CAP) - 4.0) >= 1e-9:
        raise AssertionError("cap constants drifted")


def _assert_saved_goldens(repo: Path, rules: Mapping[str, Any]) -> None:
    folder = repo / "source-notes" / "fixtures"
    for name, payload in golden_payloads():
        raw_path = folder / "{0}.json".format(name)
        exp_path = folder / "{0}.expected.json".format(name)
        if not raw_path.is_file() or not exp_path.is_file():
            raise AssertionError("missing golden file " + name)
        saved = json.loads(raw_path.read_text(encoding="utf-8"))
        _same(saved, payload, name)
        expected = json.loads(exp_path.read_text(encoding="utf-8"))
        live = evaluate_payload(payload, rules)
        _same(live, expected, name + ".expected")


def _assert_fixture_bytes(repo: Path, generated: Path) -> None:
    src = generated / "fixtures"
    dst = repo / "fixtures"
    if not dst.is_dir():
        raise AssertionError("repo fixtures/ missing")
    for path in src.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(src)
        other = dst / rel
        if not other.is_file():
            raise AssertionError("missing fixture " + str(rel))
        if path.read_bytes() != other.read_bytes():
            raise AssertionError("fixture drift " + str(rel))


def _run_cli(argv: Sequence[str]) -> Tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = int(main(list(argv)))
    return code, stdout.getvalue(), stderr.getvalue()


def _must(code: int, stdout: str, stderr: str, expect: int, label: str) -> str:
    if code != expect:
        blob = (stdout + "\n" + stderr)[-1500:]
        raise AssertionError("{0} exit {1} != {2}: {3}".format(label, code, expect, blob))
    return stdout


def _load_out(text: str, path: Path) -> Any:
    if path.is_file():
        return json.loads(path.read_text(encoding="utf-8"))
    return json.loads(text)


def _ten_runs() -> str:
    rows = []
    for idx in range(1, 11):
        rows.append(
            {
                "duration_s": 80,
                "error_count": 0,
                "fps_avg": 60,
                "has_audio": True,
                "invariants": {"parser_matches_renderer": True},
                "persona": "mid",
                "render_game_to_text": {"readonly": True, "summary": "满额采样"},
                "run_id": "run-cap-{0:02d}".format(idx),
                "won": idx % 2 == 0,
            }
        )
    return "".join(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n" for row in rows)


def _exercise_commands(root: Path) -> None:
    sample = root / "fixtures" / "sample-action-r1"
    steam = root / "fixtures" / "sample-steam-s2"
    out = root / "out"
    out.mkdir(parents=True, exist_ok=True)

    code, text, err = _run_cli(
        ["art-gate", str(sample / "concept.json"), str(out / "art-gate.json"), "--live", str(sample / "evidence.json")]
    )
    _must(code, text, err, 0, "art-gate")
    art = json.loads((out / "art-gate.json").read_text(encoding="utf-8"))
    drafts = art.get("implementation_fade_p1_drafts") or []
    if not any(item.get("type") == "P1" and float(item.get("drop") or 0) >= 0.5 for item in drafts):
        raise AssertionError("art-gate live fade did not emit a P1 draft: " + json.dumps(drafts, ensure_ascii=False))

    code, text, err = _run_cli(["validate", str(sample / "runs.jsonl"), "--out", str(out / "validate.json")])
    _must(code, text, err, 0, "validate")
    validated = json.loads((out / "validate.json").read_text(encoding="utf-8"))
    if not validated["valid"] or int(validated["excluded_runs_count"]) < 1:
        raise AssertionError("validate did not exclude fps<55: " + text[:500])

    code, text, err = _run_cli(["metrics", str(sample / "runs.jsonl"), str(out / "metrics.json")])
    _must(code, text, err, 0, "metrics")

    code, text, err = _run_cli(
        [
            "score",
            str(out / "metrics.json"),
            str(out / "scores.json"),
            "--config",
            str(root / "fixtures" / "config-internal.json"),
            "--evidence",
            str(sample / "evidence.json"),
        ]
    )
    _must(code, text, err, 0, "score")
    if "dimensions" not in json.loads((out / "scores.json").read_text(encoding="utf-8")):
        raise AssertionError("score output missing dimensions")

    code, text, err = _run_cli(["pack-review", str(sample / "runs.jsonl"), str(out / "pack")])
    _must(code, text, err, 0, "pack-review")
    if not (out / "pack" / "review-pack.json").is_file():
        raise AssertionError("pack-review did not write review-pack.json")

    code, text, err = _run_cli(
        [
            "merge",
            str(sample / "merge-primary.json"),
            str(out / "merged.json"),
            "--review",
            str(sample / "independent-review.json"),
            "--require-citations",
        ]
    )
    _must(code, text, err, 0, "merge")
    merged = json.loads((out / "merged.json").read_text(encoding="utf-8"))
    missing = merged.get("citation_missing_dims") or []
    if "D3" not in missing:
        raise AssertionError("merge did not reject uncited D3: " + json.dumps(missing, ensure_ascii=False))
    d1 = merged["dimensions"]["D1"]["effective_score"]
    if abs(float(d1) - 4.0) >= 1e-6:
        raise AssertionError("merge did not take min on D1: " + str(d1))

    code, text, err = _run_cli(
        [
            "gate",
            str(root / "fixtures" / "shell-metrics.json"),
            str(sample / "steam-merged.json"),
            str(out / "gate-p0.json"),
            "--config",
            str(root / "fixtures" / "config-internal.json"),
            "--findings",
            str(sample / "findings.json"),
        ]
    )
    _must(code, text, err, 0, "gate")
    gate_p0 = json.loads((out / "gate-p0.json").read_text(encoding="utf-8"))
    joined = "\n".join(gate_p0.get("blocking_reasons") or [])
    if gate_p0["status"] != "fail" or "F-P0-01" not in joined or "F-B-01" not in joined:
        raise AssertionError("active P0/B did not block: " + gate_p0["status"] + " " + joined)

    code, text, err = _run_cli(
        [
            "whatif",
            str(root / "fixtures" / "shell-metrics.json"),
            str(sample / "whatif-primary.json"),
            str(out / "whatif.json"),
            "--config",
            str(root / "fixtures" / "config-internal.json"),
            "--improvements",
            str(sample / "improvements.json"),
        ]
    )
    _must(code, text, err, 0, "whatif")
    whatif = json.loads((out / "whatif.json").read_text(encoding="utf-8"))
    warnings = whatif.get("cap_warnings") or []
    if not warnings or not any("+0" in item or "封顶" in item for item in warnings):
        raise AssertionError("whatif missing cap_warnings: " + json.dumps(warnings, ensure_ascii=False))
    path = whatif.get("path_to_gate") or {}
    if path.get("reached") is not True or path.get("combo") != ["I-ART"]:
        raise AssertionError("whatif path_to_gate " + json.dumps(path, ensure_ascii=False))
    capped = [item for item in whatif["items"] if item.get("id") == "I-D3-CAP"]
    if not capped or abs(float(capped[0].get("weighted_delta") or 0)) >= 1e-6:
        raise AssertionError("capped improvement was not +0")

    code, text, err = _run_cli(
        [
            "tasks",
            str(sample / "improvements.json"),
            str(out / "tasks"),
            "--whatif",
            str(out / "whatif.json"),
            "--findings",
            str(sample / "findings.json"),
        ]
    )
    _must(code, text, err, 0, "tasks")
    if not list((out / "tasks").glob("*.md")):
        raise AssertionError("tasks wrote no cards")

    code, text, err = _run_cli(
        [
            "report",
            str(out / "metrics.json"),
            str(out / "scores.json"),
            str(out / "merged.json"),
            str(out / "gate-p0.json"),
            str(out / "report.md"),
            "--art-gate",
            str(out / "art-gate.json"),
            "--brief",
            str(sample / "brief.json"),
            "--findings",
            str(sample / "findings.json"),
            "--improvements",
            str(sample / "improvements.json"),
            "--whatif",
            str(out / "whatif.json"),
            "--previous-merged",
            str(sample / "previous-merged.json"),
            "--previous-improvements",
            str(sample / "previous-improvements.json"),
            "--calibration",
            str(sample / "calibration.json"),
        ]
    )
    _must(code, text, err, 0, "report")
    report = (out / "report.md").read_text(encoding="utf-8")
    headings = [line for line in report.splitlines() if line.startswith("## ")]
    if len(headings) != 10:
        raise AssertionError("report sections {0}: {1}".format(len(headings), headings))
    if "退步告警" not in report or "四仓跨仓桥接" not in report:
        raise AssertionError("report missing regression or bridge section")
    for token in ("game-hit-feel-eval", "game-ui-eval", "设计评审"):
        if token not in report:
            raise AssertionError("report missing bridge " + token)

    code, text, err = _run_cli(
        [
            "calibration",
            str(sample / "calibration.json"),
            str(out / "calibration.csv"),
            "--out-json",
            str(out / "calibration.json"),
            "--bot-scores",
            str(sample / "calibration.json"),
        ]
    )
    _must(code, text, err, 0, "calibration")
    cal = json.loads((out / "calibration.json").read_text(encoding="utf-8"))
    layer1 = cal["layer1_four_questions"]
    layer2 = cal["layer2_minipxi"]
    if not layer1["complete"] or layer1["answered_count"] != 4:
        raise AssertionError("four questions incomplete")
    if layer2["measured_count"] != 11:
        raise AssertionError("miniPXI measured " + str(layer2["measured_count"]))
    suggestions = cal.get("anchor_adjustment_suggestions") or []
    if not any(float(item.get("abs_delta") or 0) >= 1.0 for item in suggestions):
        raise AssertionError("missing >=1.0 anchor suggestion")

    code, text, err = _run_cli(["guard", "--min-available-mb", "1"])
    _must(code, text, err, 0, "guard")

    code, text, err = _run_cli(["sequential", str(sample / "runs.jsonl"), "--out", str(out / "seq-continue.json")])
    _must(code, text, err, 10, "sequential-continue")
    _write_text(out / "runs-max.jsonl", _ten_runs().rstrip("\n"))
    code, text, err = _run_cli(["sequential", str(out / "runs-max.jsonl"), "--out", str(out / "seq-stop.json")])
    _must(code, text, err, 0, "sequential-stop")

    code, text, err = _run_cli(
        ["probe", str(sample / "sample-web"), "--runs", str(sample / "runs.jsonl"), "--out", str(out / "probe-web.json")]
    )
    _must(code, text, err, 0, "probe-web")
    web = json.loads((out / "probe-web.json").read_text(encoding="utf-8"))
    if int(web["summary"]["html_count"]) < 1:
        raise AssertionError("probe did not see sample html")

    code, text, err = _run_cli(
        [
            "probe",
            str(sample / "sample-repo-health"),
            "--repo-health",
            "--out",
            str(out / "probe-health.json"),
        ]
    )
    _must(code, text, err, 0, "probe-health")
    health = json.loads((out / "probe-health.json").read_text(encoding="utf-8"))["repo_health"]
    if health["verdict"] != "FLAKINESS RISK":
        raise AssertionError("repo-health verdict " + str(health["verdict"]))
    counts = health["counts_by_category"]
    if int(counts["swallowed_exit_code"]) < 1 or int(counts["unseeded_random"]) < 1:
        raise AssertionError("repo-health counts " + json.dumps(counts))

    for label, evidence, config, expect in (
        ("steam-s1", steam / "demo-s1-pass.json", "config-steam-s1.json", "pass"),
        ("steam-s2-untested", steam / "release-s2-untested.json", "config-steam-s2.json", "untested"),
        ("steam-s2-pass", steam / "release-s2-pass.json", "config-steam-s2.json", "pass"),
    ):
        dest = out / (label + ".json")
        code, text, err = _run_cli(
            [
                "gate",
                str(root / "fixtures" / "shell-metrics.json"),
                str(sample / "steam-merged.json"),
                str(dest),
                "--config",
                str(root / "fixtures" / config),
                "--evidence",
                str(evidence),
            ]
        )
        _must(code, text, err, 0, label)
        gate = json.loads(dest.read_text(encoding="utf-8"))
        if gate["status"] != expect:
            reasons = "\n".join(gate.get("blocking_reasons") or [])
            raise AssertionError("{0} status {1} != {2}\n{3}".format(label, gate["status"], expect, reasons))
        if label == "steam-s2-untested":
            blob = "\n".join(gate.get("blocking_reasons") or [])
            if "ST5" not in blob or "ST6" not in blob:
                raise AssertionError("S2 untested reasons missing ST5/ST6: " + blob)


def _exercise_r01_adversarial_regressions(root: Path, rules: Mapping[str, Any]) -> None:
    """Adversarial regression suite covering all 11 PT-R01 findings (Blocking #2/#3, P1 #2-#9, P2 #2)."""
    all_five_dims = {dim: _dim(5.0) for dim in ALL_DIMS}
    all_five_dims["D11A"] = {"evidence": "E3", "score": 5.0, "subanchors": _subanchors(5.0)}
    full_s2_ev = _steam_evidence("S2", include_st5_st6=True)
    s2_cfg = {
        "scoring_version": "v2.1-art-first",
        "genre": "action",
        "profile": {"platform": "steam", "stage": "S2"},
        "gate": {"platform_profile": "steam_release"},
    }
    poki_cfg = {
        "scoring_version": "v2.1-art-first",
        "genre": "action",
        "gate": {"platform_profile": "poki"},
    }
    shell_met = {"summary": {"errors_under_normal_load": 0}}

    # --- 1. [Blocking #2] Reject boolean calibrated:true, empty records, and art-only cross-dim unlock ---
    cal_bool = evaluate_human_calibration(True)
    if cal_bool["valid"] or any(cal_bool["subjective_dim_unlocks"].values()):
        raise AssertionError("R01-1: bare boolean calibrated=True unlocked calibration")

    cal_empty = evaluate_human_calibration(
        {"records": [{"reviewer": "owner-lin", "reviewer_type": "owner", "round": "r1"}]}
    )
    if cal_empty["valid"] or any(cal_empty["subjective_dim_unlocks"].values()):
        raise AssertionError("R01-1: empty owner record without scores/evidence/reason unlocked calibration")

    bare_bool_payload = {"calibrated": True, "dims": copy.deepcopy(all_five_dims), "platform": "steam_release"}
    bare_res = evaluate_payload(bare_bool_payload, rules)
    if abs(float(bare_res["weighted"]["total"]) - 4.51) >= 1e-6:
        raise AssertionError("R01-1: bare calibrated:true bypassed Bot 4.51 ceiling: " + str(bare_res["weighted"]["total"]))
    if bare_res["gates"]["steam_release"]["status"] not in ("fail", "untested"):
        raise AssertionError("R01-1: bare calibrated:true passed steam_release")

    # Art-only calibration MUST unlock D11A >4.0 ONLY and MUST keep D3/D10/D11B capped at 4.0
    art_only_rec: Dict[str, Any] = {
        "reviewer": "owner-lin",
        "reviewer_type": "owner",
        "round": "r1",
        "evidence": "shots/art-only.png",
        "reason": "仅评审美术六子锚点",
    }
    for sub in D11A_SUBANCHORS:
        art_only_rec[sub] = 5.0
    art_only_res = evaluate_payload(
        {"calibration": {"records": [art_only_rec]}, "dims": copy.deepcopy(all_five_dims), "platform": "internal"},
        rules,
    )
    if abs(float(art_only_res["dims"]["D11A"]["effective_score"]) - 5.0) >= 1e-6:
        raise AssertionError("R01-1: art-only calibration failed to unlock D11A")
    for sdim in ("D3", "D10", "D11B"):
        if abs(float(art_only_res["dims"][sdim]["effective_score"]) - 4.0) >= 1e-6:
            raise AssertionError("R01-1: art-only calibration leaked unlock to " + sdim)

    # Formal S2 gate MUST reject merged with calibrated:true and no calibration records
    forged_s2_merged = {
        "calibrated": True,
        "dimensions": copy.deepcopy(all_five_dims),
        "scoring_version": "v2.1-art-first",
    }
    forged_s2_gate = evaluate_gate(
        shell_met, forged_s2_merged, s2_cfg, evidence=full_s2_ev, rules=rules, strict_evidence=True
    )
    if forged_s2_gate["status"] not in ("fail", "untested"):
        raise AssertionError("R01-1: forged calibrated:true passed formal S2 gate")

    # --- 2. [Blocking #3] Steam ST5 & ST6 deduplication by tester_id + mandatory ST6 video path ---
    valid_s2_merged = {
        "calibration": _owner_calibration("s2", 5.0, 5.0),
        "dimensions": copy.deepcopy(all_five_dims),
        "scoring_version": "v2.1-art-first",
    }
    dup_st5_ev = copy.deepcopy(full_s2_ev)
    for row in dup_st5_ev["steam"]["playtest_5h"]["testers"]:
        row["tester_id"] = "  T1 "
    g_dup_st5 = evaluate_gate(shell_met, valid_s2_merged, s2_cfg, evidence=dup_st5_ev, rules=rules, strict_evidence=True)
    st5_row = next(c for c in g_dup_st5["checks"] if c["id"] == "steam_st5")
    if st5_row["status"] != "untested":
        raise AssertionError("R01-2: ST5 did not deduplicate tester_id: " + str(st5_row))

    dup_st6_ev = copy.deepcopy(full_s2_ev)
    for row in dup_st6_ev["steam"]["retention_2h"]["testers"]:
        row["tester_id"] = "R1"
    g_dup_st6 = evaluate_gate(shell_met, valid_s2_merged, s2_cfg, evidence=dup_st6_ev, rules=rules, strict_evidence=True)
    st6_row = next(c for c in g_dup_st6["checks"] if c["id"] == "steam_st6")
    if st6_row["status"] != "untested":
        raise AssertionError("R01-2: ST6 did not deduplicate tester_id: " + str(st6_row))

    novid_st6_ev = copy.deepcopy(full_s2_ev)
    for row in novid_st6_ev["steam"]["retention_2h"]["testers"]:
        row.pop("recording_path", None)
    g_novid_st6 = evaluate_gate(shell_met, valid_s2_merged, s2_cfg, evidence=novid_st6_ev, rules=rules, strict_evidence=True)
    st6_nv = next(c for c in g_novid_st6["checks"] if c["id"] == "steam_st6")
    if st6_nv["status"] != "untested":
        raise AssertionError("R01-2: ST6 accepted testers without video/recording path: " + str(st6_nv))

    # --- 3. [P1 #2] Missing companion observation in A1-A6 -> untested (None), all-missing -> D11A None, art-gate missing ref blocked ---
    a1_no_pal = synthesize_d11a(
        subanchors_input=None,
        art_metrics={"art_offstyle_assets": {"value": 0, "reference": "shots/a1.png", "reason": "无跳脱件"}},
        calibrated=False,
        require_evidence_refs=True,
    )
    a1_eff = a1_no_pal["subanchors"]["A1"]["effective_score"]
    if a1_eff is not None:
        raise AssertionError("R01-3: A1 without required palette observation was not untested (None): " + str(a1_eff))

    def _m(v: Any) -> Dict[str, Any]:
        return {"value": v, "reference": "shots/r2.png", "reason": "measured"}

    missing_companions = {
        "art_offstyle_assets": _m(0),
        "art_silhouette_distinct_rate": _m(1.0),
        "art_blind5s_rate": _m(1.0),
        "art_defects": _m(0),
        "art_motion_checklist": _m(5),
        "art_ui_checklist": _m(8),
        "art_thumb_top3_rate": _m(1.0),
    }
    mc_score = score_evaluation(
        metrics=shell_met,
        config={"scoring_version": "v2.1-art-first", "genre": "action"},
        anchors={},
        evidence={"metrics": missing_companions},
    )
    mc_levels = [mc_score["dimensions"]["D11A"]["subanchors"][sub]["effective_score"] for sub in D11A_SUBANCHORS]
    if mc_levels != [None] * 6 or mc_score["dimensions"]["D11A"]["effective_score"] is not None:
        raise AssertionError("R2-P1-2: missing companion metrics did not leave A1-A6 & D11A untested: " + str(mc_levels))

    complete_companions = dict(missing_companions)
    complete_companions.update(
        {
            "art_palette_in_ratio": _m(0.95),
            "art_lookalike_majority": _m(False),
            "art_lowres_assets": _m(0),
            "art_static_area_ratio": _m(0.20),
            "art_ui_form_like": _m(False),
            "art_thumb_128_ok": _m(True),
        }
    )
    cc_score = score_evaluation(
        metrics=shell_met,
        config={"scoring_version": "v2.1-art-first", "genre": "action"},
        anchors={},
        evidence={"metrics": complete_companions},
    )
    if any(cc_score["dimensions"]["D11A"]["subanchors"][sub]["effective_score"] is None for sub in D11A_SUBANCHORS):
        raise AssertionError("R2-P1-2: complete companion metrics failed to score A1-A6")

    bare_d11a_score = score_evaluation(
        metrics=shell_met,
        config={"scoring_version": "v2.1-art-first", "genre": "action"},
        anchors={},
        evidence={"dimensions": {"D11A": {"score": 4.5, "evidence": "E3"}}},
    )
    if bare_d11a_score["dimensions"]["D11A"]["effective_score"] is not None:
        raise AssertionError(
            "R01-3: all-missing A1-A6 fell back to bare D11A total: "
            + str(bare_d11a_score["dimensions"]["D11A"])
        )

    bad_concept = {
        "approved_at": "2026-12-01T00:00:00Z",
        "approved_by": "负责人",
        "items": {
            "A1": {"score": 4.5, "reason": "缺图证引用"},
            "A2": {"score": 4.5, "reference": "concept-a2.png", "reason": "完整"},
            "A3": {"score": 4.5, "reference": "concept-a3.png", "reason": "完整"},
            "A6": {"score": 4.5, "reference": "concept-a6.png", "reason": "完整"},
        },
    }
    bad_ag = evaluate_art_gate(bad_concept)
    if bad_ag["status"] != "untested":
        raise AssertionError("R01-3: art-gate allowed missing reference to pass: " + str(bad_ag["status"]))
    bad_concept_path = root / "out" / "bad-concept.json"
    _write_json(bad_concept_path, bad_concept)
    code, _, _ = _run_cli(
        ["art-gate", str(bad_concept_path), str(root / "out" / "bad-art-gate.json"), "--require-pass"]
    )
    if code == 0:
        raise AssertionError("R01-3: art-gate --require-pass exited 0 despite missing reference")

    # --- 4. [P1 #3] Human calibration NEVER overrides E1 cap, A3 low-DPR deduction, or A1-A6 hard caps ---
    cal_5 = evaluate_human_calibration(_owner_calibration("r1", 5.0, 5.0))
    subs_hard = {
        "A1": {"score": 5.0, "evidence_level": "E1", "reference": "s/a1.png", "reason": "e1"},
        "A2": {"score": 5.0, "evidence_level": "E3", "reference": "s/a2.png", "reason": "lk", "art_lookalike_majority": True},
        "A3": {"score": 5.0, "evidence_level": "E3", "reference": "s/a3.png", "reason": "lr", "art_lowres_assets": 2},
        "A4": {"score": 5.0, "evidence_level": "E3", "reference": "s/a4.png", "reason": "st", "static_area_ratio": 0.55},
        "A5": {"score": 5.0, "evidence_level": "E3", "reference": "s/a5.png", "reason": "fm", "ui_form_like": True},
        "A6": {"score": 5.0, "evidence_level": "E3", "reference": "s/a6.png", "reason": "th", "thumb_128_ok": False},
    }
    synth_hard = synthesize_d11a(subanchors_input=subs_hard, calibrated=True, calibration_info=cal_5)
    expect_caps = {"A1": 3.5, "A2": 2.5, "A3": 4.0, "A4": 3.0, "A5": 3.0, "A6": 3.0}
    for sub, exp_v in expect_caps.items():
        got_v = synth_hard["subanchors"][sub]["effective_score"]
        if got_v is None or abs(float(got_v) - exp_v) > 1e-6:
            raise AssertionError(f"R01-4: calibration bypassed objective cap on {sub}: got {got_v}, expected {exp_v}")

    # --- 5. [P1 #4] Formal gate re-clamps uncalibrated 5s, rejects missing A1-A6, fails A6=False & ST8 readability ---
    poki_ev = {"veto": {k: False for k in rules["platforms"]["poki"]["veto_keys"]}}
    uncal_5_merged = {"calibrated": False, "dimensions": copy.deepcopy(all_five_dims), "scoring_version": "v2.1-art-first"}
    g_poki_uncal = evaluate_gate(shell_met, uncal_5_merged, poki_cfg, evidence=poki_ev, rules=rules, strict_evidence=True)
    if abs(float(g_poki_uncal["weighted_score"]) - 4.51) >= 1e-6:
        raise AssertionError("R01-5: formal gate failed to re-clamp uncalibrated subjective dims: " + str(g_poki_uncal["weighted_score"]))

    no_subs_merged = copy.deepcopy(valid_s2_merged)
    no_subs_merged["dimensions"]["D11A"].pop("subanchors", None)
    g_no_subs = evaluate_gate(shell_met, no_subs_merged, s2_cfg, evidence=full_s2_ev, rules=rules, strict_evidence=True)
    sub_chk = next(c for c in g_no_subs["checks"] if c["id"] == "d11a_subanchors")
    if sub_chk["status"] != "untested":
        raise AssertionError("R01-5: S2 did not block missing A1-A6 subanchors block: " + str(sub_chk))

    a6_bad_merged = copy.deepcopy(valid_s2_merged)
    a6_bad_merged["dimensions"]["D11A"]["subanchors"]["A6"]["capsule_120x45_readable"] = False
    g_a6_bad = evaluate_gate(shell_met, a6_bad_merged, poki_cfg, evidence=poki_ev, rules=rules, strict_evidence=True)
    a6_chk = next(c for c in g_a6_bad["checks"] if c["id"] == "d11a_subanchors")
    if a6_chk["status"] != "fail":
        raise AssertionError("R01-5: A6 capsule_120x45_readable=False did not fail Poki A6>=4.0: " + str(a6_chk))

    st8_miss_ev = copy.deepcopy(full_s2_ev)
    st8_miss_ev["steam"]["store_assets"]["small_capsule"].pop("capsule_small_120x45_legible", None)
    g_st8_miss = evaluate_gate(shell_met, valid_s2_merged, s2_cfg, evidence=st8_miss_ev, rules=rules, strict_evidence=True)
    if next(c for c in g_st8_miss["checks"] if c["id"] == "steam_st8")["status"] != "untested":
        raise AssertionError("R01-5: ST8 missing small_capsule legibility did not mark untested")
    st8_fail_ev = copy.deepcopy(full_s2_ev)
    st8_fail_ev["steam"]["store_assets"]["small_capsule"]["capsule_small_120x45_legible"] = False
    g_st8_fail = evaluate_gate(shell_met, valid_s2_merged, s2_cfg, evidence=st8_fail_ev, rules=rules, strict_evidence=True)
    if next(c for c in g_st8_fail["checks"] if c["id"] == "steam_st8")["status"] != "fail":
        raise AssertionError("R01-5: ST8 small_capsule legibility=False did not fail")

    # --- 6. [P1 #5] Steam illegal stage enum (e.g. S22) MUST fail ---
    bad_stage_cfg = copy.deepcopy(s2_cfg)
    bad_stage_cfg["profile"]["stage"] = "S22"
    g_bad_stage = evaluate_gate(shell_met, valid_s2_merged, bad_stage_cfg, evidence=full_s2_ev, rules=rules, strict_evidence=True)
    if g_bad_stage["status"] != "fail" or not any(c["id"] == "steam_stage_valid" and c["status"] == "fail" for c in g_bad_stage["checks"]):
        raise AssertionError("R01-6: illegal Steam stage S22 did not fail: " + str(g_bad_stage["status"]))

    # --- 7. [P1 #6] Overriding default threshold with empty change_log MUST fail ---
    relax_cfg = copy.deepcopy(s2_cfg)
    relax_cfg["gate"]["st1_min_clean_install_runs"] = 1
    g_relax_nolog = evaluate_gate(shell_met, valid_s2_merged, relax_cfg, evidence=full_s2_ev, rules=rules, strict_evidence=True)
    if not any(c["id"] == "gate_change_log" and c["status"] == "fail" for c in g_relax_nolog["checks"]):
        raise AssertionError("R01-7: threshold override without change_log did not fail")
    relax_cfg["gate"]["change_log"] = [
        {
            "field": "st1_min_clean_install_runs",
            "old": 10,
            "new": 1,
            "approved_by": "owner-lin",
            "reason": "对抗回归测试审批放宽",
            "at": "2026-12-05",
        }
    ]
    g_relax_logged = evaluate_gate(shell_met, valid_s2_merged, relax_cfg, evidence=full_s2_ev, rules=rules, strict_evidence=True)
    if not any(c["id"] == "gate_change_log" and c["status"] == "pass" for c in g_relax_logged["checks"]):
        raise AssertionError("R01-7: valid change_log entry did not pass")

    # --- 8. [P1 #7] WeChat #22 & normal_load_errors distinguish measured 0 vs missing ---
    wc_cfg = {"scoring_version": "v2.1-art-first", "genre": "action", "gate": {"platform_profile": "wechat"}}
    wc_veto = {k: False for k in rules["platforms"]["wechat"]["veto_keys"] if k != "error_or_crash"}
    wc_ev = {"veto": wc_veto, "wechat": {"perf_score": 88, "main_package_mb": 3.2}}
    g_wc_miss = evaluate_gate(
        {"summary": {}}, valid_s2_merged, wc_cfg, evidence=wc_ev, rules=rules, strict_evidence=True
    )
    if next(c for c in g_wc_miss["checks"] if c["id"] == "normal_load_errors")["status"] != "untested":
        raise AssertionError("R01-8: missing normal_load_errors defaulted to pass")
    if next(c for c in g_wc_miss["checks"] if c["id"] == "veto_error_or_crash")["status"] != "untested":
        raise AssertionError("R01-8: missing WeChat #22 error_or_crash defaulted to pass")

    # --- 9. [P1 #8] Review cannot override delta thresholds; bare "E3" is NOT a valid citation ---
    if has_valid_citation({"score": 5.0, "citation": "E3"}) or has_valid_citation({"score": 5.0, "evidence": "E2"}):
        raise AssertionError("R01-9: bare evidence level E3/E2 accepted as citation")
    m_prim = {"dimensions": {"D1": {"effective_score": 5.0, "evidence_level": "E3"}}}
    m_rev = {
        "mean_delta_max": 9.0,
        "item_delta_max": 9.0,
        "dimensions": {
            "D1": {"score": 3.0, "citation": "runs.jsonl#run-novice-01", "reason": "实测偏低"},
            "D2": {"score": 4.5, "citation": "E3", "reason": "无具体引证"},
        },
    }
    m_out = merge_review(m_prim, m_rev, config={"scoring_version": "v2.1-art-first"}, require_citations=True)
    if not m_out["disputed"] or abs(float(m_out["item_delta_max"]) - 1.0) > 1e-9:
        raise AssertionError("R01-9: review.json overrode delta thresholds to suppress dispute")
    if "D2" not in (m_out.get("citation_missing_dims") or []):
        raise AssertionError("R01-9: bare E3 citation on D2 was not rejected")

    # --- 10. [P1 #9] whatif shares strict_evidence=True with formal gate ---
    wf_s2 = run_whatif_single(
        shell_met, valid_s2_merged, set_overrides={"D1": 5.0}, config=s2_cfg
    )
    if wf_s2["after_gate_status"] != "untested":
        raise AssertionError("R01-10: whatif without Steam S2 evidence diverged from formal gate: " + str(wf_s2["after_gate_status"]))

    # --- 11. [P2 #2] runtime_ops --repo-health prioritizes qa/test-history pass rate ---
    hist_repo = root / "hist-repo-suspect"
    _write_text(hist_repo / "app.js", "export const ok = 1;\n")
    _write_text(
        hist_repo / "qa" / "test-history" / "runs.jsonl",
        "\n".join(
            json.dumps({"test": "combat_hit_sync", "passed": ok, "run_id": f"r{i}"})
            for i, ok in enumerate([True, True, True, False], start=1)
        ),
    )
    probe_susp = probe_target(hist_repo, repo_health=True)
    if probe_susp["repo_health"]["verdict"] != "SUSPECT":
        raise AssertionError("R01-11: single-failure <95% alternating history not marked SUSPECT: " + str(probe_susp["repo_health"]))

    hist_repo_conf = root / "hist-repo-confirmed"
    _write_text(hist_repo_conf / "app.js", "export const ok = 1;\n")
    _write_text(
        hist_repo_conf / "qa" / "test-history" / "runs.jsonl",
        "\n".join(
            json.dumps({"test": "combat_hit_sync", "passed": ok, "run_id": f"r{i}"})
            for i, ok in enumerate([True, False, True, False, True], start=1)
        ),
    )
    probe_conf = probe_target(hist_repo_conf, repo_health=True)
    if probe_conf["repo_health"]["verdict"] != "CONFIRMED FLAKY":
        raise AssertionError("R01-11: multi-failure <95% alternating history not marked CONFIRMED FLAKY: " + str(probe_conf["repo_health"]))

    # --- 12. [R2 Blocking #2] Calibration MUST require non-empty round matching current evaluation round ---
    r2_met = {"round": "r2", "summary": {"normal_load_errors": 0}}
    r2_merged = {"round": "r2", "dimensions": copy.deepcopy(all_five_dims), "scoring_version": "v2.1-art-first"}
    r2_cal = _owner_calibration("r2", 5.0, 5.0)
    r2_cal["round"] = "r2"
    g_r2_ok = evaluate_gate(r2_met, r2_merged, s2_cfg, evidence=full_s2_ev, calibration=r2_cal, rules=rules, strict_evidence=True)
    if g_r2_ok["status"] != "pass":
        raise AssertionError("R2-B2: same-round r2 positive control failed: " + str(g_r2_ok["blocking_reasons"]))

    cal_no_round = copy.deepcopy(r2_cal)
    cal_no_round["records"][0].pop("round", None)
    g_r2_noround = evaluate_gate(r2_met, r2_merged, s2_cfg, evidence=full_s2_ev, calibration=cal_no_round, rules=rules, strict_evidence=True)
    hc_nr = next(c for c in g_r2_noround["checks"] if c["id"] == "human_calibration")
    if g_r2_noround["status"] == "pass" or hc_nr["status"] != "untested":
        raise AssertionError("R2-B2: calibration record missing round passed S2: " + str(hc_nr))

    cal_r1_round = copy.deepcopy(r2_cal)
    cal_r1_round["records"][0]["round"] = "r1"
    g_r2_oldround = evaluate_gate(r2_met, r2_merged, s2_cfg, evidence=full_s2_ev, calibration=cal_r1_round, rules=rules, strict_evidence=True)
    hc_or = next(c for c in g_r2_oldround["checks"] if c["id"] == "human_calibration")
    if g_r2_oldround["status"] == "pass" or hc_or["status"] != "untested":
        raise AssertionError("R2-B2: cross-round r1 record unlocked r2 S2: " + str(hc_or))

    # --- 13. [R2 P1-4] Stale parent D11A, merge->gate subanchor min re-synthesis (3.935), and E0 cached-score rejection ---
    stale_vals = {"A1": 3.5, "A2": 3.5, "A3": 4.0, "A4": 3.5, "A5": 3.5, "A6": 4.0}
    stale_m = copy.deepcopy(r2_merged)
    stale_cal = copy.deepcopy(r2_cal)
    for sub_k, sub_v in stale_vals.items():
        stale_m["dimensions"]["D11A"]["subanchors"][sub_k]["score"] = sub_v
        stale_cal["records"][0][sub_k] = sub_v
    g_stale = evaluate_gate(r2_met, stale_m, s2_cfg, evidence=full_s2_ev, calibration=stale_cal, rules=rules, strict_evidence=True)
    if g_stale["status"] != "fail" or next(c for c in g_stale["checks"] if c["id"] == "d11a_min")["status"] != "fail":
        raise AssertionError("R2-P1-4: stale parent D11A=5.0 bypassed subanchors 3.675: " + str(g_stale["blocking_reasons"]))

    low_subs = {"A1": 3.9, "A2": 3.9, "A3": 4.0, "A4": 3.9, "A5": 3.9, "A6": 4.0}
    aa_subs = {k: v + (1.0 if k in ("A1", "A2") else 0.0) for k, v in low_subs.items()}
    bb_subs = {k: v + (1.0 if k not in ("A1", "A2") else 0.0) for k, v in low_subs.items()}
    w_aa = sum(D11A_SUB_WEIGHTS[k] * v for k, v in aa_subs.items()) / 100.0
    w_bb = sum(D11A_SUB_WEIGHTS[k] * v for k, v in bb_subs.items()) / 100.0
    w_low = sum(D11A_SUB_WEIGHTS[k] * v for k, v in low_subs.items()) / 100.0
    mp_r2 = copy.deepcopy(r2_merged)
    mr_r2: Dict[str, Any] = {
        "round": "r2",
        "dimensions": {
            dim: {"score": 5.0, "citation": "shots/r2.png", "reason": "review"}
            for dim in ALL_DIMS
        },
    }
    mp_r2["dimensions"]["D11A"].update(
        score=w_aa,
        raw_score=w_aa,
        effective_score=w_aa,
        subanchors={k: {"score": v} for k, v in aa_subs.items()},
    )
    mr_r2["dimensions"]["D11A"].update(
        score=w_bb,
        subanchors={k: {"score": v, "citation": "shots/r2.png", "reason": "review sub"} for k, v in bb_subs.items()},
    )
    merged_r2 = merge_review(mp_r2, mr_r2, calibration=r2_cal, require_citations=True)
    if merged_r2["disputed"]:
        raise AssertionError("R2-P1-4: control merge should not be disputed")
    got_d11a = merged_r2["dimensions"]["D11A"]["effective_score"]
    if got_d11a is None or abs(float(got_d11a) - w_low) > 1e-6:
        raise AssertionError(f"R2-P1-4: merge did not recompute D11A from min subanchors: got {got_d11a}, expected {w_low}")
    g_merged_r2 = evaluate_gate(r2_met, merged_r2, s2_cfg, evidence=full_s2_ev, calibration=r2_cal, rules=rules, strict_evidence=True)
    if g_merged_r2["status"] != "fail":
        raise AssertionError("R2-P1-4: merged D11A 3.935 passed S2 4.2 gate: " + str(g_merged_r2["status"]))

    e0_cached_m = copy.deepcopy(r2_merged)
    e0_cached_m["dimensions"]["D12"]["evidence_level"] = "E0"
    g_e0_d12 = evaluate_gate(r2_met, e0_cached_m, s2_cfg, evidence=full_s2_ev, calibration=r2_cal, rules=rules, strict_evidence=True)
    if g_e0_d12["status"] == "pass" or next(c for c in g_e0_d12["checks"] if c["id"] == "d12_min")["status"] != "untested":
        raise AssertionError("R2-P1-4: E0 D12 with legacy cached 5.0 passed S2")

    # --- 14. [R2 P1-6] gate_change_log MUST verify old/new values match actual baseline & effective override ---
    mismatch_cfg = copy.deepcopy(s2_cfg)
    mismatch_cfg["gate"]["st1_min_clean_install_runs"] = 1
    mismatch_cfg["gate"]["change_log"] = [
        {
            "field": "st1_min_clean_install_runs",
            "old": 10,
            "new": 9,
            "approved_by": "owner-lin",
            "reason": "仅批到 9 但实际改成了 1",
            "at": "2026-12-05",
        }
    ]
    ev_one_run = copy.deepcopy(full_s2_ev)
    ev_one_run["steam"]["build"]["clean_install_runs"] = 1
    g_log_mismatch = evaluate_gate(r2_met, r2_merged, mismatch_cfg, evidence=ev_one_run, calibration=r2_cal, rules=rules, strict_evidence=True)
    if g_log_mismatch["status"] != "fail" or next(c for c in g_log_mismatch["checks"] if c["id"] == "gate_change_log")["status"] != "fail":
        raise AssertionError("R2-P1-6: change_log 10->9 passed actual 10->1 override")
    mismatch_cfg["gate"]["change_log"][0]["new"] = 1
    g_log_match = evaluate_gate(r2_met, r2_merged, mismatch_cfg, evidence=ev_one_run, calibration=r2_cal, rules=rules, strict_evidence=True)
    if g_log_match["status"] != "pass":
        raise AssertionError("R2-P1-6: matching change_log 10->1 failed: " + str(g_log_match["blocking_reasons"]))


    # --- 15. [Gate2 Blocking] Cross-round conflict (stale r1 merged+cal vs fresh r2 metrics+evidence) MUST block S2 ---
    stale_r1_merged = copy.deepcopy(r2_merged)
    stale_r1_merged["round"] = "r1"
    stale_r1_cal = _owner_calibration("r1", 5.0, 5.0)
    stale_r1_cal["round"] = "r1"
    ev_r2 = copy.deepcopy(full_s2_ev)
    ev_r2["round"] = "r2"
    g_cross_conflict = evaluate_gate(
        r2_met, stale_r1_merged, s2_cfg, evidence=ev_r2, calibration=stale_r1_cal, rules=rules, strict_evidence=True
    )
    hc_cc = next(c for c in g_cross_conflict["checks"] if c["id"] == "human_calibration")
    if g_cross_conflict["status"] == "pass" or hc_cc["status"] != "untested":
        raise AssertionError("Gate2-B1: stale r1 merged+cal cleared r2 metrics+evidence S2: " + str(hc_cc))
    if "r1" not in hc_cc["detail"].lower() or "r2" not in hc_cc["detail"].lower():
        raise AssertionError("Gate2-B1: conflict detail missing round set r1/r2: " + str(hc_cc["detail"]))

    # --- 16. [Gate2 P1] D11A A1-A6 direct subscores with explicit null companion observations MUST be untested ---
    g2_subs = {
        "A1": ("art_offstyle_assets", 0, "art_palette_in_ratio", 0.95),
        "A2": ("art_silhouette_distinct_rate", 0.98, "art_lookalike_majority", False),
        "A3": ("art_defects", 0, "art_lowres_assets", 0),
        "A4": ("art_motion_checklist", 5, "art_static_area_ratio", 0.1),
        "A5": ("art_ui_checklist", 8, "art_ui_form_like", False),
        "A6": ("art_thumb_top3_rate", 0.7, "art_thumb_128_ok", True),
    }
    base_obs: Dict[str, Any] = {a: v for a, v, _b, _bv in g2_subs.values()}
    base_obs["art_blind5s_rate"] = 0.9
    for companion_present in (False, True):
        obs_vals = dict(base_obs)
        for _a, _v, b_key, b_val in g2_subs.values():
            obs_vals[b_key] = b_val if companion_present else None
        met_map = {
            k: {"value": v, "reference": "obs.json#" + k, "reason": "observation sheet entry"}
            for k, v in obs_vals.items()
        }
        direct_subs = {
            sk: {
                "score": 5,
                "evidence": "E3",
                "reference": "obs.json#" + a_key,
                "reason": "uses same observation sheet",
                b_key: obs_vals[b_key],
            }
            for sk, (a_key, _v, b_key, _bv) in g2_subs.items()
        }
        res_dir = synthesize_d11a(
            subanchors_input=direct_subs,
            art_metrics=met_map,
            calibrated=False,
            require_evidence_refs=True,
        )
        got_subs = [res_dir["subanchors"][k]["effective_score"] for k in ("A1", "A2", "A3", "A4", "A5", "A6")]
        if companion_present:
            if got_subs != [5.0, 5.0, 5.0, 5.0, 5.0, 4.0] or res_dir["effective_score"] != 4.0:
                raise AssertionError(f"Gate2-P1-D11A: complete direct subs regression: {got_subs} / {res_dir['effective_score']}")
        else:
            if got_subs != [None] * 6 or res_dir["effective_score"] is not None:
                raise AssertionError(f"Gate2-P1-D11A: explicit null companion scored via direct subscore: {got_subs} / {res_dir['effective_score']}")


def _assert_cli_utf8_cookie(repo: Path) -> None:
    import tokenize as _tokenize

    targets = [
        repo / "tools" / "bundle_skill_cli.py",
        repo / "tools" / "playtest_eval_cli.py",
    ]
    for path in targets:
        if not path.is_file():
            continue
        lines = path.read_bytes().splitlines()
        if len(lines) < 2 or lines[1] != b"# -*- coding: utf-8 -*-":
            raise AssertionError(f"Gate2-P1-Py39: {path.name} missing line-2 UTF-8 coding cookie")
        with path.open("rb") as fh:
            enc, _ = _tokenize.detect_encoding(fh.readline)
        if enc != "utf-8":
            raise AssertionError(f"Gate2-P1-Py39: {path.name} detected encoding {enc!r} != 'utf-8'")


def _exercise_video_v11_pipeline(tmp: Path) -> None:
    """Lightweight offline v1.1 video pipeline check (zero network / zero ffprobe)."""
    from .cli import build_parser

    parser = build_parser()
    sub_actions = [a for a in parser._actions if getattr(a, "choices", None) and isinstance(a.choices, dict)]
    if not sub_actions or len(sub_actions[0].choices) != 19:
        raise AssertionError(
            "v1.6 CLI must expose 19 subcommands (18 + balance-audit), got "
            + str(len(sub_actions[0].choices) if sub_actions else 0)
        )

    probe_dir = tmp / "v11_probe"
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        rc_p = main(
            [
                "video-probe",
                "--synthetic",
                "hitfeel_combat",
                "--out-dir",
                str(probe_dir),
                "--genre",
                "action",
                "--no-sheets",
            ]
        )
    if rc_p != 0 or not (probe_dir / "video-probe.json").is_file():
        raise AssertionError(f"v1.1 self-test video-probe failed: rc={rc_p}")

    vscore_path = tmp / "v11_score.json"
    buf2 = io.StringIO()
    with contextlib.redirect_stdout(buf2):
        rc_s = main(
            [
                "video-score",
                str(probe_dir / "video-probe.json"),
                str(vscore_path),
                "--genre",
                "action",
            ]
        )
    if rc_s != 0 or not vscore_path.is_file():
        raise AssertionError(f"v1.1 self-test video-score failed: rc={rc_s}")
    vscore = json.loads(vscore_path.read_text(encoding="utf-8"))
    if vscore["evidence_patch"]["dimension_evidence"]["D3"]["suggested_score"] > 4.0:
        raise AssertionError("v1.1 self-test uncalibrated D3 exceeded 4.0 Bot cap")

    # Verify score --video, gate --video, and report --video smooth integration
    fixtures_dir = tmp / "fixtures"
    sample_dir = fixtures_dir / "sample-action-r1"
    v_metrics = tmp / "v11_metrics.json"
    v_primary = tmp / "v11_primary.json"
    v_gate = tmp / "v11_gate.json"
    v_report = tmp / "v11_report.md"
    with contextlib.redirect_stdout(io.StringIO()):
        rc_mt = main(["metrics", str(sample_dir / "runs.jsonl"), str(v_metrics)])
        rc_sc = main(
            [
                "score",
                str(v_metrics),
                str(v_primary),
                "--config",
                str(fixtures_dir / "config-internal.json"),
                "--evidence",
                str(sample_dir / "evidence.json"),
                "--video",
                str(vscore_path),
            ]
        )
        rc_gt = main(
            [
                "gate",
                str(v_metrics),
                str(v_primary),
                str(v_gate),
                "--config",
                str(fixtures_dir / "config-internal.json"),
                "--evidence",
                str(sample_dir / "evidence.json"),
                "--video",
                str(vscore_path),
            ]
        )
        rc_rp = main(
            [
                "report",
                str(v_metrics),
                str(v_primary),
                str(v_primary),
                str(v_gate),
                str(v_report),
                "--video",
                str(vscore_path),
            ]
        )
    if rc_mt != 0 or rc_sc != 0 or rc_gt != 0 or rc_rp != 0:
        raise AssertionError(f"v1.1 metrics/score/gate/report --video failed: {(rc_mt, rc_sc, rc_gt, rc_rp)}")
    rep_txt = v_report.read_text(encoding="utf-8")
    if "M1" not in rep_txt or "E1" not in rep_txt:
        raise AssertionError("v1.1 report --video missing M1-M6 / E1-E8 section")


def _exercise_balance_v16_pipeline(tmp: Path) -> None:
    """Exercise v1.6 balance-audit CLI, SVG emission, narrative N/A, and D5/D6/D9/D3 fusion."""
    bal_runs = tmp / "v16_balance_runs.jsonl"
    rows = []
    for idx in range(1, 5):
        rows.append(
            {
                "run_id": f"st-v16-{idx}",
                "persona": "mid" if idx <= 2 else "serious",
                "won": idx >= 2,
                "duration_s": 120.0,
                "fps_avg": 60.0,
                "error_count": 0,
                "has_audio": True,
                "render_game_to_text": {"readonly": True},
                "invariants": {"ok": True},
                "combat_telemetry": {
                    "enemy_kills": [
                        {"tier": "fodder", "hits_to_kill": 4, "ttk_s": 1.6, "weakpoint": False},
                        {"tier": "fodder", "hits_to_kill": 2, "ttk_s": 0.9, "weakpoint": True},
                        {"tier": "elite", "hits_to_kill": 12, "ttk_s": 8.0, "weakpoint": False},
                    ],
                    "weakpoint_hit_rate": 0.45 if idx <= 2 else 0.80,
                    "mistakes_to_die": 4,
                    "instant_melt_death": False,
                    "wave_summaries": [
                        {"wave": 1, "cleared": True, "damage_taken": 12.0, "kill_count": 8, "duration_s": 22.0, "relief_s": 4.0, "intensity": 1.0},
                        {"wave": 2, "cleared": idx >= 2, "damage_taken": 28.0, "kill_count": 12, "duration_s": 25.0, "relief_s": 4.5, "intensity": 2.0},
                    ],
                    "tempo_contrast_ratio": 2.0,
                    "hitfeel_events": [
                        {"tier": "light", "hitstop_ms": 20.0, "time_s": 1.0},
                        {"tier": "medium", "hitstop_ms": 45.0, "time_s": 2.5},
                        {"tier": "heavy", "hitstop_ms": 80.0, "time_s": 4.0},
                        {"tier": "finisher", "hitstop_ms": 110.0, "time_s": 6.0},
                    ],
                },
            }
        )
    bal_runs.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
    out_json = tmp / "v16_balance_audit.json"
    out_svg = tmp / "v16_balance_audit.svg"
    out_na = tmp / "v16_balance_na.json"
    with contextlib.redirect_stdout(io.StringIO()):
        rc1 = main(["balance-audit", str(bal_runs), "--genre", "action", "--svg", str(out_svg), "--out", str(out_json)])
        rc2 = main(["balance-audit", str(bal_runs), "--genre", "narrative", "--out", str(out_na)])
    if rc1 != 0 or rc2 != 0 or not out_json.is_file() or not out_svg.is_file():
        raise AssertionError(f"v1.6 balance-audit CLI failed: rc={(rc1, rc2)}")
    doc1 = json.loads(out_json.read_text(encoding="utf-8"))
    doc_na = json.loads(out_na.read_text(encoding="utf-8"))
    if not doc1.get("applicable") or doc1.get("composite_score", 0) < 4.0:
        raise AssertionError(f"v1.6 healthy balance-audit unexpected: {doc1.get('composite_score')}")
    if doc_na.get("applicable") is not False or doc_na.get("status") != "not_applicable":
        raise AssertionError(f"v1.6 narrative balance-audit should be not_applicable: {doc_na.get('status')}")
    if "<svg" not in out_svg.read_text(encoding="utf-8"):
        raise AssertionError("v1.6 balance-audit SVG invalid")


def run_self_test(repo_root: Optional[Path] = None) -> int:
    """Return 0 when every red line passes. Called with no args by cli --self-test."""
    try:
        repo = Path(repo_root) if repo_root is not None else _discover_repo_root()
        rules = load_rules()
        _assert_weights(rules)
        lines: List[str] = []
        for name, payload in golden_payloads():
            result = evaluate_payload(payload, rules)
            lines.append(_assert_golden_contract(name, result))
        if repo is not None:
            _assert_saved_goldens(repo, rules)
            _assert_cli_utf8_cookie(repo)
        with tempfile.TemporaryDirectory(prefix="pt-selftest-") as tmp:
            tmp_path = Path(tmp)
            write_dataset(tmp_path)
            if repo is not None:
                _assert_fixture_bytes(repo, tmp_path)
            _exercise_commands(tmp_path)
            _exercise_r01_adversarial_regressions(tmp_path, rules)
            _exercise_video_v11_pipeline(tmp_path)
            _exercise_balance_v16_pipeline(tmp_path)
        print("SELF-TEST OK")
        for line in lines:
            print(line)
        return 0
    except Exception as exc:
        print("SELF-TEST FAILED: {0}".format(exc))
        traceback.print_exc()
        return 1

