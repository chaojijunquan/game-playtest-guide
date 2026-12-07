# What-If 与五仓桥接

试算相对主评，不改原始局文件。

## 改进方案（advise）

`advise` 读本轮的分数、发现台账、可选视频分卡和平台配置，起草一份可直接给 `whatif` / `tasks` / `report` 用的 `improvements.json`，并写出 `advice.md`。规则：

- 顶部自动产出 `playability_vs_fun` 双轴定性诊断：`playability_score`（D1/D2/D4/D12）对比 `fun_depth_score`（D3/D5/D6/D7/D8/D9/D10），区分 `fix_playability_blockers_first`（先修可玩度硬伤）、`playability_ok_deepen_fun_via_design_guide`（可玩度已过，转设计指南深化好玩度）与 `healthy_polish_and_human_calibration`（双轴健康，以打磨与真人校准为主）。
- 任一适用维低于平台线或质量线（默认 4.0），就出一条带「为什么、怎么改、验收、工作量、交给谁」的改进项，做法按品类（action / card-rpg / management / puzzle）给。
- D11A 逐个子锚点对照平台线（如 Poki 的 A6 ≥ 4.0），总分过了也不会漏掉子项。
- 活跃 P0 与阻断 B 变成必须先修；低于平台线的项也标为卡门槛。
- 主观维被 Bot 4.0 压住时，只出一条真人校准项，并写明提分是 +0。
- 未测维只出补测项，不模拟分数。
- L 发现和 ≥4.5 的维进保持项。
- 自动附带 `design_prescription_handoff`（推荐 `game-design-*` 技能列表与可执行 `prescribe` 命令），在 `advice.md` 底部渲染「下一步：用游戏设计指南开具玩法改进处方」交接块。

这是草稿。评测者要逐条补上本轮证据，并改写成本游戏的具体做法，再派活。

## 封顶告警

若某维原始分上升、有效分不动，输出 `cap_warnings`，实际加权提分是 +0。常见原因是 Bot 4.0、证据等级、缺子指标。不要把这种项排进最短路径冒充提分。

美术维度 `D11A` 由六子锚点 `A1–A6` 按 20/20/20/15/10/15 权重合成：编写美术改进项时，必须在 `expected_gain.dimensions` 或 `whatif.set` 中直接填写子锚点 `A1–A6`（如 `"A3": 0.5, "A4": 0.5, "A5": 0.5`），不要只填母维度 `D11A`，否则重算不会覆盖子锚点并触发 `D11A` `+0` 提示告警。

## 优先分

优先分 = 加权提分 × 信心系数 / 工作量系数。信心：高 1.0、中 0.6、低 0.3。工作量：S 为 1，M 为 3，L 为 8。工作量未知的排到后面。先处理卡住门槛的项。

## 到门槛

`path_to_gate` 搜索能让目标平台变成 pass 的最短组合：先比工作量，再比加权分。已经通过时组合为空。到不了就保留最长尝试过的组合，并写明仍有的阻断。

## 五仓桥接表与 `game-design-*` 交接规范

同一问题只进一个施工仓，本仓只留证据编号与量化诊断：

| 命中维度 / 发现类型 | 转交技能 | 职责边界 |
| --- | --- | --- |
| D3，或预兆、顿帧、震屏、闪白、击退 | `game-hit-feel-brief` / `game-hit-feel-eval` → `game-hit-feel-add` | 逐帧取证与四档打击感施工 |
| D11A·A5，或字号、对比度、HUD、安全区 | `game-ui-eval` → `game-ui-add` | 多端 UI 取证、布局与皮肤修复 |
| D1（上手与前 30 秒钩子） | `game-design-brief -> game-design-loop` | 补齐核心支柱与前 30 秒上手钩子设计 |
| D4 / D6 / D7 / D8（预警、决策、多样性、构筑） | `game-design-loop` | 按设计理念重构核心循环、有效决策、内容搭配与构筑流派 |
| D5 / D9 / D10（挑战曲线、节奏、长期动机） | `game-design-balance` | 按目标胜率带、张弛节奏与局外动机输出小步调参步骤 |
| 活跃 P0（结构性矛盾 / 假选择） | `game-design-review` | 设计评审：标明证据三态（confirmed / assumed / unknown）与最小验证实验，评审前不改规则数值 |
| D12 / 阻断 B（崩溃、报错、性能、工程系统） | `diagnosing-bugs` / `game-dev-guide` | 根因排查、回归测试与底层系统修复 |

当 `advise` 检出玩法短板或活跃 P0 时，直接把本轮产物交给 `game-design-guide` 开具设计理念方向与详细改造步骤：

```bash
python scripts/design_eval_cli.py prescribe --playtest-scores merged.json --playtest-metrics metrics.json --playtest-findings findings.json --genre <品类> --out-dir design_prescription/
```
