"""10-section Markdown playtest evaluation report generator.

Aligned with sanitized `05-报告模板.md` and honest-boundary guidelines.
Pure Python 3.9+ standard library (zero third-party dependencies).
"""

from __future__ import annotations

from typing import Any, Dict, List, Mapping, Optional, Sequence

from .balance_audit import B_DIM_ORDER, audit_balance
from .schema import (
    ALL_DIMS,
    BOT_ONLY_CEILING,
    CANONICAL_DIM_ORDER,
    D11A_SUB_WEIGHTS,
    D11A_SUBANCHORS,
    STEAM_EXTERNAL_ACTION_NOTICE,
    WEIGHTS_SCHEME_A,
    round_half_up,
)
from .tasks import detect_bridge_hints

_STATUS_ZH: Dict[str, str] = {
    "pass": "通过 (pass)",
    "fail": "不通过 (fail)",
    "untested": "未测，不放行 (untested)",
    "warning": "警告 (warning)",
    "not_applicable": "不适用 (not_applicable)",
}

_FINDING_TYPE_ORDER: Dict[str, int] = {
    "P0": 0,
    "B": 1,
    "P1": 2,
    "P2": 3,
    "L": 5,
}


def _fmt_num(val: Any, digits: int = 2, suffix: str = "") -> str:
    if val is None or isinstance(val, bool):
        return "未测"
    if isinstance(val, (int, float)):
        r = round_half_up(float(val), digits)
        return f"{r:.{digits}f}{suffix}" if r is not None else "未测"
    return str(val)


def _fmt_pct(val: Any, digits: int = 1) -> str:
    if val is None or isinstance(val, bool):
        return "未测"
    if isinstance(val, (int, float)):
        r = round_half_up(float(val) * 100.0, digits)
        return f"{r:.{digits}f}%" if r is not None else "未测"
    return str(val)


def _extract_findings(findings: Any) -> List[Mapping[str, Any]]:
    if findings is None:
        return []
    if isinstance(findings, Mapping) and isinstance(findings.get("items"), list):
        return [x for x in findings["items"] if isinstance(x, Mapping)]
    if isinstance(findings, Sequence) and not isinstance(findings, (str, bytes)):
        return [x for x in findings if isinstance(x, Mapping)]
    return []


def _extract_improvements(improvements: Any, whatif: Optional[Mapping[str, Any]]) -> List[Mapping[str, Any]]:
    if isinstance(whatif, Mapping) and isinstance(whatif.get("items"), list) and whatif["items"]:
        return [x for x in whatif["items"] if isinstance(x, Mapping)]
    if isinstance(improvements, Mapping) and isinstance(improvements.get("items"), list):
        return [x for x in improvements["items"] if isinstance(x, Mapping)]
    if isinstance(improvements, Sequence) and not isinstance(improvements, (str, bytes)):
        return [
            x
            for x in improvements
            if isinstance(x, Mapping) and not ("path_to_gate" in x and "id" not in x)
        ]
    return []


def _dim_score(doc: Optional[Mapping[str, Any]], dim: str) -> Optional[float]:
    if not isinstance(doc, Mapping):
        return None
    dmap = doc.get("dimensions") or doc.get("dims") or {}
    if not isinstance(dmap, Mapping):
        return None
    entry = dmap.get(dim)
    if isinstance(entry, Mapping):
        for k in ("effective_score", "final_score", "score"):
            v = entry.get(k)
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                return float(v)
    elif isinstance(entry, (int, float)) and not isinstance(entry, bool):
        return float(entry)
    return None


def _dim_entry(doc: Optional[Mapping[str, Any]], dim: str) -> Mapping[str, Any]:
    if not isinstance(doc, Mapping):
        return {}
    dmap = doc.get("dimensions") or doc.get("dims") or {}
    if isinstance(dmap, Mapping) and isinstance(dmap.get(dim), Mapping):
        return dmap[dim]
    return {}


