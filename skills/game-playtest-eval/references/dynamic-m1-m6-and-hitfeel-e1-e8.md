# 视频动态评测（M1–M6）与打击感专项（E1–E8）口径

单次 `video-score` 基于 `video-probe.json` 同步产出全品类通用动态分卡（M1–M6）、动作/战斗打击感分卡（E1–E8）、红线发现草稿与方案 A 回填补丁（`evidence_patch`），配置单一真源见 `configs/video-eval.yaml`。

## 1. 轨道 A：全品类通用动态分卡（M1–M6，0–5 分，步长 0.5）

| 维度 | 权重 | 核心客观指标 | Bot 封顶 | 关键红线与降级 |
|---|---:|---|---:|---|
| **M1 帧率流畅与冻帧** | 25% | `freeze_run_max_ms`、`freeze_events_per_min`、`black_frame_ratio` | 5.0 (E3) | 冻帧 ≥ 500ms 或黑屏 > 2% 压至 ≤ 1.5 并产 `VF-FREEZE-BLACK (B)` |
| **M2 动作连贯与步进** | 20% | `effective_anim_fps`、`stepped_anim_ratio`、`motion_smoothness` | 4.5 (E2) | 低于品类下限封顶 2.5；需对照拼图区分艺术逐帧风格 |
| **M3 特效与光敏安全** | 20% | `flashes_per_sec_max`、`overexposed_area_p95`、`vfx_burst_count` | 4.0 (E2) | 1s 闪光 > 3 次封顶 2.0 并产 `P0`；过曝 p95 > 35% 封顶 2.5 |
| **M4 动静活跃度** | 15% | 16×9=144 网格实测 `static_area_ratio` | 5.0 (E3) | 按四大品类自适应防误杀（见下表） |
| **M5 镜头与 HUD 稳定** | 10% | `hud_edge_stability`、`camera_jitter_score`、`hard_cut_black_flashes` | 4.5 (E2) | HUD 随震屏晃动扣分并桥接 `game-ui-eval` / `game-ui-add` |
| **M6 音频伴随与清晰度** | 10% | `has_audio`、`active_audio_ratio`、`clipping_ratio` | 4.0 (E2) | **无声轨记 `untested`（从有效权重重归一）**；削波 > 1% 封顶 2.5 |

### 四大品类 `static_area_ratio` 防误杀矩阵

| 品类 | 正常上限 | 触发 `D11A·A4` 3.0 硬封顶 | E1–E8 默认模式 |
|---|---:|---|---|
| `action` | `<= 0.40` | **是**（`> 0.40` 触发 3.0 封顶） | `full` |
| `card-rpg` | `<= 0.65`（警示 `0.80`） | **豁免**（不触发 3.0 封顶） | `turnbased_four_beat`（E3/E4 可 `not_applicable`） |
| `management` | `<= 0.70`（警示 `0.85`） | **豁免**（不触发 3.0 封顶） | `not_applicable`（零误伤） |
| `puzzle` | `<= 0.75`（警示 `0.90`） | **豁免**（不触发 3.0 封顶） | `not_applicable`（零误伤） |

## 2. 轨道 B：打击感专项分卡（E1–E8）

- **官方合成公式（步长 0.5，半入舍入）**：
  ```text
  hit_feel_composite = round_half_up(0.5 * avg(measured(E1..E5)) + 0.3 * E7 + 0.2 * E8, 0.5)
  ```
- **核心护栏**：
  - `E6 输入响应` **独立单列**，绝不进入合成公式；无按键叠加且未联查 `runs.jsonl` 时诚实标 `untested`；
  - `E5 音频分层与同步` 无声轨时诚实标 `untested`；有声轨要求音画偏差 `|Δframes| <= 1`；
  - 单样本（`< 2` 次命中）封顶 `3.5` 并标 `sample_insufficient`；
  - 独立打击感分卡 AI 代评最高 `4.5`（5.0 须真人书面确认）；
  - **回填进方案 A `D3` 时，未真人校准仍严守 Bot 主观维 `4.0` 硬封顶**。
- **5 条打击感红线自动草稿**：① 吞键（`VF-INPUT-DROP`, `P0`）；② 1 秒闪光 > 3 次（`VF-WCAG-FLASH`, `P0`）；③ 切场景慢动作残留（`VF-SLOWMO-LEAK`, `P0`）；④ 单次顿帧 > 120ms 或滚动 > 300ms/s（`VF-HITSTOP-EXCEED`, `P1`）；⑤ 缺少减震/减闪设置证据（`VF-ACCESSIBILITY-MISSING`, `P2`）。

## 3. CLI 用法与整改桥接

```bash
python scripts/playtest_eval_cli.py video-score probe_out/video-probe.json video-score.json --genre action [--runs runs.jsonl] [--manual manual.json] [--calibrated] [--require-pass]
python scripts/playtest_eval_cli.py score metrics.json primary.json --config configs/art-first.yaml --evidence evidence.json --video video-score.json
python scripts/playtest_eval_cli.py report metrics.json primary.json merged.json gate.json report.md --video video-score.json
```

- 不传 `--video` 时既有纯遥测/纯截图打分与 G1–G6 100% 零改动；
- 检出 D3 / E1–E8 扣分或红线时，在报告与任务卡中直接桥接 `game-hit-feel-brief`（定方案）与 `game-hit-feel-add`（落地四档 `FeedbackDirector`）。
