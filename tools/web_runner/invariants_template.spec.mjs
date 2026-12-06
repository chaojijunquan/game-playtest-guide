/**
 * Seven gameplay invariant templates.
 * page.clock is allowed only for Layer 1 deterministic regression tests.
 * Never use page.clock for L1 or L2 real performance or feel sampling.
 */
import { test, expect } from "@playwright/test";

const GAME_URL = process.env.PLAYTEST_URL || "http://127.0.0.1:4173/";

async function readState(page) {
  const raw = await page.evaluate(() => {
    if (typeof globalThis.render_game_to_text !== "function") return null;
    return globalThis.render_game_to_text();
  });
  expect(raw, "render_game_to_text() must return a JSON string").toBeTruthy();
  const state = JSON.parse(raw);
  for (const key of ["coords", "mode", "scene", "score", "player", "entities", "warnings"]) {
    expect(state, key).toHaveProperty(key);
  }
  return state;
}

test.describe("playtest invariants", () => {
  test.beforeEach(async ({ page }) => {
    await page.goto(GAME_URL);
    const start = page.locator("#play-btn");
    if (await start.count()) await start.click();
  });

  test("score changes only after a real scored action", async ({ page }) => {
    const before = await readState(page);
    await page.keyboard.down("Space");
    await page.waitForTimeout(200);
    await page.keyboard.up("Space");
    const after = await readState(page);
    expect(after.score).not.toBe(before.score);
  });

  test("doing nothing loses", async ({ page }) => {
    await page.waitForTimeout(1500);
    const state = await readState(page);
    expect(["lose", "lost", "dead", "fail", "timeout"]).toContain(String(state.mode).toLowerCase());
  });

  test("settlement control has visible text", async ({ page }) => {
    await page.keyboard.press("Enter");
    const button = page.getByRole("button").filter({ hasText: /再来|继续|结算|重开/ });
    await expect(button.first()).toBeVisible();
    const label = (await button.first().innerText()).trim();
    expect(label.length).toBeGreaterThan(0);
  });

  test("render_game_to_text() is legal JSON", async ({ page }) => {
    const state = await readState(page);
    expect(state.readonly === true || state.mode).toBeTruthy();
    expect(Array.isArray(state.entities)).toBeTruthy();
    expect(Array.isArray(state.warnings)).toBeTruthy();
  });

  test("designed pressure is telegraphed before damage", async ({ page }) => {
    const lossModes = ["lose", "lost", "dead", "fail", "timeout"];
    const isLoss = (state) => lossModes.includes(String(state.mode).toLowerCase());
    const hpOf = (state) => (state.player && typeof state.player.hp === "number" ? state.player.hp : null);
    const hasTelegraph = (state) => Array.isArray(state.warnings) && state.warnings.length > 0;
    let previous = await readState(page);
    let telegraph = hasTelegraph(previous);
    for (let i = 0; i < 8; i += 1) {
      await page.waitForTimeout(200);
      const current = await readState(page);
      const prevHp = hpOf(previous);
      const curHp = hpOf(current);
      const hpDropped = prevHp !== null && curHp !== null && curHp < prevHp;
      const enteredLoss = String(previous.mode).toLowerCase() === "playing" && isLoss(current);
      if (hpDropped || enteredLoss || isLoss(current)) {
        expect(telegraph).toBe(true);
        return;
      }
      if (hasTelegraph(current)) telegraph = true;
      previous = current;
    }
    expect(telegraph).toBe(true);
  });

  test("asymmetric entity contact raises QA FLAG when undesigned", async ({ page }) => {
    const state = await readState(page);
    const flags = [];
    for (const entity of state.entities) {
      const dealt = Number(entity.damage_dealt ?? entity.dealt);
      const taken = Number(entity.damage_taken ?? entity.taken);
      if (Number.isFinite(dealt) && Number.isFinite(taken) && dealt !== taken && !entity.design_note) {
        flags.push(`QA FLAG ${entity.id || entity.kind}: dealt ${dealt} taken ${taken}`);
      }
    }
    expect(flags, flags.join("; ")).toEqual([]);
  });

  test("mute toggle is reachable", async ({ page }) => {
    const readMuted = async () => Boolean((await readState(page)).muted);
    expect(await readMuted()).toBe(false);
    await page.keyboard.press("KeyM");
    expect(await readMuted()).toBe(true);
    await page.keyboard.press("KeyM");
    expect(await readMuted()).toBe(false);
  });
});

// Layer 1 only, kept out of the sampling path:
// await page.clock.install();
// await page.clock.runFor(1000);
// Do not copy those two lines into an L1 or L2 feel or performance round.