def generate_report(
    metrics: Optional[Mapping[str, Any]] = None,
    primary: Optional[Mapping[str, Any]] = None,
    merged: Optional[Mapping[str, Any]] = None,
    gate: Optional[Mapping[str, Any]] = None,
    *,
    art_gate: Optional[Mapping[str, Any]] = None,
    brief: Optional[Mapping[str, Any]] = None,
    findings: Optional[Any] = None,
    improvements: Optional[Any] = None,
    whatif: Optional[Mapping[str, Any]] = None,
    previous_merged: Optional[Mapping[str, Any]] = None,
    previous_improvements: Optional[Any] = None,
    calibration: Optional[Mapping[str, Any]] = None,
    notes: Optional[Mapping[str, Any]] = None,
    tier: Optional[str] = None,
    video_eval: Optional[Mapping[str, Any]] = None,
) -> str:
    """Generate the complete 10-section Markdown playtest evaluation report."""
    brief_d = brief if isinstance(brief, Mapping) else {}
    gate_d = gate if isinstance(gate, Mapping) else {}
    merged_d = merged if isinstance(merged, Mapping) else (primary if isinstance(primary, Mapping) else {})
    primary_d = primary if isinstance(primary, Mapping) else {}
    metrics_d = metrics if isinstance(metrics, Mapping) else {}

    game_name = str(brief_d.get("game") or (art_gate or {}).get("game") or "未命名游戏")
    round_id = str(brief_d.get("round") or "r1")
    eff_tier = str(tier or brief_d.get("tier") or "L1").upper()
    scoring_ver = str(
        gate_d.get("scoring_version")
        or merged_d.get("scoring_version")
        or primary_d.get("scoring_version")
        or "v2.1-art-first"
    )
    platform_profile = str(gate_d.get("platform_profile") or "internal")
    stage = gate_d.get("stage")

    # Weighted & group scores
    w_score = gate_d.get("weighted_score")
    if w_score is None and isinstance(merged_d.get("weighted"), Mapping):
        w_score = merged_d["weighted"].get("total")
    p_w_score = (
        primary_d.get("weighted", {}).get("total")
        if isinstance(primary_d.get("weighted"), Mapping)
        else None
    )
    g_scores = gate_d.get("group_scores") or merged_d.get("group_scores") or {}
    legacy_avg = gate_d.get("legacy_equal_avg")
    if legacy_avg is None:
        legacy_avg = merged_d.get("legacy_equal_avg")

    gate_status = str(gate_d.get("status") or "untested")
    gate_blockers = list(gate_d.get("blocking_reasons") or [])

    findings_list = _extract_findings(findings)
    findings_idx = {str(f.get("id")): f for f in findings_list if f.get("id")}
    imp_list = _extract_improvements(improvements, whatif)

    # Count findings by type
    f_counts = {"P0": 0, "P1": 0, "P2": 0, "B": 0, "L": 0, "suspected": 0}
    for f in findings_list:
        ft = str(f.get("type") or "").upper()
        st = str(f.get("status") or "").lower()
        if st == "suspected":
            f_counts["suspected"] += 1
        if ft in f_counts:
            f_counts[ft] += 1

    path_to_gate = (
        whatif.get("path_to_gate")
        if isinstance(whatif, Mapping) and isinstance(whatif.get("path_to_gate"), Mapping)
        else (
            improvements.get("path_to_gate")
            if isinstance(improvements, Mapping) and isinstance(improvements.get("path_to_gate"), Mapping)
            else None
        )
    )

    lines: List[str] = [
        f"# {game_name} {round_id} 试玩评测报告（{eff_tier} / {platform_profile}）",
        "",
        f"- `scoring_version`: `{scoring_ver}` | 平台档：`{platform_profile}`"
        + (f"（阶段 `{stage}`）" if stage else "")
        + f" | 评测档位：`{eff_tier}`"
        + ("（**冒烟，不计门槛**）" if eff_tier == "L0" else ""),
        "",
        "## 1. 结论摘要",
        "",
        f"- **总体判定**：{brief_d.get('verdict') or '待填（须由评审补充最强正/负证据）'}",
        f"- **方案 A 加权总分**：**{_fmt_num(w_score)} / 5.00**"
        + (f"（主评 {_fmt_num(p_w_score)}）" if p_w_score is not None else "")
        + f"；三组小计：美术(38%) {_fmt_num(g_scores.get('art'))} / 玩法(30%) {_fmt_num(g_scores.get('gameplay'))} / 体验技术(32%) {_fmt_num(g_scores.get('uxtech'))}"
        + f"；旧 12 维简单平均对照：{_fmt_num(legacy_avg)}",
        f"- **门槛结论**：**{_STATUS_ZH.get(gate_status, gate_status)}**"
        + (f"（卡点：{'；'.join(gate_blockers[:4])}{'…' if len(gate_blockers) > 4 else ''}）" if gate_blockers else "（全部必查项已通过）"),
        f"- **主打体验兑现**：{brief_d.get('core_experience_result') or '待填'}",
        f"- **发现台账统计**：P0={f_counts['P0']}，B={f_counts['B']}，P1={f_counts['P1']}，P2={f_counts['P2']}，待确认={f_counts['suspected']}，亮点 L={f_counts['L']}",
    ]

    # Top 3 improvements
    lines.append("- **Top 3 改进项**：")
    if imp_list:
        for idx, imp in enumerate(imp_list[:3], start=1):
            iid = imp.get("id") or f"I{idx:03d}"
            chg = str(imp.get("change") or imp.get("why") or "待补充").strip()
            wd = imp.get("weighted_delta_display")
            wd_txt = f"{wd:+.4f}" if isinstance(wd, (int, float)) else "待重算"
            eff = imp.get("effort") or "?"
            blk = "，卡门槛" if imp.get("gate_blocking") else ""
            lines.append(f"  {idx}. `{iid}` {chg} —— 预计加权提分 {wd_txt}，工作量 `{eff}`{blk}")
    else:
        lines.append("  - 暂无改进项记录（未提供 improvements.json）")

    # Path to gate
    if path_to_gate:
        combo_str = " + ".join(path_to_gate.get("combo") or []) or "无需改动"
        lines.append(
            f"- **到门槛路径**：`{combo_str}` -> 预计加权分 {_fmt_num(path_to_gate.get('expected_weighted'))}"
            f"（{'可达标' if path_to_gate.get('reached') else '仍未达标'}）；建议复测：{path_to_gate.get('retest') or 'L1'}"
        )
    else:
        lines.append("- **到门槛路径**：待通过 `whatif` 试算生成")

    lines.append(f"- **建议动作**：{brief_d.get('recommendation') or '待填（继续 / 改一轮 / 冻结）'}")

    # --- Section 2: Art-First Concept Gate & Implementation Fade ---
    lines.extend(["", "## 2. 美术先行闸门与实机掉色复核", ""])
    if isinstance(art_gate, Mapping):
        app = art_gate.get("approval") if isinstance(art_gate.get("approval"), Mapping) else {}
        lines.append(
            f"- 概念闸门结论：**{_STATUS_ZH.get(str(art_gate.get('concept_status') or art_gate.get('status')), '未知')}**"
            f"｜概念归一基线分（20:20:20:15）：**{_fmt_num(art_gate.get('concept_baseline'))}**"
            f"｜书面批准：{'已批准（' + str(app.get('approved_by') or '') + ' @ ' + str(app.get('approved_at') or '') + '）' if app.get('ok') else '缺失书面批准'}"
        )
        live_cmp = art_gate.get("live_comparison")
        if isinstance(live_cmp, Mapping):
            lines.extend(
                [
                    "",
                    "| 检查项 | 概念分 | 实机分 | 掉分 (概念-实机) | 状态 |",
                    "|---|---:|---:|---:|---|",
                ]
            )
            for key in ("A1", "A2", "A3", "A6"):
                ic = (live_cmp.get("items") or {}).get(key, {})
                lines.append(
                    f"| {key} | {_fmt_num(ic.get('concept_score'))} | {_fmt_num(ic.get('live_score'))} | "
                    f"{_fmt_num(ic.get('drop'))} | {ic.get('status') or 'untested'} |"
                )
            lines.append(
                f"| D11A 对比基线 | {_fmt_num(live_cmp.get('concept_baseline'))} | "
                f"{_fmt_num(live_cmp.get('live_d11a'))} | {_fmt_num(live_cmp.get('d11a_drop'))} | "
                f"{'warning (实现掉色)' if live_cmp.get('d11a_fade') else 'pass'} |"
            )
            drafts = art_gate.get("implementation_fade_p1_drafts") or []
            if drafts:
                lines.append("")
                lines.append("**自动生成的「实现掉色」P1 草稿**：")
                for dr in drafts:
                    lines.append(f"- `{dr.get('id')}` [{dr.get('type')}/{dr.get('category')}]：{dr.get('reason')}")
    else:
        lines.append("本轮未附 `--art-gate` 数据（美术概念闸门与实机掉色复核未测）。")

    # --- Section 3: Sampling & Methodology Summary ---
    lines.extend(["", "## 3. 采样与方法论摘要", ""])
    msum = metrics_d.get("summary") if isinstance(metrics_d.get("summary"), Mapping) else {}
    personas = metrics_d.get("personas") if isinstance(metrics_d.get("personas"), Mapping) else {}
    if msum:
        lines.extend(
            [
                f"- 评测档位：`{eff_tier}`｜总对局：{msum.get('total_runs', 0)}｜计分对局：{msum.get('scored_runs', 0)}｜低于 55 FPS 排除：{msum.get('excluded_runs', 0)}",
                f"- 声音轨验证：{'已核验声轨' if msum.get('audio_verified') else '无有效声轨（声音子项按未测处理）'}｜只读与不变量核验：{'通过' if msum.get('invariant_ok', True) else '存在违规'}",
                f"- 关键分位数：首个成果 P50={_fmt_num(msum.get('first_success_p50_s'), 1, 's')}｜新手存活 P50={_fmt_num(msum.get('novice_survival_p50_s'), 1, 's')}｜输入延迟 P95={_fmt_num(msum.get('input_to_feedback_p95_frames'), 2, ' 帧')}｜帧时间 P95 最大={_fmt_num(msum.get('frame_time_p95_max_ms'), 1, 'ms')}｜败局时长 P25={_fmt_num(msum.get('loss_duration_p25_s'), 1, 's')}",
                f"- 平衡与稳定：最大死因 `{msum.get('max_death_cause') or '无'}`（{_fmt_pct(msum.get('max_death_cause_share'))}）｜不公平死亡占比 {_fmt_pct(msum.get('unfair_death_ratio'))}｜构筑归一化熵 {_fmt_num(msum.get('build_normalized_entropy'))}｜正常负载报错数 **{msum.get('errors_under_normal_load', 0)}**",
            ]
        )
        if personas:
            lines.extend(
                [
                    "",
                    "| 画像 | 总局数 | 计分局数 | 胜率 | Wilson 95% 区间 | 首个成果 P50 | 败局 P25 | 报错 |",
                    "|---|---:|---:|---:|---|---:|---:|---:|",
                ]
            )
            for pname, pdata in sorted(personas.items()):
                ci = pdata.get("win_rate_ci")
                ci_str = f"[{_fmt_pct(ci[0])}, {_fmt_pct(ci[1])}]" if isinstance(ci, Sequence) and len(ci) == 2 else "未测"
                fs_p50 = (pdata.get("first_success_s") or {}).get("p50")
                ld_p25 = (pdata.get("loss_duration_s") or {}).get("p25")
                lines.append(
                    f"| {pname} | {pdata.get('total_runs', 0)} | {pdata.get('scored_runs', 0)} | "
                    f"{_fmt_pct(pdata.get('win_rate'))} | {ci_str} | {_fmt_num(fs_p50, 1, 's')} | "
                    f"{_fmt_num(ld_p25, 1, 's')} | {pdata.get('errors', 0)} |"
                )
    else:
        lines.append("本轮未提供 `metrics.json` 采样统计。")

    # --- Section 4: 13-Dim Scheme A & D11A A1-A6 Subanchors ---
    lines.extend(
        [
            "",
            "## 4. 13 维方案 A 评分总表与 D11A 六子锚点表",
            "",
            "| 维度 | 权重 | 主评 | 独立复评 | 最终分 | 证据等级 | 封顶原因与扣分说明 |",
            "|---|---:|---:|---:|---:|---|---|",
        ]
    )
    for dim in CANONICAL_DIM_ORDER:
        w = WEIGHTS_SCHEME_A.get(dim, 0)
        p_s = _dim_score(primary_d, dim)
        m_e = _dim_entry(merged_d, dim)
        r_s = m_e.get("review_score")
        f_s = _dim_score(merged_d, dim)
        ev_l = m_e.get("evidence_level") or _dim_entry(primary_d, dim).get("evidence_level") or "E0"
        caps = list(m_e.get("cap_reasons") or _dim_entry(primary_d, dim).get("cap_reasons") or [])
        note = str(m_e.get("deduction_note") or _dim_entry(primary_d, dim).get("deduction_note") or "").strip()
        if m_e.get("not_applicable"):
            remark = "不适用 (not_applicable)"
        else:
            parts = caps + ([note] if note and note not in caps else [])
            remark = "；".join(parts) if parts else "—"
        lines.append(
            f"| {dim} | {w}% | {_fmt_num(p_s)} | {_fmt_num(r_s)} | {_fmt_num(f_s)} | {ev_l} | {remark} |"
        )

    # D11A A1-A6 subanchor table
    d11a_m = _dim_entry(merged_d, "D11A")
    d11a_p = _dim_entry(primary_d, "D11A")
    m_subs = d11a_m.get("subanchors") if isinstance(d11a_m.get("subanchors"), Mapping) else {}
    p_subs = d11a_p.get("subanchors") if isinstance(d11a_p.get("subanchors"), Mapping) else {}
    if m_subs or p_subs:
        lines.extend(
            [
                "",
                "| D11A 子锚点 | 子权重 | 主评 | 复评 | 最终分 | 封顶与说明 |",
                "|---|---:|---:|---:|---:|---|",
            ]
        )
        for sub in D11A_SUBANCHORS:
            pe = p_subs.get(sub) if isinstance(p_subs.get(sub), Mapping) else {}
            me = m_subs.get(sub) if isinstance(m_subs.get(sub), Mapping) else {}
            ps = pe.get("effective_score", pe.get("score"))
            rs = me.get("review_score")
            fs = me.get("effective_score", ps)
            scaps = list(pe.get("cap_reasons") or []) + (["复评无引证"] if me.get("citation_missing") else [])
            snote = str(pe.get("deduction_note") or "")
            srem = "；".join(scaps + ([snote] if snote else [])) or "—"
            lines.append(
                f"| {sub} | {D11A_SUB_WEIGHTS[sub]}% | {_fmt_num(ps)} | {_fmt_num(rs)} | {_fmt_num(fs)} | {srem} |"
            )

    # --- Section 5: Independent Review Merge & Dispute Check ---
    lines.extend(["", "## 5. 独立复评合并与争议检查", ""])
    if "disputed" in merged_d or "mean_delta" in merged_d:
        lines.append(
            f"- 合并原则：逐维取低 `min(primary, review)`（绝不取平均）｜均值差：{_fmt_num(merged_d.get('mean_delta'), 3)}（上限 0.30）｜最大单项差：{_fmt_num(merged_d.get('max_item_delta'))}（上限 1.00）"
        )
        lines.append(
            f"- 争议判定：**{'存在争议（阻断放行，须针对争议点补测）' if merged_d.get('disputed') else '无争议'}**"
        )
        if merged_d.get("verdict_text"):
            lines.append(f"- 复评者先文字判定：{merged_d['verdict_text']}")
        c_miss = merged_d.get("citation_missing_dims") or []
        if c_miss:
            lines.append(f"- 无引证按未测处理维度：`{', '.join(c_miss)}`")
        disputes = merged_d.get("disputes") or []
        if disputes:
            lines.extend(["", "| 争议维度 | 主评 | 复评 | 差值 | 说明 |", "|---|---:|---:|---:|---|"])
            for dp in disputes:
                lines.append(
                    f"| {dp.get('dimension')} | {_fmt_num(dp.get('primary'))} | {_fmt_num(dp.get('review'))} | "
                    f"{_fmt_num(dp.get('delta'))} | {dp.get('reason') or ''} |"
                )
    else:
        lines.append("本轮未附独立复评合并记录（L0 冒烟可免复评；L1/L2 交付前须补独立复评）。")

    # --- Section 6: 5-State Platform Gate Audit & Steam 4.51 Ceiling Notice ---
    lines.extend(["", "## 6. 平台门禁五态审计与 Steam 4.51 纯 Bot 天花板提示", ""])
    lines.append(
        f"> **纯 Bot 天花板提示**：主观四维（D3/D10/D11A/D11B）合计占方案 A 权重 49%，Bot 单维硬封顶 4.0，"
        f"**纯 Bot 理论加权上限为 `{BOT_ONLY_CEILING:.2f}`**；Steam 正式发售线 4.5 与 D11A>=4.2 须经同轮真人评分校准方可达到。"
    )
    if platform_profile.startswith("steam"):
        lines.append(f"> **对外动作声明**：{gate_d.get('external_action_notice') or STEAM_EXTERNAL_ACTION_NOTICE}")
    lines.append("")
    if gate_d:
        lines.append(f"- 门禁总状态：**{_STATUS_ZH.get(gate_status, gate_status)}**（五态优先级：`fail > untested > pass`）")
        if gate_blockers:
            lines.append("- **阻断原因（仅收录 `fail` 与 `untested`）**：")
            for br in gate_blockers:
                lines.append(f"  - {br}")
        checks = gate_d.get("checks") or []
        if checks:
            lines.extend(["", "| 检查 ID | 分类 | 检查项 | 状态 | 详情 |", "|---|---|---|---|---|"])
            for ck in checks:
                lines.append(
                    f"| `{ck.get('id')}` | {ck.get('section')} | {ck.get('label')} | "
                    f"`{ck.get('status')}` | {ck.get('detail')} |"
                )
    else:
        lines.append("本轮未提供 `gate.json` 门禁结果。")

    # --- Section 7: Findings Ledger ---
    lines.extend(["", "## 7. 发现台账", ""])
    if findings_list:
        def _f_sort(f: Mapping[str, Any]) -> tuple[int, str]:
            st = str(f.get("status") or "").lower()
            ft = str(f.get("type") or "").upper()
            rank = 4 if st == "suspected" else _FINDING_TYPE_ORDER.get(ft, 4)
            return (rank, str(f.get("id") or ""))

        lines.extend(
            [
                "| ID | 类型 | 状态 | 置信度 | 证据三态 | 路由桶 | 位置 | 事实与证据 | 影响维度 |",
                "|---|---|---|---|---|---|---|---|---|",
            ]
        )
        for f in sorted(findings_list, key=_f_sort):
            ev_obj = f.get("evidence") if isinstance(f.get("evidence"), Mapping) else {}
            ev_parts: List[str] = []
            if ev_obj.get("runs"):
                ev_parts.append("runs:" + ",".join(str(x) for x in ev_obj["runs"]))
            if ev_obj.get("media"):
                ev_parts.append("media:" + ",".join(str(x) for x in ev_obj["media"]))
            fact_txt = str(f.get("fact") or f.get("title") or "").replace("|", "/")
            if ev_parts:
                fact_txt += f"（{'；'.join(ev_parts)}）"
            dims_txt = ", ".join(str(x) for x in (f.get("dimensions") or [])) or "—"
            lines.append(
                f"| `{f.get('id')}` | {f.get('type')} | {f.get('status') or 'active'} | "
                f"{f.get('confidence') or '—'} | `{f.get('evidence_status') or 'unknown'}` | "
                f"`{f.get('route_bucket') or '—'}` | {f.get('location') or '—'} | {fact_txt} | {dims_txt} |"
            )
    else:
        lines.append("本轮未提供发现台账（`findings.json`）。")

    # --- Section 8: Improvements, What-If & 4-Repo Cross-Skill Bridges ---
    lines.extend(["", "## 8. 改进清单、What-If 提分与四仓跨仓桥接建议", ""])
    if imp_list:
        lines.extend(
            [
                "| 排序 | ID | 卡门槛 | 改动概述 | 预计加权提分 | 工作量 | 优先分 | 跨仓桥接建议 |",
                "|---:|---|---|---|---:|---|---:|---|",
            ]
        )
        for idx, imp in enumerate(imp_list, start=1):
            iid = str(imp.get("id") or f"I{idx:03d}")
            rank = imp.get("computed_rank") or imp.get("rank") or idx
            blk = "是" if imp.get("gate_blocking") else "否"
            chg = str(imp.get("change") or imp.get("why") or "—").replace("|", "/")
            wd = imp.get("weighted_delta_display")
            wd_txt = f"{wd:+.4f}" if isinstance(wd, (int, float)) else "待重算"
            eff = imp.get("effort") or "?"
            ps = imp.get("priority_score")
            ps_txt = f"{float(ps):.4f}" if isinstance(ps, (int, float)) else "未估算"
            bridges = detect_bridge_hints(imp, findings_idx)
            b_txt = "；".join(b["bridge"] for b in bridges) if bridges else "—"
            lines.append(
                f"| {rank} | `{iid}` | {blk} | {chg} | {wd_txt} | `{eff}` | {ps_txt} | {b_txt} |"
            )

        if isinstance(whatif, Mapping):
            cw_list = whatif.get("cap_warnings") or []
        elif isinstance(improvements, Mapping):
            cw_list = improvements.get("cap_warnings") or []
        else:
            cw_list = []
        if cw_list:
            lines.extend(["", "**What-If 封顶告警**："])
            for cw in cw_list:
                lines.append(f"- {cw}")
    else:
        lines.append("本轮未提供改进清单（`improvements.json`）。")

    # --- Section 9: Round Delta Comparison ---
    lines.extend(["", "## 9. 轮次 Delta 对比", ""])
    if isinstance(previous_merged, Mapping):
        prev_ver = str(previous_merged.get("scoring_version") or "")
        curr_ver = str(merged_d.get("scoring_version") or scoring_ver)
        if prev_ver and curr_ver and prev_ver != curr_ver:
            lines.append(
                f"> ⚠️ **口径变更告警**：上轮口径为 `{prev_ver}`，本轮口径为 `{curr_ver}`。"
                "**不同口径禁止直接相减，需按新尺复评后再作产品进步对比。**"
            )
        else:
            lines.extend(
                [
                    "| 维度 | 上轮 | 本轮 | 变化 | 告警 |",
                    "|---|---:|---:|---:|---|",
                ]
            )
            regressions: List[str] = []
            for dim in CANONICAL_DIM_ORDER:
                prev_s = _dim_score(previous_merged, dim)
                curr_s = _dim_score(merged_d, dim)
                if prev_s is None and curr_s is None:
                    continue
                if prev_s is not None and curr_s is not None:
                    delta = curr_s - prev_s
                    alert = "⚠️ 退步告警（下降 >= 0.5）" if delta <= -0.5 + 1e-9 else "—"
                    if delta <= -0.5 + 1e-9:
                        regressions.append(f"{dim}（{prev_s:.2f} -> {curr_s:.2f}，{delta:+.2f}）")
                    d_str = f"{round_half_up(delta, 2):+.2f}"
                else:
                    d_str = "不可比"
                    alert = "—"
                lines.append(
                    f"| {dim} | {_fmt_num(prev_s)} | {_fmt_num(curr_s)} | {d_str} | {alert} |"
                )
            if regressions:
                lines.extend(
                    [
                        "",
                        f"> ⚠️ **醒目退步告警**：以下维度较上轮下降 >= 0.5，请核查是否改 A 坏了 B：{'；'.join(regressions)}",
                    ]
                )
        prev_imps = _extract_improvements(previous_improvements, None)
        if prev_imps:
            lines.extend(["", "**上轮改进项预计 vs 实际复核**："])
            for pi in prev_imps:
                eg = pi.get("expected_gain") if isinstance(pi.get("expected_gain"), Mapping) else {}
                lines.append(
                    f"- `{pi.get('id')}`：{pi.get('change') or pi.get('why') or ''}（上轮预计：{eg.get('dimensions') or eg.get('average') or '无'}）"
                )
    else:
        lines.append("本轮未提供 `--previous-merged` 上轮合并结果，跳过轮次 Delta 对比。")

    # --- Section 10: Human Calibration & Honest Boundaries ---
    lines.extend(["", "## 10. 真人校准与诚实边界声明", ""])
    if isinstance(calibration, Mapping):
        l1 = calibration.get("layer1_four_questions")
        l2 = calibration.get("layer2_minipxi")
        l3 = calibration.get("layer3_d11a_and_subjective")
        if isinstance(l1, Mapping):
            lines.append(
                f"- 真人必答四问：已答 {l1.get('answered_count', 0)}/{l1.get('total_count', 4)}"
                + (f"（缺失：{', '.join(l1.get('missing') or [])}）" if l1.get("missing") else "（完整）")
            )
        if isinstance(l2, Mapping):
            lines.append(
                f"- miniPXI 11 构念：已测 {l2.get('measured_count', 0)}/{l2.get('total_count', 11)}，构念均值 {_fmt_num(l2.get('overall_mean'))}（量表 -3..+3）"
            )
        if isinstance(l3, Mapping):
            lines.append(
                f"- D11A 与主观维真人校准：{'已通过' if l3.get('calibration_valid') else '未达标'}（{l3.get('reason') or ''}）"
            )
        adjs = calibration.get("anchor_adjustment_suggestions") or []
        if adjs:
            lines.append("- **绝对偏差 >= 1.0 锚点调整建议**：")
            for a in adjs:
                lines.append(f"  - {a.get('recommendation')}")
        lines.append("")

    if isinstance(notes, Mapping) and notes:
        lines.append("- **本轮备注与口径记录**：")
        for nk, nv in notes.items():
            lines.append(f"  - `{nk}`：{nv}")
        lines.append("")

    resolved_video = (
        video_eval
        if isinstance(video_eval, Mapping)
        else (
            merged_d.get("video_eval")
            if isinstance(merged_d.get("video_eval"), Mapping)
            else (primary_d.get("video_eval") if isinstance(primary_d.get("video_eval"), Mapping) else None)
        )
    )
    if isinstance(resolved_video, Mapping):
        lines.extend(["", "## 附：视频动态评测（M1–M6）与打击感逐帧取证（E1–E8）", ""])
        dyn = resolved_video.get("dynamic_scorecard") if isinstance(resolved_video.get("dynamic_scorecard"), Mapping) else {}
        hf = resolved_video.get("hit_feel_scorecard") if isinstance(resolved_video.get("hit_feel_scorecard"), Mapping) else {}
        lines.append(
            f"- 评测品类：`{resolved_video.get('genre') or 'action'}` | "
            f"通用动态加权分：**{_fmt_num(dyn.get('weighted_score'))}** | "
            f"打击感模式：`{hf.get('mode') or 'not_applicable'}` | "
            f"打击感综合分：**{_fmt_num(hf.get('composite')) if hf.get('applicable') else '不适用'}**"
        )
        lines.append("")
        m_map = dyn.get("metrics") if isinstance(dyn.get("metrics"), Mapping) else {}
        if m_map:
            lines.extend(["### 轨道 A：全品类通用动态分卡（M1–M6）", "", "| 维度 | 权重 | 得分 | 状态 | 说明 |", "|---|---:|---:|---|---|"])
            for mk in ("M1", "M2", "M3", "M4", "M5", "M6"):
                me = m_map.get(mk)
                if isinstance(me, Mapping):
                    lines.append(
                        f"| {mk} {me.get('name', '')} | {me.get('weight', 0)}% | {_fmt_num(me.get('score'))} | {me.get('status', '-')} | {me.get('note', '')} |"
                    )
            lines.append("")

        e_map = hf.get("items") if isinstance(hf.get("items"), Mapping) else {}
        if hf.get("applicable") and e_map:
            lines.extend(["### 轨道 B：动作/战斗打击感专项分卡（E1–E8）", "", "| 项 | 计入公式 | 得分 | 状态 | 说明 |", "|---|---|---:|---|---|"])
            for ek in ("E1", "E2", "E3", "E4", "E5", "E6", "E7", "E8"):
                ee = e_map.get(ek)
                if isinstance(ee, Mapping):
                    in_f = "是" if ee.get("in_composite") else "独立单列"
                    lines.append(
                        f"| {ek} {ee.get('name', '')} | {in_f} | {_fmt_num(ee.get('score'))} | {ee.get('status', '-')} | {ee.get('note', '')} |"
                    )
            lines.append("")
        elif hf:
            lines.append(f"- 轨道 B 打击感专项：`{hf.get('status') or 'not_applicable'}`（非战斗品类零误伤）。")
            lines.append("")

        v_drafts = resolved_video.get("findings_drafts") or []
        if v_drafts:
            lines.extend(["### 视频自动红线与发现草稿", ""])
            for vd in v_drafts:
                if isinstance(vd, Mapping):
                    lines.append(
                        f"- **[{vd.get('severity')}] `{vd.get('code')}`**（{vd.get('dimension')}）：{vd.get('title')}（证据：`{vd.get('evidence_ref')}`）"
                    )
            lines.append("")

        v_bridges = resolved_video.get("bridge_hints") or []
        if v_bridges:
            lines.extend(["### 整改桥接建议", ""])
            for bh in v_bridges:
                lines.append(f"- {bh}")
            lines.append("")

    resolved_bal: Optional[Mapping[str, Any]] = None
    if isinstance(merged_d.get("balance_audit"), Mapping):
        resolved_bal = merged_d["balance_audit"]
    elif isinstance(primary_d.get("balance_audit"), Mapping):
        resolved_bal = primary_d["balance_audit"]
    elif isinstance(msum.get("balance_telemetry"), Mapping) and msum["balance_telemetry"].get("available"):
        resolved_bal = audit_balance(
            metrics_d,
            genre=str(merged_d.get("genre") or primary_d.get("genre") or brief_d.get("genre") or "action"),
        )
    if isinstance(resolved_bal, Mapping) and resolved_bal.get("applicable") and resolved_bal.get("status") == "evaluated":
        lines.extend(["", "## 附：数值与难度曲线实测取证（B1–B6）", ""])
        lines.append(
            f"- 品类：`{resolved_bal.get('genre')}` | 六维综合分：**{_fmt_num(resolved_bal.get('composite_score'))} / 5.00** | "
            f"检出病灶数：**{len(resolved_bal.get('pathologies') or [])}**"
        )
        lines.extend(["", "| 维度 | 名称 | 融合主维 | 得分 | 说明 |", "|---|---|---|---:|---|"])
        b_dims = resolved_bal.get("dimensions") if isinstance(resolved_bal.get("dimensions"), Mapping) else {}
        for bk in B_DIM_ORDER:
            be = b_dims.get(bk) if isinstance(b_dims.get(bk), Mapping) else {}
            lines.append(
                f"| {bk} | {be.get('name', '')} | {be.get('scheme_a_dim', '')} | {_fmt_num(be.get('score'))} | {be.get('note', '—')} |"
            )
        b_paths = resolved_bal.get("pathologies") or []
        if b_paths:
            lines.extend(["", "### 数值曲线病灶与整改桥接", ""])
            for bp in b_paths:
                if isinstance(bp, Mapping):
                    lines.append(
                        f"- **[{bp.get('severity')}] `{bp.get('code')}`**（{bp.get('dimension')} / {bp.get('b_dim')}）："
                        f"{bp.get('prescription')}（桥接：`{bp.get('bridge')}`）"
                    )
            lines.append("")

    lines.extend(
        [
            "### 诚实边界声明（AI 评测三大盲区与底线）",
            "",
            "1. **无不耐烦机制**：自动化代理不会产生厌倦与放弃情绪，不能把代理未退出解读为玩家留得住。",
            "2. **无手零操作失误**：自动化脚本不存在疲劳与误触，测不到真实操控挫败，也无法评估撤销与重开的真实价值。",
            "3. **先验知识污染**：读过代码、配置或设计文档的代理会系统性高估游戏的自解释能力，不能替代零先验真人盲玩。",
            "4. **三条硬底线**：**机器全绿 ≠ 好玩**；**未测 ≠ 通过**（缺证据一律标 `untested` 不放行）；**门禁放行不等于对外发布批准**（所有上架、付费与对外提交均须制作人 / 项目负责人逐项批准）。",
            "",
        ]
    )

    return "\n".join(lines)
