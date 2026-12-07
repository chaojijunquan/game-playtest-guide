/**
 * Optional real-input browser driver.
 * Sends keyboard, mouse, or touch only. Reads render_game_to_text() and
 * window.__PLAYTEST_TELEMETRY__. Always closes the browser and any recording
 * process in finally. Python playtest_eval does not need this file.
 *
 * v1.1: native video recording. `--record-video <path|auto>` captures each run
 * via Playwright recordVideo (default) or a CDP screencast pipe, then wraps the
 * capture into H.264 .mp4 (default) or MPEG-4 / MPEG-2 .mpg with a discovered
 * ffmpeg binary. Oversized or empty output trips a fuse and never stays on disk.
 */
import { spawn } from "node:child_process";
import { appendFile, mkdir, readFile, readdir, rename, rm, stat, unlink, writeFile } from "node:fs/promises";
import { existsSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";

const FRAME_MS = 1000 / 60;

export const KEY = {
  up: "ArrowUp",
  down: "ArrowDown",
  left: "ArrowLeft",
  right: "ArrowRight",
  space: "Space",
  enter: "Enter",
  escape: "Escape",
  shift: "ShiftLeft",
  tab: "Tab",
  backspace: "Backspace",
  w: "KeyW",
  a: "KeyA",
  s: "KeyS",
  d: "KeyD",
  f: "KeyF",
  m: "KeyM",
  p: "KeyP",
  v: "KeyV",
  l: "KeyL",
  c: "KeyC",
  r: "KeyR",
  i: "KeyI",
  j: "KeyJ",
  k: "KeyK",
  "1": "Digit1",
  "2": "Digit2",
  "3": "Digit3",
  "4": "Digit4",
  "5": "Digit5",
  "6": "Digit6",
  "7": "Digit7",
  "8": "Digit8",
  "9": "Digit9",
};

const RECORD_MODES = new Set(["playwright", "cdp"]);
const RECORD_AUDIO_MODES = new Set(["auto", "off"]);

const FORMAT_ALIASES = { mp4: "h264", h264: "h264", mpeg4: "mpeg4", mpeg2: "mpeg2" };

function normalizeFormat(format) {
  const canonical = FORMAT_ALIASES[format];
  if (!canonical) {
    throw new Error(`unsupported record format: ${format}`);
  }
  return canonical;
}

const CODEC_ARGS = {
  h264: ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-preset", "veryfast", "-crf", "20", "-movflags", "+faststart"],
  mpeg4: ["-c:v", "mpeg4", "-qscale:v", "4", "-pix_fmt", "yuv420p"],
  mpeg2: ["-c:v", "mpeg2video", "-b:v", "6000k", "-pix_fmt", "yuv420p"],
};

export function extForFormat(format) {
  const canonical = normalizeFormat(format);
  return canonical === "h264" ? "mp4" : "mpg";
}

export function buildFfmpegArgs({ mode = "playwright", input = "", output, format = "h264", fps = 30, trimS = null }) {
  const codec = CODEC_ARGS[normalizeFormat(format)];
  if (mode === "cdp") {
    return [
      "-y", "-hide_banner", "-loglevel", "error",
      "-f", "image2pipe", "-framerate", String(fps), "-i", "pipe:0",
      ...codec, "-an", output,
    ];
  }
  if (mode !== "playwright") {
    throw new Error(`unsupported record mode: ${mode}`);
  }
  if (!input) {
    throw new Error("buildFfmpegArgs playwright mode requires input");
  }
  // Playwright pads ~1s of the last frame after page.close(); trimming to the active
  // window keeps that padding from being scored as a frozen frame (V11-FIX-3).
  const trim = Number(trimS) > 0 ? ["-t", Number(trimS).toFixed(3)] : [];
  return [
    "-y", "-hide_banner", "-loglevel", "error",
    "-i", input,
    ...trim,
    "-r", String(fps),
    ...codec, "-an", output,
  ];
}

export function buildAudioMuxArgs({ videoInput, audioInput, output, audioOffsetMs = 0 }) {
  if (!videoInput) {
    throw new Error("buildAudioMuxArgs requires videoInput");
  }
  if (!audioInput) {
    throw new Error("buildAudioMuxArgs requires audioInput");
  }
  if (!output) {
    throw new Error("buildAudioMuxArgs requires output");
  }
  const rawOffset = Number(audioOffsetMs);
  const offsetMs = Number.isFinite(rawOffset) ? rawOffset : 0;
  const audioPreArgs = [];
  if (offsetMs > 0) {
    audioPreArgs.push("-itsoffset", (offsetMs / 1000).toFixed(3));
  } else if (offsetMs < 0) {
    audioPreArgs.push("-ss", (Math.abs(offsetMs) / 1000).toFixed(3));
  }
  const extraContainerArgs = String(output).toLowerCase().endsWith(".mp4")
    ? ["-movflags", "+faststart"]
    : [];
  return [
    "-y", "-hide_banner", "-loglevel", "error",
    "-i", videoInput,
    ...audioPreArgs,
    "-i", audioInput,
    "-map", "0:v:0",
    "-map", "1:a:0",
    "-c:v", "copy",
    "-c:a", "aac",
    "-b:a", "128k",
    "-shortest",
    ...extraContainerArgs,
    output,
  ];
}

export function validateRecordLimits({ bytes, maxVideoMb = 1024 }) {
  if (!Number.isFinite(bytes) || bytes <= 0) {
    return { ok: false, reason: "empty recording: 空录 0 字节，判定录制失败" };
  }
  const capMb = Number(maxVideoMb);
  const cap = (Number.isFinite(capMb) && capMb > 0 ? capMb : 1024) * 1024 * 1024;
  if (bytes > cap) {
    return { ok: false, reason: `video exceeds --max-video-mb (${bytes} > ${cap} bytes)，已熔断防磁盘打满` };
  }
  return { ok: true };
}

export function planFrameRepeats(arrivalsMs, fps) {
  if (!Array.isArray(arrivalsMs) || arrivalsMs.length === 0) return [];
  const out = [];
  for (let i = 0; i < arrivalsMs.length - 1; i += 1) {
    const dt = Math.max(0, Number(arrivalsMs[i + 1]) - Number(arrivalsMs[i]));
    out.push(Math.max(1, Math.round((dt * fps) / 1000)));
  }
  out.push(1);
  return out;
}

export function createCleanup(fn) {
  let running = null;
  return function cleanup() {
    if (!running) running = Promise.resolve().then(fn);
    return running;
  };
}

export async function killTree(proc) {
  if (!proc || proc.exitCode !== null || proc.signalCode !== null) return;
  const exited = new Promise((resolve) => proc.once("exit", resolve));
  if (process.platform === "win32") {
    await new Promise((resolve) => {
      const killer = spawn("taskkill", ["/PID", String(proc.pid), "/T", "/F"], { stdio: "ignore" });
      killer.on("exit", resolve);
      killer.on("error", resolve);
    });
  } else {
    try {
      process.kill(-proc.pid, "SIGKILL");
    } catch {
      try {
        proc.kill("SIGKILL");
      } catch {
        // already gone
      }
    }
  }
  await Promise.race([exited, new Promise((resolve) => setTimeout(resolve, 3000))]);
}

export function watchFileSize({ paths, dir, maxVideoMb = 1024, intervalMs = 250, onTrip }) {
  const capMb = Number(maxVideoMb);
  const cap = (Number.isFinite(capMb) && capMb > 0 ? capMb : 1024) * 1024 * 1024;
  let stopped = false;
  const check = async () => {
    if (stopped) return;
    const targets = [...(paths || [])];
    if (dir) {
      try {
        for (const name of await readdir(dir)) targets.push(path.join(dir, name));
      } catch {
        // dir not created yet
      }
    }
    for (const p of targets) {
      if (stopped) return;
      try {
        const st = await stat(p);
        if (st.isFile() && st.size > cap) {
          stopped = true;
          clearInterval(timer);
          onTrip({ path: p, bytes: st.size, capBytes: cap });
          return;
        }
      } catch {
        // file vanished between listing and stat
      }
    }
  };
  const timer = setInterval(() => {
    void check();
  }, Math.max(5, Number(intervalMs) || 250));
  if (typeof timer.unref === "function") timer.unref();
  return {
    stop() {
      stopped = true;
      clearInterval(timer);
    },
  };
}

export function fuseError(message) {
  const err = new Error(message);
  err.isVideoFuse = true;
  return err;
}

export function exitCodeForError(err) {
  return err && err.isVideoFuse ? 2 : 1;
}

export function createFrameSink(child) {
  let aborted = false;
  if (child && child.stdin) {
    child.stdin.on("error", () => {
      aborted = true;
    });
  }
  return {
    write(buf) {
      if (aborted || !child.stdin || !child.stdin.writable) {
        aborted = true;
        return false;
      }
      try {
        child.stdin.write(buf);
        return true;
      } catch {
        aborted = true;
        return false;
      }
    },
    end() {
      try {
        if (child.stdin && child.stdin.writable) child.stdin.end();
      } catch {
        // stdin already closed
      }
    },
    get aborted() {
      return aborted;
    },
  };
}

export async function abortableSleep(page, ms, fuse) {
  if (!fuse) {
    await page.waitForTimeout(ms);
    return;
  }
  const end = Date.now() + ms;
  for (;;) {
    if (fuse.tripped) throw fuseError(fuse.tripped.reason);
    const left = end - Date.now();
    if (left <= 0) return;
    await page.waitForTimeout(Math.min(50, Math.max(1, left)));
  }
}

async function rmWithRetry(target, { retries = 6, delayMs = 200 } = {}) {
  for (let i = 0; i < retries; i += 1) {
    try {
      await rm(target, { recursive: true, force: true });
      return;
    } catch {
      await new Promise((r) => setTimeout(r, delayMs));
    }
  }
  await rm(target, { recursive: true, force: true }).catch(() => {});
}

export async function cleanupFuseArtifacts({ targets = [], dirs = [] } = {}) {
  for (const d of dirs) await rmWithRetry(d);
  for (const f of targets) await rmWithRetry(f);
}

/** Remove the Playwright recordVideo staging dir (files and the dir itself) after a successful transcode. */
export async function cleanupCaptureDir(captureDir) {
  await rmWithRetry(captureDir);
}

function parsePositiveInt(raw, flag) {
  const value = Number(raw);
  if (!Number.isInteger(value) || value <= 0) {
    throw new Error(`invalid ${flag} value: ${raw}`);
  }
  return value;
}

export function parseArgs(argv) {
  const out = {
    actionsFile: "",
    outDir: "output/playtest",
    url: "",
    headless: true,
    mobile: false,
    viewport: { width: 1280, height: 720 },
    masks: [],
    recordCmd: "",
    iterations: 0,
    clickSelector: "",
    recordVideo: "",
    recordAudio: "auto",
    recordFormat: "h264",
    recordFps: 30,
    recordMode: "playwright",
    maxVideoMb: 1024,
    ffmpegPath: "",
  };
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    const next = argv[i + 1];
    if (arg === "--actions-file") {
      out.actionsFile = next;
      i += 1;
    } else if (arg === "--out-dir") {
      out.outDir = next;
      i += 1;
    } else if (arg === "--url") {
      out.url = next;
      i += 1;
    } else if (arg === "--viewport") {
      const [w, h] = String(next).split("x").map((n) => Number(n));
      if (w > 0 && h > 0) out.viewport = { width: w, height: h };
      i += 1;
    } else if (arg === "--mask") {
      out.masks.push(next);
      i += 1;
    } else if (arg === "--record-cmd") {
      out.recordCmd = next;
      i += 1;
    } else if (arg === "--record-video") {
      out.recordVideo = next;
      i += 1;
    } else if (arg === "--record-audio") {
      if (!RECORD_AUDIO_MODES.has(next)) {
        throw new Error(`invalid --record-audio value: ${next} (expect auto|off)`);
      }
      out.recordAudio = next;
      i += 1;
    } else if (arg === "--record-format") {
      try {
        out.recordFormat = normalizeFormat(next);
      } catch {
        throw new Error(`invalid --record-format value: ${next} (expect mp4|h264|mpeg4|mpeg2)`);
      }
      i += 1;
    } else if (arg === "--record-fps") {
      out.recordFps = parsePositiveInt(next, "--record-fps");
      i += 1;
    } else if (arg === "--record-mode") {
      if (!RECORD_MODES.has(next)) {
        throw new Error(`invalid --record-mode value: ${next} (expect playwright|cdp)`);
      }
      out.recordMode = next;
      i += 1;
    } else if (arg === "--max-video-mb") {
      const mb = Number(next);
      if (!Number.isFinite(mb) || mb <= 0) {
        throw new Error(`invalid --max-video-mb value: ${next}`);
      }
      out.maxVideoMb = mb;
      i += 1;
    } else if (arg === "--ffmpeg") {
      out.ffmpegPath = next;
      i += 1;
    } else if (arg === "--iterations") {
      out.iterations = Number(next) || 0;
      i += 1;
    } else if (arg === "--click-selector") {
      out.clickSelector = next;
      i += 1;
    } else if (arg === "--mobile") {
      out.mobile = true;
    } else if (arg === "--headed") {
      out.headless = false;
    }
  }
  return out;
}

