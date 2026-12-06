#!/usr/bin/env node
"use strict";

const fs = require("fs");
const path = require("path");
const vm = require("vm");

const ROOT = path.resolve(__dirname, "..");
const ENGINE_DIR = path.join(ROOT, "demo", "engine");
const FIXTURES_DIR = path.join(ROOT, "source-notes", "fixtures");

function parseArgs(argv) {
  let group = "all";
  for (let i = 0; i < argv.length; i += 1) {
    if (argv[i] === "--group" && i + 1 < argv.length) {
      group = argv[i + 1];
      i += 1;
    } else if (argv[i].startsWith("--group=")) {
      group = argv[i].slice("--group=".length);
    }
  }
  return { group };
}

function loadEngineInSandbox() {
  const sandbox = { console, Math, Number, Object, Array, String, Boolean, JSON, Date, RegExp, Error, parseInt, parseFloat, isNaN, isFinite };
  sandbox.window = sandbox;
  sandbox.globalThis = sandbox;
  const ctx = vm.createContext(sandbox);

  const files = [
    "rules_data.js",
    "score_art.js",
    "score_steam.js",
    "score_core.js",
    "score_flow.js"
  ];
  for (const fname of files) {
    const fpath = path.join(ENGINE_DIR, fname);
    const code = fs.readFileSync(fpath, "utf8");
    vm.runInContext(code, ctx, { filename: fpath });
  }
  return sandbox;
}

function assertClose(actual, expected, label, tol = 1e-6) {
  if (expected === null || expected === undefined) {
    if (actual !== expected) {
      throw new Error(`${label}: expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`);
    }
    return;
  }
  if (typeof actual !== "number" || Math.abs(actual - expected) >= tol) {
    throw new Error(`${label}: expected ${expected}, got ${actual} (diff=${Math.abs(actual - expected)})`);
  }
}

function assertEqual(actual, expected, label) {
  if (JSON.stringify(actual) !== JSON.stringify(expected)) {
    throw new Error(`${label}: expected ${JSON.stringify(expected)}, got ${JSON.stringify(actual)}`);
  }
}

