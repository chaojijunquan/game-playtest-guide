#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Improvement plan drafting: turn scores, findings and video cards into actionable advice.

`build_advice` reads what the pipeline already produced (primary/merged scores, findings,
optional video-score and gate) and drafts a ranked, What-If-checked improvement plan:

- every applicable dimension below the platform line or the quality bar (default 4.0)
  gets a concrete, genre-aware item (why / change / acceptance / effort / bridge);
- active P0 and blocking B findings become fix-first items;
- Bot-capped subjective dimensions get one honest human-calibration item (+0 until done);
- untested dimensions get an evidence item and never a simulated score;
- L findings and strong dimensions become a keep list (do not regress).

The output is a drop-in `improvements.json` for `whatif` / `tasks` / `report`. It is an
auto draft: the evaluator must still specialise each item with run ids, frames and
screenshots from this round before sending it to a builder.
"""

from __future__ import annotations

import copy
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from .balance_audit import audit_balance
from .config_loader import load_rules
from .gate import _resolve_profile_and_stage, _resolve_thresholds
from .schema import (
    ALL_DIMS,
    D11A_SUBANCHORS,
    SUBJECTIVE_DIMS,
    VALID_GENRES,
    WEIGHTS_SCHEME_A,
    normalize_genre,
    round_half_up,
)
from .whatif import run_whatif_batch

ADVICE_SOURCE = "advise-auto-draft"
DEFAULT_QUALITY_BAR = 4.0
KEEP_MIN = 4.5
VIDEO_WEAK = 3.5
CLOSED_STATUSES = {"closed", "resolved", "fixed", "closed_verified", "wontfix", "rejected", "duplicate"}
CONFIDENCE_BY_EVIDENCE = {"E3": "高", "E2": "中", "E1": "低"}

GENRES = VALID_GENRES
D11A_SUB_SHARE = {"A1": 0.2, "A2": 0.2, "A3": 0.2, "A4": 0.15, "A5": 0.1, "A6": 0.15}
PLAYABILITY_DIMS = ("D1", "D2", "D4", "D12")
FUN_DEPTH_DIMS = ("D3", "D5", "D6", "D7", "D8", "D9", "D10")
DESIGN_LOOP_DIMS = ("D1", "D4", "D6", "D7", "D8")
DESIGN_BALANCE_DIMS = ("D5", "D9", "D10")

# Per-dimension playbook. Actions follow the guide's chapter-5 "改法" column, made concrete
# per genre. acceptance = (given, when, then).
DIM_PLAYBOOK: Dict[str, Dict[str, Any]] = {
    "D1": {
        "name": "上手与前 30 秒钩子", "effort": "S", "route": "design", "bridge": "game-design-brief -> game-design-loop", "owner": "design",
        "default": [
            "把第一个可赢的小目标挪到开场 10 秒内（大字目标 + 指向箭头），首个有反馈成果 P50 ≤15 秒",
            "把操作说明嵌进第一关可交互的教学，删掉或允许跳过开场菜单与长文字",
            "首次失败时给一句针对性提示：死因 + 下次怎么躲",
        ],
        "card-rpg": ["第一次有意义的出牌选择放在 60 秒内，用高亮引导第一张牌", "首战敌人固定且意图明确，保证新手第一场能赢"],
        "platformer": ["第一屏用无坠落风险的台阶直接教会跳跃与落点判定", "首个存档点/收集物放在 15 秒内，死亡复活耗时 ≤1 秒"],
        "shooter": ["开场 10 秒内安排 2–3 个清晰靶点与换弹反馈，首杀即给命中确认", "准星扩散、弹药与受击方向指示在首次交火前全部可见"],
        "tower-defense": ["开局用高亮格与路径箭头引导建好第一座主力塔并预告第一波路线", "第一波只出单一常规怪，保证首波零漏怪并立刻体验升级/布阵"],
        "survival-crafting": ["开场 30 秒内用高亮采集点完成首个工具合成与营火/庇护所目标", "基础饥饿/环境读条在前 2 分钟给安全缓冲，避免新手莫名暴毙"],
        "puzzle": ["第一关只教一条规则且无需猜测", "卡关超过 2 分钟自动给分级提示"],
        "management": ["开局给一个 1 分钟内能完成的经营目标并即时奖励", "首个建造/购买动作给出明确的下一步指引"],
        "narrative": ["开场 30 秒内抛出一句强钩子冲突并给出第一个有即时台词反应的分支选择", "默认开启快进/跳过已读与对话履历，不让长段背景说明劝退"],
        "pvp-party": ["开局 10 秒内完成首轮交互/对抗教学，胜负规则用 1 句大字+图标说清", "单局目标与复活/出局反馈即时可见，首局结束 ≤3 秒可再开"],
        "acceptance": ("新存档、新手画像 ≥5 局", "从开局计时到首个有反馈成果", "P50 ≤15 秒，盲玩无明显迷路"),
    },
    "D2": {
        "name": "操控响应", "effort": "S", "route": "tech", "bridge": "game-playtest-run", "owner": "coding-agent",
        "default": [
            "在帧首读输入并在当帧更新朝向/位置，输入到首帧反馈 P95 ≤2 帧",
            "攻击/跳跃加 100–150ms 输入缓冲，转向加速度曲线不要拖泥带水",
            "游戏进行中不要让界面元素抢走键盘焦点；方向键与 WASD 双布局等价",
        ],
        "card-rpg": ["卡牌拖拽/点击在按下当帧给高亮反馈，出牌确认 ≤100ms", "误触可撤销（结算前）"],
        "platformer": ["补齐土狼时间（80–120ms）、跳跃预输入缓冲（100–150ms）与短按/长按可变跳高", "顶头角部修正与贴墙容错到位，避免擦边掉坑"],
        "shooter": ["瞄准/开火在输入当帧响应且无鼠标加速拖尾，提供灵敏度与辅助瞄准开关", "换弹/冲刺/切枪可平滑衔接，不吞关键打断键"],
        "tower-defense": ["布塔/升级/倍速/暂停按键当帧响应，支持拖拽预览射程与快捷键切倍速", "误放建筑在开波前允许全额退回"],
        "survival-crafting": ["采集、建造吸附与背包快捷栏切换一步到位，避免多层弹窗打断探索", "近战/翻滚保留基础输入缓冲，采集动作可随时翻滚取消"],
        "puzzle": ["点击/拖动当帧有选中反馈，撤销一步 ≤1 次按键", "触屏热区 ≥44px"],
        "narrative": ["点按推进、自动播放、回看履历与存档读取即时响应，无强制不可跳过动画", "分支选项热区清晰且支持键盘/手柄焦点直达"],
        "pvp-party": ["高频对抗操作零吞键、帧首采样输入，关键技能加 100ms 缓冲", "多端键鼠/手柄映射一致，受控硬直与解控窗口清晰可读"],
        "acceptance": ("web_runner 真实输入采样", "统计 input_to_feedback_p95_frames 与吞键次数", "P95 ≤2 帧，吞键 0 次"),
    },
    "D3": {
        "name": "打击感 / 反馈", "effort": "M", "route": "polish", "bridge": "game-hit-feel-brief -> game-hit-feel-add", "owner": "coding-agent",
        "default": [
            "命中时三通道同时到位：目标闪白 1–2 帧、2–4 帧顿帧（单次 ≤120ms）、短促命中音",
            "重击加 4–8px 震屏（150–250ms 衰减）与 6–12px 击退，轻/中/重拉开力度梯度",
            "按预兆→动作→命中→收尾四拍逐帧核对，先在 game-hit-feel-brief 定四档预算再落地",
        ],
        "card-rpg": ["出牌→结算→飘字→状态四拍齐全：卡牌飞向目标、命中闪白、伤害数字弹出、状态图标落位", "大额伤害加 2–3 帧停顿与重音效"],
        "platformer": ["起跳/落地尘土、蹬墙火花与攻击受击顿帧齐备，落地给轻微挤压拉伸", "致命陷阱与普通受击在音效和震屏上拉开层次"],
        "shooter": ["枪口焰、弹道尾迹、命中准星 X 确认与爆头清脆音效四件套到位", "轻/重武器在后坐力、顿帧/屏幕抖动与低频枪声上拉开梯度"],
        "tower-defense": ["按炮塔发射→命中闪白→伤害飘字→减速/破甲状态四拍给清反馈", "大招/合成升星加短促停顿与重音效，避免全场无反馈互射"],
        "survival-crafting": ["挥镐/砍树/近战命中给清晰材质受击音、碎屑粒子与 2–3 帧短顿帧", "建造落成与资源拾取给渐进音高与轻微弹跳反馈"],
        "puzzle": ["消除/落子时给 1 帧高亮 + 短音，连锁逐级加强音高", "错误操作给轻微抖动与低音提示"],
        "management": ["收益到账时数字滚动 + 金币音，大额收益加粒子", "建造完成给 0.3 秒落成动画"],
        "narrative": ["关键台词与情绪转折配立绘微动、音效提示与版面节奏停顿（本类打击感默认不适用）"],
        "pvp-party": ["命中/击飞/淘汰四拍清晰且多人混战不糊屏，自己与队友反馈优先级高于远端杂音", "轻/重击与淘汰终结拉开顿帧、击飞距离与播报音效梯度"],
        "acceptance": ("录 60fps 视频并跑 video-probe/video-score", "逐帧核对命中事件", "E1–E5 均 ≥3.5，力度分级 E7 ≥3.5，无顿帧红线"),
    },
    "D4": {
        "name": "预警可读性", "effort": "S", "route": "design", "bridge": "game-design-loop", "owner": "design",
        "default": [
            "所有伤害源前摇 ≥0.5–1.0 秒并有可见预兆（地面警示圈、蓄力闪烁、出生点标记）",
            "屏幕外威胁加边缘箭头指示器，敌弹/危险物与背景强对比分色",
            "复盘每次死亡前 1 秒是否有可见预兆，不公平死亡目标 ≤5%",
        ],
        "card-rpg": ["敌方下回合意图（攻击数值/特殊技能）在本回合可见，覆盖率 ≥95%", "大招前一回合给蓄力图标"],
        "platformer": ["致命尖刺/落石/移动平台与背景强对比分色，危险边界和判定框视觉一致", "盲跳前给下方视野预留或镜头提前偏移，消除信仰之跃"],
        "shooter": ["狙击激光、手雷抛物线与屏幕外受击方向指示提前 ≥0.5s 预告", "敌我弹幕与可穿透/不可穿透掩体严格分色"],
        "tower-defense": ["开波前完整预告下一波行进路线、敌种抗性/飞行标签与克制提示（覆盖率 ≥95%）", "精英/Boss 进场前给路径高亮与倒计时预警"],
        "survival-crafting": ["夜晚/极端天气/尸潮提前 1 个时段预告，毒气/寒冷/饥饿临危给明确视觉与音频预警", "敌对生物索敌范围与攻击前摇清晰可见"],
        "puzzle": ["第一次犯规后立即用一句话 + 高亮说明原因", "规则冲突的格子提前标色"],
        "management": ["危机事件（缺钱/事故）提前 1 个周期预告并给应对建议", "关键资源低于阈值时 HUD 闪烁"],
        "narrative": ["高后果选项提前通过伏笔、角色情绪或属性/线索提示建立合理预期（覆盖率 ≥90%）", "区分推动主线的关键抉择与纯风味对话，避免无预警即死结局"],
        "pvp-party": ["敌方大招/陷阱/缩圈机制给 ≥0.5s 声画双重预告且严格区分敌我色", "环境机关触发前有地面高亮，避免混战中被无预兆秒杀"],
        "acceptance": ("四画像各 ≥5 局，记录每次死亡", "回放死亡前 1 秒画面", "不公平死亡占比 ≤5%"),
    },
    "D5": {
        "name": "挑战与紧张", "effort": "M", "route": "balance", "bridge": "game-design-balance", "owner": "design",
        "default": [
            "按时间/波次画出难度曲线：前 30 秒教学、之后每 20–30 秒一个加压点，中间留喘息段",
            "对出现陡坡的阶段小步调参（一次只动一个参数 10–15%）并复测，给新手保底",
            "用画像数据校准：中档首通率落在 5%–25%，第 5 次尝试 ≥30%，死因分散",
        ],
        "card-rpg": ["中档首个门槛关首通率调到 10%–40%，第 5 次 ≥50%", "精英/Boss 前给补给节点"],
        "platformer": ["每个机制段遵循「安全介绍→组合演练→限时/高压变式」，中档首通 15%–45%", "连续难点间加密检查点，减少重复跑图挫败"],
        "shooter": ["交火节奏在掩体消耗、换弹空档与走位压迫间交替，中档首通 10%–35%", "防止单一高频弹幕或高伤狙击占掉 >50% 死因"],
        "tower-defense": ["门槛波次首通率控在 20%–50%，第 5 次 ≥60%，防空/破甲/群伤压力交错出现", "关键波次前给经济喘息或免费重排机会"],
        "survival-crafting": ["首个生存里程碑中档达成率 ≥70%，昼夜或区域探索风险按科技阶梯递增", "死亡惩罚保留核心蓝图/部分进度，避免一次失误直接弃档"],
        "puzzle": ["中档首关通过率 ≥85%，后续关卡难度单调上升不跳级", "每 3–5 关一个新机制"],
        "management": ["首局经营目标中档达成率 ≥80%", "中后期引入一个需要取舍的压力源"],
        "narrative": ["首章完成率 ≥90%，关键冲突的张力由信息差与两难取舍驱动而非数值卡关", "多线条件清晰可推理，不靠穷举试错"],
        "pvp-party": ["同水平对抗胜率落在 42%–58%，落后者有适度翻盘手段但不破坏技术梯度", "避免开局雪球滚死导致后半局垃圾时间"],
        "acceptance": ("四画像各 ≥5 局（Wilson 区间可停样）", "统计胜率带与死因分布", "各画像落在目标带，单一死因占比 <50%"),
    },
    "D6": {
        "name": "决策深度", "effort": "M", "route": "design", "bridge": "game-design-loop", "owner": "design",
        "default": [
            "每 10–20 秒至少出现一次有取舍的选择（冒险拿分 vs 保命、走位 vs 输出）",
            "删掉或合并假选项，让剩余选项各有明确代价与收益",
            "检查支配策略：80% 以上的局都用同一招就记 P1 并调整",
        ],
        "card-rpg": ["每回合至少两张牌都值得打，给能量/手牌上限制造取舍", "加入需要提前规划的组合技"],
        "platformer": ["在高风险捷径/隐藏收集与稳妥主路间制造即时路线抉择", "解锁新移动能力后回访旧区域能打开新解法"],
        "shooter": ["在站桩输出 vs 掩体换位、换弹时机与投掷物资源间制造每 5–10 秒一次的战术权衡", "不同射程武器形成清晰克制，无单枪通吃"],
        "tower-defense": ["在「立刻补战力防漏怪 vs 攒利息吃经济」「升单核 vs 铺控制」间持续制造取舍", "针对波次属性动态换阵有明显收益，消除单塔无脑通吃"],
        "survival-crafting": ["有限背包与昼夜窗口迫使玩家在「深入高危区拿稀有资源 vs 稳健回营扩建」间抉择", "科技树分支与基地选址形成真实策略差异"],
        "management": ["投资选项给出不同回本周期与风险", "限制资源让玩家必须二选一"],
        "narrative": ["每个章节至少 2–3 次真正改变人物关系、信息获取或后续分支的实质抉择", "删除选啥都回同一句的伪分支，让代价与立场差异可见"],
        "pvp-party": ["引入资源争夺点、风险收益道具与队友配合时机，避免纯数值对撞", "领先方与落后方均有明确的战术博弈空间"],
        "acceptance": ("对比拿掉某核心能力前后的胜率", "统计各选择的使用率与胜率", "没有单一选择使用率 >80%"),
    },
    "D7": {
        "name": "敌人与内容多样性", "effort": "M", "route": "content", "bridge": "game-design-loop", "owner": "design",
        "default": [
            "先用已有内容做新搭配（敌人组合、刷新位置、速度节奏），再考虑新美术",
            "加入 2–3 种行为不同的敌人/元素（冲锋、远程、分裂），而不是只换颜色",
            "前 5 分钟每个阶段都安排一个新威胁或新事件",
        ],
        "card-rpg": ["每章至少 3 种敌人意图模式", "事件节点加入非战斗选择"],
        "platformer": ["每 1–2 个关卡区引入一种新平台机关（弹板/碎块/风场）并与旧机关组合", "敌人行为覆盖巡逻、追踪与远程封路"],
        "shooter": ["组合冲锋、压制、侧翼包抄与狙击等 3+ 敌兵职能，搭配可破坏掩体或地形高低差"],
        "tower-defense": ["交错编排高甲、高速、分裂、飞行与治疗波次，迫使阵容轮换应对"],
        "survival-crafting": ["按生态区/昼夜/天气梯度安排差异化资源、生物群落与随机事件，避免全图同质刷木石"],
        "puzzle": ["每个关卡包引入一个新元素并与旧元素组合", "隐藏/挑战关增加变化"],
        "narrative": ["交错安排对话、调查推理、小互动与关系转折场景，避免连续 5 分钟纯静态换背景"],
        "pvp-party": ["每局轮换地图事件、随机规则修正或阶段目标，保持多局重玩新鲜感"],
        "acceptance": ("通关录像或 events 时间线", "统计前 5 分钟新事件/新敌人出现次数", "每个阶段 ≥1 个新元素，无 60 秒以上纯重复段"),
    },
    "D8": {
        "name": "构筑与选择", "effort": "L", "route": "design", "bridge": "game-design-loop", "owner": "design",
        "default": [
            "加入局内成长（升级三选一、武器/被动组合），让每局构筑不同",
            "构筑选择要改变打法（射程、形态、机制），而不只是数值 +10%",
            "削最强、补最弱各一次小步，冷门构筑给一个独特高光",
        ],
        "card-rpg": ["保证至少 2–3 套流派都能通关", "奖励卡池按流派倾斜，避免抽不到核心"],
        "platformer": ["提供 2–3 套改变机动/战斗风格的护符或技能搭配（如高机动冲刺 vs 远程反制）"],
        "shooter": ["武器配件/词条改变射击节奏与定位（精准点射/霰弹突破/控场），保证 ≥3 套主流配装可用"],
        "tower-defense": ["确保至少 3 套羁绊/炮塔体系可通关，商店刷新与合成路径避免死抽"],
        "survival-crafting": ["装备流派与基地自动化路线形成差异化养成（探索机动 / 防御要塞 / 生产流水线）"],
        "pvp-party": ["角色/技能池各有定位互补，高频出场角色胜率收敛在健康带内"],
        "acceptance": ("各构筑各 ≥5 局", "统计选择分布与胜率", "至少两套构筑胜率在目标带内"),
    },
    "D9": {
        "name": "节奏与时长", "effort": "S", "route": "balance", "bridge": "game-design-balance", "owner": "design",
        "default": [
            "紧张段与喘息段交替（波次间隔 3–5 秒、奖励时刻），去掉无事可做的等待",
            "单局时长贴合计划，结尾给一个高潮（Boss 或最终波）",
            "败局前期给容错，不要十几秒就结束",
        ],
        "management": ["等待段用可选小操作填充", "压缩重复的点击流程"],
        "tower-defense": ["提供 2x/3x 倍速与提前开波奖励，压缩清尾怪与布阵空档"],
        "survival-crafting": ["缩短早期跑图/熔炼干等时间，用探索地标与随机事件串联中期目标"],
        "narrative": ["单幕长度控制在 5–10 分钟并给明确悬念收尾，每 2–3 分钟安排一次交互或情绪转折"],
        "pvp-party": ["快节奏短局（15–75 秒）按败局/胜局时长比例校准容错，淘汰后提供观战或快切下一局"],
        "acceptance": ("四画像局时长分布", "统计败局时长 P25 与空档累计", "时长贴合计划，空档 <10%"),
    },
    "D10": {
        "name": "长期动机", "effort": "M", "route": "design", "bridge": "game-design-balance", "owner": "design",
        "default": [
            "结算页写明本局 vs 最佳、离下一个解锁还差多少，并提供一键重开",
            "加入局外目标：最高分榜、成就、解锁新角色/模式",
            "每局随机要素（种子、敌人组合、奖励）让重开有新鲜感",
        ],
        "acceptance": ("真人试玩 ≥3 人", "记录主动重开次数与四问「还想再玩吗」", "≥2/3 的人主动开第二局"),
    },
    "D11B": {
        "name": "声音与题材文字", "effort": "S", "route": "audio", "bridge": "game-playtest-run", "owner": "audio",
        "default": [
            "统一音量（主音量 -16 LUFS 左右、无削波）与音色风格，补齐背景音乐与关键事件音",
            "统一题材用语与字体，文字一致率 ≥90%",
            "提供静音/音量设置并记住选择",
        ],
        "acceptance": ("通听一局并检查文本清单", "统计题材用语一致率与削波", "一致率 ≥90%，削波 0"),
    },
    "D12": {
        "name": "稳定与技术", "effort": "M", "route": "bug", "bridge": "diagnosing-bugs", "owner": "coding-agent",
        "default": [
            "按报错栈与局号修复正常负载下的全部报错，并补回归测试",
            "跑齐平台硬检查（帧时间、包体、首屏），帧时间 P95 ≤16.7ms",
            "窗口缩放/DPR 变化、切后台再回来都不能卡死或变形",
        ],
        "acceptance": ("四画像全量回放 + 平台检查", "统计正常负载报错与帧时间", "报错 0，帧时间与平台检查全部通过"),
    },
    "D11A": {
        "name": "美术品质", "effort": "L", "route": "art", "bridge": "game-playtest-brief 美术闸门", "owner": "art",
        "default": [
            "先补齐 A1–A6 六项取证，缺任一项 D11A 最高 3.5",
            "定一张主色板与一种画法，把玩家/敌人/地形/UI 统一到同一风格",
            "用概念稿对照实机截图，掉色 ≥0.5 的项优先回拉",
        ],
        "acceptance": ("两档分辨率截图 + 128 缩略图", "按 A1–A6 清单复核", "D11A 与各子锚点达到目标"),
    },
}

SUB_PLAYBOOK: Dict[str, Dict[str, Any]] = {
    "A1": {"name": "风格统一", "effort": "M", "bridge": "game-playtest-brief 美术闸门",
           "actions": ["定一张 8–16 色主色板，所有素材收进色板（目标 ≥90%）", "抽检 20 件素材，把跳脱件按同一线宽/光源/饱和度重绘"]},
    "A2": {"name": "辨识度", "effort": "M", "bridge": "game-playtest-brief 美术闸门",
           "actions": ["玩家、敌人、可拾取物用剪影区分（缩成黑影也能认出）", "盲看 5 秒测试：让人说出题材，命中率目标 ≥60%"]},
    "A3": {"name": "质感", "effort": "M", "bridge": "game-playtest-brief 美术闸门",
           "actions": ["两档分辨率各截 5 张找缺陷：锯齿、模糊、拉伸、穿插", "关键素材补高分辨率版本或矢量绘制，加一层简单阴影/描边"]},
    "A4": {"name": "动效", "effort": "M", "bridge": "game-hit-feel-add",
           "actions": ["给角色加待机/移动/受击/死亡四段动画", "背景加缓慢动态元素（粒子、视差、光影），静止面积 ≤40%"]},
    "A5": {"name": "界面", "effort": "S", "bridge": "game-ui-eval -> game-ui-add",
           "actions": ["HUD 占屏 ≤18%，最小字号 ≥12px，文字对比度 ≥4.5:1", "统一圆角/描边/阴影与图标画法，按钮补按下态与禁用态，避免像设置表单"]},
    "A6": {"name": "缩略图", "effort": "S", "bridge": "game-playtest-brief 美术闸门",
           "actions": ["做一张 128×128 也能看清主角与动作的缩略图", "主体占画面 ≥40%，高对比背景，3 秒内看懂玩法"]},
}

# Video scorecard items (v1.1) -> concrete actions and the dimension they sharpen.
VIDEO_HINTS: Dict[str, Tuple[str, str]] = {
    "E1": ("D3", "命中瞬间目标闪白 1–2 帧并在命中点出火花，确认命中位置与方向"),
    "E2": ("D3", "命中后加 2–4 帧顿帧（重击 5–7 帧），单次 ≤120ms、每秒累计 ≤300ms"),
    "E3": ("D3", "中重击加 4–8px 震屏并在 150–250ms 内衰减，HUD 不跟着抖"),
    "E4": ("D3", "受击目标沿攻击方向击退 6–12px 并硬直 100–200ms"),
    "E5": ("D3", "命中音与命中帧对齐（偏差 ≤1 帧），轻重击音色与响度分层"),
    "E7": ("D3", "轻/中/重三档在闪白面积、顿帧时长、震屏幅度、音量上拉开梯度"),
    "E8": ("D3", "设置里提供减震/减闪开关，闪光 ≤3 次/秒"),
    "M1": ("D12", "排查冻帧/掉帧：冻帧 ≥500ms 或黑屏 >2% 必须修，重活放到加载期"),
    "M2": ("D11A", "关键动作有效步进 ≥12–24fps，避免木偶式滑步"),
    "M3": ("D11A", "特效闪光 ≤3 次/秒、过曝面积 p95 ≤0.35，爆点后快速回落"),
    "M4": ("D11A", "画面静止面积降到 40% 以下：背景动态元素、环境粒子、角色待机动画"),
    "M5": ("D11A", "HUD 固定不随震屏移动，转场不要硬切黑闪"),
    "M6": ("D11B", "补齐音轨并避免削波（削波 ≤1%），关键事件都有音"),
}

EVIDENCE_HINTS: Dict[str, str] = {
    "D1": "新手画像 ≥5 局，记录首个有反馈成果时间与新手存活时长",
    "D2": "web_runner 真实输入采样，记录 input_to_feedback_p95_frames 与吞键",
    "D3": "录 60fps 视频跑 video-probe / video-score，或逐帧拼图人工核对四拍",
    "D4": "记录每次死亡并回放前 1 秒，统计不公平死亡占比",
    "D5": "跑齐四画像（新手/中档/认真/学习）并用 sequential 判断能否停样",
    "D6": "统计各选择使用率与拿掉核心能力前后的胜率",
    "D7": "整理前 5 分钟 events 时间线，数新敌人/新事件",
    "D8": "各构筑 ≥5 局，统计选择分布与胜率",
    "D9": "统计局时长分布、败局时长 P25 与空档",
    "D10": "真人试玩记录主动重开与四问",
    "D11A": "按 A1–A6 清单截图取证（两档分辨率、128 缩略图）",
    "D11B": "通听一局并核对题材文本清单与削波",
    "D12": "跑平台硬检查（帧时间/包体/首屏）并统计正常负载报错",
}


def _num(val: Any) -> Optional[float]:
    if isinstance(val, bool) or val is None:
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _fmt(val: Optional[float]) -> str:
    return "未测" if val is None else f"{val:.2f}".rstrip("0").rstrip(".")


def _items_of(doc: Any) -> List[Mapping[str, Any]]:
    if isinstance(doc, Mapping) and isinstance(doc.get("items"), list):
        return [x for x in doc["items"] if isinstance(x, Mapping)]
    if isinstance(doc, list):
        return [x for x in doc if isinstance(x, Mapping)]
    return []


def _actions(dim: str, genre: str) -> List[str]:
    book = DIM_PLAYBOOK.get(dim, {})
    specific = list(book.get(genre) or [])
    generic = [a for a in book.get("default", []) if a not in specific]
    return (specific + generic)[:3]


def _resolve_lines(config: Mapping[str, Any]) -> Tuple[Optional[str], Dict[str, Any]]:
    """Platform thresholds via the gate's own resolver (single source with `gate`)."""
    if not config:
        return None, {}
    try:
        rules = load_rules()
        prof, stage = _resolve_profile_and_stage(config, rules)
        return prof, _resolve_thresholds(prof, stage, config, rules)
    except Exception:  # noqa: BLE001 - advice must still work on hand-written configs
        return None, {}


