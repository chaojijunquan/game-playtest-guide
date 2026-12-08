---
name: game-playtest-run
description: >-
  按三层试玩采集只读证据：技术可玩、体验缺陷与真人四问，加上画像、序贯停样、发现台账和盲玩。
  采样用本技能；定靶用 game-playtest-brief；打分用 game-playtest-eval；放行用 game-playtest-gate。
---

# 试玩采样

只产生可复核的局记录、截图和发现。不直接改加权分，也不宣布放行。

## 步骤

1. 读 `references/three-layer-playtest.md`。先过技术可玩，再记体验缺陷，最后才问真人。弱信号不锚定成乐趣结论。
2. 读 `references/gameplay-invariants-and-web-runner.md`。动作类用真实键鼠或触屏。`render_game_to_text()` 只读。
3. 读 `references/video-recording-and-probe.md`。一键录制实机视频并逐帧取证：
   - 桌面/引擎：`python scripts/playtest_eval_cli.py record --out rec.mp4 --duration 30 --fps 60 --format mp4`（先加 `--dry-run` 预检命令）
   - Web 浏览器：使用 Web 驱动 `--record-video rec.mp4 --record-fps 30|60 --record-format mp4|mpeg4|mpeg2`
   - 逐帧取证：`python scripts/playtest_eval_cli.py video-probe rec.mp4 --out-dir probe_out --genre action [--width 320] [--runs runs.jsonl]`（产出 `video-probe.json`、`timeline.csv`、`events.json`、`events.md`、`sheet_*.png`）
4. 读 `references/personas-sampling-and-qa-guardrails.md`。按 L0/L1/L2 与画像采样，用 Wilson 序贯停样和内存守卫。禁止为了变绿去改脏工作树。
5. 读 `references/findings-ledger-and-blind-play.md`。P0/P1/P2/B/L 都要能重放。盲玩只记观察。
6. 模板在 `templates/`。三引擎只读探针的字节副本在 `examples/godot`、`examples/phaser`、`examples/unity`，均支持 v1.6 战斗数值只读埋点（`record_enemy_kill` / `record_wave_summary` / `record_hitfeel_event`）并自动写入 `combat_telemetry`。
7. 把局文件放在本轮输出目录，再运行 `python scripts/playtest_eval_cli.py validate <runs.jsonl>`。低帧局应被排除，只读快照失败则整份校验失败。

## 交回

- `runs.jsonl`、实机视频与 `probe_out/`（时间线、事件表、带帧号拼图 `sheet_*.png`）、截图、盲玩日志、真人四问与发现台账
- 停样结论（继续或停止）和被排除的低帧局
