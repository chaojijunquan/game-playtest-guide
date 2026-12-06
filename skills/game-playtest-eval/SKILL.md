---
name: game-playtest-eval
description: >-
  用方案 A 给十三维与 D11A 六子锚点打分，做带引证的匿名复评、轮次退步告警和 What-If 到门槛路径。
  打分用本技能；定靶用 game-playtest-brief；采样用 game-playtest-run；放行用 game-playtest-gate。
---

# 试玩打分

只计算分数、封顶和到门槛的最短路径。不代替平台放行。

## 步骤

1. 读 `references/rubric-d1-d12-and-d11a.md`。权重是美术 38、玩法 30、体验技术 32。主观维没有真人校准时封顶 4.0，纯 Bot 天花板 4.51。
2. 读 `references/independent-review-and-delta.md`。复评必须引证，合并逐维取低。任一维较上轮下降 ≥ 0.5 要告警。口径版本不同则禁止直接相减。
3. 读 `references/whatif-and-cross-repo-bridge.md`。被封顶压住的项实际提分是 +0。D3、D11A/A5、结构性 P0 按四仓桥接转出。
4. 配置在 `configs/`，改进与复评模板在 `templates/`。
5. 在本技能目录运行 `python scripts/playtest_eval_cli.py score`、`merge --require-citations`、`whatif` 与 `report`。需要自检时加 `--self-test`。

## 交回

- 主评、合并分、封顶原因、争议项
- What-If 的 `cap_warnings` 与 `path_to_gate`
- 十节报告路径
