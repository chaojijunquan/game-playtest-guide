# 一键录屏与逐帧取证指南

本技能使用纯 Python 3.9+ 标准库单文件 CLI（零 OpenCV / NumPy / Pillow / ffprobe 强依赖）完成录屏与单遍 O(1) 内存逐帧扫描。

## 1. 四级离线 `ffmpeg` 自动发现（零 `ffprobe` 强依赖）

CLI 自动按以下顺序定位 `ffmpeg`，未安装 `ffprobe` 时直接解析 `ffmpeg -hide_banner -i` stderr 获取分辨率、帧率、时长与音轨：
1. 显式 `--ffmpeg <path>` 或环境变量 `PLAYTEST_FFMPEG` / `FFMPEG_BIN`；
2. 系统 `PATH` 中的 `ffmpeg`；
3. 可选已安装的 `imageio_ffmpeg`（未安装时静默跳过）；
4. 本地 Playwright 缓存目录中的 `ms-playwright/ffmpeg-*`（自动优先选最新修订版）。
全部缺失时返回结构化退出码 `3` 与安装指引。

## 2. 跨平台一键录屏

- **桌面 / 引擎游戏**（Windows `gdigrab`、macOS `avfoundation`、Linux `x11grab`）：
  ```bash
  # 先预检命令（零弹窗）
  python scripts/playtest_eval_cli.py record --out rec.mp4 --duration 30 --fps 60 --source auto --format mp4 --dry-run
  # 正式录制指定窗口（支持 --window / --window-title）
  python scripts/playtest_eval_cli.py record --out rec.mp4 --duration 30 --fps 60 --source window --window "MyGame" --format mp4 --max-mb 1024
  ```
- **Web 浏览器游戏**（Playwright 上下文录屏或 CDP 帧流管道）：
  ```bash
  node playtest_driver.mjs --url http://127.0.0.1:4173 --record-video rec.mp4 --record-mode playwright --record-fps 30 --record-format mp4 --max-video-mb 1024
  ```
  `playwright` 模式的原生采样约 25fps，适合通用试玩。动作与打击感要 60fps 精测时改用 `--record-mode cdp --record-fps 60`。
- **防孤儿与空录守卫**：进程托管在 `try/finally` 中，终止时优先向 `ffmpeg` 发送 `q\n` 等待 ≤ 3s 完整落盘 MP4 `moov` 原子；0 字节空录或超 `--max-mb` 立即熔断报错（退出码 `2`）。

## 3. 单遍 O(1) 内存逐帧取证（`video-probe`）

```bash
python scripts/playtest_eval_cli.py video-probe rec.mp4 --out-dir probe_out --genre action --mode auto --span 24 --max-sheets 6
# 离线自检/无视频演练模式（内置 6 套合成预设）
python scripts/playtest_eval_cli.py video-probe --synthetic hitfeel_combat --out-dir probe_out --genre action
```

- 默认分析分辨率 `160×90`（高精可 `--width 320`），内存仅保留前后两帧与 16×9 网格在线方差累加器。
- **输出产物（`probe_out/`）**：
  - `video-probe.json`：完整 Track A（冻帧/黑屏/步进/VFX/光敏频闪/16×9 热图/HUD/音频）与 Track B（闪白/顿帧/1D 投影震屏/击退/音画同步偏移）结构化数据；
  - `timeline.csv`：逐帧标量时间线（亮度、帧差、对齐残差、亮像素占比、`(dx,dy)`、HUD 帧差、音频 RMS）；
  - `events.json` / `events.md`：按时间排序的候选异常与命中事件清单；
  - `sheet_*.png` + 同名 `.json`：原生 `ffmpeg` 渲染的带帧号拼图（若缺少字体支持自动降级为纯拼图 + JSON 帧号索引表）。

## 4. 拼图复核要点

- 冻帧、黑屏、WCAG 频闪、过曝与 16×9 静止比为**机器客观实测**；
- 顿帧精确帧数、闪白位置方向、击退硬直与「手绘 12fps 风格 vs 掉帧滑步」属**候选证据**，必须打开 `sheet_*.png` 逐帧确认后再写入最终评审。
