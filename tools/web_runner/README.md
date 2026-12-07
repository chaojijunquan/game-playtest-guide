# 可选 Web 真跑套件

Python 版 `playtest_eval` CLI 可以完全脱离 Node 与 Playwright 独立打分、合并、过门槛和出报告。不需要浏览器时，不要安装本目录。

`web_runner` 只是可选增强：

- `playtest_driver.mjs` 吸收动作序列 JSON（`steps[].buttons` / `frames` / `mouse_x` / `mouse_y`）、移动端视口与触控，以及动态遮罩截图。它只发送真实键鼠或触屏，只读采集 `render_game_to_text()` 与 `window.__PLAYTEST_TELEMETRY__`，监听 `console.error` 与 `pageerror`。`try/finally` 会关掉浏览器和全部录屏子进程。产物是 `runs.jsonl` 与 `shots/<run_id>_t<sec>.png`。
- `invariants_template.spec.mjs` 给出 7 条玩法不变量模板：计分、无操作必败、结算按钮可见文字、`render_game_to_text()` 合法、设计意图压迫、实体交互不对称的 `QA FLAG`、静音切换。

`page.clock` 仅限 Layer ① 确定性回归单测，严禁用于 L1/L2 真实性能与手感采样轮。

## 一键录制 MP4 / MPEG 试玩视频（v1.1）

`playtest_driver.mjs` 原生集成录屏，无需外部 OBS 钩子（旧 `--record-cmd` 仍然保留兼容）：