def _platform_line(dim: str, t: Mapping[str, Any]) -> Optional[float]:
    cands: List[float] = []
    targets = t.get("dimension_targets")
    if isinstance(targets, Mapping) and _num(targets.get(dim)) is not None:
        cands.append(float(targets[dim]))
    for key, d in (("d11a_min", "D11A"), ("d3_min", "D3"), ("d12_min", "D12"), ("d2_min", "D2")):
        if dim == d and _num(t.get(key)) is not None:
            cands.append(float(t[key]))
    if _num(t.get("all_dims_min")) is not None:
        cands.append(float(t["all_dims_min"]))
    return max(cands) if cands else None


def _sub_line(sub: str, t: Mapping[str, Any]) -> Optional[float]:
    cands = [float(t["a_sub_min"])] if _num(t.get("a_sub_min")) is not None else []
    ov = t.get("a_sub_overrides")
    if isinstance(ov, Mapping) and _num(ov.get(sub)) is not None:
        cands.append(float(ov[sub]))
    return max(cands) if cands else None


def _ev_reason(evidence: Optional[Mapping[str, Any]], dim: str, sub: Optional[str] = None) -> str:
    if not isinstance(evidence, Mapping):
        return ""
    node = (evidence.get("dimensions") or {}).get(dim) if isinstance(evidence.get("dimensions"), Mapping) else None
    if sub and isinstance(node, Mapping):
        node = (node.get("subanchors") or {}).get(sub) if isinstance(node.get("subanchors"), Mapping) else None
    if not isinstance(node, Mapping):
        return ""
    reason_txt = next(
        (
            str(node[k]).strip()
            for k in ("reason", "deduction_note", "note")
            if node.get(k) is not None and str(node[k]).strip()
        ),
        "",
    )
    ref_txt = next(
        (
            str(node[k]).strip()
            for k in ("reference", "citation", "evidence_ref")
            if node.get(k) is not None and str(node[k]).strip()
        ),
        "",
    )
    return "；".join(p for p in (reason_txt, ref_txt) if p)


