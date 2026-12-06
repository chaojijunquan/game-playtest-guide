# 视频录制规格与打击感启用计划

在试玩简报阶段先锁定录屏规格与打击感专项模式，避免采样后再重录或用动作标准误杀慢节奏品类。

## 1. 四大品类录屏档位与打击感模式

| 品类 (`--genre`) | 推荐采样帧率 | 打击感专项 (`hit_feel`) | 静止面积参考线 (`M4 / A4`) | 适用要点 |
|---|---|---|---|---|
| `action` | **60fps**（顿帧/闪白 16.7ms 精度） | `full`（完整 E1–E8） | `<= 0.40`（超出触发 A4 3.0 硬封顶） | 必录战斗命中、受击与连招段，建议带声轨测 E5 同步 |
| `card-rpg` | **30fps**（特效密集可 60fps） | `turnbased_four_beat`（出牌→结算→飘字→状态） | `<= 0.65`（豁免动作类 40% 封顶） | E3 震屏 / E4 击退允许记 `not_applicable` |
| `management` | **30fps** | `not_applicable`（零误伤） | `<= 0.70`（豁免动作类 40% 封顶） | 重点看交互反馈、HUD 稳态与转场卡顿 |
| `puzzle` | **30fps** | `not_applicable`（零误伤） | `<= 0.75`（豁免动作类 40% 封顶） | 仅按交互动画窗口考核步进，不误杀思考停顿 |

## 2. 编码封装与时长/体积预算

| `--format` | 扩展名 | 视频编码 | 像素格式 | 音频编码 | 默认场景 |
|---|---|---|---|---|---|
| `mp4` / `h264`（默认） | `.mp4` | `libx264` | `yuv420p` | `aac` 48kHz 128k | 通用最高兼容性与小体积（`-movflags +faststart`） |
| `mpeg4` | `.mp4` | `mpeg4` | `yuv420p` | `aac` 48kHz 128k | 无 `libx264` 环境兜底 |
| `mpeg2` | `.mpg` | `mpeg2video` | `yuv420p` | `mp2` 48kHz 192k | 传统 MPEG-2 `.mpg` 归档要求 |

- 单段时长建议 15–60 秒（覆盖一次完整战斗或核心交互循环）；体积硬熔断默认 `--max-size-mb 1024`，内存守卫默认 `--min-available-mb 3000`。
- **无声轨降级口径**：允许录无声画面，但后续 `M6` 与 `E5` 会诚实记为 `untested`（从有效分母重归一，不补 0 亦不默认通过）。

## 3. 采集器选型与预检命令

- **桌面 / Godot / Unity / 原生 EXE**：使用内置 CLI `record`，简报阶段先跑 `--dry-run` 确认命令与参数：
  ```bash
  python scripts/playtest_eval_cli.py record --out rec.mp4 --duration 30 --fps 60 --genre action --format mp4 --dry-run
  ```
- **Web / H5 浏览器游戏**：在 Web 试玩驱动 `playtest_driver.mjs` 中开启 `--record-video rec.mp4 --record-mode playwright|cdp --record-fps 30|60 --record-format mp4|mpeg4|mpeg2`。
- **已有外部录屏**：直接支持 `.mp4` / `.mpg` / `.mpeg` / `.mkv` / `.webm` / `.mov` / `.gif` 喂入 `video-probe`，无需二次转码。
