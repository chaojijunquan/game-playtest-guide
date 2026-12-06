# Steam 评测档字段规格（给「前端开发」，2026-11-30）

- 编写：「市场发行」。依据：现行统一标准 `configs/` 第 5.1、5.2、13 节（下文「§13.x」都指该文件）。
- 用途：前端录入、展示和判定 Steam 评测档（S1 Demo / S2 正式发售或 EA）。工具包目前没有 `art-first-steam*.yaml`，本规格可作为配置和证据文件的字段约定。
- **阈值全部可配置**。默认值：S1 加权总分 **4.2**、S2 **4.5**，为【「制作人 / 项目负责人（Owner）」2026-11-30 定稿】；真人人数 ST5 ≥3、ST6 ≥4、Demo ≥3，首发平台 Windows 64 位，首发语言英文 + 简体中文，也为【「制作人 / 项目负责人（Owner）」2026-11-30 定稿】（v1.2 基线阈值（调整须在 gate.change_log 记录审批人与理由） 修订）；其余底线默认值为【本项目建议】。改默认值须「制作人 / 项目负责人（Owner）」批准，并记录 `approved_by` 和 `reason`。
- 🆕 修订三（v1.2 基线阈值（调整须在 gate.change_log 记录审批人与理由））：新增 `content_survey.has_mature_content`；写明单项结果枚举（5 种，只有 fail、untested 拦截）；注明 S0 暂不单独成档。「前端开发」已实现修订二，提交 `16e1e79`（工具包本地仓库，未推送）。
- **S0 暂不单独成档**：`profile.stage` 现阶段只用 `"S1"`、`"S2"`。下文标「S0」的必填项（AI 披露、内容调查、商店素材、相关否决项）一律并入 S1、S2 检查；等有游戏准备开商店页时再单独做 S0 档。
- 🆕 修订二（v1.2 基线阈值（调整须在 gate.change_log 记录审批人与理由），按「前端开发」c549712 反馈）：补全 `gate.dimension_targets` 数字（S2 D1/D5/D7/D9 ≥4.5）；新增 ST 适用矩阵；`steam_overlay_ok` 两档必填、S1 false 警告 + 必填 `steam_overlay_note`、S2 false 判 fail；新增 `gate.human_calibration_min_reviewers`=3、`content_survey.*`、`store_assets.library_hero.safe_area_ok`、`input.gamepad_text_input_ok`（替换 `text_input_controller_ok`）、`build.clean_install_win64_ok`；JSON 示例补足 3 条真人校准记录。
- 🆕 修订（v1.2 基线阈值（调整须在 gate.change_log 记录审批人与理由） 后）：`st5_min_testers` 5→3、`st6_min_testers` 8→4、新增 `st7_min_testers`=3、`required_platforms`、`required_languages`、`build.platforms[]`、`build.steam_overlay_ok`；JSON 示例已同步并校验。
- 方案 A 权重不变：美术 38 / 玩法 30 / 体验技术 32。分数为 0～5 分制。

## 0. 通用约定（所有字段适用）

| 约定 | 规则 |
|---|---|
| 分数类型 | `number`，取值 0～5，保留 1 位小数；`null` = **未测** |
| 未测 | 用 `null`（布尔检查项也用 `null`）。**未测不记 0**，也不参与加权平均；任一**必填**项未测，判定结果只能是 `untested`（不放行），不能是 `pass` |
| 布尔检查项 | 正向项（如 `menu_exit_ok`）`true` 才算过；否决项（`veto.*`）`true` = 命中，`false` = 已查且无问题，`null` = 未测 |
| 判定结果枚举 | `pass` / `fail` / `untested` |
| 证据等级 | `E0`～`E3`（E3 实测量化最高 5；E2 可核对人工证据最高 4.5；E1 单次观察最高 3.5；E0 不给分），见统一标准 §2.2 |
| 评分者 | `rater`: `bot` / `human` / `owner`（「制作人 / 项目负责人（Owner）」本人） |
| 路径 | 字符串，本地测试机的绝对路径 |
| 时间 | ISO 8601，带时区（如 `2026-11-30T00:00:00Z`） |

## 1. 档案与阈值配置 `profile` / `gate`

