# v1.6 多维度数值与难度曲线实测取证（B1–B6）

在 `runs.jsonl` 附带 `combat_telemetry`（由三引擎只读探针 `record_enemy_kill` / `record_wave_summary` / `record_hitfeel_event` 产出）时，`metrics` 自动提取 `summary.balance_telemetry`，`balance-audit` 产出 B1–B6 六维分、病灶清单与纯标准库 SVG 曲线，`score` 与 `advise` 自动融合到方案 A（D3 / D5 / D6 / D9）及跨仓整改处方。

旧版不含 `combat_telemetry` 的 `runs.jsonl` 与全部黄金样例 100% 向后兼容，零数值漂移。

## B1–B6 六维标尺（1.0–5.0 半档分）

| 维度 | 名称 | 核心实测指标 | 融合主维 |
| --- | --- | --- | --- |
| **B1** | 分层击杀颗粒度 | `fodder_htk_p50/p90`、`fodder_ttk_p50_s`、`elite_htk/ttk`、`boss_ttk`、`sponge_encounter_ratio`、`trivial_oneshot_ratio` | D5 |
| **B2** | 弱点与技巧断点 | `weakpoint_htk_reduction_ratio`、`weakpoint_hit_rate`、高玩 vs 新手弱点命中率梯度 | D6 |
| **B3** | 容错与致死公平 | `mistakes_to_die_p50`、`instant_melt_death_ratio`、`unfair_death_ratio` | D5 |
| **B4** | 锯齿波次难度曲线 | `wave_survival_curve`、`wave_hazard_spike_max`（单波淘汰陡增峰值） | D5 |
| **B5** | 快慢节奏与升级体感 | `tempo_contrast_ratio`、`inter_wave_relief_p50_s`、`upgrade_htk_improvement_rate` | D9 |
| **B6** | 数值×打击感四档耦合 | `hitfeel_tier_counts`、`hitfeel_tier_separation`（≥3 档）、`hitstop_ms_per_s_p95` | D3 |

- 非战斗品类（`narrative`、`puzzle`、`management`）自动标 `not_applicable`，零误伤。

## 六类典型病灶与方案 A 融合规则

| 病灶码 | 触发条件 | 方案 A 融合影响 | 桥接目标 |
| --- | --- | --- | --- |
| `sponge_enemy` | 小怪 `HTK > 10` 或精英 `TTK > 30s`（或占比 ≥25%） | 压低 B1 与 D5（封顶 ≤3.0）并写中文扣分说明 | `game-design-balance (balance-curve)` |
| `trivial_oneshot` | 非弱点普通击杀 `HTK == 1` 占比 ≥60%（目标下限 >1 时） | 压低 B1 与 D5（封顶 ≤3.0） | `game-design-balance (balance-curve)` |
| `dead_weakpoint` | `weakpoint_htk_reduction_ratio <= 0.05` | 无手工覆盖时 D6 自动 E3 压低并封顶 ≤2.5 | `game-design-balance (balance-curve)` |
| `difficulty_cliff` | `wave_hazard_spike_max > 0.70` | 压低 B4 与 D5（封顶 ≤3.0） | `game-design-balance (balance-curve)` |
| `monotonic_exhaustion` | `tempo_contrast_ratio < 1.2` 或 `inter_wave_relief_p50_s < 1.0s` | 融合入 D9 并封顶 ≤3.5 | `game-design-balance (balance-curve)` |
| `hitfeel_desync` | `hitstop_ms_per_s_p95 > 300ms` 或轻/中/重/终结未拉开 ≥3 档 | D3 附加中文耦合警示并封顶 ≤3.5 | `game-hit-feel-add` |

## 命令行速查

```bash
python scripts/playtest_eval_cli.py balance-audit runs.jsonl \
  --config configs/genre-action.yaml --svg out/balance.svg --out out/balance-audit.json
```
