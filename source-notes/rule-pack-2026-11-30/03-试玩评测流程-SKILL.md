---
name: game-playtest-eval
description: >-
  试玩评估规则 v2.1（2026-11-30 美术优先，所有试玩、评测、评分游戏的 Bot 必须用）：给网页或桌面小游戏（MVP、里程碑版、试玩包）评估好不好玩、耐不耐玩，
  判断能不能交「制作人 / 项目负责人（Owner）」试玩，并在评分后给出按优先级排好、能直接派给 coding-agent / coding-agent 的改进清单时使用。
  用工具包 tools/playtest_eval 做分级采样（L0 冒烟 / L1 标准 / L2 交试玩）、真实输入多画像试玩、
  逐局日志、按版本的量化锚点评分、发现台账（P0/P1/P2/B，重放确认）、独立复评、类型门槛、改进清单与任务卡、
  轮次 delta 和 miniPXI 真人校准。
---
# 游戏试玩评估 v2.1

适用于 MVP、里程碑版本和发放试玩包之前的评测。工具包在 `tools/playtest_eval`（命令见其 `README.md`），一页纸规则见 `configs/`。本目录另有两份必读附件：

- `tools/playtest_eval/docs/v2/rubric.md`：D1～D12 每维的打分锚点、证据要求、常见扣分原因 → 改法对照，以及四个类型档案（动作/闪避、回合/卡牌 RPG、经营/挂机、解谜）。
- `tools/playtest_eval/docs/v2/report-template.md`：报告结构、`brief.json`、`findings.json`、`improvements.json` 和派单任务卡模板。工具包里有对应的示意模板：`templates/brief.example.json`、`findings.example.json`、`improvements.example.json`、`blind-play-log.md`。

本地测试机的 python 没装 PyYAML，所以 v2 新增的输入文件一律用 JSON 语法（文件名用 `.json`；装了 PyYAML 时 `.yaml` 块式写法也能读）。

v2 的产物比 v1 多两样：**发现台账**（哪里坏了、有多确定）和**改进清单**（先改什么、怎么改、能涨几分、多大工作量、派给谁）。分数回答「够不够」，改进清单回答「下一轮做什么」。没有改进清单的评测报告视为未完成。

## 美术先行闸门

v1.2 基线阈值（调整须在 gate.change_log 记录审批人与理由），「制作人 / 项目负责人（Owner）」批准方案 A。写游戏代码前先交游戏示例图和风格板，按 `templates/art-concept.example.json` 记录 A1、A2、A3、A6 评分、理由、引用及本人批准时间。四项皆 ≥4 且有本人批准才开工。

```bash
python3 -m playtest_eval art-gate concept.json concept-gate.json
cfg=configs/art-first.yaml
# 实机完成独立复评后复核概念与最终分
python3 -m playtest_eval art-gate concept.json live-art-gate.json --live merged.json
```

相差 ≥0.5 的实机退步汇成「实现掉色」P1 草稿。Poki 使用上例配置，iOS 使用 `configs/art-first-ios.yaml`，内部用 `{"extends":"art-first","gate":{"platform_profile":"internal"}}`。微信上架、买量前分别用 `configs/art-first-wechat.yaml`、`configs/art-first-wechat-ua.yaml`；**微信平台档只记档案，MVP 暂不适配**。项目配置和类型锚点在采样前锁定。无权重或显式 `v2.0-equal` 的历史轮次继续按十二维等权。

## 硬规矩