| key | 类型 | 取值 / 单位 | 必填 | 默认值 | 对应条目 |
|---|---|---|---|---|---|
| `profile.platform` | string | 固定 `"steam"` | 是 | — | §13 |
| `profile.stage` | string | 现阶段只用 `"S1"` / `"S2"`（`"S0"` 预留，暂不单独成档，修订三） | 是 | — | §13.1 第 3 条 |
| `profile.is_early_access` | bool | S2 时有效 | S2 必填 | `false` | §13.4 第 7 条 |
| `profile.weights_scheme` | string | 固定 `"A"` | 是 | `"A"` | §4 |
| `gate.weighted_min.S1` | number | 0～5 | 是 | **4.2** | §13.4【定稿】 |
| `gate.weighted_min.S2` | number | 0～5 | 是 | **4.5** | §13.4【定稿】 |
| `gate.weighted_min_source` | string | 来源说明 | 是 | `"owner_final_2026-11-30"` | §11 第 5 条 |
| `gate.d11a_min` | object | `{S1, S2}` | 是 | `{4.0, 4.2}` | §13.4（建议） |
| `gate.a_sub_min` | object | `{S1:{all:3.5,A6:4.0}, S2:{all:3.5,A3:4.0,A6:4.0}}` | 是 | 同左 | §13.4（建议） |
| `gate.d3_min` | object | `{S1, S2}` | 是 | `{4.0, 4.0}` | §13.4 |
| `gate.gameplay_group_min` | object | `{S1, S2}` | 是 | `{4.0, 4.4}` | §13.4 |
| `gate.all_dims_min` | object | `{S1, S2}` | 是 | `{3.5, 4.0}` | §13.4 |
| `gate.d12_d2_min` | object | `{S1, S2}` | 是 | `{4.5, 4.5}` | §13.4 |
| `gate.dimension_targets` | object | 每维 `{S1, S2}` 最低分 | 是 | 见下表（与统一标准 §5.2、§13.5 逐项一致）【本项目建议】 | §5.2、§13.5 |
| `gate.require_human_5h_for_S2` | bool | — | 是 | **`true`**（定稿硬性条件，不建议做成可关） | §13.4、ST5 |
| `gate.st5_min_testers` | int | 人 | 是 | **3**【「制作人 / 项目负责人（Owner）」2026-11-30 定稿】 | ST5 |
| `gate.st5_min_median_h` | number | 小时 | 是 | 4.5 | ST5 |
| `gate.st6_min_testers` | int | 人 | 是 | **4**【「制作人 / 项目负责人（Owner）」2026-11-30 定稿】 | ST6 |
| `gate.st6_min_rate` | number | 0～1 | 是 | 0.70（4 人即至少 3 人愿意继续） | ST6 |
| `gate.st7_min_testers` | int | 人 | 是 | **3**【「制作人 / 项目负责人（Owner）」2026-11-30 定稿】 | ST7 |
| `gate.required_platforms` | string[] | 平台代码，首发只允许 `"windows_x64"` | 是 | `["windows_x64"]`【「制作人 / 项目负责人（Owner）」2026-11-30 定稿】 | §13.8、F19 |
| `gate.required_languages` | string[] | Steam 语言代码 | 是 | `["english","schinese"]`【「制作人 / 项目负责人（Owner）」2026-11-30 定稿】 | ST9 |
| `gate.human_calibration_min_reviewers` | int | 人 | 是 | **3**（不同真人，同一轮；或有「制作人 / 项目负责人（Owner）」本人一条记录即可） | 统一标准 §2「Bot 封顶」、§13.4 |
| `gate.change_log[]` | array | `{field, old, new, approved_by, reason, at}` | 改阈值时必填 | `[]` | §11 |


**`gate.dimension_targets` 默认值**（🆕 v1.2 基线阈值（调整须在 gate.change_log 记录审批人与理由） 补全；之前只写「见 §13.5 表」，没列数字）【本项目建议】

| 维度 | S1 | S2 |
|---|---|---|
| D11A | ≥4.0 | ≥4.2 |
| D3 | ≥4.0 | ≥4.0 |
| D1 | ≥4.0 | ≥4.5 |
| D5 | ≥4.0 | ≥4.5 |
| D6 | ≥3.5 | ≥4.0 |
| D7 | ≥4.0 | ≥4.5 |
| D8 | ≥3.5 | ≥4.0 |
| D9 | ≥4.0 | ≥4.5 |
| D12 | ≥4.5 | ≥4.5 |
| D2 | ≥4.5 | ≥4.5 |
| D10 | ≥3.5 | ≥4.0 |
| D4 | ≥4.0 | ≥4.0 |
| D11B | ≥3.5 | ≥4.0 |

注意：`all_dims_min.S2`=4.0 是**全维底线**，不是 D1、D5 的目标；D1、D5、D7、D9 在 S2 都是 **≥4.5**。判定时每维取 `max(all_dims_min, dimension_targets[D])`。

## 2. 维度分 `dimensions`

键名：`D1` `D2` `D3` `D4` `D5` `D6` `D7` `D8` `D9` `D10` `D11A` `D11B` `D12`。每个维度是一个对象：

| key | 类型 | 取值 | 必填 | 说明 / 对应 |
|---|---|---|---|---|
| `dimensions.<D>.score` | number \| null | 0～5；null = 未测 | 是 | §2 |
| `dimensions.<D>.evidence_level` | string | `E0`～`E3` | 是 | §2.2 证据封顶 |
| `dimensions.<D>.rater` | string | `bot` / `human` / `owner` | 是 | — |
| `dimensions.<D>.reference` | string | 引用（日志、截图、录像路径） | 是 | §2 |
| `dimensions.<D>.reason` | string | 打分理由 | 是 | — |
| `dimensions.<D>.not_applicable` | bool | 类型档案预先声明不适用 | 否 | 不适用的维度按比例重分配权重 |
| `dimensions.D11A.subanchors.A1`～`A6` | object | 同上结构（score / evidence_level / reference / reason） | 是 | 子项权重 20/20/20/15/10/15 |
| `dimensions.D11A.subanchors.A6.capsule_small_120x45_legible` | bool \| null | 小胶囊缩到 120×45 仍能认出 Logo | 是 | §13.5、§13.7 |
| `dimensions.D11A.subanchors.A3.checked_resolutions` | string[] | 至少 `["1920x1080","1280x800"]` | 是 | §13.5 |