function compareCoreGolden(name, actual, expected) {
  assertClose(actual.bot_only_ceiling, expected.bot_only_ceiling, `${name}.bot_only_ceiling`);
  assertEqual(actual.calibrated, expected.calibrated, `${name}.calibrated`);
  assertClose(actual.legacy_equal_avg, expected.legacy_equal_avg, `${name}.legacy_equal_avg`);

  const aw = actual.weighted;
  const ew = expected.weighted;
  assertClose(aw.total, ew.total, `${name}.weighted.total`);
  assertClose(aw.total_display, ew.total_display, `${name}.weighted.total_display`, 1e-9);
  assertClose(aw.complete_total, ew.complete_total, `${name}.weighted.complete_total`);
  assertClose(aw.measured_avg, ew.measured_avg, `${name}.weighted.measured_avg`);
  assertEqual(aw.incomplete, ew.incomplete, `${name}.weighted.incomplete`);
  assertEqual(aw.not_applicable, ew.not_applicable, `${name}.weighted.not_applicable`);
  assertEqual(aw.untested_dims.slice().sort(), ew.untested_dims.slice().sort(), `${name}.weighted.untested_dims`);
  assertClose(aw.applicable_weight, ew.applicable_weight, `${name}.weighted.applicable_weight`, 1e-9);
  assertClose(aw.measured_weight, ew.measured_weight, `${name}.weighted.measured_weight`, 1e-9);

  for (const g of Object.keys(ew.groups)) {
    assertClose(aw.groups[g], ew.groups[g], `${name}.weighted.groups.${g}`);
    assertClose(aw.groups_display[g], ew.groups_display[g], `${name}.weighted.groups_display.${g}`, 1e-9);
  }

  for (const dim of Object.keys(expected.dims)) {
    const ad = actual.dims[dim];
    const ed = expected.dims[dim];
    if (!ad) throw new Error(`${name}.dims.${dim}: missing`);
    assertClose(ad.effective_score, ed.effective_score, `${name}.dims.${dim}.effective_score`);
    assertClose(ad.effective_weight, ed.effective_weight, `${name}.dims.${dim}.effective_weight`);
    assertEqual(ad.not_applicable, ed.not_applicable, `${name}.dims.${dim}.not_applicable`);
    assertEqual(ad.sample_insufficient, ed.sample_insufficient, `${name}.dims.${dim}.sample_insufficient`);
  }

  for (const plat of Object.keys(expected.gates)) {
    const ag = actual.gates[plat];
    const eg = expected.gates[plat];
    if (!ag) throw new Error(`${name}.gates.${plat}: missing`);
    assertEqual(ag.status, eg.status, `${name}.gates.${plat}.status`);
    assertClose(ag.weighted_score, eg.weighted_score, `${name}.gates.${plat}.weighted_score`);
    assertClose(ag.weighted_score_display, eg.weighted_score_display, `${name}.gates.${plat}.weighted_score_display`, 1e-9);
    assertEqual(ag.incomplete, eg.incomplete, `${name}.gates.${plat}.incomplete`);

    const actualChecksById = {};
    for (const ck of ag.checks) actualChecksById[ck.id] = ck;
    for (const eck of eg.checks) {
      const ack = actualChecksById[eck.id];
      if (!ack) throw new Error(`${name}.gates.${plat}.checks.${eck.id}: missing`);
      assertEqual(ack.status, eck.status, `${name}.gates.${plat}.checks.${eck.id}.status`);
    }

    // Blocking reasons parity: every fail/untested check must produce a blocking reason
    const expBlockCount = eg.blocking_reasons.length;
    const actBlockCount = ag.blocking_reasons.length;
    if (actBlockCount !== expBlockCount) {
      throw new Error(`${name}.gates.${plat}.blocking_reasons count: expected ${expBlockCount}, got ${actBlockCount}`);
    }
  }
}

function runCoreGroup(sb) {
  const results = [];
  const gFiles = fs.readdirSync(FIXTURES_DIR)
    .filter((f) => /^G\d+\.json$/.test(f))
    .sort();
  for (const fname of gFiles) {
    const name = fname.replace(/\.json$/, "");
    const payload = JSON.parse(fs.readFileSync(path.join(FIXTURES_DIR, fname), "utf8"));
    const expected = JSON.parse(fs.readFileSync(path.join(FIXTURES_DIR, `${name}.expected.json`), "utf8"));
    const actual = sb.PlaytestCore.evaluate(payload, sb.PLAYTEST_RULES);
    compareCoreGolden(name, actual, expected);
    results.push({
      id: name,
      summary: `total=${actual.weighted.total_display} status(${payload.platform})=${actual.gate.status}`
    });
  }
  // Gate2 P1: bare boolean calibration=true / calibrated=true without records MUST NOT unlock subjective dims
  const g4Raw = JSON.parse(fs.readFileSync(path.join(FIXTURES_DIR, "G4.json"), "utf8"));
  const bareBoolPayload = Object.assign({}, g4Raw, { round: "r2", calibration: true, calibrated: true });
  const bareRes = sb.PlaytestCore.evaluate(bareBoolPayload, sb.PLAYTEST_RULES);
  assertEqual(bareRes.calibrated, false, "core.bare_bool_cal.calibrated");
  assertEqual(bareRes.calibration.valid, false, "core.bare_bool_cal.calibration.valid");
  assertClose(bareRes.weighted.total, 4.51, "core.bare_bool_cal.weighted.total");
  assertEqual(bareRes.gate.status, "fail", "core.bare_bool_cal.gate.status");
  // Paired control: same-round valid owner record unlocks to 5.00
  const validRecPayload = JSON.parse(fs.readFileSync(path.join(FIXTURES_DIR, "G4.json"), "utf8"));
  validRecPayload.round = "g4";
  const validRes = sb.PlaytestCore.evaluate(validRecPayload, sb.PLAYTEST_RULES);
  assertEqual(validRes.calibrated, true, "core.valid_rec_cal.calibrated");
  assertClose(validRes.weighted.total, 5.0, "core.valid_rec_cal.weighted.total");
  return results;
}

