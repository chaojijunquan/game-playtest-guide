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
  - **MP4 编码器自动降级链**：`--format mp4` 按 `libx264 -> libopenh264 -> h264_nvenc -> h264_qsv -> h264_mf -> h264_videotoolbox -> h264_vaapi -> mpeg4` 顺序自动探测并匹配编码参数，全部不可用时才返回退出码 `3`。
  - **Windows `gdigrab` 窗口标题提示**：`gdigrab` 匹配含中文 / 非 ASCII 字符或浏览器后缀的窗口标题时易返回退出码 `2`。建议桌面窗口使用**纯 ASCII 标题**（如 `MyGame`），Web 游戏则优先使用精准裁切舞台画布的浏览器驱动录屏（避免窗口黑边抬高 `static_area_ratio`）。
- **Web 浏览器游戏**（Playwright 上下文录屏或 CDP 帧流管道）：
  ```bash
  node playtest_driver.mjs --url http://127.0.0.1:4173 --record-video rec.mp4 --record-mode playwright --record-fps 30 --record-format mp4 --max-video-mb 1024
  ```
  `playwright` 模式的原生采样约 25fps，适合通用试玩。动作与打击感要 60fps 精测时改用 `--record-mode cdp --record-fps 60`。若 CDP 有效步进低于页面真实帧率，建议在 `video-probe` / `video-score` 传入 `--runs runs.jsonl` 做页面真实 FPS 与录屏通道步进交叉校验。
- **防孤儿与空录守卫**：进程托管在 `try/finally` 中，终止时优先向 `ffmpeg` 发送 `q\n` 等待 ≤ 3s 完整落盘 MP4 `moov` 原子；0 字节空录或超 `--max-mb` 立即熔断报错（退出码 `2`）。

## 2b. Web 游戏带声轨采集方案（打通 M6 / E5 音画同步闭环）

浏览器 CDP 截帧与 Playwright 原生 `recordVideo` 默认不含音频轨，会导致 `M6`（音频伴随）与 `E5`（打击分层与声画同步）诚实标为 `untested`。要实测 `has_audio=true` 与音画偏差 `|Δframes| <= 1`，推荐以下两种只读零侵入方案：

### 方案 A：页面内只读 `MediaStreamDestination` + `canvas.captureStream(60)` 合流（跨平台）

在游戏主音频总线末尾挂接一个**只读旁路镜像**（严禁修改音量、逻辑或主输出链路），与画布流合入 `MediaRecorder` 导出 `.webm` 后由 `ffmpeg` 转封装为标准 `.mp4`：

```js
// 仅在只读试玩页/测试钩子中旁路镜像，不改任何游戏逻辑与主输出
const dest = audioCtx.createMediaStreamDestination();
masterGain.connect(dest); // 与主输出并行，仅镜像录音

const canvasStream = gameCanvas.captureStream(60);
const combined = new MediaStream([
  ...canvasStream.getVideoTracks(),
  ...dest.stream.getAudioTracks(),
]);
const recorder = new MediaRecorder(combined, { mimeType: 'video/webm;codecs=vp9,opus' });
const chunks = [];
recorder.ondataavailable = (e) => { if (e.data.size > 0) chunks.push(e.data); };
recorder.start();
// 试玩结束后停止并保存为 rec_av.webm，再转封装为 60fps H.264/AAC .mp4：
```

```bash
ffmpeg -y -i rec_av.webm -r 60 -c:v libx264 -pix_fmt yuv420p -c:a aac -ar 48000 -b:a 128k -movflags +faststart rec_av.mp4
```

### 方案 B：Windows `ffmpeg` WASAPI / 虚拟声卡 loopback 同步合流

当不便修改页面或需要抓取完整系统音频时，可在 Windows 上启用「立体声混音（Stereo Mix）」或虚拟声卡（如 VB-Cable）并通过 `dshow` / WASAPI loopback 与 `gdigrab` 同步合流：