```bash
# 通用试玩：H.264 .mp4，30fps（默认）
node tools/web_runner/playtest_driver.mjs --actions-file templates/video-record.example.json \
  --url http://127.0.0.1:8000/demo/playtest-lab.html --out-dir output/playtest \
  --record-video auto --record-format h264 --record-fps 30 --record-mode playwright --max-video-mb 1024

# 动作 / 打击感精测：60fps
node tools/web_runner/playtest_driver.mjs --actions-file templates/video-record.example.json \
  --record-video auto --record-fps 60

# 经典 MPEG-2 .mpg 容器
node tools/web_runner/playtest_driver.mjs --actions-file templates/video-record.example.json \
  --record-video clips/demo.mpg --record-format mpeg2
```

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--record-video <path\|auto>` | 关闭 | 开启内置录屏。`auto` 输出 `<out-dir>/videos/<run_id>.<ext>`；显式路径在多局时自动追加 `-<run_id>` 后缀 |
| `--record-audio auto\|off` | `auto` | v1.4 原生同步音画混流：开启 `--record-video` 且非 `off` 时传入 `--autoplay-policy=no-user-gesture-required`，自动探测 `window.__PLAYTEST_AUDIO_STREAM__` 用 `MediaRecorder` 同步录音，结束时按毫秒偏移（`-itsoffset` / `-ss`）以 `-c:v copy -c:a aac -b:a 128k -shortest` 混流并回写 `has_audio: true` 与 `audio_mux_offset_ms`；无流或空音轨时安静回退纯视频，绝不伪造音轨 |
| `--record-format mp4\|h264\|mpeg4\|mpeg2` | `h264` | `mp4` 是 `h264` 的规范别名；`h264` 输出 `.mp4`（libx264 / yuv420p / +faststart，全平台兼容）；`mpeg4` / `mpeg2` 输出 `.mpg` |
| `--record-fps <int>` | `30` | 通用试玩 30fps；动作 / 打击感精测用 `60`（16.7ms/帧，顿帧与闪白帧级可辨） |
| `--record-mode playwright\|cdp` | `playwright` | `playwright`：context `recordVideo` 录 `.webm` 后用 ffmpeg 转封装为目标格式与帧率，稳定零侵入。它的原生采样约 25fps，`--record-fps 60` 只会补重复帧。Playwright 会在页面关闭后补约 1 秒末帧，转码时按动作结束时刻自动截掉，避免被判成冻帧；`cdp`：CDP `Page.startScreencast` JPEG 帧流按到达帧的挂钟时间戳定步重采样后直管 `ffmpeg -f image2pipe`（导出时长与真实物理录屏时长严格对齐，绝不压缩时间轴），适合精准 60fps 动作精测 |
| `--max-video-mb <MB>` | `1024` | 体积硬熔断：录制中与转码中均挂载定时轮询守卫（支持小数 MB），超限立即中止捕获/转码、删除超限产物并报错；0 字节空录同样判失败 |

**ffmpeg 多级离线定位**（与 Python 侧同口径，找不到时报清晰错误而非堆栈）：

1. 环境变量 `PLAYTEST_FFMPEG` / `FFMPEG_BIN`；
2. `PATH` 中的 `ffmpeg`；
3. 本机 Python `imageio_ffmpeg`（`pip install imageio-ffmpeg`）自动探测；
4. Playwright 缓存 `ms-playwright/ffmpeg-*`（Windows / macOS / Linux 各自缓存目录）。

**防孤儿守卫**：正常结束、异常报错或收到 SIGINT/SIGTERM，全部收敛进同一个幂等异步清理函数——先向录制 ffmpeg 发 `q` 优雅收尾（≤3 秒，保证 MP4 `moov` 原子落盘可播）后超时强杀，再清理 `--record-cmd` 外部命令整棵进程树（Windows `taskkill /T /F`，POSIX 进程组），最后 `browser.close()`；信号路径在清理全部完成后才退出，绝不绕过收尾。

**元数据回写**：录制成功后每局 `runs.jsonl` 行追加 `video_path` / `video_format` / `video_fps` / `video_bytes` / `video_mode` 五个字段，直接衔接 Python 侧逐帧取证：

```bash
# 常规分析（160x90）
python -B tools/playtest_eval_cli.py video-probe output/playtest/videos/r1.mp4 --genre action --out-dir output/video-r1
# 俯视角小实体动作游戏建议 --width 320，并在评分时传 --runs 交叉校验页面真实 FPS 与 CDP 步进
python -B tools/playtest_eval_cli.py video-probe output/playtest/videos/r1.mp4 --genre action --width 320 --out-dir output/video-r1
python -B tools/playtest_eval_cli.py video-score output/video-r1/video-probe.json output/video-r1/video-score.json --runs output/playtest/runs.jsonl
```

> **Windows 录屏提示**：若改用 Python 侧 `record` 子命令通过 `gdigrab` 录窗口，请确保目标窗口标题为**纯 ASCII 字符**（含中文或浏览器后缀易匹配失败）；Web 游戏优先使用本目录浏览器驱动精准裁切画布，避免黑边抬高 `static_area_ratio`。

### Web 带声轨采集方案（打通 `M6` / `E5` 音画同步闭环）

Playwright `recordVideo` 与 CDP `Page.startScreencast` 仅采集画面流，不带声轨（`M6` / `E5` 会诚实标 `untested`）。需要实测 `has_audio=true` 与音画偏差 `|Δframes| <= 1` 时，可任选以下两种只读方案：

1. **页面内只读 `AudioContext.createMediaStreamDestination()` + `canvas.captureStream(60)` 经 `MediaRecorder` / `ffmpeg` 合流**：
   ```js
   // 仅在只读测试通道旁路镜像主音频总线，不改游戏逻辑与主输出
   const dest = audioCtx.createMediaStreamDestination();
   masterGain.connect(dest);
   const stream = new MediaStream([
     ...gameCanvas.captureStream(60).getVideoTracks(),
     ...dest.stream.getAudioTracks(),
   ]);
   const recorder = new MediaRecorder(stream, { mimeType: 'video/webm;codecs=vp9,opus' });
   ```
   录得 `rec_av.webm` 后执行：
   ```bash
   ffmpeg -y -i rec_av.webm -r 60 -c:v libx264 -pix_fmt yuv420p -c:a aac -ar 48000 -b:a 128k -movflags +faststart rec_av.mp4
   ```
2. **Windows `ffmpeg` WASAPI / 虚拟声卡 loopback 同步合流**：
   ```powershell
   # 先列出本机音频设备（如 VB-Cable 或 Stereo Mix）
   ffmpeg -hide_banner -list_devices true -f dshow -i dummy
   # 使用纯 ASCII 窗口标题同步采集 60fps 画面与系统环回声轨
   ffmpeg -hide_banner -y `
     -f gdigrab -framerate 60 -i "title=MyGame" `
     -f dshow -i "audio=CABLE Output (VB-Audio Virtual Cable)" `
     -t 30 -c:v libx264 -pix_fmt yuv420p -preset veryfast -crf 20 `
     -c:a aac -ar 48000 -b:a 128k -movflags +faststart rec_av.mp4
   ```

配置样例见 [`templates/video-record.example.json`](../../templates/video-record.example.json)。单元与集成测试见 `tests/test_web_runner_video.mjs`（未安装 Playwright 时端到端用例自动优雅跳过，核心单元照常全跑；按下节装好依赖后则真录一段 mp4 并校验）。

## 安装与自测

仓库根目录的 `package.json` 只服务本目录，并且把 Playwright 锁在一个确定版本。`node_modules/` 已被忽略，全仓门禁也不会扫描它。

```bash
npm ci                 # 按 package-lock.json 安装 Playwright
npm run browsers       # 下载 Chromium（只需一次）
npm run test:web       # 单元 + 真浏览器录屏端到端，应为 0 跳过
```

## 基础用法

在仓库根目录、并且已经按上节安装好依赖时：

```bash
node tools/web_runner/playtest_driver.mjs --actions-file templates/actions-sequence.example.json --out-dir output/playtest
node --check tools/web_runner/playtest_driver.mjs
node --check tools/web_runner/invariants_template.spec.mjs
```

移动端视口加 `--mobile`。遮罩选择器可重复 `--mask`。外部录屏命令用 `--record-cmd`，无论成功失败都会在 `finally` 里结束。