function runArtGroup(sb) {
  const rules = sb.PLAYTEST_RULES;
  const art = sb.PlaytestArt;
  const fullSub = (score) => {
    const o = {};
    for (const k of Object.keys(rules.d11a_sub_weights)) {
      o[k] = { score, reference: `shots/${k}.png`, reason: "实机截图核验" };
    }
    return o;
  };

  // 1. Missing reference/reason -> treated as missing -> cap 3.5 + sampleInsufficient
  const missSub = fullSub(5.0);
  missSub.A4 = { score: 5.0, reference: "", reason: "" };
  const rMiss = art.composeD11A(missSub, {}, true, rules);
  assertClose(rMiss.effective_score, 3.5, "art.missing_ref.effective_score");
  assertEqual(rMiss.sampleInsufficient, true, "art.missing_ref.sampleInsufficient");

  // 2. All 6 hard caps
  const rCaps = art.composeD11A(
    fullSub(5.0),
    {
      delta_e_in_palette_ratio: 0.75,
      art_lookalike_majority: true,
      art_lowres_assets: 3,
      static_area_ratio: 0.5,
      ui_form_like: true,
      thumb_128_ok: false
    },
    true,
    rules
  );
  assertClose(rCaps.subanchors.A1.effective_score, 3.0, "art.caps.A1");
  assertClose(rCaps.subanchors.A2.effective_score, 2.5, "art.caps.A2");
  assertEqual(rCaps.lookalikeP0, true, "art.caps.lookalikeP0");
  assertEqual(rCaps.lookalikeVeto, true, "art.caps.lookalikeVeto");
  assertClose(rCaps.subanchors.A3.effective_score, 3.5, "art.caps.A3_lowres");
  assertClose(rCaps.subanchors.A4.effective_score, 3.0, "art.caps.A4");
  assertClose(rCaps.subanchors.A5.effective_score, 3.0, "art.caps.A5");
  assertClose(rCaps.subanchors.A6.effective_score, 3.0, "art.caps.A6");

  // 3. Concept gate & live drift
  const concept = {
    items: { A1: { score: 4.5 }, A2: { score: 4.2 }, A3: { score: 4.4 }, A6: { score: 4.5 } },
    approved_by: "Owner",
    approved_at: "2026-12-05T00:00:00Z"
  };
  const cg = art.conceptGate(concept, rules);
  assertEqual(cg.status, "pass", "art.conceptGate.status");
  const dr = art.drift(concept, { D11A: 3.6, A1: 4.4, A2: 4.1, A3: 3.8, A6: 3.9 }, rules);
  assertEqual(dr.implementation_fade, true, "art.drift.fade");
  const fadeItems = dr.implementation_fade_p1_drafts.map((d) => d.item).sort();
  assertEqual(fadeItems, ["A3", "A6", "D11A"], "art.drift.items");

  return [{ id: "ART-SELF", summary: "composeD11A(6 caps + missing ref) + conceptGate + drift OK" }];
}