**前端校验规则**
- 主观维 `D3`、`D10`、`D11A`、`D11B`：`rater="bot"` 时 `score` 最大值 **4**，超过 4 要拒绝保存。高于 4 必须有 `human_calibration`（见下）。
- 权重（方案 A，写死，不让改）：D11A 30、D3 8、D1 6、D5 6、D6 6、D7 5、D8 4、D9 3、D12 10、D2 6、D10 6、D4 5、D11B 5。
- 加权总分 = Σ(分数 × 权重) / Σ(已测且适用维度的权重)。**只要有必填维度未测，界面显示「未测，不放行」，不显示「通过」**。
- 提示文案（S2 页面常驻）：「主观维合计 49%、Bot 最高给 4 分，纯 Bot 加权分上限约 4.51；4.5 实际必须靠真人评分校准才能达到。」

`human_calibration`（D11A 高于 4，或 S2 必填）：

| key | 类型 | 取值 | 必填 | 对应 |
|---|---|---|---|---|
| `human_calibration.records[]` | array | 每人一条 | S2 必填 | §2.2、§13.4 |
| `…records[].reviewer` | string | 评者代号 | 是 | — |
| `…records[].reviewer_type` | string | `owner` / `human` | 是 | 本人或 ≥3 位不同真人 |
| `…records[].round` | string | 评测轮次 | 是 | 须同一轮 |
| `…records[].A1`～`A6` | number | 1～5 | 是 | 逐项打分 |
| `…records[].evidence` / `reason` | string | — | 是 | — |
| `human_calibration.valid` | bool（计算） | 有 `reviewer_type="owner"` 的记录，或同一 `round` 里 `reviewer` 不重复的 `human` 记录 ≥ `gate.human_calibration_min_reviewers`（默认 3） | 计算 | — |

### 适用矩阵（ST1～ST12 按档判定）🆕 v1.2 基线阈值（调整须在 gate.change_log 记录审批人与理由）

不适用的检查项不显示「未测」，也不进 `blocking_reasons`。

| 档 | ST1 | ST2 | ST3 | ST4 | ST5 | ST6 | ST7 | ST8 | ST9 | ST10 | ST11 | ST12 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| S1 | ✅ | ✅ | ✅ | ✅（键鼠） | — | — | ✅ | ✅ | ✅ | ✅ | ✅ | — |
| S2 | ✅ | ✅ | ✅ | ✅（键鼠 + 手柄） | ✅ | ✅ | — | ✅ | ✅ | ✅ | ✅ | ✅ |

对应统一标准 §13.9「适用档矩阵」。所以：`demo.*` 只在 S1 必填；`playtest_5h`、`retention_2h`、`build.local_save_ok`、`build.steam_cloud_*` 只在 S2 必填。


## 3. Steam 证据 `evidence.steam`

### 3.1 真人 5 小时试玩证据 `playtest_5h`（ST5，**S2 硬性条件**【定稿】）

| key | 类型 | 取值 / 单位 | 必填 | 对应 |
|---|---|---|---|---|
| `playtest_5h.testers[]` | array | 每位真人一条 | S2 是 | ST5 |
| `…testers[].tester_id` | string | 匿名代号 | 是 | — |
| `…testers[].hours_played` | number | 小时，保留 1 位小数 | 是 | 需 ≥5 或 `finished=true` |
| `…testers[].finished` | bool | 是否通关 | 是 | — |
| `…testers[].last_new_content_at_h` | number | 小时：最后一次遇到新内容或新目标的时间点 | 是 | ST5 中位 ≥4.5 |
| `…testers[].recording_path` | string | 录屏路径 | 是 | 证据 |
| `…testers[].log_path` | string | 游玩日志路径 | 是 | 证据 |
| `…testers[].build_id` | string | 构建版本 | 是 | 须与送审构建一致 |
| `…testers[].wants_to_continue` | bool | 结束时是否还想玩 | 否 | D10 参考 |
| `playtest_5h.tester_count`（计算） | int | 有效人数 | 计算 | 默认要求 **≥3**【「制作人 / 项目负责人（Owner）」2026-11-30 定稿】（可配置 `gate.st5_min_testers`）；只计玩满 5 小时或通关的人 |
| `playtest_5h.median_last_new_content_h`（计算） | number | 小时 | 计算 | 默认要求 ≥4.5（可配置 `gate.st5_min_median_h`） |
| `playtest_5h.status`（计算） | enum | pass / fail / untested | 计算 | 人数或字段不全 = untested |

### 3.2 前 2 小时留存证据 `retention_2h`（ST6，S2）

