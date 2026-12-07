# 10 大统一品类档案与手感词（v1.5，与 game-design-guide v1.2 同名对齐）

先选一个主干档案（也支持常见别名自动归一，如 `roguelite -> action`、`metroidvania -> platformer`、`fps -> shooter`、`deckbuilder -> card-rpg`、`td/auto-battler -> tower-defense`、`sim -> management`、`sandbox -> survival-crafting`、`match-3 -> puzzle`、`vn/visual-novel -> narrative`、`co-op/pvp -> pvp-party`）。核心维不能标成不适用。替代指标必须带证据引用和理由。

> **D9 短局比例分档**：若快节奏短局模式的目标胜局中位时长 `win_duration_p50_s`（或 `evidence.metrics.target_session_s`）落在 `15s–75s`（如 60 秒通关），`D9` 自动按 `loss_duration_p25_s / win_duration_p50_s` 比例评档（≥75% 为 5、≥60% 为 4、≥40% 为 3、≥25% 为 2）；`>75s` 或缺失胜局时长时沿用 90/60/35/15 秒常规分档。

## 1. action（动作 / 肉鸽）

- 别名：`roguelite`, `roguelike`, `bullet-heaven`, `survivors`, `arpg`, `hack-and-slash`, `beat-em-up`
- 核心维：D1、D2、D4、D5，另加通用的 D11A 与 D12。
- 中档首通带约 5%～25%，第 5 次尝试不低于 30%，不公平死亡不高于 5%。L1 至少覆盖新手、中档、认真、学习。
- 视频：默认 60fps，`static_area_ratio_max=0.40`（超限触发 A4 3.0 封顶），打击感 `full`。

## 2. platformer（平台跳跃 / 银河城）

- 别名：`metroidvania`, `side-scroller`, `parkour`, `precision-platformer`
- 核心维：D1、D2、D4、D5，另加 D11A 与 D12。
- 中档首通约 15%～45%，第 5 次尝试 ≥50%，不公平死亡 ≤5%（盲跳与判定框不一致记不公平）。
- 视频：默认 60fps，`static_area_ratio_max=0.45`（超限触发 A4 3.0 封顶），打击感 `full`。

## 3. shooter（射击 / 战术对抗）

- 别名：`fps`, `tps`, `twin-stick`, `shmup`, `shoot-em-up`, `extraction-shooter`
- 核心维：D1、D2、D3、D4，另加 D11A 与 D12。
- 中档首通约 10%～35%，第 5 次尝试 ≥40%，不公平死亡 ≤5%（无预兆秒杀/敌我弹幕不分色记不公平）。
- 视频：默认 60fps，`static_area_ratio_max=0.40`（超限触发 A4 3.0 封顶），打击感 `full`。

## 4. card-rpg（卡牌 / 回合制 RPG）

- 别名：`card`, `deckbuilder`, `dbg`, `rpg`, `jrpg`, `turn-based`, `turnbased`, `srpg`, `tactics`
- 核心维：D1、D5、D6、D8，另加 D11A 与 D12。
- D4 改为敌方意图可见率（`enemy_intent_visible_rate`）：≥95% 为 5，≥85% 为 4，≥70% 为 3，≥50% 为 2。
- D1 改为第一次有意义选择的时间；中档首个门槛关首次通过率约 10%～40%，第 5 次尝试 ≥50%。
- 视频：默认 30fps，`static_area_ratio_max=0.65`（豁免 A4 封顶），打击感 `turnbased_four_beat`。

## 5. tower-defense（塔防 / 自走棋）

- 别名：`td`, `auto-battler`, `autobattler`, `auto-chess`, `base-defense`
- 核心维：D1、D5、D6、D9，另加 D11A 与 D12。
- D4 改为波次预告与克制可读率（`wave_preview_and_counter_readability`）：≥95% 为 5，≥85% 为 4，≥70% 为 3，≥50% 为 2。
- 门槛波次中档首通约 20%～50%，第 5 次尝试 ≥60%。
- 视频：默认 30fps，`static_area_ratio_max=0.60`（告警 0.75，豁免 A4 封顶，仅交互/交战窗口考核步进），打击感 `turnbased_four_beat`。