- 实测只发真实键鼠、手柄或触屏输入。只读观察版可暴露状态和事件，须记录与试玩包的构建差异。实测禁止摆位、无敌、快进游戏时间和直接调用玩法接口。
- 评估轮不改游戏代码、不花钱、不生图。逻辑漏洞模拟单独记 `simulation`。改进清单只是建议和任务卡，派单要等 PM 或「制作人 / 项目负责人（Owner）」决定，评测 Bot 自己不动手改游戏。
- 证据缺失写「未测」，来源查不到写「未查到」。全维未测不给分，门槛未测按不通过。「没找到问题」不等于有正证据，不能据此给高分。
- 花钱须先获「制作人 / 项目负责人（Owner）」批准（付费模型、付费生成、付费真人测试、付费视觉代理）。对外发布也须先批准（上传 Poki 等平台、上架、推送远端、公开链接）。
- 新版 D3、D10、D11A、D11B 的 Bot 评分最高 4。D11A 可由本人或至少三位不同真人同轮逐项校准，其他主观维沿用本人书面 5 分规则。不得声称测到了人类情绪、心流或留存。
- **录屏完了一定要关**（「制作人 / 项目负责人（Owner）」2026-11-18 规定）。每局或每轮录完立即关闭浏览器、playwright、ffmpeg、vite preview / http.server 等进程，用 `pgrep -af "ffmpeg|headless_shell|chrome|vite|http.server"` 确认无残留。脚本用 try/finally 保证 `context.close()`、`browser.close()` 执行。录屏文件超过 1GB 或持续增长按空录处理并马上停掉。
- **本地测试机资源规矩**（16G 内存、无交换）：只跑单路采样；每局开始前检查 `free -m` 的 available ≥ 3000MB，不足就暂停等待并写 `journal.log`，不要并发跑第二个浏览器；整轮结束删除自己的锁文件和 PID 文件，**源码、文档、美术资源一律不删**。
- 判据先锁定，日志只追加。看到结果后不改锚点和门槛；要改须写进 `notes.yaml` 的「口径变更」并标「新尺复评」，不能把量尺变化记成产品进步。

## 0. 选评测档位

| 档位 | 什么时候用 | 画像与局数 | 复评 | 出什么 |
|---|---|---|---|---|
| **L0 冒烟** | 每次合并后、改完一个改进项、想快速知道「有没有变好/变坏」 | 新手 + 中档 + 类型关键画像，共 3 个，每个 2～3 局；总时长 ≤20 分钟 | 不做 | 冒烟报告：崩溃/报错、首个成果时间、前 3 条发现、受影响维度的粗分（标「冒烟，不计门槛」） |
| **L1 标准** | 里程碑版、决定「继续/改一轮/冻结」 | 类型档案规定的计分画像（4～6 个），每个 6 局起步，按下面的序贯规则决定是否加到 10 | 做 | 完整报告 + 改进清单，可判门槛但 `handoff_candidate` 不能设 true |
| **L2 交试玩** | 准备交「制作人 / 项目负责人（Owner）」亲测或发试玩包 | 全部计分画像，每个 ≥10 局正常负载（v1 口径） | 做，加成对比较 | 完整报告 + 改进清单 + 门槛判定，可设 `handoff_candidate: true` |

**序贯提前停（L1）**：每个画像跑满 6 局后算一次胜率/目标达成率的 Wilson 95% 区间。区间已整体落在门槛带内或整体落在带外（结论不会再翻）就停；跨着门槛边界才继续加局，最多 10 局。D1/D2/D12 这类与胜负无关的指标 6 局足够。停的理由写进 `journal.log`。

档位写进 `brief.json` 的 `tier`（`L0` / `L1` / `L2`，报告也可用 `--tier` 覆盖）。门槛只在 L1/L2 判，L0 报告写「冒烟，不计门槛」并附门槛检查结果。

```bash
# 每局开始前：内存够才开浏览器（不够返回 3；加 --wait 等到够为止）
python3 -m playtest_eval guard --min-available-mb 3000 --wait --poll-s 30 --timeout-s 0 --journal "$out/journal.log"
# L1 每跑完一批：判断各画像还要不要加局（全部可停返回 0，需继续返回 10）
python3 -m playtest_eval sequential "$out/runs.jsonl" --config "$cfg" --out "$out/sequential.json"
```

`guard`、`sequential` 的门槛按「命令行参数 → config 里的 `guard.min_available_mb`、`sequential.min_runs/max_runs` → 默认 3000MB、6、10」取值。目标带：中档用 `metrics.medium_first_band`，认真打用 `metrics.serious_band`，其他画像可写 `metrics.<画像ID>_band`；没有目标带的画像跑满最少局数就停。