| key | 类型 | 取值 / 单位 | 必填 | 对应 |
|---|---|---|---|---|
| `retention_2h.testers[]` | array | 每人一条 | S2 是 | ST6 |
| `…testers[].tester_id` | string | — | 是 | — |
| `…testers[].continue_at_2h` | bool | 2 小时节点是否愿意继续玩 | 是 | — |
| `…testers[].softlock` | bool | 前 2 小时是否卡关或软锁 | 是 | 否决 15 |
| `…testers[].save_loss` | bool | 是否丢存档 | 是 | 否决 15 |
| `…testers[].recording_path` | string | — | 是 | — |
| `retention_2h.tester_count`（计算） | int | — | 计算 | 默认 **≥4**【「制作人 / 项目负责人（Owner）」2026-11-30 定稿】（`gate.st6_min_testers`） |
| `retention_2h.continue_rate`（计算） | number | 0～1 | 计算 | 默认 ≥0.70（`gate.st6_min_rate`） |
| `retention_2h.status`（计算） | enum | — | 计算 | 任一 softlock / save_loss = fail |

### 3.3 Demo 检查 `demo`（S1）

| key | 类型 | 取值 / 单位 | 必填 | 对应 |
|---|---|---|---|---|
| `demo.is_free` | bool \| null | 必须 true | S1 是 | F13、否决 12 |
| `demo.has_iap` | bool \| null | 必须 false | S1 是 | F13、否决 12 |
| `demo.has_ads` | bool \| null | 必须 false | S1 是 | F13、F14、否决 12 |
| `demo.asks_for_review` | bool \| null | 必须 false | S1 是 | F13、否决 12 |
| `demo.capsule_marked_demo` | bool \| null | 胶囊和库资产标明 Demo | S1 是 | §13.10 |
| `demo.is_part_of_full_game` | bool \| null | 是正式版的一段，不是已发售游戏的序章或缩短版 | S1 是 | F15 |
| `demo.median_playtime_min` | number \| null | 分钟，真人中位 | S1 是 | ST7，默认 30～60（`gate.st7_range_min`） |
| `demo.tester_count` | int | — | S1 是 | 默认 **≥3**【「制作人 / 项目负责人（Owner）」2026-11-30 定稿】（`gate.st7_min_testers`） |
| `demo.ends_with_hook` | bool \| null | 结尾有正式版钩子 | S1 是 | ST7、D10 |

### 3.4 AI 内容披露 `ai_disclosure`（ST10，S0 起必填）

| key | 类型 | 取值 | 必填 | 对应 |
|---|---|---|---|---|
| `ai_disclosure.uses_pregenerated_ai` | bool \| null | 游戏或商店素材是否含 AI 生成的美术、声音、文本、本地化 | 是 | F6 |
| `ai_disclosure.survey_pregenerated_checked` | bool \| null | 内容调查已勾「预先生成」 | `uses_pregenerated_ai=true` 时必填 | F6、否决 7 |
| `ai_disclosure.survey_description` | string | 问卷里写的用途说明（英文） | 同上 | F6 |
| `ai_disclosure.uses_live_generated_ai` | bool \| null | 运行时是否生成 AI 内容 | 是 | F6 |
| `ai_disclosure.guardrails_description` | string | 防护措施说明 | `uses_live_generated_ai=true` 时必填 | F6、否决 7 |
| `ai_disclosure.ledger_path` | string | AI 使用台账路径（工具、提示词、人工修改） | 是 | §13.8 |
| `ai_disclosure.ledger_matches_survey` | bool \| null | 台账与问卷逐项一致 | 是 | ST10 |
| `ai_disclosure.watermark_or_prompt_residue` | bool \| null | 是否有 AI 水印或提示词残留 | 是 | 否决 3 |
| `ai_disclosure.rights_cleared` | bool \| null | 所有素材有权使用（含参考图） | 是 | 否决 13 |

### 3.4b 内容调查 `content_survey`（ST10，S0 起必填）🆕 v1.2 基线阈值（调整须在 gate.change_log 记录审批人与理由）

| key | 类型 | 取值 / 单位 | 必填 | 判定规则 | 对应 |
|---|---|---|---|---|---|
| `content_survey.general_done` | bool \| null | 第 1 部分「一般内容」已填完 | S0、S1、S2 | `null` = 未测、不放行；`false` → fail | ST10、F6 |
| `content_survey.mature_done` | bool \| null | 第 2 部分「成人内容」已如实填写：构建里所有成人或暴力内容都申报（含玩家碰不到的） | S0、S1、S2 | 同上 | ST10、F6、F14 |
| `content_survey.has_mature_content` | bool \| null | 构建里有没有成人或暴力内容（含玩家碰不到的） | S0、S1、S2 | `null` = 未测、不放行；`true` 时 `mature_done` 须为 true 且 `reviewer_access_path` 非空，否则 fail；`false` 时 `reviewer_access_path` 可为空 | ST10、F6、F14 |
| `content_survey.reviewer_access_path` | string \| null | 写给审核员的「如何到达这些内容」说明 | `has_mature_content=true` 时必填 | 见上一行 | ST10 |