def _video_hints(video: Optional[Mapping[str, Any]]) -> Dict[str, List[str]]:
    out: Dict[str, List[str]] = {}
    if not isinstance(video, Mapping):
        return out
    cards = []
    hf = video.get("hit_feel_scorecard")
    if isinstance(hf, Mapping) and hf.get("applicable", True) and isinstance(hf.get("items"), Mapping):
        cards.append(hf["items"])
    dyn = video.get("dynamic_scorecard")
    if isinstance(dyn, Mapping) and isinstance(dyn.get("metrics"), Mapping):
        cards.append(dyn["metrics"])
    for card in cards:
        for code, entry in card.items():
            if code not in VIDEO_HINTS or not isinstance(entry, Mapping):
                continue
            sc = _num(entry.get("score"))
            if sc is None or sc >= VIDEO_WEAK:
                continue
            dim, action = VIDEO_HINTS[code]
            note = str(entry.get("note") or "").strip()
            out.setdefault(dim, []).append(f"[视频 {code} {_fmt(sc)}] {action}" + (f"（实测：{note}）" if note else ""))
    return out


def _is_bot_capped(entry: Mapping[str, Any]) -> bool:
    return any(("封顶" in str(r)) and ("Bot" in str(r) or "真人" in str(r)) for r in entry.get("cap_reasons") or [])


