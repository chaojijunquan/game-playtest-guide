/**
 * TDD suite for the v1.1 web runner video recording upgrade.
 * Zero third-party test dependencies: node:test + node:assert only.
 * Run from repo root: node tests/test_web_runner_video.mjs
 */
import test from "node:test";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { once } from "node:events";
import { mkdtemp, rm, stat, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

import {
  buildFfmpegArgs,
  extForFormat,
  findFfmpeg,
  parseArgs,
  runDriver,
  stopProcess,
  validateRecordLimits,
} from "../tools/web_runner/playtest_driver.mjs";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(HERE, "..");

// ---------- parseArgs: defaults & backward compatibility ----------

test("parseArgs keeps legacy flags and defaults recording off", () => {
  const opts = parseArgs([
    "--actions-file", "a.json",
    "--out-dir", "out",
    "--mobile",
    "--mask", "#hud",
    "--record-cmd", "obs-cmd",
  ]);
  assert.equal(opts.actionsFile, "a.json");
  assert.equal(opts.outDir, "out");
  assert.equal(opts.mobile, true);
  assert.deepEqual(opts.masks, ["#hud"]);
  assert.equal(opts.recordCmd, "obs-cmd");
  assert.equal(opts.recordVideo, "");
  assert.equal(opts.recordFormat, "h264");
  assert.equal(opts.recordFps, 30);
  assert.equal(opts.recordMode, "playwright");
  assert.equal(opts.maxVideoMb, 1024);
});

test("parseArgs reads every new recording flag", () => {
  const opts = parseArgs([
    "--record-video", "auto",
    "--record-format", "mpeg2",
    "--record-fps", "60",
    "--record-mode", "cdp",
    "--max-video-mb", "64",
  ]);
  assert.equal(opts.recordVideo, "auto");
  assert.equal(opts.recordFormat, "mpeg2");
  assert.equal(opts.recordFps, 60);
  assert.equal(opts.recordMode, "cdp");
  assert.equal(opts.maxVideoMb, 64);
});

test("parseArgs accepts an explicit --record-video path", () => {
  const opts = parseArgs(["--record-video", "clips/demo.mp4"]);
  assert.equal(opts.recordVideo, "clips/demo.mp4");
});

test("parseArgs rejects invalid format, mode, fps and size cap", () => {
  assert.throws(() => parseArgs(["--record-format", "av1"]), /--record-format/);
  assert.throws(() => parseArgs(["--record-mode", "obs"]), /--record-mode/);
  assert.throws(() => parseArgs(["--record-fps", "abc"]), /--record-fps/);
  assert.throws(() => parseArgs(["--record-fps", "0"]), /--record-fps/);
  assert.throws(() => parseArgs(["--max-video-mb", "-5"]), /--max-video-mb/);
});

// ---------- extForFormat / buildFfmpegArgs ----------

test("extForFormat maps h264 to mp4 and mpeg variants to mpg", () => {
  assert.equal(extForFormat("h264"), "mp4");
  assert.equal(extForFormat("mpeg4"), "mpg");
  assert.equal(extForFormat("mpeg2"), "mpg");
  assert.throws(() => extForFormat("av1"), /format/i);
});

test("buildFfmpegArgs h264 transcode uses libx264 yuv420p faststart", () => {
  const args = buildFfmpegArgs({
    mode: "playwright",
    input: "in.webm",
    output: "out.mp4",
    format: "h264",
    fps: 30,
  });
  const joined = args.join(" ");
  assert.ok(joined.includes("libx264"), "libx264 missing");
  assert.ok(joined.includes("yuv420p"), "yuv420p missing");
  assert.ok(joined.includes("+faststart"), "faststart missing");
  assert.ok(args.includes("in.webm"));
  assert.equal(args[args.length - 1], "out.mp4");
  const rIdx = args.indexOf("-r");
  assert.ok(rIdx > 0 && args[rIdx + 1] === "30", "fps -r 30 missing");
});

test("buildFfmpegArgs mpeg4 and mpeg2 produce mpg encoders", () => {
  const m4 = buildFfmpegArgs({ mode: "playwright", input: "a.webm", output: "a.mpg", format: "mpeg4", fps: 30 });
  assert.ok(m4.join(" ").includes("mpeg4"));
  assert.ok(m4.includes("-qscale:v"));
  const m2 = buildFfmpegArgs({ mode: "playwright", input: "a.webm", output: "a.mpg", format: "mpeg2", fps: 60 });
  assert.ok(m2.join(" ").includes("mpeg2video"));
  assert.ok(m2.join(" ").includes("6000k"));
});

test("buildFfmpegArgs cdp mode reads jpeg frames from image2pipe stdin", () => {
  const args = buildFfmpegArgs({ mode: "cdp", output: "out.mp4", format: "h264", fps: 60 });
  const joined = args.join(" ");
  assert.ok(joined.includes("image2pipe"), "image2pipe missing");
  assert.ok(joined.includes("pipe:0"), "pipe:0 missing");
  assert.ok(joined.includes("libx264"));
  const fr = args.indexOf("-framerate");
  assert.ok(fr > 0 && args[fr + 1] === "60", "framerate 60 missing");
});

test("buildFfmpegArgs rejects unknown format", () => {
  assert.throws(
    () => buildFfmpegArgs({ mode: "playwright", input: "x", output: "y", format: "vp9", fps: 30 }),
    /format/i,
  );
});

// ---------- findFfmpeg multi-level discovery ----------

test("findFfmpeg prefers PLAYTEST_FFMPEG then FFMPEG_BIN", async (t) => {
  const dir = await mkdtemp(path.join(tmpdir(), "ffbin-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const a = path.join(dir, "ffmpeg-a.exe");
  const b = path.join(dir, "ffmpeg-b.exe");
  await writeFile(a, "x");
  await writeFile(b, "x");
  const both = await findFfmpeg({
    env: { PLAYTEST_FFMPEG: a, FFMPEG_BIN: b, PATH: "" },
    pathDirs: [],
    cacheDirs: [],
    probePython: false,
  });
  assert.equal(both, a);
  const onlyBin = await findFfmpeg({
    env: { FFMPEG_BIN: b, PATH: "" },
    pathDirs: [],
    cacheDirs: [],
    probePython: false,
  });
  assert.equal(onlyBin, b);
});

test("findFfmpeg scans PATH directories", async (t) => {
  const dir = await mkdtemp(path.join(tmpdir(), "ffpath-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const exe = process.platform === "win32" ? "ffmpeg.exe" : "ffmpeg";
  const full = path.join(dir, exe);
  await writeFile(full, "x");
  const found = await findFfmpeg({
    env: { PATH: dir },
    cacheDirs: [],
    probePython: false,
  });
  assert.equal(found, full);
});

test("findFfmpeg scans playwright cache directories", async (t) => {
  const dir = await mkdtemp(path.join(tmpdir(), "ffcache-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const nested = path.join(dir, "ffmpeg-1013");
  await mkdirp(nested);
  const exeName = process.platform === "win32" ? "ffmpeg-win64.exe" : "ffmpeg-linux";
  const full = path.join(nested, exeName);
  await writeFile(full, "x");
  const found = await findFfmpeg({
    env: { PATH: "" },
    pathDirs: [],
    cacheDirs: [dir],
    probePython: false,
  });
  assert.equal(found, full);
});

test("findFfmpeg returns null when nothing is discoverable", async () => {
  const found = await findFfmpeg({
    env: { PATH: "" },
    pathDirs: [],
    cacheDirs: [],
    probePython: false,
  });
  assert.equal(found, null);
});

async function mkdirp(dir) {
  const { mkdir } = await import("node:fs/promises");
  await mkdir(dir, { recursive: true });
}

// ---------- validateRecordLimits fuse ----------

test("validateRecordLimits passes a normal file and fuses empty or oversized output", () => {
  assert.equal(validateRecordLimits({ bytes: 500_000, maxVideoMb: 1 }).ok, true);
  const empty = validateRecordLimits({ bytes: 0, maxVideoMb: 1 });
  assert.equal(empty.ok, false);
  assert.match(empty.reason, /empty|空/i);
  const huge = validateRecordLimits({ bytes: 2 * 1024 * 1024, maxVideoMb: 1 });
  assert.equal(huge.ok, false);
  assert.match(huge.reason, /exceed|超/i);
});

// ---------- stopProcess orphan guard ----------

test("stopProcess terminates a stubborn child process", async () => {
  const child = spawn(process.execPath, ["-e", "setInterval(() => {}, 1000)"], {
    stdio: ["pipe", "ignore", "ignore"],
  });
  const exited = once(child, "exit");
  await stopProcess(child, { graceMs: 250 });
  const [code, signal] = await exited;
  assert.ok(code !== null || signal !== null, "child still running after stopProcess");
});

// ---------- optional end-to-end: real playwright + ffmpeg ----------

test("e2e records a non-empty mp4 from a local canvas page", async (t) => {
  let playwright = null;
  try {
    playwright = await import("playwright");
  } catch {
    console.log("[skip] playwright package not resolvable here; unit core already covers the pipeline");
    t.skip("playwright not installed");
    return;
  }
  const ffmpeg = await findFfmpeg();
  if (!ffmpeg) {
    console.log("[skip] no ffmpeg discoverable");
    t.skip("ffmpeg not found");
    return;
  }
  const dir = await mkdtemp(path.join(tmpdir(), "ptrun-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const page = path.join(dir, "page.html");
  await writeFile(page, `<!DOCTYPE html><html><body><canvas id="c" width="320" height="180"></canvas>
<script>
globalThis.render_game_to_text = () => JSON.stringify({ coords: "canvas", mode: "test", scene: "s", score: 0, player: {}, entities: [], warnings: [] });
const ctx = document.getElementById("c").getContext("2d");
let x = 0;
setInterval(() => { ctx.fillStyle = "#123"; ctx.fillRect(0, 0, 320, 180); ctx.fillStyle = "#fd0"; ctx.fillRect(x = (x + 2) % 320, 80, 12, 12); }, 16);
</script></body></html>`, "utf8");
  const outDir = path.join(dir, "out");
  const result = await runDriver({
    url: "file:///" + page.replace(/\\/g, "/"),
    outDir,
    headless: true,
    recordVideo: "auto",
    recordFormat: "h264",
    recordFps: 30,
    recordMode: "playwright",
    maxVideoMb: 64,
    ffmpegPath: ffmpeg,
  });
  assert.equal(result.runs, 1);
  const videoFile = path.join(outDir, "videos", "r1.mp4");
  const info = await stat(videoFile);
  assert.ok(info.size > 0, "recorded mp4 is empty");
  const { readFile } = await import("node:fs/promises");
  const row = JSON.parse((await readFile(path.join(outDir, "runs.jsonl"), "utf8")).trim().split("\n").pop());
  assert.equal(row.video_format, "h264");
  assert.equal(row.video_fps, 30);
  assert.equal(row.video_mode, "playwright");
  assert.ok(row.video_bytes > 0);
  assert.ok(String(row.video_path).endsWith("r1.mp4"));
  assert.equal(await stat(path.join(outDir, "videos", ".capture")).catch(() => null), null, "empty .capture dir must not be left behind");
});

// ---------- V11-FIX-2 regressions (P2-3 / P1-8 / P1-10 / P1-11) ----------

test("P2-3: --record-format mp4 is a canonical alias of h264", async () => {
  const drv = await import("../tools/web_runner/playtest_driver.mjs");
  assert.equal(drv.parseArgs(["--record-format", "mp4"]).recordFormat, "h264");
  assert.equal(drv.extForFormat("mp4"), "mp4");
  const args = drv.buildFfmpegArgs({ mode: "playwright", input: "a.webm", output: "a.mp4", format: "mp4", fps: 30 });
  assert.ok(args.join(" ").includes("libx264"), "mp4 alias must build the h264 encoder chain");
});

test("P1-8: planFrameRepeats preserves physical elapsed time for CDP capture", async () => {
  const drv = await import("../tools/web_runner/playtest_driver.mjs");
  assert.equal(typeof drv.planFrameRepeats, "function", "planFrameRepeats must be exported");
  assert.deepEqual(drv.planFrameRepeats([0, 200, 400, 600, 800], 30), [6, 6, 6, 6, 1]);
  assert.deepEqual(drv.planFrameRepeats([0, 200, 400, 600, 800], 60), [12, 12, 12, 12, 1]);
  assert.deepEqual(drv.planFrameRepeats([0], 60), [1]);
  const arrivals = [0, 210, 420, 640, 860, 1080, 1300, 1520, 1740, 1950, 2139];
  const total = drv.planFrameRepeats(arrivals, 60).reduce((a, b) => a + b, 0);
  assert.ok(total >= 120, `2.139s of ~5fps arrivals must expand to >=120 frames @60fps, got ${total} (0.17s collapse regression)`);
});

test("P1-10: createCleanup runs the cleanup body exactly once under concurrency", async () => {
  const drv = await import("../tools/web_runner/playtest_driver.mjs");
  assert.equal(typeof drv.createCleanup, "function", "createCleanup must be exported");
  let calls = 0;
  const cleanup = drv.createCleanup(async () => {
    calls += 1;
    await new Promise((r) => setTimeout(r, 40));
  });
  await Promise.all([cleanup(), cleanup(), cleanup()]);
  await cleanup();
  assert.equal(calls, 1, "cleanup body must be idempotent (single run)");
});

test("P1-10: killTree terminates a whole spawned process tree", async (t) => {
  const drv = await import("../tools/web_runner/playtest_driver.mjs");
  assert.equal(typeof drv.killTree, "function", "killTree must be exported");
  const dir = await mkdtemp(path.join(tmpdir(), "ktree-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const beat = path.join(dir, "beat.log");
  const childCode = `const fs=require("fs");setInterval(()=>fs.appendFileSync(${JSON.stringify(beat)},"x"),40)`;
  const parentCode = `require("child_process").spawn(process.execPath,["-e",${JSON.stringify(childCode)}],{stdio:"ignore"});setInterval(()=>{},1000)`;
  const parent = spawn(process.execPath, ["-e", parentCode], {
    stdio: "ignore",
    detached: process.platform !== "win32",
  });
  t.after(() => { try { parent.kill("SIGKILL"); } catch { /* gone */ } });
  await new Promise((r) => setTimeout(r, 500));
  const size1 = (await stat(beat)).size;
  assert.ok(size1 > 0, "grandchild heartbeat never started");
  await drv.killTree(parent);
  await new Promise((r) => setTimeout(r, 300));
  const size2 = (await stat(beat)).size;
  await new Promise((r) => setTimeout(r, 300));
  const size3 = (await stat(beat)).size;
  assert.equal(size3, size2, "grandchild still writing after killTree (process tree leak)");
});

test("P1-11: validateRecordLimits honors fractional MB caps", async () => {
  const drv = await import("../tools/web_runner/playtest_driver.mjs");
  assert.equal(drv.validateRecordLimits({ bytes: 40 * 1024, maxVideoMb: 0.05 }).ok, true);
  assert.equal(drv.validateRecordLimits({ bytes: 60 * 1024, maxVideoMb: 0.05 }).ok, false);
});

test("P1-11: watchFileSize trips mid-run while an artifact keeps growing", async (t) => {
  const drv = await import("../tools/web_runner/playtest_driver.mjs");
  assert.equal(typeof drv.watchFileSize, "function", "watchFileSize must be exported");
  const dir = await mkdtemp(path.join(tmpdir(), "fuse-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const target = path.join(dir, "rec.mp4");
  await writeFile(target, "");
  const writer = spawn(
    process.execPath,
    ["-e", `const fs=require("fs");const f=${JSON.stringify(target)};setInterval(()=>fs.appendFileSync(f,Buffer.alloc(4096)),10)`],
    { stdio: "ignore" },
  );
  t.after(() => { try { writer.kill("SIGKILL"); } catch { /* gone */ } });
  let tripped = null;
  const watcher = drv.watchFileSize({
    paths: [target],
    maxVideoMb: 0.05,
    intervalMs: 15,
    onTrip: (info) => { tripped = info; },
  });
  const deadline = Date.now() + 5000;
  while (!tripped && Date.now() < deadline) {
    await new Promise((r) => setTimeout(r, 25));
  }
  watcher.stop();
  assert.ok(tripped, "size fuse never tripped while file kept growing");
  assert.ok(tripped.bytes > 0.05 * 1024 * 1024, `trip bytes ${tripped.bytes} below cap`);
  await drv.killTree(writer);
  await rm(target, { force: true });
  const gone = await stat(target).catch(() => null);
  assert.equal(gone, null, "oversized artifact must be removable after fuse trip");
});

// ---------- V11-R2-FIX-2 regressions (P1-11 tail) ----------

test("P1-11 tail: createFrameSink absorbs EPIPE after ffmpeg dies mid-write", async (t) => {
  const drv = await import("../tools/web_runner/playtest_driver.mjs");
  assert.equal(typeof drv.createFrameSink, "function", "createFrameSink must be exported");
  const child = spawn(process.execPath, ["-e", "process.stdin.resume();setTimeout(()=>process.exit(3), 80)"], {
    stdio: ["pipe", "ignore", "ignore"],
  });
  t.after(() => { try { child.kill("SIGKILL"); } catch { /* gone */ } });
  const sink = drv.createFrameSink(child);
  const frame = Buffer.alloc(4096, 7);
  let threw = null;
  try {
    const deadline = Date.now() + 600;
    while (Date.now() < deadline) {
      sink.write(frame);
      await new Promise((r) => setTimeout(r, 10));
    }
  } catch (err) {
    threw = err;
  }
  await new Promise((r) => { if (child.exitCode !== null) r(); else child.once("exit", r); });
  assert.equal(threw, null, "writing after ffmpeg death must be absorbed, never an uncaught write EOF");
  assert.equal(sink.aborted, true, "sink must flag aborted once the ffmpeg stdin is gone");
  sink.end();
});

test("P1-11 tail: abortableSleep interrupts long action waits immediately on fuse trip", async () => {
  const drv = await import("../tools/web_runner/playtest_driver.mjs");
  assert.equal(typeof drv.abortableSleep, "function", "abortableSleep must be exported");
  assert.equal(typeof drv.exitCodeForError, "function", "exitCodeForError must be exported");
  const fuse = { tripped: null };
  const fakePage = { waitForTimeout: (ms) => new Promise((r) => setTimeout(r, ms)) };
  setTimeout(() => { fuse.tripped = { reason: "video fuse tripped while recording: unit" }; }, 120);
  const t0 = Date.now();
  let err = null;
  try {
    await drv.abortableSleep(fakePage, 8000, fuse);
  } catch (e) {
    err = e;
  }
  const elapsed = Date.now() - t0;
  assert.ok(err, "abortableSleep must reject once the fuse trips");
  assert.equal(drv.exitCodeForError(err), 2, "video fuse errors must map to exit code 2");
  assert.ok(elapsed < 2000, `abort took ${elapsed}ms; must not wait out the remaining 8s`);
  assert.equal(drv.exitCodeForError(new Error("boom")), 1, "non-fuse errors keep exit code 1");
});

test("P1-11 tail: cleanupFuseArtifacts removes oversized mp4 and capture webm with zero residue", async (t) => {
  const drv = await import("../tools/web_runner/playtest_driver.mjs");
  assert.equal(typeof drv.cleanupFuseArtifacts, "function", "cleanupFuseArtifacts must be exported");
  const dir = await mkdtemp(path.join(tmpdir(), "fuseclean-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const target = path.join(dir, "videos", "r1.mp4");
  const capDir = path.join(dir, "videos", ".capture");
  await mkdirp(capDir);
  await writeFile(target, "x".repeat(2048));
  await writeFile(path.join(capDir, "abc.webm"), "y".repeat(4096));
  await drv.cleanupFuseArtifacts({ targets: [target], dirs: [capDir] });
  assert.equal(await stat(target).catch(() => null), null, "oversized mp4 must be deleted");
  assert.equal(await stat(path.join(capDir, "abc.webm")).catch(() => null), null, "capture webm must be deleted");
});

// ---------- V11-FIX-3: successful playwright-mode runs leave no empty videos/.capture ----------

test("V11-FIX-3: cleanupCaptureDir removes leftover files and the .capture directory itself", async (t) => {
  const drv = await import("../tools/web_runner/playtest_driver.mjs");
  assert.equal(typeof drv.cleanupCaptureDir, "function", "cleanupCaptureDir must be exported");
  const dir = await mkdtemp(path.join(tmpdir(), "capclean-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const capDir = path.join(dir, "videos", ".capture");
  await mkdirp(capDir);
  await writeFile(path.join(capDir, "page@1.webm"), "z".repeat(1024));
  await writeFile(path.join(dir, "videos", "r1.mp4"), "keep");
  await drv.cleanupCaptureDir(capDir);
  assert.equal(await stat(capDir).catch(() => null), null, ".capture directory must be removed");
  assert.ok(await stat(path.join(dir, "videos", "r1.mp4")), "final video must be kept");
  await drv.cleanupCaptureDir(capDir); // idempotent on a missing dir
});

// ---------- V11-FIX-3: trim Playwright's ~1s padded tail so it is not scored as a freeze ----------

test("V11-FIX-3: buildFfmpegArgs playwright mode trims to the active window when trimS is given", () => {
  const args = buildFfmpegArgs({ mode: "playwright", input: "a.webm", output: "a.mp4", format: "h264", fps: 60, trimS: 2.0456 });
  const i = args.indexOf("-t");
  assert.ok(i > args.indexOf("-i"), "-t must be an output option placed after -i");
  assert.equal(args[i + 1], "2.046");
  assert.equal(args[args.length - 1], "a.mp4");
  const untrimmed = buildFfmpegArgs({ mode: "playwright", input: "a.webm", output: "a.mp4", format: "h264", fps: 60 });
  assert.equal(untrimmed.indexOf("-t"), -1, "no trim unless requested");
  const bad = buildFfmpegArgs({ mode: "playwright", input: "a.webm", output: "a.mp4", format: "h264", fps: 60, trimS: 0 });
  assert.equal(bad.indexOf("-t"), -1, "non-positive trim is ignored");
});

// ---------- v1.4: expanded KEY map, --record-audio, and buildAudioMuxArgs ----------

test("v1.4: KEY map covers shift, digits 1-9, action letters, tab and backspace", async () => {
  const drv = await import("../tools/web_runner/playtest_driver.mjs");
  assert.equal(typeof drv.KEY, "object", "KEY map must be exported");
  assert.equal(drv.KEY.shift, "ShiftLeft");
  for (let d = 1; d <= 9; d += 1) {
    assert.equal(drv.KEY[String(d)], `Digit${d}`, `missing digit ${d}`);
  }
  const letters = {
    p: "KeyP",
    v: "KeyV",
    l: "KeyL",
    c: "KeyC",
    r: "KeyR",
    i: "KeyI",
    j: "KeyJ",
    k: "KeyK",
    tab: "Tab",
    backspace: "Backspace",
  };
  for (const [k, code] of Object.entries(letters)) {
    assert.equal(drv.KEY[k], code, `KEY.${k} must map to ${code}`);
  }
});

test("v1.4: parseArgs supports --record-audio <auto|off> with default auto", () => {
  assert.equal(parseArgs([]).recordAudio, "auto");
  assert.equal(parseArgs(["--record-audio", "off"]).recordAudio, "off");
  assert.equal(parseArgs(["--record-audio", "auto"]).recordAudio, "auto");
  assert.throws(() => parseArgs(["--record-audio", "always"]), /--record-audio/);
});

test("v1.4: buildAudioMuxArgs aligns positive/negative/zero offsets and uses AAC 128k + copy video", async () => {
  const drv = await import("../tools/web_runner/playtest_driver.mjs");
  assert.equal(typeof drv.buildAudioMuxArgs, "function", "buildAudioMuxArgs must be exported");

  const pos = drv.buildAudioMuxArgs({
    videoInput: "v.mp4",
    audioInput: "a.webm",
    output: "mux.mp4",
    audioOffsetMs: 250,
  });
  const posItIdx = pos.indexOf("-itsoffset");
  const posAudioIdx = pos.indexOf("a.webm");
  assert.ok(posItIdx > 0 && posItIdx < posAudioIdx, "-itsoffset must precede audio input");
  assert.equal(pos[posItIdx + 1], "0.250");
  assert.ok(pos.join(" ").includes("-c:v copy"));
  assert.ok(pos.join(" ").includes("-c:a aac"));
  assert.ok(pos.join(" ").includes("-b:a 128k"));
  assert.ok(pos.includes("-shortest"));
  assert.equal(pos[pos.length - 1], "mux.mp4");

  const neg = drv.buildAudioMuxArgs({
    videoInput: "v.mp4",
    audioInput: "a.webm",
    output: "mux.mp4",
    audioOffsetMs: -125,
  });
  const negSsIdx = neg.indexOf("-ss");
  const negAudioIdx = neg.indexOf("a.webm");
  assert.ok(negSsIdx > 0 && negSsIdx < negAudioIdx, "-ss must precede audio input for negative offset");
  assert.equal(neg[negSsIdx + 1], "0.125");

  const zero = drv.buildAudioMuxArgs({
    videoInput: "v.mp4",
    audioInput: "a.webm",
    output: "mux.mp4",
    audioOffsetMs: 0,
  });
  assert.equal(zero.indexOf("-itsoffset"), -1);
  assert.equal(zero.indexOf("-ss"), -1);

  assert.throws(
    () => drv.buildAudioMuxArgs({ videoInput: "", audioInput: "a.webm", output: "out.mp4", audioOffsetMs: 0 }),
    /videoInput|input/i,
  );
});