AI 部分（第 3 部分）仍用 3.4 节 `ai_disclosure`。

### 3.5 商店素材 `store_assets`（ST8，S0 起必填）

每个素材一个对象：`{present: bool|null, width: int, height: int, text_violation: bool|null, pg13_ok: bool|null, path: string}`。

| key | 规格要求（px） | 必填 | 额外检查 | 对应 |
|---|---|---|---|---|
| `store_assets.header_capsule` | 920×430 | 是 | 只有美术 + 游戏名 | F7、F8 |
| `store_assets.small_capsule` | 462×174 | 是 | 120×45 下 Logo 可读 | F7 |
| `store_assets.main_capsule` | 1232×706 | 是 | 同上规则 | F7 |
| `store_assets.vertical_capsule` | 748×896 | 是 | 同上规则 | F7 |
| `store_assets.page_background` | 1438×810 | 否 | — | F7 |
| `store_assets.library_capsule` | 600×900 | 是 | 含 Logo，只许副标题 | F9 |
| `store_assets.library_header` | 920×430 | 是 | — | F9 |
| `store_assets.library_hero` | 3840×1240 | 是 | **不能有任何文字**；主体在中心 860×380 安全区；另加字段 `library_hero.safe_area_ok`（bool \| null，S0、S1、S2 必填，`null` = 未测、不放行，`false` → fail，ST8） | F9 |
| `store_assets.library_logo` | 宽 1280 和/或高 720，透明 PNG | 是 | `has_alpha: bool` 须 true | F9 |
| `store_assets.screenshots.count` | int | 是 | ≥5 | F7 |
| `store_assets.screenshots.min_width` / `min_height` | int | 是 | ≥1920 / ≥1080，16:9 | F7 |
| `store_assets.screenshots.all_gameplay` | bool \| null | 是 | 全是实机画面 | F7、否决 9 |
| `store_assets.screenshots.all_ages_count` | int | 是 | 建议 ≥4 | F7 |
| `store_assets.trailer.present` | bool \| null | 是 | ≥1 个 | F10 |
| `store_assets.trailer.gameplay_first` | bool \| null | 是 | 第一个是实机玩法 | F10、否决 9 |
| `store_assets.trailer.width` / `height` / `fps` / `bitrate_kbps` / `container` / `audio_khz` | int / string | 是 | ≤1920×1080；fps ∈ {30, 29.97, 60, 59.94}；≥5000；mov / wmv / mp4；44.1 或 48 | F10 |
| `store_assets.tags_count` | int | 是 | ≥5（建议 20） | F17 |
| `store_assets.english_text_filled` | bool \| null | 是 | 英文描述已填 | F20 |
| `store_assets.description_matches_build` | bool \| null | 是 | 描述、截图、预告片与构建一致 | F11、否决 10 |

**计算**：任一 `text_violation=true` 或 `pg13_ok=false` → 否决 8 命中；尺寸不符 → ST8 fail。

### 3.6 构建：启动、崩溃、菜单退出 `build`（ST1、ST2、ST11、ST12）

| key | 类型 | 取值 / 单位 | 必填 | 对应 |
|---|---|---|---|---|
| `build.build_id` | string | — | 是 | — |
| `build.clean_install_runs` | int | 干净安装→启动→玩 ≥5 分钟→菜单退出的次数 | 是 | ST1，默认要求 ≥10 |
| `build.crash_count` | int | 次 | 是 | 必须 0 |
| `build.error_count` | int | 正常负载报错数 | 是 | 必须 0；否决 1 |
| `build.launched_via_steam_5min` | bool \| null | 经 Steam 客户端启动玩满 5 分钟 | 是 | F11 |
| `build.menu_exit_ok` | bool \| null | 菜单退出不崩溃 | 是 | F11、否决 11 |
| `build.third_party_installer` | bool \| null | 是否弹第三方安装器 | 是 | 须 false；否决 11 |
| `build.redistributables_ok` | bool \| null | 运行库已勾选 | 是 | F11 |
| `build.min_spec` | string | 声明的最低配置 | 是 | ST11 |
| `build.min_spec_fps_avg_1080p` | number | FPS | 是 | 默认 ≥60 |
| `build.min_spec_p95_frame_ms` | number | 毫秒 | 是 | 默认 ≤20 |
| `build.platforms[]` | string[] | 平台代码：`windows_x64` / `macos` / `linux` | 是 | 首发须恰好等于 `gate.required_platforms`（`["windows_x64"]`）；多勾或少勾都判 fail【「制作人 / 项目负责人（Owner）」2026-11-30 定稿】；勾了的平台必须有可用构建（F19） |
| `build.languages_listed[]` / `languages_in_build[]` | string[] | 语言代码 | 是 | 列出的必须都在构建里；且必须包含 `gate.required_languages`（english、schinese）【「制作人 / 项目负责人（Owner）」2026-11-30 定稿】；ST9 |
| `build.steam_overlay_ok` | bool \| null | 构建内能打开 Steam 覆盖层（Shift+Tab） | S1、S2 都必填；所有构建（网页封装和原生引擎）都要填 | ST1：【本项目建议】 `null` = 未测、不放行；S1 为 `false` → `warning`（不拦截，但 `steam_overlay_note` 必须非空，否则判 fail）；S2 为 `false` → `fail`。依据：Valve 没把覆盖层列为审核硬性要求，但成就提示、好友邀请、截图都依赖它。网页封装默认不支持，见统一标准 §13.12 第 5 条 |
| `build.steam_overlay_note` | string \| null | 打不开的原因或绕过办法（如 Electron 加 `--in-process-gpu`、steamworks.js `electronEnableSteamOverlay()`） | `steam_overlay_ok=false` 时必填 | ST1 |
| `build.clean_install_win64_ok` | bool \| null | Windows 64 位干净机器经 Steam 客户端安装 → 启动 → 菜单退出通过 | S1、S2 都必填 | ST1、否决 11；首发只有 Win64，多平台逐个安装字段暂不需要，以后加平台再加 `clean_install_<平台>_ok` |
| `build.local_save_ok` | bool \| null | 强退不丢进度 | 是 | ST12 |
| `build.steam_cloud_declared` / `steam_cloud_sync_ok` | bool \| null | 声明云存档时两机同步 | 声明时必填 | ST12 |