def _active_findings(findings: Any) -> List[Mapping[str, Any]]:
    out = []
    for f in _items_of(findings):
        if str(f.get("status") or "active").lower() in CLOSED_STATUSES:
            continue
        out.append(f)
    return out


def _balance_hints(
    metrics: Optional[Mapping[str, Any]],
    scores: Mapping[str, Any],
    cfg: Mapping[str, Any],
    genre: str,
) -> Tuple[Dict[str, Dict[str, Any]], List[Dict[str, Any]]]:
    """Extract v1.6 balance-curve pathology prescriptions grouped by Scheme A dim (D3/D5/D6/D9)."""
    audit_doc: Optional[Mapping[str, Any]] = None
    if isinstance(metrics, Mapping):
        summary = metrics.get("summary") if isinstance(metrics.get("summary"), Mapping) else {}
        bt = summary.get("balance_telemetry") if isinstance(summary, Mapping) else None
        if isinstance(bt, Mapping) and bt.get("available"):
            audit_doc = audit_balance(metrics, config=cfg, genre=genre)
    if audit_doc is None and isinstance(scores, Mapping) and isinstance(scores.get("balance_audit"), Mapping):
        audit_doc = scores["balance_audit"]
    if not isinstance(audit_doc, Mapping) or not audit_doc.get("applicable", True):
        return {}, []
    raw_paths = [p for p in (audit_doc.get("pathologies") or []) if isinstance(p, Mapping)]
    grouped: Dict[str, Dict[str, Any]] = {}
    for p in raw_paths:
        dim = str(p.get("dimension") or "").strip()
        if dim not in ("D3", "D5", "D6", "D9"):
            continue
        code = str(p.get("code") or "")
        presc = str(p.get("prescription") or "").strip()
        ev = str(p.get("evidence") or "").strip()
        bridge = str(p.get("bridge") or ("game-hit-feel-add" if dim == "D3" else "game-design-balance (balance-curve)"))
        bucket = grouped.setdefault(dim, {"changes": [], "bridge": bridge, "codes": [], "evidences": []})
        if code and code not in bucket["codes"]:
            bucket["codes"].append(code)
        if presc:
            bucket["changes"].append(f"[数值诊断 {code}] {presc}" + (f"（实测：{ev}）" if ev else ""))
        if ev:
            bucket["evidences"].append(f"{code}: {ev}")
    return grouped, [dict(p) for p in raw_paths]