function runSteamGroup(sb) {
  const rules = sb.PLAYTEST_RULES;
  const steam = sb.PlaytestSteam;
  const appS1 = steam.applicability("S1", rules);
  const appS2 = steam.applicability("S2", rules);
  assertEqual(appS1.ST5, "not_applicable", "steam.S1.ST5");
  assertEqual(appS1.ST7, "check", "steam.S1.ST7");
  assertEqual(appS2.ST7, "not_applicable", "steam.S2.ST7");
  assertEqual(appS2.ST5, "check", "steam.S2.ST5");

  // Overlay S1 warning with note vs S2 fail
  const s1OvWarn = steam.check("S1", { build: { steam_overlay_ok: false, steam_overlay_note: "wrapper note" } }, null, rules);
  const ovRowS1 = s1OvWarn.checks.find((c) => c.id === "steam_st1_overlay");
  assertEqual(ovRowS1.status, "warning", "steam.S1.overlay.warning");

  const s2OvFail = steam.check("S2", { build: { steam_overlay_ok: false, steam_overlay_note: "wrapper note" }, input: { gamepad_text_input_ok: "n/a" }, content_survey: { general_done: true, mature_done: true, has_mature_content: null } }, true, rules);
  assertEqual(s2OvFail.checks.find((c) => c.id === "steam_st1_overlay").status, "fail", "steam.S2.overlay.fail");
  assertEqual(s2OvFail.checks.find((c) => c.id === "steam_st4_gamepad_text").status, "not_applicable", "steam.S2.gamepad.na");
  assertEqual(s2OvFail.checks.find((c) => c.id === "steam_st10").status, "untested", "steam.S2.mature_null.untested");

  // Gate2 P1: ST5/ST6 duplicate tester_id dedupe, ST6 missing recording_path, ST8 missing/false 120x45 legibility
  const basePass = JSON.parse(fs.readFileSync(path.join(ROOT, "fixtures", "sample-steam-s2", "release-s2-pass.json"), "utf8")).steam;
  const dupEv = JSON.parse(JSON.stringify(basePass));
  dupEv.playtest_5h.testers = [dupEv.playtest_5h.testers[0], dupEv.playtest_5h.testers[0], dupEv.playtest_5h.testers[0]];
  dupEv.retention_2h.testers = [dupEv.retention_2h.testers[0], dupEv.retention_2h.testers[0], dupEv.retention_2h.testers[0], dupEv.retention_2h.testers[0]];
  const dupRes = steam.check("S2", dupEv, true, rules);
  assertEqual(dupRes.checks.find((c) => c.id === "steam_st5").status, "untested", "steam.S2.dup_st5.untested");
  assertEqual(dupRes.checks.find((c) => c.id === "steam_st6").status, "untested", "steam.S2.dup_st6.untested");

  const noVidEv = JSON.parse(JSON.stringify(basePass));
  noVidEv.retention_2h.testers.forEach((t) => { delete t.recording_path; delete t.video_path; delete t.video; delete t.video_url; delete t.recording; });
  const noVidRes = steam.check("S2", noVidEv, true, rules);
  assertEqual(noVidRes.checks.find((c) => c.id === "steam_st6").status, "untested", "steam.S2.st6_missing_video.untested");

  const no120Ev = JSON.parse(JSON.stringify(basePass));
  delete no120Ev.store_assets.small_capsule.capsule_small_120x45_legible;
  delete no120Ev.store_assets.small_capsule.capsule_120x45_readable;
  delete no120Ev.store_assets.small_capsule.logo_legible_120x45;
  delete no120Ev.store_assets.small_capsule.min_size_legible;
  delete no120Ev.store_assets.small_capsule.readable_120x45;
  const no120Res = steam.check("S2", no120Ev, true, rules);
  assertEqual(no120Res.checks.find((c) => c.id === "steam_st8").status, "untested", "steam.S2.st8_missing_120x45.untested");

  const bad120Ev = JSON.parse(JSON.stringify(basePass));
  bad120Ev.store_assets.small_capsule.capsule_small_120x45_legible = false;
  const bad120Res = steam.check("S2", bad120Ev, true, rules);
  assertEqual(bad120Res.checks.find((c) => c.id === "steam_st8").status, "fail", "steam.S2.st8_false_120x45.fail");

  // Gate2-R2 P1: conservative merge for duplicate tester_id (order-independent min / &&) & video_url rejected to match Python
  const disagreeEv = JSON.parse(JSON.stringify(basePass));
  for (const [key, field, val] of [["playtest_5h", "last_new_content_at_h", 2.0], ["retention_2h", "continue_at_2h", false]]) {
    const arr = disagreeEv[key].testers;
    const extra = JSON.parse(JSON.stringify(arr.slice(0, 2)));
    extra.forEach((row) => { row[field] = val; row.recording_path = "retest/visit-2-" + row.tester_id + ".mp4"; });
    arr.push(...extra);
  }
  const revEv = JSON.parse(JSON.stringify(disagreeEv));
  revEv.playtest_5h.testers.reverse();
  revEv.retention_2h.testers.reverse();
  const disFwd = steam.check("S2", disagreeEv, true, rules);
  const disRev = steam.check("S2", revEv, true, rules);
  assertEqual(disFwd.checks.find((c) => c.id === "steam_st5").status, "fail", "steam.S2.disagree_fwd_st5.fail");
  assertEqual(disFwd.checks.find((c) => c.id === "steam_st6").status, "fail", "steam.S2.disagree_fwd_st6.fail");
  assertEqual(disRev.checks.find((c) => c.id === "steam_st5").status, "fail", "steam.S2.disagree_rev_st5.fail");
  assertEqual(disRev.checks.find((c) => c.id === "steam_st6").status, "fail", "steam.S2.disagree_rev_st6.fail");

  const videoUrlEv = JSON.parse(JSON.stringify(basePass));
  videoUrlEv.retention_2h.testers.forEach((t) => { t.video_url = t.recording_path; delete t.recording_path; });
  const videoUrlRes = steam.check("S2", videoUrlEv, true, rules);
  assertEqual(videoUrlRes.checks.find((c) => c.id === "steam_st6").status, "untested", "steam.S2.st6_video_url_only.untested");

  return [{ id: "STEAM-SELF", summary: "S0/S1/S2 applicability + overlay + mature_null + gamepad n/a + dedupe/conservative-merge/video/120x45 OK" }];
}

