# Poki、iOS 与微信小游戏立项、验收、评分标准（AI 执行版，三平台）

> 文件名保留原样，方便已有引用。第 8 节「微信小游戏」是 2026-11-30 按「制作人 / 项目负责人（Owner）」本人要求追加的。
> 🆕 2026-11-30 第二次更新：「制作人 / 项目负责人（Owner）」要求「把剩下的都查明白」，原第 9 节 21 条未核实项已逐条核实，第 9 节改为**核实结果表**，正文受影响的门槛和清单已同步（标「🆕核实」）；咨询草稿放第 11 节附录。多平台发行和运营另见 `configs/`。
> 🆕 2026-11-30 第三次更新：「制作人 / 项目负责人（Owner）」要求「把 Steam 平台也加入进来」。Steam 完整内容（官方事实带来源、通过线、否决项、素材规格、立项清单、ST1～ST12、自检）写在**现行统一标准** `configs/` 第 13 节；本文只在第 1 节第 10 条、8.5 节表下和第 12 节放摘要与指引。

- 编写：「市场发行」，受「制作人 / 项目负责人（Owner）」要求，由「产品经理」转达。
- 日期：2026-11-30（太平洋时间）。文中所有链接都在 **2026-11-30** 查阅，下文写「查阅 11-30」时不再写年份。
- 底稿：`configs/`（作者「产品经理」）。
  - 底稿的官方条目本文全部保留，只做压缩和更新，原文细节回底稿查。
  - 本文新增或更新的条目标「🆕」。
- 评分依据：
  - `tools/playtest_eval/docs/v2/rubric.md`
  - `configs/`
  - `configs/`（**草案，方案 A/B 还等「制作人 / 项目负责人（Owner）」拍板**）
- 范围：只做调研。没花钱，没登录、注册，也没向任何平台提交。
- 标注规则：

| 标签 | 含义 |
|---|---|
| 【官方】 | 平台官方页面原文写明 |
| 【官方·示例】 | 官方页面里的举例数字，不是门槛 |
| 【第三方转述】 | 可信第三方转述官方数据，没逐字核到官方原文 |
| 【行业经验】 | 行业报告、发行商博客、开发者文章，不是平台规则 |
| 【本项目建议】 | 本项目根据上面几类推出来的门槛，不是任何平台的数字 |
| 【未核实】 | 没查到可靠来源，或来源互相冲突 |

> **AI 使用说明**：微信版先看第 8 节（含微信专用的立项清单、门槛、评分和自检）。立项前跑第 2 节，开发中和交付前用第 3、4 节判定，上传 Poki 或提审 iOS 前逐条勾第 5 节。任何对外动作（上传 Poki 试玩、提审、上架、花钱）都要先经「制作人 / 项目负责人（Owner）」批准，本文件不构成批准。

---

## 1. 一页结论

1. **Poki 是「数据闸门」，iOS 是「人工闸门」。**
   - Poki 依次过五步：上传 → Playtest（10 段录像）→ Player fit（500 人，平均 ≥3 分钟，且 ≥25% 的局超过 3 分钟）→ Web fit（约 1 万人，CTR、页面停留、C2P 三项等权，每项 0～5 分，3 分即达到同类均值）→ 终审（1～2 周）。
   - 官方建议申请终审前做到：C2P ≥65%，平均时长 ≥5 分钟（经营和模拟类 ≥10 分钟）。Poki 游戏的平均水平约是 C2P 70%、时长 6 分钟以上。【官方】
   - iOS 没有数字门槛。2025 年 App Review 审了 9,100,620 次提交，拒了 2,093,244 次（约 23%）。按条款类别统计：性能类（含 2.1 完整性）1,354,418 次居首，法律类（含 5.1 隐私）495,673 次，设计类（含 4.2、4.3）415,532 次。【官方】
2. 🆕 **Poki 很挑。** 2025 年全年只新上 227 款游戏，开发者来自 89 个国家。月活 1 亿，全年 6.25 亿玩家、111 亿次游玩。【官方】
   - 所以立项时就要按「终审线」做，不能按「推进线」做。
3. **美术是两个平台共同的第一道门。**
   - Poki：缩略图是 CTR 的「第一大因素」；终审会因为「画面粗糙、不统一、像模板或工具拼装」拒绝。【官方】
   - iOS：4.3(b) 不收「和已有大量同类没区别」的 App；4.2 要求「app-like」。【官方】
   - 这和「制作人 / 项目负责人（Owner）」11-30 定的「美术权重最高、玩法第二」方向一致：美术组 38%，其中 D11A 一维占 30%。
4. **玩法时长是第二道门。** 4 款现有 MVP 一局约 100 秒，内容固定，离 Poki 平均 5 分钟差得远。立项时就要设计「连局 + 局外成长 + 随机」。
5. **建议门槛（v2 加权分，美术优先）。**
   - Poki 上传前：加权总分 ≥4.2，D11A ≥4.0。
   - iOS 提审前：加权总分 ≥4.3，D11A ≥4.0。
   - 两个平台都要求：D12、D2 ≥4.5，正常负载 0 报错，第 4.3 节的一票否决项全部清零。
   - 理由见第 4 节。
6. **收款。**
iOS 可按平台公开规则把人民币结算到开发者账号登记的银行账户，并先完成付费协议与平台税表问答。【官方，2026-11-30 快照】
具体收款账户是否开通不写入规则包。平台公开的结算方式、起付线和账期以 2026-11-30 快照中的官方链接为准。
   - 🆕核实：AdMob 在中国可以电汇或用 PayPal Hyperwallet 收款，起付 100 美元【官方】。
   - 🆕核实：Apple 自 2025 年 7 月起按国务院令第 810 号，每季度把中国开发者的身份和收入报送国家税务总局【官方】。苹果、Poki、Steam 等境外收入都要在次年 3～6 月主动申报，所得类别待问 12366（附录 C）。
7. **中国区。** 上中国区要游戏版号（NPPA 审批号）和 ICP 备案，个人基本拿不到。**iOS 先不勾中国大陆。** 防沉迷和实名认证只在面向中国大陆用户时适用。
版号运营机构须持有主管部门要求的许可证，并满足当时公布的注册资本条件（2026-11-30 快照）。具体主体的资本与账户不写入规则包。
8. 🆕 **iOS 新增的合规项。**
   - 欧盟《数字服务法》（DSA）的 trader 声明：有广告或内购收入，基本就算 trader，要在欧盟商店页公开地址、电话、邮箱。
   - 越南上架要求游戏许可证。
   - 这两项都要在提审前定好：不进欧盟或越南，还是公开联系方式。【官方】
9. 🆕 **微信小游戏要不要达到 Poki 和 iOS 的标准？分三层看**（详见 8.1）：
   - **上架：比 Poki 和 iOS 宽。** 主要是合规闸门（资质审核、小游戏备案、ICP、适龄提示），版本审核 1 个自然日。品质只有「完整玩法 + 经过设计的 UI、音效，不是素材堆砌」这一条底线，没有时长或 C2P 门槛。
   - **赚钱：要跟到 Poki 水平。** 新增主要靠买量和社交；91.5% 的 IAA 用户有过试玩 1～2 关就弃游的经历，激励政策只算活跃超过 3 分钟的用户。
   - **合规和性能：比两个平台都严。** 微信有官方 100 分制性能分（🆕核实：休闲品类总启动「平台建议」高档机 1850ms、中档机 2300ms、低档机 3500ms）；主包 ≤4MB 是硬限制；还有主体信用分，代码包和其他游戏高度相似算严重违规；分享和广告误触都有处罚。
   - 微信建议门槛：上架加权分 ≥4.0；准备买量前 ≥4.2，且 D11A ≥4.0；D12 ≥4.5，且官方性能分 ≥80。
   - 收款对中国大陆个人最友好：人民币半月结到本人银行卡，腾讯代扣税。
   - 🆕核实：**个人主体不做微信认证就不能被搜索、不能分享**【官方】，认证约 30 元/年，要「制作人 / 项目负责人（Owner）」批准。单机游戏完成小游戏备案就能发布【官方，2026-11-16】，比原先「两项备案都完成」的保守口径快。
   - 🆕核实：**创意小游戏**认证仍在运行：品鉴团按玩法、剧情、音美、完成度评审，通过后广告分成从 50% 提到 70%、种子用户是新游的 10 倍【官方】。这是个人 IAA 用品质换流量的唯一官方通道，立项按它的标准做。

Steam 加权总分：Demo（含 Next Fest 前）≥4.2，正式发售 / EA ≥4.5；发售前真人 5 小时试玩证据为硬性条件；ST5 ≥3 人、ST6 ≥4 人、ST7 ≥3 人；首发 Windows 64 位；首发语言英文 + 简体中文。具体账号、收款与税表不写入规则包。（2026-11-30 快照）

---

## 2. 立项检查清单（勾选式；任何一项填「否」都要写清楚补救办法，否则不立项）

### 2.1 题材与美术（先过「美术先行闸门」）
- [ ] 出「游戏示例图 + 美术风格板」。按 D11A 的 A1 风格统一、A2 辨识度与原创、A3 质感、A6 缩略图打概念分，四项都 ≥4，并经「制作人 / 项目负责人（Owner）」点头，才进入开发。（依据：权重文件 1.1【本项目建议】）
- [ ] 剪影测试：主角和敌人涂黑后，能互相区分的比例 ≥85%（A2 拿 4 分）。
- [ ] 和 示例模板 原模板、品类头部 3 款并排对比，没有被多数评审认为「一眼像」。Poki：「下载来的模板和重新打包的 APK 不算原创」【官方】；iOS 4.1、4.3【官方】。
- [ ] 能做出合格的 Poki 方图：1:1 满版，≥628×628，无文字、无边框，主体一个，有动感姿势，主色避开 Poki 背景色 `#83FFE7`；缩到 128×128 仍可辨认。🆕【官方】+【本项目建议】
- [ ] iOS 图标 1024×1024，方形不做圆角遮罩，App Store 用图无 alpha 通道；推荐用 Icon Composer 做分层图标。🆕【官方】
- [ ] 美术和图标里没有 AI 水印或提示词残留；保留工具、提示词和迭代记录，Poki 问到时要能拿出来。【官方】

### 2.2 玩法与内容体量
- [ ] 一句话核心循环 + 一个「别家没有」的组合点（应对 Poki 原创性和 iOS 4.3(b)）。
- [ ] 开局 10 秒内出现第一个有反馈的动作，不先过菜单、剧情或选关。Poki 要求「跳过启动页、标题页和选关」【官方】；D1 拿 5 分要首个成果 ≤10 秒【本项目 rubric】。
- [ ] 新手前 60 秒不会死，或死了无代价立即重来（Poki 举的例子：Subway Surfers 新手期不会死）【官方】。
- [ ] 时长设计（Poki 终审线：平均 ≥5 分钟；经营和模拟类 ≥10 分钟）【官方】。二选一：
  - 单局 3～6 分钟；或
  - 单局 90～180 秒，但「再来一局」只需 1 步，结算页能看到下一个解锁，预计连玩 ≥3 局。【本项目建议】
- [ ] 有局外成长、随机要素（波次、招式、牌序、棋盘至少一种）和存档（不存档要明确告诉玩家）【官方：存档】。
- [ ] 内容体量起步线【本项目建议】（两个平台官方都没给数字）：

| | Poki | iOS |
|---|---|---|
| 关卡或主题 | ≥15～20 关或 ≥3 个主题区 | ≥30 关，或「随机关 + 局外成长 + 每日挑战」 |
| 新内容 | 首次会话 ≥10 分钟内一直有新东西 | 累计 ≥1～2 小时不重复 |

- [ ] 三层循环设计：单局循环匹配移动端会话中位数约 3.1～3.5 分钟；一天内多次会话的循环；跨多天或多周的循环。【行业经验】GameAnalytics 2026 报告，经 Gamigion 转述
- [ ] 不设双货币（Poki 官方明确不建议），不设内购入口（Poki 禁止）【官方】。

### 2.3 平台与技术
- [ ] Poki：桌面 16:9 铺满（640×360 / 836×470 / 1031×580 等比缩放）。竖屏游戏在桌面要有美术化的背景或侧栏，不能只留黑边。手机全屏，平板强制用手机操作【官方】。
- [ ] Poki：受众以手机为主（「majority mobile」），只做桌面的游戏吃亏【官方】。触屏操作是立项硬要求。
- [ ] 包体预算：首包 ≤5MB，总量 ≤8MB（Poki 指导值，不是硬上限）；做渐进加载【官方】。
- [ ] 所有资源（字体、库、图片、音频）打进包里，0 外部请求【官方】。
- [ ] 文本可本地化，至少有英文；不能只有中文【官方建议】。
- [ ] iOS：资源全部本地打包；规划 ≥2～3 项原生能力（触感反馈、本地存档、评分弹窗、Game Center、原生广告），以应对 4.2【行业经验】。
- [ ] 同一款游戏只用一个 Bundle ID，不按皮肤或关卡拆多个 App（4.3(a)）【官方】。

### 2.4 渠道与商务
- [ ] 每款游戏投 Poki 前定好网页渠道：签 Poki 网页独占（默认 5 年，指示性）后，不能再上 CrazyGames、itch 网页版、自建网站，也不能上 Discord、YouTube Playables。Steam、手机商店、主机不受独占限制【官方】。
- [ ] 🆕核实：Poki 官方把独占范围定义为「浏览器 / 开放网页、Discord、YouTube Playables」（在浏览器里跑 HTML5 的都算），Steam、应用商店、主机不算。微信、抖音小游戏跑在自有运行时里，不在列表中，**大概率不算**，但合同措辞没公开，签约前把「微信、抖音小游戏、TapTap H5、自建网站」逐项写进合同（附录 A）。TapTap 的 H5 网页包风险最高，确认前不走。
- [ ] iOS 销售范围不勾中国大陆。是否进欧盟（DSA）和越南（游戏许可证）也要先定（见第 7 节）。
- [ ] 花钱项（MacInCloud、付费模型、付费测试、广告）都要先经「制作人 / 项目负责人（Owner）」批准。

---

## 3. 验收门槛表（可量化）

说明：
- 「平台线」是平台原文的数字。「内部线」是本项目在上传或提审前，用 Bot 和真人代理指标把关的线。
- 内部代理指标和 Poki 实测数据之间的换算关系网上查不到，🆕核实后改为**按 9.2 节的方法自行校准**（第一款游戏用 Poki 免费的 Playtest 和 Player fit；上传前要先经「制作人 / 项目负责人（Owner）」批准）。
- 🆕核实：Poki 测试漏斗**不考留存**，只看时长、CTR、页面停留和 C2P【官方】；Web fit 排期按 7 天算（官方两页写 7 天和 3～5 天，冲突）。Poki Inspector 可以不登录直接打开本地构建【官方】。

### 3.1 Poki