## 1. 定靶（试玩前锁定，写进 `brief.json`）

- 构建、提交号、设备、平台、输入、场景、随机种子、存档策略、胜负和惜败定义。
- **类型档案**：从 `rubric.md` 第三节选 `action` / `card-rpg` / `management` / `puzzle`，或写明混合方式。档案决定哪些指标不适用、用什么替代、门槛怎么判。
- **主打体验一句话和目标手感**：例如「躲弹要像在弹幕缝里穿针，紧张但每次死都知道为什么」。用 `rubric.md` 的手感词表（利落/厚重/脆响/流畅/拖沓/发闷/空洞……）。没有就问 PM，不自己编。
- **本轮要验证的假设**（最多 3 条）和上一轮未关闭的发现、改进项 ID。
- 目标玩家、预期单局时长、首个成果目标时间。

## 2. 采样与适配器

```bash
cd tools/playtest_eval
mkdir -p "$out"
cp -n configs/art-first.yaml "$out/config.yaml"   # 按目标平台和类型档案锁定配置
cfg="$out/config.yaml"
python3 -m playtest_eval persona personas/medium.yaml "$out/medium.json"
node "$playtest_driver" --config "$cfg" --out "$out"
```

- 只用屏幕可见信息驱动玩家；结算或菜单出现立即松开所有输入（`createGameplayGuard`），结算页被跳过逐局标 `bug:result-screen-skip`。
- 写 `first_events`（名称、首次时间、阶段、类别）。决策影响用匹配对照确认，未采集写 `null`。
- 每 5～10 秒及关键事件截图，文件名带局号和秒数（如 `medium-a-03_t045.png`），发现台账直接引用。认真打画像留 60～120 秒带声音的实录，记录 `recording.has_audio`。
- **会话时间线**：每个计分画像至少挑 1 局，按 0:00 / 0:30 / 1:00 / 2:00 / 5:00 / 结束写一句「发生了什么、玩家在想什么目标」，并标出 1 个高光时刻和 1 个最闷的时刻（附截图）。这是 D1、D9、D10 的定性证据。
- **首访盲玩（L1 起建议，L2 必做）**：开一个没看过代码、旧报告和设计文档的独立会话，只给入口、设备、操作预算（如 10 分钟），按 `report-template.md` 的盲玩日志格式记「想做什么 → 预期 → 实际 → 差异」。盲玩只报观察，不打分、不定级。用视觉代理玩只适用于回合制、解谜、经营这类不吃反应的游戏；动作类仍用脚本画像。
- 每局写 `runs.jsonl`，交叉核对聚合数据和原始记录；恢复时先 `validate` 再按原尝试号续做。

```bash
python3 -m playtest_eval validate "$out/runs.jsonl"
printf '%s\t%s\n' "$(date -Iseconds)" "已校验逐局日志" >> "$out/journal.log"
```

## 3. 指标与锚点主评

```bash
python3 -m playtest_eval metrics "$out/runs.jsonl" "$out" --config "$cfg" --svg
node platform/check.mjs --root "$build" --out "$out/platform" --adapter "$platform_driver"
python3 -m playtest_eval score "$out/metrics.json" "$out/primary.json" \
  --config "$cfg" --anchors "$anchors" --evidence "$out/evidence.yaml" --platform "$out/platform/platform.json"
```