## 6. management（模拟经营 / 策略建造）

- 别名：`sim`, `simulation`, `tycoon`, `city-builder`, `factory`, `colony-sim`, `idle`
- 核心维：D1、D2、D4、D5，另加 D11A 与 D12。
- 不用不公平死亡和首局胜率；改记首局经营目标达成率，中档 ≥80%。另记离线收益偏差与主动段相对等待段时长比。
- 视频：默认 30fps，`static_area_ratio_max=0.70`（告警 0.85，豁免 A4 封顶），打击感 `not_applicable`。

## 7. survival-crafting（生存建造 / 沙盒探索）

- 别名：`survival`, `sandbox`, `crafting`, `open-world-survival`
- 核心维：D1、D6、D7、D10，另加 D11A 与 D12。
- 首个生存目标中档达成率 ≥70%，不公平死亡 ≤8%（环境/夜晚威胁须有清晰预警）。
- 视频：默认 30fps，`static_area_ratio_max=0.55`（告警 0.75，豁免 A4 封顶），打击感 `full`。

## 8. puzzle（益智解谜 / 网格逻辑）

- 别名：`logic`, `match3`, `match-3`, `sokoban`, `casual`, `physics-puzzle`
- 核心维：D1、D2、D5、D9，另加 D11A 与 D12。
- D4 改为规则可读性（`rule_readability_rate`）：≥90% 为 5，≥75% 为 4，≥60% 为 3。中档首关通过率 ≥85%，卡关超过 2 分钟无提示记 P1。
- 视频：默认 30fps，`static_area_ratio_max=0.75`（告警 0.90，豁免 A4 封顶），打击感 `not_applicable`。

## 9. narrative（剧情叙事 / 视觉小说 / 冒险互动）

- 别名：`visual-novel`, `vn`, `avg`, `adventure`, `interactive-fiction`, `walking-sim`, `dating-sim`
- 核心维：D1、D6、D9、D11B，另加 D11A 与 D12。
- 默认不适用维度：`D3`、`D8`（未显式给分且无适用打击感视频时自动剔除并权重重归一；混合玩法显式给分则正常计分）。
- D4 改为选择后果伏笔可读率（`choice_consequence_foreshadow_rate`）：≥90% 为 5，≥75% 为 4，≥60% 为 3，≥45% 为 2；中档首章完成率 ≥90%。
- 视频：默认 30fps，`static_area_ratio_max=0.85`（告警 0.95，豁免 A4 封顶，仅交互动画窗口考核步进），打击感 `not_applicable`。

## 10. pvp-party（多人竞技 / 合作派对）

- 别名：`pvp`, `competitive`, `moba`, `fighting`, `party`, `co-op`, `coop`, `battle-royale`, `sports`, `racing`
- 核心维：D1、D2、D5、D6，另加 D11A 与 D12。
- 同水平对抗胜率带 42%～58%，不公平死亡 ≤5%。
- 视频：默认 60fps，`static_area_ratio_max=0.45`（超限触发 A4 3.0 封顶），打击感 `full`。

## 手感五组词

只选词，再补一个带通道和时间的具体动作。写不出帧或毫秒，该维记未测。

- 响应：利落 / 跟手 / 迟钝 / 发闷 / 脱节
- 冲击：脆响 / 厚重 / 有分量 / 空洞 / 打空气
- 节奏：流畅 / 断续 / 喘不过气 / 一顿一顿 / 单调
- 清晰：一眼看懂 / 有预兆 / 看不清 / 摸不着头脑
- 能量：蓄力感 / 释放感 / 平淡 / 过载