| # | 指标 | 平台线 | 内部线（上传前）【本项目建议】 | 测法 / 工具 | 来源 |
|---|---|---|---|---|---|
| P1 | 首包 / 总包体 | 指导值：首包 ≤5MB，总量 ≤8MB；加载超过 10 秒玩家会走 | 首包 ≤3MB，总量 ≤8MB | `du -sh dist`；DevTools Network 统计到 `gameLoadingFinished()` 前的 transferSize | 【官方】[Requirements](https://developers.poki.com/guide/requirements-quality)、[Easy access](https://developers.poki.com/guide/easy-access)；5/8MB 出自 [web-engine](https://developers.poki.com/guide/web-engine)；口径见 [Portal Ready](https://portalready.world/builds/measuring-time-to-first-frame/)【第三方转述】 |
| P2 | 加载到可玩 | 超过 10 秒会流失 | Fast 4G 节流下，到 `gameLoadingFinished` ≤3 秒，到首帧可操作 ≤5 秒 | Playwright 加 CDP 网络节流，跑 10 次取 P90 | 【官方】同上；阈值【本项目建议】 |
| P3 | C2P（打开 → 首次 `gameplayStart`） | 终审建议 ≥65%；平均约 70%；Unity 游戏优化后一般在 60～65% | 代理：新手画像打开后 ≤10 秒触发首个 `gameplayStart` 的比例 ≥95% | 埋点日志，加 rubric D1 首个成果 P50 | 【官方】[How testing works](https://developers.poki.com/guide/how-testing-works)、[Reading results](https://developers.poki.com/guide/reading-results) |
| P4 | Player fit 时长 | 推进线：平均 >3 分钟，且 ≥25% 的局 >3 分钟（500 人，约 5 小时，每天最多 2 次，先要缩略图） | 真人小样本（≥5 人）首次会话：平均 ≥5 分钟，且 ≥40% 的人超过 3 分钟 | 「制作人 / 项目负责人（Owner）」或真人录屏计时；Bot 只能做代理 | 【官方】[Player fit test](https://developers.poki.com/guide/player-fit-test) |
| P5 | 终审时长 | 平均 ≥5 分钟（经营和模拟类 ≥10 分钟） | 同 P4 | 同上 | 【官方】 |
| P6 | Web fit：CTR、停留、C2P | 三项等权，各 0～5 分，3 分=达到同类均值（约 1 万人）。官方示例：动作冒险类均值约为 CTR 1.5%、停留 4 分钟、C2P 70% | 缩略图网格盲选：进前 3 的比例 ≥40%（A6 拿 4 分） | 3×4 网格（自家 1 张 + 同类头部 11 张），≥3 名评审 | 【官方】[Web fit test](https://developers.poki.com/guide/web-fit-test)；1.5%/4 分钟/70% 是【官方·示例】 |
| P7 | SDK 事件 | `gameplayStart` 在首次输入时触发，不在加载时；暂停、菜单、过关、过场都要 `gameplayStop`；同一事件不能连发；广告期间不能发任何事件；`commercialBreak` 只在「退出暂停回到游戏」时调用 | 事件序列自动断言 0 违规 | 日志断言脚本；Poki Inspector 的 Event Log（使用前确认是否需要登录，需要就不用） | 【官方】[Requirements](https://developers.poki.com/guide/requirements-quality)、[Inspector](https://developers.poki.com/guide/inspector) |
| P8 | 16:9 与多尺寸 | 等比缩放到 640×360、836×470、1031×580，铺满画布 | 13 个尺寸截图 0 处裁切或黑边（竖屏游戏的桌面侧栏要美术化） | kit 的 13 尺寸检查 | 【官方】 |
| P9 | 隐身模式、广告屏蔽、外部请求 | 隐身模式可玩；开广告屏蔽器可玩，不能弹「广告被屏蔽」提示；默认拦截所有外部请求 | 3 项全部通过，外部请求 0 次 | Playwright 隐身 context；屏蔽广告域名；记录全部请求 | 【官方】 |
| P10 | 激励视频 UI | 普通按钮不小于激励按钮，在其旁边或上方；激励按钮非绿色，带 🎬；一次奖励只看一个广告；屏蔽广告时不发奖励；不能卡住核心流程 | 逐条 0 违规 | 截图人工核对 | 【官方】 |
| P11 | 稳定 | 终审会因 bug、性能差、UX 混乱拒绝 | 正常负载 0 报错；P95 帧时间 ≤20ms（手机画像） | kit 的 D12 | 【官方】[Reading results](https://developers.poki.com/guide/reading-results)；阈值【本项目建议】 |
| P12 | Soft Release 变现 | 目标：每个日活至少 1 次广告，插屏和激励比例合理 | 规划：每局结束有 1 个自然断点，加 1 处可选激励 | 设计评审 | 【官方】[Release process](https://developers.poki.com/guide/release-process) 🆕 |

🆕 Poki 的诊断表【官方】，可直接给 AI 定位问题：

| 现象 | 原因 | 改哪里 |
|---|---|---|
| 第 1 分钟就退出，时长分布偏左 | 上手或加载问题 | Easy access |
| 开头好，中段流失 | 内容深度不够或缺钩子 | 玩法、内容 |
| 时长好，CTR 低 | 缩略图 | 缩略图 |
| CTR 好，C2P 低 | 包体和加载速度 | 包体 |
| 进来也转化了，但很快离开 | 缩略图夸大，或早期难度墙 | 缩略图要诚实，调难度 |

🆕 Poki 公开的成功作品数据（只作参照，不是门槛）：

| 数据 | 数值 | 性质 | 来源 |
|---|---|---|---|
| 平台平均 | C2P 约 70%，时长 6 分钟以上 | 【官方】 | [How testing works](https://developers.poki.com/guide/how-testing-works) |
| 2025 年规模 | 6.25 亿玩家，月活 1 亿；111 亿次游玩；新上 227 款；1,018 款游戏单年破 100 万次游玩；头部是 Plonky、SnapStyle Dress Up | 【官方】 | [2025 at Poki](https://poki.com/blog/2025-at-poki-a-year-in-review) |
| 美国赛车类（154 款，2025-06～2026-06） | 占美国总游玩的 10%。平台跳跃类只占 7% 的作品，却拿到 30% 的游玩，主要靠 Drive Mad，它占全类 23.2%，12 个月全球收入超过 100 万美元。Smash Karts 平均每次 573 秒，比同类均值高 72.6%。头部 5 款里有 4 款是 Poki 独占 | 【官方】 | [Game Intelligence: car games](https://poki.com/blog/game-intelligence-car-games) |
| 赛车类平均每次游玩 | 332 秒，比平台平均低 10%（反推平台平均每次约 370 秒，【本项目建议】推算） | 【第三方转述】 | [Geeky Gadgets](https://www.geeky-gadgets.com/most-popular-car-games-drive-mad/) |
| 时长头部的共性 | 时长前 5 名里有 3 款带多人或竞技要素，报告认为社交玩法能拉留存 | 【第三方转述】 | 同上 |
| 网页玩家习惯（美英 2,000 人问卷） | 37% 每天玩多次，86% 每周至少玩几次；62% 在网页上玩过后下载或购买过游戏。报告还说玩家对加载时间和包体的容忍度在下降 | 【官方】（Poki 委托的问卷） | [State of Web Gaming 2026](https://poki.com/blog/web-gaming-report-announcement-2026)、[报告摘要](https://gameindustrylibrary.com/documents/the-2026-state-of-web-gaming-report-4ee6fdc260) |
| 典型会话 | 每次 11～20 分钟，一次玩 2～3 款游戏 | 【第三方转述】 | [Geeky Gadgets](https://www.geeky-gadgets.com/most-popular-car-games-drive-mad/) |
| 首次印象 | 10～20 秒内决定要不要继续玩 | 【行业经验】 | [Defold 博客](https://defold.com/2026/11/03/Good-practices-for-web-games-on-Poki/) |
| Poki 的留存门槛（D1 等） | 🆕核实：测试漏斗不考留存（只看时长、CTR、停留、C2P） | 不设 | 【官方】[How testing works](https://developers.poki.com/guide/how-testing-works) |
| 品类趋势 | 官方只公开了赛车类一份 Game Intelligence 报告，别的品类没有可比数据 | 仍无法公开确认（第 9 节第 3 条） | — |

### 3.2 iOS

| # | 指标 | 平台线 | 内部线（提审前）【本项目建议】 | 测法 / 工具 | 来源 |
|---|---|---|---|---|---|
| I1 | 完整性（2.1） | 必须是最终版；不能有占位文字或临时内容；崩溃或有明显技术问题就拒；要先在真机上测过 | 全局搜「占位、TODO、test、lorem、广告占位」命中 0；真机或模拟器跑 10 局，0 崩溃、0 报错 | `rg`；Xcode 控制台；WKWebView 远程调试 | 【官方】[Guidelines 2.1](https://developer.apple.com/app-store/review/guidelines/)（Last Updated: October 16, 2026） |
| I2 | 最低功能（4.2） | 要超出「重新包装的网站」；要有持久的娱乐价值；首次启动下载额外资源前要告知大小并征得同意（4.2.3） | 0 远程加载（Capacitor 不设 `server.url`）；原生能力 ≥3 项；审核备注写明这些功能在哪 | 断网冷启动测试；清单核对 | 【官方】+【行业经验】[jonathas.net](https://www.jonathas.net/web-game-to-iphone-capacitor.html)、[Offlid](https://offlid.com/publish/capacitor-app-to-app-store/) |
| I3 | 重复或垃圾（4.3） | (a) 同一 App 不要用多个 Bundle ID；(b) 和大量已有同类没区别的不收，反复提交可能被移出开发者计划 | A2 ≥4；不在一个月内提交 2 款以上同模板游戏 | A2 盲测记录 | 【官方】 |
| I4 | 4.7 HTML5 小游戏 | 允许 App 内提供不在二进制里的 HTML5/JS 小游戏，但开发者要对内容负责，并遵守 4.7.1～4.7.5 | 本项目不走这条，所有内容打进包里（2.5.2 规定不能下载代码改变功能） | — | 🆕【官方】 |
| I5 | 隐私（5.1.1） | 所有 App 都要在 ASC 元数据和 App 内放隐私政策链接，写明收集什么数据、用途、第三方、保留和删除方式；核心功能不需要账号的，不能强制登录；能注册就必须能在 App 内删除账号 | 有隐私政策页；不做账号系统；有 `PrivacyInfo.xcprivacy` | 清单核对 | 【官方】 |
| I6 | 追踪（5.1.2）与 ATT | 追踪前必须通过 ATT 征得同意；不能把同意追踪作为使用功能或领奖的条件 | 不接广告就不弹 ATT；接广告的顺序是 UMP → ATT → AdMob | 真机走一遍 | 【官方】+【行业经验】 |
| I7 | 内购（3.1.1） | 解锁功能、关卡、货币必须走 IAP；货币不能过期；可恢复的项目要有恢复入口；随机物品要公布概率 | 首版不做内购（最低风险） | — | 【官方】 |
| I8 | 元数据（2.3） | 截图要展示 App 在用的样子，不能只放标题图或启动页（2.3.3）；预告片只能用 App 自身的录屏（2.3.4）；名称 ≤30 字符，不能堆砌关键词（2.3.7）；图标和截图按 4+ 尺度（2.3.8）；不能提别的平台，如「Poki」「Android」（2.3.10） | 元数据里 0 处提到其他平台；截图都是实机画面 | 人工核对 | 🆕【官方】 |
| I9 | 触控与 HIG | 点击区 ≥44×44pt；用安全区；字号可读 | 390 宽最小字号 ≥12px；对比度 ≥4.5:1（A5） | 截图逐张核对 | 【官方】[HIG Games](https://developer.apple.com/design/human-interface-guidelines/designing-for-games) |
| I10 | 构建 | 2026-04-28 起要用 Xcode 26 和 iOS 26 SDK；新年龄分级 4+/9+/13+/16+/18+ | 按要求 | — | 【官方】[Upcoming Requirements](https://developer.apple.com/news/upcoming-requirements/) |

🆕 iOS 休闲和超休闲的行业基准（只作上线后的参照；本项目没有买量预算，不能拿它当提审门槛）：

| 指标 | 中位数 P50 | 较好 P75 | 头部 P90 / P99 或 Top 25 | 来源 |
|---|---|---|---|---|
| D1 留存（全品类，2025） | 约 22% | 略高于 30% | P90 约 40%；P99 64～68% | 【行业经验】GameAnalytics 2026 报告（16,262 款在运营游戏，MAU ≥1k），[Gamigion 转述](https://www.gamigion.com/2026-mobile-pc-gaming-benchmarks-report-by-gameanalytics/)、[报告 PDF](https://investgame.net/wp-content/uploads/2026/01/2026-01-27-2026-mobile-pc-benchmarks_compressed.pdf) |
| D7 留存 | 略低于 4% | 6～7% | P90 11～12%；P99 25% 以上 | 同上 |
| D30 留存 | 0.68～0.79% | 1.6～1.8% | P99 13～15% | 同上（P75 的数字来自 [Innovecs 转述](https://www.innovecsgames.com/blog/mobile-game-retention-benchmarks/)） |
| 单次会话时长 | 3.1～3.5 分钟 | — | P99 22～24 分钟以上 | 同上 |
| 每日会话数 | 3.8～3.9 次 | — | P99 12～14 次以上 | 同上 |
| 每日游玩时长 | 约 12 分钟（北美约 14.45 分钟） | — | P99 94～99 分钟以上 | 同上 |
| 超休闲 / 混合休闲 D1 | 均约 27%（Adjust 2025 全部追踪 App） | — | Top 25（Sensor Tower）：超休闲 D1 38.03%、D7 13.25%、D30 4.63%；混合休闲 40.11%、16.08%、5.86% | 【行业经验】[Innovecs 二手转述](https://www.innovecsgames.com/blog/mobile-game-retention-benchmarks/)；🆕核实：Adjust 2026 报告原文镜像确认全部游戏和超休闲、混合休闲 D1 都是 27%；Sensor Tower 原文仍无法公开确认 |
| 休闲（含解谜、三消）Top 25 | — | — | D1 31.01%、D7 15.20%、D30 7.48% | 单一二手（Sensor Tower 原文未找到） |
| 发行商原型测试线（超休闲，Supersonic） | — | — | CPI <0.30 美元；Android D1 ≥38%；APPU D7（人均前 7 天累计游玩）>2000 秒才进软发布 | 【行业经验】[Supersonic 博客（2021）](https://supersonic.com/learn/blog/the-3-most-important-kpis-for-testing-your-hyper-casual-prototype/)，年份较早 |

可执行换算【本项目建议】：
- iOS 版的「内容体量」要撑得住 D7。按 GameAnalytics P75（D7 6～7%）倒推，至少要有「7 天里每天都有新东西」的结构（每日挑战或 7 天解锁表）。
- 首次会话要 ≥5 分钟，超过 P50 的 3.1～3.5 分钟。

🆕 iOS 常见被拒原因（官方条款 + 公开案例）：

| 条款 | 典型拒审原因 | 预防动作 | 性质 / 来源 |
|---|---|---|---|
| 2.1 | 崩溃；占位文字或空链接；需要登录却没给演示账号 | I1 | 【官方】2025 年性能类拒审 1,354,418 次，排第一（[透明度报告](https://www.apple.com/legal/app-store/transparency/2025/)） |
| 4.2 / 4.2.2 | 「和用手机浏览该网站没有足够区别」（拒审信原文大意），WebView 套壳 | I2；审核备注写清原生功能 | 【官方】条款；拒审原话来自【行业经验】[appsubmitter.io](https://www.appsubmitter.io/blog/webview-app-rejected-guideline-4-2/)、[makeyourapp.live](https://makeyourapp.live/blog/guideline-4-2-minimum-functionality-webview-app-fix) |
| 4.3 | 和已有同类没区别、模板感；同一 App 多个 Bundle ID | I3、A2 | 【官方】2025 年因 4.3 下架 418 款，因 4.1 抄袭下架 279 款 |
| 2.3 | 截图不是实机画面；名称堆关键词；提到 Poki 或 Android | I8 | 【官方】 |
| 5.1.1 | 没有隐私政策，或政策没写第三方 SDK | I5 | 【官方】2025 年法律类拒审 495,673 次 |
| 5.1.2 | 没走 ATT 就追踪；用奖励换同意追踪 | I6 | 【官方】 |
| 3.1.1 | 用兑换码或网页支付解锁内容 | I7 | 【官方】 |
| 公开案例 | 独立开发者用 Capacitor 把网页炮战游戏做成双端：iOS 有 1 轮元数据被拒，一个下午改完。建议预留 1 天给拒审 | — | 【行业经验】[dev.to（2026-11-14）](https://dev.to/cpcai_studio/a-web-game-in-a-native-shell-shipping-to-google-play-and-the-app-store-with-capacitor-in-five-days-5e59)（文章带自家产品推广，只取经验） |

---

## 4. 评分映射（v2 D1～D12，美术优先权重）

> **待对齐新权重文件**：权重取自 `评分权重-美术优先-2026-11-30.md` 的**方案 A（美术 38 / 玩法 30 / 体验技术 32）**，该文件还是草案。如果「制作人 / 项目负责人（Owner）」选了备选 B（38 / 34 / 28：D12 降到 6%，D6、D7 各加 2%），只改下表的「权重」列，目标分和否决项不变。
> - D11 拆成 D11A（美术品质，含 A1～A6 子锚点）和 D11B（声音与题材文字）。工具包还没改，现在先手工算加权分。
> - 证据规则不变：E1 最高只能给 3.5；主观维（D3、D10、D11A）Bot 封顶 4，>4 要有真人证据。

### 4.1 维度目标分

| 维度 | 权重（A） | Poki 目标（上传前） | iOS 目标（提审前） | 对应的平台要求 | 理由 |
|---|---|---|---|---|---|
| **D11A 美术品质** | **30%** | **≥4.0**；A1～A6 每项 ≥3.5；A6 ≥4 | **≥4.0**；A3 要在 1206×2622 下检查 | Poki 终审看画面统一、打磨、原创；缩略图是 CTR 第一因素；iOS 4.3(b) | 「制作人 / 项目负责人（Owner）」定美术第一；Bot 给 4 就是满档，所以 ≥4.0 等于每个子锚点都要拿满 |
| D3 反馈 | 8% | ≥4.0 | ≥4.0 | Poki 终审看 UX 和手感 | 动效是美术的一部分 |
| D1 上手 | 6% | **≥4.5**（首个成果 ≤10 秒，新手首局存活 ≥75 秒） | ≥4.0 | Poki C2P ≥65%，玩家 10～20 秒内决定去留 | 保留底稿：C2P 和第 1 分钟退出决定 Poki 成败 |
| D5 挑战 | 6% | ≥4.0（新手前 60 秒不死） | ≥4.0 | Poki「早期难度墙」 | 保留底稿 |
| D6 决策深度 | 6% | ≥3.5 | ≥4.0 | iOS 4.3「差异化」 | iOS 一次人工审核，靠玩法深度显出不同 |
| D7 内容多样 | 5% | **≥4.0** | **≥4.0** | Poki 平均 5 分钟；iOS 4.2「持久的娱乐价值」 | 现有 MVP 的短板（D7=3） |
| D8 构筑 | 4% | ≥3.5 | ≥4.0 | iOS 要靠局外成长显得「像 App」 | 保留底稿 |
| D9 节奏时长 | 3% | ≥4.0（单局 90～180 秒，败局 ≥45 秒） | ≥4.0 | Player fit 要 25% 的局超过 3 分钟 | 保留底稿 |
| D12 稳定技术 | 10% | **≥4.5**（Inspector 和 P7～P10 全过） | **≥4.5**（真机 0 崩溃） | Poki QA；iOS 2.1 | 底稿和权重文件一致 |
| D2 操控 | 6% | **≥4.5**（必须测触屏画像） | **≥4.5**（真机触屏，44pt） | Poki 以手机玩家为主；iOS HIG | **修正底稿**：底稿是 ≥4，权重文件是 ≥4.5，取较严的权重文件 |
| D10 长期动机 | 6% | ≥4.0（要 E2 证据：结算页显示下一个目标，重开 ≤1 步） | ≥4.0 | Poki 25% 的局超过 3 分钟；iOS D7 | 保留底稿 |
| D4 预警可读 | 5% | ≥4.0 | ≥4.0 | — | 动作类核心维；卡牌和解谜类按类型档案用替代指标 |
| D11B 声音与文字 | 5% | ≥3.5（要有声音；至少有英文界面） | ≥3.5 | Poki 本地化建议 | — |
| **加权总分** | 100% | **≥4.2** | **≥4.3** | — | 底稿的 4.2 / 4.3 保留，口径从简单平均改为加权平均。iOS 高 0.1，因为 4.2 或 4.3 被拒后要大改才能重交，而 Poki 的测试免费、可重复 |
| 玩法组小计（D1、D5～D9） | — | ≥4.0 | ≥4.0 | — | 权重文件 1.1 |
| 全维底线 | — | ≥3.5 | ≥3.5 | — | — |

计算示例：加权总分 = Σ(维度分 × 权重)。如果 D11A = 3.5，其余全部 4.5，加权分 = 0.30 × 3.5 + 0.70 × 4.5 = 4.20。总分刚好够 Poki 线，但 D11A 低于 4.0，**仍判不通过**。这就是「美术底线」的作用。

### 4.2 平台指标与维度的对应（AI 改进时按这张表找维度）

| 平台信号 | 先看的维度 |
|---|---|
| CTR 低（Web fit） | D11A 的 A6，然后 A2 |
| C2P 低 | D12（包体、加载），然后 D1 |
| 时长分布偏左（第 1 分钟就走） | D1、D5、D2 |
| 中段流失 | D7、D10、D8 |
| 转化了，但很快离开 | A6 是否夸大，然后 D5 |
| 终审拒：原创或打磨不够 | A1、A2、A3、D3 |
| iOS 4.2 | D7、D10、D12（原生能力） |
| iOS 4.3 | A2、D6、D7 |
| iOS 2.1 | D12 |

### 4.3 一票否决项（不管分数多高，命中一条就不上传、不提审）

**两个平台都适用**
1. 正常负载有任何报错，或者有崩溃。
2. 和模板或竞品「一眼像」的票数过半（A2 封顶 2.5，登记 P0）。
3. 美术里有 AI 水印、提示词残留或乱码字。
4. 只有中文界面。
5. D11A 低于 4.0，或任一核心维没测。

**Poki**

6. 有外部请求或外链（外链必须走 `PokiSDK.openExternalLink`）。
7. SDK 事件有违规（连发；加载时就触发 `gameplayStart`；广告期间发事件）。
8. 桌面 16:9 没铺满。
9. 隐身模式或开广告屏蔽器时不能玩。
10. 有内购或「去广告」入口；接了第三方广告；自己做广告计时器。
11. 激励按钮是绿色或没有 🎬；没有并列的普通按钮；看激励视频才能推进主线。
12. 有启动品牌页（loading 页放 logo 可以）。
13. 没有静态缩略图（Player fit 前必须有）。

**iOS**

14. 有占位文字或临时内容。
15. 资源从远程加载（`server.url`），或首次启动下载资源时没告知用户。
16. 没有隐私政策链接，或缺 `PrivacyInfo.xcprivacy`。
17. 未经 ATT 就追踪。
18. 解锁内容不走 IAP。
19. 元数据提到其他平台，或截图不是实机画面。
20. 勾选了中国大陆，却没有版号和 ICP 备案。
21. 同一游戏用多个 Bundle ID。

---

## 5. 上线前自检清单

### 5.1 上传 Poki 前（先经「制作人 / 项目负责人（Owner）」批准再上传）
- [ ] 第 3.1 节 P1～P11 全部达到内部线；第 4.3 节否决项 1～13 清零。
- [ ] 加权总分 ≥4.2，D11A ≥4.0；有 L1 证据（含触屏画像），D11A 有真人打分。
- [ ] `PokiSDK.init()` → `gameLoadingFinished()` → 首次输入时 `gameplayStart()`。暂停、菜单、死亡、过关时 `gameplayStop()`。键盘游戏用 ESC 或空格暂停。
- [ ] `localStorage` 包了 try/catch；滚动不会带动父页面；过场可以跳过。
- [ ] 删掉调试工具和测试代码（Clean build）。
- [ ] 静态缩略图：1:1 满版，≥628×628，无文字，主色避开 `#83FFE7`，128px 下仍可辨认。
- [ ] 动态缩略图可以先准备素材（Soft Release 时才上传，全球发布前必须有）。
- [ ] 游戏里有外链的话，要有游戏内隐私政策入口和托管的政策 URL（不能是 Google Doc）。
- [ ] 在 Settings 里最多可以建议 4 个分类（Web fit 用）。
- [ ] 附更新计划或内容路线图（Poki 看「留有成长空间」）。
- [ ] 留好 AI 使用记录：工具、提示词、迭代过程。

### 5.2 提审 iOS 前（先经「制作人 / 项目负责人（Owner）」批准；涉及租 Mac 等花钱项也要先批）
- [ ] 第 3.2 节 I1～I10 全部达标；第 4.3 节否决项 1～5、14～21 清零。
- [ ] 加权总分 ≥4.3，D11A ≥4.0。
- [ ] Xcode 26 加 iOS 26 SDK 构建；断网冷启动可玩；本地存档；触感反馈；评分弹窗。
- [ ] 图标 1024×1024，无 alpha（报错 ITMS-90717 就是 alpha 问题【行业经验】），或使用 Icon Composer 文件。
- [ ] 截图、预告片、元数据按第 6 节准备，先有英文元数据。
- [ ] 隐私：隐私政策 URL；App Privacy 问卷；`PrivacyInfo.xcprivacy`（Capacitor Preferences 用 UserDefaults，理由码 CA92.1【行业经验】）。
- [ ] 填完年龄分级新问卷；Support URL 能打开，并有真实联系方式。
- [ ] 销售范围：不勾中国大陆；欧盟（DSA）和越南按第 7 节的决定处理。
- [ ] 审核备注（≤4000 字节）用英文写清楚：原生功能清单、操作方式、没有登录。
- [ ] 留 1～3 天应对拒审。

---

## 6. 素材规格表

### 6.1 Poki

| 素材 | 规格 | 时机 | 性质 / 来源 |
|---|---|---|---|
| 静态缩略图 | 1:1 满版方图，≥628×628，无边框、留白或黑边，Poki 自己加圆角；尽量无文字（Poki 测试显示玩家更爱无字图）；一个清晰主体，主角用默认皮肤；用动态姿势；对比度高，避开背景色 `#83FFE7`；大小两种尺寸都要能看清；系列作品的缩略图要能看出是一家 | Player fit 测试前必须有 | 🆕【官方】[Game thumbnail](https://developers.poki.com/guide/game-thumbnail) |
| 缩略图修改 | 开发期随时可以改（Web fit 进行中不行）；过了 Web fit 要 Poki 审核；上线后只在有大的内容更新时才换 | — | 🆕【官方】同上 |
| 动态缩略图 | .mp4，1:1，≥1080×1080，≥50fps，4～6 秒，静音，≤100MB；2～3 个镜头，每个 1～2 秒；从静态图开始动起来；尽量无文字；隐藏多余 UI，主体居中；去掉鼠标指针 | Soft Release 时上传，全球发布前必须有 | 🆕【官方】[Your game page](https://developers.poki.com/guide/your-game-page) |
| 动态缩略图制作命令 | `ffmpeg -ss 12 -i gameplay.mov -t 5 -vf "crop=ih:ih,scale=1080:1080,fps=60" -an -c:v libx264 -crf 18 -pix_fmt yuv420p -movflags +faststart out.mp4` | — | 【第三方转述】[Portal Ready](https://portalready.world/portals/thumbnails-and-metadata/) |
| Loading 页 | 可以放工作室 logo 和游戏美术；要有进度条，免得玩家以为卡死 | — | 【官方】 |
| 图标、预告片、文字元数据 | 🆕核实：Poki 页面不用图标和预告片；文字只要后台 Settings 里的描述（主机制和亮点）和最多 4 个建议分类 | — | 【官方】[P4D platform](https://developers.poki.com/guide/p4d-platform) |

### 6.2 App Store

| 素材 | 规格 | 性质 / 来源 |
|---|---|---|
| App 图标 | 1024×1024 方形，不做遮罩（系统加圆角）；App Store 图标不能有 alpha 通道；iOS 26 推荐用 Icon Composer 分层文件（前景用 SVG 或 PNG，背景在 Icon Composer 里设），支持默认、深色、单色三种外观 | 🆕【官方】[HIG App icons](https://developer.apple.com/design/human-interface-guidelines/app-icons)、[Icon Composer](https://developer.apple.com/documentation/Xcode/creating-your-app-icon-using-icon-composer)；无 alpha 这条是【行业经验】（[screenshipper](https://screenshipper.com/blog/ios-app-icon-requirements)） |
| 截图 | 每个尺寸 1～10 张，jpg 或 png，无透明。iPhone 必须有 6.1～6.3 吋（Dynamic Island 中屏）：1179×2556 或 1206×2622；大屏可选：1260×2736、1290×2796、1320×2868；支持 iPad 就要有 13 吋。界面一致时可以只交最高分辨率。要展示游戏在玩的画面（2.3.3），可以叠文字说明 | 【官方】[Screenshot specs](https://developer.apple.com/help/app-store-connect/reference/app-information/screenshot-specifications/)、Guidelines 2.3.3 |
| App Preview 预告片 | 可选；每个尺寸、每种语言最多 3 个；15～30 秒；≤500MB；H.264 格式（.mov/.m4v/.mp4），码率 10～12Mbps，≤30fps；音频为立体声 AAC 256kbps，44.1 或 48kHz；默认封面帧在第 5 秒；只能用 App 自己的录屏（2.3.4）；上传后处理最长 24 小时；预告片总排在截图前面 | 🆕【官方】[App preview specs](https://developer.apple.com/help/app-store-connect/reference/app-information/app-preview-specifications/) |
| 预告片分辨率 | iPhone 全面屏机型都接受：竖屏 886×1920，横屏 1920×886；Home 键机型：1080×1920；iPad：1200×1600 或 1600×1200 | 🆕【官方】同上 |
| 名称 / 副标题 | 名称 2～30 字符；副标题 ≤30 字符 | 🆕【官方】[App information](https://developer.apple.com/help/app-store-connect/reference/app-information/app-information/) |
| 宣传文本 / 描述 / 关键词 | 宣传文本 ≤170 字符（改它不用重新提审）；描述 ≤4000 字符，纯文本；关键词 ≤100 字节，不要重复 App 名，不能用别人的 App 名 | 🆕【官方】[Platform version info](https://developer.apple.com/help/app-store-connect/reference/app-information/platform-version-information) |
| 必填 URL | 隐私政策 URL（iOS 必填）；Support URL（要有真实联系方式）；版权行，例如「2026 本人姓名」 | 🆕【官方】同上 |
| 素材的内容尺度 | 图标、截图、预告片要符合 4+，即使游戏本身分级更高（2.3.8）；不能出现其他平台的名字或图标（2.3.10） | 🆕【官方】 |

美术一稿多用【本项目建议】：
- 主视觉按 2048×2048 方图画，主体居中，四边留出安全区。
- 一张图同时导出：Poki 方图（≥628，无字）；iOS 图标（1024，再简化）；iOS 截图背景（1206×2622 竖屏，可加卖点文字）。
- 动态缩略图和 App Preview 用同一段 60fps 录屏剪：Poki 剪 1:1、4～6 秒、≥50fps；iOS 剪 886×1920、15～30 秒、30fps。

---

## 7. 收款与法务（中国大陆个人独立开发者）


具体收款账户是否开通不写入规则包。平台公开的结算方式、起付线和账期以 2026-11-30 快照中的官方链接为准。

| 项目 | Poki | iOS App Store | 性质 / 来源 |
|---|---|---|---|
| 变现 | 只能用 Poki SDK 广告（插屏和激励）；禁止内购和第三方广告 | 付费下载、IAP、广告（AdMob 等）都可以 | 【官方】 |
| 分成 | 独占合同下：Poki 带来的玩家五五分成；玩家直接找来（搜索、书签、社媒、自己社区）的收入 100% 归开发者。非独占：一次性买断授权费，不分成。都是指示性数字，以合同为准 | 佣金 30%；小企业计划 15%（上一年收入 ≤100 万美元）；中国区自 2026-03-15 起标准 25%、小企业 12% | 【官方】[Working with Poki](https://developers.poki.com/guide/working-with-poki)、[Deal types](https://developers.poki.com/guide/revenue-deal-types)、[Small Business](https://developer.apple.com/app-store/small-business-program/)、[China 调整](https://developer.apple.com/news/?id=dadukodv) |
| 收款方式 | 电汇或 PayPal，币种可选；游戏上线后在 Team settings → Billing 里设置；每个结算周期会锁定账单信息 | 可以直接打到中国大陆银行账户，收人民币（填 CNAPS 码），户名要和开发者账号一致 | 【官方】[Payouts](https://developers.poki.com/guide/payouts-billing)、[银行信息](https://developer.apple.com/cn/help/app-store-connect/manage-banking-information/enter-banking-information/) |
| 现阶段可行方案 | 没有 PayPal，就电汇到「制作人 / 项目负责人（Owner）」本人国内银行的外币账户（要 SWIFT）。每笔约 15～30 美元中间行费，银行可能要求说明资金来源。收入大了以后，考虑持牌跨境收款平台或注册公司 | 直接用人民币卡 | Poki 这一栏是【行业经验】（[WorldFirst](https://www.worldfirst.com.cn/static/contenthub/blog/2026-developer-overseas-payment-guide)、[V2EX](https://www.v2ex.com/t/1065370)）；电汇给中国大陆个人能不能成功，🆕核实后仍**需向 Poki 确认**（附录 A）；国内招行等收境外平台美元电汇可行，首笔或单笔超约 5000 美元可能要做国际收支申报（开发者实测，非官方，[V2EX t/1178393](https://www.v2ex.com/t/1178393)） |
| 起付线、账期 | 没公开（第三方汇总站也确认未公布） | 财月结束后 45 天内付款；有最低付款门槛，不够的累计到下次 | Poki：🆕**需向平台确认**；Apple【第三方转述】（指向官方页） |
| 税表 | 官方文档没写要 W-8BEN 或其他税表（Poki 是荷兰公司，美国表按常理不适用） | 先签付费 App 协议；非美国开发者按问答提示填 W-8BEN（个人）；提交后不能在 ASC 里自己改 | Poki：🆕**需向平台确认**；Apple【官方】[Provide tax info](https://developer.apple.com/help/app-store-connect/manage-tax-information/provide-tax-information/) |
| 美国预扣税 | 不适用（Poki 是荷兰公司），待附录 A 一并确认 | 🆕核实：有开发者转述 Apple 支持的回复「非美国开发者的 App 销售不受美国预扣和申报」（2016，单一二手）；中美协定特许权使用费上限 10%。实际以 ASC 付款报告为准 | 单一二手（[Apple StackExchange](https://apple.stackexchange.com/questions/236830/itunes-connect-tax-form-outside-us)、[IRS 中美协定](https://www.irs.gov/pub/irs-trty/china.pdf)） |
| 中国个税 | 境外收入属于居民个人的综合所得（劳务报酬或特许权使用费，按收入减 20% 计入），要在次年 3 月 1 日～6 月 30 日汇算申报；境外已缴的税可以抵免 | 同左 | 🆕【官方】[财政部 税务总局公告 2020 年第 3 号](https://www.chinatax.gov.cn/chinatax/n810219/n810744/n3752930/n3752974/c5143076/content.html)；按哪类所得申报，🆕核实后仍**需咨询税务机关**（附录 C） |
| 🆕 平台报送收入 | 未见相关说明 | 自 2025 年 7 月起，Apple 按国务院令第 810 号每季度向国家税务总局报送中国开发者的姓名、身份证号、交易笔数、总收入、退款额；要在 ASC「协议 → 合规」里填身份证号 | 【官方】[Apple 810 号令说明](https://developer.apple.com/help/app-store-connect/manage-compliance-information/manage-information-for-state-council-decree-no-810/)、[税务总局公告（中国政府网）](https://www.gov.cn/zhengce/zhengceku/202506/content_7029727.htm) |
| 🆕 AdMob 收款 | 不适用（Poki 禁止第三方广告） | 中国可选电汇或 PayPal Hyperwallet；美元起付 100 美元 | 【官方】[AdMob 收款方式](https://support.google.com/admob/answer/1714397?hl=zh-Hans)、[付款最低限额](https://support.google.com/admob/answer/2772208?hl=zh-Hans) |
| 结汇 | 个人每年有 5 万美元便利化结汇额度 | 收人民币，不涉及 | 【行业经验】 |
| 欧盟 DSA | 不适用 | 所有开发者都要声明是不是 trader。有广告或内购收入的，基本就是 trader，个人要在欧盟商店页公开地址（可用邮政信箱）、电话和邮箱，并上传证明文件。不是 trader 的，商店页会提示消费者权益不适用。不在欧盟上架也要声明 | 🆕【官方】[DSA](https://developer.apple.com/help/app-store-connect/manage-compliance-information/manage-european-union-digital-services-act-trader-requirements/) |
| 越南 | 不适用 | 游戏在越南上架要有游戏许可证 | 🆕【官方】[App information](https://developer.apple.com/help/app-store-connect/reference/app-information/app-information/)；建议不勾越南【本项目建议】 |
| 中国大陆上架 | Poki 不面向中国大陆 | 游戏要 NPPA 审批号（上传 ISBN 核发单或批复、营业执照），App 还要 ICP 备案号，且要和工信部登记的信息一致。个人基本拿不到版号 | 【官方】同上；个人拿不到是【行业经验】（[21cloudbox](https://www.21cloudbox.com/how-to-publish-my-game-in-china.html)、[PocketGamer.biz](https://www.pocketgamer.biz/report-apple-app-store-games-isbns-china/)） |
| 防沉迷、实名 | 不适用 | 只在面向中国大陆用户时适用：网络游戏只能在周五、周六、周日和法定节假日 20～21 点向未成年人提供 1 小时服务；所有游戏都要接入国家防沉迷实名验证系统，不能用游客模式给未实名用户提供服务。不勾中国大陆就不用做 | 🆕【官方】[国新出发〔2021〕14 号](https://www.gov.cn/zhengce/zhengceku/2021-09/01/content_5634661.htm) |
| 隐私 | 游戏有外链时，要有游戏内隐私政策 | 所有 App 都要有隐私政策（5.1.1）；如果收集欧盟用户数据，还要按 GDPR 做同意（UMP） | 【官方】；GDPR 部分是【行业经验】 |
| 网页独占冲突 | 签独占后，同一款游戏的网页版只能放在 Poki | 不冲突，可以同时上 | 【官方】 |

---

## 8. 微信小游戏（🆕 2026-11-30 追加，「制作人 / 项目负责人（Owner）」本人要求）

> 范围：中国大陆**个人主体**、**纯广告变现（IAA）**、单机 H5/Canvas 小游戏。查阅日期都是 2026-11-30。
> - 已有的微信流程细节（注册 18 步、广告点位、违规处罚）见 `configs/`，本节只摘要、更新，并补上评分和等级。
> - 标签沿用全文规则：【官方】【官方·示例】【第三方转述】【行业经验】【本项目建议】【未核实】。

### 8.1 核心结论：微信要不要达到 Poki 和 iOS 的品质标准？

**结论：上架门槛低于 Poki 和 iOS；但想有收入，品质要求不比 Poki 低；合规和性能方面，微信比另外两个平台更严。按「三层」执行：**

| 层 | 微信的要求 | 和 Poki、iOS 比 | 依据 |
|---|---|---|---|
| ① 上架（能不能发布） | 主要是**合规闸门**：资质审核、小游戏备案、小程序备案（ICP）、适龄提示、隐私指引，加 1 个自然日的版本审核。品质只有一条底线：运营规范 3.2.8「完整玩法 + 经过设计的 UI、音效，不是素材堆砌」，以及 3.3「完成品、不崩溃、无严重 bug」 | **比 Poki 和 iOS 宽**：没有 Poki 那样的时长和 C2P 数据闸门，也没有 iOS 4.2/4.3 那样「是否足够独特」的主观审核 | 【官方】[运营规范](https://developers.weixin.qq.com/minigame/product/)、[常见拒绝情形](https://developers.weixin.qq.com/minigame/product/reject.html)、[版本审核](https://developers.weixin.qq.com/minigame/introduction/guide/bbsh.html) |
| ② 拿到流量和收入 | 流量主门槛很低（累计 UV >500）。但平台不给新的 IAA 游戏免费推荐位：新增主要靠买量（效果广告占拉新 62.6%）和社交裂变；激励政策也只按「活跃 >3 分钟」的用户计算 | **跟到 Poki 水平**：首屏和前 1～2 关决定去留（91.5% 的用户有过试玩 1～2 关就弃游的经历），留存决定买量能不能回本 | 【官方】[广告开通](https://developers.weixin.qq.com/minigame/introduction/commercialization/ad/)、[激励政策](https://developers.weixin.qq.com/minigame/introduction/commercialization/)；【第三方转述】[腾讯广告 IAA 峰会 2025-12](https://news.qq.com/rain/a/20251219A070IX00) |
| ③ 合规和性能 | 官方有**性能评分**（启动、运行、网络加权，满分 100，「平台建议」档 = 80 分）。🆕核实：休闲品类总启动耗时「平台建议」高档机 1850ms、中档机 2300ms、低档机 3500ms，比 Poki「10 秒」严得多。还有**主体信用分**：代码包和其他游戏高度相似属于「严重违规」，会扣分并拖累同主体所有游戏；诱导分享、广告误触有一整套处罚 | **比 Poki 和 iOS 更严**（微信独有） | 【官方】[性能评分方法](https://developers.weixin.qq.com/minigame/dev/guide/performance/perf-audit/perf-system-rating-rule.html)、[主体信用分（开放社区官方帖）](https://developers.weixin.qq.com/community/minigame/doc/000448c94a00a0c11b989e92553c01?blockType=2) |

一句话：**能上架 ≠ 能赚钱**。微信版的加权分可以比 Poki 低一档就上架（建议 ≥4.0）；如果要花钱买量，就要回到 Poki 的 4.2 线，美术 D11A ≥4.0（理由见 8.5）。

### 8.2 上架条件（个人主体）

| 项目 | 要求 | 性质 / 来源 |
|---|---|---|
| 主体 | 个人：18 岁以上、中国大陆身份的微信实名用户；主体确认后不能改。一级类目「游戏」选定后不能改，选错只能重新注册 | 【官方】[类目设置](https://developers.weixin.qq.com/minigame/introduction/guide/type.html)；其余见 11-20 文档 |
| 个人能选的类目 | **不能选文化互动、角色类、牌类**。二级类目发布前可以改，发布后不能改。二级类目和内容不符，提审时会被驳回。🆕公司主体：三类都可以选；牌类做纯广告是否仍要版号，没找到官方说法（单一二手说要） | 【官方】[类目设置](https://developers.weixin.qq.com/minigame/introduction/guide/type.html) |
| 内购 | 只有拿到网络出版审批（版号）的游戏才能开虚拟支付。个人拿不到版号，所以**个人 = 纯 IAA** | 【官方】[运营规范 3.3](https://developers.weixin.qq.com/minigame/product/)；个人拿不到版号属【行业经验】 |
| 版号 | IAA 走「情况二：当前及未来均不需要开通虚拟支付」，用「小游戏备案」（IAA 的前置审批，由平台代报主管部门）代替版号 | 【官方】[小游戏备案（2026-11-16 更新）](https://developers.weixin.qq.com/minigame/introduction/guide/nrjs.html)、[资质审核-IAA](https://developers.weixin.qq.com/minigame/introduction/guide/zzsh-iaa.html) |
| 2024 年后版号政策 | 微信官方文档到 11-30 仍是「IAA 走小游戏备案，不需要版号」。2023 年 12 月《网络游戏管理办法（草案征求意见稿）》把「以广告方式获利」写进了网络游戏的定义；🆕核实：**草案到 11-30 没有正式发布**（2024-01 从版署网站撤下后未落地），风险还在。律所列举过 2022 年纯广告休闲游戏因无版号被处罚的案例 | 平台口径【官方】；🆕多源一致（第 9 节第 13 条） |
| 软著 | IAA 只有两种情况必须交：**游戏名含英文或「软件」字样**；涉及品牌或公众人物合作。其余情况交《游戏自审自查报告》，个人要手写正楷签名、写完整日期，「个人」和「本公司」不能混用 | 【官方】[资质审核-IAA](https://developers.weixin.qq.com/minigame/introduction/guide/zzsh-iaa.html)（办结 1～3 个自然日） |
| 小游戏备案 | 写清场景、玩法、功能，并配截图（尺寸和版本要一致）。平台初审 1～2 个工作日，主管部门 10～20 个工作日，被驳回会重新计时。**同名游戏已获批的会被驳回**；名称要和玩法相关；提交后到小程序备案完成前不能改名、不能换主体 | 【官方】[小游戏备案](https://developers.weixin.qq.com/minigame/introduction/guide/nrjs.html) |
| ICP（小程序备案） | 身份证原件照片、人脸核验；收到 12381 短信后 24 小时内核验，否则自动驳回；平台初审 1～2 个工作日，通管局 1～20 个工作日 | 【官方】[小程序备案操作指引（2026-08-18）](https://developers.weixin.qq.com/miniprogram/product/record/guidelines.html) |
| 发布时机 | 🆕核实：以更新较新的小游戏备案专页（2026-11-16）为准：**单机游戏完成小游戏备案即可发布**，之后继续完善小程序备案；**联机游戏必须完成小程序备案才能发布**。版本审核页（2026-04-01）的「等小程序备案」是通用写法。单机承诺是「当前及未来均不处理任何用户个人信息」，接好友排行榜等就按联机提交 | 【官方】[nrjs](https://developers.weixin.qq.com/minigame/introduction/guide/nrjs.html)、[bbsh](https://developers.weixin.qq.com/minigame/introduction/guide/bbsh.html)；单机与排行榜的关系是开发者实测，非官方（[Liam 实录](https://codqor.com/posts/ai-wechat-minigame/)） |
| 适龄提示 | 在 MP 里选 8+、12+ 或 16+，提交审核后，平台在启动页《健康游戏忠告》右侧统一展示。参考标准：8+ 是卡通或手绘画面、无陌生人社交、对抗非写实；16+ 是 3D 写实。**不设置会影响备案时效** | 【官方】[适龄提示](https://developers.weixin.qq.com/minigame/introduction/guide/slts.html)、[小游戏备案 Q3](https://developers.weixin.qq.com/minigame/introduction/guide/nrjs.html) |
| 防沉迷和实名 | **不开虚拟支付的话，平台已统一接入中宣部实名系统，开发者不用操作**；所有小游戏都接入了腾讯健康系统 | 【官方】[中宣部实名认证 FAQ1](https://developers.weixin.qq.com/minigame/introduction/guide/zxbsm.html) |
| 健康游戏忠告、信息标识 | 运营规范要求游戏开始前在显著位置全文登载《健康游戏忠告》；平台启动页已统一展示，适龄图标在它右侧。🆕核实：游戏内**不必再做一页**；**小游戏备案的玩法首图直接用微信启动页截图**（含忠告、适龄标识、游戏名）。游戏内如果自己加，内容必须和后台一致 | 【官方】[适龄提示 Q1～Q5](https://developers.weixin.qq.com/minigame/introduction/guide/slts.html)；首图做法是开发者实测，非官方（[Liam 实录](https://codqor.com/posts/ai-wechat-minigame/)） |
| 隐私 | 提审时要填用户隐私保护指引。单机承诺「不处理任何个人信息」时，不用设隐私模式 | 【官方】[版本审核](https://developers.weixin.qq.com/minigame/introduction/guide/bbsh.html)；不设隐私模式的说法沿用 11-20 文档 |
| 微信认证 | 🆕核实：**个人可以认证**（腾讯客服有个人流程）。**个人不认证也能发布，但不能被搜索、不能分享**；非个人主体必须认证才能发布和提交小程序备案。费用每次申请付一次、不论成败；金额第三方写个人 30 元、机构 300 元，有效期一年 | 【官方】[认证特权（腾讯客服）](http://kf.qq.com/faq/170109quaQbu170109AJnArI.html)、[个人认证流程](https://kf.qq.com/faq/231114eyInYR23111463uqeM.html)；金额多源一致（[人人都是产品经理 2026-11-25](https://www.woshipm.com/share/6499934.html)） |
| 版本审核 | 正常 1 个自然日；首版不能加急；加急要累计注册用户 >5000，每季度 2 次。「苹果开发者账号」是必填项（填邮箱就行） | 【官方】[版本审核](https://developers.weixin.qq.com/minigame/introduction/guide/bbsh.html) |
| 名称、头像、简介 | 名称不能是「小游戏」「斗地主」这类通用词，要两个词以上组合；简介要写明功能点，并和名称有关联；头像要清晰，和名称、简介一致，不能有腾讯或微信标识；白底头像要加有色边框；名称命中保护词要 1～3 个工作日 | 【官方】[常见拒绝情形 1.2](https://developers.weixin.qq.com/minigame/product/reject.html)、[名称/头像](https://developers.weixin.qq.com/minigame/introduction/guide/name.html) |
| 资质审核常见驳回原因 | 名称或主体和材料不一致；「个人」和「本公司」混用；章不对；签名不是本人或用了连笔；缺日期 | 【官方】[资质审核-IAA](https://developers.weixin.qq.com/minigame/introduction/guide/zzsh-iaa.html) |
| 版本审核常见驳回原因 | 不是完成品，或者崩溃、闪退、按钮没反应（3.3）；诱导分享或关注（3.2.1）；**功能页里广告展示比例超过 50%**、广告遮挡功能（3.2.2）；多媒体自动播放（3.5.2）；浮层关不掉（3.6.2）；只是素材堆砌，或者简单玩法大量复制、名称和内容无关（运营规范 3.2.8） | 【官方】[常见拒绝情形](https://developers.weixin.qq.com/minigame/product/reject.html)、[运营规范](https://developers.weixin.qq.com/minigame/product/) |
| 包体 | **主包 ≤4MB；主包加分包总计 ≤30MB**；普通分包不限大小；独立分包 ≤4MB。不想兼容老版本，可以屏蔽基础库 2.1.0 以下 | 【官方】[分包加载（2026-04-09）](https://developers.weixin.qq.com/minigame/dev/guide/base-ability/subPackage/useSubPackage.html) |
| 首屏建议 | 首包只放首屏资源；首屏资源**不建议从远程 CDN 拉**；可以用「封面图插件」，首包只画一张静态图 | 【官方】[优化建议](https://developers.weixin.qq.com/minigame/dev/minigame-testtool/Evaluation_Criteria/suggestion) |
| 整体时长 | 不被驳回的话，注册到能发布约 3～5 周，瓶颈是备案；有个人开发者的真实案例用了 2 个多月 | 【行业经验】（11-20 文档，[猫普上架记录](https://maplezz.com/blog/%E6%88%91%E7%9A%84%E5%BE%AE%E4%BF%A1%E5%B0%8F%E6%B8%B8%E6%88%8F%E4%B8%8A%E6%9E%B6%E6%B5%81%E7%A8%8B%E6%B3%A8%E6%84%8F%E8%BF%99%E5%87%A0%E7%82%B9)） |

### 8.3 评分与等级（微信有哪些「分」）

| 体系 | 内容 | 作用 | 性质 / 来源 |
|---|---|---|---|
| **性能评分**（上线后在 MP「研发工具箱 → 性能监控」里看，要手动开通） | 普通游戏按启动、运行、网络三类加权。权重：首帧耗时 7、内存 Crash 率 7、代码包下载 6、代码注入 6、Request 失败率 6、Download 失败率 6、内存均值 5、Crash 时运行时长 5、FPS 3、卡顿率 3。每个指标按档位给分：**优秀 = 95 分，平台建议 = 80 分，达标 = 60 分**，档位之间线性插值。得分 <90 的指标，系统会给优化建议 | 官方说启动时长「将显著影响用户打开留存率」；和推荐流量的关系**没公开** | 【官方】[指标与评分方法](https://developers.weixin.qq.com/minigame/dev/guide/performance/perf-audit/perf-system-rating-rule.html)、[评测标准](https://developers.weixin.qq.com/minigame/dev/guide/performance/perf-mesure)；和流量的关系🆕核实后仍无法公开确认 |
| 品类评测标准（2024-08-05 版） | 分大盘、休闲、角色、棋牌、动作、竞技、其他七类，每类按 iOS 和 Android 的高、中、低档机给出「优秀 / 平台建议 / 达标」三档。官方示例：总启动耗时 优秀 1800ms、平台建议 2200ms、达标 2750ms。🆕核实（读官方图表）：**休闲品类总启动耗时 高档机 1500 / 1850 / 2350ms，中档机 1900 / 2300 / 2900ms，低档机 2850 / 3500 / 4400ms**（优秀 / 平台建议 / 达标）；原先写的搜索摘要数字作废。图表未标明是 iOS 还是 Android | 内部验收用「平台建议」档 | 【官方】[休闲品类标准](https://developers.weixin.qq.com/minigame/dev/guide/performance/perf-mesure/20240805/perf-mesure-xiuxian)（第 9 节第 16 条） |
| 开发期测法 | PerfDog：启动用录屏分帧，取 10 次平均；运行完成主流程对局 5～10 分钟，每种机型测 3 组取平均，内存取峰值。也可以用小游戏云测试 | 内部验收的测法 | 【官方】[评测标准](https://developers.weixin.qq.com/minigame/dev/guide/performance/perf-mesure) |
| 云测试性能等级（出海小游戏标准，2026-10-28） | 启动、运行、兼容三项得分：平均 ≥85 且三项都 ≥75 是「高性能」；平均 70～85 是「中性能」；平均 <50 是「性能不达标」。兼容性项：黑屏率达标线 5%，JSError 和启动失败都是优秀 0、达标 1 | 这是**出海**标准，国内版能否照用仍无法公开确认，可当内部参考 | 【官方】[出海云测试标准](https://developers.weixin.qq.com/minigame/dev/minigame-testtool/Evaluation_Criteria/overseas-standard.html) |
| 首屏打开留存 | 官方给的参考：小游戏整体 Android 首屏留存率约 80%（含非首次启动），首次打开的留存「明显更低」 | 对应 Poki 的 C2P | 【官方】[启动时序与关键指标](https://developers.weixin.qq.com/minigame/dev/guide/performance/perf-action-start) |
| **主体信用分** | 按主体名下所有账号计算：当天无违规 +1 分；每款「创意小游戏」+5～20 分，上限 150 分。等级：**优秀 ≥91**（24 小时快速过审、封禁减免 3 天、新能力内测）、一般 71～90、信用差 51～70（审核延长 7～30 天、不能进新游扶持）、极差 0～50。**「代码包内容与其他游戏高度相似」属于严重违规** | 一个游戏违规会拖累同主体所有游戏 | 【官方】[开放社区官方帖 2019-05](https://developers.weixin.qq.com/community/minigame/doc/000448c94a00a0c11b989e92553c01?blockType=2)、[权益生效帖 2019-07](https://developers.weixin.qq.com/community/develop/article/doc/00022eb1930f50e873891103b57813)、[运营规范 3.5](https://developers.weixin.qq.com/minigame/product/)；细则条目【第三方转述】（[游戏陀螺转载](https://www.youxituoluo.com/521464.html)）；🆕核实：没查到 2026 年的修订公告，仍按官方帖执行，是否调整**仍无法公开确认** |
| **创意小游戏**（品质认证） | 🆕核实（官方计划页 11-30 在线）：发布后在 MP「成长 → 创意游戏」申请；**品鉴团按玩法、剧情、音美、完成度评估，再由数万名资深玩家大众评审**。激励：创意标识；**种子用户是新游的 10 倍**；**单日广告流水 200 万元以下部分分成提到 70%**；安卓内购分成 70% 加广告金配赠；抄袭投诉优先处理。抄袭和换皮会被驳回或取消。通过率只有 2019 年的约 2.3% | 微信唯一公开的「品质评级」，**最接近 Poki 终审**，美术（音美）是评审维度 | 【官方】[创意鼓励计划](https://mp.weixin.qq.com/minigame/yuanchuang/index.html)；通过率【第三方转述】（[GameLook 2019-08](http://www.gamelook.com.cn/2019/08/369604/)） |
| 优选合作计划（流量主，2021 年资料） | 已开通流量主、非「牌」品类；测试不少于 14 个自然日，任意连续 7 天同时满足：活跃用户 ≥5000、新增次留 ≥15%、新增七留 ≥5% | 2021 年的旧政策，只作参照 | 【官方】[腾讯广告培训 PDF 2021-11](https://training.tencentads.com/uploads/202111/fEH5T02U_ZMpR0R.pdf) |
| 🆕 高潜微信小游戏（现行，微信广告代投孵化） | 潜力新游戏（累计原始流水 ≤2000 万元）满足任一即可报名：**连续 6 天 DAU ≥5000、活跃时长 ≥1500 秒、注册次留 ≥20%、注册七留 ≥10%**；或买量 30 日拟合 ROI >0.55（连续 3 天，日耗 5000 元）。服务费为代投消耗的 2%～4%，签约预付 5 万元保证金 | 官方现行、可量化的留存线 | 【官方】[高潜小游戏代投服务](https://ad.weixin.qq.com/docs/144) |
| 推荐位、搜索、「我的小程序」的门槛 | 官方没公开推荐、搜索、游戏圈的分级门槛（🆕核实后仍**无法公开确认**）。游戏圈的新建独立圈只给企业申请；违规会被「限制搜索」「禁搜」；🆕个人不做微信认证就不能被搜索 | — | 门槛：仍无法公开确认；游戏圈只给企业是【第三方转述】（[游戏圈文档](https://developers.weixin.qq.com/minigame/dev/guide/open-ability/game-club.html)） |
| 平台公开数据（2026 年开发者大会） | 小游戏月活超 5 亿，人均日时长超过 60 分钟；IAA 月活 4 亿，年流水超百万的产品 1400 多款，人均每月玩 7.5 款 IAA 小游戏，18～45 岁占 70%、女性占 60%；有社交玩法的游戏活跃留存 88%，大盘是 66% | 品类和用户画像参考 | 【第三方转述】（[GameLook 2026-05](http://www.gamelook.com.cn/2026/05/594052/)、[DataEye / 腾讯新闻](https://news.qq.com/rain/a/20260527A06EP700)、[游戏日报](https://news.yxrb.net/2026/0528/7000.html)） |
| IAA 用户行为（腾讯营销洞察 2025-12） | 消除类渗透率 56.9%，单次多在 10～30 分钟；拉新渠道里效果广告占 62.6%；**91.5% 的用户有过试玩 1～2 关就弃游的经历**，主要原因是素材和内容不符、加载慢、难度失衡、强制广告；案例：《找个喵》把两关从黑白改成彩色后，次留 +1% | 美术和首屏直接影响留存 | 【第三方转述】（[DataEye 整理](https://news.qq.com/rain/a/20251219A070IX00)） |
| 行业买量线 | 2025 年休闲 IAA 常见说法是「次留 ≥40%、7 留 ≥15%」，也有保守口径「次留 ≥25%、7 留 ≥8%」 | 只作参照；🆕内部改用官方高潜线（次留 20%、七留 10%） | 单一二手（只看到搜索摘要） |

### 8.4 变现与收款（个人主体）

> 🆕公司主体：企业流量主按半月出结算单，**只收增值税专用发票（6% 或 3%）**，腾讯收到发票和盖章结算单后 30 个工作日内付款；开 1% 专票是否被接受，官方没写【官方：[结算及发票](https://ad.weixin.qq.com/docs/281)、[企业开票](https://ad.weixin.qq.com/docs/82)】。内购要版号，现金分成 60%【官方：[激励政策概要](https://developers.weixin.qq.com/minigame/introduction/commercialization/)】。

| 项目 | 内容 | 性质 / 来源 |
|---|---|---|
| 流量主门槛（满足一条即可） | ① 累计 UV >500，且无刷粉、无严重违规；② 开通内置游戏圈、有有效活跃，并发过 5 篇官方帖；③ 同一**公司**主体下已有满一季度变现的流量主。资格次日刷新 | 【官方】[广告开通（2026-04-01）](https://developers.weixin.qq.com/minigame/introduction/commercialization/ad/) |
| 个人能不能开流量主 | 可以（个人只能走 IAA） | 【官方】（11-20 文档引用[结算规则](https://ad.weixin.qq.com/docs/281)） |
| 分成 | IAA 现金激励 **50%**（创意小游戏等特殊类型除外）。另有**广告金**（只能用来投广告，不是现金）：买量或视频号加热带来的、累计活跃超过 3 分钟的新用户，可选「1～30 天广告流水的 40%」或「1～180 天的 35%」 | 【官方】[激励政策概要（2026-10-23）](https://developers.weixin.qq.com/minigame/introduction/commercialization/) |
| 结算 | 现金半月一结（每月 16 日、1 日发起，约 13 天到账）；广告金 T+2，有效期 365 天，只能同主体使用。个人：开户名必须是本人，**腾讯代扣个税并代征增值税**，不用开发票，不用手动提现，没有最低金额 | 【官方】[激励政策](https://developers.weixin.qq.com/minigame/introduction/commercialization/)、[结算规则](https://ad.weixin.qq.com/docs/281) |
| 广告规范（摘要） | 激励视频看完才给奖励（`isEnded`）；入口要写明「看广告」；不能自动播；一屏最多 1 个广告位；广告不能挡住或贴着按钮；不能自己做关闭按钮；不能做「付费去广告」；Banner 改用 `wx.createCustomAd`；IAA 单机建议设 `disableFallbackSharePage:true`。违规会扣未结算收入，严重的冻结或永久终止 | 【官方】（11-20 文档 2.1～2.2 已逐条附链接） |
| 和 Poki、iOS 比 | **三个平台里对中国大陆个人最友好**：人民币直接到卡，税由腾讯代扣。Poki 要外币电汇；iOS 要先签协议、填 W-8BEN | 【本项目建议】 |

### 8.5 三平台对比表

| 维度 | Poki | iOS App Store | 微信小游戏（个人 IAA） | 微信相对 Poki/iOS |
|---|---|---|---|---|
| 准入方式 | 数据闸门（Playtest → Player fit → Web fit）加人工终审，2025 年只新上 227 款 | 一次人工审核，2025 年拒审率约 23% | 合规闸门（资质 → 小游戏备案 → ICP → 适龄）加 1 天版本审核 | **放宽**（品质不设数据闸门），但**合规更严** |
| 包体和启动 | 首包 ≤5MB、总量 ≤8MB（指导值）；加载超过 10 秒会流失 | 本地打包；首次下载资源要告知用户 | **主包 ≤4MB、总量 ≤30MB（硬限制）**；休闲品类总启动「平台建议」高 1850 / 中 2300 / 低 3500ms | **更严**（启动时间） |
| 性能评分 | Inspector 告警，无分数 | 无分数（崩溃就拒） | 官方 100 分制性能分，内部线 ≥80 | **微信独有** |
| 时长和留存 | 平均 ≥5 分钟（终审建议），C2P ≥65%；不考留存 | 无门槛 | 无上架门槛；激励只算活跃超过 3 分钟的用户；现行高潜线：次留 ≥20%、七留 ≥10%、活跃时长 ≥1500 秒 | 上架**放宽**，赚钱要**跟到 Poki 水平** |
| 原创和美术 | 模板或换皮不算原创；缩略图决定 CTR | 4.1/4.3 | 3.2.8「不是素材堆砌」；代码包高度相似算严重违规；创意小游戏（通过率约 2.3%）评美术 | 上架**放宽**；买量 CTR 和首屏留存要**跟到 Poki 水平**；查重**更严** |
| 语言和画幅 | 至少有英文；桌面 16:9 铺满 | 英文元数据（不上中国区时） | 中文即可；手机竖屏或横屏固定（`deviceOrientation`）；不用做 16:9 | **放宽** |
| 广告 | 只能用 Poki SDK；激励按钮非绿色、带 🎬 | 用 AdMob 要 ATT 加 UMP | 官方组件；广告占比不超过 50%；有整套误触和诱导处罚 | 规则一样细，**处罚更重** |
| 分享 | 无 | 无 | 禁止强制、暗示、利益诱导分享 | **微信独有** |
| 合规 | 内容安全 | 隐私、ATT、DSA | 小游戏备案、ICP、适龄提示、健康游戏忠告、名称唯一、名称含英文要软著；版号政策有风险 | **更严** |
| 收款 | 电汇或 PayPal（对中国大陆个人需向 Poki 确认） | 人民币到卡，要 W-8BEN | 人民币半月结，腾讯代扣税 | **最友好** |
| 和 Poki 网页独占是否冲突 | — | 不冲突 | 🆕大概率不冲突（Poki 定义的「网页」是浏览器里跑 HTML5 的渠道），合同措辞要写明 | — |

> 🆕 Steam 列没有并进上表（Steam 是付费 PC 渠道，口径不同）。五平台速览见统一标准第 0 节「平台对比速览」，细节见统一标准第 13 节。

### 8.6 微信版立项检查清单
- [ ] 先过第 2 节的通用清单（美术先行闸门、剪影、模板对比照样做）。**不做的项**：16:9 铺满、英文界面、Poki SDK 事件。
- [ ] 名称：纯中文（含英文就要软著）；两个词以上组合，和玩法相关；提交备案前先查重（同名已获批会被驳回，备案提交后改不了名）。
- [ ] 二级类目：个人不能选角色、牌类、文化互动；选和玩法一致的（休闲或动作等）。
- [ ] 变现：只做 IAA；不做内购入口和「付费去广告」；激励视频不能作为主线唯一出口。
- [ ] 方向：竖屏单手优先（微信主流画像；属【行业经验】），在 `game.json` 里固定方向。
- [ ] 包体预算：主包 ≤4MB（内部目标 ≤2MB），首屏资源全放主包，其余放分包。
- [ ] 社交：至少设计 1 个合规的社交点（擂台、排行、好友助力），**但不能用利益诱导分享**。官方数据显示，有社交玩法的游戏活跃留存 88%，大盘是 66%【第三方转述】。
- [ ] 适龄定位：8+（卡通或手绘、无陌生人社交）最省事。
- [ ] 时间预算：备案 3～5 周（🆕单机版小游戏备案通过即可发布）；开流量主还要先攒到 UV >500。
- [ ] 🆕首发做**单机**（不接排行榜等处理用户信息的功能），二期再按联机补排行榜和隐私指引。
- [ ] 🆕按**创意小游戏**标准立项：玩法差异化、音美、完成度，上线后申请（分成 50% → 70%）。
- [ ] 花钱项都要先经「制作人 / 项目负责人（Owner）」批准：🆕个人微信认证（约 30 元/年；**不认证就不能被搜索和分享**，建议做）、买量。

### 8.7 微信版验收门槛表

| # | 指标 | 平台线 | 内部线【本项目建议】 | 测法 / 工具 | 来源 |
|---|---|---|---|---|---|
| W1 | 主包 / 总包 | 主包 ≤4MB，总量 ≤30MB（硬限制） | 主包 ≤2MB；首屏不依赖 CDN | 开发者工具「代码依赖分析」，或 `du` | 【官方】 |
| W2 | 总启动耗时（首次冷启动） | 🆕核实，休闲品类（优秀 / 平台建议 / 达标）：高档机 1500 / 1850 / 2350ms；中档机 1900 / 2300 / 2900ms；低档机 2850 / 3500 / 4400ms | 高档机 ≤1850ms、中档机 ≤2300ms、低档机 ≤3500ms（「平台建议」档）；代码包下载中档机 ≤750ms、代码注入中档机 ≤150ms | PerfDog 录屏分帧取 10 次平均，或小游戏云测试；上线后看 MP 性能分 | 【官方】[休闲品类标准](https://developers.weixin.qq.com/minigame/dev/guide/performance/perf-mesure/20240805/perf-mesure-xiuxian) |
| W3 | 性能总分 | 优秀 95 / 平台建议 80 / 达标 60 | 上线后 ≥80；任一单项 ≥60 | MP「性能监控」 | 【官方】 |
| W4 | FPS、卡顿、内存 | 按品类标准；出海云测参考：中档机 FPS「平台建议」56、卡顿率 0%、内存峰值 700MB | 中档机 FPS ≥56；卡顿率 0；内存峰值 ≤300MB（H5 2D 小游戏） | PerfDog 跑 5～10 分钟主流程，每机型 3 组 | 【官方】出海标准；内存阈值【本项目建议】 |
| W5 | 兼容性 | 出海标准：JSError 0（达标线 1）、黑屏率达标线 5% | JSError 0、黑屏 0、启动失败 0 | 云测试或真机 | 【官方】 |
| W6 | 首个成果 | 无官方线（91.5% 的用户有过试玩 1～2 关就弃游的经历） | 首个成果 ≤10 秒；第 1 关通关率（中档）≥90% | rubric D1 | 【第三方转述】+【本项目建议】 |
| W7 | 时长 | 激励只按活跃超过 3 分钟的用户计算 | 真人首次会话 ≥5 分钟的人 ≥50% | 真人录屏 | 【官方】+【本项目建议】 |
| W8 | 留存（上线后，有买量时） | 🆕核实，现行官方高潜线：次留 ≥20%、七留 ≥10%、活跃时长 ≥1500 秒（连续 6 天，DAU ≥5000） | 次留 ≥20%、七留 ≥10% 才放量；低于 15% / 5% 就停投回炉 | MP 数据助手 | 【官方】[高潜小游戏代投](https://ad.weixin.qq.com/docs/144) |
| W9 | 广告合规 | 广告占比不超过 50%；看完才发奖；一屏最多 1 个广告位；不自动播；不挡按钮 | 逐条 0 违规；新手前 2 局不弹插屏 | 截图人工核对 | 【官方】 |
| W10 | 分享合规 | 不强制、不暗示、不利益诱导分享；分享卡片和内容一致 | 0 违规 | 人工核对 | 【官方】 |
| W11 | 完整性 | 完成品，不崩溃、无严重 bug；浮层能关；多媒体不自动播放 | 正常负载 0 报错 | kit 的 D12 | 【官方】 |
| W12 | 原创（查重） | 代码包和其他游戏高度相似算严重违规；不能是素材堆砌 | A2 ≥4；同一模板不用在两款以上上线游戏 | A2 盲测加代码对比 | 【官方】 |

### 8.8 微信版评分映射（美术优先方案 A，待对齐新权重文件）

权重和 4.1 节相同。目标分分两档：「上架」（只求过审、开流量主、自然流量试水）和「买量」（要花钱推广之前，需「制作人 / 项目负责人（Owner）」批准）。

| 维度 | 权重 | 微信·上架 | 微信·买量前 | 和 Poki/iOS 比 | 理由 |
|---|---|---|---|---|---|
| D11A 美术 | 30% | ≥3.5 | **≥4.0** | 上架放宽，买量跟 Poki | 平台不卡美术；但素材和内容不符是弃游主因，彩色化能提次留，买量 CTR 也靠美术 |
| D3 反馈 | 8% | ≥3.5 | ≥4.0 | 同上 | — |
| D1 上手 | 6% | **≥4.5** | **≥4.5** | 跟 Poki | 1～2 关弃游、首屏留存 |
| D5 挑战 | 6% | ≥4.0 | ≥4.0 | 跟 Poki/iOS | 「难度失衡」是弃游主因之一 |
| D6 决策 | 6% | ≥3.5 | ≥3.5 | 低于 iOS | 微信主流是轻休闲 |
| D7 多样 | 5% | ≥3.5 | ≥4.0 | 买量跟 Poki | 七留要靠新内容 |
| D8 构筑 | 4% | ≥3.0 | ≥3.5 | 放宽 | 轻休闲不靠构筑 |
| D9 节奏 | 3% | ≥4.0 | ≥4.0 | 跟 Poki | 激励只算活跃超过 3 分钟的用户 |
| D12 稳定 | 10% | **≥4.5**，且官方性能分 ≥80 | **≥4.5**，且性能分 ≥80 | **更严**（多了官方性能分） | 启动时长影响打开留存 |
| D2 操控 | 6% | ≥4.5（真机触屏） | ≥4.5 | 跟 Poki/iOS | 只有触屏 |
| D10 长期动机 | 6% | ≥3.5 | ≥4.0 | 买量跟 Poki | 七留、回流 |
| D4 预警 | 5% | ≥3.5 | ≥4.0 | — | 动作类才是核心维 |
| D11B 声音和文字 | 5% | ≥3.5（中文即可，**要有音效**） | ≥3.5 | 语言放宽；音效是 3.2.8 的硬要求 | — |
| **加权总分** | 100% | **≥4.0** | **≥4.2** | 上架低于 Poki 一档；买量等于 Poki | 上架没有数据闸门，可以先低成本试水；花钱前要按 Poki 线 |
| 全维底线 | — | ≥3.0 | ≥3.5 | — | — |

**微信一票否决项**（命中就不提审；序号接 4.3 节）：

22. 正常负载有报错，或者崩溃、闪退、按钮没反应（3.3）。
23. 「一眼像」模板或其他游戏（A2 ≤2.5），或者代码包和其他游戏高度相似（严重违规，会扣主体信用分）。
24. 素材堆砌：没有经过设计的 UI 或没有音效（3.2.8）。
25. 主包超过 4MB，或首屏资源依赖远程 CDN。
26. 有内购、充值入口，或「付费去广告」（个人主体）。
27. 强制、暗示或利益诱导分享；分享卡片和内容不符。
28. 广告：功能页广告占比超过 50%；看完前就发奖或看完不发；自动播放；一屏 2 个以上广告位；广告挡住或贴着按钮；自己做关闭按钮。
29. 名称含英文却没软著；用通用词命名；名称和玩法无关。
30. 个人主体选了角色、牌类或文化互动类目；二级类目和内容不符。
31. 没设置适龄提示，或没填隐私保护指引。
32. 有赌博或类似涉赌元素（老虎机等），或随机抽取诱导付费（3.2.5）。

### 8.9 微信版上线前自检清单（提审前先经「制作人 / 项目负责人（Owner）」批准）
- [ ] 8.7 节 W1～W12 全部达标；8.8 节否决项 22～32 清零；加权分 ≥4.0（准备买量的话 ≥4.2，且 D11A ≥4.0）。
- [ ] 资质审核（IAA 情况二）已通过；自审自查报告是手写正楷签名，有完整日期，「个人」和「本公司」没混用。
- [ ] 小游戏备案已获主管部门通过。🆕核实：**单机版**到这一步即可发布，小程序备案（ICP）随后补齐；联机版（含排行榜等处理用户信息的功能）要等 ICP 备案号下发再发布。
- [ ] 适龄提示审核通过；隐私保护指引已填写；苹果开发者账号一栏已填。
- [ ] 🆕核实：《健康游戏忠告》由平台启动页展示，游戏内不必另做；**备案玩法首图用微信启动页截图**；游戏名在代码、截图、文案、后台四处一字不差。
- [ ] 🆕个人微信认证已完成（经「制作人 / 项目负责人（Owner）」批准），否则游戏不能被搜索和分享。
- [ ] 头像清晰，和名称、简介一致，无腾讯或微信标识；白底头像要加有色边框；简介写明玩法功能点。
- [ ] 真机测过 iOS 和 Android 各至少 1 台中档机；PerfDog 或云测的启动耗时达到 W2。
- [ ] 广告位按 W9 自查（如果流量主还没开通，就先不放广告代码；关闭时要隐藏入口）。
- [ ] 开流量主后马上填结算信息（开户名要和本人一致）；收入变化同步给「财务人员」。
- [ ] 主体信用分保持在「一般」以上：不连续提交会被驳回的版本，不同模板批量上架。


---

## 9. 核实结果表（🆕 2026-11-30 逐条核实，「制作人 / 项目负责人（Owner）」要求「把剩下的都查明白」）

> 原第 9 节「未核实与冲突清单」的 21 条全部重查，查阅日期都是 **2026-11-30**。
> - 证据等级：**官方确认**（平台或政府原文）、**多源一致**（两个以上独立来源说法一致，含官方间接说明）、**单一二手**（只有一个非官方来源）、**仍无法公开确认**（公开渠道查不到，要问平台或专业人士）。
> - 「开发者实测，非官方」表示来源是开发者公开的亲身记录。
> - 标「需向平台确认」的，咨询草稿放在第 11 节附录（**只是草稿，未发送**；发送要先经「制作人 / 项目负责人（Owner）」批准）。

### 9.1 逐条结果

| # | 问题 | 结论 | 证据等级 | 来源（均 11-30 查阅） | 对立项的影响 |
|---|---|---|---|---|---|
| 1 | Poki 能否打款给中国大陆个人；电汇到大陆个人账户能否成功 | Poki 官方只写「电汇或 PayPal，币种自选，上线后在 Team settings → Billing 填，结算周期内锁定」。团队资料里要填「居住国家」。开发者条款（2026-06-22 版）**没有国家限制条款**，按荷兰法管辖。没查到任何公开的「中国大陆个人收到 Poki 打款」实例。国内银行收美元电汇本身可行：招行等能收境外平台汇款，单笔或首笔超过约 5000 美元可能被要求做国际收支申报（开发者实测，非官方） | 仍无法公开确认（**需向平台确认**） | [Payouts & billing](https://developers.poki.com/guide/payouts-billing)、[P4D platform](https://developers.poki.com/guide/p4d-platform)、[P4D 条款 PDF](https://app.poki.dev/20260622_Poki_for_Developers_Terms_and_Conditions.pdf)；电汇经验：[V2EX t/1178393](https://www.v2ex.com/t/1178393)、[V2EX t/847350](https://www.v2ex.com/t/847350) | 签 Poki 合同前必须问清（附录 A）。收款路径先按「招行等能收 SWIFT 美元的本人账户」准备；PayPal 没开通不影响电汇 |
| 2 | Poki 要不要 W-8BEN 等税表；起付线和结算周期 | 官方没公布起付线、账期，也没写税表。两家第三方汇总站（Portal Ready 2026-10、ManaLens 2026-11-24）也写「Poki 未公布门槛和周期」。W-8BEN 是美国表，Poki 是荷兰公司，按常理不需要，但官方没写 | 仍无法公开确认（**需向平台确认**） | [Payouts & billing](https://developers.poki.com/guide/payouts-billing)、[Portal Ready 收款对比](https://portalready.world/portals/portal-payouts-compared/)、[ManaLens](https://manalens.dev/stores/poki) | 不影响立项；签约时问清（附录 A），结果交「财务人员」 |
| 3 | Poki 有没有留存（D1 等）门槛；品类趋势 | **Poki 测试漏斗不考留存**：Player fit 只看时长（平均 ≥3 分钟且 ≥25% 的局超过 3 分钟），Web fit 看 CTR、页面停留、C2P 三项。对照：**CrazyGames Basic Launch 要看 D1 留存**，并从 2026-11-23 起加上 CTR，共 4 项。Poki 分品类趋势数据没公开 | 官方确认（留存不考）；品类趋势仍无法公开确认 | [How testing works](https://developers.poki.com/guide/how-testing-works)、[Web fit test](https://developers.poki.com/guide/web-fit-test)、[CrazyGames 文档首页](https://docs.crazygames.com/)、[Basic Launch Guide](https://docs.crazygames.com/resources/basic-launch-metrics/) | Poki 版不用为 D1 加专门设计，重点是时长、缩略图和 C2P；同一款游戏走 CrazyGames 时要补「第二天回来的理由」（存档、每日挑战） |
| 4 | Web fit 测试时长 | **冲突仍在**：「How testing works」写约 7 天（忙时更久），「Web fit test」写 3～5 天（看玩家量多快达标）。两页 11-30 仍是这样 | 官方确认（两页冲突） | 同上两页 | 排期一律按 **7 天**；测试开始后不能中途停 |
| 5 | 微信小游戏算不算 Poki 独占范围内的「网页」 | 官方列出的独占范围是「浏览器 / 开放网页、Discord、YouTube Playables」，理由是「Discord 和 YouTube Playables 在浏览器里运行 HTML5，所以算网页」；明确不在范围内的是「Steam、手机应用商店、主机」。微信小游戏跑在微信自己的运行时里（没有 DOM，不是浏览器），不在列表里，按官方定义推断**大概率不算**；第三方（Cinevva 2026-07）也把它当独立平台。但合同原文没公开，抖音小游戏、TapTap H5 也同样没写 | 多源一致（推断）；合同措辞仍需确认（**需向平台确认**） | [Revenue & deal types](https://developers.poki.com/guide/revenue-deal-types)、[Working with Poki](https://developers.poki.com/guide/working-with-poki)、[Cinevva 微信小游戏指南](https://app.cinevva.com/blog/2026-07-19-wechat-mini-games-guide-for-developers-outside-china) | 可以按「Poki 网页独占 + 微信、抖音小游戏同步」规划，但**签约前把「微信、抖音小游戏、TapTap H5、自建网站」逐项写进合同**（附录 A）。TapTap 的 H5 路线是网页包，风险最高，在确认前先不走 |
| 6 | Poki 缩略图以外的素材和文字规格 | 静态缩略图：1:1 满版、≥628×628、无文字、无边框、避开 `#83FFE7`，开始 Player fit 前必须有。**动态缩略图**：1080×1080 以上、1:1、≥50fps、4～6 秒、静音 mp4、≤100MB，Soft Release 时加，**全球上线前必须有**。文字：后台 Settings 里填描述（主机制和亮点，Poki 会改写成 SEO 版本）和最多 4 个建议分类。官方没有图标、预告片规格（Poki 页面不用这两样） | 官方确认 | [Game thumbnail](https://developers.poki.com/guide/game-thumbnail)、[Your game page](https://developers.poki.com/guide/your-game-page)、[P4D platform](https://developers.poki.com/guide/p4d-platform) | 素材清单只做 3 样：静态方图、动态方图、描述；第 6.1 节的规格已一致 |
| 7 | Adjust、Sensor Tower 分品类留存 | Adjust《Gaming App Insights Report 2026》（2025 年数据）：全部游戏 **D1 留存 27%**，与 2024 年持平；混合休闲、超休闲 D1 都是 27%，在各子类里最高；家庭类从 18% 升到 23%。D7、D30 分品类数字（例如全部游戏 13% / 5%、超休闲 8% / 2%）只在转述里看到。Sensor Tower 原文未找到 | D1：多源一致（报告原文镜像 + 转述）；D7/D30：单一二手；Sensor Tower：仍无法公开确认 | [Adjust 报告 PDF 镜像（investgame.net）](https://investgame.net/wp-content/uploads/2026/03/2026-03-26-gaming-app-insights-report-2026_wp.pdf)、[GameDevReports 摘要](https://gamedevreports.substack.com/p/adjust-gaming-app-insights-report) | iOS 和 Google Play 版的内部 D1 线用 **≥27%**（大盘均值）作「及格」，≥35% 才考虑买量【本项目建议】 |
| 9 | AdMob 能不能电汇到中国大陆个人账户 | **能**。AdMob 收款方式表里「中国」：电汇适用、PayPal Hyperwallet 适用，支票和 EFT 不适用。美元账户起付 **100 美元**，满 10 美元可选收款方式；提交税务信息门槛 0 美元 | 官方确认 | [AdMob 收款方式](https://support.google.com/admob/answer/1714397?hl=zh-Hans)、[付款最低限额](https://support.google.com/admob/answer/2772208?hl=zh-Hans) | iOS、Google Play 的广告收入路径打通，不依赖 PayPal |
| 10 | 2～4 款小游戏做成合集 App，是否更容易过 4.3 | 官方 4.3(a)：同一类 App 的不同版本「考虑合成一个 App」，不要拆多个 Bundle ID；4.7：App 里可以提供 HTML5 小游戏，但要有索引和元数据，并对内容负责。**官方没说合集能降低 4.3(b) 风险**；第三方一致认为合集本身不违规，但每款要真有区别，整体还要过 4.2「app-like」 | 多源一致（官方条款 + 第三方解读） | [App Review Guidelines 4.2、4.3、4.7](https://developer.apple.com/app-store/review/guidelines/)、[Michael Tsai 2024-04](https://mjtsai.com/blog/2024/04/08/allowing-ios-game-emulators-and-mini-apps/) | iOS 可以做合集，但不是「捷径」：每款都要过本文 4.1 节的目标分；资源全打包进 App，不走 4.7 的下载模式 |
| 11 | 本队 Bot 分数和 Poki 实测的换算 | 网上查不到，只能自己校准。方法见 9.2 | — | — | 第一款上 Poki 的游戏同时承担「校准」任务 |
| 12 | Poki Inspector 能不能不登录就用 | 官方：「直接访问 Inspector 时，打开游戏文件夹上传即可」；已上传到 P4D 的版本也能从后台打开。本次只读检查：`inspector.poki.dev` 直接返回 200，没有跳转登录，页面里「Sign In」只是导航链接（没实际上传测试） | 官方确认 + 本地只读验证 | [Poki Inspector 文档](https://developers.poki.com/guide/inspector)、https://inspector.poki.dev/ | P7 的 SDK 事件检查可以用 Inspector 的 Event Log，不需要账号；上传的是本地构建，不算提交平台 |
| 13 | IAA 纳入版号管理的正式文件是否生效 | 2023-12《网络游戏管理办法（草案征求意见稿）》**到 11-30 没有正式发布**；2024-01 从版署网站撤下后一直没落地（媒体报道）。微信官方 2026-11-16 仍是「IAA 走小游戏备案」。风险提示：律所文章列举 2022 年广东肇庆有纯广告休闲游戏因「未取得版号」被处罚 | 多源一致（官方现行流程 + 媒体 + 律所） | [微信小游戏备案](https://developers.weixin.qq.com/minigame/introduction/guide/nrjs.html)、[GameLook 2024 十大新闻](http://www.gamelook.com.cn/2025/01/561686/)、[曼昆律所 2025-07](https://www.mankunlaw.com/insights/shao-shi-wei-lu-shi-yi-wen-du-dong-shang-jia-yi-kuan-mian-fei-you-xi-xu-yao-qu-de-you-xi-ban-hao-ma/) | 维持「个人 IAA 走小游戏备案」；不要做任何收费、充值、付费去广告。政策一变，个人主体可能整条线停掉，所以**国内不押单一平台** |
| 14 | 微信发布时机（两页冲突） | **以新页为准**：小游戏备案页（2026-11-16）写明「**单机游戏完成小游戏备案即可发布上线**，后续继续完善小程序备案；**联机游戏必须完成小程序备案**才能发布」。版本审核页（2026-04-01）和接入指南的「备案完成后才能发布」是通用写法。注意：单机承诺是「当前及未来均不涉及任何用户个人信息处理」，做好友排行榜等功能就要按联机提交并填隐私指引（开发者实测，非官方） | 官方确认（以更新日期较新的专页为准） | [小游戏备案](https://developers.weixin.qq.com/minigame/introduction/guide/nrjs.html)、[版本审核](https://developers.weixin.qq.com/minigame/introduction/guide/bbsh.html)、[接入指南](https://developers.weixin.qq.com/minigame/introduction/guide/)、[Liam 实录 2026-11-09](https://codqor.com/posts/ai-wechat-minigame/) | 首发版本做**单机**（不接排行榜），备案通过就能上线，比原计划快 1～20 个工作日；小程序备案随后补齐，长期不补会被限制搜索和新增用户 |
| 15 | 个人主体能否、要否做微信认证 | **个人可以认证**（腾讯客服有个人认证流程）。**个人不认证也能发布，但不能被搜索、不能分享**；只有完成认证才获得这两项能力。非个人主体必须认证才能发布、才能提交小程序备案。费用：腾讯客服页只写「每次申请付一次审核费、不论成败」，金额没写；第三方写个人 30 元、机构 300 元，有效期一年 | 官方确认（能否、权益）；金额：多源一致（第三方） | [小程序微信认证有哪些特权（腾讯客服）](http://kf.qq.com/faq/170109quaQbu170109AJnArI.html)、[个人认证流程（腾讯客服）](https://kf.qq.com/faq/231114eyInYR23111463uqeM.html)、[微信认证（小游戏指引）](https://developers.weixin.qq.com/minigame/introduction/guide/wxrz.html)、[人人都是产品经理 2026-11-25](https://www.woshipm.com/share/6499934.html) | 微信版靠社交和搜索拉新，**不认证等于没有分享和搜索**，所以要做认证；这是花钱项（约 30 元/年），要「制作人 / 项目负责人（Owner）」批准 |
| 16 | 休闲品类中、低档机启动档位 | 官方休闲品类评测标准（2024-08-05 版）图表已读到。**总启动耗时（首次冷启动，优秀 / 平台建议 / 达标）：高档机 1500 / 1850 / 2350ms，中档机 1900 / 2300 / 2900ms，低档机 2850 / 3500 / 4400ms**。代码包下载：高 430/630/850、中 520/750/1000、低 650/930/1250ms；代码注入：高 35/100/140、中 55/150/220、低 110/350/540ms；FPS 均值（普通模式）高 59/58/55、中 59/57/50、低 55/48/35；卡顿率中档机 0.5%/1.5%/3.5%。注：页面有 iOS、Android 两节，这张是页面首图，未标明属于哪个系统。出海云测标准能否用于国内版，官方没写 | 官方确认（图表）；系统归属和出海标准适用性仍无法公开确认 | [休闲品类评测标准](https://developers.weixin.qq.com/minigame/dev/guide/performance/perf-mesure/20240805/perf-mesure-xiuxian)（图表文件 https://res8.wxqcloud.qq.com.cn/wxdoc/9b528f80-0cc7-4229-ba69-d2c8157cccb9.png ） | W2 改用休闲品类表的「平台建议」档（高 1850、中 2300、低 3500ms），比原来用的通用示例（2200ms）**更严** |
| 17 | 性能分、信用分和推荐、搜索流量的关系；推荐位分级门槛 | 官方只说启动耗时「显著影响用户打开留存率」；信用分官方帖写「信用差」不能参加新游扶持、审核延长。**性能分和推荐流量的定量关系、推荐位或搜索的分级门槛都没公开**。公开可量化的只有：微信广告「高潜微信小游戏」代投孵化的报名线（见第 19 条） | 仍无法公开确认（**可向平台咨询，但不保证有答复**） | [性能评分方法](https://developers.weixin.qq.com/minigame/dev/guide/performance/perf-audit/perf-system-rating-rule.html)、[主体信用分官方帖](https://developers.weixin.qq.com/community/minigame/doc/000448c94a00a0c11b989e92553c01?blockType=2)、[高潜小游戏代投](https://ad.weixin.qq.com/docs/144) | 性能分照「平台建议」档做，不指望它直接换流量；流量靠留存数据和创意认证 |
| 18 | 创意小游戏现行标准和通过率；信用分 2026 年是否调整 | 官方「创意鼓励计划」页 11-30 仍在线：发布后在 MP「成长 → 创意游戏」申请；**品鉴团按玩法、剧情、音美、完成度评估，再加数万名资深玩家大众评审**。激励：创意标识、**10 倍于新游的种子用户**、**单日广告流水 200 万元以下部分分成提到 70%**、安卓内购分成 70% 和广告金配赠、抄袭投诉优先处理。通过率只有 2019 年公开的约 2.3%；2026-08 有文章称「1500 多款申请、35 款通过」，但来源不明，可能是旧数据。信用分没查到 2026 年的修订公告 | 计划内容：官方确认；通过率：单一二手（旧）；信用分调整：仍无法公开确认 | [微信小游戏创意鼓励计划](https://mp.weixin.qq.com/minigame/yuanchuang/index.html)、[GameLook 2019-08](http://www.gamelook.com.cn/2019/08/369604/)、[巨游工坊 2026-08（单一来源）](https://juyougf.com/articles/20260803-wechat-creative-minigame-program.html)、[主体信用分官方帖](https://developers.weixin.qq.com/community/minigame/doc/000448c94a00a0c11b989e92553c01?blockType=2) | **创意认证是个人 IAA 唯一能「用品质换流量和分成」的官方通道**（50% → 70%），和本队「美术优先」方向一致。立项就按创意认证标准做：玩法差异化 + 音美 + 完成度 |
| 19 | 现行留存门槛 | 官方现行公开门槛：微信广告「高潜微信小游戏」代投孵化，潜力新游戏（累计原始流水 ≤2000 万元）满足任一即可报名：**连续 6 天 DAU ≥5000、活跃时长 ≥1500 秒、注册次留 ≥20%、注册七留 ≥10%**；或买量 30 日拟合 ROI >0.55（连续 3 天，日耗 5000 元）。服务费是代投消耗的 2%～4%，签约要预付 5 万元保证金。2021 年优选计划（次留 15%、七留 5%）是旧口径。「次留 ≥40%、7 留 ≥15%」只有搜索摘要 | 高潜门槛：官方确认；40/15：单一二手 | [高潜微信小游戏代投服务](https://ad.weixin.qq.com/docs/144)、[腾讯广告培训 2021-11](https://training.tencentads.com/uploads/202111/fEH5T02U_ZMpR0R.pdf) | W8 内部线改为 **次留 ≥20%、七留 ≥10%**（官方高潜线）才考虑放量；低于 15% / 5% 停投回炉 |
| 20 | IAA 游戏内是否还要自己登载《健康游戏忠告》 | 官方：适龄提示审核通过后，平台在**启动页《健康游戏忠告》右侧**统一展示适龄图标，即启动页已经全文展示忠告。开发者实测（2026-11-09）：备案曾因「适龄提示标记、《健康游戏忠告》信息不全、不准确或不一致」被驳回；处理办法是后台适龄先审核通过，**玩法首图直接截微信启动页**（带忠告、适龄标识和游戏名），游戏内不再重复做；游戏内若自己加，内容必须和后台一致 | 多源一致（官方 + 开发者实测，非官方） | [适龄提示设置指引 Q1～Q5](https://developers.weixin.qq.com/minigame/introduction/guide/slts.html)、[Liam 实录](https://codqor.com/posts/ai-wechat-minigame/) | 游戏内不必另做忠告页；**备案材料首图用启动页截图**；游戏名在代码、截图、文案、后台四处一字不差 |
| 21 | 上线微信小游戏是否违反 Poki 网页独占 | 同第 5 条 | 同第 5 条 | 同第 5 条 | 同第 5 条 |

**汇总**：
- **已确认（含官方确认、多源一致）**：3（不考留存）、4（冲突本身）、5/21（大概率不冲突，合同待写明）、6、7（D1）、9、10、12、13、14、15、16、18（计划内容）、19、20。
- **仍需向平台或专业人士确认**：1、2（Poki 打款和税表）、5/21（独占合同措辞）、8（个税所得类别）、17（推荐流量门槛）。草稿见第 11 节。
- **网上查不到，用自家数据校准**：11（见 9.2）。

### 9.2 Bot 分数和 Poki 实测的校准方法（第 11 条）

目的：让 v2 rubric 的加权分和代理指标（D1 首个成果时间、Bot 模拟会话时长）能预测 Poki 的 C2P 和平均时长，减少「上传后才发现不过」。

1. **样本**（共 3 组，每组都用同一版 kit 打分）：
   - **自家游戏**：《示例闪避游戏》、《示例经营模拟》网页版、肉鸽迷你高尔夫，以及已被所有平台拒绝的 示例记忆解谜（作「不及格」锚点）。每款至少 2 个版本。
   - **Poki 已上线游戏**：在 Poki 公开页面选同品类 8～12 款，一半是首页或品类页靠前的，一半是品类页靠后的（只玩、不下载代码），按同一 rubric 打分，得到「上线线」的分数分布。Poki 官方公布的均值（C2P 约 70%、平均 6 分钟以上）作为这组的整体参照。
   - **CrazyGames Basic Launch 数据**（如果「制作人 / 项目负责人（Owner）」批准先走 CrazyGames）：平台会给时长、D1、C2P、CTR 四项对标结果，可以当第二个真实数据源。
2. **真实数据怎么拿**：Poki 的 Playtest（10 段录像）和 Player fit（500 人、约 5 小时）都免费、可重复，但要先注册 Poki for Developers 并上传——**属于对外动作，要「制作人 / 项目负责人（Owner）」批准**。每个版本记录：Player fit 平均时长、>3 分钟的局占比；进入 Web fit 后再记 CTR、停留、C2P 三项得分。
3. **对应关系**：
   - 时长：Bot 新手画像的模拟会话时长 ↔ Player fit 平均时长。
   - C2P：kit 测的「打开到首个 `gameplayStart` ≤10 秒的比例」和加载时长 ↔ Web fit 的 C2P。
   - CTR：缩略图网格盲选进前 3 的比例（A6）↔ Web fit 的 CTR 得分。
   - 总体：加权分 ↔ 「是否通过 Player fit / Web fit」。
4. **计算**：每对指标先画散点，样本 ≥6 个版本后做简单线性回归（或分档：加权分 4.0 / 4.2 / 4.4 各档的通过率）。样本 <6 时只记录，不改门槛。
5. **改门槛的规则**：如果加权分 ≥4.2 的版本在 Player fit 里有 2 次以上没过，把 Poki 内部线提高 0.1，并找出漏判的维度；反过来，4.0～4.2 的版本连续过了，就保持 4.2，不下调（Poki 终审还看原创和品质）。
6. **负责人**：「产品经理」排期和记录；「前端开发」出埋点日志；kit 打分由评测 Bot 跑；「市场发行」每月汇总一次，回写本节。

---

## 10. 来源列表（全部在 2026-11-30 查阅）

**Poki 官方**
- https://developers.poki.com/guide/how-testing-works
- https://developers.poki.com/guide/player-fit-test
- https://developers.poki.com/guide/web-fit-test
- https://developers.poki.com/guide/reading-results
- https://developers.poki.com/guide/requirements-quality
- https://developers.poki.com/guide/easy-access
- https://developers.poki.com/guide/web-engine
- https://developers.poki.com/guide/inspector
- https://developers.poki.com/guide/sdk-html5
- https://developers.poki.com/guide/what-we-look-for
- https://developers.poki.com/guide/content-player-safety
- https://developers.poki.com/guide/final-review
- https://developers.poki.com/guide/release-process
- https://developers.poki.com/guide/game-thumbnail
- https://developers.poki.com/guide/your-game-page
- https://developers.poki.com/guide/working-with-poki
- https://developers.poki.com/guide/revenue-deal-types
- https://developers.poki.com/guide/payouts-billing
- https://poki.com/blog/2025-at-poki-a-year-in-review
- https://poki.com/blog/game-intelligence-car-games
- https://poki.com/blog/web-gaming-report-announcement-2026

**Apple 官方**
- https://developer.apple.com/app-store/review/guidelines/ （Last Updated: October 16, 2026）
- https://www.apple.com/legal/app-store/transparency/2025/
- https://developer.apple.com/help/app-store-connect/reference/app-information/app-information/
- https://developer.apple.com/help/app-store-connect/reference/app-information/platform-version-information
- https://developer.apple.com/help/app-store-connect/reference/app-information/screenshot-specifications/
- https://developer.apple.com/help/app-store-connect/reference/app-information/app-preview-specifications/
- https://developer.apple.com/design/human-interface-guidelines/app-icons
- https://developer.apple.com/documentation/Xcode/creating-your-app-icon-using-icon-composer
- https://developer.apple.com/design/human-interface-guidelines/designing-for-games
- https://developer.apple.com/news/upcoming-requirements/
- https://developer.apple.com/help/app-store-connect/manage-tax-information/provide-tax-information/
- https://developer.apple.com/cn/help/app-store-connect/manage-banking-information/enter-banking-information/
- https://developer.apple.com/help/app-store-connect/manage-compliance-information/manage-european-union-digital-services-act-trader-requirements/
- https://developer.apple.com/app-store/small-business-program/
- https://developer.apple.com/news/?id=dadukodv

**微信官方（🆕）**
- https://developers.weixin.qq.com/minigame/product/ （运营规范，2026-11-03）
- https://developers.weixin.qq.com/minigame/product/reject.html
- https://developers.weixin.qq.com/minigame/introduction/guide/type.html
- https://developers.weixin.qq.com/minigame/introduction/guide/zzsh-iaa.html
- https://developers.weixin.qq.com/minigame/introduction/guide/nrjs.html （2026-11-16）
- https://developers.weixin.qq.com/miniprogram/product/record/guidelines.html
- https://developers.weixin.qq.com/minigame/introduction/guide/bbsh.html
- https://developers.weixin.qq.com/minigame/introduction/guide/slts.html
- https://developers.weixin.qq.com/minigame/introduction/guide/zxbsm.html
- https://developers.weixin.qq.com/minigame/introduction/guide/name.html
- https://developers.weixin.qq.com/minigame/product/renzheng.html
- https://developers.weixin.qq.com/minigame/dev/guide/base-ability/subPackage/useSubPackage.html
- https://developers.weixin.qq.com/minigame/dev/guide/performance/perf-audit/perf-system-rating-rule.html
- https://developers.weixin.qq.com/minigame/dev/guide/performance/perf-audit/perf-system-overview.html
- https://developers.weixin.qq.com/minigame/dev/guide/performance/perf-mesure
- https://developers.weixin.qq.com/minigame/dev/guide/performance/perf-mesure/20240805/perf-mesure-xiuxian
- https://developers.weixin.qq.com/minigame/dev/minigame-testtool/Evaluation_Criteria/overseas-standard.html
- https://developers.weixin.qq.com/minigame/dev/minigame-testtool/Evaluation_Criteria/suggestion
- https://developers.weixin.qq.com/minigame/dev/guide/performance/perf-action-start
- https://developers.weixin.qq.com/minigame/introduction/commercialization/ （2026-10-23）
- https://developers.weixin.qq.com/minigame/introduction/commercialization/ad/
- https://developers.weixin.qq.com/minigame/dev/guide/open-ability/game-club.html
- https://developers.weixin.qq.com/community/minigame/doc/000448c94a00a0c11b989e92553c01?blockType=2 （主体信用分官方帖）
- https://developers.weixin.qq.com/community/develop/article/doc/00022eb1930f50e873891103b57813
- https://ad.weixin.qq.com/docs/281 （结算规则）
- https://training.tencentads.com/uploads/202111/fEH5T02U_ZMpR0R.pdf （腾讯广告培训，2021）

**🆕 第二次核实新增（官方）**
- https://developers.poki.com/guide/payouts-billing 、https://developers.poki.com/guide/p4d-platform 、https://developers.poki.com/guide/game-thumbnail 、https://developers.poki.com/guide/your-game-page 、https://developers.poki.com/guide/inspector 、https://inspector.poki.dev/
- https://app.poki.dev/20260622_Poki_for_Developers_Terms_and_Conditions.pdf
- https://docs.crazygames.com/ 、https://docs.crazygames.com/payouts/ 、https://docs.crazygames.com/resources/basic-launch-metrics/
- https://developer.apple.com/help/app-store-connect/manage-compliance-information/manage-information-for-state-council-decree-no-810/
- https://www.gov.cn/zhengce/zhengceku/202506/content_7029727.htm 、https://www.gov.cn/zhengce/zhengceku/2020-01/22/content_5471604.htm
- https://support.google.com/admob/answer/1714397?hl=zh-Hans 、https://support.google.com/admob/answer/2772208?hl=zh-Hans
- https://developers.weixin.qq.com/minigame/introduction/guide/ 、https://developers.weixin.qq.com/minigame/introduction/guide/wxrz.html
- http://kf.qq.com/faq/170109quaQbu170109AJnArI.html
- https://mp.weixin.qq.com/minigame/yuanchuang/index.html
- https://ad.weixin.qq.com/docs/144

**🆕 第二次核实新增（第三方 / 开发者实测）**
- https://portalready.world/portals/portal-payouts-compared/ 、https://manalens.dev/stores/poki
- https://app.cinevva.com/blog/2026-07-19-wechat-mini-games-guide-for-developers-outside-china
- https://investgame.net/wp-content/uploads/2026/03/2026-03-26-gaming-app-insights-report-2026_wp.pdf 、https://gamedevreports.substack.com/p/adjust-gaming-app-insights-report
- https://apple.stackexchange.com/questions/236830/itunes-connect-tax-form-outside-us
- https://mjtsai.com/blog/2024/04/08/allowing-ios-game-emulators-and-mini-apps/
- https://www.v2ex.com/t/1178393 、https://www.v2ex.com/t/847350
- https://codqor.com/posts/ai-wechat-minigame/
- https://www.woshipm.com/share/6499934.html
- http://www.gamelook.com.cn/2025/01/561686/
- https://juyougf.com/articles/20260803-wechat-creative-minigame-program.html

**微信相关第三方（🆕）**
- http://www.gamelook.com.cn/2026/05/594052/
- https://news.qq.com/rain/a/20260527A06EP700
- https://news.yxrb.net/2026/0528/7000.html
- https://news.qq.com/rain/a/20251219A070IX00
- https://www.youxituoluo.com/521464.html
- http://www.gamelook.com.cn/2019/01/347107/
- http://www.gamelook.com.cn/2019/08/369604/
- https://www.mankunlaw.com/insights/shao-shi-wei-lu-shi-yi-wen-du-dong-shang-jia-yi-kuan-mian-fei-you-xi-xu-yao-qu-de-you-xi-ban-hao-ma/
- https://kf.qq.com/faq/231114eyInYR23111463uqeM.html
- https://maplezz.com/blog/%E6%88%91%E7%9A%84%E5%BE%AE%E4%BF%A1%E5%B0%8F%E6%B8%B8%E6%88%8F%E4%B8%8A%E6%9E%B6%E6%B5%81%E7%A8%8B%E6%B3%A8%E6%84%8F%E8%BF%99%E5%87%A0%E7%82%B9

**中国官方**
- https://www.gov.cn/zhengce/zhengceku/2021-09/01/content_5634661.htm （国新出发〔2021〕14 号）
- https://www.chinatax.gov.cn/chinatax/n810219/n810744/n3752930/n3752974/c5143076/content.html （境外所得个税公告）
- https://www.irs.gov/pub/irs-trty/china.pdf （美国 IRS 中美税收协定）

**行业与第三方**
- GameAnalytics 2026 Benchmarks：https://investgame.net/wp-content/uploads/2026/01/2026-01-27-2026-mobile-pc-benchmarks_compressed.pdf
- https://www.gamigion.com/2026-mobile-pc-gaming-benchmarks-report-by-gameanalytics/
- https://www.innovecsgames.com/blog/mobile-game-retention-benchmarks/
- https://supersonic.com/learn/blog/the-3-most-important-kpis-for-testing-your-hyper-casual-prototype/
- https://gameindustrylibrary.com/documents/the-2026-state-of-web-gaming-report-4ee6fdc260
- https://www.geeky-gadgets.com/most-popular-car-games-drive-mad/
- https://portalready.world/portals/thumbnails-and-metadata/
- https://portalready.world/builds/measuring-time-to-first-frame/
- https://defold.com/2026/11/03/Good-practices-for-web-games-on-Poki/
- https://www.jonathas.net/web-game-to-iphone-capacitor.html
- https://offlid.com/publish/capacitor-app-to-app-store/
- https://www.appsubmitter.io/blog/webview-app-rejected-guideline-4-2/
- https://makeyourapp.live/blog/guideline-4-2-minimum-functionality-webview-app-fix
- https://dev.to/cpcai_studio/a-web-game-in-a-native-shell-shipping-to-google-play-and-the-app-store-with-capacitor-in-five-days-5e59
- https://screenshipper.com/blog/ios-app-icon-requirements
- https://www.21cloudbox.com/how-to-publish-my-game-in-china.html
- https://www.pocketgamer.biz/report-apple-app-store-games-isbns-china/
- https://www.worldfirst.com.cn/static/contenthub/blog/2026-developer-overseas-payment-guide
- https://www.v2ex.com/t/1065370

---

## 11. 附录：向平台和税务机关咨询的草稿（🆕 2026-11-30；只是草稿，未发送）

> 以下草稿**都没有发送**。发送前要「制作人 / 项目负责人（Owner）」确认收件地址、署名和内容；发送属于对外动作，本文件不构成批准。草稿里的「[ ]」是要「制作人 / 项目负责人（Owner）」填写的内容。

### 附录 A：致 Poki 开发者支持（英文；对应第 9 节第 1、2、5、21 条）

- 渠道：Poki for Developers 后台里的支持入口，或 Poki 开发者页面公布的联系方式（发送前由「制作人 / 项目负责人（Owner）」确认）。
- 主题：Pre-agreement questions: payouts to an individual developer in mainland China, tax forms, and the scope of web exclusivity

> Hello Poki Developer Support team,
>
> I am an individual game developer based in mainland China (Chongqing). I am preparing HTML5 games for the Poki testing process and would like to clarify a few points before any agreement is offered:
>
> 1. Payouts: Can Poki pay an individual (not a company) resident in mainland China by wire transfer in USD to a personal bank account in China (SWIFT)? Are there any country restrictions or required documents (ID, proof of address, invoice)?
> 2. Tax and billing: Does Poki require any tax form (for example W-8BEN or a Dutch/EU form) from a non-EU individual? Is there a minimum payout amount, and how long is a payment cycle (monthly, quarterly)? Do you issue self-billing invoices?
> 3. Web exclusivity scope: Under a web-exclusive agreement, may the same game also be released as (a) a WeChat Mini Game, (b) a Douyin (TikTok China) Mini Game, (c) a TapTap mini game packaged for the TapTap app, and (d) a native iOS / Android app? Would a TapTap "H5 mini game" or a page on my own website count as "web"?
> 4. Web fit test duration: one guide page says about 7 days and another says 3 to 5 days. Which should I plan for?
>
> Thank you very much for your help.
>
> Best regards,
> [「制作人 / 项目负责人（Owner）」的英文姓名]
> [Poki for Developers 团队名或游戏名]


> 1. Payouts: Can Poki pay a mainland China company by USD wire transfer (SWIFT) to the company's own foreign-currency bank account in China? Are there any country restrictions or required documents (business licence, bank letter, invoice)?

### 附录 B：致微信小游戏（开发者助手转人工 / 微信开放社区提问；中文；对应第 17 条及上线细节）

- 渠道：MP 后台「开发者助手 → 转人工」，或微信开放社区小游戏专区发帖（发帖是公开动作，也要先批准）。
- 标题：个人主体 IAA 单机小游戏的几个上线问题

> 您好，这里是个人主体小游戏开发者，计划做纯广告变现（IAA）的单机小游戏，想确认以下几点：
>
> 1. 单机承诺「当前及未来均不涉及任何用户个人信息处理」的游戏，能否使用开放数据域的好友排行榜？如果要用，是否必须改为联网模式提交备案并设置隐私指引？
> 2. 个人主体未做微信认证时，小游戏不能被搜索和分享。完成个人认证后，这两项能力是否立即生效？认证费用和有效期以哪里为准？
> 3. 性能监控里的性能评分，是否会影响推荐、搜索或新游种子用户的分配？有没有公开的参考门槛？
> 4. 创意小游戏申请是否对主体类型（个人 / 企业）有要求？个人主体通过后，「单日广告流水 200 万元以下分成提升至 70%」是否同样适用？
>
> 谢谢！

### 附录 C：跨境收款与预提税（通用提示）

跨境收款与预提税请按所在司法辖区与平台最新结算条款向专业税务顾问确认。公开规则包不收录某一主体的居民身份、结算路径或公司税务身份。

### 附录 D：致 CrazyGames 财务（英文；只在「制作人 / 项目负责人（Owner）」决定走 CrazyGames 时使用）

- 渠道：finance@crazygames.com（官方 Payouts 页公布的地址）。
- 主题：Tipalti payouts to an individual in mainland China

> Hello CrazyGames Finance team,
>
> I am an individual developer in mainland China. Before submitting a game, I would like to confirm whether Tipalti can pay an individual in China by USD wire transfer to a personal bank account, and which tax form the Tipalti wizard will ask for. If payouts to China are not supported, can I keep "Hold Payments" and receive monthly self-billing invoices until a supported method is available?
>
> Thank you,
> [「制作人 / 项目负责人（Owner）」的英文姓名]

---

## 12. Steam（🆕 2026-11-30，指向统一标准第 13 节）

Steam 内容不在本文重复，以统一标准 `configs/` 第 13 节为准。要点：
Steam 加权总分：Demo（含 Next Fest 前）≥4.2，正式发售 / EA ≥4.5；发售前真人 5 小时试玩证据为硬性条件；ST5 ≥3 人、ST6 ≥4 人、ST7 ≥3 人；首发 Windows 64 位；首发语言英文 + 简体中文。具体账号、收款与税表不写入规则包。（2026-11-30 快照）
- 方案 A 权重不变；主观维合计 49%、Bot 最高 4 分，纯 Bot 加权上限约 4.51，所以 S2 的 4.5 实际必须靠真人评分校准。
- 官方硬事实：$100 / 款、21 天等待、商店页审核约 3～5 个工作日（预留 7 个）、「即将推出」≥2 周、退款 14 天 / 2 小时、截图 ≥5 张实机 1920×1080、胶囊只许美术 + 游戏名、AI 内容必须披露、禁止广告变现、Next Fest 每款一次。来源链接见统一标准 13.2。
- 所有对外动作（Steamworks、付 $100、开商店页、上传构建、报名 Next Fest、发售）须「制作人 / 项目负责人（Owner）」逐次批准。

