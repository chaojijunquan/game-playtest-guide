"""Sanitized improvement task card generator with 5-repo cross-skill bridging hints.

Pure Python 3.9+ standard library (zero third-party dependencies).
Generates `tasks/Ixx.md` (UTF-8 without BOM + LF), non-overwriting by default (`--force` overwrites).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Union

from .schema import round_half_up

PathLike = Union[str, Path]


def _extract_items(doc: Any) -> List[Mapping[str, Any]]:
    if isinstance(doc, Mapping) and isinstance(doc.get("items"), list):
        return [x for x in doc["items"] if isinstance(x, Mapping)]
    if isinstance(doc, Sequence) and not isinstance(doc, (str, bytes)):
        return [
            x
            for x in doc
            if isinstance(x, Mapping) and not ("path_to_gate" in x and "id" not in x)
        ]
    return []


def _index_findings(findings: Any) -> Dict[str, Mapping[str, Any]]:
    idx: Dict[str, Mapping[str, Any]] = {}
    for f in _extract_items(findings):
        fid = str(f.get("id") or "").strip()
        if fid:
            idx[fid] = f
    return idx


def _index_whatif(whatif: Any) -> Dict[str, Mapping[str, Any]]:
    idx: Dict[str, Mapping[str, Any]] = {}
    if isinstance(whatif, Mapping) and isinstance(whatif.get("items"), list):
        for w in whatif["items"]:
            if isinstance(w, Mapping) and w.get("id"):
                idx[str(w["id"])] = w
    return idx


def detect_bridge_hints(
    item: Mapping[str, Any],
    findings_index: Optional[Mapping[str, Mapping[str, Any]]] = None,
) -> List[Dict[str, str]]:
    """Auto-detect 5-repo cross-skill bridge hints (hit-feel, UI, game-design loop/balance/review)."""
    f_idx = findings_index or {}
    dims: Set[str] = set()
    submetrics: Set[str] = set()
    finding_types: Set[str] = set()
    route_buckets: Set[str] = set()

    if isinstance(item.get("dimensions"), Sequence) and not isinstance(item.get("dimensions"), str):
        dims.update(str(d) for d in item["dimensions"])
    elif isinstance(item.get("dimensions"), Mapping):
        dims.update(str(d) for d in item["dimensions"].keys())

    if isinstance(item.get("dimensions_targeted"), Sequence) and not isinstance(item.get("dimensions_targeted"), str):
        dims.update(str(d) for d in item["dimensions_targeted"])

    if item.get("subanchor"):
        submetrics.add(str(item["subanchor"]))

    eg = item.get("expected_gain")
    if isinstance(eg, Mapping) and isinstance(eg.get("dimensions"), Mapping):
        dims.update(str(d) for d in eg["dimensions"].keys())

    wf = item.get("whatif")
    if isinstance(wf, Mapping):
        for bag_k in ("set", "evidence_set"):
            bag = wf.get(bag_k)
            if isinstance(bag, Mapping):
                submetrics.update(str(k) for k in bag.keys())

    if item.get("route_bucket"):
        route_buckets.add(str(item["route_bucket"]).lower())

    linked_fids = item.get("findings") or []
    for fid in linked_fids:
        f = f_idx.get(str(fid))
        if not f:
            continue
        if f.get("type"):
            finding_types.add(str(f["type"]).upper())
        if f.get("route_bucket"):
            route_buckets.add(str(f["route_bucket"]).lower())
        if isinstance(f.get("dimensions"), Sequence) and not isinstance(f.get("dimensions"), str):
            dims.update(str(d) for d in f["dimensions"])
        if isinstance(f.get("submetrics"), Sequence) and not isinstance(f.get("submetrics"), str):
            submetrics.update(str(s) for s in f["submetrics"])

    text_blob = " ".join(
        str(item.get(k) or "")
        for k in ("why", "change", "title", "location", "bridge_skill")
    ).lower()

    hints: List[Dict[str, str]] = []

    # 1. D3 Hit Feel bridge
    if "D3" in dims or any(tok in text_blob for tok in ("d3", "打击感", "顿帧", "震屏", "闪白", "击退")):
        hints.append(
            {
                "trigger": "D3（打击感 / 反馈）",
                "bridge": "game-hit-feel-eval（逐帧取证） -> game-hit-feel-add（修复）",
                "detail": "涉及打击感或反馈四拍（预兆/动作/命中/收尾），建议先用 game-hit-feel-eval 录屏逐帧取证，再交给 game-hit-feel-add 接入四档反馈。",
            }
        )

    # 2. D11A / A5 UI consistency & readability bridge
    ui_sub_hits = {"A5", "art_ui_checklist", "art_ui_form_like", "ui_form_like"}
    if (
        "D11A" in dims
        or "A5" in dims
        or bool(submetrics & ui_sub_hits)
        or any(tok in text_blob for tok in ("d11a", "a5", "hud", "表单式 ui", "字号", "对比度", "安全区"))
    ):
        hints.append(
            {
                "trigger": "D11A / A5（UI 一致性与可读性）",
                "bridge": "game-ui-eval（多端取证） -> game-ui-add（修复）",
                "detail": "涉及 UI 视觉一致性、可读性或 HUD 布局，建议先用 game-ui-eval 做多端安全区与对比度取证，再交给 game-ui-add 修复。",
            }
        )

    # 3. D1/D4/D6/D7/D8 Core Loop, Onboarding, Telegraphs, Decisions & Builds bridge
    loop_dims = sorted(dims & {"D1", "D4", "D6", "D7", "D8"})
    if loop_dims or any(tok in text_blob for tok in ("game-design-loop", "game-design-brief")):
        if "D1" in loop_dims or "game-design-brief" in text_blob:
            loop_bridge = "game-design-brief -> game-design-loop（上手与核心循环设计）"
        else:
            loop_bridge = "game-design-loop（核心循环、决策与构筑设计）"
        loop_trigger = f"{'/'.join(loop_dims) if loop_dims else 'D1/D4/D6/D7/D8'}（核心循环与玩法结构）"
        hints.append(
            {
                "trigger": loop_trigger,
                "bridge": loop_bridge,
                "detail": "涉及上手钩子、预警可读性、决策深度、内容多样性或构筑流派，建议交由 game-design-loop 按设计理念给出玩法方向与详细改造步骤。",
            }
        )

    # 4. D5/D9/D10 Challenge Curve, Pacing & Retention Balance bridge
    balance_dims = sorted(dims & {"D5", "D9", "D10"})
    if balance_dims or "game-design-balance" in text_blob:
        bal_trigger = f"{'/'.join(balance_dims) if balance_dims else 'D5/D9/D10'}（挑战曲线、节奏与长期动机）"
        hints.append(
            {
                "trigger": bal_trigger,
                "bridge": "game-design-balance（难度曲线、节奏与长期动机平衡）",
                "detail": "涉及挑战紧张度、局时长张弛节奏或长期动机，建议交由 game-design-balance 按目标胜率带与留存曲线输出小步调参与验证步骤。",
            }
        )

    # 5. P0 structural design contradiction / false choice bridge
    if (
        "P0" in finding_types
        or any(tok in text_blob for tok in ("假选择", "结构性", "设计矛盾", "p0", "game-design-review"))
    ):
        hints.append(
            {
                "trigger": "P0 结构性设计矛盾 / 假选择",
                "bridge": "game-design-review（设计评审：证据三态 confirmed / assumed / unknown + 最小验证实验）",
                "detail": "涉及结构性玩法/选择设计问题，开工前须先交由 game-design-review 做设计评审，标明每项假设的证据三态（confirmed / assumed / unknown）并设计最小验证实验。",
            }
        )

    return hints


def render_task_card(
    item: Mapping[str, Any],
    *,
    whatif_entry: Optional[Mapping[str, Any]] = None,
    findings_index: Optional[Mapping[str, Mapping[str, Any]]] = None,
    project_dir: str = "<project-dir>",
) -> str:
    """Render a single sanitized Markdown task card for an improvement item."""
    f_idx = findings_index or {}
    iid = str(item.get("id") or "I000")
    title = str(item.get("title") or item.get("change") or iid).strip()
    if len(title) > 64:
        title = title[:61] + "..."

    linked_fids = [str(x) for x in (item.get("findings") or [])]
    why = str(item.get("why") or "待补充扣分定位").strip()
    change = str(item.get("change") or "待补充最小可行改动").strip()
    location = str(item.get("location") or "未指定位置").strip()
    effort = str(item.get("effort") or "?").strip()
    gate_blocking = bool(
        (whatif_entry or {}).get("gate_blocking", item.get("gate_blocking", False))
    )

    # What-If expected gain
    wf_gain_lines: List[str] = []
    wf_src: Optional[Mapping[str, Any]] = whatif_entry
    if (
        wf_src is None
        and isinstance(item.get("weighted_delta_display"), (int, float))
        and not isinstance(item.get("weighted_delta_display"), bool)
    ):
        wf_src = item
    if wf_src:
        w_delta = wf_src.get("weighted_delta_display")
        ps = wf_src.get("priority_score")
        b_w = wf_src.get("before_weighted")
        a_w = wf_src.get("after_weighted")
        wf_gain_lines.append(
            f"- What-If 实算加权变化（相对主评）：{b_w} -> {a_w}（{w_delta:+.4f}）"
            if isinstance(w_delta, (int, float))
            else f"- What-If 实算加权变化：{w_delta}"
        )
        if ps is not None:
            wf_gain_lines.append(f"- 优先分：{round_half_up(float(ps), 4):.4f}（工作量：{effort}）")
        for cw in wf_src.get("cap_warnings") or []:
            wf_gain_lines.append(f"- {cw}")
    else:
        eg = item.get("expected_gain") if isinstance(item.get("expected_gain"), Mapping) else {}
        if eg:
            wf_gain_lines.append(f"- 预计提分（手写备注）：{eg.get('dimensions') or eg.get('average') or '待重算'}")
            wf_gain_lines.append(f"- 置信度：{eg.get('confidence') or '中'}；工作量：{effort}")

    # Not-doing scope
    not_doing = item.get("not_doing")
    if isinstance(not_doing, Sequence) and not isinstance(not_doing, str):
        not_doing_text = "；".join(str(x) for x in not_doing)
    elif isinstance(not_doing, str) and not_doing.strip():
        not_doing_text = not_doing.strip()
    else:
        not_doing_text = "不改无关玩法数值与外围系统，不借机大规模重构，仅做最小可行修复。"

    # Protected highlights (L findings)
    protect_raw = item.get("protect") or []
    if isinstance(protect_raw, str):
        protect_list = [protect_raw]
    else:
        protect_list = [str(x) for x in protect_raw]
    protect_lines: List[str] = []
    for pid in protect_list:
        f_obj = f_idx.get(pid)
        if f_obj:
            p_note = f_obj.get("protect")
            p_desc = str(p_note) if isinstance(p_note, str) else str(f_obj.get("title") or pid)
            protect_lines.append(f"- `{pid}`：{f_obj.get('title') or ''}（保护要求：{p_desc}）")
        else:
            protect_lines.append(f"- {pid}")
    if not protect_lines:
        protect_lines.append("- 保持现有已验证的亮点体验与核心操作手感不回退。")

    # Alternatives & side effects
    alts = item.get("alternatives") or []
    side_effects = str(item.get("side_effects") or "").strip()
    code_hint = str(item.get("code_hint") or "").strip()

    # Acceptance criteria (Given / When / Then / Retest)
    acc = item.get("acceptance") if isinstance(item.get("acceptance"), Mapping) else {}
    given_txt = str(acc.get("given") or "使用全新存档进入对应场景").strip()
    when_txt = str(acc.get("when") or "按复现步骤执行对应玩家操作").strip()
    then_txt = str(acc.get("then") or "目标体验缺陷消除且关键子指标达到目标档位").strip()
    retest_txt = str(acc.get("retest") or "L0 冒烟复测（关键画像各 3 局）；视觉改动附前后截图对比").strip()

    # Cross-repo bridge hints
    bridges = detect_bridge_hints(item, f_idx)

    lines: List[str] = [
        f"# {iid} {title}",
        "",
        f"- **项目目录**：`{project_dir}`",
        f"- **问题位置**：{location}",
        f"- **来源发现**：{', '.join(linked_fids) if linked_fids else '无关联发现 ID'}",
        f"- **是否卡门槛**：{'是（优先处理）' if gate_blocking else '否'}",
        f"- **估算工作量**：`{effort}`",
        "",
        "## 为什么现在做",
        "",
        why,
    ]
    if wf_gain_lines:
        lines.append("")
        lines.extend(wf_gain_lines)

    lines.extend(
        [
            "",
            "## 目标（最小可行改动范围）",
            "",
            change,
        ]
    )

    if alts:
        lines.append("")
        lines.append("**备选方案**：")
        for a in alts:
            lines.append(f"- {a}")

    lines.extend(
        [
            "",
            "## 不做范围",
            "",
            not_doing_text,
            "",
            "## 要保护的 L 亮点",
            "",
            *protect_lines,
        ]
    )

    if side_effects or code_hint:
        lines.append("")
        lines.append("## 副作用与排查线索")
        lines.append("")
        if side_effects:
            lines.append(f"- **潜在副作用**：{side_effects}")
        if code_hint:
            lines.append(f"- **线索（推测，未核实）**：{code_hint}")

    if bridges:
        lines.append("")
        lines.append("## 跨仓技能桥接建议")
        lines.append("")
        for b in bridges:
            lines.append(f"- **命中维度/类型**：{b['trigger']}")
            lines.append(f"  - **推荐桥接**：`{b['bridge']}`")
            lines.append(f"  - **说明**：{b['detail']}")

    lines.extend(
        [
            "",
            "## 验收标准（Given / When / Then）",
            "",
            f"- **Given**：{given_txt}",
            f"- **When**：{when_txt}",
            f"- **Then**：{then_txt}",
            f"- **复验档位**：{retest_txt}",
            "",
            "## 交回与复验要求",
            "",
            "- 交回时请附：改动文件清单、本地自测命令与退出码、视觉改动前后对比截图、未做事项。",
            "- 开发自测与单测通过仅作复验输入，须由独立评测按上述复验档位复测通过后方可关闭对应发现。",
            "",
        ]
    )

    return "\n".join(lines)


def generate_task_cards(
    improvements: Any,
    out_dir: PathLike,
    *,
    whatif: Optional[Any] = None,
    findings: Optional[Any] = None,
    project_dir: str = "<project-dir>",
    force: bool = False,
) -> Dict[str, Any]:
    """Write sanitized `tasks/Ixx.md` cards for all improvements without overwriting unless `force=True`."""
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    items = _extract_items(improvements)
    f_idx = _index_findings(findings)
    w_idx = _index_whatif(whatif)

    written: List[str] = []
    skipped: List[str] = []
    bridge_summary: Dict[str, List[str]] = {}

    for idx, item in enumerate(items, start=1):
        iid = str(item.get("id") or f"I{idx:03d}")
        safe_id = "".join(ch for ch in iid if ch.isalnum() or ch in ("-", "_")) or f"I{idx:03d}"
        card_path = target_dir / f"{safe_id}.md"

        bridges = detect_bridge_hints(item, f_idx)
        if bridges:
            bridge_summary[iid] = [b["bridge"] for b in bridges]

        if card_path.exists() and not force:
            skipped.append(str(card_path))
            continue

        content = render_task_card(
            item,
            whatif_entry=w_idx.get(iid),
            findings_index=f_idx,
            project_dir=project_dir,
        )
        with card_path.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
        written.append(str(card_path))

    return {
        "out_dir": str(target_dir),
        "total_items": len(items),
        "written": written,
        "skipped": skipped,
        "bridge_summary": bridge_summary,
    }