### 3.7 输入、手柄与 Steam Deck `input`（ST3、ST4）

| key | 类型 | 取值 / 单位 | 必填 | 对应 |
|---|---|---|---|---|
| `input.kbm_full` | bool \| null | 键鼠全程可玩 | S1、S2 是 | ST4、否决 14 |
| `input.kbm_rebinding` | bool \| null | 可改键 | S1、S2 是 | ST4 |
| `input.controller_full` | bool \| null | 手柄全程可玩 | S2 是（S1 选填） | ST4、否决 14 |
| `input.controller_default_config_all_content` | bool \| null | 默认配置能访问全部内容 | S2 是 | F19 |
| `input.glyphs_match_device` | bool \| null | 按键图标随设备切换 | S2 是 | F19 |
| `input.gamepad_text_input_ok` | bool \| `"n/a"` \| null | 手柄能完成游戏内文字输入（调出 Steam 屏幕键盘或自带键盘）；游戏没有文字输入填 `"n/a"` | S2 必填（S1 选填） | ST4、F19；`null` = 未测、不放行；`false` → fail；`"n/a"` 视为通过。🆕 替换原 `input.text_input_controller_ok` |
| `input.deck.declared` | bool | 是否声明 Deck 支持 | 是 | — |
| `input.deck.fps_800p` | number \| null | FPS，默认设置 | `declared=true` 时必填 | F19，≥30 |
| `input.deck.min_text_px_1280x800` | number \| null | 像素 | 是 | ST3：官方底线 ≥9，默认要求 ≥12 |
| `input.deck.no_unsupported_warning` | bool \| null | 不弹「不支持此设备」 | `declared=true` 时必填 | F19 |

## 4. 一票否决 `veto`（全部为 bool \| null；true = 命中；null = 未测）

| key | 条目 | 适用档 |
|---|---|---|
| `veto.v01_error_or_crash` | 正常负载报错或崩溃（含启动、退出） | S1、S2 |
| `veto.v02_lookalike_majority` | 「一眼像」票数过半 | S0、S1、S2 |
| `veto.v03_ai_watermark_or_garbled_text` | AI 水印、提示词残留、乱码（含胶囊、截图、预告片） | S0、S1、S2 |
| `veto.v04_chinese_only_ui` | 只有中文界面 | S1、S2 |
| `veto.v05_d11a_below_floor_or_core_untested` | D11A 低于本档底线或核心维未测（可计算） | S1、S2 |
| `veto.v06_active_p0_or_blocking_bug` | 活跃 P0 或 `blocking: true` 的 B | S1、S2 |
| `veto.v07_ai_disclosure_missing_or_false` | AI 内容未披露或不实；实时生成无防护说明 | S0、S1、S2 |
| `veto.v08_capsule_disallowed_content` | 胶囊 / 库资产含不允许文字或非 PG-13 | S0、S1、S2 |
| `veto.v09_screenshots_or_trailer_invalid` | 截图 <5 或非实机；无实机预告片 | S0、S1、S2 |
| `veto.v10_store_build_mismatch` | 商店页功能、语言与构建不符 | S1、S2 |
| `veto.v11_install_launch_exit_fail` | 干净安装不能启动、要第三方安装器、缺运行库、不能菜单退出 | S1、S2 |
| `veto.v12_review_prompt_ads_paid_demo` | 游戏内求评测、广告变现、Demo 收费或有内购、内购不走 Steam 钱包 | S1、S2 |
| `veto.v13_blockchain_or_unlicensed_assets` | 区块链 / NFT 或无权素材 | S0、S1、S2 |
| `veto.v14_input_incomplete` | 键鼠不完整（S1、S2）；S2 手柄不完整或虚假声明 | S1、S2 |
| `veto.v15_first_2h_softlock_or_retention_fail` | S2 前 2 小时卡关、软锁、丢档或 ST6 不达标 | S2 |