function runFlowFixture(sb, fix, expected) {
  const flow = sb.PlaytestFlow;
  const rules = sb.PLAYTEST_RULES;
  const id = fix.id;

  if (fix.op === "wilson") {
    const res = flow.wilson(fix.input.k, fix.input.n);
    assertClose(res.lo, expected.lo, `${id}.lo`);
    assertClose(res.hi, expected.hi, `${id}.hi`);
    assertClose(res.rate, expected.rate, `${id}.rate`);
    return `lo=${res.lo.toFixed(4)} hi=${res.hi.toFixed(4)}`;
  }

  if (fix.op === "sequentialStop") {
    for (const cName of Object.keys(fix.cases)) {
      const c = fix.cases[cName];
      const res = flow.sequentialStop(c.k, c.n, c.band, c.minRuns, c.maxRuns);
      assertEqual(res.canStop, expected[cName].canStop, `${id}.${cName}.canStop`);
      assertEqual(res.decision, expected[cName].decision, `${id}.${cName}.decision`);
    }
    return "straddling=continue outside=stop";
  }

  if (fix.op === "whatif") {
    const res = flow.whatif(fix.payload, fix.setPatch, rules);
    assertClose(res.delta, expected.delta, `${id}.delta`);
    const joined = res.capNotes.join(" ");
    if (!joined.includes(expected.capNotesContains)) {
      throw new Error(`${id}.capNotes missing '${expected.capNotesContains}': ${joined}`);
    }
    return `delta=${res.delta} capNotes=${res.capNotes.length}`;
  }

  if (fix.op === "pathToGate") {
    const res = flow.pathToGate(fix.items, fix.payload, fix.platformKey, rules);
    assertEqual(res.reached, expected.reached, `${id}.reached`);
    assertEqual(res.gateStatus, expected.gateStatus, `${id}.gateStatus`);
    assertEqual(res.combo, expected.combo, `${id}.combo`);
    assertClose(res.expectedWeighted, expected.expectedWeighted, `${id}.expectedWeighted`);
    if (res.expectedWeighted < expected.expectedWeightedMin) {
      throw new Error(`${id}.expectedWeighted ${res.expectedWeighted} < ${expected.expectedWeightedMin}`);
    }
    return `combo=${res.combo.join("+")} weighted=${res.expectedWeightedDisplay}`;
  }

  if (fix.op === "mergeReview") {
    const res = flow.mergeReview(fix.primary, fix.review, Object.assign({}, fix.opts, { rules }));
    assertEqual(res.disputed, expected.disputed, `${id}.disputed`);
    const dDims = res.disputes.map((d) => d.dimension);
    for (const dd of expected.disputeDims) {
      if (!dDims.includes(dd)) throw new Error(`${id}.disputes missing ${dd}: ${JSON.stringify(dDims)}`);
    }
    for (const dim of Object.keys(expected.mergedScores)) {
      assertClose(res.dimensions[dim].effective_score, expected.mergedScores[dim], `${id}.merged.${dim}`);
    }
    assertEqual(res.citation_missing_dims, expected.citationMissingDims, `${id}.citationMissingDims`);
    return `disputed=${res.disputed} missing=${res.citation_missing_dims.join(",")}`;
  }

  if (fix.op === "delta") {
    const rMis = flow.delta(fix.cases.mismatch.prev, fix.cases.mismatch.cur);
    assertEqual(rMis.blocked, expected.mismatch.blocked, `${id}.mismatch.blocked`);
    assertEqual(rMis.comparable, expected.mismatch.comparable, `${id}.mismatch.comparable`);
    const rReg = flow.delta(fix.cases.regression.prev, fix.cases.regression.cur);
    assertEqual(rReg.blocked, expected.regression.blocked, `${id}.regression.blocked`);
    assertEqual(rReg.comparable, expected.regression.comparable, `${id}.regression.comparable`);
    assertEqual(rReg.alert, expected.regression.alert, `${id}.regression.alert`);
    assertEqual(rReg.dims.D1.alert, expected.regression.d1Alert, `${id}.regression.D1.alert`);
    assertClose(rReg.dims.D1.diff, expected.regression.d1Diff, `${id}.regression.D1.diff`);
    return `mismatch=${rMis.blocked} regression_alert=${rReg.alert}`;
  }

  throw new Error(`Unknown flow op: ${fix.op}`);
}

