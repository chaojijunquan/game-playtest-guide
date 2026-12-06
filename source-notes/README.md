# 源规则快照与离线渲染管线（`source-notes/`）

本目录存放规则真源快照、对拍金样例、离线渲染脚本与仓库门禁工具，用于支撑全仓可复算、可复现的文档、实验室与视觉资产。

## 一、脱敏规则包快照（2026-11-30）

- [`rule-pack-2026-11-30/`](rule-pack-2026-11-30/)：当日规则包的 16 份脱敏文件（7 份配置与 9 份规则文档，已去掉外层时间戳目录）。
- 脱敏与隐私口径：
  - 保留全部评分条款、权重、阈值、公式、锚点与官方平台文档链接，并标明 2026-11-30 快照；
  - 整节删除只适用于特定主体的收款账号、税表与税务机关核对清单；内部路径改为仓内相对路径，内部项目名改为示例名；
  - 带时分的审批时间统一改为 `v1.2 基线阈值（调整须在 gate.change_log 记录审批人与理由）`；
  - 脱敏扫描由 [`verify_repo.py`](verify_repo.py) 内置通用结构正则自动执行，外部私密词表通过 `--privacy-list <path>` 按需传入，严禁入仓。

## 二、对拍金样例与脚本工具清单

| 路径 | 用途 |
|---|---|
| [`fixtures/`](fixtures/) | `G1–G6` 核心算分与 `F1–F6` 流程金样例（JS 与 Python 零误差对拍） |
| [`build_lab_data.py`](build_lab_data.py) | 从规则单一真源生成并校验 [`../demo/engine/rules_data.js`](../demo/engine/rules_data.js) |
| [`gen_guide_tables.py`](gen_guide_tables.py) | 从规则真源生成《游戏试玩评测指南》标准数值表 |
| [`run_core_fixtures.js`](run_core_fixtures.js) | Node 端离线运行 14 组 JS 核心/美术/Steam/流程对拍校验 |
| [`core_harness.html`](core_harness.html) | 浏览器无网环境下的 JS 内核对拍基座 |
| [`lab_selftest.py`](lab_selftest.py) | [`../demo/playtest-lab.html`](../demo/playtest-lab.html) 全量离线 Playwright 自测（双主题、8 页签、3 宽度、58 深链与确定性哈希） |
| [`scenes.html`](scenes.html) | 9 个确定性 GIF 场景舞台（`record=1` 下同步步进，零网络资源） |
| [`record_gifs.py`](record_gifs.py) | 离线录制 9 张确定性 GIF 与双主题实验室截图，含断网/零报错/字体预检/体积阶梯/前 30 帧确定性校验 |
| [`diagrams.html`](diagrams.html) | 数据驱动双主题高清信息图源码（直接读取 `rules_data.js`） |
| [`render_diagrams.py`](render_diagrams.py) | 离线渲染 24 张双主题 2× 图解 PNG（12 组 × 浅/深，宽 ≥ 1800px，≤ 250 KB） |
| [`verify_repo.py`](verify_repo.py) | 全仓 9 道发布门禁（编码、隐私、Skills、规则一致、文档同步、Python 自测、Pages、链接、视觉资产与预算） |

## 三、视觉资产产出汇总（`images/`）

- **9 张确定性 GIF**（[`images/gif00-hero-playtest-lab.gif`](../images/gif00-hero-playtest-lab.gif) … [`images/gif08-steam-st-readiness.gif`](../images/gif08-steam-st-readiness.gif)）：`gif00` 预算 ≤ 3 MB，其余 8 项 ≤ 1.5 MB；
- **双主题实验室全页截图**（[`images/lab-screenshot.png`](../images/lab-screenshot.png) 与 [`images/lab-screenshot-light.png`](../images/lab-screenshot-light.png)）：共 2 幅（深/浅各一，单幅 ≤ 450 KB）；
- **24 张双主题 2× 图解 PNG**（`images/diagrams/light/` 与 `images/diagrams/dark/` 各 12 张图解，`fig01-four-repo-ecosystem.png` … `fig12-human-calibration-layers.png`）。

## 四、常用复现命令

```bash
python -B source-notes/build_lab_data.py --check
node source-notes/run_core_fixtures.js
python -B source-notes/lab_selftest.py
python -B source-notes/render_diagrams.py
python -B source-notes/record_gifs.py
python -B source-notes/record_gifs.py --check-determinism --check-budget
python -B source-notes/verify_repo.py --source-zip <rule-pack.zip> --privacy-list <local-privacy-blocklist.json>
```