对应统一标准 §6（第 1～6 条）和 §13.6（第 7～15 条）。**适用档内任一否决项为 `null`，结果为 `untested`、不放行；任一为 `true`，结果为 `fail`。**

## 5. 判定输出 `result`（只读，前端计算）

| key | 类型 | 说明 |
|---|---|---|
| `result.weighted_score` | number \| null | 方案 A 加权总分；必填维度有未测时显示数值但标「不完整」 |
| `result.group_scores` | object | `{art, gameplay, experience_tech}` |
| `result.bot_only_ceiling` | number | 固定显示 4.51，作提示 |
| `result.checks[]` | array | 每条 `{id, label, status, detail, section}`；`status` 枚举见下 |
| `result.status` | enum | 有 fail → `fail`；否则有 untested → `untested`；否则 `pass`（warning、not_applicable 不影响） |
| `result.blocking_reasons[]` | string[] | 中文原因，例如「S2 缺真人 5 小时证据（ST5）」 |
| `result.external_action_notice` | string | 固定文案：「放行不等于批准。Steamworks、付 $100、开商店页、上传构建、报名 Next Fest、发售，均须「制作人 / 项目负责人（Owner）」逐次批准。」 |


**单项结果枚举 `status`**（修订三）

| 值 | 含义 | 是否拦截 |
|---|---|---|
| `pass` | 达标 | 否 |
| `fail` | 不达标或命中否决 | **拦截** |
| `untested` | 必填项为 null 或缺证据（未测不记 0） | **拦截** |
| `warning` | 有问题但本档不拦截（如 S1 覆盖层打不开且已写 `steam_overlay_note`） | 否，报告里要显示 |
| `not_applicable` | 本档不适用（见适用矩阵），或字段填 `"n/a"` | 否，不进 `blocking_reasons` |

只有 `fail` 和 `untested` 拦截。

## 6. JSON 示例（S2，部分未测，结果应为 `untested`）