def build_advice(
    metrics: Optional[Mapping[str, Any]],
    scores: Mapping[str, Any],
    *,
    config: Optional[Mapping[str, Any]] = None,
    evidence: Optional[Mapping[str, Any]] = None,
    findings: Optional[Any] = None,
    calibration: Optional[Any] = None,
    video: Optional[Mapping[str, Any]] = None,
    gate: Optional[Mapping[str, Any]] = None,
    genre: Optional[str] = None,
    quality_bar: float = DEFAULT_QUALITY_BAR,
    max_items: int = 15,
) -> Dict[str, Any]:
    """Draft a ranked improvement plan (improvements.json shape) from one round's outputs."""
    cfg = config if isinstance(config, Mapping) else {}
    gate_cfg = cfg.get("gate") if isinstance(cfg.get("gate"), Mapping) else {}
    profile, lines_t = _resolve_lines(cfg)
    g = normalize_genre(str(genre or scores.get("genre") or cfg.get("genre") or "action"))
    dims_doc = scores.get("dimensions") if isinstance(scores.get("dimensions"), Mapping) else {}
    vhints = _video_hints(video)
    bhints, balance_pathologies = _balance_hints(metrics, scores, cfg, g)

    active = _active_findings(findings)
    by_dim: Dict[str, List[Mapping[str, Any]]] = {}
    for f in active:
        if str(f.get("type") or "").upper() == "L":
            continue
        for d in f.get("dimensions") or []:
            by_dim.setdefault(str(d), []).append(f)

    items: List[Dict[str, Any]] = []
    keep: List[Dict[str, Any]] = []
    polish: List[Dict[str, Any]] = []
    capped: List[Tuple[str, float, float]] = []
    untested: List[str] = []
    attached: set = set()
    diagnosis: List[Dict[str, Any]] = []

    def _new_item(dim: str, cur: float, target: float, line: Optional[float], level: str,
                  title: str, change_lines: List[str], why_extra: str, sub: Optional[str] = None) -> Dict[str, Any]:
        book = DIM_PLAYBOOK.get(dim, {})
        key = sub or dim
        new_val = min(5.0, max(target, round_half_up(cur + 0.5, 1)))
        linked = [f for f in by_dim.get(dim, []) if not sub or sub in (f.get("submetrics") or [sub])]
        for f in linked:
            attached.add(str(f.get("id")))
        why = f"{title} 现为 {_fmt(cur)}，目标 {_fmt(target)}"
        if line is not None and cur < line:
            why += f"（低于平台线 {_fmt(line)}）"
        if why_extra:
            why += f"；证据：{why_extra}"
        if linked:
            why += "；相关发现：" + "、".join(f"{f.get('id')} {f.get('title')}" for f in linked)
        given, when, then = book.get("acceptance", ("新构建、同口径复测", "重跑本维取证", f"{key} ≥ {_fmt(target)}"))
        if sub:
            given, when, then = ("两档分辨率截图 + 128 缩略图", f"按 {sub} 清单复核", f"{sub} ≥ {_fmt(target)}")
        bridge = (SUB_PLAYBOOK.get(sub, {}).get("bridge") if sub else None) or book.get("bridge", "game-playtest-run")
        effort = (SUB_PLAYBOOK.get(sub, {}).get("effort") if sub else None) or book.get("effort", "M")
        return {
            "id": "",
            "title": f"提升 {key} {title}",
            "dimensions_targeted": [dim] if not sub else ["D11A"],
            "subanchor": sub,
            "findings": [str(f.get("id")) for f in linked],
            "why": why,
            "change": "；".join(f"{i}. {c}" for i, c in enumerate(change_lines, start=1)),
            "expected_gain": {"dimensions": {key if sub else dim: round(new_val - cur, 2)}, "confidence": CONFIDENCE_BY_EVIDENCE.get(level, "低")},
            "whatif": {"set": {key: new_val}},
            "effort": effort,
            "route_bucket": "art" if sub and sub != "A5" else ("ui" if sub == "A5" else book.get("route", "polish")),
            "bridge_skill": bridge,
            "owner_tool": book.get("owner", "coding-agent"),
            "acceptance": {"given": given, "when": when, "then": then},
            "below_platform_line": bool(line is not None and cur < line),
            "gate_blocking": bool(line is not None and cur < line),
            "source": ADVICE_SOURCE,
        }

    for dim in ALL_DIMS:
        entry = dims_doc.get(dim) if isinstance(dims_doc.get(dim), Mapping) else {}
        if entry.get("not_applicable"):
            continue
        name = DIM_PLAYBOOK.get(dim, {}).get("name", "美术品质" if dim == "D11A" else dim)
        eff = _num(entry.get("effective_score"))
        raw = _num(entry.get("raw_score"))
        level = str(entry.get("evidence_level") or "")
        line = _platform_line(dim, lines_t)
        target = max(quality_bar, line or 0.0)
        note = str(entry.get("deduction_note") or "").strip()
        if eff is not None and note in ("未测", "无实测证据，记未测"):
            note = ""
        reason = "；".join(x for x in (_ev_reason(evidence, dim), note) if x)
        diagnosis.append({"dim": dim, "name": name, "score": eff, "raw": raw, "target": target, "line": line,
                          "level": level, "note": reason, "weight": WEIGHTS_SCHEME_A.get(dim)})
        if eff is None:
            untested.append(dim)
            continue
        if dim in SUBJECTIVE_DIMS and _is_bot_capped(entry) and raw is not None and raw > eff:
            capped.append((dim, raw, eff))
        basis = raw if (dim in SUBJECTIVE_DIMS and _is_bot_capped(entry) and raw is not None) else eff
        if dim == "D11A":
            subs = entry.get("subanchors") if isinstance(entry.get("subanchors"), Mapping) else {}
            if subs:
                missing_subs: List[str] = []
                measured_subs: List[Tuple[str, float, float, Optional[float]]] = []
                weak: List[Tuple[str, float, float, Optional[float]]] = []
                for sk in D11A_SUBANCHORS:
                    se = subs.get(sk) if isinstance(subs.get(sk), Mapping) else {}
                    sv = _num(se.get("effective_score", se.get("score")))
                    s_line = _sub_line(sk, lines_t)
                    s_target = max(quality_bar, s_line or 0.0)
                    if sv is None:
                        missing_subs.append(sk)
                    else:
                        measured_subs.append((sk, sv, s_target, s_line))
                        if sv < s_target:
                            weak.append((sk, sv, s_target, s_line))
                if not missing_subs and basis < target and not weak:
                    for sk, sv, s_target, s_line in measured_subs:
                        if sv < target:
                            weak.append((sk, sv, max(s_target, target), s_line))
                for sk, sv, s_target, s_line in sorted(weak, key=lambda x: x[1] - x[2]):
                    diagnosis.append({"dim": f"D11A·{sk}", "name": SUB_PLAYBOOK[sk]["name"], "score": sv, "raw": sv,
                                      "target": s_target, "line": s_line, "level": level,
                                      "note": _ev_reason(evidence, "D11A", sk), "weight": 30 * D11A_SUB_SHARE.get(sk, 0.15)})
                    book = SUB_PLAYBOOK[sk]
                    extra = [h for h in vhints.get("D11A", []) if ("M4" in h) == (sk == "A4")][:2]
                    items.append(_new_item("D11A", sv, s_target, s_line, level, f"D11A·{book['name']}",
                                           list(book["actions"]) + extra, _ev_reason(evidence, "D11A", sk), sub=sk))
                if missing_subs and measured_subs:
                    items.append({
                        "id": "",
                        "title": f"补测 D11A 未取证子锚点（{'、'.join(missing_subs)}）",
                        "dimensions_targeted": ["D11A"],
                        "subanchor": None,
                        "findings": [],
                        "why": f"D11A 缺少子锚点 {'、'.join(missing_subs)} 取证，触发缺子锚点 3.5 封顶（当前有效分 {_fmt(eff)}）",
                        "change": "；".join(
                            f"{i}. 补测 {sk}（{SUB_PLAYBOOK[sk]['name']}）：{SUB_PLAYBOOK[sk]['actions'][0]}"
                            for i, sk in enumerate(missing_subs, start=1)
                        ),
                        "expected_gain": {"dimensions": {}, "confidence": "低"},
                        "effort": "S",
                        "route_bucket": "evidence",
                        "bridge_skill": "game-playtest-brief 美术闸门",
                        "owner_tool": "art",
                        "acceptance": {
                            "given": "两档分辨率截图 + 128 缩略图",
                            "when": f"补齐 {'、'.join(missing_subs)} 实机取证并重跑 score",
                            "then": f"{'、'.join(missing_subs)} 均有有效引证分，解除 D11A 缺子锚点封顶",
                        },
                        "gate_blocking": bool(line is not None and eff < line),
                        "source": ADVICE_SOURCE,
                    })
                    continue
                if weak:
                    continue
        if basis >= target:
            if eff >= KEEP_MIN:
                keep.append({"title": f"{dim} {name} {_fmt(eff)}", "source": "score", "why": reason or "达到 4.5 以上"})
            elif not (dim in SUBJECTIVE_DIMS and _is_bot_capped(entry)) and eff < KEEP_MIN:
                polish.append({"dim": dim, "name": name, "score": eff, "action": (_actions(dim, g) or [""])[0]})
            continue
        b_dim_info = bhints.get(dim)
        b_changes = list(b_dim_info.get("changes") or []) if isinstance(b_dim_info, Mapping) else []
        lines = b_changes + _actions(dim, g) + vhints.get(dim, [])[:3]
        new_it = _new_item(dim, basis, target, line, level, name, lines, reason)
        if isinstance(b_dim_info, Mapping) and b_dim_info.get("bridge"):
            new_it["bridge_skill"] = str(b_dim_info["bridge"])
        items.append(new_it)

    # Balance-telemetry pathologies on dimensions that were not already emitted above
    for b_dim, b_info in bhints.items():
        if any(b_dim in (it.get("dimensions_targeted") or []) for it in items):
            continue
        b_changes = list(b_info.get("changes") or [])
        if not b_changes:
            continue
        entry = dims_doc.get(b_dim) if isinstance(dims_doc.get(b_dim), Mapping) else {}
        cur_sc = _num(entry.get("effective_score"))
        if cur_sc is None:
            cur_sc = 3.5
        b_line = _platform_line(b_dim, lines_t)
        b_target = max(quality_bar, b_line or 0.0)
        b_name = DIM_PLAYBOOK.get(b_dim, {}).get("name", b_dim)
        b_it = _new_item(
            b_dim,
            min(cur_sc, 3.5),
            b_target,
            b_line,
            str(entry.get("evidence_level") or "E3"),
            b_name,
            b_changes + _actions(b_dim, g)[:1],
            "；".join(b_info.get("evidences") or []),
        )
        b_it["bridge_skill"] = str(b_info.get("bridge") or b_it["bridge_skill"])
        items.append(b_it)

    # Video-only dims that were not already below the bar still deserve sharpened actions
    for dim, hints in vhints.items():
        if not any(dim in it["dimensions_targeted"] for it in items):
            for k in polish:
                if k["dim"] == dim:
                    k["action"] = hints[0]

    # Findings not covered by a dimension item
    for f in active:
        fid = str(f.get("id"))
        ftype = str(f.get("type") or "").upper()
        if ftype == "L":
            keep.append({"title": str(f.get("title") or fid), "source": f"finding {fid}", "why": str(f.get("reason") or "")})
            continue
        if fid in attached or ftype not in ("P0", "P1", "P2", "B"):
            continue
        fdims = [str(d) for d in (f.get("dimensions") or []) if str(d) in ALL_DIMS]
        dim0 = fdims[0] if fdims else "D12"
        if ftype == "B":
            change = [f"按复现步骤定位并修复：{f.get('reason') or f.get('title')}", "补一条能复现该缺陷的回归测试，先红后绿",
                      "修完用新存档重放 2/2 才能关闭，构建绿不等于关闭"]
            bridge, route, effort = "diagnosing-bugs", "bug", "M"
        elif ftype == "P0":
            change = ["先交由 game-design-review 做设计评审：把相关假设标 confirmed / assumed / unknown，写一个最小验证实验",
                      f"评审通过后再改：{(_actions(dim0, g) or [''])[0]}", "评审结论出来前不改规则数值"]
            bridge, route, effort = "game-design-review", "design", "M"
        else:
            subm = [s for s in (f.get("submetrics") or []) if s in SUB_PLAYBOOK]
            change = list(SUB_PLAYBOOK[subm[0]]["actions"]) if subm else _actions(dim0, g)[:2]
            if not change:
                change = [f"针对「{f.get('title')}」制定最小修改并复测"]
            bridge = (SUB_PLAYBOOK[subm[0]]["bridge"] if subm else DIM_PLAYBOOK.get(dim0, {}).get("bridge", "game-playtest-run"))
            route = str(f.get("route_bucket") or DIM_PLAYBOOK.get(dim0, {}).get("route", "polish"))
            effort = "S"
        items.append({
            "id": "",
            "title": f"修复 {fid} {f.get('title') or ''}".strip(),
            "dimensions_targeted": fdims,
            "subanchor": None,
            "findings": [fid],
            "why": f"{ftype} 发现：{f.get('title') or ''}；证据：{f.get('reason') or '见发现台账'}",
            "change": "；".join(f"{i}. {c}" for i, c in enumerate(change, start=1)),
            "expected_gain": {"dimensions": {}, "confidence": str(f.get("confidence") or "中")},
            "effort": effort,
            "route_bucket": route,
            "bridge_skill": bridge,
            "owner_tool": "coding-agent" if ftype == "B" else "design",
            "acceptance": {"given": "新构建 + 新存档", "when": f"按 {fid} 的复现步骤重放 2 次",
                           "then": "2/2 不再复现，且没有引入新的 P0/B"},
            "gate_blocking": ftype == "P0" or (ftype == "B" and f.get("blocking") is True),
            "source": ADVICE_SOURCE,
        })

    # Video blocking redlines without an owning item
    if isinstance(video, Mapping):
        for rl in video.get("blocking_redlines") or []:
            if not isinstance(rl, Mapping):
                continue
            items.append({
                "id": "", "title": f"消除视频红线 {rl.get('code')}", "dimensions_targeted": [str(rl.get("dimension") or "D12").split("/")[0].split(".")[0]],
                "subanchor": None, "findings": [], "why": f"视频红线：{rl.get('title')}（{rl.get('evidence_ref')}）",
                "change": f"1. {rl.get('title')}：按 {rl.get('remediation_bridge') or 'diagnosing-bugs'} 定位修复；2. 修复后重录同口径视频复核",
                "expected_gain": {"dimensions": {}, "confidence": "高"}, "effort": "M", "route_bucket": "bug",
                "bridge_skill": str(rl.get("remediation_bridge") or "diagnosing-bugs"), "owner_tool": "coding-agent",
                "acceptance": {"given": "新构建", "when": "重录并跑 video-probe / video-score", "then": f"{rl.get('code')} 不再出现"},
                "gate_blocking": True, "source": ADVICE_SOURCE,
            })

    if capped:
        dims_c = [c[0] for c in capped]
        items.append({
            "id": "", "title": "补同轮真人校准，解锁主观维 Bot 4.0 封顶", "dimensions_targeted": dims_c, "subanchor": None,
            "findings": [],
            "why": "Bot 封顶 4.0 压住了 " + "、".join(f"{d}（原始 {_fmt(r)} → 有效 {_fmt(e)}）" for d, r, e in capped)
                   + "；没有同轮真人校准前，这些维的实际加权提分是 +0",
            "change": "1. 安排项目负责人 1 人或 ≥3 位不同真人同轮试玩 10 分钟；2. 先答四问，再填 miniPXI 11 构念与 D11A 逐项（templates/calibration.template.yaml）；3. 用 calibration 子命令汇总后重跑 score / merge",
            "expected_gain": {"dimensions": {d: round(r - e, 2) for d, r, e in capped}, "confidence": "中"},
            "whatif": {"set": {d: r for d, r, _ in capped}},
            "effort": "M", "route_bucket": "calibration", "bridge_skill": "game-playtest-run 真人四问",
            "owner_tool": "human", "acceptance": {"given": "同一构建", "when": "≥3 位真人或负责人完成三层校准",
                                                  "then": "calibrated=true，主观维不再受 Bot 4.0 封顶"},
            "source": ADVICE_SOURCE,
        })
    if untested:
        items.append({
            "id": "", "title": "补测未取证的维度", "dimensions_targeted": list(untested), "subanchor": None, "findings": [],
            "why": "以下维度记为未测（E0）：" + "、".join(untested) + "；未测不记 0 分也不算通过，完整加权与门槛保持未测",
            "change": "；".join(f"{i}. {d}：{EVIDENCE_HINTS.get(d, '补齐取证')}" for i, d in enumerate(untested, start=1)),
            "expected_gain": {"dimensions": {}, "confidence": "低"},
            "effort": "S", "route_bucket": "evidence", "bridge_skill": "game-playtest-run", "owner_tool": "coding-agent",
            "acceptance": {"given": "同一构建", "when": "按清单补齐取证后重跑 score", "then": "这些维度不再是 E0"},
            "source": ADVICE_SOURCE,
        })

    for idx, it in enumerate(items, start=1):
        it["id"] = f"A{idx:03d}"

    batch = run_whatif_batch(metrics, scores, {"items": items}, config=config, evidence=evidence,
                             findings=findings, calibration=calibration) if items else {
        "items": [], "cap_warnings": [], "path_to_gate": None, "baseline": None}
    ranked = batch["items"][: max(1, int(max_items))] if batch["items"] else []

    weighted = scores.get("weighted") if isinstance(scores.get("weighted"), Mapping) else {}
    playability_vs_fun = _build_playability_vs_fun(
        dims_doc,
        lines_t=lines_t,
        quality_bar=quality_bar,
        active_findings=active,
        video=video,
    )
    design_prescription_handoff = _build_design_prescription_handoff(
        genre=g,
        playability_vs_fun=playability_vs_fun,
        items=ranked,
        active_findings=active,
        has_video=isinstance(video, Mapping),
    )
    out_advice: Dict[str, Any] = {
        "source": ADVICE_SOURCE,
        "genre": g,
        "quality_bar": quality_bar,
        "platform_profile": (gate or {}).get("platform_profile") or profile or gate_cfg.get("platform_profile"),
        "gate_status": (gate or {}).get("status") or (batch.get("baseline") or {}).get("gate_status"),
        "gate_blocking_reasons": list((gate or {}).get("blocking_reasons") or (batch.get("baseline") or {}).get("blocking_reasons") or []),
        "weighted": weighted.get("total_display", weighted.get("total")),
        "playability_vs_fun": playability_vs_fun,
        "design_prescription_handoff": design_prescription_handoff,
        "diagnosis": diagnosis,
        "items": ranked,
        "dropped_items": max(0, len(batch["items"]) - len(ranked)),
        "cap_warnings": list(batch.get("cap_warnings") or []),
        "path_to_gate": batch.get("path_to_gate"),
        "keep": keep,
        "polish": polish,
        "untested": untested,
        "honest_note": "自动草稿：按本轮分数、发现与视频分卡生成。派活前必须由评测者补上局号、帧号或截图，并改写成本游戏的具体做法；主观好不好玩仍以真人校准为准。",
    }
    if balance_pathologies:
        out_advice["balance_pathologies"] = balance_pathologies
    return out_advice