async function isFile(p) {
  try {
    return (await stat(p)).isFile();
  } catch {
    return false;
  }
}

function defaultCacheDirs(env, platform, home) {
  if (platform === "win32") {
    const local = env.LOCALAPPDATA || path.join(home, "AppData", "Local");
    return [path.join(local, "ms-playwright")];
  }
  if (platform === "darwin") {
    return [path.join(home, "Library", "Caches", "ms-playwright")];
  }
  return [path.join(home, ".cache", "ms-playwright")];
}

function cacheExeNames(platform) {
  if (platform === "win32") return ["ffmpeg-win64.exe", "ffmpeg.exe"];
  if (platform === "darwin") return ["ffmpeg-mac", "ffmpeg-mac-arm64", "ffmpeg"];
  return ["ffmpeg-linux", "ffmpeg"];
}

async function probePythonImageio(env) {
  const candidates = ["python", "python3", "py"];
  for (const exe of candidates) {
    try {
      const out = await new Promise((resolve) => {
        const child = spawn(exe, ["-B", "-c", "import imageio_ffmpeg;print(imageio_ffmpeg.get_ffmpeg_exe())"], {
          stdio: ["ignore", "pipe", "ignore"],
          env,
        });
        let buf = "";
        child.stdout.on("data", (d) => { buf += d; });
        child.on("error", () => resolve(""));
        child.on("exit", (code) => resolve(code === 0 ? buf.trim() : ""));
      });
      if (out && (await isFile(out))) return out;
    } catch {
      // try next candidate
    }
  }
  return null;
}