- 平均 FPS <55 的局默认不计分。Wilson 区间严格不重叠才判改善或退步（`--previous`）。不公平死亡用「可见预警 < 反应 + 规避耗时」定义（回合制档案改用「敌方意图可见率」，见 `rubric.md`）。
- 旧版 D1～D12 与新版常规维度沿用各自子指标，按锚点取 5～1 档，均值四舍五入到 0.5，再受证据上限封顶。人工调整限 ±0.5，必须写证据。
- **每维写一行「扣分说明」**：差在哪个子指标、当前值、离上一档还差多少（例：「D1 首个成果 P50=22s，处于 3 分档；≤15s 进 4 分档」）。这行是改进清单预计提分的来源。
- 按类型档案选配置和锚点：动作类 `configs/default.yaml` + `anchors/default.yaml`（射击用 `anchors/shooter.yaml`）；经营类 `configs/management.yaml` + `anchors/management.yaml`；回合/卡牌 RPG `configs/card-rpg.yaml` + `anchors/card-rpg.yaml`；解谜 `configs/puzzle.yaml` + `anchors/puzzle.yaml`。卡牌和解谜的替代子指标（如 `intent_visibility_rate`、`first_meaningful_choice_p50_s`、`rule_readability_rate`）目前从 `evidence.yaml` 的 `metrics` 人工填值，每项必须带 `reference` 和 `reason`。`configs/card-rpg.yaml` 的 4.0 平均线要先填 `gate.final_average_approval`（理由和批准人）才算数。

新版 D11A 的 A1～A6 按 20/20/20/15/10/15 合成，分别观察统一、辨识原创、质感、动效、界面和缩略图。每个 `art_*` 观测须有 `reference` 与 `reason`。缺子锚点按实测权重归一且最高 3.5。校准与量化阈值见 rubric.md 第五节。D11B 单独评声音和题材用语。复评分别引用六项证据；新轮读到旧 D11 时拆出的两维都待重评。

## 4. 发现台账（`findings.json`）

分数之外，把所有问题和亮点登记成条目。格式见 `report-template.md`。

- **类型**（字段 `type`）：`P0` 设计问题（核心循环不闭合、选择是假的、主打体验无法成立）、`P1` 摩擦（设计成立但反馈、理解、操作或恢复成本妨碍执行）、`P2` 打磨（行动和理解都成立，表达或内容变化不足）、`B` 技术故障（崩溃、报错、跳过结算、存档丢失等，单列，不因严重就改叫 P0）、`L` 亮点（必须保护的已验证设计）。
- 阻断取证或放行的技术故障加 `"blocking": true`；`gate --findings` 只把「`status: active` + `confidence: confirmed` + (`P0` 或 blocking 的 `B`)」当硬阻塞。
- **必填**：位置（场景/阶段/界面元素）、事实（先写看到什么，不写判断）、证据（局号 + 秒数 + 截图/录像区间 + 复现步骤）、影响的维度和子指标、置信度。
- **重放确认**：P0、P1 和 B 要在全新存档上按复现步骤重放 2 次。2 次都复现记「确认」，1 次记「疑似」，0 次记「未复现」并搁置不进改进清单。L0 冒烟可只重放 1 次并标「冒烟」。
- **反证**：每个 P0 写出最强反证或替代解释（例如「是工具没看到，不是游戏没显示」）。驱动或工具限制造成的现象记「工具限制」，不算游戏问题。
- 同根问题跨多个维度只登记一次，在 `dimensions` 里列全；不同根因的相似感受分开登记、互相标关联。
- 每条只写黑盒能证明的东西；可以写「可能相关的代码位置」作为线索，但标「推测」。

## 5. 独立复评

```bash
python3 -m playtest_eval pack-review "$out/runs.jsonl" "$out/review-pack" \
  --config "$cfg" --anchors "$anchors" --evidence "$out/evidence.yaml" --platform "$out/platform/platform.json" \
  --findings "$out/findings.json"
bash scripts/run-review.sh --dry-run "$bot" "$out/review-pack" "$out/independent-review.yaml"
bash scripts/run-review.sh "$bot" "$out/review-pack" "$out/independent-review.yaml"
python3 -m playtest_eval merge "$out/primary.json" "$out/merged.json" --config "$cfg" \
  --review "$out/independent-review.yaml" --require-citations
```