def _build_playability_vs_fun(
    dims_doc: Mapping[str, Any],
    *,
    lines_t: Mapping[str, Any],
    quality_bar: float,
    active_findings: Sequence[Mapping[str, Any]],
    video: Optional[Mapping[str, Any]],
) -> Dict[str, Any]:
    """Dual-axis diagnosis: Playability (D1/D2/D4/D12) vs Fun & Depth (D3/D5/D6/D7/D8/D9/D10)."""

    def _collect(dim_keys: Sequence[str]) -> Tuple[Optional[float], List[str]]:
        vals: List[float] = []
        weak: List[str] = []
        for dim in dim_keys:
            entry = dims_doc.get(dim) if isinstance(dims_doc.get(dim), Mapping) else {}
            if entry.get("not_applicable"):
                continue
            eff = _num(entry.get("effective_score"))
            if eff is None:
                continue
            raw = _num(entry.get("raw_score"))
            line = _platform_line(dim, lines_t)
            target = max(quality_bar, line or 0.0)
            basis = raw if (dim in SUBJECTIVE_DIMS and _is_bot_capped(entry) and raw is not None) else eff
            vals.append(eff)
            if basis < target or (line is not None and eff < line):
                weak.append(dim)
        avg = round_half_up(sum(vals) / len(vals), 2) if vals else None
        return avg, weak

    playability_score, playability_weak = _collect(PLAYABILITY_DIMS)
    fun_depth_score, fun_depth_weak = _collect(FUN_DEPTH_DIMS)

    has_blocking_bug = any(
        str(f.get("type") or "").upper() == "B" and f.get("blocking") is True
        for f in active_findings
    )
    has_playability_p0 = any(
        str(f.get("type") or "").upper() == "P0"
        and bool(set(str(d) for d in (f.get("dimensions") or [])) & set(PLAYABILITY_DIMS))
        for f in active_findings
    )
    has_any_p0 = any(str(f.get("type") or "").upper() == "P0" for f in active_findings)
    has_video_redline = bool(isinstance(video, Mapping) and (video.get("blocking_redlines") or []))

    if (
        has_blocking_bug
        or has_playability_p0
        or has_video_redline
        or playability_weak
        or (playability_score is not None and playability_score < quality_bar)
    ):
        verdict = "fix_playability_blockers_first"
        label = "先修可玩度硬伤（上手/操控/预警/稳定与阻断缺陷）"
    elif (
        fun_depth_weak
        or has_any_p0
        or (fun_depth_score is not None and fun_depth_score < quality_bar)
    ):
        verdict = "playability_ok_deepen_fun_via_design_guide"
        label = "可玩度已达标，转交 game-design-guide 深化好玩度与玩法深度"
    else:
        verdict = "healthy_polish_and_human_calibration"
        label = "可玩度与好玩度均达标，本轮以打磨与同轮真人校准为主"

    return {
        "playability_dims": list(PLAYABILITY_DIMS),
        "fun_depth_dims": list(FUN_DEPTH_DIMS),
        "playability_score": playability_score,
        "fun_depth_score": fun_depth_score,
        "playability_weak_dims": playability_weak,
        "fun_depth_weak_dims": fun_depth_weak,
        "stage_verdict": verdict,
        "stage_label": label,
    }