export async function findFfmpeg(options = {}) {
  const env = options.env || process.env;
  const platform = options.platform || process.platform;
  const home = options.home || os.homedir();
  const exeName = platform === "win32" ? "ffmpeg.exe" : "ffmpeg";

  for (const key of ["PLAYTEST_FFMPEG", "FFMPEG_BIN"]) {
    const candidate = env[key];
    if (candidate && (await isFile(candidate))) return candidate;
  }

  const pathDirs = options.pathDirs
    || String(env.PATH || "").split(path.delimiter).filter(Boolean);
  for (const dir of pathDirs) {
    const full = path.join(dir, exeName);
    if (await isFile(full)) return full;
  }

  if (options.probePython !== false) {
    const viaPython = await probePythonImageio(env);
    if (viaPython) return viaPython;
  }

  const cacheDirs = options.cacheDirs || defaultCacheDirs(env, platform, home);
  const names = cacheExeNames(platform);
  for (const root of cacheDirs) {
    let entries = [];
    try {
      entries = await readdir(root, { withFileTypes: true });
    } catch {
      continue;
    }
    const versioned = entries
      .filter((e) => e.isDirectory() && e.name.startsWith("ffmpeg-"))
      .map((e) => e.name)
      .sort()
      .reverse();
    for (const dir of versioned) {
      for (const name of names) {
        const full = path.join(root, dir, name);
        if (await isFile(full)) return full;
      }
    }
  }
  return null;
}