function runFlowGroup(sb) {
  const results = [];
  const fFiles = fs.readdirSync(FIXTURES_DIR)
    .filter((f) => /^F\d+\.json$/.test(f))
    .sort();
  for (const fname of fFiles) {
    const name = fname.replace(/\.json$/, "");
    const fix = JSON.parse(fs.readFileSync(path.join(FIXTURES_DIR, fname), "utf8"));
    const expected = JSON.parse(fs.readFileSync(path.join(FIXTURES_DIR, `${name}.expected.json`), "utf8"));
    const summary = runFlowFixture(sb, fix, expected);
    results.push({ id: name, summary });
  }
  return results;
}

function main() {
  const { group } = parseArgs(process.argv.slice(2));
  const sb = loadEngineInSandbox();
  const passed = [];
  const failures = [];

  const runners = {
    core: runCoreGroup,
    art: runArtGroup,
    steam: runSteamGroup,
    flow: runFlowGroup
  };

  const toRun = group === "all" ? ["core", "art", "steam", "flow"] : [group];
  for (const g of toRun) {
    if (!runners[g]) {
      console.error(`[ERROR] Unknown group: ${g}`);
      process.exit(1);
    }
    try {
      const items = runners[g](sb);
      for (const it of items) {
        passed.push(it);
        console.log(`[PASS] ${it.id}: ${it.summary}`);
      }
    } catch (err) {
      failures.push({ group: g, error: err });
      console.error(`[FAIL] group=${g}: ${err.message}`);
    }
  }

  if (failures.length > 0) {
    console.error(`[SUMMARY] FAILED (${failures.length} group(s) failed, ${passed.length} passed)`);
    process.exit(1);
  }
  console.log(`[SUMMARY] ALL PASSED (${passed.length}/${passed.length}, group=${group})`);
}

main();