def _build_design_prescription_handoff(
    *,
    genre: str,
    playability_vs_fun: Mapping[str, Any],
    items: Sequence[Mapping[str, Any]],
    active_findings: Sequence[Mapping[str, Any]],
    has_video: bool = False,
) -> Dict[str, Any]:
    """Build handoff metadata and runnable prescribe CLI command for game-design-guide."""
    weak_dims = set(playability_vs_fun.get("playability_weak_dims") or []) | set(
        playability_vs_fun.get("fun_depth_weak_dims") or []
    )
    item_bridges = " ".join(str(it.get("bridge_skill") or "") for it in items)
    has_p0 = any(str(f.get("type") or "").upper() == "P0" for f in active_findings)

    skills: List[str] = []

    def _add(skill: str) -> None:
        if skill not in skills:
            skills.append(skill)

    if has_p0 or "game-design-review" in item_bridges:
        _add("game-design-review")
    if "D1" in weak_dims or "game-design-brief" in item_bridges:
        _add("game-design-brief")
        _add("game-design-loop")
    if (weak_dims & set(DESIGN_LOOP_DIMS)) or "game-design-loop" in item_bridges:
        _add("game-design-loop")
    if (weak_dims & set(DESIGN_BALANCE_DIMS)) or "game-design-balance" in item_bridges:
        _add("game-design-balance")

    target_dims = [d for d in ("D1", "D4", "D5", "D6", "D7", "D8", "D9", "D10") if d in weak_dims]
    extra_args = " --playtest-video video-score.json --playtest-brief brief.json" if has_video else ""
    command = (
        "python scripts/design_eval_cli.py prescribe "
        "--playtest-scores merged.json --playtest-metrics metrics.json "
        f"--playtest-findings findings.json{extra_args} --genre {genre} --out-dir design_prescription/"
    )
    note = (
        "检测到玩法/设计短板或活跃 P0，建议运行上述命令交由 game-design-guide 按设计理念输出改造方向与详细步骤。"
        if skills
        else "本轮未检出必须转交设计指南的玩法短板；如需进一步深化乐趣，可按需运行上述命令。"
    )
    return {
        "triggered": bool(skills),
        "recommended_skills": skills,
        "target_dims": target_dims,
        "command": command,
        "note": note,
    }