```powershell
# 1. 列出本机可用音频采集设备（定位虚拟声卡或立体声混音名称）
ffmpeg -hide_banner -list_devices true -f dshow -i dummy

# 2. 使用纯 ASCII 窗口标题（或 desktop）同步抓取 60fps 画面与环回声轨
ffmpeg -hide_banner -y `
  -f gdigrab -framerate 60 -i "title=MyGame" `
  -f dshow -i "audio=CABLE Output (VB-Audio Virtual Cable)" `
  -t 30 -c:v libx264 -pix_fmt yuv420p -preset veryfast -crf 20 `
  -c:a aac -ar 48000 -b:a 128k -movflags +faststart rec_av.mp4
```

> 采集完成后执行 `video-probe rec_av.mp4 --out-dir probe_out --genre action --width 320`，确认 `track_a.audio.has_audio == true`，再运行 `video-score probe_out/video-probe.json --runs runs.jsonl` 即可获得实测 `M6` 与 `E5` 评分。

## 3. 单遍 O(1) 内存逐帧取证（`video-probe`）

```bash
python scripts/playtest_eval_cli.py video-probe rec.mp4 --out-dir probe_out --genre action --mode auto --span 24 --max-sheets 6
# 俯视角小实体动作游戏（建议 --width 320 提升微震屏与局部闪白检出精度）
python scripts/playtest_eval_cli.py video-probe rec.mp4 --out-dir probe_out --genre action --width 320 --span 24 --max-sheets 6
# 离线自检/无视频演练模式（内置 6 套合成预设）
python scripts/playtest_eval_cli.py video-probe --synthetic hitfeel_combat --out-dir probe_out --genre action
```

- 默认分析分辨率 `160×90`；**俯视角小实体 / 微幅高频震屏游戏建议显式传 `--width 320`**，1D 投影互相关位移阈值与对齐残差会自动按分辨率平滑校准，稳定检出 1–2px 微震屏与局部亮斑，同时内存仍保持 O(1)（仅前后两帧与 16×9 在线方差累加器）。
- **模态菜单 / 选卡 `ui_pause` 识别**：画面大面积结构突变（进入帧 `changed_ratio >= 0.18` 且非黑屏）后紧接连续静帧（`>= max(8, round(0.25 * fps))` 帧、区间与相邻帧 0 黑帧）会记入 `track_a.ui_pause_events`，自动从 Track B 顿帧统计中剔除，避免误触发 `VF-HITSTOP-EXCEED`。
- **输出产物（`probe_out/`）**：
  - `video-probe.json`：完整 Track A（冻帧/黑屏/步进/`ui_pause`/VFX/光敏频闪/16×9 热图/HUD/音频/可选 `telemetry_cross_check`）与 Track B（闪白/顿帧/1D 投影震屏/击退/音画同步偏移）结构化数据；
  - `timeline.csv`：逐帧标量时间线（亮度、帧差、对齐残差、亮像素占比、`(dx,dy)`、HUD 帧差、音频 RMS）；
  - `events.json` / `events.md`：按时间排序的候选异常与命中事件清单；
  - `sheet_*.png` + 同名 `.json`：带帧号与时间戳角标的连帧拼图（`ffmpeg` 缺少 `drawtext` 时自动回退为纯 Python 5×7 位图字体角标 `F0123 2.05s`，无需 Pillow；`action` 品类或 `--hit-feel on` 无命中异常时保底补 1 张 `sheet_combat_peak_f<N>.png` 战斗高光拼图）。

## 4. 拼图复核要点

- 冻帧、黑屏、WCAG 频闪、过曝与 16×9 静止比为**机器客观实测**；
- 顿帧精确帧数、闪白位置方向、击退硬直与「手绘 12fps 风格 vs 掉帧滑步」属**候选证据**，必须打开 `sheet_*.png` 逐帧确认后再写入最终评审。
