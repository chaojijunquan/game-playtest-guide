<div align="center">

# 游戏试玩评测指南（v1.6）

**Game Playtest Guide** · 方案 A 加权 D1–D12 × 10 大全品类 × B1–B6 数值与难度曲线 × 七档平台门槛 × 真人校准：把「好不好玩、能不能上架」变成可复算的证据链

[![License: MIT](https://img.shields.io/badge/License-MIT-7ef29d?style=flat-square)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/Python%203.9%2B-CLI%20%C2%B7%2019%20%E5%AD%90%E5%91%BD%E4%BB%A4%20%E9%9B%B6%E4%BE%9D%E8%B5%96-3776ab?style=flat-square)](tools/playtest_eval_cli.py)
[![Agent Skills](https://img.shields.io/badge/Agent%20Skills-4%20%C2%B7%20brief%2Frun%2Feval%2Fgate-f3c969?style=flat-square)](skills)
[![Version](https://img.shields.io/badge/%E7%89%88%E6%9C%AC-v1.6%20%C2%B7%2010%E5%93%81%E7%B1%BB%20%2B%20B1%E2%80%93B6%20%C2%B7%20%E6%96%B9%E6%A1%88%20A-8f5cf7?style=flat-square)](data/playtest-rules.v1.2.json)
[![Playtest Lab](https://img.shields.io/badge/%E7%A6%BB%E7%BA%BF%E4%BA%A4%E4%BA%92%E5%AE%9E%E9%AA%8C%E5%AE%A4-%E9%9B%B6%E5%A4%96%E9%83%A8%E4%BE%9D%E8%B5%96-5ce1e6?style=flat-square)](demo/playtest-lab.html)

[**▶ 在线试玩**](https://chaojijunquan.github.io/game-playtest-guide/) · [源码](demo/playtest-lab.html) · [完整图文指南](游戏试玩评测指南.md) · [Agent Skills 一键安装](#agent-skills-与一键安装) · [CLI 速查](#零依赖-cli-速查)

姊妹仓：[游戏设计指南](https://github.com/chaojijunquan/game-design-guide) · [游戏打击感指南](https://github.com/chaojijunquan/game-hit-feel-guide)（[在线实验室](https://chaojijunquan.github.io/game-hit-feel-guide/)） · [游戏 UI 指南](https://github.com/chaojijunquan/game-ui-guide)（[在线实验室](https://chaojijunquan.github.io/game-ui-guide/)） · [游戏开发指南](https://github.com/chaojijunquan/game-dev-guide)（[在线文档](https://chaojijunquan.github.io/game-dev-guide/)）

<img src="images/gif00-hero-playtest-lab.gif" alt="游戏试玩评测实验室总览：全景试玩沙盘、三层可玩性梯次、方案 A 加权算分与七档判闸" width="100%">

<sub>全部画面零商业游戏录屏：交互场景与 10 张 GIF 经前 30 帧双跑逐字节确定性校验，26 张 2× 静态图解 PNG 经断网、零报错与像素级视觉一致性校验。</sub>

</div>

---

一份给独立游戏开发者与 AI 编程助手的**游戏试玩、评测、评分与放行工程实战手册**（指南 v1.6 · 方案 A 规则基座 v1.2）：

- **权威范围**：专职游戏试玩、评测、评分、取证与真人校准。十三维方案 A 评分（美术 38 / 玩法 30 / 体验技术 32）、D11A 六子锚点、七档平台门槛、Steam S0/S1/S2 与 ST1–ST12 检查单、发现台账与轮次回归，全部以 [`data/playtest-rules.v1.2.json`](data/playtest-rules.v1.2.json) 为单一真源，表格由生成器回填，杜绝手抄漂移。
- **真实输入工具链**：只发真实键鼠 / 手柄 / 触屏输入，定步时钟仅限确定性回归单测，配合只读探针 `render_game_to_text()` 与 `window.__PLAYTEST_TELEMETRY__` 采集快照与遥测，并提供 Godot 4 / Phaser / Unity 三引擎只读适配器（[`code/`](code/)）。
- **五仓正交闭环**：同一问题只进一个施工仓。D3 扣分桥接打击感深评（E1–E8 七通道），D11A·A5 扣分桥接 UI 深评（U1–U10），玩法与好玩度短板及 P0 结构性矛盾桥接[`game-design-guide`](https://github.com/chaojijunquan/game-design-guide)（`game-design-brief` / `loop` / `balance` / `review`）按设计理念输出改造方向与详细步骤，工程系统与构建问题桥接游戏开发指南；评测仓只留证据编号与双轴诊断。
- **诚实边界一句话**：机器只证「技术可玩」与「无已知体验硬伤」，**证不了「好玩」**——主观四维（D3 / D10 / D11A / D11B）纯 Bot 封顶 4.0，乐趣结论与 Steam S2 放行必须具备同轮真人校准证据。
- **v1.1 统一视频管线**：一条命令录屏（桌面/引擎 `record` 或 Web `playtest_driver.mjs --record-video`，默认 H.264 `.mp4`，通用 30fps、打击感精测 60fps，保留 MPEG-4 / MPEG-2 `.mpg` 可选），单遍 O(1) 内存、零 NumPy 逐帧分析同出通用动态分卡（M1–M6，含 WCAG 光敏安全与 16×9 实测静止占比）与打击感分卡（E1–E8，含顿帧 / 震屏 / 音画同步与五条红线）；`score` / `gate` / `report` 加 `--video` 平滑回填方案 A，不传时与 v1.0 及全部 G1–G6 金样例 100% 一致。详见[指南第 14 章](游戏试玩评测指南.md#第-14-章--视频录制逐帧动态评测m1m6与打击感专项e1e8)。
- **v1.2+ 改进方案与五仓交接**：评测不只给分数。`advise` 读本轮分数、发现台账、视频分卡和平台配置，先给出「可玩度（D1/D2/D4/D12）vs 好玩度（D3/D5/D6/D7/D8/D9/D10）」双轴定性诊断，再起草按 What-If 优先分排序的改进清单与 `design_prescription_handoff` 交接命令（传入 `--video` 时自动附带 `--playtest-video video-score.json --playtest-brief brief.json`）：必须先修、提分最快的项、逐维「问题与证据 → 怎么改 → 验收」、保持项和下一轮验证。主观维被 Bot 封顶时只建议真人校准并照实写 +0，未测维只建议补测。详见[指南第 8 章](游戏试玩评测指南.md#第-8-章--改进清单what-if-提分沙盘最短到门槛路径与跨仓桥接)。
- **v1.4 实战精进**：`D5` 增加小败局样本贝叶斯收缩（仅在 `scored_runs >= 10`、`0 < deaths < 10` 且总胜率 ≥ 25% 时平滑，少跑或全灭零放宽）与四画像技巧梯度双子项；`D7` 识别实遇敌种（`enemy_archetypes_seen`）与局内升级/事件遥测，无额外遥测时保留原有 4.5 缺项封顶；`playtest_driver.mjs` 新增 `--record-audio auto|off` 自动探测 `window.__PLAYTEST_AUDIO_STREAM__` 按毫秒偏移混流同步声轨并补齐 `shift` / `1–9` / 常用动作键。
- **v1.5 全品类覆盖与短局分档**：与 `game-design-guide` v1.2 100% 同名对齐 **10 大统一主干品类**（`action` / `platformer` / `shooter` / `card-rpg` / `tower-defense` / `management` / `survival-crafting` / `puzzle` / `narrative` / `pvp-party` + 60+ 别名自动归一），打通主评 `D4` 替代指标、`narrative` 默认 `D3`/`D8` 不适用自动重归一、10 品类视频防误杀/打击感模式、10 品类 `advise` 改法库与交互实验室页签；同时为 `D9` 补齐快节奏短局（15–75 秒）败局/胜局比例分档，既有 4 类与 14 套黄金 Fixture 保持 100% 数值兼容。
- **v1.6 多维度数值与难度曲线实测取证引擎（B1–B6）**：`metrics` 自动从 `combat_telemetry` 聚合分层 HTK/TTK、弱点离散断点、容错失误次数、锯齿波次淘汰陡增、快慢节奏喘息与打击感四档耦合；新增零依赖子命令 `balance-audit` 输出 **B1–B6 六维分、六类病灶（`sponge_enemy` / `trivial_oneshot` / `dead_weakpoint` / `difficulty_cliff` / `monotonic_exhaustion` / `hitfeel_desync`）与纯 SVG 曲线图**，对 `narrative` 等非战斗品类自动标 `not_applicable`；`score` 自动融合至 `D3/D5/D6/D9`，`advise` 直连 `game-design-balance (balance-curve)` 与 `game-hit-feel-add` 处方，Godot / Phaser / Unity 三引擎只读探针同步补齐埋点；旧版无战斗遥测 `runs.jsonl` 与 14 套黄金 Fixture 保持 100% 零数值漂移。详见[指南第 15 章](游戏试玩评测指南.md#第-15-章--v16-多维度数值与难度曲线实测取证b1b6)。

---

## 在线交互实验室：9 大页签 × 快捷键 1–9 × 深链直达

点击下方截图直接进入 GitHub Pages 在线实验室（纯 JS 单文件，零外部依赖，可离线双击打开 [`demo/playtest-lab.html`](demo/playtest-lab.html)）：

<a href="https://chaojijunquan.github.io/game-playtest-guide/">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="images/lab-screenshot.png">
    <source media="(prefers-color-scheme: light)" srcset="images/lab-screenshot-light.png">
    <img alt="游戏试玩评测在线交互实验室：9 大页签与方案 A 加权算分沙盘" src="images/lab-screenshot-light.png" width="100%">
  </picture>
</a>

| 快捷键 | 页签 | 做什么 |
|:---:|---|---|
| `1` | ① 全景试玩沙盘 `arena` | 多画像真实输入采样沙盘，实时产出局记录与遥测快照 |
| `2` | ② 三层可玩性梯次 × 七红线 `ladder` | 技术可玩 → 体验缺陷 → 真人留存三层梯次与七条体验红线实时检测 |
| `3` | ③ 美术先行闸门 `art` | 概念闸门 A1/A2/A3/A6 与实机掉色 ≥0.5 告警 |
| `4` | ④ 方案 A 加权算分 × 七档判闸 `score` | 十三维权重、证据封顶、Bot 4.51 天花板与七档平台线逐项判定 |
| `5` | ⑤ 发现台账 × What-If `findings` | P0/P1/P2/B/L 台账、重放确认与提分沙盘 |
| `6` | ⑥ 复评合并 × 轮次 Delta `delta` | 匿名复评逐维取低与同口径轮次回归告警 |
| `7` | ⑦ Steam ST1–ST12 检查单 `steam` | S0/S1/S2 三档适用矩阵与 120×45 小胶囊可读性检查 |
| `8` | ⑧ 真人校准台 `human` | 必答四问、miniPXI 11 构念与 D11A 逐项三层校准 |
| `9` | ⑨ 视频动态与打击感 `video` | 16×9 动静热图、四轨逐帧波形（运动 / 闪白 / 震屏 / 音强）与 M1–M6 / E1–E8 双分卡，可导入本地 `video-score.json` 一键回写美术闸门与主评 |

代表性深链示例：

- [纯 Bot 4.51 天花板判闸](https://chaojijunquan.github.io/game-playtest-guide/demo/playtest-lab.html?tab=score&preset=steam-bot-ceiling)：`?tab=score&preset=steam-bot-ceiling`
- [Poki 美术底线判闸](https://chaojijunquan.github.io/game-playtest-guide/demo/playtest-lab.html?tab=score&preset=poki-art-floor)：`?tab=score&preset=poki-art-floor`
- [视频动态与打击感双分卡](https://chaojijunquan.github.io/game-playtest-guide/demo/playtest-lab.html?tab=video)：`?tab=video`

---

## 确定性 GIF 画廊（9 张实机渲染动图）

全部动图由本仓单一程序化引擎确定性渲染，逐帧可复现，零商业游戏录屏。

<table>
  <tr>
    <td width="50%" valign="top">
      <b>① 假绿 vs 诚实未测</b><br>
      <sub>未测不占用 0 分格：E0 记未测而非通过，构建绿 ≠ 放行</sub><br><br>
      <img src="images/gif01-fake-green-vs-honest-untested.gif" alt="假绿与诚实未测的差别演示" width="100%">
    </td>
    <td width="50%" valign="top">
      <b>② 纯 Bot 4.51 封顶 vs 真人校准解锁</b><br>
      <sub>主观四维 Bot≤4.0，0.49×4+0.51×5=4.51；同轮真人校准才可越过</sub><br><br>
      <img src="images/gif02-bot-ceiling-vs-human-unlock.gif" alt="纯 Bot 天花板与真人校准解锁演示" width="100%">
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <b>③ 美术先行闸门与实机掉色告警</b><br>
      <sub>概念闸门 A1/A2/A3/A6 全 ≥4.0 才放行施工，实机掉色 ≥0.5 自动登记 P1</sub><br><br>
      <img src="images/gif03-art-first-gate-drift.gif" alt="美术先行闸门与实机掉色告警演示" width="100%">
    </td>
    <td width="50%" valign="top">
      <b>④ 多画像真实输入沙盘 vs 作弊驱动拒收</b><br>
      <sub>新手/中档/认真/学习四画像真实键鼠触屏采样；改血、无敌、跳关整局作废</sub><br><br>
      <img src="images/gif04-persona-arena-real-input.gif" alt="多画像真实输入沙盘与作弊驱动拒收演示" width="100%">
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <b>⑤ 七条体验缺陷红线实时检测</b><br>
      <sub>对比度、灰度可分、位移/直径、碰撞余量、DPR/resize、步数与报错、状态链</sub><br><br>
      <img src="images/gif05-seven-red-lines.gif" alt="七条体验缺陷红线实时检测演示" width="100%">
    </td>
    <td width="50%" valign="top">
      <b>⑥ What-If 瀑布爬线与封顶 +0 提示</b><br>
      <sub>相对主评重算最短到门槛路径；被 Bot 4.0 封顶压住的项如实标注 +0</sub><br><br>
      <img src="images/gif06-whatif-path-to-gate.gif" alt="What-If 瀑布爬线与封顶提示演示" width="100%">
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <b>⑦ 独立复评取低与轮次 Delta 回归告警</b><br>
      <sub>匿名复评逐维取低不平均；同口径任一维下降 ≥0.5 醒目告警「改 A 坏 B」</sub><br><br>
      <img src="images/gif07-round-delta-regression.gif" alt="独立复评取低与轮次 Delta 回归告警演示" width="100%">
    </td>
    <td width="50%" valign="top">
      <b>⑧ Steam S1 → S2 检查单翻转与 120×45 小胶囊可读性</b><br>
      <sub>ST1–ST12 三档适用矩阵逐项翻转，小胶囊缩到 120×45 仍须可辨认</sub><br><br>
      <img src="images/gif08-steam-st-readiness.gif" alt="Steam S1 到 S2 检查单翻转与小胶囊可读性演示" width="100%">
    </td>
  </tr>
  <tr>
    <td colspan="2" valign="top">
      <b>⑨ v1.1 视频动态评测（M1–M6）× 打击感逐帧取证（E1–E8）× 防误杀与校准解锁</b><br>
      <sub>四轨逐帧波形（运动 / 闪白 / 震屏 / 音强）与 16×9 静动热图：静态棋盘切解谜品类豁免 A4 封顶，真人校准解锁 D3 4.0→5.0</sub><br><br>
      <img src="images/gif09-video-dynamic-hitfeel.gif" alt="v1.1 视频动态评测与打击感逐帧取证、四品类防误杀与校准解锁演示" width="100%">
    </td>
  </tr>
</table>

---

## 五仓正交协同：同一问题只进一个施工仓

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/diagrams/dark/fig01-four-repo-ecosystem.png">
  <img alt="五仓去重：试玩评测、游戏设计、打击感、界面、研发各自只保留一类证据" src="images/diagrams/light/fig01-four-repo-ecosystem.png" width="100%">
</picture>

| 仓库 | 评分体系与 Skills | 负责范围与桥接触发条件 |
| --- | --- | --- |
| **`game-playtest-guide`（本仓）** | 方案 A 加权 D1–D12 + D11A 六子锚点 + 可玩度/好玩度双轴诊断；`game-playtest-brief` / `run` / `eval` / `gate` | 试玩评测全流程：简报、采样、打分、放行、发现台账、真人校准。D3 转打击感仓，D11A·A5 转 UI 仓，D1/D4–D10 与活跃 P0 转游戏设计指南，D12 与工程系统转开发指南 |
| [`game-design-guide`](https://github.com/chaojijunquan/game-design-guide) | 游戏设计理念与玩法处方；`game-design-brief` / `loop` / `balance` / `review` | 核心循环、上手钩子、决策深度、内容多样性、构筑流派、难度/节奏/留存平衡与 P0 设计评审。触发：D1 转 `brief -> loop`，D4/D6/D7/D8 转 `loop`，D5/D9/D10 转 `balance`，活跃 P0 转 `review`，通过 `advise` 生成的 `design_prescription_handoff` 精确交接 |
| [`game-hit-feel-guide`](https://github.com/chaojijunquan/game-hit-feel-guide) | E1–E8 八项打击感评测；`game-hit-feel-eval` / `game-hit-feel-add` | 预兆、动作、命中、收尾的逐帧取证与施工。触发：D3 扣分，或顿帧、震屏、闪白、击退类现象。**口径区别**：E1–E8 是打击感深评的评分轴，与本仓证据等级 E0–E3 不是同一套编号 |
| [`game-ui-guide`](https://github.com/chaojijunquan/game-ui-guide) | U1–U10 十项 UI 评测；`game-ui-eval` / `game-ui-add` | HUD、字号、对比度、安全区与纸娃娃界面施工。触发：D11A 或 A5 扣分，或字号、对比度、HUD 占屏、安全区问题。**口径区别**：U1–U10 是 UI 深评的评分轴，不替代本仓 D11A 六子锚点，也不宣布平台放行 |
| [`game-dev-guide`](https://github.com/chaojijunquan/game-dev-guide) | 研发流程与系统实现规范 | 架构、输入、存档、构建、稳定性与版本管理。触发：D12 / 阻断 B 缺陷、核心工程系统与构建流程问题转研发仓施工 |

---

## 评测全流程：十一站闭环

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/diagrams/dark/fig02-playtest-pipeline-artifacts.png">
  <img alt="十一站闭环：从档位和简报到校准与关闭" src="images/diagrams/light/fig02-playtest-pipeline-artifacts.png" width="100%">
</picture>

定档（L0/L1/L2）→ 简报与美术概念闸门 → 只读取证采样 → 指标与主评 → 发现台账 → 匿名复评 → 平台门槛 → What-If 改进 → 十节报告 → 新构建关闭发现 → 同轮真人校准。上一站的产物没写完，下一站不宣布通过。逐站产物清单见 [《游戏试玩评测指南》第 1 章](游戏试玩评测指南.md#第-1-章--评测全流程总览与产物清单)。

---

## 核心标准速览

| 模块 | 核心标准 | 指南直达 |
| --- | --- | --- |
| **方案 A 权重与证据封顶** | 美术 38 / 玩法 30 / 体验技术 32；E3≤5.0、E2≤4.5、E1≤3.5、E0 记未测；主观四维（D3/D10/D11A/D11B）纯 Bot 封顶 4.0，加权天花板 `0.49×4+0.51×5=4.51` | [第 3 章](游戏试玩评测指南.md#第-3-章--05-分制证据封顶方案-a-权重与纯-bot-451-天花板) |
| **美术先行闸门与 D11A 六子锚点** | 概念闸门 A1/A2/A3/A6 全 ≥4.0 且有批准人；A1–A6 权重 20/20/20/15/10/15；实机掉色 ≥0.5 登记 P1 | [第 4 章](游戏试玩评测指南.md#第-4-章--美术先行闸门与-d11a-六子锚点) |
| **三层可玩性梯次与七红线** | 技术可玩 → 体验缺陷 → 真人留存；对比度、灰度、位移、碰撞余量、DPR、步数报错、状态链七条红线 | [第 2 章](游戏试玩评测指南.md#第-2-章--真实输入取证工具链与三层可玩性梯次) |
| **发现台账与复评合并** | 新存档重放 2/2 才确认；匿名复评带引证逐维取低；同口径任一维降 ≥0.5 回归告警 | [第 7 章](游戏试玩评测指南.md#第-7-章--发现台账重放确认与反假绿关闭规则) · [第 9 章](游戏试玩评测指南.md#第-9-章--匿名独立复评合并取低与轮次-delta-回归告警) |
| **What-If 与到门槛最短路径** | 相对主评重算，封顶项如实标 `+0`；优先分 = 预计提分 × 置信 ÷ 工作量 | [第 8 章](游戏试玩评测指南.md#第-8-章--改进清单what-if-提分沙盘最短到门槛路径与跨仓桥接) |
| **七档平台门槛与 Steam ST1–ST12** | internal / poki / ios / wechat / wechat_ua / steam_demo / steam_release；S0/S1/S2 三档适用矩阵与否决 v01–v15 | [第 6 章](游戏试玩评测指南.md#第-6-章--七档平台门槛与一票否决) · [第 10 章](游戏试玩评测指南.md#第-10-章--steam-s0--s1--s2-上市门禁与-st1st12-逐项字段规格) |
| **三层真人校准** | 必答四问 → miniPXI 11 构念（`-3..+3`）→ D11A 逐项；AI 不可代答，缺层则乐趣放行未验证 | [第 11 章](游戏试玩评测指南.md#第-11-章--分层真人校准体系必答四问--minipxi-11-构念--d11a-逐项) |

> **关于 Steam S2 与纯 Bot 的精确表述**：S2 加权线为 4.5，而纯 Bot 理论天花板是 4.51，`4.50 < 4.51`——加权总分线本身并不卡住纯 Bot。真正卡住纯 Bot 放行 Steam 正式发售（S2）的是 **D11A ≥ 4.2 门槛相对纯 Bot 主观维 4.0 封顶**，以及**必须提供同轮真人校准记录**。

<table>
  <tr>
    <td width="50%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="images/diagrams/dark/fig03-three-layer-playability-ladder.png">
        <img alt="三层可玩性梯次：技术可玩、体验缺陷、真人留存" src="images/diagrams/light/fig03-three-layer-playability-ladder.png" width="100%">
      </picture>
    </td>
    <td width="50%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="images/diagrams/dark/fig04-scheme-a-weights-and-caps.png">
        <img alt="方案 A 组权重与证据封顶、Bot 封顶" src="images/diagrams/light/fig04-scheme-a-weights-and-caps.png" width="100%">
      </picture>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="images/diagrams/dark/fig05-d11a-subanchors-art-gate.png">
        <img alt="D11A 六子锚点与美术先行闸门" src="images/diagrams/light/fig05-d11a-subanchors-art-gate.png" width="100%">
      </picture>
    </td>
    <td width="50%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="images/diagrams/dark/fig07-real-input-evidence-toolchain.png">
        <img alt="真实输入取证工具链：只发真实输入，只读采集" src="images/diagrams/light/fig07-real-input-evidence-toolchain.png" width="100%">
      </picture>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="images/diagrams/dark/fig08-findings-lifecycle.png">
        <img alt="发现台账生命周期：重放确认到独立复验关闭" src="images/diagrams/light/fig08-findings-lifecycle.png" width="100%">
      </picture>
    </td>
    <td width="50%" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="images/diagrams/dark/fig09-whatif-path-to-gate.png">
        <img alt="What-If 到门槛最短路径与封顶告警" src="images/diagrams/light/fig09-whatif-path-to-gate.png" width="100%">
      </picture>
    </td>
  </tr>
  <tr>
    <td colspan="2" valign="top">
      <picture>
        <source media="(prefers-color-scheme: dark)" srcset="images/diagrams/dark/fig13-video-dynamic-hitfeel-pipeline.png">
        <img alt="v1.1 统一视频录制与双轨逐帧评测管线：M1–M6 四品类防误杀与 E1–E8 打击感回填方案 A" src="images/diagrams/light/fig13-video-dynamic-hitfeel-pipeline.png" width="100%">
      </picture>
    </td>
  </tr>
</table>

下表由 `source-notes/gen_guide_tables.py` 从规则 JSON 单一真源自动回填，请勿手抄：

<!-- BEGIN:weights -->
| 分组 | 维度 | 权重 | 主观维 Bot≤4 | 缺项封顶 |
| --- | --- | ---: | --- | --- |
| 美术（38） | D11A 美术品质 | 30 | ≤4.0 | 3.5 |
| 美术（38） | D3 反馈 | 8 | ≤4.0 | — |
| 玩法（30） | D1 上手 | 6 | — | 4.5 |
| 玩法（30） | D5 挑战 | 6 | — | — |
| 玩法（30） | D6 决策 | 6 | — | — |
| 玩法（30） | D7 内容 | 5 | — | 4.5 |
| 玩法（30） | D8 构筑 | 4 | — | — |
| 玩法（30） | D9 节奏 | 3 | — | 4.5 |
| 体验技术（32） | D12 稳定 | 10 | — | 4.0 |
| 体验技术（32） | D2 操控 | 6 | — | — |
| 体验技术（32） | D10 耐玩 | 6 | ≤4.0 | — |
| 体验技术（32） | D4 预警 | 5 | — | — |
| 体验技术（32） | D11B 声音与题材文字 | 5 | ≤4.0 | — |
<!-- END:weights -->

---

## 七档平台门槛

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="images/diagrams/dark/fig06-platform-gate-matrix.png">
  <img alt="七档平台的加权、D11A、玩法组和校准要求" src="images/diagrams/light/fig06-platform-gate-matrix.png" width="100%">
</picture>

下表同样由生成器从规则 JSON 自动回填。数字是【本项目建议】的放行线，不是平台后台显示的原始分；Poki、iOS、微信、Steam 的适用否决项缺记录一律记 `untested`，不放行：

<!-- BEGIN:platform-gates -->
| 平台 | 加权总分 | D11A | A 子项 | D3 | 玩法组 | 全维底线 | D12&D2 | 真人校准 |
| --- | ---: | ---: | --- | ---: | --- | ---: | --- | --- |
| internal | 4.0 | 3.5 | 3 | 3.5 | 3.8 | 3.0 | 4.0 / 4.0 | 不需要 |
| poki | 4.2 | 4 | 3.5（A6≥4） | 4.0 | 4.0 | 3.5 | 4.5 / 4.5 | 不需要 |
| ios | 4.3 | 4 | 3.5 | 4.0 | 4.0 | 3.5 | 4.5 / 4.5 | 不需要 |
| wechat | 4.0 | 3.5 | 3.5 | 3.5 | — | 3.0 | 4.5 / 4.5 | 不需要 |
| wechat_ua | 4.2 | 4 | 3.5 | 4.0 | — | 3.5 | 4.5 / 4.5 | 不需要 |
| steam_demo | 4.2 | 4 | 3.5（A6≥4） | 4 | 4 | 3.5 | 4.5 / 4.5 | 不需要 |
| steam_release | 4.5 | 4.2 | 3.5（A3≥4，A6≥4） | 4 | 4.4 | 4 | 4.5 / 4.5 | 需要 |
<!-- END:platform-gates -->

---

## Agent Skills 与一键安装

四个自包含 Agent Skill（每个 `SKILL.md` 精简自包含，自带脚本与模板副本）按「定靶 → 采样 → 打分 → 放行」顺序闭环：

| 顺序 | Skill | 职责 | 什么时候用 | 仓内路径 |
|:---:|---|---|---|---|
| **1** | **`game-playtest-brief`** | 锁定试玩简报：美术先行概念闸门、10 大统一品类替代指标与手感词、七档平台线、五仓去重路由 | 立项定靶、选品类与平台档、过概念闸门 | [`skills/game-playtest-brief/`](skills/game-playtest-brief/) |
| **2** | **`game-playtest-run`** | 三层试玩采集只读证据：真实输入采样、画像与序贯停样、发现台账与盲玩记录 | 采样局记录、截图与遥测快照，校验 `runs.jsonl` | [`skills/game-playtest-run/`](skills/game-playtest-run/) |
| **3** | **`game-playtest-eval`** | 方案 A 十三维与 D11A 六子锚点打分、带引证匿名复评取低、轮次退步告警、advise 排序改进方案与意见、What-If 到门槛路径 | 主评、合并、封顶分析与十节报告 | [`skills/game-playtest-eval/`](skills/game-playtest-eval/) |
| **4** | **`game-playtest-gate`** | 七档平台线、否决项与 Steam S0/S1/S2 证据矩阵放行判断；缺证据记 `untested`，不把未测当通过 | 放行判闸、Steam 送审前检查、阈值变更审计 | [`skills/game-playtest-gate/`](skills/game-playtest-gate/) |

### 双轨一键安装（无需 `git clone`）

#### 轨道 A：`npx skills`（适合已装 Node.js）

```bash
# 查看仓库提供的全部 4 个 Skill
npx skills add chaojijunquan/game-playtest-guide --list

# 安装全部 4 个 Skill
npx skills add chaojijunquan/game-playtest-guide --skill game-playtest-brief --skill game-playtest-run --skill game-playtest-eval --skill game-playtest-gate
```

#### 轨道 B：零 Node 依赖远程一行脚本（Windows / macOS / Linux）

```powershell
# Windows PowerShell
irm https://raw.githubusercontent.com/chaojijunquan/game-playtest-guide/main/scripts/install_skills.ps1 | iex
```

```bash
# macOS / Linux
curl -fsSL https://raw.githubusercontent.com/chaojijunquan/game-playtest-guide/main/scripts/install_skills.sh | bash
```

脚本自动安装到八个全局技能目录：Claude Code（`~/.claude/skills`）、Codex（`~/.codex/skills`）、通用 `~/.agents/skills`、Antigravity（`~/.gemini/config/skills`）、Kimi Code（`~/.kimi-code/skills` 与 `~/.kimi/skills`）、Cursor（`~/.cursor/skills`）、Grok（`~/.grok/skills`）。已克隆仓库时可离线本地安装：`bash scripts/install_skills.sh`（PowerShell 运行 `scripts/install_skills.ps1`），也可把目标目录作为参数覆盖默认八端。

---

## 零依赖 CLI 速查

`tools/playtest_eval_cli.py` 是单文件自包含 CLI（Python 3.9+，**只用标准库**，零第三方依赖；浏览器真跑是可选的 `tools/web_runner/`，不是打分前置条件）。全部 19 个子命令均从仓库根目录运行 `python -B tools/playtest_eval_cli.py <子命令>`：

| 子命令 | 作用 |
| --- | --- |
| `art-gate` | 美术先行概念闸门 A1/A2/A3/A6 校验，以及实机掉色 ≥0.5 复核 |
| `validate` | 校验 `runs.jsonl` 局记录（低帧局排除出计分，只读快照失败则整份失败） |
| `metrics` | 画像指标与 Wilson 95% 区间，可选 SVG 图表 |
| `score` | 方案 A 十三维主评（权重、证据封顶、Bot 4.0 主观维封顶） |
| `pack-review` | 生成匿名复评包（剥掉主评分数与严重级，只留事实与锚点） |
| `merge` | 主评与复评逐维取低合并，默认要求引证（`--require-citations`） |
| `gate` | 七档平台门槛判定，未通过时退出码 2 |
| `whatif` | What-If 封顶告警、批量提分模拟与 `path_to_gate` 最短到门槛路径 |
| `advise` | v1.2 起草改进方案与意见：按分数、发现、视频分卡和平台线生成排好序的 `improvements.json` 与 `advice.md` |
| `tasks` | 由改进清单写出 `tasks/Ixx.md` 施工卡（默认不覆盖已有文件） |
| `report` | 生成固定十节 Markdown 评测报告 |
| `calibration` | 三层真人校准分析（四问 / miniPXI / D11A 逐项）并导出 CSV |
| `guard` | 跨平台可用内存守卫，不足时退出码 3 |
| `sequential` | Wilson 序贯停样检查：可停止退出码 0，须继续退出码 10 |
| `probe` | 静态缺陷与日志探针，可选 `--repo-health` 仓库易碎性扫描 |
| `record` | v1.1 跨平台桌面/窗口录屏（Win `gdigrab` / macOS `avfoundation` / Linux `x11grab`），默认 H.264 `.mp4`，`--dry-run` 只预览命令 |
| `video-probe` | v1.1 单遍 O(1) 内存逐帧取证：通用动态指标 + 打击感候选 + `timeline.csv` / `events.md` / 带帧号 Contact Sheet 拼图 |
| `video-score` | v1.1 生成 M1–M6 通用动态分卡与 E1–E8 打击感分卡、红线草稿及方案 A `evidence_patch` |
| `balance-audit` | v1.6 数值与难度曲线六维审计（B1–B6）、六类病灶诊断与纯标准库 `--svg` 曲线图 |

`score` / `gate` / `report` 均新增可选 `--video <video-score.json>` 回填参数：传入时为 D11A·A4 / D3 / D4 / D12 注入可追溯的视频实测证据（未真人校准仍受主观维 4.0 封顶），不传时与 v1.0 行为及全部 G1–G6 金样例完全一致。

> **版本号对照**：仓库里有三个各自独立的版本号。指南与仓库是 **v1.2**（v1.1 加入视频管线，v1.2 加入 `advise` 改进方案），评分规则是 **v1.2**（`data/playtest-rules.v1.2.json`，方案 A），CLI 的 `-h` 显示 **Toolkit v2.1**，那是打分引擎自己的内部版本。三者不需要相等，复现结果时请同时记下这三个版本号。

核心示例：

```bash
# 自检（金样例对拍，含纯 Bot 4.51 天花板断言）
python -B tools/playtest_eval_cli.py --self-test

# 美术先行概念闸门
python -B tools/playtest_eval_cli.py art-gate templates/art-concept.example.json --require-pass

# 校验局记录并计算画像指标
python -B tools/playtest_eval_cli.py validate runs.jsonl
python -B tools/playtest_eval_cli.py metrics runs.jsonl out/

# Steam 正式发售（S2）判闸：否决台账 --evidence 必带，另附 Steam 证据与同轮真人校准
python -B tools/playtest_eval_cli.py gate metrics.json merged.json \
  --config configs/art-first-steam-release.yaml \
  --steam-evidence steam.json \
  --calibration calibration.json \
  --evidence evidence-veto.json \
  --require-pass

# v1.1 视频管线：录制 → 逐帧取证 → 双分卡 → 回填方案 A
python -B tools/playtest_eval_cli.py record --out rec.mp4 --duration 30 --genre action --dry-run
python -B tools/playtest_eval_cli.py video-probe rec.mp4 --genre action --out-dir output/video-r1
python -B tools/playtest_eval_cli.py video-score output/video-r1/video-probe.json --genre action
python -B tools/playtest_eval_cli.py score metrics.json primary.json --video output/video-r1/video-score.json

# v1.6 数值与难度曲线实测取证：B1–B6 六维分 + 六类病灶 + 纯 SVG 曲线
python -B tools/playtest_eval_cli.py balance-audit runs.jsonl --config configs/genre-action.yaml --svg out/balance.svg --out out/balance-audit.json

# v1.2 改进方案：起草排序好的改进清单 → 施工卡 → 报告第 8 节
python -B tools/playtest_eval_cli.py advise metrics.json merged.json advice/ \
  --config configs/art-first-internal.yaml --evidence evidence.json --findings findings.json \
  --video output/video-r1/video-score.json --genre action
python -B tools/playtest_eval_cli.py tasks advice/improvements.json tasks/
python -B tools/playtest_eval_cli.py report metrics.json primary.json merged.json gate.json report.md \
  --findings findings.json --improvements advice/improvements.json
```

`--evidence` 否决台账的字段形状见 [`templates/evidence.example.json`](templates/evidence.example.json)：`veto` 节逐项登记否决键的布尔结果，`metrics` 节带 `value` / `reference` / `reason` 三字段引证。注意按平台拆开 `--config`（`configs/art-first*.yaml` 共八份），不要用一条默认命令把七档都跑成同一档。

---

## 诚实边界声明

1. **阈值是工程基线**：文中【官方】平台事实为 2026-11-30 快照，平台页面会变化，以各平台现行官方文档为准；【行业经验】仅作校准参考；【本项目建议】允许按项目覆写，但须在 `gate.change_log` 记录审批人与理由。
2. **机器证不了好玩**：机器只能证明「技术可玩」与「未命中已知可复算体验硬伤」，**证明不了「好玩」**；主观四维（D3 / D10 / D11A / D11B）纯 Bot 封顶 4.0，乐趣结论与正式发布放行必须具备同轮真人校准证据。未测写成通过，就是假绿。
3. **样例与画面来源**：样例游戏「萤火回廊」与本仓全部视觉产物均由本仓单一程序化引擎本地渲染，零商业游戏录屏；其中交互场景与 10 张 GIF 经前 30 帧双跑逐字节确定性校验，26 张 2× 静态图解 PNG 与双主题实验室截图经断网、零报错与像素级视觉一致性校验；不要把演示帧当成某一款已上市作品的证据。
4. **miniPXI 引用边界**：miniPXI（Haider et al., CHI PLAY 2022）仅列出 11 个构念名与 `-3..+3` 档位并链接官方量表页面 <https://playerexperienceinventory.org/>，不内嵌原文题面。
5. **双内核一致性**：交互实验室纯 JS 算分内核与 Python CLI 通过 G1–G6 金样例逐项对拍；未覆盖的边缘情况以 CLI 引擎（`tools/playtest_eval_cli.py --self-test`）为准。

---

## 本地重新生成与全仓门禁

```bash
python -B source-notes/build_lab_data.py        # 重建实验室数据（样例局记录与金样例）
python -B source-notes/gen_guide_tables.py      # 从规则 JSON 回填 README 与指南的单源表
python -B source-notes/render_diagrams.py       # 渲染浅/深双主题全部图解 PNG
python -B source-notes/record_gifs.py           # 录制 9 张画廊 GIF、Hero GIF 与实验室截图
python -B source-notes/lab_selftest.py          # 实验室 JS 内核与 CLI 的 G1–G6 金样例对拍
python -B tools/playtest_eval_cli.py --self-test  # CLI 自包含自检
python -B source-notes/verify_repo.py           # 全仓门禁：编码 / 死链 / 规则一致 / 视觉资产
```

可选的浏览器真跑套件（Node 18+）：`npm ci && npm run browsers && npm run test:web`，会真实录制一段 mp4 并校验，详见 [`tools/web_runner/README.md`](tools/web_runner/README.md)。打分与判闸不依赖它。

其中 `gen_guide_tables.py` 同时负责校验：加 `--check` 时若 `README.md` 或 `游戏试玩评测指南.md` 中的单源表与规则 JSON 不一致即非零退出，防止手抄漂移。

---

## License

[MIT License](LICENSE)
