---
name: game-playtest-gate
description: >-
  按七档平台线、否决项和 Steam S0/S1/S2 证据矩阵做放行判断。缺证据记 untested，不把未测当成通过。
  放行用本技能；定靶用 game-playtest-brief；采样用 game-playtest-run；打分用 game-playtest-eval。
---

# 试玩放行

只回答 pass、fail、untested、warning 或 not_applicable。不改采样，也不把 Bot 分抬过封顶。

## 步骤

1. 读 `references/platform-gates-and-vetoes.md`。五态优先级是 fail，然后 untested，然后 pass。warning 与 not_applicable 不挡 pass。含视频证据时核验红线草稿（`VF-WCAG-FLASH`、`VF-INPUT-DROP`、`VF-FREEZE-BLACK` 直接阻断）、`A4` 品类豁免与 `D3` 未校准 4.0 封顶。
2. 读 `references/steam-s1-s2-spec.md`。Demo 走 S1，正式发售走 S2。加权 4.5 且 D11A 底线高于 Bot 封顶时，必须有同轮真人校准。
3. 读 `references/wechat-poki-ios-checklists.md`。Poki、iOS、微信的否决项缺记录就保持 untested，不得放行。
4. 八份平台配置在 `configs/`。阈值变更写入 `gate.change_log`，缺审批字段则该检查失败。
5. 在本技能目录按平台拆开 `--config`。否决台账必须带 `--evidence <evidence-veto.json>`，有视频评分时追加 `--video <video-score.json>`（不传 `--video` 时七档门禁与 G1–G6 100% 不变）：
   - Poki：`python scripts/playtest_eval_cli.py gate <metrics.json> <merged.json> --config configs/art-first.yaml --evidence <evidence-veto.json> [--video video-score.json] --require-pass`
   - iOS：`--config configs/art-first-ios.yaml --evidence <evidence-veto.json>`
   - Steam Demo：`--config configs/art-first-steam-demo.yaml --steam-evidence <steam.json> --evidence <evidence-veto.json>`
   - Steam 正式发售：`--config configs/art-first-steam-release.yaml --steam-evidence <steam.json> --calibration <calibration.json> --evidence <evidence-veto.json>`
   - 其余：`configs/art-first-internal.yaml`、`configs/art-first-wechat.yaml`、`configs/art-first-wechat-ua.yaml`，同样带 `--evidence <evidence-veto.json>`
6. 退出码 2 表示未通过。

## 交回

- 目标平台的总状态、阻断原因（含视频红线阻断项）与 `A4`/`D3` 封顶核验
- 缺失的 ST 或 veto 字段清单
- 是否仍需项目负责人对对外动作另批
