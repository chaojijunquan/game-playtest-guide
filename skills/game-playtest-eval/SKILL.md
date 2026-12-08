---
name: game-playtest-eval
description: >-
  用方案 A 给十三维与 D11A 六子锚点打分，做带引证的匿名复评、轮次退步告警，并给出改进方案与意见（advise 排序改进清单 + What-If 到门槛路径）。
  打分与出改进方案用本技能；定靶用 game-playtest-brief；采样用 game-playtest-run；放行用 game-playtest-gate。
---

# 试玩打分与改进方案

计算分数、封顶和到门槛的最短路径，并且必须交出一份改进方案与意见。不代替平台放行。

## 步骤

1. 读 `references/rubric-d1-d12-and-d11a.md`。权重是美术 38、玩法 30、体验技术 32。主观维没有真人校准时封顶 4.0，纯 Bot 天花板 4.51。
2. 读 `references/dynamic-m1-m6-and-hitfeel-e1-e8.md`。若本轮采集了视频，先跑 `python scripts/playtest_eval_cli.py video-score probe_out/video-probe.json video-score.json --genre <品类> [--runs runs.jsonl]`，一次产出 M1–M6 与 E1–E8 双分卡（无声轨 M6/E5 记 `untested`，回填 D3 未校准仍封顶 4.0）。
3. 读 `references/balance-and-curve-rubric.md`。若 `runs.jsonl` 含战斗数值遥测，先跑 `python scripts/playtest_eval_cli.py balance-audit runs.jsonl --config <品类配置> --svg out/balance.svg --out out/balance-audit.json` 获取 B1–B6 与 6 类病灶；`score` 自动融合 D3/D5/D6/D9，`narrative` 等非战斗品类自动标 `not_applicable`（无遥测时与旧版 100% 兼容）。
4. 读 `references/independent-review-and-delta.md`。复评必须引证，合并逐维取低。任一维较上轮下降 ≥ 0.5 要告警。口径版本不同则禁止直接相减。
5. 读 `references/whatif-and-cross-repo-bridge.md`，然后出改进方案：
   - 运行 `python scripts/playtest_eval_cli.py advise metrics.json merged.json advice/ --config <平台配置> --evidence evidence.json --findings findings.json [--video video-score.json] --genre <品类>`，得到 `advice/improvements.json`（含 `playability_vs_fun` 双轴诊断、数值病灶直连处方、`design_prescription_handoff`、What-If 优先分与 `path_to_gate`）与 `advice/advice.md`。
   - 草稿只是骨架。逐条改写成本游戏的具体做法：补局号、帧号或截图，写清改哪个系统、改成多少、怎么验收。删掉不适用的条目，补上机器没发现、但你在试玩中看到的问题。
   - 被封顶压住的项实际提分是 +0，照实写，不要排进最短路径冒充提分。五仓桥接：D3/E1–E8 或 `hitfeel_desync` 转 `game-hit-feel-brief` / `game-hit-feel-add`；D11A/A5 或 HUD 转 `game-ui-eval` / `game-ui-add`；玩法与数值曲线短板转 `game-design-guide`（活跃 P0 转 `game-design-review`，D1/D4/D6/D7/D8 转 `game-design-brief` / `game-design-loop`，D5/D9/D10 与数值病灶转 `game-design-balance (balance-curve)`）。
6. 配置在 `configs/`（含 `configs/video-eval.yaml`），改进与复评模板在 `templates/`。
7. 在本技能目录运行 `balance-audit`、`score [--video …]`、`merge --require-citations`、`advise`、`whatif --improvements advice/improvements.json`、`tasks advice/improvements.json tasks/` 与 `report … --improvements advice/improvements.json`。需要自检时加 `--self-test`。

## 交回

- 主评、合并分、封顶原因、争议项（含可选 `video-score.json` 双分卡与红线草稿）
- 改进方案与意见：`advice.md` 改写后的定稿，含必须先修、提分最快的前几项、逐维意见、保持项和下一轮验证
- What-If 的 `cap_warnings` 与 `path_to_gate`，以及 `tasks/` 施工卡
- 十节报告路径（第 8 节应列出改进清单，不应是「未提供」）