`--findings` 让匿名包多出 `findings-facts.json`（只有 id、位置、事实、证据、维度、子指标、反证，不带级别和建议），并在 `review.yaml` 模板里加 `verdict_text`、`findings_opinion`、`pairwise` 字段，`复评说明.md` 追加 v2 要求。`--require-citations` 把没有引用包内文件名或局号的复评理由当作未测，并在 merged 里记「复评理由未引证」。

- 复评者未参与开发和主评，只拿匿名包（含 `findings-facts.json`：发现的事实和证据字段，不含主评分数、级别和改进建议）。用独立 Bot 名和临时工作目录。
- **先文字、后分数**：复评者先写一段不带分数的总体判定（好玩 / 勉强 / 不好玩 + 最强正证据 + 最强负证据），再逐维填分。每个理由必须引用证据包里的文件名、局号或截图名；**没有引证的理由按 `null` 处理**。
- 复评者对每条 P0/P1 发现给「同意 / 不同意 / 证据不足」，不同意须写反证。
- 合并逐维取低分，高于证据上限自动截断。主复评平均差 >0.3 或单项差 >1：**不取平均**，挑最可能改变结论的 1 个争议点补测（加局、补截图或补录像），补不了就把该维标「待确认」并阻止放行。
- **L2 加成对比较**：有上一版录像时，把新旧两版同画像同场景的片段（各 60～120 秒，匿名为 A/B、顺序随机）给复评者，按 D1/D3/D5/D9 逐项判「A 更好 / B 更好 / 差不多」并引证。成对结论与绝对分方向矛盾时，在报告里写明并以补测为准。

## 6. 门槛

新版以 38% 美术、30% 玩法、32% 体验技术计算加权平均。内部、Poki、iOS 总线分别为 4.0、4.2、4.3，D11A 底线为 3.5、4.0、4.0；D12、D2 各为 4.0、4.5、4.5。其余分组、各项与否决清单见 rubric.md 第五节。将布尔或清单写入 `evidence.veto`，Poki/iOS 未核验的适用否决项阻止放行，内部缺否决台账仅警告。核心维未测与正常负载报错仍阻断。

**逐维目标**：Poki、iOS 按 `gate.dimension_targets` 执行市场标准 4.1 的每维最低分，检查项为「平台逐维目标」；`not_applicable` 跳过，internal 不启用，Poki 的 A6 另须 ≥4.0。**微信平台档（只记档案，MVP 暂不适配）**按 8.8 执行两档目标，另核 `evidence.wechat.perf_score` ≥80、`main_package_mb` ≤4 和第 22～32 条；第 22 条沿用报错检查，其余 veto 键见 rubric.md，适用项未填即未测、不放行。

**Steam** 加权通过线已定稿（2026-11-30）。Demo / Next Fest 用 `configs/art-first-steam-demo.yaml`（`profile.stage: "S1"`、`gate.platform_profile: "steam_demo"`、4.2）；正式发售或抢先体验用 `configs/art-first-steam-release.yaml`（`stage: "S2"`、`platform_profile: "steam_release"`、4.5）。项目也可在 JSON 中写 `profile.platform: "steam"` 与对应的 `stage`。S2 抢先体验写 `profile.is_early_access: true`。

