/**
 * Optional real-input browser driver.
 * Sends keyboard, mouse, or touch only. Reads render_game_to_text() and
 * window.__PLAYTEST_TELEMETRY__. Always closes the browser and any recording
 * process in finally. Python playtest_eval does not need this file.
 */
import { spawn } from "node:child_process";
import { mkdir, readFile, appendFile } from "node:fs/promises";
import path from "node:path";
import { pathToFileURL } from "node:url";

const FRAME_MS = 1000 / 60;

const KEY = {
  up: "ArrowUp",
  down: "ArrowDown",
  left: "ArrowLeft",
  right: "ArrowRight",
  space: "Space",
  enter: "Enter",
  escape: "Escape",
  w: "KeyW",
  a: "KeyA",
  s: "KeyS",
  d: "KeyD",
  f: "KeyF",
  m: "KeyM",
};

function parseArgs(argv) {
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

async function holdKeys(page, buttons, frames) {
  const keys = [];
  for (const button of buttons) {
    if (KEY[button]) {
      keys.push(KEY[button]);
      await page.keyboard.down(KEY[button]);
    }
  }
  await page.waitForTimeout(Math.max(1, Math.round(frames * FRAME_MS)));
  for (const key of keys.reverse()) await page.keyboard.up(key);
}

async function playStep(page, step, mobile) {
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
      await page.waitForTimeout(Math.max(1, Math.round(frames * FRAME_MS)));
      await page.mouse.up({ button: buttons.includes("right_mouse_button") ? "right" : "left" });
    }
  }
  const keys = buttons.filter((button) => KEY[button]);
  if (keys.length) await holdKeys(page, keys, frames);
  else if (!wantsPointer) await page.waitForTimeout(Math.max(1, Math.round(frames * FRAME_MS)));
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

  let browser = null;
  let recordProc = null;
  const errors = [];
  try {
    if (options.recordCmd) {
      recordProc = spawn(options.recordCmd, { shell: true, stdio: "ignore" });
    }
    const playwright = await import("playwright");
    browser = await playwright.chromium.launch({ headless: options.headless !== false });
    const mobile = Boolean(options.mobile);
    const context = await browser.newContext({
      viewport: mobile ? { width: 390, height: 844 } : options.viewport,
      hasTouch: mobile,
      isMobile: mobile,
    });
    const page = await context.newPage();
    page.on("console", (msg) => {
      if (msg.type() === "error") errors.push(msg.text());
    });
    page.on("pageerror", (err) => {
      errors.push(String(err));
    });

    const lines = [];
    for (let i = 1; i <= iterations; i += 1) {
      const runId = `r${i}`;
      const started = Date.now();
      await page.goto(url);
      if (clickSelector) await page.click(clickSelector);
      for (const step of steps) await playStep(page, step, mobile);
      const observed = await readObservations(page);
      const elapsedS = Math.max(0, Math.round((Date.now() - started) / 1000));
      const shotName = `${runId}_t${elapsedS}.png`;
      const masks = (options.masks || []).map((sel) => page.locator(sel));
      await page.screenshot({
        path: path.join(shotDir, shotName),
        mask: masks,
      });
      const row = {
        run_id: runId,
        persona: spec.persona || "mid",
        outcome: "observed",
        won: null,
        duration_s: (Date.now() - started) / 1000,
        error_count: errors.length,
        errors: errors.slice(),
        has_audio: false,
        render_game_to_text: observed.render_game_to_text,
        telemetry: observed.telemetry,
        shot: `shots/${shotName}`,
        invariants: { readonly_input: true },
      };
      lines.push(JSON.stringify(row));
    }
    await appendFile(path.join(outDir, "runs.jsonl"), `${lines.join("\n")}\n`, "utf8");
    return { outDir, runs: lines.length, errors: errors.slice() };
  } finally {
    if (recordProc && !recordProc.killed) {
      recordProc.kill();
    }
    if (browser) {
      await browser.close();
    }
  }
}

const invokedDirectly = process.argv[1]
  && import.meta.url === pathToFileURL(path.resolve(process.argv[1])).href;

if (invokedDirectly) {
  runDriver(parseArgs(process.argv.slice(2))).catch((err) => {
    console.error(err && err.stack ? err.stack : String(err));
    process.exitCode = 1;
  });
}
