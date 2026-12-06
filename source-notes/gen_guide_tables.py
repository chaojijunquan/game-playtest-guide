#!/usr/bin/env python3
"""Fill or check Markdown tables from data/playtest-rules JSON.

Stdlib only. Reads UTF-8 (no BOM) and writes LF.
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
KNOWN_IDS = ("weights", "platform-gates", "steam-st-matrix")
PLATFORM_ORDER = (
    "internal",
    "poki",
    "ios",
    "wechat",
    "wechat_ua",
    "steam_demo",
    "steam_release",
)
GROUP_LABEL = {"art": "美术", "gameplay": "玩法", "uxtech": "体验技术"}
DIM_LABEL = {
    "D1": "D1 上手",
    "D2": "D2 操控",
    "D3": "D3 反馈",
    "D4": "D4 预警",
    "D5": "D5 挑战",
    "D6": "D6 决策",
    "D7": "D7 内容",
    "D8": "D8 构筑",
    "D9": "D9 节奏",
    "D10": "D10 耐玩",
    "D11A": "D11A 美术品质",
    "D11B": "D11B 声音与题材文字",
    "D12": "D12 稳定",
}
ST_LABEL = {
    "ST1": "ST1 安装、启动与退出",
    "ST2": "ST2 帧率与帧时间",
    "ST3": "ST3 1280×800 字高",
    "ST4": "ST4 键鼠与手柄",
    "ST5": "ST5 真人约 5 小时",
    "ST6": "ST6 前 2 小时留存",
    "ST7": "ST7 Demo 形态",
    "ST8": "ST8 商店素材",
    "ST9": "ST9 语言",
    "ST10": "ST10 内容调查与 AI 披露",
    "ST11": "ST11 平台与构建号",
    "ST12": "ST12 本地存档与云存档",
}
MARKER = re.compile(r"<!-- (BEGIN|END):([A-Za-z0-9-]+) -->")


def fmt_num(value):
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "需要" if value else "不需要"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if abs(value - round(value)) < 1e-9:
            return f"{value:.1f}"
        text = f"{value:.4f}".rstrip("0").rstrip(".")
        return text
    return str(value)


def read_lf(path: Path) -> str:
    data = path.read_bytes()
    if data.startswith(b"\xef\xbb\xbf"):
        raise SystemExit(f"BOM is not allowed: {path}")
    text = data.decode("utf-8")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def write_lf(path: Path, text: str) -> None:
    if text and not text.endswith("\n"):
        text += "\n"
    path.write_bytes(text.encode("utf-8"))


def load_rules(path: Path) -> dict:
    rules = json.loads(read_lf(path))
    weights = rules["scheme_a_weights"]
    if sum(weights.values()) != 100:
        raise SystemExit(f"scheme_a_weights sum to {sum(weights.values())}, expected 100")
    seen = []
    for name, group in rules["groups"].items():
        total = sum(weights[dim] for dim in group["dims"])
        if total != group["weight"]:
            raise SystemExit(f"group {name} weight {group['weight']} != {total}")
        seen.extend(group["dims"])
    if sorted(seen) != sorted(weights):
        raise SystemExit("group dims do not match scheme_a_weights")
    platforms = rules["platforms"]
    missing = [name for name in PLATFORM_ORDER if name not in platforms]
    if missing:
        raise SystemExit(f"missing platforms: {missing}")
    stages = rules["steam"]["applicability"]
    for stage in ("S0", "S1", "S2"):
        row = stages[stage]
        for index in range(1, 13):
            key = f"ST{index}"
            if key not in row:
                raise SystemExit(f"steam applicability missing {stage} {key}")
    return rules


def render_weights(rules: dict) -> str:
    subjective = set(rules["subjective_dims"])
    caps = rules["missing_submetric_caps"]
    bot_cap = fmt_num(rules["bot_subjective_cap"])
    lines = [
        "| 分组 | 维度 | 权重 | 主观维 Bot≤4 | 缺项封顶 |",
        "| --- | --- | ---: | --- | --- |",
    ]
    for name, group in rules["groups"].items():
        label = GROUP_LABEL.get(name, name)
        group_cell = f"{label}（{group['weight']}）"
        for dim in group["dims"]:
            mark = f"≤{bot_cap}" if dim in subjective else "—"
            missing = fmt_num(caps[dim]) if dim in caps else "—"
            lines.append(
                f"| {group_cell} | {DIM_LABEL.get(dim, dim)} | {rules['scheme_a_weights'][dim]} | {mark} | {missing} |"
            )
    return "\n".join(lines)


def render_a_sub(platform: dict) -> str:
    base = fmt_num(platform["a_sub_min"])
    overrides = platform.get("a_sub_overrides") or {}
    if not overrides:
        return base
    extra = "，".join(f"{key}≥{fmt_num(overrides[key])}" for key in sorted(overrides))
    return f"{base}（{extra}）"


def render_platform_gates(rules: dict) -> str:
    lines = [
        "| 平台 | 加权总分 | D11A | A 子项 | D3 | 玩法组 | 全维底线 | D12&D2 | 真人校准 |",
        "| --- | ---: | ---: | --- | ---: | --- | ---: | --- | --- |",
    ]
    for name in PLATFORM_ORDER:
        row = rules["platforms"][name]
        pair = f"{fmt_num(row['d12_min'])} / {fmt_num(row['d2_min'])}"
        lines.append(
            "| {name} | {weighted} | {d11a} | {a_sub} | {d3} | {gameplay} | {all_dims} | {pair} | {human} |".format(
                name=name,
                weighted=fmt_num(row["weighted_min"]),
                d11a=fmt_num(row["d11a_min"]),
                a_sub=render_a_sub(row),
                d3=fmt_num(row["d3_min"]),
                gameplay=fmt_num(row["gameplay_group_min"]),
                all_dims=fmt_num(row["all_dims_min"]),
                pair=pair,
                human=fmt_num(bool(row["require_human_calibration"])),
            )
        )
    return "\n".join(lines)


def _px(pair) -> str:
    return f"{pair[0]}×{pair[1]}"


def render_steam_thresholds(rules: dict) -> dict:
    steam = rules["steam"]
    limits = steam["thresholds"]
    assets = steam["assets"]
    rate = limits["st6_min_rate"]
    rate_text = f"{int(round(float(rate) * 100))}%" if float(rate) <= 1 else fmt_num(rate)
    demo = limits["st7_range_min"]
    languages = "、".join(limits["required_languages"])
    platforms = "、".join(limits["required_platforms"])
    shots = assets["screenshots_min"]
    return {
        "ST1": f"干净安装 ≥{limits['st1_min_clean_install_runs']}，经平台玩满 ≥{limits['st1_min_session_minutes']} 分钟",
        "ST2": (
            f"1080p 平均帧率 ≥{limits['st2_min_fps_avg_1080p']}，"
            f"P95 帧时间 ≤{limits['st2_max_p95_frame_ms']} ms，"
            f"Deck 800p ≥{limits['st2_min_deck_fps_800p']}"
        ),
        "ST3": (
            f"1280×800 最小字高 ≥{limits['st3_min_text_px_1280x800']}px"
            f"（官方参考线 {limits['st3_official_floor_px']}px）"
        ),
        "ST4": "键鼠可完整游玩；发售档另要求手柄可完整游玩",
        "ST5": (
            f"≥{limits['st5_min_testers']} 人 × ≥{limits['st5_min_hours']} 小时，"
            f"最后新内容时间中位数 ≥{fmt_num(limits['st5_min_median_h'])} 小时"
        ),
        "ST6": f"≥{limits['st6_min_testers']} 人，2 小时后仍继续的比例 ≥{rate_text}",
        "ST7": f"≥{limits['st7_min_testers']} 名真人，中位时长 {demo[0]}～{demo[1]} 分钟",
        "ST8": (
            f"页眉 {_px(assets['header_capsule'])}，小胶囊 {_px(assets['small_capsule'])}，"
            f"主胶囊 {_px(assets['main_capsule'])}，竖版 {_px(assets['vertical_capsule'])}，"
            f"库主视觉 {_px(assets['library_hero'])}，安全区 {_px(assets['library_hero_safe_area'])}；"
            f"截图 ≥{shots['count']} 张且 ≥{shots['width']}×{shots['height']}，"
            f"全年龄 ≥{limits['st8_min_all_ages_screenshots']}"
        ),
        "ST9": f"至少包含 {languages}",
        "ST10": "内容调查与生成式 AI 披露必须填完，成人内容标记不能留空",
        "ST11": f"至少声明 {platforms}，构建号与送审构建一致",
        "ST12": "本地存档可读，云存档不丢档；规则 JSON 未另给数值阈值",
    }


def render_steam_matrix(rules: dict) -> str:
    applicability = rules["steam"]["applicability"]
    thresholds = render_steam_thresholds(rules)
    lines = [
        "| 检查 | S0 | S1 | S2 | 关键达标阈值 |",
        "| --- | --- | --- | --- | --- |",
    ]
    for index in range(1, 13):
        key = f"ST{index}"
        cells = []
        for stage in ("S0", "S1", "S2"):
            flag = applicability[stage][key]
            cells.append("查" if flag == "check" else "不适用" if flag == "not_applicable" else flag)
        lines.append(
            f"| {ST_LABEL[key]} | {cells[0]} | {cells[1]} | {cells[2]} | {thresholds[key]} |"
        )
    return "\n".join(lines)


RENDERERS = {
    "weights": render_weights,
    "platform-gates": render_platform_gates,
    "steam-st-matrix": render_steam_matrix,
}


def render_block(block_id: str, rules: dict) -> str:
    body = RENDERERS[block_id](rules).rstrip("\n")
    return f"<!-- BEGIN:{block_id} -->\n{body}\n<!-- END:{block_id} -->"


def transform(text: str, rules: dict):
    matches = list(MARKER.finditer(text))
    if not matches and "<!-- BEGIN:" in text:
        raise SystemExit("unclosed or malformed marker")
    pieces = []
    cursor = 0
    open_id = None
    seen = []
    for match in matches:
        kind, block_id = match.group(1), match.group(2)
        if kind == "BEGIN":
            if open_id is not None:
                raise SystemExit(f"unclosed block: {open_id}")
            if block_id not in RENDERERS:
                raise SystemExit(f"unsupported block id: {block_id}")
            pieces.append(text[cursor:match.start()])
            open_id = block_id
        else:
            if open_id is None:
                raise SystemExit(f"END without BEGIN: {block_id}")
            if block_id != open_id:
                raise SystemExit(f"mismatched END {block_id} for {open_id}")
            pieces.append(render_block(open_id, rules))
            seen.append(open_id)
            cursor = match.end()
            open_id = None
    if open_id is not None:
        raise SystemExit(f"unclosed block: {open_id}")
    pieces.append(text[cursor:])
    return "".join(pieces), seen


def resolve(path_str: str) -> Path:
    path = Path(path_str)
    if path.is_absolute():
        return path
    cwd_path = Path.cwd() / path
    if cwd_path.exists() or (Path.cwd() / path.parent).exists():
        return cwd_path
    return ROOT / path


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Fill guide tables from playtest rules JSON.")
    parser.add_argument("--rules", default="data/playtest-rules.v1.2.json")
    parser.add_argument("--files", nargs="*", default=None)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args(argv)
    files = args.files if args.files else ["README.md", "游戏试玩评测指南.md"]
    rules_path = resolve(args.rules)
    if not rules_path.is_file():
        raise SystemExit(f"rules not found: {rules_path}")
    rules = load_rules(rules_path)
    failed = False
    for name in files:
        path = resolve(name)
        if not path.is_file():
            print(f"missing file: {path}", file=sys.stderr)
            failed = True
            continue
        original = read_lf(path)
        updated, seen = transform(original, rules)
        if updated == original:
            print(f"ok {path.name}: {', '.join(seen) if seen else 'no blocks'}")
            continue
        if args.check:
            print(f"DIFF {path}")
            for line in difflib.unified_diff(
                original.splitlines(),
                updated.splitlines(),
                fromfile=str(path),
                tofile=str(path) + " (generated)",
                lineterm="",
            ):
                print(line)
            failed = True
            continue
        write_lf(path, updated)
        print(f"updated {path.name}: {', '.join(seen)}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