export async function stopProcess(proc, { graceMs = 3000 } = {}) {
  if (!proc || proc.exitCode !== null || proc.signalCode !== null) return;
  const exited = new Promise((resolve) => proc.once("exit", resolve));
  try {
    if (proc.stdin && proc.stdin.writable) {
      proc.stdin.write("q\n");
      proc.stdin.end();
    }
  } catch {
    // stdin already closed; fall through to kill
  }
  const graceful = await Promise.race([
    exited.then(() => true),
    new Promise((resolve) => setTimeout(() => resolve(false), graceMs)),
  ]);
  if (!graceful) {
    try {
      proc.kill("SIGKILL");
    } catch {
      // already gone
    }
    await exited;
  }
}

function runFfmpegOnce(ffmpegPath, args, activeChildren) {
  return new Promise((resolve, reject) => {
    const child = spawn(ffmpegPath, args, { stdio: ["ignore", "ignore", "pipe"] });
    activeChildren.add(child);
    let stderr = "";
    child.stderr.on("data", (d) => { stderr += d; });
    child.on("error", (err) => {
      activeChildren.delete(child);
      reject(err);
    });
    child.on("exit", (code) => {
      activeChildren.delete(child);
      if (code === 0) resolve();
      else reject(new Error(`ffmpeg exited ${code}: ${stderr.slice(-400)}`));
    });
  });
}

async function holdKeys(page, buttons, frames, fuse) {
  const keys = [];
  for (const button of buttons) {
    if (KEY[button]) {
      keys.push(KEY[button]);
      await page.keyboard.down(KEY[button]);
    }
  }
  await abortableSleep(page, Math.max(1, Math.round(frames * FRAME_MS)), fuse);
  for (const key of keys.reverse()) await page.keyboard.up(key);
}

async function playStep(page, step, mobile, fuse) {
  const buttons = Array.isArray(step.buttons) ? step.buttons : [];
  const frames = Number(step.frames) > 0 ? Number(step.frames) : 1;
  const x = Number(step.mouse_x ?? step.x ?? 0);
  const y = Number(step.mouse_y ?? step.y ?? 0);
  const wantsPointer = buttons.includes("left_mouse_button") || buttons.includes("right_mouse_button") || buttons.includes("touch");
  if (wantsPointer) {
    if (mobile) {
      await page.touchscreen.tap(x, y);
    } else {
      await page.mouse.move(x, y);
      await page.mouse.down({ button: buttons.includes("right_mouse_button") ? "right" : "left" });
      await abortableSleep(page, Math.max(1, Math.round(frames * FRAME_MS)), fuse);
      await page.mouse.up({ button: buttons.includes("right_mouse_button") ? "right" : "left" });
    }
  }
  const keys = buttons.filter((button) => KEY[button]);
  if (keys.length) await holdKeys(page, keys, frames, fuse);
  else if (!wantsPointer) await abortableSleep(page, Math.max(1, Math.round(frames * FRAME_MS)), fuse);
}

async function readObservations(page) {
  return page.evaluate(() => {
    const render = typeof globalThis.render_game_to_text === "function"
      ? globalThis.render_game_to_text()
      : null;
    return {
      render_game_to_text: render,
      telemetry: globalThis.__PLAYTEST_TELEMETRY__ ?? null,
    };
  });
}