def render_advice_markdown(advice: Mapping[str, Any]) -> str:
    """Human-readable improvement plan (改进方案与意见)."""
    items = [x for x in advice.get("items") or [] if isinstance(x, Mapping)]
    lines: List[str] = ["# 改进方案与意见", ""]
    status = advice.get("gate_status") or "未判定"
    lines.append(f"- 品类：`{advice.get('genre')}`；平台档：`{advice.get('platform_profile') or '未指定'}`；门槛：**{status}**；加权总分：{advice.get('weighted') if advice.get('weighted') is not None else '不完整'}")
    weak = sorted([d for d in advice.get("diagnosis") or [] if d.get("score") is not None and d["score"] < d["target"]],
                  key=lambda d: (d["score"] - d["target"]) * (d.get("weight") or 1))
    if weak:
        lines.append("- 一句话诊断：主要短板在 " + "、".join(f"{d['dim']} {d['name']}（{_fmt(d['score'])}/{_fmt(d['target'])}）" for d in weak[:3]) + "。")
    else:
        lines.append("- 一句话诊断：适用维度都已达到质量线，本轮以保持与真人校准为主。")
    for r in advice.get("gate_blocking_reasons") or []:
        lines.append(f"- 门槛阻断：{r}")
    axis = advice.get("playability_vs_fun")
    if isinstance(axis, Mapping):
        p_weak = "、".join(axis.get("playability_weak_dims") or []) or "无"
        f_weak = "、".join(axis.get("fun_depth_weak_dims") or []) or "无"
        lines.extend([
            "",
            "### 可玩度 vs 好玩度双轴诊断",
            "",
            f"- 可玩度（D1/D2/D4/D12）：**{_fmt(_num(axis.get('playability_score')))}**（弱项：{p_weak}）",
            f"- 好玩度与深度（D3/D5/D6/D7/D8/D9/D10）：**{_fmt(_num(axis.get('fun_depth_score')))}**（弱项：{f_weak}）",
            f"- 阶段定性：`{axis.get('stage_verdict')}` — {axis.get('stage_label') or ''}",
        ])
    lines.append("")

    blocking = [x for x in items if x.get("gate_blocking")]
    lines.extend(["## 1. 必须先修（阻断项）", ""])
    if blocking:
        for x in blocking:
            lines.append(f"- **{x.get('id')} {x.get('title')}**：{x.get('change')}")
    else:
        lines.append("- 无阻断项。")
    lines.append("")

    lines.extend(["## 2. 提分最快的改进（按 What-If 优先分排序）", "",
                  "| 序 | 改进 | 预计加权提分 | 工作量 | 信心 | 交给 |", "| --- | --- | ---: | --- | --- | --- |"])
    for x in items:
        lines.append(f"| {x.get('computed_rank')} | {x.get('id')} {x.get('title')} | +{_fmt(_num(x.get('weighted_delta_display')) or 0.0)} | {x.get('effort')} | {x.get('confidence')} | {x.get('bridge_skill')} |")
    ptg = advice.get("path_to_gate")
    if isinstance(ptg, Mapping):
        combo = ptg.get("combo") or ptg.get("items") or []
        lines.extend(["", f"- 到门槛最短路径：{('、'.join(map(str, combo)) if combo else '已通过或无需组合')}；{ptg.get('note') or ptg.get('retest') or ''}"])
    for w in advice.get("cap_warnings") or []:
        lines.append(f"- 封顶提示：{w}")
    lines.append("")

    lines.extend(["## 3. 逐维意见", ""])
    for x in items:
        if x.get("gate_blocking") and not x.get("dimensions_targeted"):
            continue
        acc = x.get("acceptance") or {}
        lines.extend([
            f"### {x.get('id')} {x.get('title')}", "",
            f"- 问题与证据：{x.get('why')}",
            f"- 怎么改：{x.get('change')}",
            f"- 验收：给定 {acc.get('given')}，当 {acc.get('when')}，则 {acc.get('then')}",
            f"- 工作量 {x.get('effort')} · 信心 {x.get('confidence')} · 交给 {x.get('bridge_skill')}",
            "",
        ])
    polish = advice.get("polish") or []
    if polish:
        lines.extend(["**可选打磨（已过质量线，未进施工队列）**", ""])
        for p in polish:
            lines.append(f"- {p['dim']} {p['name']} {_fmt(p['score'])}：{p['action']}")
        lines.append("")

    lines.extend(["## 4. 保持项（别改坏）", ""])
    keep = advice.get("keep") or []
    lines.extend([f"- {k.get('title')}（{k.get('source')}）：{k.get('why')}" for k in keep] or ["- 暂无。"])
    lines.append("")

    lines.extend(["## 5. 机器给不了的", "",
                  "- 机器只能证明技术可玩和没有已知硬伤，证明不了好玩。主观维（D3 / D10 / D11A / D11B）要靠同轮真人校准。",
                  "- 真人试玩时先问四问：最好玩的瞬间？最想关掉的瞬间？还想再玩吗？会推荐给谁？"])
    if advice.get("untested"):
        lines.append("- 本轮未测：" + "、".join(advice["untested"]) + "，结论中不得写成通过。")
    handoff = advice.get("design_prescription_handoff")
    if isinstance(handoff, Mapping):
        rec = handoff.get("recommended_skills") or []
        rec_txt = "、".join(f"`{s}`" for s in rec) if rec else "无强制交接（按需使用）"
        lines.extend([
            "",
            "## 6. 下一步：用游戏设计指南开具玩法改进处方",
            "",
            f"- 推荐交接技能：{rec_txt}",
            f"- 说明：{handoff.get('note') or ''}",
            "",
            "```bash",
            str(handoff.get("command") or ""),
            "```",
        ])
    lines.extend(["", "## 7. 下一轮验证", "",
                  "1. 按上表顺序施工，一次只改一类问题，并保留本轮的保持项。",
                  "2. 新构建用同一口径重跑：`validate` → `metrics` → `score` → `gate`（有视频再跑 `video-probe` / `video-score`）。",
                  "3. 用 `report --previous-merged` 做轮次 Delta，任一维下降 ≥0.5 先回滚排查。",
                  "4. 关闭发现必须新存档重放 2/2，上手类改动再加一次新人盲玩。", "",
                  f"> {advice.get('honest_note')}", ""])
    return "\n".join(lines)
