---
name: game-playtest-brief
description: >-
  在采样前锁定试玩简报：美术先行闸门、10 大统一品类替代指标与手感词、七档平台线、五仓去重路由。
  定靶用本技能；采样用 game-playtest-run；打分用 game-playtest-eval；放行用 game-playtest-gate。
---

# 试玩评测简报

只锁定靶子与概念闸门。不采样、不打分、不宣布放行。

## 步骤

1. 读 `references/art-first-gate.md`。概念项 A1、A2、A3、A6 都必须 ≥ 4.0，并有项目负责人书面批准。
2. 读 `references/genre-profiles.md`。从 10 大统一品类（`action` / `platformer` / `shooter` / `card-rpg` / `tower-defense` / `management` / `survival-crafting` / `puzzle` / `narrative` / `pvp-party`，支持常见别名自动归一）中选定主档案，写明替代指标、默认不适用维度（如 `narrative` 默认排除 `D3`/`D8`）及短局时长模式（15–75 秒短局适用 `D9` 比例分档）。手感只从五组词表里挑词。
3. 读 `references/video-capture-plan.md`。锁定录屏封装与帧率（默认 H.264 `.mp4`，可选 `mpeg4`/`mpeg2`；`action`/`platformer`/`shooter`/`pvp-party` 默认 60fps，其余默认 30fps）及打击感专项模式（`action`/`platformer`/`shooter`/`survival-crafting`/`pvp-party` 为 `full`，`card-rpg`/`tower-defense` 为 `turnbased_four_beat`，`management`/`puzzle`/`narrative` 为 `not_applicable`）。
4. 读 `references/platform-targets.md`。选定七档平台之一，并按五仓路由把打击感施工、界面布局、玩法设计与工程修复分出去。
5. 按 `templates/brief.example.json` 与 `templates/art-concept.example.json` 填写本轮。对外上传、提审、上架须另经项目负责人批准。
6. 在本技能目录运行 `python scripts/playtest_eval_cli.py art-gate templates/art-concept.example.json`。实机掉色 ≥ 0.5 的 P1 留到采样后复核，不在简报里改分。

## 交回

- 填好的简报与概念闸门
- 品类、平台档、手感词、不适用维度、录屏规格与打击感模式
- art-gate 退出码与未过项
