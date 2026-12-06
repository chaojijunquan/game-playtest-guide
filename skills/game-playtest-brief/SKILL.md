---
name: game-playtest-brief
description: >-
  在采样前锁定试玩简报：美术先行闸门、四品类替代指标与手感词、七档平台线、四仓去重路由。
  定靶用本技能；采样用 game-playtest-run；打分用 game-playtest-eval；放行用 game-playtest-gate。
---

# 试玩评测简报

只锁定靶子与概念闸门。不采样、不打分、不宣布放行。

## 步骤

1. 读 `references/art-first-gate.md`。概念项 A1、A2、A3、A6 都必须 ≥ 4.0，并有项目负责人书面批准。
2. 读 `references/genre-profiles.md`。选定 action、card-rpg、management 或 puzzle，写明替代指标。手感只从五组词表里挑词。
3. 读 `references/video-capture-plan.md`。锁定录屏封装与帧率（默认 H.264 `.mp4`，可选 `mpeg4`/`mpeg2`；通用 30fps，动作/打击感精测 60fps）及打击感专项模式（`action` 为 `full`、`card-rpg` 为 `turnbased_four_beat`、`management`/`puzzle` 为 `not_applicable`）。
4. 读 `references/platform-targets.md`。选定七档平台之一，并按四仓路由把打击感施工、界面布局和结构设计分出去。
5. 按 `templates/brief.example.json` 与 `templates/art-concept.example.json` 填写本轮。对外上传、提审、上架须另经项目负责人批准。
6. 在本技能目录运行 `python scripts/playtest_eval_cli.py art-gate templates/art-concept.example.json`。实机掉色 ≥ 0.5 的 P1 留到采样后复核，不在简报里改分。

## 交回

- 填好的简报与概念闸门
- 品类、平台档、手感词、不适用维度、录屏规格与打击感模式
- art-gate 退出码与未过项