async function startPageAudioRecorder(page, videoStartEpochMs) {
  return page.evaluate((vStartEpoch) => {
    try {
      const stream = globalThis.__PLAYTEST_AUDIO_STREAM__;
      if (!stream || typeof stream.getAudioTracks !== "function") {
        return { active: false };
      }
      const tracks = stream.getAudioTracks().filter((t) => t && t.readyState !== "ended");
      if (!tracks.length || typeof globalThis.MediaRecorder !== "function") {
        return { active: false };
      }
      const audioStream = new MediaStream(tracks);
      const candidates = ["audio/webm;codecs=opus", "audio/webm", ""];
      let mimeType = "";
      for (const c of candidates) {
        if (!c || (typeof MediaRecorder.isTypeSupported === "function" && MediaRecorder.isTypeSupported(c))) {
          mimeType = c;
          break;
        }
      }
      const recorder = mimeType ? new MediaRecorder(audioStream, { mimeType }) : new MediaRecorder(audioStream);
      const chunks = [];
      recorder.ondataavailable = (ev) => {
        if (ev && ev.data && ev.data.size > 0) chunks.push(ev.data);
      };
      const audioStartPerfMs = performance.now();
      const audioStartEpochMs = Date.now();
      const videoStartPerfMs = audioStartPerfMs - (audioStartEpochMs - vStartEpoch);
      const audioOffsetMs = Math.round(audioStartPerfMs - videoStartPerfMs);
      recorder.start(250);
      globalThis.__PLAYTEST_AUDIO_RECORDER_STATE__ = {
        recorder,
        chunks,
        mimeType: recorder.mimeType || mimeType || "audio/webm",
        audioStartPerfMs,
        videoStartPerfMs,
        audioOffsetMs,
      };
      return { active: true, audioStartPerfMs, videoStartPerfMs, audioOffsetMs };
    } catch {
      return { active: false };
    }
  }, videoStartEpochMs).catch(() => ({ active: false }));
}

async function stopPageAudioRecorder(page) {
  return page.evaluate(async () => {
    const st = globalThis.__PLAYTEST_AUDIO_RECORDER_STATE__;
    globalThis.__PLAYTEST_AUDIO_RECORDER_STATE__ = null;
    if (!st || !st.recorder) return null;
    try {
      const { recorder, chunks, audioOffsetMs, mimeType } = st;
      if (recorder.state !== "inactive") {
        await new Promise((resolve) => {
          const timer = setTimeout(resolve, 1500);
          recorder.onstop = () => {
            clearTimeout(timer);
            resolve();
          };
          try {
            recorder.requestData();
          } catch {
            // ignore
          }
          try {
            recorder.stop();
          } catch {
            clearTimeout(timer);
            resolve();
          }
        });
      }
      if (!chunks.length) return null;
      const blob = new Blob(chunks, { type: mimeType || "audio/webm" });
      if (blob.size <= 0) return null;
      const buf = new Uint8Array(await blob.arrayBuffer());
      let bin = "";
      const step = 0x8000;
      for (let i = 0; i < buf.length; i += step) {
        bin += String.fromCharCode(...buf.subarray(i, i + step));
      }
      return {
        base64: btoa(bin),
        bytes: buf.length,
        audioOffsetMs: Number(audioOffsetMs) || 0,
      };
    } catch {
      return null;
    }
  }).catch(() => null);
}

async function tryMuxAudio(ffmpegPath, target, audioCapture, activeChildren, fuseArtifacts) {
  if (!audioCapture || !audioCapture.base64 || !(audioCapture.bytes > 0)) {
    return { hasAudio: false, audioOffsetMs: null };
  }
  const ext = path.extname(target) || ".mp4";
  const videoTmp = `${target}.video-only${ext}`;
  const audioTmp = `${target}.audio.webm`;
  fuseArtifacts.targets.push(videoTmp, audioTmp);
  try {
    await writeFile(audioTmp, Buffer.from(audioCapture.base64, "base64"));
    await rename(target, videoTmp);
    const muxArgs = buildAudioMuxArgs({
      videoInput: videoTmp,
      audioInput: audioTmp,
      output: target,
      audioOffsetMs: audioCapture.audioOffsetMs,
    });
    await runFfmpegOnce(ffmpegPath, muxArgs, activeChildren);
    await unlink(videoTmp).catch(() => {});
    await unlink(audioTmp).catch(() => {});
    return { hasAudio: true, audioOffsetMs: audioCapture.audioOffsetMs };
  } catch {
    // Quiet fallback to pure video; never fabricate an audio track
    await unlink(audioTmp).catch(() => {});
    if (existsSync(videoTmp)) {
      await unlink(target).catch(() => {});
      await rename(videoTmp, target).catch(() => {});
    }
    return { hasAudio: false, audioOffsetMs: null };
  }
}