- 字段见《Steam评测档字段规格-2026-11-30.md》和修订三口径。用 `--config` 传配置，`--evidence` 传 `evidence.steam` 及 `veto.v01_…`～`v15_…`，也可把二者写进同一个 `--config` 文档。否决已查无问题填 `false`，命中填 `true`，未测填 `null`。两档均核验 Windows x64 干净安装（`build.clean_install_win64_ok`）、中英语言切换和 Shift+Tab（`build.steam_overlay_ok`）。覆盖层打不开时填 `build.steam_overlay_note`，S1 有非空说明记警告，S2 判失败。
- 按构建内容填写 `content_survey.has_mature_content`。有成人或暴力内容填 `true`，此时 `reviewer_access_path` 须有非空说明，`mature_done` 须有布尔值，任一缺失均判失败。没有此类内容填 `false`，可以省略访问说明。尚未核验填 `null`，记未测。两档均须完成 `general_done` 和 `mature_done` 对应的调查，任一为 `false` 均判失败。S0 使用美术闸门和素材合规核验，S0 起必填的调查、AI 披露和素材字段继续在 S1、S2 核验。
- 两档填 `ai_disclosure` 和 `store_assets.library_hero.safe_area_ok`。手柄文字输入 `input.gamepad_text_input_ok` 在 S2 必填、S1 选填，无文字输入填 `"n/a"`。旧键 `text_input_controller_ok` 会提示弃用。
- S1 适用 ST1～ST4、ST7～ST11，`demo` 默认至少 3 位真人。S2 适用 ST1～ST6、ST8～ST12，`playtest_5h.testers` 默认至少 3 位玩满 5 小时或通关，并附送审构建、录屏、日志，`retention_2h.testers` 默认至少 4 人、愿继续 ≥70%。ST12 核验本地与所声明的云存档。档位外检查显示「不适用」。
- S2 提交 `human_calibration.records`，同轮逐项评 A1～A6，由一条 `reviewer_type: "owner"` 记录或至少 `gate.human_calibration_min_reviewers` 位不同真人完成（默认 3）。独立文件用 `score --calibration` 和 `merge --calibration` 传入。每维门槛取 `all_dims_min` 与 `dimension_targets` 的较高值，S2 的 D1、D5、D7、D9、D12、D2 为 4.5，D11A 为 4.2。
- 改 Steam 加权线用 `gate.weighted_min.S1` 或 `gate.weighted_min.S2`，其余阈值见 `configs/art-first-steam-defaults.yaml`。每项阈值，包括平台、语言和样本数的更改，都须在 `gate.change_log` 填 `field`、`old`、`new`、`approved_by`、`reason`、带时区的 `at`。
- `result.checks[].status` 对应报告中的 `pass`（通过）、`fail`（不通过）、`untested`（未测）、`warning`（警告）、`not_applicable`（不适用）。只有 `fail` 和 `untested` 阻止放行并进入 `blocking_reasons`。总状态先判 `fail`（不通过），再判 `untested`（未测，不放行），其余为 `pass`（通过）。复跑三份合成样例用 `bash examples/steam-sample/reproduce.sh`。

```bash
python3 -m playtest_eval gate "$out/metrics.json" "$out/merged.json" "$out/gate.json" \
  --config "$cfg" --evidence "$out/evidence.yaml" --findings "$out/findings.json" --require-pass
```

- 旧版默认：最终平均 ≥4.2、全维 ≥3.5、核心维 ≥4、正常负载报错 0、主复评平均差 ≤0.3 且单项差 ≤1、计分画像样本达档位要求、真人反馈和主观封顶达标。项目经批准可调平均线（如《示例经营模拟》《示例回合卡牌》用 4.0），理由和批准人写进 `gate.final_average_approval`。
- **类型档案决定**核心维、不适用项和胜率/达成率口径（见 `rubric.md` 第三节）。经营类用 `configs/management.yaml`；不适用项不参与总判定，适用项未测仍阻塞。
- **额外硬条件**：活跃的已确认 `P0` 或已确认且 `blocking: true` 的 `B` 任何一条存在，门槛不通过，分数再高也不行（`--findings` 自动检查，检查项名「活跃确认 P0/阻断故障」）。
- 真人反馈逐条记「未解决 / 已约定推迟 / 已解决」，延期写目标轮次和约定来源，超期转未解决。`handoff_candidate: true` 时延期和未解决必须清零。

## 7. 改进清单（`improvements.json`，本 skill 的核心产物）

从发现台账和每维扣分说明生成，格式见 `report-template.md`。每条必须有：