```json
{
  "profile": { "platform": "steam", "stage": "S2", "is_early_access": false, "weights_scheme": "A" },
  "gate": {
    "weighted_min": { "S1": 4.2, "S2": 4.5 },
    "weighted_min_source": "owner_final_2026-11-30",
    "d11a_min": { "S1": 4.0, "S2": 4.2 },
    "a_sub_min": { "S1": { "all": 3.5, "A6": 4.0 }, "S2": { "all": 3.5, "A3": 4.0, "A6": 4.0 } },
    "d3_min": { "S1": 4.0, "S2": 4.0 },
    "gameplay_group_min": { "S1": 4.0, "S2": 4.4 },
    "all_dims_min": { "S1": 3.5, "S2": 4.0 },
    "d12_d2_min": { "S1": 4.5, "S2": 4.5 },
    "require_human_5h_for_S2": true,
    "st5_min_testers": 3, "st5_min_median_h": 4.5,
    "st6_min_testers": 4, "st6_min_rate": 0.70,
    "st7_min_testers": 3,
    "human_calibration_min_reviewers": 3,
    "dimension_targets": {
      "D11A": { "S1": 4.0, "S2": 4.2 }, "D3": { "S1": 4.0, "S2": 4.0 }, "D1": { "S1": 4.0, "S2": 4.5 },
      "D5": { "S1": 4.0, "S2": 4.5 }, "D6": { "S1": 3.5, "S2": 4.0 }, "D7": { "S1": 4.0, "S2": 4.5 },
      "D8": { "S1": 3.5, "S2": 4.0 }, "D9": { "S1": 4.0, "S2": 4.5 }, "D12": { "S1": 4.5, "S2": 4.5 },
      "D2": { "S1": 4.5, "S2": 4.5 }, "D10": { "S1": 3.5, "S2": 4.0 }, "D4": { "S1": 4.0, "S2": 4.0 },
      "D11B": { "S1": 3.5, "S2": 4.0 }
    },
    "required_platforms": ["windows_x64"],
    "required_languages": ["english", "schinese"],
    "change_log": []
  },
  "dimensions": {
    "D11A": {
      "score": 4.3, "evidence_level": "E2", "rater": "human",
      "reference": "configs/", "reason": "真人三人同轮校准",
      "subanchors": {
        "A1": { "score": 4.5, "evidence_level": "E2", "reference": "…", "reason": "…" },
        "A3": { "score": 4.2, "evidence_level": "E2", "reference": "…", "reason": "…", "checked_resolutions": ["1920x1080", "1280x800"] },
        "A6": { "score": 4.4, "evidence_level": "E2", "reference": "…", "reason": "…", "capsule_small_120x45_legible": true }
      }
    },
    "D3":  { "score": 4.0, "evidence_level": "E2", "rater": "bot", "reference": "…", "reason": "…" },
    "D12": { "score": 4.8, "evidence_level": "E3", "rater": "bot", "reference": "…", "reason": "…" },
    "D10": { "score": null, "evidence_level": "E0", "rater": "bot", "reference": "", "reason": "未测" }
  },
  "human_calibration": {
    "records": [
      { "reviewer": "H1", "reviewer_type": "human", "round": "r3", "A1": 5, "A2": 4, "A3": 4, "A4": 4, "A5": 4, "A6": 5, "evidence": "…", "reason": "…" },
      { "reviewer": "H2", "reviewer_type": "human", "round": "r3", "A1": 4, "A2": 4, "A3": 4, "A4": 5, "A5": 4, "A6": 4, "evidence": "…", "reason": "…" },
      { "reviewer": "H3", "reviewer_type": "human", "round": "r3", "A1": 5, "A2": 5, "A3": 4, "A4": 4, "A5": 4, "A6": 4, "evidence": "…", "reason": "…" }
    ]
  },
  "evidence": {
    "steam": {
      "playtest_5h": {
        "testers": [
          { "tester_id": "T1", "hours_played": 5.4, "finished": false, "last_new_content_at_h": 4.7,
            "recording_path": "configs/",
            "log_path": "configs/", "build_id": "1.0.0-rc2" }
        ]
      },
      "retention_2h": { "testers": [] },
      "ai_disclosure": {
        "uses_pregenerated_ai": true, "survey_pregenerated_checked": true,
        "survey_description": "Character art and sound effects were created with AI tools and edited by our team.",
        "uses_live_generated_ai": false,
        "ledger_path": "configs/",
        "ledger_matches_survey": true, "watermark_or_prompt_residue": false, "rights_cleared": true
      },
      "content_survey": { "general_done": true, "has_mature_content": false, "mature_done": true, "reviewer_access_path": null },
      "store_assets": {
        "header_capsule": { "present": true, "width": 920, "height": 430, "text_violation": false, "pg13_ok": true, "path": "…" },
        "library_hero": { "present": true, "width": 3840, "height": 1240, "text_violation": false, "pg13_ok": true, "safe_area_ok": true, "path": "…" },
        "screenshots": { "count": 6, "min_width": 1920, "min_height": 1080, "all_gameplay": true, "all_ages_count": 5 },
        "trailer": { "present": true, "gameplay_first": true, "width": 1920, "height": 1080, "fps": 60, "bitrate_kbps": 12000, "container": "mp4", "audio_khz": 48 },
        "tags_count": 18, "english_text_filled": true, "description_matches_build": true
      },
      "build": {
        "build_id": "1.0.0-rc2", "clean_install_runs": 10, "crash_count": 0, "error_count": 0,
        "launched_via_steam_5min": true, "menu_exit_ok": true, "third_party_installer": false, "redistributables_ok": true,
        "min_spec": "GTX 1050 / i5-7400 / 8GB", "min_spec_fps_avg_1080p": 72, "min_spec_p95_frame_ms": 16.4,
        "platforms": ["windows_x64"], "clean_install_win64_ok": true,
        "steam_overlay_ok": null, "steam_overlay_note": null,
        "languages_listed": ["english", "schinese"], "languages_in_build": ["english", "schinese"],
        "local_save_ok": true, "steam_cloud_declared": false
      },
      "input": {
        "kbm_full": true, "kbm_rebinding": true, "controller_full": true,
        "controller_default_config_all_content": true, "glyphs_match_device": true, "gamepad_text_input_ok": "n/a",
        "deck": { "declared": false, "fps_800p": null, "min_text_px_1280x800": 13, "no_unsupported_warning": null }
      }
    }
  },
  "veto": {
    "v01_error_or_crash": false, "v02_lookalike_majority": false, "v03_ai_watermark_or_garbled_text": false,
    "v04_chinese_only_ui": false, "v05_d11a_below_floor_or_core_untested": null, "v06_active_p0_or_blocking_bug": false,
    "v07_ai_disclosure_missing_or_false": false, "v08_capsule_disallowed_content": false, "v09_screenshots_or_trailer_invalid": false,
    "v10_store_build_mismatch": false, "v11_install_launch_exit_fail": false, "v12_review_prompt_ads_paid_demo": false,
    "v13_blockchain_or_unlicensed_assets": false, "v14_input_incomplete": false, "v15_first_2h_softlock_or_retention_fail": null
  },
  "result": {
    "status": "untested",
    "blocking_reasons": [
      "D10 未测（未测不记 0、不放行）",
      "ST5 真人 5 小时证据只有 1 人，要求 ≥3 人",
      "ST6 前 2 小时留存未测",
      "ST1 Steam 覆盖层未测（steam_overlay_ok 为 null）",
      "否决项 v15 未测"
    ],
    "bot_only_ceiling": 4.51,
    "external_action_notice": "放行不等于批准。Steamworks、付 $100、开商店页、上传构建、报名 Next Fest、发售，均须「制作人 / 项目负责人（Owner）」逐次批准。"
  }
}
```

示例里 `…` 表示省略，实际要填完整；示例只列了部分维度和素材，实际 13 个维度、9 个素材都要有。