function videoTargetFor(options, outDir, runId, totalRuns) {
  const ext = extForFormat(options.recordFormat);
  const spec = String(options.recordVideo || "");
  if (spec === "auto") {
    return path.join(outDir, "videos", `${runId}.${ext}`);
  }
  const resolved = path.resolve(spec);
  if (totalRuns <= 1) return resolved;
  const dir = path.dirname(resolved);
  const base = path.basename(resolved, path.extname(resolved));
  return path.join(dir, `${base}-${runId}.${ext}`);
}

async function transcodeTo(ffmpegPath, webmPath, target, options, activeChildren, fuse, trimS = null) {
  await mkdir(path.dirname(target), { recursive: true });
  const args = buildFfmpegArgs({
    mode: "playwright",
    input: webmPath,
    output: target,
    format: options.recordFormat,
    fps: options.recordFps,
    trimS,
  });
  const watcher = watchFileSize({
    paths: [target],
    maxVideoMb: options.maxVideoMb,
    intervalMs: options.sizePollMs || 250,
    onTrip: (info) => {
      if (fuse) fuse.tripped = { reason: `video fuse tripped during transcode: ${info.bytes} > ${info.capBytes} bytes` };
      for (const child of activeChildren) {
        try {
          child.kill("SIGKILL");
        } catch {
          // already gone
        }
      }
    },
  });
  try {
    await runFfmpegOnce(ffmpegPath, args, activeChildren);
  } catch (err) {
    if (fuse && fuse.tripped) throw fuseError(fuse.tripped.reason);
    throw err;
  } finally {
    watcher.stop();
  }
  if (fuse && fuse.tripped) throw fuseError(fuse.tripped.reason);
}

function startCdpRecorder(ffmpegPath, target, options, activeChildren) {
  const args = buildFfmpegArgs({
    mode: "cdp",
    output: target,
    format: options.recordFormat,
    fps: options.recordFps,
  });
  const child = spawn(ffmpegPath, args, { stdio: ["pipe", "ignore", "pipe"] });
  activeChildren.add(child);
  let stderr = "";
  child.stderr.on("data", (d) => { stderr += d; });
  const done = new Promise((resolve, reject) => {
    child.on("error", reject);
    child.on("exit", (code) => {
      activeChildren.delete(child);
      if (code === 0) resolve();
      else reject(new Error(`ffmpeg (cdp) exited ${code}: ${stderr.slice(-400)}`));
    });
  });
  return { child, done };
}

async function recordRunViaCdp(page, context, steps, mobile, ffmpegPath, target, options, activeChildren, fuse) {
  await mkdir(path.dirname(target), { recursive: true });
  const client = await context.newCDPSession(page);
  const { child, done } = startCdpRecorder(ffmpegPath, target, options, activeChildren);
  // EPIPE/EOF on a dead ffmpeg stdin is absorbed by the sink (never an uncaught write EOF).
  const sink = createFrameSink(child);
  // Wall-clock resampling: duplicate each arrived JPEG for the number of output
  // frame slots that physically elapsed, so the export duration matches reality.
  let pending = null;
  const flushPending = (nowMs) => {
    if (!pending || sink.aborted || (fuse && fuse.tripped)) {
      pending = null;
      return;
    }
    const reps = Math.max(1, Math.round(((nowMs - pending.t) * options.recordFps) / 1000));
    for (let k = 0; k < reps; k += 1) {
      if (!sink.write(pending.buf)) break;
    }
    pending = null;
  };
  const onFrame = (event) => {
    const now = Date.now();
    if (fuse && fuse.tripped) {
      pending = null;
      client.send("Page.screencastFrameAck", { sessionId: event.sessionId }).catch(() => {});
      return;
    }
    flushPending(now);
    pending = { buf: Buffer.from(event.data, "base64"), t: now };
    client.send("Page.screencastFrameAck", { sessionId: event.sessionId }).catch(() => {});
  };
  client.on("Page.screencastFrame", onFrame);
  await client.send("Page.startScreencast", { format: "jpeg", quality: 85, everyNthFrame: 1 });
  let stepErr = null;
  try {
    for (const step of steps) {
      if (fuse && fuse.tripped) throw fuseError(fuse.tripped.reason);
      await playStep(page, step, mobile, fuse);
    }
  } catch (err) {
    stepErr = err;
  } finally {
    await client.send("Page.stopScreencast").catch(() => {});
    client.off("Page.screencastFrame", onFrame);
    flushPending(Date.now());
    sink.end();
  }
  try {
    await done;
  } catch (err) {
    if (!stepErr) stepErr = fuse && fuse.tripped ? fuseError(fuse.tripped.reason) : err;
  }
  if (!stepErr && fuse && fuse.tripped) stepErr = fuseError(fuse.tripped.reason);
  if (stepErr) throw stepErr;
}