1. **问题位置**：场景/阶段/界面元素 + 引用的发现 ID（如 `F003`）。
2. **为什么扣分**：落在哪个维度的哪个子指标、当前值和档位、证据（局号/秒数/截图）。
3. **怎么改**：最小可行改动 1 条为主，备选最多 2 条。优先删减、澄清、调参，不默认加新系统；写出可能的副作用和要保护的亮点（`L` 条目）。可以参照 `rubric.md` 的「扣分原因 → 改法」对照表和共享 skill（game-feel、level-design、game-ui-ux 等）。
4. **预计提分**：按锚点反推，不拍脑袋（见下）。
5. **工作量**：`S`（≤2 小时，改参数/文案/单个反馈效果）、`M`（半天到 1 天，一个子系统内的改动）、`L`（>1 天或跨模块，需要设计决策）。不确定写 `?` 并说明卡在哪。
6. **验收**：Given / When / Then 的玩家可见结果，加上用哪个画像、几局、什么指标复测。
7. **派单**（2026-11-23 起组长模式 `dev-agent` 暂停：M/L 也写 `coding-agent`，非常复杂的加 `--model dev-agent --effort xhigh`，不太复杂的可写 `coding-agent`；任务卡里生成的 `dev-agent` 命令一律改成 `coding-agent` 再派）：`owner_tool` 写 `coding-agent`（单文件、参数、文案、小效果，S）或 `dev-agent`（跨模块或 ≥3 个可并行子任务，M/L）；文档类改动用 `coding-agent --model dev-agent --effort high`。任务卡用下面的命令生成，由 PM 决定是否派、何时派：

   ```bash
   python3 -m playtest_eval tasks "$out/improvements.json" "$out/tasks" --project <项目目录> --bot <PM的Bot名>   # 已有同名卡不覆盖，--force 才覆盖
   ```

   每张 `tasks/Ixx.md` 末尾附派单命令示例（S 或 owner_tool=coding-agent → `coding-agent`；M/L 或 owner_tool=dev-agent → `dev-agent`）。工具只写文件，绝不执行派单。

**预计提分算法**：

1. 写出改动后目标子指标的预期值和对应档位（例：首个成果 P50 22s → 预期 ≤15s，3 档 → 4 档）。
2. 每条在 `whatif.set` 写子指标目标值（自动统计的子指标），人工证据类写 `whatif.evidence_set`（截图可读率必须改 `screenshot_review` 的 `passed`/`reviewed`，声音状态改 `recording`），然后一键重算：

   ```bash
   python3 -m playtest_eval whatif "$out/metrics.json" "$out/primary.json" "$out/whatif-batch.json" \
     --config "$cfg" --anchors "$anchors" --evidence "$out/evidence.yaml" --platform "$out/platform/platform.json" \
     --improvements "$out/improvements.json"          # 单项试算可改用 --set 子指标=数值
   ```

   输出每条的逐维 before/after/delta、封顶原因、平均变化和门槛影响，另有 `combo`（`path_to_gate.combo` 合并重算）。基准是**主评**（primary），报告里会标「相对主评」。指定的子指标重算后没变时会打 ⚠️ 警告（常见原因：写错位置被评分逻辑忽略，或被 `incomplete_cap`、锚点封顶、主观封顶压住），这时如实写 +0 并说明还缺哪一项。
3. 同时写「门槛影响」：这条做完能不能让哪个核心维过线、能不能让平均跨过门槛。
4. 受 Bot 主观封顶、复评取低分或其它子指标拖累时，如实写「封顶，实际 +0」。
5. 置信度：`高`（纯参数/时序，可直接测）、`中`（依赖玩家行为变化）、`低`（依赖内容或主观感受）。预计提分是估计，不是承诺；下一轮用实测关闭。

**排序**：先按「门槛阻塞」（P0、阻断类 B、核心维未过线）排在最前，其余按 `平均预计提分 × 置信系数(高1/中0.6/低0.3) ÷ 工作量系数(S1/M3/L8)` 从高到低。同分时先修会阻碍取证的问题。排序结果要人工过一遍，写一句理由。

**到门槛的路径**：清单末尾用 `{"path_to_gate": {"combo": [...], "retest": "..."}}` 给出「最少改哪几条能到门槛」的组合（按预计提分累加，扣掉封顶项），以及做完后建议跑 L0 还是 L1 复测。

## 8. 报告

```bash
python3 -m playtest_eval report "$out/metrics.json" "$out/primary.json" "$out/merged.json" \
  "$out/gate.json" "$out/报告.md" --legacy "$out/旧分.json" --notes "$out/notes.yaml" \
  --brief "$out/brief.json" --findings "$out/findings.json" --improvements "$out/improvements.json" \
  --whatif "$out/whatif-batch.json" --previous-merged "$prev/merged.json" --previous-improvements "$prev/improvements.json"
```

给了任一 v2 参数，报告就在标题后插入「1. 结论摘要」，在末尾追加「7. 发现台账」「8. 改进清单」「9. 轮次 delta」；不给 v2 参数时输出和 v1 完全一样。结论摘要读 `brief.json` 的 `verdict`（总体判定）、`core_experience_result`（主打体验兑现）、`recommendation`（继续/改一轮/冻结），缺了显示「待填」。改进清单没写 `rank` 时按上面的公式自动排序。上轮没有复评时，delta 用上轮主评并标 `*`。

- 结论摘要只放：好玩 / 勉强 / 不好玩、最终平均与门槛结论、主打体验兑现情况一句话、Top 3 改进项（含预计提分和工作量）、到门槛路径、继续 / 改一轮 / 冻结建议。
- **轮次 delta**：与上一轮逐维列 `上轮 → 本轮 → 变化`，以及上轮改进项的「预计 vs 实际」。任何维度下降 ≥0.5 醒目告警，写可能的原因（改 A 坏了 B）。口径不同的轮次不直接相减。
- 交试玩前核对报告、代表性录像和截图。

## 9. 复验与关闭

- 开发方说「改好了」、构建通过、单元测试通过，都只是复验输入，不关闭任何发现。
- 每个改进项完成后，用它的验收条件在新构建上跑（通常 L0 冒烟足够）；视觉类附改前/改后截图对比。
- 首访/上手类发现必须用新的盲玩会话复验，固定脚本通过不能关闭。
- 关闭、降级、撤销都在原 `findings.json` 的 `history` 追加状态历史（旧判定 → 新判定、新证据、理由、时间），不改写旧记录。

## 10. 真人校准

通过门槛后请「制作人 / 项目负责人（Owner）」按官方说明填 miniPXI 11 题，另填总体 1～5 分和是否愿意再玩，各维真人分和证据。绝对偏差 ≥1 的维度列出拟调整锚点及依据，保留变更记录。

```bash
cp -n configs/calibration.template.yaml "$out/calibration.yaml"
python3 -m playtest_eval calibration "$out/calibration.yaml" "$out/calibration.csv"
```

如果「制作人 / 项目负责人（Owner）」愿意边玩边说，可录屏 + 麦克风，结束后转写，每条抱怨截一帧，整理成 `时间 | 级别(BLOCK/FIX/INFO/KEEP) | 问题 | 建议` 表，KEEP 条目登记为 `L` 亮点。录完照样立即关闭录屏进程。

miniPXI 双语表：`tools/playtest_eval/templates/miniPXI.md`。v1 技能正文备份：`tools/playtest_eval/SKILL-old-backup.md`。

## 附：工具包 v2 实现记录

2026-11-24 已在 `tools/playtest_eval` 实现（基线 7c805b3；提交 bb37cce、af3fb03、2748da9、72b58c3）：`whatif`、`guard`、`sequential`、`tasks` 四个新子命令；`gate --findings`；`report` 的 v2 参数；`pack-review --findings`；`merge --require-citations`；`anchors/`、`configs/` 的 card-rpg 与 puzzle 档案；`templates/` 的 v2 示意模板。旧命令不加新参数时输出与 v1 逐字节一致（回归脚本 `configs/`）。完整样例：`templates/`。

尚未自动化、仍按本文手工做：首访盲玩会话、会话时间线、成对比较片段的剪辑、发现的重放确认（驱动脚本按复现步骤跑）、项目驱动里调用 `guard`/`sequential` 的循环。