export async function runDriver(options) {
  const spec = options.actionsFile
    ? JSON.parse(await readFile(options.actionsFile, "utf8"))
    : { steps: [] };
  const url = options.url || spec.url;
  if (!url) throw new Error("missing url");
  const iterations = options.iterations > 0 ? options.iterations : Number(spec.iterations) || 1;
  const clickSelector = options.clickSelector || spec.click_selector || "";
  const steps = Array.isArray(spec.steps) ? spec.steps : [];
  const outDir = path.resolve(options.outDir || "output/playtest");
  const shotDir = path.join(outDir, "shots");
  await mkdir(shotDir, { recursive: true });

  const recording = Boolean(options.recordVideo);
  let ffmpegPath = "";
  if (recording) {
    ffmpegPath = options.ffmpegPath || await findFfmpeg();
    if (!ffmpegPath) {
      throw new Error(
        "--record-video requires ffmpeg; set PLAYTEST_FFMPEG / FFMPEG_BIN, put ffmpeg on PATH, "
        + "install imageio-ffmpeg, or keep a Playwright ms-playwright/ffmpeg-* cache",
      );
    }
  }

  let browser = null;
  let recordProc = null;
  const activeChildren = new Set();
  const errors = [];
  const fuse = { tripped: null };
  const fuseArtifacts = { targets: [], dirs: [] };
  const makeFuseWatcher = (watchOpts) => watchFileSize({
    maxVideoMb: options.maxVideoMb,
    intervalMs: options.sizePollMs || 250,
    onTrip: (info) => {
      fuse.tripped = {
        reason: `video fuse tripped while recording: ${info.bytes} > ${info.capBytes} bytes (${info.path})`,
      };
      for (const child of watchOpts.killOnTrip ? [...activeChildren] : []) {
        try {
          child.kill("SIGKILL");
        } catch {
          // already gone
        }
      }
    },
    ...watchOpts,
  });
  const cleanup = createCleanup(async () => {
    for (const child of [...activeChildren]) {
      await stopProcess(child).catch(() => {});
    }
    if (recordProc) {
      await killTree(recordProc).catch(() => {});
    }
    if (browser) {
      await browser.close().catch(() => {});
    }
  });
  const onSignal = (signal) => {
    void cleanup().finally(() => {
      process.exitCode = signal === "SIGINT" ? 130 : 143;
      process.exit(process.exitCode);
    });
  };
  process.on("SIGINT", onSignal);
  process.on("SIGTERM", onSignal);
  let result = null;
  let thrown = null;
  try {
    if (options.recordCmd) {
      recordProc = spawn(options.recordCmd, {
        shell: true,
        stdio: "ignore",
        detached: process.platform !== "win32",
      });
    }
    const playwright = await import("playwright");
    const wantsAudio = recording && (options.recordAudio ?? "auto") !== "off";
    const launchOptions = { headless: options.headless !== false };
    if (wantsAudio) {
      launchOptions.args = ["--autoplay-policy=no-user-gesture-required"];
    }
    browser = await playwright.chromium.launch(launchOptions);
    const mobile = Boolean(options.mobile);
    const viewport = mobile ? { width: 390, height: 844 } : options.viewport;
    const contextOptions = { viewport, hasTouch: mobile, isMobile: mobile };
    if (recording && options.recordMode !== "cdp") {
      contextOptions.recordVideo = { dir: path.join(outDir, "videos", ".capture"), size: viewport };
      fuseArtifacts.dirs.push(path.join(outDir, "videos", ".capture"));
    }
    const context = await browser.newContext(contextOptions);

    const lines = [];
    const sharedPage = recording ? null : await context.newPage();
    const attachErrorListeners = (page) => {
      page.on("console", (msg) => {
        if (msg.type() === "error") errors.push(msg.text());
      });
      page.on("pageerror", (err) => {
        errors.push(String(err));
      });
    };
    if (sharedPage) attachErrorListeners(sharedPage);

    for (let i = 1; i <= iterations; i += 1) {
      const runId = `r${i}`;
      const started = Date.now();
      const page = sharedPage || await context.newPage();
      if (recording && !sharedPage) attachErrorListeners(page);
      await page.goto(url);
      if (clickSelector) await page.click(clickSelector);

      const video = {
        video_path: null,
        video_format: null,
        video_fps: null,
        video_bytes: null,
        video_mode: null,
      };
      let cdpTarget = null;
      let runWatcher = null;
      let audioCapture = null;
      let hasAudio = false;
      let audioMuxOffsetMs = null;
      if (recording && options.recordMode === "cdp") {
        cdpTarget = videoTargetFor(options, outDir, runId, iterations);
        fuseArtifacts.targets.push(cdpTarget);
        runWatcher = makeFuseWatcher({ paths: [cdpTarget] });
        const cdpVideoStartEpoch = Date.now();
        if (wantsAudio) {
          await startPageAudioRecorder(page, cdpVideoStartEpoch);
        }
        try {
          await recordRunViaCdp(page, context, steps, mobile, ffmpegPath, cdpTarget, options, activeChildren, fuse);
        } finally {
          if (wantsAudio) {
            audioCapture = await stopPageAudioRecorder(page);
          }
          runWatcher.stop();
        }
        if (fuse.tripped) {
          throw fuseError(`video fuse tripped for ${runId}: ${fuse.tripped.reason}`);
        }
      } else {
        if (recording) {
          runWatcher = makeFuseWatcher({ dir: path.join(outDir, "videos", ".capture") });
          if (wantsAudio) {
            await startPageAudioRecorder(page, started);
          }
        }
        try {
          for (const step of steps) {
            if (fuse.tripped) throw fuseError(fuse.tripped.reason);
            await playStep(page, step, mobile, recording ? fuse : null);
          }
        } finally {
          if (wantsAudio) {
            audioCapture = await stopPageAudioRecorder(page);
          }
          if (runWatcher) runWatcher.stop();
        }
      }
      // Video timeline starts with the page (just after `started`); the actions end here.
      const activeS = (Date.now() - started) / 1000;
      const observed = await readObservations(page);
      const elapsedS = Math.max(0, Math.round((Date.now() - started) / 1000));
      const shotName = `${runId}_t${elapsedS}.png`;
      const masks = (options.masks || []).map((sel) => page.locator(sel));
      await page.screenshot({
        path: path.join(shotDir, shotName),
        mask: masks,
      });

      if (recording && options.recordMode !== "cdp") {
        const target = videoTargetFor(options, outDir, runId, iterations);
        fuseArtifacts.targets.push(target);
        const captureDir = path.join(outDir, "videos", ".capture");
        await page.close();
        const webmPath = await page.video().path();
        try {
          await transcodeTo(ffmpegPath, webmPath, target, options, activeChildren, fuse, activeS);
        } catch (err) {
          await unlink(target).catch(() => {});
          await unlink(webmPath).catch(() => {});
          throw err;
        }
        await unlink(webmPath).catch(() => {});
        try {
          const leftover = await readdir(captureDir);
          for (const name of leftover) await unlink(path.join(captureDir, name)).catch(() => {});
        } catch {
          // capture dir already clean
        }
      }

      if (recording) {
        const target = options.recordMode === "cdp" ? cdpTarget : videoTargetFor(options, outDir, runId, iterations);
        if (wantsAudio && audioCapture && audioCapture.bytes > 0) {
          const muxRes = await tryMuxAudio(ffmpegPath, target, audioCapture, activeChildren, fuseArtifacts);
          hasAudio = muxRes.hasAudio;
          audioMuxOffsetMs = muxRes.audioOffsetMs;
        }
        const info = await stat(target).catch(() => ({ size: 0 }));
        const verdict = validateRecordLimits({ bytes: info.size, maxVideoMb: options.maxVideoMb });
        if (!verdict.ok) {
          throw fuseError(`video fuse tripped for ${runId}: ${verdict.reason}`);
        }
        video.video_path = path.relative(outDir, target).split(path.sep).join("/");
        video.video_format = options.recordFormat;
        video.video_fps = options.recordFps;
        video.video_bytes = info.size;
        video.video_mode = options.recordMode;
        if (!sharedPage) await page.close().catch(() => {});
      }

      const row = {
        run_id: runId,
        persona: spec.persona || "mid",
        outcome: "observed",
        won: null,
        duration_s: (Date.now() - started) / 1000,
        error_count: errors.length,
        errors: errors.slice(),
        has_audio: hasAudio,
        render_game_to_text: observed.render_game_to_text,
        telemetry: observed.telemetry,
        shot: `shots/${shotName}`,
        invariants: { readonly_input: true },
      };
      if (hasAudio && audioMuxOffsetMs !== null) {
        row.audio_mux_offset_ms = audioMuxOffsetMs;
      }
      if (recording) Object.assign(row, video);
      lines.push(JSON.stringify(row));
    }
    await appendFile(path.join(outDir, "runs.jsonl"), `${lines.join("\n")}\n`, "utf8");
    result = { outDir, runs: lines.length, errors: errors.slice() };
  } catch (err) {
    thrown = err;
  }
  process.removeListener("SIGINT", onSignal);
  process.removeListener("SIGTERM", onSignal);
  await cleanup();
  if (!thrown && recording && options.recordMode !== "cdp") {
    // The browser context (shared by all runs) is closed now, so the staging dir can go.
    await cleanupCaptureDir(path.join(outDir, "videos", ".capture"));
  }
  if (thrown) {
    if (thrown && thrown.isVideoFuse) {
      await cleanupFuseArtifacts(fuseArtifacts);
    }
    throw thrown;
  }
  return result;
}

const invokedDirectly = process.argv[1]
  && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href;

if (invokedDirectly) {
  let cliOptions;
  try {
    cliOptions = parseArgs(process.argv.slice(2));
  } catch (err) {
    console.error(err && err.message ? err.message : String(err));
    process.exit(2);
  }
  runDriver(cliOptions).catch((err) => {
    console.error(err && err.message ? err.message : String(err));
    process.exitCode = exitCodeForError(err);
  });
}
