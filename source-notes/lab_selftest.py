#!/usr/bin/env python3
"""Offline Chromium browser self-test for playtest-lab pure JS engines and the lab shell.

Modes:
  (no arguments)               full self-test: core + shell + 8 tab branches (both themes) + 8x2x3 width sweep
                               (390/1020/1340) + every preset via deep link + record=1 determinism.
  --screens <dir>              export 48 PNGs named <tab>_<theme>_<width>.png (directory created if missing).
  --core-only                  core_harness.html G1-G6 + F1-F6 parity.
  --tab shell [--theme dark|light]
                               demo/playtest-lab.html shell: offline load, zero console/page errors,
                               __PLAYTEST_LAB__.ready, 9 tabs via API and keys 1-9, URL params, token text
                               contrast >= 4.5:1, five-state badge text contrast >= 4.5:1, badge fill relative
                               luminance pairwise gap >= 0.04, charts / sample game / personas smoke.
                               Without --theme both themes run.
  --tab score [--theme ...]    tab 4: presets G1/G3/G4/G5/mvp drive verdict + gate pills + 7x13 matrix; controls flow into the payload.
  --tab steam / --tab human    tab 7 Steam ST1-ST12 checklist; tab 8 human calibration desk.
  --tab findings / --tab delta tab 5 ledger + What-If + path to gate; tab 6 review merge + round delta.
  --tab ladder / --tab art     tab 2 seven red lines + 3-layer ladder; tab 3 art gate, D11A A1-A6, fade drafts, previews.
  --tab arena [--theme ...]    tab 1: swallowed-input -> confirmed P1 finding, cheat-driver banner, import into the score tab,
                               record=1 same-seed stateHash equality, multi view, manual keyboard play.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

from playwright.sync_api import Browser, Page, Playwright, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
HARNESS_PATH = ROOT / "source-notes" / "core_harness.html"
FIXTURES_DIR = ROOT / "source-notes" / "fixtures"
LAB_PATH = ROOT / "demo" / "playtest-lab.html"
INDEX_PATH = ROOT / "index.html"

TAB_IDS = ["arena", "ladder", "art", "score", "findings", "delta", "steam", "human", "video"]
PLATFORM_KEYS = ["internal", "poki", "ios", "wechat", "wechat_ua", "steam_demo", "steam_release"]
STATUS_KEYS = ["pass", "fail", "warning", "untested", "not_applicable"]
STATUS_LABELS = {
    "pass": "通过",
    "fail": "不通过",
    "warning": "警告",
    "untested": "未测",
    "not_applicable": "不适用",
}
SCRIPT_ORDER = [
    "engine/rules_data.js", "engine/score_art.js", "engine/score_steam.js", "engine/score_core.js",
    "engine/score_flow.js", "engine/lab_ui.js", "engine/charts.js", "engine/sample_game.js", "engine/personas.js",
]
TAB_SCRIPT_ORDER = [
    "engine/tab_score.js", "engine/tab_arena.js", "engine/tab_ladder.js", "engine/tab_art.js",
    "engine/tab_findings.js", "engine/tab_delta.js", "engine/tab_steam.js", "engine/tab_human.js",
    "engine/video_charts.js", "engine/tab_video.js",
]
SHELL_SOURCES = [
    ROOT / "demo" / "playtest-lab.html",
    ROOT / "demo" / "engine" / "lab_ui.js",
    ROOT / "demo" / "engine" / "charts.js",
    ROOT / "demo" / "engine" / "sample_game.js",
    ROOT / "demo" / "engine" / "personas.js",
    ROOT / "demo" / "engine" / "video_charts.js",
    ROOT / "demo" / "engine" / "tab_video.js",
]
SIZE_LIMITS = {
    "lab_ui.js": 40960,
    "charts.js": 35840,
    "tab_video.js": 30720,
    "video_charts.js": 20480,
}
TEXT_TOKENS = ["--text", "--muted", "--art-ink", "--play-ink", "--tech-ink", "--na-ink"]
GRAPHIC_TOKENS = ["--art", "--play", "--tech"]
SURFACE_TOKENS = ["--bg", "--panel", "--panel2"]
TEXT_MIN = 4.5
GRAPHIC_MIN = 3.0
LUM_GAP_MIN = 0.04


def _find_cached_chromium() -> Optional[Path]:
    """Locate an already-installed Chromium binary in local ms-playwright cache without network."""
    cache_roots: List[Path] = []
    env_dir = os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
    if env_dir and env_dir != "0":
        cache_roots.append(Path(env_dir))
    local_app = os.environ.get("LOCALAPPDATA")
    if local_app:
        cache_roots.append(Path(local_app) / "ms-playwright")
    home = Path.home()
    cache_roots.extend([
        home / "AppData" / "Local" / "ms-playwright",
        home / ".cache" / "ms-playwright",
        home / "Library" / "Caches" / "ms-playwright",
    ])

    rel_bins = (
        Path("chrome-win64") / "chrome.exe",
        Path("chrome-win") / "chrome.exe",
        Path("chrome-linux") / "chrome",
        Path("chrome-linux64") / "chrome",
        Path("chrome-mac") / "Chromium.app" / "Contents" / "MacOS" / "Chromium",
    )

    for root in cache_roots:
        if not root.is_dir():
            continue
        for folder in sorted(root.glob("chromium-*"), reverse=True):
            for rel in rel_bins:
                cand = folder / rel
                if cand.is_file():
                    return cand
    return None


def _launch_chromium(p: Playwright) -> Browser:
    try:
        return p.chromium.launch(headless=True)
    except Exception:
        cached = _find_cached_chromium()
        if cached is not None:
            return p.chromium.launch(headless=True, executable_path=str(cached))
        for channel in ("chrome", "msedge"):
            try:
                return p.chromium.launch(headless=True, channel=channel)
            except Exception:
                continue
        raise


def block_network(page: Page) -> List[str]:
    """Intercept and abort all non-file:// / non-data: requests, recording blocked URLs."""
    external_urls: List[str] = []

    def _handle_route(route: Any) -> None:
        url = str(route.request.url)
        if url.startswith("file://") or url.startswith("data:") or url.startswith("about:"):
            route.continue_()
        else:
            external_urls.append(url)
            route.abort()

    page.route("**/*", _handle_route)
    return external_urls


def collect_errors(page: Page) -> List[str]:
    """Attach listeners collecting browser console errors and uncaught page errors."""
    errors: List[str] = []

    def _on_console(msg: Any) -> None:
        if getattr(msg, "type", None) == "error":
            errors.append(f"console.error: {msg.text}")

    def _on_pageerror(exc: Any) -> None:
        errors.append(f"pageerror: {exc}")

    page.on("console", _on_console)
    page.on("pageerror", _on_pageerror)
    return errors


def _assert_close(actual: Any, expected: Any, label: str, tol: float = 1e-6) -> None:
    if expected is None:
        if actual is not None:
            raise AssertionError(f"{label}: expected None, got {actual!r}")
        return
    if not isinstance(actual, (int, float)) or isinstance(actual, bool):
        raise AssertionError(f"{label}: expected numeric {expected!r}, got {actual!r}")
    if abs(float(actual) - float(expected)) >= tol:
        raise AssertionError(f"{label}: expected {expected!r}, got {actual!r}")


def _compare_golden(name: str, actual: Dict[str, Any], expected: Dict[str, Any]) -> None:
    _assert_close(actual["bot_only_ceiling"], expected["bot_only_ceiling"], f"{name}.bot_only_ceiling")
    if actual["calibrated"] != expected["calibrated"]:
        raise AssertionError(f"{name}.calibrated mismatch")
    _assert_close(actual["legacy_equal_avg"], expected["legacy_equal_avg"], f"{name}.legacy_equal_avg")

    aw, ew = actual["weighted"], expected["weighted"]
    _assert_close(aw["total"], ew["total"], f"{name}.weighted.total")
    _assert_close(aw["total_display"], ew["total_display"], f"{name}.weighted.total_display", tol=1e-9)
    _assert_close(aw["complete_total"], ew["complete_total"], f"{name}.weighted.complete_total")
    _assert_close(aw["measured_avg"], ew["measured_avg"], f"{name}.weighted.measured_avg")
    if aw["incomplete"] != ew["incomplete"]:
        raise AssertionError(f"{name}.weighted.incomplete mismatch")
    if aw["not_applicable"] != ew["not_applicable"]:
        raise AssertionError(f"{name}.weighted.not_applicable mismatch")
    if sorted(aw["untested_dims"]) != sorted(ew["untested_dims"]):
        raise AssertionError(f"{name}.weighted.untested_dims mismatch")

    for g_name, g_val in ew["groups"].items():
        _assert_close(aw["groups"][g_name], g_val, f"{name}.weighted.groups.{g_name}")
        _assert_close(aw["groups_display"][g_name], ew["groups_display"][g_name], f"{name}.weighted.groups_display.{g_name}", tol=1e-9)

    for dim, ed in expected["dims"].items():
        ad = actual["dims"][dim]
        _assert_close(ad["effective_score"], ed["effective_score"], f"{name}.dims.{dim}.effective_score")
        _assert_close(ad["effective_weight"], ed["effective_weight"], f"{name}.dims.{dim}.effective_weight")
        if ad["not_applicable"] != ed["not_applicable"]:
            raise AssertionError(f"{name}.dims.{dim}.not_applicable mismatch")

    for plat, eg in expected["gates"].items():
        ag = actual["gates"][plat]
        if ag["status"] != eg["status"]:
            raise AssertionError(f"{name}.gates.{plat}.status: expected {eg['status']}, got {ag['status']}")
        _assert_close(ag["weighted_score"], eg["weighted_score"], f"{name}.gates.{plat}.weighted_score")
        _assert_close(ag["weighted_score_display"], eg["weighted_score_display"], f"{name}.gates.{plat}.weighted_score_display", tol=1e-9)
        act_checks = {c["id"]: c for c in ag["checks"]}
        for eck in eg["checks"]:
            ack = act_checks.get(eck["id"])
            if not ack or ack["status"] != eck["status"]:
                raise AssertionError(
                    f"{name}.gates.{plat}.checks.{eck['id']}: expected {eck['status']}, got {ack and ack['status']}"
                )
        if len(ag["blocking_reasons"]) != len(eg["blocking_reasons"]):
            raise AssertionError(
                f"{name}.gates.{plat}.blocking_reasons count: expected {len(eg['blocking_reasons'])}, got {len(ag['blocking_reasons'])}"
            )


def _run_flow_in_page(page: Page, fix: Dict[str, Any], expected: Dict[str, Any]) -> None:
    fid = fix["id"]
    op = fix["op"]

    if op == "wilson":
        res = page.evaluate("([k, n]) => window.PlaytestFlow.wilson(k, n)", [fix["input"]["k"], fix["input"]["n"]])
        _assert_close(res["lo"], expected["lo"], f"{fid}.lo")
        _assert_close(res["hi"], expected["hi"], f"{fid}.hi")
        _assert_close(res["rate"], expected["rate"], f"{fid}.rate")
        return

    if op == "sequentialStop":
        for cname, c in fix["cases"].items():
            res = page.evaluate(
                "([k, n, b, mn, mx]) => window.PlaytestFlow.sequentialStop(k, n, b, mn, mx)",
                [c["k"], c["n"], c["band"], c["minRuns"], c["maxRuns"]],
            )
            if res["canStop"] != expected[cname]["canStop"] or res["decision"] != expected[cname]["decision"]:
                raise AssertionError(f"{fid}.{cname}: got {res}")
        return

    if op == "whatif":
        res = page.evaluate(
            "([p, patch]) => window.PlaytestFlow.whatif(p, patch, window.PLAYTEST_RULES)",
            [fix["payload"], fix["setPatch"]],
        )
        _assert_close(res["delta"], expected["delta"], f"{fid}.delta")
        if expected["capNotesContains"] not in " ".join(res["capNotes"]):
            raise AssertionError(f"{fid}.capNotes missing '{expected['capNotesContains']}'")
        return

    if op == "pathToGate":
        res = page.evaluate(
            "([items, p, pk]) => window.PlaytestFlow.pathToGate(items, p, pk, window.PLAYTEST_RULES)",
            [fix["items"], fix["payload"], fix["platformKey"]],
        )
        if res["reached"] != expected["reached"] or res["gateStatus"] != expected["gateStatus"] or res["combo"] != expected["combo"]:
            raise AssertionError(f"{fid}: got {res}")
        _assert_close(res["expectedWeighted"], expected["expectedWeighted"], f"{fid}.expectedWeighted")
        return

    if op == "mergeReview":
        res = page.evaluate(
            "([pr, rv, opts]) => window.PlaytestFlow.mergeReview(pr, rv, Object.assign({}, opts, { rules: window.PLAYTEST_RULES }))",
            [fix["primary"], fix["review"], fix["opts"]],
        )
        if res["disputed"] != expected["disputed"]:
            raise AssertionError(f"{fid}.disputed: got {res['disputed']}")
        d_dims = [d["dimension"] for d in res["disputes"]]
        for dd in expected["disputeDims"]:
            if dd not in d_dims:
                raise AssertionError(f"{fid}.disputes missing {dd}")
        for dim, exp_s in expected["mergedScores"].items():
            _assert_close(res["dimensions"][dim]["effective_score"], exp_s, f"{fid}.merged.{dim}")
        if res["citation_missing_dims"] != expected["citationMissingDims"]:
            raise AssertionError(f"{fid}.citationMissingDims mismatch")
        return

    if op == "delta":
        r_mis = page.evaluate("([p, c]) => window.PlaytestFlow.delta(p, c)", [fix["cases"]["mismatch"]["prev"], fix["cases"]["mismatch"]["cur"]])
        if r_mis["blocked"] != expected["mismatch"]["blocked"] or r_mis["comparable"] != expected["mismatch"]["comparable"]:
            raise AssertionError(f"{fid}.mismatch: got {r_mis}")
        r_reg = page.evaluate("([p, c]) => window.PlaytestFlow.delta(p, c)", [fix["cases"]["regression"]["prev"], fix["cases"]["regression"]["cur"]])
        if r_reg["blocked"] != expected["regression"]["blocked"] or r_reg["alert"] != expected["regression"]["alert"]:
            raise AssertionError(f"{fid}.regression: got {r_reg}")
        _assert_close(r_reg["dims"]["D1"]["diff"], expected["regression"]["d1Diff"], f"{fid}.regression.D1.diff")
        return

    raise AssertionError(f"Unknown flow op: {op}")


def run_fixtures(page: Page) -> Tuple[int, int]:
    """Load core_harness.html in Chromium and execute all G1-G6 & F1-F6 fixtures."""
    harness_url = HARNESS_PATH.resolve().as_uri()
    page.goto(harness_url, wait_until="load")
    ready = page.evaluate("() => window.HARNESS_READY === true")
    if not ready:
        raise AssertionError("core_harness.html failed to set window.HARNESS_READY = true")

    passed = 0
    total = 0

    g_files = sorted(p for p in FIXTURES_DIR.glob("G*.json") if not p.name.endswith(".expected.json"))
    for g_path in g_files:
        total += 1
        name = g_path.stem
        payload = json.loads(g_path.read_text(encoding="utf-8"))
        expected = json.loads((FIXTURES_DIR / f"{name}.expected.json").read_text(encoding="utf-8"))
        actual = page.evaluate("(p) => window.PlaytestCore.evaluate(p, window.PLAYTEST_RULES)", payload)
        _compare_golden(name, actual, expected)
        passed += 1

    f_files = sorted(p for p in FIXTURES_DIR.glob("F*.json") if not p.name.endswith(".expected.json"))
    for f_path in f_files:
        total += 1
        name = f_path.stem
        fix = json.loads(f_path.read_text(encoding="utf-8"))
        expected = json.loads((FIXTURES_DIR / f"{name}.expected.json").read_text(encoding="utf-8"))
        _run_flow_in_page(page, fix, expected)
        passed += 1

    return passed, total


# ---------------------------------------------------------------------------
# --tab shell: lab shell, design tokens, five-state badges, charts / game / personas smoke
# ---------------------------------------------------------------------------

def _parse_rgba(value: str) -> Tuple[float, float, float, float]:
    """Parse a computed CSS color (rgb()/rgba()/color(srgb ...)) into 0-255 channels plus alpha."""
    s = str(value).strip()
    m = re.match(r"rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)(?:[,\s/]+([\d.]+%?))?\s*\)", s)
    if m:
        a = m.group(4)
        alpha = 1.0 if a is None else (float(a[:-1]) / 100.0 if a.endswith("%") else float(a))
        return float(m.group(1)), float(m.group(2)), float(m.group(3)), alpha
    m = re.match(r"color\(srgb\s+([\d.]+)\s+([\d.]+)\s+([\d.]+)(?:\s*/\s*([\d.]+))?\)", s)
    if m:
        alpha = 1.0 if m.group(4) is None else float(m.group(4))
        return float(m.group(1)) * 255, float(m.group(2)) * 255, float(m.group(3)) * 255, alpha
    m = re.match(r"#([0-9a-fA-F]{6})$", s)
    if m:
        h = m.group(1)
        return float(int(h[0:2], 16)), float(int(h[2:4], 16)), float(int(h[4:6], 16)), 1.0
    raise ValueError(f"unparseable color: {value!r}")


def _rel_luminance(rgb: Sequence[float]) -> float:
    def ch(v: float) -> float:
        c = v / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * ch(rgb[0]) + 0.7152 * ch(rgb[1]) + 0.0722 * ch(rgb[2])


def _contrast(a: Sequence[float], b: Sequence[float]) -> float:
    la, lb = _rel_luminance(a), _rel_luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def _over(fg: Tuple[float, float, float, float], bg: Sequence[float]) -> Tuple[float, float, float]:
    a = fg[3]
    return (fg[0] * a + bg[0] * (1 - a), fg[1] * a + bg[1] * (1 - a), fg[2] * a + bg[2] * (1 - a))


def _index_favicon() -> str:
    m = re.search(r'<link rel="icon"[^>]*href="([^"]+)"', INDEX_PATH.read_text(encoding="utf-8"))
    if not m:
        raise AssertionError("index.html has no inline SVG favicon")
    return m.group(1)


class ShellReport:
    """Collect pass/fail lines for one theme run."""

    def __init__(self, theme: str) -> None:
        self.theme = theme
        self.failures: List[str] = []
        self.notes: Dict[str, Any] = {}

    def check(self, ok: bool, label: str) -> bool:
        if not ok:
            self.failures.append(label)
        return ok


_JS_TOKENS = """(names) => {
  const probe = document.createElement('span');
  document.body.appendChild(probe);
  const out = {};
  for (const n of names) { probe.style.color = ''; probe.style.color = 'var(' + n + ')'; out[n] = getComputedStyle(probe).color; }
  probe.remove();
  return out;
}"""

_JS_BADGES = """(keys) => {
  function layers(el) {
    const out = [];
    let e = el;
    while (e) { out.push(getComputedStyle(e).backgroundColor); e = e.parentElement; }
    out.push(getComputedStyle(document.documentElement).backgroundColor);
    return out;
  }
  const res = {};
  for (const k of keys) {
    const el = document.querySelector('[data-test="badge-legend-' + k + '"]');
    if (!el) { res[k] = null; continue; }
    const cs = getComputedStyle(el);
    const probe = document.createElement('span');
    el.appendChild(probe);
    probe.style.color = 'var(--hatch)';
    const hatch = getComputedStyle(probe).color;
    probe.remove();
    res[k] = {
      status: el.getAttribute('data-status'), color: cs.color, layers: layers(el), image: cs.backgroundImage,
      borderStyle: cs.borderTopStyle, hasIcon: !!el.querySelector('svg use'), text: el.textContent.trim(), hatch: hatch
    };
  }
  return res;
}"""

_JS_PILLS = """(keys) => keys.map((k) => {
  const el = document.querySelector('[data-test="gate-' + k + '"]');
  if (!el) return null;
  const cs = getComputedStyle(el);
  return { key: k, status: el.getAttribute('data-status'), pressed: el.getAttribute('aria-pressed'),
    color: cs.color, bg: cs.backgroundColor, panel: getComputedStyle(el.parentElement).backgroundColor,
    card: getComputedStyle(el.closest('.card')).backgroundColor, icon: !!el.querySelector('.pill-state svg use'),
    label: el.querySelector('.pill-state').textContent.trim() };
})"""

_JS_TAB_STATE = """(id) => {
  const btns = Array.from(document.querySelectorAll('[data-tab-btn]'));
  const panels = Array.from(document.querySelectorAll('section[data-tab]'));
  const selected = btns.filter((b) => b.getAttribute('aria-selected') === 'true').map((b) => b.getAttribute('data-tab-btn'));
  const visible = panels.filter((p) => !p.hidden && getComputedStyle(p).display !== 'none').map((p) => p.getAttribute('data-tab'));
  const panel = document.querySelector('section[data-tab="' + id + '"]');
  const ctl = document.querySelector('[data-controls="' + id + '"]');
  return { selected, visible, filled: panel ? panel.childElementCount : 0, ctlVisible: ctl ? !ctl.hidden : false,
    stateTab: window.__PLAYTEST_LAB__.getState().tab, tabindex: (document.querySelector('[data-tab-btn="' + id + '"]') || {}).tabIndex };
}"""

_JS_CHARTS = """() => {
  const C = window.LabCharts;
  const host = document.createElement('div');
  host.id = '__selftest_charts';
  host.style.width = '640px';
  document.querySelector('section[data-tab]:not([hidden])').appendChild(host);
  const specs = {
    stackedBar: { rows: [{ label: 'G', segments: [{ label: 'art', value: 1.52, token: 'art' }, { label: 'play', value: 1.2, token: 'play' }, { label: 'tech', value: 1.34, token: 'tech' }] }], max: 5 },
    waterfall: { start: 3.79, steps: [{ label: 'I01', delta: 0.12 }, { label: 'I02', delta: 0.2, capped: true }, { label: 'I03', delta: 0.11 }], threshold: 4.0 },
    wilsonBand: { rows: [{ label: 'mid', k: 3, n: 6 }, { label: 'pro', k: 6, n: 6 }, { label: 'none', k: 0, n: 0 }], band: [0.05, 0.25] },
    slope: { rows: [{ label: 'D1', prev: 4.5, cur: 3.9 }, { label: 'D2', prev: 4.0, cur: 4.5 }] },
    gauge: { value: 4.51, threshold: 4.5, ceiling: 4.51, label: 'S2' },
    heatmap: { points: [{ x: 20, y: 40 }, { x: 22, y: 41 }, { x: 300, y: 150 }], width: 320, height: 180, cols: 16, rows: 9 },
    radar: { axes: ['A1', 'A2', 'A3', 'A4', 'A5', 'A6'].map((k) => ({ key: k, label: k })), series: [{ label: 'c', token: 'art', values: { A1: 4, A2: 4.5, A3: 4, A4: 3.5, A5: 4, A6: 4 } }] },
    treemap: { items: [{ key: 'D11A', label: 'D11A', value: 30, group: 'art' }, { key: 'D12', label: 'D12', value: 10, group: 'uxtech' }, { key: 'D3', label: 'D3', value: 8, group: 'art' }] },
    matrixCell: { status: 'untested' }
  };
  const ok = {};
  for (const k of Object.keys(specs)) {
    const el = document.createElement('div');
    host.appendChild(el);
    const inst = C[k](el, specs[k], {});
    inst.update(specs[k]);
    ok[k] = !!(inst && typeof inst.update === 'function' && typeof inst.redraw === 'function' && el.querySelector('svg'));
  }
  const capped = Array.from(host.querySelectorAll('text')).some((t) => t.textContent.indexOf('+0') >= 0);
  const dashed = Array.from(host.querySelectorAll('line')).some((l) => l.getAttribute('stroke-dasharray'));
  return { ok, capped, dashed, track: host.querySelector('svg rect').getAttribute('fill') };
}"""

_JS_GAME = """() => {
  const out = {};
  const cv = document.createElement('canvas');
  cv.width = 960; cv.height = 540; cv.tabIndex = 0;
  document.querySelector('section[data-tab]:not([hidden])').appendChild(cv);
  const g = window.FireflyCorridor.create({ seed: 9 });
  g.input.attach(cv);
  cv.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', code: 'ArrowRight', bubbles: true, cancelable: true }));
  out.rejectedPlain = g.input.push({ type: 'keydown', key: 'ArrowLeft', code: 'ArrowLeft' }) === false;
  for (let i = 0; i < 30; i += 1) g.step();
  cv.dispatchEvent(new KeyboardEvent('keyup', { key: 'ArrowRight', code: 'ArrowRight', bubbles: true }));
  g.step();
  const m = g.metrics();
  out.processed = m.inputsProcessed;
  out.latency = m.inputLatencyFrames[0];
  const ctx = cv.getContext('2d');
  out.rendered = g.render(ctx, 3);
  out.smoothing = ctx.imageSmoothingEnabled === false;
  const data = ctx.getImageData(0, 0, 960, 540).data;
  const seen = new Set();
  for (let i = 0; i < data.length; i += 4 * 97) seen.add((data[i] << 16) | (data[i + 1] << 8) | data[i + 2]);
  out.colors = seen.size;
  const txt = JSON.parse(window.render_game_to_text());
  out.mode = txt.mode;
  out.moved = txt.player.x > 160;
  out.textKeys = ['mode', 'score', 'hp', 't', 'seed', 'entities', 'warnings'].every((k) => k in txt);
  const before = window.__GAME_STATE__.score;
  try { window.__GAME_STATE__ = { score: 999 }; } catch (e) { /* read-only */ }
  out.readOnly = window.__GAME_STATE__.score === before && Object.isFrozen(window.__GAME_STATE__);
  const r = window.Personas.runBatch({ tier: 'L0', personas: ['medium', 'touch-medium'], seed: 7 });
  out.runs = r.runs.length;
  out.runIds = r.runs.every((x) => /^[a-z-]+-[a-z]-\\d{2}$/.test(x.id));
  out.batchValid = r.invalid === false && !!r.summary;
  const c = window.Personas.runBatch({ tier: 'L0', personas: ['medium'], seed: 7, cheatDriver: true });
  out.cheatInvalid = c.invalid === true && c.summary === null && Object.keys(c.perPersona).length === 0;
  g.input.detach();
  cv.remove();
  window.FireflyCorridor.setActive(null);
  return out;
}"""


def _static_shell_checks(rep: ShellReport) -> None:
    for path in SHELL_SOURCES:
        if not path.is_file():
            rep.check(False, f"missing required lab source: {path.name}")
            continue
        text = path.read_text(encoding="utf-8")
        rep.check('type="module"' not in text, f"{path.name}: contains type=\"module\"")
        rep.check(re.search(r"\bfetch\s*\(", text) is None, f"{path.name}: calls fetch()")
        rep.check("XMLHttpRequest" not in text, f"{path.name}: uses XMLHttpRequest")
    for fname, limit in SIZE_LIMITS.items():
        fpath = ROOT / "demo" / "engine" / fname
        if not fpath.is_file():
            rep.check(False, f"size check missing {fname}")
        else:
            sz = fpath.stat().st_size
            rep.check(sz <= limit, f"{fname} size {sz} > {limit} bytes")
    html = LAB_PATH.read_text(encoding="utf-8")
    rep.check(re.search(r"<script[^>]+src=\"https?:", html) is None, "lab html loads a remote script")
    rep.check(re.search(r"<link[^>]+rel=\"stylesheet\"", html) is None, "lab html loads an external stylesheet")
    rep.check(re.search(r"<img[^>]+src=\"https?:", html) is None, "lab html loads a remote image")
    rep.check(re.search(r"@import|url\(\s*['\"]?https?:", html) is None, "lab html css pulls a remote resource")


def _check_tokens(page: Page, rep: ShellReport) -> None:
    tokens = page.evaluate(_JS_TOKENS, TEXT_TOKENS + GRAPHIC_TOKENS + SURFACE_TOKENS)
    surfaces = {n: _parse_rgba(tokens[n])[:3] for n in SURFACE_TOKENS}
    worst_text, worst_graphic = 99.0, 99.0
    pairs = 0
    for fg in TEXT_TOKENS:
        c = _parse_rgba(tokens[fg])[:3]
        for bg, bc in surfaces.items():
            ratio = _contrast(c, bc)
            pairs += 1
            worst_text = min(worst_text, ratio)
            rep.check(ratio >= TEXT_MIN, f"text token {fg} on {bg}: {ratio:.2f} < {TEXT_MIN}")
    for fg in GRAPHIC_TOKENS:
        c = _parse_rgba(tokens[fg])[:3]
        for bg, bc in surfaces.items():
            ratio = _contrast(c, bc)
            worst_graphic = min(worst_graphic, ratio)
            rep.check(ratio >= GRAPHIC_MIN, f"graphic token {fg} on {bg}: {ratio:.2f} < {GRAPHIC_MIN}")
    body = page.evaluate("() => [getComputedStyle(document.body).color, getComputedStyle(document.body).backgroundColor]")
    body_ratio = _contrast(_parse_rgba(body[0])[:3], _parse_rgba(body[1])[:3])
    rep.check(body_ratio >= TEXT_MIN, f"body text contrast {body_ratio:.2f} < {TEXT_MIN}")
    rep.notes["text_pairs"] = pairs
    rep.notes["min_text"] = round(worst_text, 2)
    rep.notes["min_graphic"] = round(worst_graphic, 2)


def _effective_fill(layers: Sequence[str]) -> Tuple[float, float, float]:
    """Composite background layers from the element up to the root (first opaque layer wins)."""
    stack: List[Tuple[float, float, float, float]] = []
    for raw in layers:
        c = _parse_rgba(raw)
        if c[3] <= 0:
            continue
        stack.append(c)
        if c[3] >= 1:
            break
    if not stack:
        return (255.0, 255.0, 255.0)
    base: Tuple[float, float, float] = stack[-1][:3]
    for c in reversed(stack[:-1]):
        base = _over(c, base)
    return base


def _check_badges(page: Page, rep: ShellReport) -> None:
    data = page.evaluate(_JS_BADGES, STATUS_KEYS)
    lums: Dict[str, float] = {}
    min_text = 99.0
    for k in STATUS_KEYS:
        b = data.get(k)
        if not rep.check(b is not None, f"badge legend {k} missing"):
            continue
        rep.check(b["status"] == k, f"badge {k}: data-status={b['status']}")
        rep.check(b["hasIcon"], f"badge {k}: no icon")
        rep.check(b["text"] == STATUS_LABELS[k], f"badge {k}: label {b['text']!r}")
        fill = _effective_fill(b["layers"])
        ink = _parse_rgba(b["color"])
        ink_rgb = _over(ink, fill)
        ratio = _contrast(ink_rgb, fill)
        min_text = min(min_text, ratio)
        rep.check(ratio >= TEXT_MIN, f"badge {k}: text contrast {ratio:.2f} < {TEXT_MIN}")
        if k == "untested":
            rep.check("repeating-linear-gradient" in b["image"], "badge untested: 45deg hatch missing")
            stripe = _over(_parse_rgba(b["hatch"]), fill)
            sr = _contrast(ink_rgb, stripe)
            min_text = min(min_text, sr)
            rep.check(sr >= TEXT_MIN, f"badge untested: text on hatch stripe {sr:.2f} < {TEXT_MIN}")
        if k == "not_applicable":
            rep.check(b["borderStyle"] == "dashed", "badge not_applicable: border is not dashed")
        lums[k] = _rel_luminance(fill)
    if len(lums) == len(STATUS_KEYS):
        ordered = sorted(lums.values())
        gap = min(b - a for a, b in zip(ordered, ordered[1:]))
        rep.notes["min_lum_gap"] = round(gap, 4)
        rep.notes["lums"] = {k: round(v, 3) for k, v in lums.items()}
        rep.check(gap >= LUM_GAP_MIN, f"badge fill luminance gap {gap:.4f} < {LUM_GAP_MIN} ({rep.notes['lums']})")
    rep.notes["min_badge_text"] = round(min_text, 2)


def _check_pills(page: Page, rep: ShellReport, platform: str) -> None:
    pills = page.evaluate(_JS_PILLS, PLATFORM_KEYS)
    for p in pills:
        if not rep.check(p is not None, "gate pill missing"):
            continue
        k = p["key"]
        rep.check(p["status"] in STATUS_KEYS, f"gate-{k}: data-status {p['status']!r}")
        rep.check(p["icon"], f"gate-{k}: no status icon")
        rep.check(p["label"] == STATUS_LABELS.get(p["status"], ""), f"gate-{k}: label {p['label']!r}")
        rep.check(p["pressed"] == ("true" if k == platform else "false"), f"gate-{k}: aria-pressed {p['pressed']}")
        fill = _effective_fill([p["bg"], p["panel"], p["card"]])
        ratio = _contrast(_over(_parse_rgba(p["color"]), fill), fill)
        rep.check(ratio >= TEXT_MIN, f"gate-{k} ({p['status']}): text contrast {ratio:.2f} < {TEXT_MIN}")


def _check_tabs(page: Page, rep: ShellReport) -> None:
    lab = "window.__PLAYTEST_LAB__"
    api_ok = 0
    for tid in TAB_IDS:
        page.evaluate(f"(id) => {lab}.setTab(id)", tid)
        st = page.evaluate(_JS_TAB_STATE, tid)
        good = (st["selected"] == [tid] and st["visible"] == [tid] and st["filled"] > 0 and st["ctlVisible"]
                and st["stateTab"] == tid and st["tabindex"] == 0)
        rep.check(good, f"setTab({tid}) state {st}")
        api_ok += 1 if good else 0
    page.evaluate("() => { if (document.activeElement) document.activeElement.blur(); }")
    key_ok = 0
    for i, tid in enumerate(TAB_IDS, start=1):
        page.keyboard.press(str(i))
        st = page.evaluate(_JS_TAB_STATE, tid)
        good = st["selected"] == [tid] and st["visible"] == [tid]
        rep.check(good, f"key {i} -> {tid}: {st['selected']} / {st['visible']}")
        key_ok += 1 if good else 0
    page.focus("#ctl-seed")
    page.keyboard.press("3")
    rep.check(page.evaluate(f"() => {lab}.getState().tab") == TAB_IDS[-1], "digit typed in seed input switched tabs")
    page.evaluate("() => { const s = document.querySelector('#ctl-seed'); s.value = String(window.__PLAYTEST_LAB__.getState().seed); s.blur(); }")
    page.keyboard.press("Tab")
    page.focus('[data-tab-btn="ladder"]')
    page.keyboard.press("ArrowRight")
    focused = page.evaluate("() => document.activeElement && document.activeElement.getAttribute('data-tab-btn')")
    rep.check(focused == "art" and page.evaluate(f"() => {lab}.getState().tab") == "art", f"ArrowRight in tablist -> {focused}")
    ring = page.evaluate("() => { const cs = getComputedStyle(document.activeElement); return [cs.outlineStyle, parseFloat(cs.outlineWidth)]; }")
    rep.check(ring[0] != "none" and ring[1] >= 2, f"focus ring not visible: {ring}")
    rep.notes["tabs_api"] = api_ok
    rep.notes["tabs_keys"] = key_ok


def run_shell_theme(browser: Browser, theme: str) -> ShellReport:
    rep = ShellReport(theme)
    _static_shell_checks(rep)
    context = browser.new_context(viewport={"width": 1440, "height": 900}, color_scheme=theme, device_scale_factor=1)
    try:
        page = context.new_page()
        external_urls = block_network(page)
        errors = collect_errors(page)
        base = LAB_PATH.resolve().as_uri()
        lab = "window.__PLAYTEST_LAB__"

        # 1) live mode: clock advances on rAF
        page.goto(f"{base}?theme={theme}", wait_until="load")
        page.wait_for_function(f"() => {lab} && {lab}.ready === true", timeout=15000)
        f0 = page.evaluate(f"() => {lab}.getState().frame")
        try:
            page.wait_for_function(f"(f0) => {lab}.getState().frame >= f0 + 6", arg=f0, timeout=5000)
        except Exception:  # noqa: BLE001 - reported as a check failure below
            pass
        f1 = page.evaluate(f"() => {lab}.getState().frame")
        rep.check(f1 >= f0 + 6, f"live clock did not advance within 5s ({f0} -> {f1})")
        rep.check(not page.evaluate("() => document.documentElement.classList.contains('rec')"), "rec class set without record=1")

        # 2) record mode + URL params
        page.goto(f"{base}?theme={theme}&record=1&tab=score&seed=4242&platform=steam_release", wait_until="load")
        page.wait_for_function(f"() => {lab} && {lab}.ready === true", timeout=15000)
        meta = page.evaluate(f"""() => ({{
            version: {lab}.version, rules: {lab}.rulesVersion, ready: {lab}.ready,
            fns: ['setTab','setTheme','applyPreset','setSeed','step','getState','setState','score','stateHash','renderNow']
                 .filter((k) => typeof {lab}[k] !== 'function'),
            ui: ['slider','seg','toggle','statusBadge','card','table','copyBox'].filter((k) => typeof window.LabUI[k] !== 'function'),
            state: ['get','set','subscribe'].filter((k) => typeof window.LabState[k] !== 'function'),
            reg: typeof window.PlaytestTabs.register === 'function',
            charts: ['stackedBar','waterfall','wilsonBand','slope','gauge','heatmap','radar','treemap','matrixCell']
                 .filter((k) => typeof window.LabCharts[k] !== 'function'),
            theme: document.documentElement.getAttribute('data-theme'),
            resolved: document.documentElement.getAttribute('data-resolved-theme'),
            rec: document.documentElement.classList.contains('rec'),
            recBadgeDisplay: getComputedStyle(document.querySelector('[data-test="rec-indicator"]')).display,
            wechatDefault: document.querySelector('[data-test="gate-wechat"]').getAttribute('data-status'),
            favicon: document.querySelector('link[rel="icon"]').getAttribute('href'),
            scripts: Array.from(document.querySelectorAll('script[src]')).map((s) => s.getAttribute('src')),
            modules: document.querySelectorAll('script[type="module"]').length,
            st: {lab}.getState(),
            untestedBadge: window.LabUI.statusBadge('untested').textContent,
            weighted: document.querySelector('[data-test="verdict-weighted"]').textContent.trim(),
            weightedValue: document.querySelector('[data-test="verdict-weighted"]').getAttribute('data-value'),
            reasons: document.querySelectorAll('[data-test="blocking-reasons"] li').length,
            cal: document.querySelector('[data-test="calibration-badge"]').textContent.trim(),
            cli: document.querySelector('[data-test="cli-command"]').textContent.trim(),
            brand: document.querySelector('.brand h1').textContent.trim(),
            rule: document.querySelector('[data-test="rules-badge"]').textContent.trim(),
            links: Array.from(document.querySelectorAll('.repo-nav a, .repo-link')).map((a) => a.getAttribute('href'))
        }})""")
        rep.check(meta["version"] == "1.0.0" and meta["rules"] == "1.2" and meta["ready"] is True,
                  f"hook meta {meta['version']} / {meta['rules']} / {meta['ready']}")
        rep.check(not meta["fns"], f"__PLAYTEST_LAB__ missing {meta['fns']}")
        rep.check(not meta["ui"], f"LabUI missing {meta['ui']}")
        rep.check(not meta["state"], f"LabState missing {meta['state']}")
        rep.check(meta["reg"], "PlaytestTabs.register missing")
        rep.check(not meta["charts"], f"LabCharts missing {meta['charts']}")
        rep.check(meta["theme"] == theme and meta["resolved"] == theme, f"theme attr {meta['theme']} / {meta['resolved']}")
        rep.check(meta["rec"], "record=1 did not set html.rec")
        rep.check(meta["recBadgeDisplay"] == "none", f"record=1 red badge still visible: display={meta['recBadgeDisplay']!r}")
        rep.check(meta["wechatDefault"] == "untested", f"default gate-wechat should be untested (not pass): {meta['wechatDefault']!r}")
        rep.check(meta["favicon"] == _index_favicon(), "favicon differs from index.html")
        tail = meta["scripts"][len(SCRIPT_ORDER):]
        rep.check(meta["scripts"][:len(SCRIPT_ORDER)] == SCRIPT_ORDER and tail == TAB_SCRIPT_ORDER[:len(tail)],
                  f"script order {meta['scripts']}")
        rep.check(meta["modules"] == 0, "module scripts present")
        st = meta["st"]
        rep.check(st["tab"] == "score" and st["seed"] == 4242 and st["platform"] == "steam_release" and st["record"] is True,
                  f"URL params not applied: {st['tab']} {st['seed']} {st['platform']} {st['record']}")
        rep.check(meta["untestedBadge"] == STATUS_LABELS["untested"], f"untested badge text {meta['untestedBadge']!r}")
        rep.check(re.fullmatch(r"\d\.\d\d", meta["weighted"]) is not None or meta["weighted"] == STATUS_LABELS["untested"],
                  f"verdict-weighted text {meta['weighted']!r}")
        rep.check(meta["reasons"] >= 1, "blocking reasons list empty")
        rep.check(bool(meta["cal"]), "calibration badge empty")
        rep.check(meta["cli"].startswith("python -B tools/playtest_eval_cli.py gate "), f"cli command {meta['cli']!r}")
        rep.check("art-first-steam-release.yaml" in meta["cli"], "cli command ignores the selected platform")
        rep.check(meta["brand"] == "游戏试玩评测实验室", f"brand {meta['brand']!r}")
        rep.check(meta["rule"] == "指南 v1.6 · 规则 v1.2 方案 A", f"rules badge {meta['rule']!r}")
        expected_links = [
            "https://chaojijunquan.github.io/game-hit-feel-guide/", "https://chaojijunquan.github.io/game-ui-guide/",
            "https://chaojijunquan.github.io/game-dev-guide/", "playtest-lab.html",
            "https://github.com/chaojijunquan/game-playtest-guide",
        ]
        rep.check(meta["links"] == expected_links, f"top bar links {meta['links']}")

        # verdict equals a direct score() of the same payload
        direct = page.evaluate(f"() => {{ const r = {lab}.score({lab}.getState().payload); return [r.weighted.total_display, r.gates.steam_release.status]; }}")
        rep.check(str(direct[0]) == str(meta["weightedValue"]) or (direct[0] is None and meta["weightedValue"] == ""),
                  f"verdict {meta['weightedValue']} != score() {direct[0]}")
        _check_pills(page, rep, "steam_release")

        # determinism hooks
        hashes = page.evaluate(f"""() => {{
            const L = {lab};
            const h1 = L.stateHash(), h2 = L.stateHash();
            const s0 = L.getState().seed;
            L.setSeed(s0 + 1); const h3 = L.stateHash();
            L.setSeed(s0); const h4 = L.stateHash();
            const f0 = L.getState().frame; L.step(5); const f1 = L.getState().frame;
            const h5 = L.stateHash();
            return {{ h1, h2, h3, h4, h5, f0, f1, pre: L.applyPreset('default'), bad: L.applyPreset('no-such-preset') }};
        }}""")
        rep.check(re.fullmatch(r"[0-9a-f]{8}", hashes["h1"]) is not None, f"stateHash format {hashes['h1']}")
        rep.check(hashes["h1"] == hashes["h2"] == hashes["h4"] and hashes["h3"] != hashes["h1"], f"stateHash not stable {hashes}")
        rep.check(hashes["f1"] == hashes["f0"] + 5 and hashes["h5"] != hashes["h4"], f"step(5) frames {hashes['f0']} -> {hashes['f1']}")
        rep.check(hashes["pre"] is True and hashes["bad"] is False, f"applyPreset results {hashes['pre']} / {hashes['bad']}")

        g1 = json.loads((FIXTURES_DIR / "G1.json").read_text(encoding="utf-8"))
        g1_res = page.evaluate(f"(p) => {{ const r = {lab}.score(p); return [r.weighted.total_display, r.gates.poki.status]; }}", g1)
        rep.check(abs(float(g1_res[0]) - 4.2) < 1e-9 and g1_res[1] == "fail", f"score(G1) {g1_res}")

        _check_tabs(page, rep)
        _check_tokens(page, rep)
        _check_badges(page, rep)

        # charts render and follow theme switches
        charts = page.evaluate(_JS_CHARTS)
        failed = [k for k, v in charts["ok"].items() if not v]
        rep.check(not failed, f"charts failed to render: {failed}")
        rep.check(charts["capped"], "waterfall lacks the capped +0 segment label")
        rep.check(charts["dashed"], "gauge lacks the dashed ceiling line")
        other = "light" if theme == "dark" else "dark"
        page.evaluate(f"(t) => {lab}.setTheme(t)", other)
        flipped = page.evaluate("() => [document.documentElement.getAttribute('data-theme'), document.querySelector('#__selftest_charts svg rect').getAttribute('fill')]")
        rep.check(flipped[0] == other, f"setTheme({other}) attr {flipped[0]}")
        rep.check(flipped[1] != charts["track"], "charts did not redraw after theme switch")
        page.evaluate(f"() => {lab}.setTheme('system')")
        sys_theme = page.evaluate("() => [document.documentElement.hasAttribute('data-theme'), document.documentElement.getAttribute('data-resolved-theme')]")
        rep.check(sys_theme == [False, theme], f"system theme resolution {sys_theme}")
        sys_tokens = page.evaluate(_JS_TOKENS, ["--bg"])
        expect_bg = (12.0, 14.0, 26.0) if theme == "dark" else (246.0, 247.0, 251.0)
        rep.check(_parse_rgba(sys_tokens["--bg"])[:3] == expect_bg, f"system theme --bg {sys_tokens['--bg']}")
        page.evaluate(f"(t) => {lab}.setTheme(t)", theme)
        back = page.evaluate("() => document.querySelector('#__selftest_charts svg rect').getAttribute('fill')")
        rep.check(back == charts["track"], "charts did not redraw back to the original theme")
        page.evaluate("() => document.querySelector('#__selftest_charts').remove()")
        rep.notes["charts"] = sum(1 for v in charts["ok"].values() if v)

        # sample game + personas smoke (real DOM events, read-only probes)
        game = page.evaluate(_JS_GAME)
        rep.check(game["rejectedPlain"], "game input accepted a non-DOM event object in the browser")
        rep.check(game["processed"] >= 1 and game["latency"] == 1, f"game input latency {game['processed']} / {game['latency']}")
        rep.check(game["rendered"] and game["smoothing"] and game["colors"] >= 8, f"game render {game}")
        rep.check(game["mode"] == "play" and game["moved"] and game["textKeys"], f"render_game_to_text {game}")
        rep.check(game["readOnly"], "__GAME_STATE__ is writable")
        rep.check(game["runs"] >= 4 and game["runIds"] and game["batchValid"], f"personas batch {game}")
        rep.check(game["cheatInvalid"], "cheat driver batch was not invalidated")

        # responsive: no horizontal page scroll
        widths = []
        for w in (390, 1100, 1440):
            page.set_viewport_size({"width": w, "height": 900})
            page.wait_for_timeout(50)
            sw = page.evaluate("() => [document.documentElement.scrollWidth, window.innerWidth, getComputedStyle(document.querySelector('[data-test=\"verdict-mini\"]')).display]")
            widths.append(sw)
            rep.check(sw[0] <= sw[1], f"horizontal scroll at {w}px: scrollWidth {sw[0]} > {sw[1]}")
            if w == 390:
                rep.check(sw[2] != "none", "bottom verdict summary hidden at 390px")
            else:
                rep.check(sw[2] == "none", f"bottom verdict summary shown at {w}px")

        page.wait_for_timeout(50)
        rep.check(not external_urls, f"{len(external_urls)} external request(s): {external_urls}")
        rep.check(not errors, f"{len(errors)} browser error(s): {errors}")
        rep.notes["external"] = len(external_urls)
        rep.notes["errors"] = len(errors)
    finally:
        context.close()
    return rep


def run_shell(browser: Browser, themes: Sequence[str]) -> int:
    code = 0
    for theme in themes:
        rep = run_shell_theme(browser, theme)
        n = rep.notes
        if rep.failures:
            code = 1
            for f in rep.failures:
                print(f"[FAIL] shell theme={theme}: {f}", file=sys.stderr)
            continue
        print(
            f"[PASS] shell theme={theme}: tabs {n.get('tabs_api')}/9 api + {n.get('tabs_keys')}/9 keys, "
            f"{n.get('text_pairs')} text pairs >= {TEXT_MIN} (min {n.get('min_text')}), graphic min {n.get('min_graphic')}, "
            f"badges 5/5 (text min {n.get('min_badge_text')}, lum gap min {n.get('min_lum_gap')}), "
            f"charts {n.get('charts')}/9, game+personas ok, "
            f"{n.get('external')} external requests, {n.get('errors')} console errors"
        )
    return code


# ---------------------------------------------------------------------------
# --tab score / --tab arena: tab modules mounted into the shell
# ---------------------------------------------------------------------------

LAB = "window.__PLAYTEST_LAB__"
SCORE_CLI = "python -B tools/playtest_eval_cli.py gate metrics.json merged.json gate.json --config configs/art-first.yaml"
ROW_IDS = ["weighted_score", "d11a_min", "d11a_subanchors", "d3_min", "gameplay_group_min", "all_dims_min", "d12_d2",
           "dimension_targets", "normal_load_errors", "platform_extra", "veto", "active_blockers", "core_dims_tested"]
TAB_SOURCES = {name: ROOT / "demo" / "engine" / f"tab_{name}.js" for name in ("score", "arena", "ladder", "art", "findings", "delta", "steam", "human")}

_JS_VERDICT = """() => {
  const q = (s) => document.querySelector(s);
  const gates = {};
  document.querySelectorAll('[data-test^="gate-"]').forEach((g) => { gates[g.getAttribute('data-gate')] = g.getAttribute('data-status'); });
  const st = window.__PLAYTEST_LAB__.getState();
  const r = window.__PLAYTEST_LAB__.score(st.payload);
  const direct = {};
  Object.keys(r.gates).forEach((k) => { direct[k] = r.gates[k].status; });
  return { text: q('[data-test="verdict-weighted"]').textContent.trim(), gates, direct,
    directText: r.weighted.total_display === null ? null : r.weighted.total_display.toFixed(2), payload: st.payload };
}"""

_JS_MATRIX = """() => {
  const out = {};
  document.querySelectorAll('[data-test^="cell-"]').forEach((c) => { out[c.getAttribute('data-test').slice(5)] = c.getAttribute('data-status'); });
  return out;
}"""


def _open_lab(browser: Browser, theme: str, query: str, width: int = 1440) -> Tuple[Any, Page, List[str], List[str]]:
    context = browser.new_context(viewport={"width": width, "height": 900}, color_scheme=theme, device_scale_factor=1)
    page = context.new_page()
    external = block_network(page)
    errors = collect_errors(page)
    page.goto(f"{LAB_PATH.resolve().as_uri()}?theme={theme}&record=1&{query}", wait_until="load")
    page.wait_for_function(f"() => {LAB} && {LAB}.ready === true", timeout=15000)
    return context, page, external, errors


def _static_tab_checks(rep: ShellReport, tab: str) -> None:
    text = TAB_SOURCES[tab].read_text(encoding="utf-8")
    rep.check('type="module"' not in text and re.search(r"\bfetch\s*\(", text) is None and "XMLHttpRequest" not in text,
              f"tab_{tab}.js uses module / fetch / XHR")
    rep.check("console.error" not in text and "console.log" not in text, f"tab_{tab}.js writes to the console")
    rep.check(re.search(r"Math\.random|Date\.now|new Date\(", text) is None, f"tab_{tab}.js uses a nondeterministic source")


def _no_hscroll(page: Page, rep: ShellReport, widths: Sequence[int]) -> None:
    for w in widths:
        page.set_viewport_size({"width": w, "height": 900})
        page.wait_for_timeout(60)
        sw = page.evaluate("() => [document.documentElement.scrollWidth, window.innerWidth]")
        rep.check(sw[0] <= sw[1], f"horizontal scroll at {w}px: scrollWidth {sw[0]} > {sw[1]}")
    page.set_viewport_size({"width": 1440, "height": 900})
    page.wait_for_timeout(60)


def _verdict_matches(rep: ShellReport, v: Dict[str, Any], label: str) -> None:
    expect = v["directText"] if v["directText"] is not None else STATUS_LABELS["untested"]
    rep.check(v["text"] == expect, f"{label}: verdict {v['text']!r} != score(payload) {expect!r}")
    rep.check(v["gates"] == v["direct"], f"{label}: gate pills {v['gates']} != score(payload) {v['direct']}")


_JS_TBL_OVER = """() => Array.from(document.querySelectorAll('section[data-tab]:not([hidden]) .tbl-wrap, [data-controls]:not([hidden]) .tbl-wrap'))
  .filter((w) => w.offsetParent !== null && w.scrollWidth > w.clientWidth + 1)
  .map((w) => [(w.querySelector('table') || w).getAttribute('data-test') || w.getAttribute('data-test') || '?', w.scrollWidth, w.clientWidth])"""

_JS_MATRIX_FIT = """() => { const t = document.querySelector('[data-test="score-matrix"]'); const w = t.closest('.tbl-wrap');
  return [t.scrollWidth, w.clientWidth, Array.from(t.querySelectorAll('thead th button')).map((b) => b.textContent.trim())]; }"""

_JS_TEXT_HITS = """(sel) => { const svg = document.querySelector(sel); if (!svg) return [-1, 0];
  const rs = Array.from(svg.querySelectorAll('text')).map((t) => t.getBoundingClientRect()).filter((r) => r.width > 0 && r.height > 0);
  let hits = 0; for (let i = 0; i < rs.length; i += 1) for (let j = i + 1; j < rs.length; j += 1) {
    const a = rs[i], b = rs[j]; const ox = Math.min(a.right, b.right) - Math.max(a.left, b.left), oy = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
    if (ox > 0.5 && oy > 0.5) hits += 1; }
  return [hits, rs.length]; }"""

_JS_CELL_LINES = """(sels) => { let worst = 0, cells = 0; sels.forEach((sel) => document.querySelectorAll(sel + ' td, ' + sel + ' th').forEach((c) => {
  const rg = document.createRange(); rg.selectNodeContents(c); const tops = new Set();
  Array.from(rg.getClientRects()).forEach((r) => { if (r.width > 1 && r.height > 1) tops.add(Math.round(r.top / 6)); });
  cells += 1; worst = Math.max(worst, tops.size); })); return [cells, worst]; }"""


def _fill_contrast_pairs(page: Page, sel: str) -> List[Tuple[str, str]]:
    return page.evaluate("""(sel) => { const out = []; document.querySelectorAll(sel + ' g').forEach((g) => {
        const r = g.querySelector('rect'), t = g.querySelector('text'); if (r && t) out.push([r.getAttribute('fill'), t.getAttribute('fill')]); }); return out; }""", sel)


_JS_WF_CLEAR = """() => {
  const svg = document.querySelector('[data-test="path-waterfall"] svg');
  if (!svg) return { ok: false, reason: 'missing svg' };
  const ts = Array.from(svg.querySelectorAll('text')).map((t) => ({ txt: t.textContent, wf: t.getAttribute('data-wf') || '', r: t.getBoundingClientRect() }));
  const hits = [];
  for (let i = 0; i < ts.length; i += 1) {
    for (let j = i + 1; j < ts.length; j += 1) {
      const a = ts[i].r, b = ts[j].r;
      if (a.width > 0 && b.width > 0 && a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top) {
        hits.push([ts[i].txt, ts[j].txt]);
      }
    }
  }
  const ln = svg.querySelector('line[data-wf="threshold"]');
  const close = [];
  if (ln) {
    const lr = ln.getBoundingClientRect();
    const ly = (lr.top + lr.bottom) / 2;
    ts.filter((t) => t.wf === 'val').forEach((t) => {
      const gap = t.r.bottom <= ly ? ly - t.r.bottom : (t.r.top >= ly ? t.r.top - ly : -1);
      if (gap < 8 - 0.5) close.push([t.txt, Math.round(gap * 10) / 10]);
    });
  }
  return { ok: hits.length === 0 && close.length === 0, hits, close, count: ts.length };
}"""


def run_score_theme(browser: Browser, theme: str) -> ShellReport:
    rep = ShellReport(theme)
    _static_tab_checks(rep, "score")
    context, page, external, errors = _open_lab(browser, theme, "tab=score")
    try:
        mounted = page.evaluate("""() => { const s = document.querySelector('section[data-tab="score"]');
            return [s.hasAttribute('data-placeholder'), !!s.querySelector('[data-test="score-matrix"]'),
                    document.querySelectorAll('[data-test^="cell-"]').length,
                    document.querySelectorAll('[data-test="score-dims"] input[type="range"]').length,
                    !!document.querySelector('[data-controls="score"] [data-test="score-calibrated"]')]; }""")
        rep.check(mounted == [False, True, 91, 13, True], f"score tab not mounted as expected: {mounted}")
        cells = page.evaluate(_JS_MATRIX)
        expected_cells = {f"{pk}-{row}" for pk in PLATFORM_KEYS for row in ROW_IDS}
        rep.check(set(cells) == expected_cells, f"matrix cell ids differ: {sorted(set(cells) ^ expected_cells)[:6]}")
        rep.check(all(v in STATUS_KEYS for v in cells.values()), "matrix cell with invalid data-status")
        default_v = page.evaluate(_JS_VERDICT)
        rep.check(default_v["gates"].get("wechat") == "untested", f"default gate-wechat {default_v['gates'].get('wechat')!r} != 'untested'")
        rep.check(cells.get("poki-veto") == "untested", f"default cell-poki-veto {cells.get('poki-veto')!r} != 'untested'")
        rep.check(cells.get("internal-veto") == "warning", f"default cell-internal-veto {cells.get('internal-veto')!r} != 'warning'")

        presets = [
            ("poki-art-floor", "4.20", {"poki": "fail"}, {"poki-weighted_score": "pass", "poki-d11a_min": "fail", "poki-d11a_subanchors": "fail"}),
            ("steam-bot-ceiling", "4.51", {"steam_release": "fail"}, {"steam_release-d11a_min": "fail", "steam_release-weighted_score": "pass"}),
            ("steam-human-unlock", "5.00", {"steam_release": "untested"}, {"steam_release-weighted_score": "pass"}),
            ("card-rpg-renorm", "4.06", {"internal": "pass"}, {"internal-weighted_score": "pass"}),
            ("mvp-ugly-art", "3.68", {"internal": "fail"}, {"internal-d11a_min": "fail"}),
        ]
        for pid, text, gates, cell_expect in presets:
            ok = page.evaluate(f"(id) => {LAB}.applyPreset(id)", pid)
            v = page.evaluate(_JS_VERDICT)
            rep.check(ok is True, f"applyPreset({pid}) returned {ok}")
            rep.check(v["text"] == text, f"{pid}: verdict-weighted {v['text']!r} != {text}")
            for pk, st in gates.items():
                rep.check(v["gates"].get(pk) == st, f"{pid}: gate-{pk} {v['gates'].get(pk)} != {st}")
            _verdict_matches(rep, v, pid)
            cells = page.evaluate(_JS_MATRIX)
            for key, st in cell_expect.items():
                rep.check(cells.get(key) == st, f"{pid}: cell-{key} {cells.get(key)} != {st}")
            for pk in PLATFORM_KEYS:
                col = [cells[f"{pk}-{row}"] for row in ROW_IDS]
                if v["direct"][pk] == "fail":
                    rep.check("fail" in col, f"{pid}: gate {pk} fails but no matrix cell fails")
                if v["direct"][pk] == "pass":
                    rep.check("fail" not in col and "untested" not in col, f"{pid}: gate {pk} passes but matrix shows {col}")
            total = page.evaluate("() => document.querySelector('[data-test=\"score-total\"]').textContent.trim()")
            rep.check(total == text, f"{pid}: stage total {total!r} != {text}")

        page.evaluate(f"() => {LAB}.applyPreset('card-rpg-renorm')")
        na = page.evaluate("() => [document.querySelector('[data-test=\"dim-D4-na\"]').getAttribute('aria-checked'), document.querySelector('[data-test=\"dim-D4-eff\"]').textContent.trim()]")
        rep.check(na == ["true", STATUS_LABELS["not_applicable"]], f"card-rpg-renorm D4 not-applicable view {na}")

        page.evaluate(f"() => {LAB}.applyPreset('poki-art-floor')")
        charts = page.evaluate("""() => [!!document.querySelector('[data-test="score-gauge"] svg line[stroke-dasharray]'),
            !!document.querySelector('[data-test="score-treemap"] svg rect'), !!document.querySelector('[data-test="score-stack"] svg rect'),
            document.querySelector('[data-test="score-legacy"]').textContent.trim(),
            document.querySelector('[data-test="score-cli"]').textContent.trim()]""")
        rep.check(charts[0] and charts[1] and charts[2], f"score charts missing (gauge ceiling / treemap / stack): {charts[:3]}")
        rep.check(charts[3] == "4.46", f"legacy 12-dim average {charts[3]!r} != 4.46")
        rep.check(charts[4].startswith(SCORE_CLI), f"score CLI {charts[4]!r}")
        page.click('[data-test="cell-poki-d11a_subanchors"]')
        detail = page.inner_text('[data-test="score-cell-detail"]')
        rep.check("A6" in detail and "0.50" in detail, f"cell detail lacks the A6 gap: {detail[:120]!r}")

        page.evaluate(f"() => {LAB}.applyPreset('mvp-ugly-art')")
        bare_cal = page.evaluate("""() => { const p = JSON.parse(JSON.stringify(window.__PLAYTEST_LAB__.getState().payload));
            p.dims = {}; Object.keys(PLAYTEST_RULES.scheme_a_weights).forEach((k) => { p.dims[k] = { score: 5, evidence: 'E3' }; });
            p.platform = 'steam_release'; p.round = 'r2'; p.calibration = true; p.calibrated = true; delete p.steam_evidence;
            const r = window.__PLAYTEST_LAB__.score(p);
            return [r.calibrated, r.calibration.valid, r.weighted.total_display, r.gate.status]; }""")
        rep.check(bare_cal == [False, False, 4.51, "fail"], f"bare boolean calibration unlocked subjective dims: {bare_cal}")
        page.click('[data-test="score-calibrated"]')
        cal = page.evaluate(f"""() => [{LAB}.getState().payload.calibrated,
            document.querySelector('[data-dim="D3"] label use').getAttribute('href'),
            document.querySelector('[data-test="calibration-badge"]').getAttribute('data-state')]""")
        rep.check(cal == [True, "#i-unlock", "calibrated"], f"calibration toggle {cal}")
        _verdict_matches(rep, page.evaluate(_JS_VERDICT), "after calibration toggle")
        page.evaluate("""() => { const i = document.querySelector('[data-test="dim-D2-score"]'); i.value = '3';
            i.dispatchEvent(new Event('input', { bubbles: true })); }""")
        d2 = page.evaluate(f"() => [{LAB}.getState().payload.dims.D2.score, document.querySelector('[data-test=\"dim-D2-eff\"]').textContent.trim()]")
        rep.check(d2 == [3, "3.00"], f"D2 slider did not flow into the payload: {d2}")
        _verdict_matches(rep, page.evaluate(_JS_VERDICT), "after D2 slider")
        page.click('[data-test="dim-D9-ev"] button[data-value="E0"]')
        d9 = page.evaluate(f"() => [{LAB}.getState().payload.dims.D9.evidence, document.querySelector('[data-test=\"dim-D9-eff\"]').textContent.trim()]")
        rep.check(d9 == ["E0", STATUS_LABELS["untested"]], f"D9 evidence E0 not shown as untested: {d9}")
        _verdict_matches(rep, page.evaluate(_JS_VERDICT), "after D9 -> E0")
        page.click('[data-test="score-vetoes"] summary')
        page.click('[data-test="veto-external_requests"] button[data-value="hit"]')
        veto = page.evaluate(f"() => [{LAB}.getState().payload.veto, document.querySelector('[data-test=\"cell-poki-veto\"]').getAttribute('data-status')]")
        rep.check(veto == [{"external_requests": True}, "fail"], f"veto toggle {veto}")
        _verdict_matches(rep, page.evaluate(_JS_VERDICT), "after veto hit")
        bl_check = page.evaluate("""() => { const ol = document.querySelector('[data-test="blocking-reasons"]');
            const txt = ol ? ol.textContent : ''; const hi = Array.from(ol.querySelectorAll('.v-untested')).map((x) => x.textContent);
            return { hasUnderscore: txt.indexOf('_') >= 0, txt, hi }; }""")
        rep.check(not bl_check["hasUnderscore"], f"blocking reasons contain raw underscore key: {bl_check['txt']!r}")
        if "未测" in bl_check["txt"]:
            rep.check(bl_check["hi"] and all(x == "未测" for x in bl_check["hi"]), f"untested highlight does not cover full word: {bl_check['hi']}")

        for w in (1340, 1020):
            page.set_viewport_size({"width": w, "height": 900})
            page.wait_for_timeout(60)
            fit = page.evaluate(_JS_MATRIX_FIT)
            rep.check(fit[0] <= fit[1] + 1, f"matrix does not fit at {w}px: table {fit[0]} > wrap {fit[1]}")
            rep.check(fit[2] == ["\u5185\u90e8", "Poki", "iOS", "\u5fae\u4fe1\u4e0a\u67b6", "\u5fae\u4fe1\u4e70\u91cf", "S1", "S2"], f"matrix short heads {fit[2]}")
            rep.check(not page.evaluate(_JS_TBL_OVER), f"tables overflow at {w}px: {page.evaluate(_JS_TBL_OVER)}")
            ab_lines = page.evaluate("""() => { const th = Array.from(document.querySelectorAll('[data-test="score-matrix"] tbody th'))
                .find((x) => x.textContent.indexOf('活跃 P0') >= 0); if (!th) return 99;
                const rg = document.createRange(); rg.selectNodeContents(th); const tops = new Set();
                Array.from(rg.getClientRects()).forEach((r) => { if (r.width > 1 && r.height > 1) tops.add(Math.round(r.top / 6)); });
                return tops.size; }""")
            rep.check(ab_lines == 1, f"active_blockers row wraps to {ab_lines} lines at {w}px")
        legend = page.evaluate("() => Array.from(document.querySelectorAll('[data-test=\"matrix-legend\"] .badge')).map((b) => b.getAttribute('data-status'))")
        rep.check(legend == STATUS_KEYS, f"matrix legend {legend}")
        icon_only = page.evaluate("() => Array.from(document.querySelectorAll('[data-test^=\"cell-\"]')).every((c) => c.textContent.trim() === '' && c.querySelector('svg') && c.getAttribute('title'))")
        rep.check(icon_only, "matrix cells must be icon-only with a title")
        pairs = _fill_contrast_pairs(page, '[data-test="score-treemap"]') + _fill_contrast_pairs(page, '[data-test="score-stack"]')
        page_tokens = page.evaluate(_JS_TOKENS, ["--art", "--play", "--tech"])
        def _resolve(c: str) -> Tuple[float, float, float]:
            return _parse_rgba(c)[:3]
        low = [(a, b, round(_contrast(_resolve(a), _resolve(b)), 2)) for a, b in pairs if a and b and a.startswith(("#", "rgb")) and b.startswith(("#", "rgb")) and _contrast(_resolve(a), _resolve(b)) < TEXT_MIN]
        rep.check(not low, f"treemap / stack label contrast < 4.5: {low[:3]} ({page_tokens})")
        page.set_viewport_size({"width": 390, "height": 900})
        page.wait_for_timeout(60)
        narrow = page.evaluate("""() => { const t = document.querySelector('[data-test="score-matrix"]'); const w = t.closest('.tbl-wrap');
            const f = document.querySelector('.sc-fade'); const th = t.querySelector('tbody th');
            return [w.scrollWidth > w.clientWidth, getComputedStyle(th).position, getComputedStyle(f).display]; }""")
        rep.check(narrow == [True, "sticky", "block"], f"390px matrix scroll / sticky first column / fade hint {narrow}")
        _no_hscroll(page, rep, (390, 1100, 1440))
        page.wait_for_timeout(50)
        rep.check(not external, f"{len(external)} external request(s): {external}")
        rep.check(not errors, f"{len(errors)} browser error(s): {errors}")
        rep.notes.update({"external": len(external), "errors": len(errors), "cells": len(cells)})
    finally:
        context.close()
    return rep


_JS_ARENA = """() => {
  const f = Array.from(document.querySelectorAll('[data-test="arena-finding"]')).map((x) => ({ type: x.dataset.type, conf: x.dataset.confidence, sig: x.dataset.signal }));
  const inv = document.querySelector('[data-test="arena-invalid"]');
  return { findings: f, invalid: !!inv && !inv.hidden && getComputedStyle(inv).display !== 'none',
    importDisabled: document.querySelector('[data-test="arena-import"]').disabled,
    canvases: document.querySelectorAll('[data-test="arena-canvas"]').length,
    errorsCell: document.querySelectorAll('[data-test="arena-live-errors"]').length,
    probe: JSON.parse(window.render_game_to_text()) };
}"""


def run_arena_theme(browser: Browser, theme: str) -> ShellReport:
    rep = ShellReport(theme)
    _static_tab_checks(rep, "arena")
    context, page, external, errors = _open_lab(browser, theme, "tab=arena&seed=1205")
    try:
        first = page.evaluate("""() => { const s = document.querySelector('section[data-tab="arena"]');
            const c = document.querySelector('[data-test="arena-canvas"]');
            const ctx = c.getContext('2d'); const d = ctx.getImageData(0, 0, c.width, c.height).data; const seen = new Set();
            for (let i = 0; i < d.length; i += 4 * 211) seen.add((d[i] << 16) | (d[i + 1] << 8) | d[i + 2]);
            return [s.hasAttribute('data-placeholder'), c.width % 320 === 0 && c.height % 180 === 0, seen.size,
                    document.querySelectorAll('[data-test^="arena-inj-"]').length, document.querySelectorAll('[data-test^="arena-persona-"]').length,
                    !!document.querySelector('[data-test="arena-cheat"]')]; }""")
        rep.check(first[0] is False and first[1] and first[2] >= 6 and first[3:] == [5, 6, True], f"arena not mounted as expected: {first}")

        page.evaluate(f"() => {{ {LAB}.applyPreset('swallowed-input'); {LAB}.step(1200); }}")
        st = page.evaluate(_JS_ARENA)
        rep.check(any(f["type"] == "P1" and f["conf"] == "confirmed" and f["sig"] == "swallow" for f in st["findings"]),
                  f"swallowed-input: no confirmed P1 finding {st['findings']}")
        rep.check(st["probe"]["mode"] in ("play", "result", "title") and st["probe"]["frame"] > 0, f"probe not advancing {st['probe'].get('frame')}")

        page.evaluate(f"() => {{ {LAB}.applyPreset('clean-build'); {LAB}.step(600); }}")
        st = page.evaluate(_JS_ARENA)
        rep.check(not st["findings"], f"clean-build produced findings {st['findings']}")

        page.evaluate(f"() => {{ {LAB}.applyPreset('error-under-load'); {LAB}.step(1200); }}")
        st = page.evaluate(_JS_ARENA)
        rep.check(st["errorsCell"] >= 1 or any(f["sig"] == "errors" for f in st["findings"]), f"error-under-load not surfaced in UI {st}")
        rep.check(any(f["sig"] == "errors" and f["type"] == "B" for f in st["findings"]), f"error-under-load: no B finding {st['findings']}")

        page.evaluate(f"() => {LAB}.applyPreset('cheat-driver')")
        st = page.evaluate(_JS_ARENA)
        rep.check(st["invalid"] and st["importDisabled"], f"cheat-driver: banner {st['invalid']} / import disabled {st['importDisabled']}")
        page.evaluate(f"() => {LAB}.step(120)")
        st = page.evaluate(_JS_ARENA)
        rep.check(not st["findings"] and st["invalid"], "cheat-driver registered findings or lost the banner")

        page.evaluate(f"() => {LAB}.applyPreset('clean-build')")
        before = page.evaluate(_JS_VERDICT)["text"]
        page.click('[data-test="arena-import"]')
        imp = page.evaluate(f"""() => {{ const s = {LAB}.getState(); const d = s.payload.dims;
            return {{ dims: ['D1','D2','D4','D5','D12'].map((k) => [k, d[k].score, d[k].evidence, String(d[k].reason || '')]),
                     imported: s.tabs.arena && s.tabs.arena.imported, seq: document.querySelectorAll('[data-test^="arena-seq-"]').length,
                     wilson: !!document.querySelector('[data-test="arena-wilson"] svg'),
                     status: document.querySelector('[data-test="arena-import-status"]').textContent }}; }}""")
        rep.check(all(e == "E1" and "全景沙盘" in reason for _, _, e, reason in imp["dims"]), f"import did not write L0/E1 arena dims: {imp['dims']}")
        rep.check(bool(imp["imported"]) and imp["seq"] == 4 and imp["wilson"], f"import side effects {imp['imported']} / seq {imp['seq']} / wilson {imp['wilson']}")
        v = page.evaluate(_JS_VERDICT)
        _verdict_matches(rep, v, "after arena import")
        rep.notes["verdict_shift"] = f"{before}->{v['text']}"
        page.evaluate(f"() => {LAB}.setTab('score')")
        linked = page.evaluate("""() => ['D1','D2','D4','D5','D12'].map((k) => {
            const i = document.querySelector('[data-test="dim-' + k + '-score"]'); const ev = document.querySelector('[data-test="dim-' + k + '-ev"] button[aria-pressed="true"]');
            return [k, i ? Number(i.value) : null, ev ? ev.getAttribute('data-value') : null]; })""")
        want = [[k, float(s), e] for k, s, e, _ in imp["dims"]]
        rep.check([[k, float(s), e] for k, s, e in linked] == want, f"score tab not linked to import: {linked} vs {want}")
        _verdict_matches(rep, page.evaluate(_JS_VERDICT), "score tab after import")

        page.evaluate(f"() => {LAB}.setTab('arena')")
        page.click('[data-test="arena-view"] button[data-value="multi"]')
        page.evaluate(f"() => {LAB}.step(60)")
        rep.check(page.evaluate(_JS_ARENA)["canvases"] == 4, "multi view did not render 4 stages")
        page.click('[data-test="arena-view"] button[data-value="single"]')
        page.click('[data-test="arena-drive"] button[data-value="manual"]')
        page.focus('[data-test="arena-canvas"]')
        x0 = page.evaluate(_JS_ARENA)["probe"]["player"]["x"]
        page.keyboard.down("ArrowRight")
        page.evaluate(f"() => {LAB}.step(20)")
        page.keyboard.up("ArrowRight")
        x1 = page.evaluate(_JS_ARENA)["probe"]["player"]["x"]
        rep.check(x1 > x0, f"manual keyboard play did not move the player ({x0} -> {x1})")
        page.set_viewport_size({"width": 1340, "height": 900})
        page.goto(f"{LAB_PATH.resolve().as_uri()}?theme={theme}&record=1&tab=arena&seed=1205", wait_until="load")
        page.wait_for_function(f"() => {LAB} && {LAB}.ready === true", timeout=15000)
        cw = page.evaluate("() => document.querySelector('[data-test=\"arena-canvas\"]').getBoundingClientRect().width")
        rep.check(abs(cw - 640) < 0.5, f"arena canvas CSS width at 1340px is {cw}, expected 640")
        page.click('[data-test="arena-run-batch"]')
        rep.check(not page.evaluate(_JS_TBL_OVER), f"arena tables overflow at 1340px: {page.evaluate(_JS_TBL_OVER)}")
        page.set_viewport_size({"width": 390, "height": 900})
        page.wait_for_timeout(150)
        ticks = page.evaluate("() => Array.from(document.querySelectorAll('[data-test=\"arena-wilson\"] svg text')).map((t) => t.textContent).filter((x) => /^\\d+%$/.test(x))")
        rep.check(ticks == ["0%", "50%", "100%"], f"390px Wilson axis ticks {ticks}")
        _no_hscroll(page, rep, (390, 1440))
        page.wait_for_timeout(50)
        rep.check(not external, f"{len(external)} external request(s): {external}")
        rep.check(not errors, f"{len(errors)} browser error(s): {errors}")
        rep.notes.update({"external": len(external), "errors": len(errors)})
    finally:
        context.close()

    hashes = []
    for _ in range(2):
        ctx2, pg2, ext2, err2 = _open_lab(browser, theme, "tab=arena&seed=777")
        try:
            pg2.evaluate(f"() => {LAB}.step(300)")
            hashes.append((pg2.evaluate(f"() => {LAB}.stateHash()"), pg2.evaluate("() => JSON.parse(window.render_game_to_text()).frame")))
            rep.check(not ext2 and not err2, f"determinism run errors {ext2} {err2}")
        finally:
            ctx2.close()
    rep.check(hashes[0] == hashes[1] and hashes[0][1] > 0, f"record=1 same-seed stateHash differs: {hashes}")
    rep.notes["hash"] = hashes[0][0]
    return rep


_JS_PIXELS = """(sel) => {
  const c = document.querySelector(sel);
  if (!c) return null;
  const d = c.getContext('2d').getImageData(0, 0, c.width, c.height).data;
  const seen = new Set();
  let h = 0;
  for (let i = 0; i < d.length; i += 4 * 7) { const v = (d[i] << 16) | (d[i + 1] << 8) | d[i + 2]; seen.add(v); h = (Math.imul(h ^ v, 16777619)) >>> 0; }
  return [c.width, c.height, seen.size, h];
}"""

_JS_REDLINES = """() => Array.from({ length: 7 }, (_, i) => {
  const c = document.querySelector('[data-test="redline-' + (i + 1) + '"]');
  return c ? c.getAttribute('data-status') : null;
})"""


def _set_range(page: Page, selector: str, value: Any) -> None:
    page.evaluate("""([sel, v]) => { const i = document.querySelector(sel); i.value = String(v);
        i.dispatchEvent(new Event('input', { bubbles: true })); }""", [selector, value])


def run_ladder_theme(browser: Browser, theme: str) -> ShellReport:
    rep = ShellReport(theme)
    _static_tab_checks(rep, "ladder")
    rep.check("experience_defects" in TAB_SOURCES["ladder"].read_text(encoding="utf-8"), "tab_ladder.js does not read PLAYTEST_RULES.experience_defects")
    context, page, external, errors = _open_lab(browser, theme, "tab=ladder")
    try:
        base = page.evaluate("""() => { const s = document.querySelector('section[data-tab="ladder"]');
            return { ph: s.hasAttribute('data-placeholder'), banner: (document.querySelector('[data-test="ladder-banner"]') || {}).textContent || '',
              layers: Array.from(document.querySelectorAll('[data-test^="ladder-layer-"]')).map((x) => x.getAttribute('data-status')),
              inv: Array.from(document.querySelectorAll('[data-test^="ladder-inv-"]')).map((x) => x.getAttribute('data-status')),
              thr: document.querySelectorAll('[data-test="ladder-thresholds"] li').length,
              mark: (document.querySelector('[data-test="ladder-watermark"]') || {}).textContent || '',
              heat: !!document.querySelector('[data-test="ladder-heatmap"] svg') }; }""")
        rep.check(base["ph"] is False, "ladder tab still shows the placeholder")
        rep.check("全绿 ≠ 好玩" in base["banner"] and "未测 ≠ 通过" in base["banner"], f"anti-false-green banner {base['banner']!r}")
        rep.check(base["layers"] == ["pass", "pass", "untested"], f"default layer statuses {base['layers']}")
        rep.check(len(base["inv"]) == 11 and all(x == "pass" for x in base["inv"]), f"layer-1 invariants {base['inv']}")
        rep.check(base["thr"] == 7, f"threshold list shows {base['thr']} rule rows")
        rep.check("侧写，不锚定乐趣" in base["mark"] and base["heat"], f"weak-signal watermark / heatmap {base['mark']!r} {base['heat']}")
        rep.check(page.evaluate(_JS_REDLINES) == ["pass"] * 7, f"default redlines {page.evaluate(_JS_REDLINES)}")

        expect = {
            "tunneling": {3: "fail", 4: "fail"},
            "hsl-trap": {2: "fail"},
            "contrast-empty-sample": {1: "fail"},
            "state-chain-break": {7: "fail"},
        }
        for pid, fails in expect.items():
            ok = page.evaluate(f"(id) => {LAB}.applyPreset(id)", pid)
            page.evaluate(f"() => {LAB}.step(12)")
            st = page.evaluate(_JS_REDLINES)
            want = ["fail" if (i + 1) in fails else "pass" for i in range(7)]
            rep.check(ok is True and st == want, f"{pid}: redlines {st} != {want}")
        page.evaluate(f"() => {LAB}.applyPreset('contrast-empty-sample')")
        trap = page.evaluate("""() => { const t = document.querySelector('[data-test="redline-1-trap"]');
            return [!!t && !t.hidden && getComputedStyle(t).display !== 'none', t ? t.textContent : '',
                    document.querySelector('[data-test="redline-1-ratio"]').textContent.trim()]; }""")
        rep.check(trap[0] and "1.00" in trap[1] and trap[2] == "1.00:1", f"empty-sample trap hint {trap}")
        page.evaluate(f"() => {LAB}.applyPreset('tunneling')")
        page.evaluate(f"() => {LAB}.step(40)")
        px = page.evaluate(_JS_PIXELS, '[data-test="redline-3-canvas"]')
        rep.check(px is not None and px[2] >= 3, f"motion canvas empty {px}")
        page.evaluate(f"() => {LAB}.applyPreset('state-chain-break')")
        miss = page.evaluate("() => document.querySelectorAll('[data-test=\"redline-7-chain\"] [data-miss=\"true\"]').length")
        rep.check(miss >= 1, "state-chain-break does not mark the unmatched state")

        page.evaluate(f"() => {LAB}.applyPreset('hsl-trap')")
        page.click('[data-test="redline-2-mode"] button[data-value="ladder"]')
        rep.check(page.evaluate(_JS_REDLINES)[1] == "pass", "explicit luminance ladder did not fix redline 2")
        _set_range(page, '[data-test="redline-3-speed"]', 7)
        rep.check(page.evaluate(_JS_REDLINES)[2] == "warning", f"speed 7 should warn: {page.evaluate(_JS_REDLINES)}")
        page.click('[data-test="redline-5-listen"]')
        rep.check(page.evaluate(_JS_REDLINES)[4] == "fail", "turning off resize / DPR listening did not fail redline 5")
        page.click('[data-test="redline-6-overflow"]')
        oob = page.evaluate("() => [document.querySelector('[data-test=\"redline-6\"]').getAttribute('data-status'), !!document.querySelector('[data-test=\"redline-6-mock\"] .ld-oob')]")
        rep.check(oob == ["fail", True], f"UI overflow not flagged with a red box {oob}")
        page.click('[data-test="ladder-to-human"]')
        rep.check(page.evaluate(f"() => {LAB}.getState().tab") == "human", "layer-3 jump did not open the human tab")
        page.evaluate(f"() => {LAB}.setTab('ladder')")

        lad = page.evaluate("""() => ({ after: getComputedStyle(document.querySelector('[data-test="ladder-weak"]'), '::after').content,
            fills: Array.from(document.querySelectorAll('[data-test="ladder-heatmap"] svg rect')).map((r) => r.getAttribute('fill')),
            legend: Array.from(document.querySelectorAll('[data-test="ladder-heatmap"] svg text')).map((t) => t.textContent).join(' '),
            fail: getComputedStyle(document.documentElement).getPropertyValue('--fail').trim().toLowerCase(),
            titles: Array.from(document.querySelectorAll('[data-test^="ladder-layer-"] h3')).map((h) => h.textContent.trim()) })""")
        rep.check(lad["after"] in ("none", "normal", ""), f"rotated watermark still present ({lad['after']})")
        rep.check(lad["fail"] not in [f.lower() for f in lad["fills"]] and any(f in ("#f9c56b", "#fde7b0", "#f29a3a", "#dc6a1c", "#a8470a") for f in lad["fills"]), "heatmap still uses --fail instead of the amber ramp")
        rep.check(re.search(r"最多一格 \d+ 次", lad["legend"]) is not None, f"heatmap legend lacks the max count: {lad['legend'][-60:]}")
        rep.check(lad["titles"] == ["第 1 层 · 技术硬线", "第 2 层 · 七红线与弱信号", "第 3 层 · 真人校准"], f"layer titles {lad['titles']}")
        _no_hscroll(page, rep, (390, 1100, 1440))
        page.wait_for_timeout(50)
        rep.check(not external, f"{len(external)} external request(s): {external}")
        rep.check(not errors, f"{len(errors)} browser error(s): {errors}")
        rep.notes.update({"external": len(external), "errors": len(errors)})
    finally:
        context.close()
    return rep


def run_art_theme(browser: Browser, theme: str) -> ShellReport:
    rep = ShellReport(theme)
    _static_tab_checks(rep, "art")
    context, page, external, errors = _open_lab(browser, theme, "tab=art")
    try:
        rep.check(page.evaluate("() => document.querySelector('section[data-tab=\"art\"]').hasAttribute('data-placeholder')") is False, "art tab still shows the placeholder")
        sizes = {}
        for sel, w, h in (('[data-test="art-concept-canvas"]', 320, 180), ('[data-test="art-live-canvas"]', 320, 180),
                          ('[data-test="art-thumb-128"]', 128, 128), ('[data-test="art-capsule"]', 120, 45)):
            px = page.evaluate(_JS_PIXELS, sel)
            sizes[sel] = px
            rep.check(px is not None and px[0] == w and px[1] == h and px[2] >= 6, f"{sel} size / pixels {px}")
        default = page.evaluate("""() => [document.querySelector('[data-test="art-gate-status"]').getAttribute('data-status'),
            document.querySelectorAll('[data-test="art-fade-p1"]').length]""")
        rep.check(default == ["pass", 0], f"default concept gate / fade drafts {default}")

        page.evaluate(f"() => {LAB}.applyPreset('concept-pass-live-drift')")
        drift = page.evaluate("() => Array.from(document.querySelectorAll('[data-test=\"art-fade-p1\"]')).map((x) => x.getAttribute('data-item'))")
        rep.check(len(drift) >= 1, "concept-pass-live-drift produced no P1 fade draft")
        _verdict_matches(rep, page.evaluate(_JS_VERDICT), "concept-pass-live-drift")
        faded = page.evaluate(_JS_PIXELS, '[data-test="art-live-canvas"]')
        _set_range(page, '[data-test="art-fade"]', 0)
        clean = page.evaluate(_JS_PIXELS, '[data-test="art-live-canvas"]')
        concept = page.evaluate(_JS_PIXELS, '[data-test="art-concept-canvas"]')
        rep.check(faded[3] != clean[3] and clean[3] == concept[3], f"fade slider does not change the live board ({faded[3]} / {clean[3]} / {concept[3]})")

        page.evaluate(f"() => {LAB}.applyPreset('lookalike-veto')")
        lk = page.evaluate("""() => [parseFloat(document.querySelector('[data-test="art-live-A2-eff"]').textContent),
            (() => { const v = document.querySelector('[data-test="art-lookalike-veto"]'); return !!v && !v.hidden && getComputedStyle(v).display !== 'none'; })(),
            document.querySelectorAll('[data-test="art-p0-card"]').length, document.querySelector('[data-test="gate-poki"]').getAttribute('data-status')]""")
        rep.check(lk[0] <= 2.5 and lk[1] and lk[2] >= 1 and lk[3] == "fail", f"lookalike-veto {lk}")
        _verdict_matches(rep, page.evaluate(_JS_VERDICT), "lookalike-veto")

        page.evaluate(f"() => {LAB}.applyPreset('thumb-128-fail')")
        a6 = page.evaluate("() => parseFloat(document.querySelector('[data-test=\"art-live-A6-eff\"]').textContent)")
        rep.check(a6 <= 3.0, f"thumb-128-fail A6 effective {a6} > 3.0")

        page.click('[data-test="art-ref-A3"]')
        ins = page.evaluate("""() => [(() => { const v = document.querySelector('[data-test="art-sample-insufficient"]'); return !!v && !v.hidden; })(),
            parseFloat(document.querySelector('[data-test="art-d11a-eff"]').textContent), document.querySelector('[data-test="art-live-A3-eff"]').textContent.trim()]""")
        rep.check(ins[0] and ins[1] <= 3.5 and ins[2] == STATUS_LABELS["untested"], f"missing reference handling {ins}")
        _set_range(page, '[data-test="art-live-A1"]', 2)
        a1 = page.evaluate(f"() => {LAB}.getState().payload.dims.D11A.subanchors.A1.score")
        rep.check(a1 == 2, f"live A1 slider not written back ({a1})")
        _verdict_matches(rep, page.evaluate(_JS_VERDICT), "after live A1 slider")
        page.click('[data-test="art-approved"]')
        rep.check(page.evaluate("() => document.querySelector('[data-test=\"art-gate-status\"]').getAttribute('data-status')") == "fail", "removing approval did not close the concept gate")
        page.click('[data-test="art-silhouette"]')
        sil = page.evaluate("() => document.querySelector('[data-test=\"art-silhouette-rate\"]').textContent")
        rep.check("100%" in sil, f"silhouette rate {sil!r}")
        art_d11a = page.evaluate("() => document.querySelector('[data-test=\"art-d11a-eff\"]').textContent.trim()")
        page.evaluate(f"() => {LAB}.setTab('score')")
        score_d11a = page.evaluate("() => document.querySelector('[data-test=\"dim-D11A-eff\"]').textContent.trim()")
        rep.check(art_d11a == score_d11a, f"art D11A {art_d11a} not linked to score tab {score_d11a}")
        page.evaluate(f"() => {LAB}.setTab('art')")

        art_extra = page.evaluate("""() => { window.__PLAYTEST_LAB__.applyPreset('lookalike-veto');
            const sils = Array.from(document.querySelectorAll('[data-test="art-silhouettes"] canvas')).map((c) => { const d = c.getContext('2d').getImageData(0, 0, 72, 72).data; let dark = 0; for (let i = 0; i < d.length; i += 4) if (d[i + 3] > 0 && d[i] < 40) dark += 1; return dark; });
            const subs = Array.from(document.querySelectorAll('.at-board .card-sub')).map((x) => x.getBoundingClientRect().height);
            const tops = Array.from(document.querySelectorAll('.at-board canvas')).map((x) => Math.round(x.getBoundingClientRect().top));
            return { sils, subs, tops }; }""")
        rep.check(len(art_extra["sils"]) == 3 and min(art_extra["sils"]) > 20, f"default silhouettes not drawn {art_extra['sils']}")
        rep.check(len(set(art_extra["tops"])) == 1, f"concept / live boards are not top-aligned {art_extra['tops']}")
        page.evaluate(f"() => {LAB}.applyPreset('thumb-128-fail')")
        _set_range(page, '[data-test="art-live-A2"]', 5)
        uplift = page.evaluate("() => document.querySelector('[data-test=\"art-compare-table\"]').textContent")
        rep.check("+1.00 提升" in uplift, "live above concept is not shown as an uplift")
        _no_hscroll(page, rep, (390, 1100, 1440))
        page.wait_for_timeout(50)
        rep.check(not external, f"{len(external)} external request(s): {external}")
        rep.check(not errors, f"{len(errors)} browser error(s): {errors}")
        rep.notes.update({"external": len(external), "errors": len(errors), "drift": ",".join(drift)})
    finally:
        context.close()
    return rep


def run_findings_theme(browser: Browser, theme: str) -> ShellReport:
    rep = ShellReport(theme)
    _static_tab_checks(rep, "findings")
    context, page, external, errors = _open_lab(browser, theme, "tab=findings")
    try:
        base = page.evaluate("""() => ({ ph: document.querySelector('section[data-tab="findings"]').hasAttribute('data-placeholder'),
            types: Array.from(document.querySelectorAll('[data-test="finding-card"]')).map((c) => c.getAttribute('data-type')),
            typeTexts: Array.from(document.querySelectorAll('[data-test="finding-card"] header .fd-tag[data-kind="type"]')).map((b) => b.textContent.trim()),
            headerBadges: document.querySelectorAll('[data-test="finding-card"] .badge').length,
            tagIcons: document.querySelectorAll('[data-test="finding-card"] .fd-tag:not(.fd-protect) svg').length,
            wfSteps: document.querySelectorAll('[data-test="path-waterfall"] svg rect').length,
            tri: Array.from(document.querySelectorAll('[data-test="finding-card"]')).map((c) => c.getAttribute('data-tri')),
            conf: Array.from(document.querySelectorAll('[data-test="finding-card"]')).map((c) => c.getAttribute('data-confidence')),
            protect: document.querySelectorAll('[data-test="finding-card"][data-type="L"] [data-test="finding-protect"]').length,
            rule: (document.querySelector('[data-test="findings-close-rule"]') || {}).textContent || '',
            hit: (document.querySelector('[data-test="bridge-hit"]') || {}).href || '', ui: (document.querySelector('[data-test="bridge-ui"]') || {}).href || '',
            design: (document.querySelector('[data-test="bridge-design"]') || {}).textContent || '',
            target: document.querySelector('[data-test="path-target"]').value,
            globalPlat: window.__PLAYTEST_LAB__.getState().platform,
            items: document.querySelectorAll('[data-test="whatif-item"]').length, cli: document.querySelector('[data-test="findings-cli"]').textContent.trim() })""")
        rep.check(base["ph"] is False and base["items"] == 6, f"findings tab not mounted as expected ({base['ph']}, {base['items']} items)")
        rep.check({"P0", "P1", "P2", "B", "L"} <= set(base["types"]), f"ledger types {base['types']}")
        rep.check({"P0 设计问题", "P1 摩擦", "P2 打磨", "B 技术故障", "L 亮点"} <= set(base["typeTexts"]), f"ledger type labels {base['typeTexts']}")
        rep.check(base["headerBadges"] == 0 and base["tagIcons"] == 0, f"finding cards still use five-state badges ({base['headerBadges']}) or icons ({base['tagIcons']})")
        rep.check(base["wfSteps"] >= 6, f"default waterfall is not a stepped waterfall ({base['wfSteps']} rects)")
        wf0 = page.evaluate(_JS_WF_CLEAR)
        rep.check(wf0["ok"], f"default waterfall label overlap / threshold clearance: {wf0}")
        rep.check(base["target"] == base["globalPlat"] and base["target"] == "poki", f"default findings target {base['target']!r} != global platform {base['globalPlat']!r}")
        page.select_option("#ctl-platform", "ios")
        synced_target = page.evaluate("() => document.querySelector('[data-test=\"path-target\"]').value")
        rep.check(synced_target == "ios", f"findings target did not follow global platform switch: {synced_target!r}")
        page.select_option("#ctl-platform", "poki")
        rep.check(set(base["tri"]) == {"confirmed", "assumed", "unknown"}, f"evidence tri-state chips {set(base['tri'])}")
        rep.check({"confirmed", "suspected", "not-reproduced"} <= set(base["conf"]), f"replay confidence levels {set(base['conf'])}")
        rep.check(base["protect"] >= 1, "L highlight card lacks the protect lock")
        rep.check("构建通过" in base["rule"] and "盲玩" in base["rule"], "anti-false-green closing rule missing")
        rep.check(base["hit"] == "https://chaojijunquan.github.io/game-hit-feel-guide/" and base["ui"] == "https://chaojijunquan.github.io/game-ui-guide/", f"bridge links {base['hit']} {base['ui']}")
        rep.check("P0" in base["design"] and "assumed" in base["design"], f"design-review bridge {base['design']!r}")
        rep.check(base["cli"].startswith("python -B tools/playtest_eval_cli.py whatif metrics.json primary.json whatif.json"), f"findings CLI {base['cli']!r}")

        page.evaluate(f"() => {LAB}.applyPreset('path-to-internal')")
        path = page.evaluate("""() => { const r = document.querySelector('[data-test="path-reached"]');
            return [r.getAttribute('data-reached'), r.textContent, parseFloat(document.querySelector('[data-test="path-expected"]').textContent),
                    document.querySelector('[data-test="path-combo"]').textContent.trim(), !!document.querySelector('[data-test="path-waterfall"] svg rect')]; }""")
        rep.check(path[0] == "true" and "true" in path[1] and path[2] >= 4.0, f"path-to-internal not reached: {path}")
        rep.check(path[3] == "I001 + I002" and path[4], f"path combo / waterfall {path[3]!r} {path[4]}")
        wf1 = page.evaluate(_JS_WF_CLEAR)
        rep.check(wf1["ok"], f"path-to-internal waterfall label overlap / threshold clearance: {wf1}")
        _verdict_matches(rep, page.evaluate(_JS_VERDICT), "path-to-internal")
        blocking = page.evaluate("() => Array.from(document.querySelectorAll('[data-test=\"whatif-item\"]')).map((x) => x.getAttribute('data-blocking'))")
        rep.check(blocking == sorted(blocking, key=lambda v: 0 if v == "true" else 1), f"gate-blocking items are not on top: {blocking}")
        page.click('[data-test="whatif-item"][data-id="I003"]')
        rep.check(page.inner_text('[data-test="task-card"]').startswith("# I003"), "clicking an improvement did not preview its task card")

        page.evaluate(f"() => {LAB}.applyPreset('bot-capped-gain')")
        cap = page.evaluate("""() => { const n = document.querySelector('[data-test="whatif-capped-note"]');
            return [!!n && getComputedStyle(n).display !== 'none', n ? n.textContent : '', document.querySelector('[data-test="task-card"]').textContent]; }""")
        rep.check(cap[0] and "封顶" in cap[1] and "+0" in cap[1], f"bot-capped-gain capped note {cap[:2]}")
        rep.check(cap[2].startswith("# I004") and "Given" in cap[2] and "复验档位" in cap[2], "task card missing sections")
        page.select_option('[data-test="path-target"]', "steam_release")
        rep.check("Steam·正式" in page.inner_text('[data-test="path-info"]'), "target platform change did not recompute the path")

        _no_hscroll(page, rep, (390, 1100, 1440))
        page.wait_for_timeout(50)
        rep.check(not external, f"{len(external)} external request(s): {external}")
        rep.check(not errors, f"{len(errors)} browser error(s): {errors}")
        rep.notes.update({"external": len(external), "errors": len(errors), "path": f"{path[3]} -> {path[2]}"})
    finally:
        context.close()
    return rep


def run_delta_theme(browser: Browser, theme: str) -> ShellReport:
    rep = ShellReport(theme)
    _static_tab_checks(rep, "delta")
    context, page, external, errors = _open_lab(browser, theme, "tab=delta")
    try:
        base = page.evaluate("""() => [document.querySelector('section[data-tab="delta"]').hasAttribute('data-placeholder'),
            document.querySelectorAll('[data-test="review-table"] tbody tr').length, !!document.querySelector('[data-test="delta-slope"] svg'),
            document.querySelector('[data-test="delta-cli"]').textContent.trim()]""")
        rep.check(base[0] is False and base[1] == 13 and base[2], f"delta tab not mounted as expected {base[:3]}")
        rep.check(base[3].startswith("python -B tools/playtest_eval_cli.py merge primary.json merged.json"), f"delta CLI {base[3]!r}")

        page.evaluate(f"() => {LAB}.applyPreset('regression-alert')")
        reg = page.evaluate("""() => ({ alerts: Array.from(document.querySelectorAll('[data-alert="true"]')).map((r) => [r.getAttribute('data-dim'), r.textContent]),
            blocked: !document.querySelector('[data-test="delta-version-blocked"]').hidden, dispute: !document.querySelector('[data-test="review-dispute-banner"]').hidden,
            overlap: document.querySelector('[data-test="delta-wilson-note"]').getAttribute('data-overlap') })""")
        rep.check(len(reg["alerts"]) >= 1 and reg["alerts"][0][0] == "D2" and "改 A 坏 B" in reg["alerts"][0][1], f"regression-alert rows {reg['alerts']}")
        rep.check(not reg["blocked"] and not reg["dispute"], f"regression-alert shows unrelated banners {reg}")
        rep.check(reg["overlap"] == "true", "Wilson overlap note missing")
        hits = page.evaluate(_JS_TEXT_HITS, '[data-test="delta-slope"] svg')
        rep.check(hits[0] == 0 and hits[1] >= 4, f"slope chart text boxes intersect ({hits[0]} pairs of {hits[1]} labels)")
        red = page.evaluate("""() => { const f = getComputedStyle(document.documentElement).getPropertyValue('--fail').trim().toLowerCase();
            return Array.from(document.querySelectorAll('[data-test="delta-slope"] svg line[data-drop="true"]')).filter((l) => (l.getAttribute('stroke') || '').toLowerCase() === f).length; }""")
        rep.check(red >= 1, "regression-alert slope chart has no --fail red line")
        page.set_viewport_size({"width": 390, "height": 900})
        page.wait_for_timeout(150)
        lines = page.evaluate(_JS_CELL_LINES, ['[data-test="review-table"]', '[data-test="delta-rows"]'])
        rep.check(lines[0] > 40 and lines[1] <= 2, f"390px delta tables have a cell with {lines[1]} lines ({lines[0]} cells)")
        dl_fade = page.evaluate("() => getComputedStyle(document.querySelector('.dl-fade')).display")
        rep.check(dl_fade == "block", f"390px review table fade mask hidden ({dl_fade})")
        hits390 = page.evaluate(_JS_TEXT_HITS, '[data-test="delta-slope"] svg')
        rep.check(hits390[0] == 0, f"390px slope chart text boxes intersect ({hits390[0]})")
        page.set_viewport_size({"width": 1440, "height": 900})
        page.wait_for_timeout(100)

        page.evaluate(f"() => {LAB}.applyPreset('version-mismatch')")
        vm = page.evaluate("""() => { const b = document.querySelector('[data-test="delta-version-blocked"]');
            return [!b.hidden && getComputedStyle(b).display !== 'none', b.textContent, document.querySelectorAll('[data-alert="true"]').length]; }""")
        rep.check(vm[0] and "禁止相减" in vm[1] and vm[2] == 0, f"version-mismatch {vm}")

        page.evaluate(f"() => {LAB}.applyPreset('review-dispute')")
        rd = page.evaluate("""() => { const b = document.querySelector('[data-test="review-dispute-banner"]');
            const d3 = Array.from(document.querySelectorAll('[data-test="review-table"] tbody tr')).find((r) => r.textContent.indexOf('D3') === 0);
            return [!b.hidden && getComputedStyle(b).display !== 'none', b.textContent, document.querySelector('[data-test="review-apply"]').disabled,
                    !!(d3 && d3.querySelector('.badge[data-status="untested"]')), document.querySelector('[data-test="review-pack"]').textContent]; }""")
        rep.check(rd[0] and "先补测" in rd[1], f"review-dispute banner {rd[:2]}")
        rep.check(rd[2] is True and rd[3], f"dispute must disable apply and show D3 as untested: {rd[2:4]}")
        pack = json.loads(rd[4])
        rep.check('"score"' not in rd[4] and "facts" in pack and "evidence" in pack, "anonymous review pack leaks scores or lacks facts / evidence")

        page.fill('[data-test="review-score-D2"]', "4")
        page.dispatch_event('[data-test="review-score-D2"]', "change")
        page.click('[data-test="review-cite-D3"]')
        after = page.evaluate("() => [!document.querySelector('[data-test=\"review-dispute-banner\"]').hidden, document.querySelector('[data-test=\"review-apply\"]').disabled]")
        rep.check(after == [False, False], f"resolving the dispute did not clear the banner / enable apply {after}")
        page.click('[data-test="review-apply"]')
        reason = page.evaluate(f"() => {LAB}.getState().payload.dims.D2.reason")
        rep.check(reason == "主复评逐维取低合并", f"merged scores not written back ({reason!r})")
        _verdict_matches(rep, page.evaluate(_JS_VERDICT), "after merge apply")

        _no_hscroll(page, rep, (390, 1100, 1440))
        page.wait_for_timeout(50)
        rep.check(not external, f"{len(external)} external request(s): {external}")
        rep.check(not errors, f"{len(errors)} browser error(s): {errors}")
        rep.notes.update({"external": len(external), "errors": len(errors)})
    finally:
        context.close()
    return rep


def run_steam_theme(browser: Browser, theme: str) -> ShellReport:
    rep = ShellReport(theme)
    _static_tab_checks(rep, "steam")
    context, page, external, errors = _open_lab(browser, theme, "tab=steam")
    st_js = """() => { const o = {}; for (let i = 1; i <= 12; i += 1) { const r = document.querySelector('[data-test="st-ST' + i + '"]'); o['ST' + i] = r ? r.getAttribute('data-status') : null; }
        const ov = document.querySelector('[data-test="steam-overall"]');
        return { rows: o, overall: ov ? ov.getAttribute('data-status') : null,
          blocking: Array.from(document.querySelectorAll('[data-test="steam-blocking"] li')).map((l) => l.textContent),
          gate: document.querySelector('[data-test="steam-gate"]').getAttribute('data-status') }; }"""
    try:
        st = page.evaluate(st_js)
        rep.check(page.evaluate("() => document.querySelector('section[data-tab=\"steam\"]').hasAttribute('data-placeholder')") is False, "steam tab still shows the placeholder")
        rep.check(len(st["rows"]) == 12 and all(v in STATUS_KEYS for v in st["rows"].values()) and st["overall"] in STATUS_KEYS, f"steam rows {st}")

        page.evaluate(f"() => {LAB}.applyPreset('s1-demo-overlay-warn')")
        st = page.evaluate(st_js)
        rep.check(st["rows"]["ST1"] == "warning" and st["rows"]["ST5"] == "not_applicable", f"s1-demo-overlay-warn ST1 / ST5 {st['rows']['ST1']} / {st['rows']['ST5']}")
        rep.check(st["overall"] == "warning" and not any(b.startswith("ST1 ") or b.startswith("ST5 ") for b in st["blocking"]), f"warning / n/a leaked into blocking {st['blocking']}")
        na_style = page.evaluate("() => getComputedStyle(document.querySelector('[data-test=\"st-ST5\"]')).borderTopStyle")
        rep.check(na_style == "dashed", f"not-applicable row is not dashed ({na_style})")

        page.evaluate(f"() => {LAB}.applyPreset('s2-untested')")
        st = page.evaluate(st_js)
        rep.check(st["rows"]["ST5"] == "untested" and st["overall"] == "untested", f"s2-untested ST5 / overall {st['rows']['ST5']} / {st['overall']}")
        rep.check(any(b.startswith("ST5 ") for b in st["blocking"]) and not any(b.startswith("ST7 ") for b in st["blocking"]), f"s2-untested blocking {st['blocking'][:4]}")
        hatch = page.evaluate("() => getComputedStyle(document.querySelector('[data-test=\"st-ST5\"]')).backgroundImage")
        rep.check("repeating-linear-gradient" in hatch, "untested row lacks the hatch pattern")

        page.evaluate(f"() => {LAB}.applyPreset('s2-ready')")
        st = page.evaluate(st_js)
        rep.check(st["overall"] == "pass" and len(st["blocking"]) == 1, f"s2-ready overall {st['overall']} blocking {st['blocking']}")
        v = page.evaluate(_JS_VERDICT)
        _verdict_matches(rep, v, "s2-ready")
        rep.check(v["payload"].get("stage") == "S2" and isinstance(v["payload"].get("steam_evidence"), dict), "steam evidence not written into the payload")
        se_ready = v["payload"]["steam_evidence"]
        st6_rows = (se_ready.get("retention_2h") or {}).get("testers") or []
        rep.check(len(st6_rows) >= 4 and all(bool(r.get("recording_path")) for r in st6_rows), f"s2-ready ST6 rows missing recording_path: {st6_rows}")
        sc_obj = (se_ready.get("store_assets") or {}).get("small_capsule") or {}
        rep.check(sc_obj.get("capsule_small_120x45_legible") is True, f"s2-ready ST8 small_capsule missing 120x45 legibility: {sc_obj}")
        import subprocess as _sp, tempfile as _tf
        with _tf.TemporaryDirectory(prefix="lab-st-cli-") as _td:
            _t = Path(_td)
            _m = json.loads((ROOT / "fixtures" / "sample-action-r1" / "steam-merged.json").read_text(encoding="utf-8"))
            _m["round"] = "r2"
            _c = _m.pop("calibration"); _c["round"] = "r2"; _c["records"][0]["round"] = "r2"
            (_t / "met.json").write_text(json.dumps({"round": "r2", "summary": {"normal_load_errors": 0}}), encoding="utf-8")
            (_t / "mrg.json").write_text(json.dumps(_m, ensure_ascii=False), encoding="utf-8")
            (_t / "cal.json").write_text(json.dumps(_c, ensure_ascii=False), encoding="utf-8")
            (_t / "ev.json").write_text(json.dumps({"round": "r2", "veto": v["payload"].get("veto") or {}}, ensure_ascii=False), encoding="utf-8")
            (_t / "st.json").write_text(json.dumps(se_ready, ensure_ascii=False), encoding="utf-8")
            _cp = _sp.run([sys.executable, "-I", "-B", "-X", "utf8", str(ROOT / "tools" / "playtest_eval_cli.py"), "gate",
                str(_t / "met.json"), str(_t / "mrg.json"), "--config", str(ROOT / "configs" / "art-first-steam-release.yaml"),
                "--evidence", str(_t / "ev.json"), "--steam-evidence", str(_t / "st.json"), "--calibration", str(_t / "cal.json")],
                capture_output=True, text=True, encoding="utf-8")
            rep.check(_cp.returncode == 0, f"s2-ready CLI gate failed rc={_cp.returncode}: {_cp.stderr[:200]}")
            if _cp.returncode == 0:
                _cks = {c["id"]: c["status"] for c in json.loads(_cp.stdout)["checks"]}
                rep.check([_cks.get("steam_st5"), _cks.get("steam_st6"), _cks.get("steam_st8")] == ["pass", "pass", "pass"],
                    f"s2-ready CLI ST5/ST6/ST8 mismatch: {_cks.get('steam_st5')}/{_cks.get('steam_st6')}/{_cks.get('steam_st8')}")
        rep.check(st["gate"] == v["direct"]["steam_release"], f"steam gate badge {st['gate']} != score(payload) {v['direct']['steam_release']}")
        for sel, w, h in (('[data-test="st8-hero"]', 480, 155), ('[data-test="st8-capsule"]', 120, 45)):
            px = page.evaluate(_JS_PIXELS, sel)
            rep.check(px is not None and px[0] == w and px[1] == h and px[2] >= 6, f"{sel} {px}")
        fonts = page.evaluate("() => Array.from(document.querySelectorAll('[data-test=\"st3-preview\"] span')).map((s) => getComputedStyle(s).fontSize)")
        rep.check(fonts == ["12px", "9px"], f"ST3 12px / 9px preview {fonts}")

        page.click('[data-test="st8-herotext"]')
        ht = page.evaluate("""() => [document.querySelector('[data-test="st-ST8"]').getAttribute('data-status'),
            (document.querySelector('[data-test="steam-veto-capsule_disallowed_content"] button[aria-pressed="true"]') || {}).dataset.value,
            window.__PLAYTEST_LAB__.getState().payload.veto.capsule_disallowed_content,
            window.__PLAYTEST_LAB__.getState().payload.steam_evidence.store_assets.library_hero.text_violation]""")
        rep.check(ht == ["fail", "hit", True, True], f"hero-text toggle did not fail ST8 and hit veto 08: {ht}")
        page.click('[data-test="st8-herotext"]')
        rep.check(page.evaluate(st_js)["rows"]["ST8"] == "pass", "turning hero text off did not restore ST8")
        seg_bad = page.evaluate("""() => Array.from(document.querySelectorAll('section[data-tab="steam"] .seg button, [data-controls="steam"] .seg button'))
            .filter((b) => b.offsetParent && (b.scrollWidth > b.clientWidth + 1 || b.getBoundingClientRect().height > 40)).map((b) => b.textContent)""")
        rep.check(not seg_bad, f"steam segmented buttons squeezed: {seg_bad[:4]}")
        page.click('[data-test="steam-veto-input_incomplete"] button[data-value="hit"]')
        st = page.evaluate(st_js)
        rep.check(st["overall"] == "fail" and any("否决" in b for b in st["blocking"]), f"veto hit not blocking {st['overall']}")
        page.click('[data-test="st10-mature"] button[data-value="null"]')
        rep.check(page.evaluate(st_js)["rows"]["ST10"] == "untested", "has_mature_content=null is not untested")
        page.click('[data-test="steam-stage"] button[data-value="S0"]')
        st = page.evaluate(st_js)
        rep.check(st["rows"]["ST1"] == "not_applicable" and st["rows"]["ST8"] != "not_applicable", f"S0 applicability {st['rows']}")
        _verdict_matches(rep, page.evaluate(_JS_VERDICT), "after S0 switch")

        _no_hscroll(page, rep, (390, 1020, 1340))
        page.wait_for_timeout(50)
        rep.check(not external, f"{len(external)} external request(s): {external}")
        rep.check(not errors, f"{len(errors)} browser error(s): {errors}")
        rep.notes.update({"external": len(external), "errors": len(errors)})
    finally:
        context.close()
    return rep


def run_human_theme(browser: Browser, theme: str) -> ShellReport:
    rep = ShellReport(theme)
    _static_tab_checks(rep, "human")
    text = TAB_SOURCES["human"].read_text(encoding="utf-8")
    rep.check(not re.findall(r"[A-Za-z]+(?:[ ,'-]+[A-Za-z]+){5,}", text), "tab_human.js contains an English sentence (possible questionnaire wording)")
    context, page, external, errors = _open_lab(browser, theme, "tab=human")
    h_js = """() => ({ v: document.querySelector('[data-test="verdict-weighted"]').textContent.trim(),
        n: Number(document.querySelector('[data-test="human-distinct-count"]').textContent),
        u: document.querySelector('[data-test="human-unlocked"]').getAttribute('data-unlocked'),
        d: document.querySelector('[data-test="human-d11a-effective"]').textContent.trim(),
        div: document.querySelectorAll('[data-test="human-divergence-table"] tbody tr').length,
        dedupe: document.querySelector('[data-test="human-dedupe"]').textContent })"""
    try:
        base = page.evaluate("""() => ({ ph: document.querySelector('section[data-tab="human"]').hasAttribute('data-placeholder'),
            locks: document.querySelectorAll('.hm-q use[href="#i-lock"]').length, humanOnly: document.querySelectorAll('[data-human-only="true"]').length,
            blind: document.querySelectorAll('.hm-blindbox li').length,
            order: Array.from(document.querySelectorAll('section[data-tab="human"] > .card')).map((c) => c.getAttribute('data-test')).filter(Boolean),
            copyInHead: !!document.querySelector('[data-test="human-report"] .card-head [data-test="human-report-copy"]'), pxi: document.querySelectorAll('[data-test^="pxi-"]').length,
            link: (document.querySelector('[data-test="human-pxi-link"]') || {}).href || '',
            mapLines: document.querySelectorAll('[data-test="human-map"] path').length, mapNodes: document.querySelectorAll('[data-test="human-map"] text').length,
            report: document.querySelector('[data-test="human-report-md"]').textContent })""")
        rep.check(base["ph"] is False and base["locks"] == 4 and base["humanOnly"] == 4 and base["blind"] == 3, f"four questions / blind spots {base}")
        rep.check(base["order"][:4] == ["human-four", "human-pxi-card", "human-calibration", "human-report"], f"human layer order {base['order']}")
        rep.check(base["copyInHead"], "REPORT copy button is not in the card title row")
        rep.check(base["pxi"] == 11 and base["link"] == "https://playerexperienceinventory.org/", f"miniPXI constructs {base['pxi']} link {base['link']}")
        rep.check(base["mapLines"] == 14 and base["mapNodes"] == 15, f"question-construct map lines {base['mapLines']} nodes {base['mapNodes']}")
        rep.check("发现四桶路由" in base["report"] and "设计变更" in base["report"], "REPORT markdown lacks the four-bucket routing")

        page.evaluate(f"() => {LAB}.applyPreset('four-questions-only')")
        four = page.evaluate(h_js)
        rep.check(four["u"] == "false" and float(four["d"]) <= 4.0 and four["n"] == 0, f"four-questions-only {four}")
        answered = page.evaluate("() => Array.from(document.querySelectorAll('.hm-q .badge')).map((b) => b.getAttribute('data-status'))")
        rep.check(answered == ["pass"] * 4, f"four answers not shown as human-answered {answered}")

        page.evaluate(f"() => {LAB}.applyPreset('owner-unlock')")
        own = page.evaluate(h_js)
        rep.check(own["u"] == "true" and own["n"] == 1 and float(own["v"]) > float(four["v"]), f"owner-unlock {own} vs before {four['v']}")
        rep.check(own["div"] >= 1, "owner-unlock produced no divergence record")
        _verdict_matches(rep, page.evaluate(_JS_VERDICT), "owner-unlock")

        page.evaluate(f"() => {LAB}.applyPreset('dup-reviewer')")
        dup = page.evaluate(h_js)
        rep.check(dup["n"] == 1 and dup["u"] == "false" and "3" in dup["dedupe"], f"dup-reviewer {dup}")

        page.evaluate(f"() => {LAB}.applyPreset('three-humans-unlock')")
        three = page.evaluate(h_js)
        rep.check(three["n"] >= 3 and three["u"] == "true", f"three-humans-unlock {three}")
        page.evaluate(f"() => {LAB}.setTab('score')")
        linked = page.evaluate("() => [document.querySelector('[data-test=\"calibration-badge\"]').getAttribute('data-state'), document.querySelector('[data-test=\"dim-D11A-eff\"]').textContent.trim()]")
        rep.check(linked == ["calibrated", three["d"]], f"score tab not linked to calibration {linked} vs {three['d']}")
        page.evaluate(f"() => {LAB}.setTab('human')")

        page.evaluate(f"() => {LAB}.applyPreset('four-questions-only')")
        for _ in range(3):
            page.click('[data-test="human-add"]')
        added = page.evaluate(h_js)
        rep.check(added["n"] == 3 and added["u"] == "true", f"adding 3 distinct records did not unlock {added}")

        # Gate2-R2 P1: editing human records on a round-bound scoring preset MUST preserve payload.round
        page.goto(f"{LAB_PATH.resolve().as_uri()}?theme={theme}&record=1&tab=score&preset=steam-human-unlock", wait_until="load")
        page.wait_for_function(f"() => {LAB} && {LAB}.ready === true", timeout=15000)
        page.click('[data-tab-btn="human"]')
        page.wait_for_selector('[data-test="human-add"]')
        page.click('[data-test="human-add"]')
        last_rec = page.locator('[data-test="human-records"] [data-record]').last
        last_rec.locator('select[data-field="type"]').select_option("owner")
        cross_st = page.evaluate(f"() => [({LAB}.getState().payload.round || null), document.querySelector('[data-test=\"human-unlocked\"]').getAttribute('data-unlocked')]")
        rep.check(cross_st == ["g4", "false"], f"cross-round r2 owner record cleared g4 round or unlocked: {cross_st}")
        last_rec.locator('input[data-field="round"]').fill("g4")
        last_rec.locator('input[data-field="round"]').press("Tab")
        same_st = page.evaluate(f"() => [({LAB}.getState().payload.round || null), document.querySelector('[data-test=\"human-unlocked\"]').getAttribute('data-unlocked')]")
        rep.check(same_st == ["g4", "true"], f"same-round g4 owner record failed to unlock: {same_st}")

        page.set_viewport_size({"width": 390, "height": 900})
        page.wait_for_timeout(80)
        mp = page.evaluate("() => [getComputedStyle(document.querySelector('[data-test=\"human-map\"]')).display, getComputedStyle(document.querySelector('[data-test=\"human-maplist\"]')).display, document.querySelectorAll('[data-test=\"human-maplist\"] li').length]")
        rep.check(mp == ["none", "block", 4], f"390px question-construct list {mp}")
        colors = page.evaluate("() => new Set(Array.from(document.querySelectorAll('[data-test=\"human-map\"] path')).map((x) => x.getAttribute('style'))).size")
        rep.check(colors == 4, f"map lines should use 4 colours by question, got {colors}")
        page.set_viewport_size({"width": 1440, "height": 900})
        _no_hscroll(page, rep, (390, 1020, 1340))
        page.wait_for_timeout(50)
        rep.check(not external, f"{len(external)} external request(s): {external}")
        rep.check(not errors, f"{len(errors)} browser error(s): {errors}")
        rep.notes.update({"external": len(external), "errors": len(errors), "shift": f"{four['v']}->{own['v']}"})
    finally:
        context.close()
    return rep


SWEEP_WIDTHS = (390, 1020, 1340)


def run_sweep(browser: Browser) -> int:
    """8 tabs x 2 themes x 3 widths root-level horizontal overflow, 390px bottom bar, every preset via deep link."""
    failures: List[str] = []
    combos = presets_ok = tbl_ok = 0
    for theme in ("dark", "light"):
        context = browser.new_context(viewport={"width": 1340, "height": 900}, color_scheme=theme, device_scale_factor=1)
        try:
            page = context.new_page()
            external = block_network(page)
            errors = collect_errors(page)
            base = LAB_PATH.resolve().as_uri()
            for tab in TAB_IDS:
                for w in SWEEP_WIDTHS:
                    page.set_viewport_size({"width": w, "height": 900})
                    page.goto(f"{base}?theme={theme}&record=1&tab={tab}", wait_until="load")
                    page.wait_for_function(f"() => {LAB} && {LAB}.ready === true", timeout=15000)
                    r = page.evaluate("""() => { const m = document.querySelector('[data-test="verdict-mini"]'); const ms = getComputedStyle(m);
                        const lay = parseFloat(getComputedStyle(document.querySelector('.layout')).paddingBottom);
                        return [document.documentElement.scrollWidth, window.innerWidth, ms.display, m.getBoundingClientRect().height, lay,
                                window.__PLAYTEST_LAB__.getState().tab]; }""")
                    combos += 1
                    if r[0] > r[1]:
                        failures.append(f"{theme}/{tab}/{w}: scrollWidth {r[0]} > {r[1]}")
                    if r[5] != tab:
                        failures.append(f"{theme}/{tab}/{w}: deep link opened {r[5]}")
                    if w == 390 and (r[2] == "none" or r[4] + 0.5 < r[3]):
                        failures.append(f"{theme}/{tab}/390: bottom verdict bar hidden or covering content ({r[2]}, bar {r[3]} > padding {r[4]})")
                    if w != 390 and r[2] != "none":
                        failures.append(f"{theme}/{tab}/{w}: bottom verdict bar visible")
                    if w in (1340, 1020):
                        over = page.evaluate(_JS_TBL_OVER)
                        if over:
                            failures.append(f"{theme}/{tab}/{w}: table overflow {over}")
                        drawer_disp = page.evaluate("() => getComputedStyle(document.querySelector('[data-test=\"ctl-drawer\"]')).display")
                        if drawer_disp != "none":
                            failures.append(f"{theme}/{tab}/{w}: ctl-drawer visible at desktop width ({drawer_disp})")
                        tbl_ok += 1
                    if w == 390:
                        order = page.evaluate("""(t) => { const c = document.querySelector('.col-controls').getBoundingClientRect().top;
                            const st = document.querySelector('.col-stage').getBoundingClientRect().top;
                            const d = getComputedStyle(document.querySelector('[data-test="ctl-drawer"]')).display;
                            const h = getComputedStyle(document.querySelector('.ctl-host')).display;
                            const h2 = document.querySelector('section[data-tab="' + t + '"] .tabpanel-head h2');
                            const top = h2 ? Math.round(h2.getBoundingClientRect().top + window.scrollY) : 99999;
                            return [c < st, d, h, top]; }""", tab)
                        if not order[0] or order[1] == "none" or order[2] != "none":
                            failures.append(f"{theme}/{tab}/390: controls order / drawer / collapsed host failed {order}")
                        if order[3] > 1200:
                            failures.append(f"{theme}/{tab}/390: tab h2 offsetTop {order[3]} > 1200")
                page.set_viewport_size({"width": 390, "height": 900})
                page.evaluate("() => { if (document.activeElement) document.activeElement.blur(); }")
            for i, tab in enumerate(TAB_IDS, start=1):
                page.keyboard.press(str(i))
                if page.evaluate(f"() => {LAB}.getState().tab") != tab:
                    failures.append(f"{theme}/390: key {i} did not open {tab}")
            page.set_viewport_size({"width": 1340, "height": 900})
            for tab in TAB_IDS:
                ids = page.evaluate(f"(t) => window.PlaytestTabs.presets(t).map((p) => p.id)", tab)
                for pid in ids:
                    page.goto(f"{base}?tab={tab}&preset={pid}&theme={theme}&record=1", wait_until="load")
                    page.wait_for_function(f"() => {LAB} && {LAB}.ready === true", timeout=15000)
                    st = page.evaluate(f"() => [{LAB}.getState().tab, {LAB}.getState().preset, document.documentElement.scrollWidth <= window.innerWidth, (document.querySelector('[data-test=\"blocking-reasons\"]') || {{}}).textContent || '']")
                    over = page.evaluate(_JS_TBL_OVER)
                    if over:
                        failures.append(f"{theme}: preset {tab}/{pid} table overflow at 1340px {over}")
                    if "_" in st[3]:
                        failures.append(f"{theme}: preset {tab}/{pid} blocking reasons contain raw underscore: {st[3]!r}")
                    if st[0] != tab or st[1] != pid or not st[2]:
                        failures.append(f"{theme}: deep link preset {tab}/{pid} -> {st[:3]}")
                    else:
                        presets_ok += 1
            page.wait_for_timeout(50)
            if external:
                failures.append(f"{theme}: {len(external)} external request(s): {external[:3]}")
            if errors:
                failures.append(f"{theme}: {len(errors)} browser error(s): {errors[:3]}")
        finally:
            context.close()
    if failures:
        for f in failures:
            print(f"[FAIL] sweep: {f}", file=sys.stderr)
        return 1
    print(f"[PASS] sweep: {combos} tab x theme x width combos (390/1020/1340) without root horizontal scroll, "
          f"390px bottom bar + keys 1-9 + controls-first ok, {tbl_ok} views at 1340/1020 and {presets_ok} preset deep links with zero table overflow, "
          f"0 external requests, 0 console errors")
    return 0


def run_determinism(browser: Browser) -> int:
    hashes = []
    errs: List[str] = []
    for _ in range(2):
        context, page, external, errors = _open_lab(browser, "dark", "tab=arena&seed=777")
        try:
            page.evaluate(f"() => {LAB}.step(600)")
            hashes.append((page.evaluate(f"() => {LAB}.stateHash()"), page.evaluate(f"() => {LAB}.getState().frame")))
            errs.extend(external + errors)
        finally:
            context.close()
    if hashes[0] != hashes[1] or hashes[0][1] != 600 or errs:
        print(f"[FAIL] determinism: record=1 seed=777 step(600) hashes {hashes} errors {errs[:3]}", file=sys.stderr)
        return 1
    print(f"[PASS] determinism: record=1 seed=777 step(600) x2 -> stateHash {hashes[0][0]} == {hashes[1][0]}")
    return 0


def _video_python_parity(page: Page, rep: "ShellReport") -> None:
    """P1-5: import real Python video-probe / video-score JSON and require identical M1-M6 / E1-E8."""
    tools_dir = str(ROOT / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    tests_dir = str(ROOT / "tests")
    if tests_dir not in sys.path:
        sys.path.insert(0, tests_dir)
    try:
        from playtest_eval import video_io as vio
        from playtest_eval import video_probe as vprobe
        from playtest_eval import video_scorer as vscorer
        from test_video_r01_fixes import _StillPuzzleAdapter
    except Exception as exc:
        rep.check(False, f"P1-5 parity: cannot import playtest_eval video modules: {exc}")
        return
    cases = [
        ("hitfeel_combat", vio.SyntheticVideoFactory.build_memory_adapter("hitfeel_combat"), "action"),
        ("smooth_action", vio.SyntheticVideoFactory.build_memory_adapter("smooth_action"), "action"),
        ("still_puzzle_2s", _StillPuzzleAdapter(frames=60, fps=30.0), "puzzle"),
    ]
    for label, adapter, genre in cases:
        probe = json.loads(json.dumps(vprobe.probe_video(adapter, genre=genre, generate_sheets=False)))
        py = vscorer.score_video_probe(probe, genre=genre, calibrated=False)
        js = page.evaluate(
            "(payload) => { const T = globalThis.__PLAYTEST_VIDEO_TAB__; if (!T) return null;"
            " const norm = T.normalize(payload.probe); if (!norm || norm.kind !== 'probe') return null;"
            " return T.score(norm.probe, { genre: payload.genre, calibrated: false }); }",
            {"probe": probe, "genre": genre},
        )
        rep.check(js is not None, f"P1-5: tab_video hook rejected probe for {label}")
        if js is None:
            continue
        mism: List[Any] = []
        for key in ("M1", "M2", "M3", "M4", "M5", "M6"):
            a = py["dynamic_scorecard"]["metrics"][key]
            b = ((js.get("dynamic_scorecard") or {}).get("metrics") or {}).get(key) or {}
            if a["score"] != b.get("score") or a["status"] != b.get("status"):
                mism.append((key, a["score"], b.get("score"), a["status"], b.get("status")))
        for key in ("E1", "E2", "E3", "E4", "E5", "E6", "E7", "E8"):
            a = py["hit_feel_scorecard"]["items"][key]
            b = ((js.get("hit_feel_scorecard") or {}).get("items") or {}).get(key) or {}
            if a["score"] != b.get("score") or a["status"] != b.get("status"):
                mism.append((key, a["score"], b.get("score"), a["status"], b.get("status")))
        if py["dynamic_scorecard"]["weighted_score"] != (js.get("dynamic_scorecard") or {}).get("weighted_score"):
            mism.append(("weighted", py["dynamic_scorecard"]["weighted_score"], (js.get("dynamic_scorecard") or {}).get("weighted_score")))
        if py["hit_feel_scorecard"]["composite"] != (js.get("hit_feel_scorecard") or {}).get("composite"):
            mism.append(("composite", py["hit_feel_scorecard"]["composite"], (js.get("hit_feel_scorecard") or {}).get("composite")))
        rep.check(not mism, f"P1-5: JS/Python parity mismatch on {label}: {mism[:6]}")
        if label == "still_puzzle_2s":
            py_codes = [str(d.get("code")) for d in py.get("findings_drafts") or []]
            js_codes = [str(d.get("code")) for d in js.get("findings_drafts") or []]
            rep.check(py["dynamic_scorecard"]["metrics"]["M1"]["score"] == 4.0 and js["dynamic_scorecard"]["metrics"]["M1"]["score"] == 4.0,
                      f"P1-5 tail: still puzzle M1 must be 4.0 in both engines: py={py['dynamic_scorecard']['metrics']['M1']['score']} js={js['dynamic_scorecard']['metrics']['M1']['score']}")
            rep.check("VF-FREEZE-BLACK" not in py_codes and "VF-FREEZE-BLACK" not in js_codes,
                      f"P1-5 tail: still puzzle must never emit blocking VF-FREEZE-BLACK: py={py_codes} js={js_codes}")
            rep.check("VF-STILL-SCREEN-CANDIDATE" in py_codes and "VF-STILL-SCREEN-CANDIDATE" in js_codes,
                      f"P1-5 tail: both engines must record non-blocking VF-STILL-SCREEN-CANDIDATE: py={py_codes} js={js_codes}")
            rep.check(not (py.get("blocking_redlines") or []), f"P1-5 tail: python blocking_redlines must be empty: {py.get('blocking_redlines')}")
        view = page.evaluate(
            "(payload) => { const T = globalThis.__PLAYTEST_VIDEO_TAB__; if (!T) return null;"
            " const norm = T.normalize(payload); return norm && norm.kind === 'score' ? norm.view : null; }",
            py,
        )
        ok_view = (
            view is not None
            and (view.get("dynamic_scorecard") or {}).get("weighted_score") == py["dynamic_scorecard"]["weighted_score"]
            and (view.get("hit_feel_scorecard") or {}).get("composite") == py["hit_feel_scorecard"]["composite"]
            and view.get("grid") is None
            and view.get("timeline") is None
        )
        rep.check(ok_view, f"P1-5/P1-6: imported video-score.json must display Python-authoritative scorecard verbatim with honest empty charts for {label}")


def _video_a4_null_backfill(page: Page, rep: "ShellReport") -> None:
    """R4: backfill must never overwrite existing A4 with 0.0/E3 when static_area_ratio is null/untested."""
    tools_dir = str(ROOT / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    try:
        from playtest_eval import video_io as vio
        from playtest_eval import video_probe as vprobe
        from playtest_eval import video_scorer as vscorer
    except Exception as exc:
        rep.check(False, f"R4 A4-null: cannot import playtest_eval video modules: {exc}")
        return

    def _score_with(static_val):
        adapter = vio.SyntheticVideoFactory.build_memory_adapter("smooth_action")
        probe = json.loads(json.dumps(vprobe.probe_video(adapter, genre="action", generate_sheets=False)))
        probe["track_a"]["static_area_ratio"] = static_val
        return json.loads(json.dumps(vscorer.score_video_probe(probe, genre="action", calibrated=False)))

    def _seed_and_apply(score_doc):
        page.evaluate("""() => {
            const LS = window.LabState;
            const p = JSON.parse(JSON.stringify(LS.get('payload') || LS.defaultPayload()));
            p.art_metrics = p.art_metrics || {};
            p.art_metrics.art_static_area_ratio = 0.27;
            p.dims = p.dims || {};
            p.dims.D11A = p.dims.D11A || { evidence: 'E2', subanchors: {} };
            p.dims.D11A.subanchors = p.dims.D11A.subanchors || {};
            p.dims.D11A.subanchors.A4 = { score: 4.5, evidence: 'E2', reference: 'seed#a4', reason: '既有实测' };
            LS.set({ payload: p });
        }""")
        page.set_input_files(
            '[data-test="video-import-file"]',
            {"name": "video-score.json", "mimeType": "application/json", "buffer": json.dumps(score_doc).encode("utf-8")},
        )
        page.wait_for_timeout(80)
        page.click('[data-test="video-apply-score"]')
        page.wait_for_timeout(50)
        return page.evaluate(f"""() => {{
            const p = {LAB}.getState().payload || {{}};
            const a4 = p.dims && p.dims.D11A && p.dims.D11A.subanchors && p.dims.D11A.subanchors.A4;
            const sar = p.art_metrics ? p.art_metrics.art_static_area_ratio : undefined;
            return {{ sar: sar !== undefined ? sar : null, a4score: a4 ? a4.score : null, a4ev: a4 ? a4.evidence : null }};
        }}""")

    null_state = _seed_and_apply(_score_with(None))
    rep.check(null_state["sar"] == 0.27 and null_state["a4ev"] == "E2" and null_state["a4score"] == 4.5,
              f"R4: null static_area_ratio backfill must preserve existing A4 0.27/E2/4.5 (never 0.0/E3): {null_state}")

    zero_state = _seed_and_apply(_score_with(0.0))
    rep.check(zero_state["sar"] == 0.0 and zero_state["a4ev"] == "E3" and zero_state["a4score"] == 5.0,
              f"R4: genuine 0.0 static_area_ratio backfill must update A4 to 5.0/E3 with sar 0.0: {zero_state}")


def _video_probe_null_backfill(page: Page, rep: "ShellReport") -> None:
    """R5: raw video-probe.json import with missing/null/0.0 static_area_ratio drives honest A4 backfill."""
    tools_dir = str(ROOT / "tools")
    if tools_dir not in sys.path:
        sys.path.insert(0, tools_dir)
    try:
        from playtest_eval import video_io as vio
        from playtest_eval import video_probe as vprobe
    except Exception as exc:
        rep.check(False, f"R5 probe-null: cannot import playtest_eval video modules: {exc}")
        return

    def _probe_with(mode):
        adapter = vio.SyntheticVideoFactory.build_memory_adapter("smooth_action")
        probe = json.loads(json.dumps(vprobe.probe_video(adapter, genre="action", generate_sheets=False)))
        if mode == "omit":
            probe["track_a"].pop("static_area_ratio", None)
        else:
            probe["track_a"]["static_area_ratio"] = None if mode == "null" else 0.0
        return probe

    def _seed_import_apply(probe_doc):
        page.evaluate("""() => {
            const LS = window.LabState;
            const p = JSON.parse(JSON.stringify(LS.get('payload') || LS.defaultPayload()));
            p.art_metrics = p.art_metrics || {};
            p.art_metrics.art_static_area_ratio = 0.37;
            p.dims = p.dims || {};
            p.dims.D11A = p.dims.D11A || { evidence: 'E2', subanchors: {} };
            p.dims.D11A.subanchors = p.dims.D11A.subanchors || {};
            p.dims.D11A.subanchors.A4 = { score: 3.5, evidence: 'E2', reference: 'seed#r5', reason: '既有实测' };
            LS.set({ payload: p });
        }""")
        page.set_input_files(
            '[data-test="video-import-file"]',
            {"name": "video-probe.json", "mimeType": "application/json", "buffer": json.dumps(probe_doc).encode("utf-8")},
        )
        page.wait_for_timeout(80)
        m4_state = page.evaluate("""() => {
            const T = globalThis.__PLAYTEST_VIDEO_TAB__;
            const rows = document.querySelectorAll('[data-test="video-m-table"] tbody tr');
            return rows.length >= 4 ? rows[3].textContent : '';
        }""")
        page.click('[data-test="video-apply-score"]')
        page.wait_for_timeout(50)
        st = page.evaluate(f"""() => {{
            const p = {LAB}.getState().payload || {{}};
            const a4 = p.dims && p.dims.D11A && p.dims.D11A.subanchors && p.dims.D11A.subanchors.A4;
            const sar = p.art_metrics ? p.art_metrics.art_static_area_ratio : undefined;
            return {{ sar: sar !== undefined ? sar : null, a4score: a4 ? a4.score : null,
                     a4ev: a4 ? a4.evidence : null, a4ref: a4 ? a4.reference : null, a4reason: a4 ? a4.reason : null }};
        }}""")
        return m4_state, st

    for mode in ("omit", "null"):
        m4_txt, st = _seed_import_apply(_probe_with(mode))
        rep.check("未测" in m4_txt,
                  f"R5: raw probe ({mode} static_area_ratio) must mark M4 untested in the M-table: {m4_txt[:80]!r}")
        rep.check(st["sar"] == 0.37 and st["a4score"] == 3.5 and st["a4ev"] == "E2"
                  and st["a4ref"] == "seed#r5" and st["a4reason"] == "既有实测",
                  f"R5: raw probe ({mode}) backfill must preserve existing A4 0.37/3.5/E2/ref/reason verbatim: {st}")

    m4_txt, st = _seed_import_apply(_probe_with("zero"))
    rep.check(st["sar"] == 0.0 and st["a4score"] == 5.0 and st["a4ev"] == "E3",
              f"R5: raw probe (genuine 0.0) backfill must update A4 to 0.0/5.0/E3: {st}")


def run_video_theme(browser: Browser, theme: str) -> ShellReport:
    """Tab 9: video dynamic (M1-M6) & hit-feel (E1-E8) lab branch."""
    rep = ShellReport(theme)
    _static_shell_checks(rep)
    context, page, external, errors = _open_lab(browser, theme, "tab=arena")
    try:
        # 1) Keyboard shortcut '9' switches to tab 9 (video)
        page.evaluate("() => { if (document.activeElement) document.activeElement.blur(); }")
        page.keyboard.press("9")
        rep.check(page.evaluate(f"() => {LAB}.getState().tab") == "video", "key 9 did not open video tab")

        # 2) Direct ?tab=video URL param load + token contrast
        page.goto(f"{LAB_PATH.resolve().as_uri()}?theme={theme}&record=1&tab=video", wait_until="load")
        page.wait_for_function(f"() => {LAB} && {LAB}.ready === true", timeout=15000)
        rep.check(page.evaluate(f"() => {LAB}.getState().tab") == "video", "URL ?tab=video did not open video tab")
        _check_tokens(page, rep)

        # 3) Verify 16x9 heatmap (144 cells) & 4-track synchronized waveforms render
        charts = page.evaluate("""() => ({
            cells: document.querySelectorAll('[data-test="video-heatmap"] svg rect[data-cell]').length,
            tracks: document.querySelectorAll('[data-test="video-waveforms"] svg path[data-track]').length,
            hmBox: (() => { const s = document.querySelector('[data-test="video-heatmap"] svg'); return s ? [s.getBoundingClientRect().width, s.getBoundingClientRect().height] : [0, 0]; })(),
            wfBox: (() => { const s = document.querySelector('[data-test="video-waveforms"] svg'); return s ? [s.getBoundingClientRect().width, s.getBoundingClientRect().height] : [0, 0]; })()
        })""")
        rep.check(charts["cells"] == 144, f"16x9 heatmap expected 144 cells, got {charts['cells']}")
        rep.check(charts["tracks"] == 4, f"waveforms expected 4 tracks, got {charts['tracks']}")
        rep.check(charts["hmBox"][0] > 100 and charts["hmBox"][1] > 60, f"heatmap svg collapsed: {charts['hmBox']}")
        rep.check(charts["wfBox"][0] > 100 and charts["wfBox"][1] > 60, f"waveforms svg collapsed: {charts['wfBox']}")

        # 4) Verify all 5 built-in presets + action vs puzzle anti-false-positive & calibration unlock
        for pid in ("hitfeel_combat", "static_card_board", "flash_overexpose", "freeze_stutter", "puppet_2fps_silent"):
            ok_p = page.evaluate(f"(id) => {LAB}.applyPreset(id)", pid)
            rep.check(bool(ok_p), f"preset {pid} failed to apply")

        # 4a) static_card_board under action vs puzzle
        page.evaluate(f"() => {LAB}.applyPreset('static_card_board')")
        page.click('[data-test="video-genre-seg"] button[data-value="action"]')
        act_st = page.evaluate("""() => ({
            a4Cap: document.querySelector('[data-test="video-a4-cap"]').getAttribute('data-capped'),
            hfStatus: document.querySelector('[data-test="video-hf-status"]').getAttribute('data-status')
        })""")
        rep.check(act_st["a4Cap"] == "true", f"static_card_board/action should trigger A4 3.0 cap: {act_st}")
        rep.check(act_st["hfStatus"] != "not_applicable", f"action should enable hit-feel: {act_st}")

        page.click('[data-test="video-genre-seg"] button[data-value="puzzle"]')
        puz_st = page.evaluate("""() => ({
            a4Cap: document.querySelector('[data-test="video-a4-cap"]').getAttribute('data-capped'),
            hfStatus: document.querySelector('[data-test="video-hf-status"]').getAttribute('data-status')
        })""")
        rep.check(puz_st["a4Cap"] == "false", f"static_card_board/puzzle must exempt A4 3.0 cap: {puz_st}")
        rep.check(puz_st["hfStatus"] == "not_applicable", f"puzzle hit-feel must be not_applicable: {puz_st}")

        # 4b) flash_overexpose WCAG P0 & freeze_stutter B redlines
        page.evaluate(f"() => {LAB}.applyPreset('flash_overexpose')")
        flash_txt = page.evaluate("() => (document.querySelector('[data-test=\"video-drafts\"]') || {}).textContent || ''")
        rep.check("VF-WCAG-FLASH" in flash_txt, f"flash_overexpose missing VF-WCAG-FLASH draft: {flash_txt[:120]}")

        page.evaluate(f"() => {LAB}.applyPreset('freeze_stutter')")
        frz_txt = page.evaluate("() => (document.querySelector('[data-test=\"video-drafts\"]') || {}).textContent || ''")
        rep.check("VF-FREEZE-BLACK" in frz_txt, f"freeze_stutter missing VF-FREEZE-BLACK draft: {frz_txt[:120]}")

        # 4c) puppet_2fps_silent marks M6 & E5 untested
        page.evaluate(f"() => {LAB}.applyPreset('puppet_2fps_silent')")
        sil_st = page.evaluate("""() => ({
            m6: document.querySelector('[data-test="video-m6-status"]').getAttribute('data-status'),
            e5: document.querySelector('[data-test="video-e5-status"]').getAttribute('data-status'),
            wf: (document.querySelector('[data-test="video-waveforms"]') || {}).textContent || ''
        })""")
        rep.check(sil_st["m6"] == "untested" and sil_st["e5"] == "untested", f"silent clip must mark M6/E5 untested: {sil_st}")

        # 4d) hitfeel_combat calibration toggle unlocks D3 4.0 -> 5.0
        page.evaluate(f"() => {LAB}.applyPreset('hitfeel_combat')")
        d3_ai = float(page.evaluate("() => document.querySelector('[data-test=\"video-d3-suggested\"]').getAttribute('data-value')"))
        rep.check(d3_ai <= 4.0 + 1e-6, f"uncalibrated D3 suggested {d3_ai} > 4.0")
        page.click('[data-test="video-cal-toggle"]')
        d3_cal = float(page.evaluate("() => document.querySelector('[data-test=\"video-d3-suggested\"]').getAttribute('data-value')"))
        rep.check(d3_cal > 4.0, f"calibrated D3 suggested {d3_cal} did not unlock > 4.0")
        page.click('[data-test="video-cal-toggle"]')

        # 5) Simulate importing video-score.json & apply backfill into Tab 3 (A4) & Tab 4 (D3)
        mock_vscore = {
            "schema_version": "1.1",
            "source_video": "imported_demo.mp4",
            "genre": "action",
            "calibrated": False,
            "passed": True,
            "dynamic_scorecard": {
                "genre": "action",
                "weighted_score": 4.15,
                "metrics": {
                    "M1": {"name": "帧率流畅与冻帧卡顿", "weight": 25, "score": 5.0, "status": "measured", "note": "导入实测流畅"},
                    "M2": {"name": "动作连贯与动画步进", "weight": 20, "score": 4.5, "status": "measured", "note": "60fps"},
                    "M3": {"name": "特效（VFX）表现与光敏安全", "weight": 20, "score": 4.0, "status": "measured", "note": "光敏安全"},
                    "M4": {"name": "画面动静活跃度（static_area_ratio）", "weight": 15, "score": 2.5, "status": "measured", "note": "静止 46%"},
                    "M5": {"name": "镜头 / 转场与 HUD 稳定性", "weight": 10, "score": 4.5, "status": "measured", "note": "HUD 稳固"},
                    "M6": {"name": "音频伴随与声画清晰度", "weight": 10, "score": 4.0, "status": "measured", "note": "无削波"},
                },
            },
            "hit_feel_scorecard": {
                "applicable": True,
                "mode": "full",
                "status": "measured",
                "composite": 4.5,
                "items": {
                    "E1": {"name": "命中确认", "in_composite": True, "score": 4.5, "status": "measured", "note": "3 档闪白"},
                    "E2": {"name": "顿帧", "in_composite": True, "score": 4.5, "status": "measured", "note": "2/4/6 帧"},
                    "E3": {"name": "震屏", "in_composite": True, "score": 4.5, "status": "measured", "note": "衰减震屏"},
                    "E4": {"name": "击退 / 硬直", "in_composite": True, "score": 4.0, "status": "measured", "note": "分层位移"},
                    "E5": {"name": "音频分层与同步", "in_composite": True, "score": 4.5, "status": "measured", "note": "0 帧偏差"},
                    "E6": {"name": "输入响应", "in_composite": False, "score": None, "status": "untested", "note": "独立未测"},
                    "E7": {"name": "力度分级", "in_composite": True, "score": 4.5, "status": "measured", "note": "4 通道拉开"},
                    "E8": {"name": "克制与可访问性", "in_composite": True, "score": 4.5, "status": "measured", "note": "光敏安全"},
                },
            },
            "evidence_patch": {
                "source": "video-eval-v1.1",
                "genre": "action",
                "metrics": {"art_static_area_ratio": {"value": 0.46, "reference": "imported_demo.mp4#f0-f179", "a4_cap_triggered": True, "genre_exemption": False}},
                "dimension_evidence": {
                    "D11A": {"A4": {"suggested_score": 2.5, "static_area_ratio": 0.46, "a4_cap_triggered": True, "a4_cap_value": 3.0, "genre_exemption": False, "reference": "imported_demo.mp4#f0-f179"}},
                    "D3": {"suggested_score": 4.0, "raw_hit_feel_composite": 4.5, "bot_cap_applied": True, "bot_cap_value": 4.0, "reference": "imported_demo.mp4#f0-f179"},
                },
            },
            "findings_drafts": [],
            "bridge_hints": [],
        }
        page.set_input_files(
            '[data-test="video-import-file"]',
            {"name": "video-score.json", "mimeType": "application/json", "buffer": json.dumps(mock_vscore).encode("utf-8")},
        )
        page.wait_for_timeout(80)
        imp_src = page.evaluate("() => (document.querySelector('[data-test=\"video-source-label\"]') || {}).textContent || ''")
        rep.check("imported_demo.mp4" in imp_src, f"import video-score.json did not update source label: {imp_src!r}")

        # 5a) P1-6: score-only JSON must render honest empty states, never fabricated charts
        empty_st = page.evaluate("""() => ({
            cells: document.querySelectorAll('[data-test="video-heatmap"] svg rect[data-cell]').length,
            tracks: document.querySelectorAll('[data-test="video-waveforms"] svg path[data-track]').length,
            hmEmpty: !!document.querySelector('[data-test="video-heatmap-empty"]'),
            wfEmpty: !!document.querySelector('[data-test="video-waveforms-empty"]'),
            hmTxt: (document.querySelector('[data-test="video-heatmap"]') || {textContent:''}).textContent || '',
            wfTxt: (document.querySelector('[data-test="video-waveforms"]') || {textContent:''}).textContent || ''
        })""")
        rep.check(empty_st["cells"] == 0 and empty_st["hmEmpty"] and "未提供" in empty_st["hmTxt"],
                  f"P1-6: score-only import must show honest empty heatmap (no fake 144 cells): {empty_st}")
        rep.check(empty_st["tracks"] == 0 and empty_st["wfEmpty"] and "未提供" in empty_st["wfTxt"],
                  f"P1-6: score-only import must show honest empty waveforms (no fake 60fps tracks): {empty_st}")

        page.click('[data-test="video-apply-score"]')
        page.wait_for_timeout(50)
        after_apply = page.evaluate(f"""() => {{
            const st = {LAB}.getState();
            const d3 = st.payload && st.payload.dims && st.payload.dims.D3;
            const a4 = st.payload && st.payload.dims && st.payload.dims.D11A && st.payload.dims.D11A.subanchors && st.payload.dims.D11A.subanchors.A4;
            const sar = st.payload && st.payload.art_metrics && st.payload.art_metrics.art_static_area_ratio;
            return {{ d3: d3 ? d3.score : null, a4: a4 ? a4.score : null, sar: sar !== undefined ? sar : null }};
        }}""")
        rep.check(after_apply["a4"] == 2.5 and after_apply["sar"] == 0.46, f"backfill into Tab 3 A4 failed: {after_apply}")
        rep.check(after_apply["d3"] == 4.0, f"backfill into Tab 4 D3 failed (expected 4.0): {after_apply}")

        # 5b) B2: preview calibration toggle + backfill must never fabricate calibration records
        page.click('[data-test="video-cal-toggle"]')
        page.click('[data-test="video-apply-score"]')
        page.wait_for_timeout(50)
        b2 = page.evaluate(f"""() => {{
            const p = {LAB}.getState().payload || {{}};
            const r = p.calibration && p.calibration.records;
            const d3 = p.dims && p.dims.D3 ? p.dims.D3.score : null;
            return {{
                n: Array.isArray(r) ? r.length : 0,
                owner: Array.isArray(r) && r.some(x => x && x.reviewer === 'owner-video-cal'),
                d3: d3, calibrated: !!p.calibrated
            }};
        }}""")
        rep.check(b2["n"] == 0 and not b2["owner"],
                  f"B2: preview toggle + backfill must keep calibration ledger empty (no owner-video-cal fabrication): {b2}")
        rep.check(b2["d3"] is not None and b2["d3"] <= 4.0 + 1e-6,
                  f"B2: backfilled D3 must stay <= 4.0 without a real calibration ledger: {b2}")
        page.click('[data-test="video-cal-toggle"]')

        # 5c) B2: an existing real calibration record must be preserved verbatim (and unlocks D3)
        page.evaluate("""() => {
            const LS = window.LabState;
            const p = JSON.parse(JSON.stringify(LS.get('payload') || LS.defaultPayload()));
            p.calibration = { records: [{ reviewer: 'tester-real-01', reviewer_type: 'owner', round: 'r1', evidence: 'human-log.md', reason: '真人确认', dimensions: { D3: 4.5 } }] };
            p.calibrated = true;
            LS.set({ payload: p });
        }""")
        page.click('[data-test="video-apply-score"]')
        page.wait_for_timeout(50)
        keep = page.evaluate(f"""() => {{
            const p = {LAB}.getState().payload || {{}};
            const r = p.calibration && p.calibration.records;
            const d3 = p.dims && p.dims.D3 ? p.dims.D3.score : null;
            return {{ n: Array.isArray(r) ? r.length : 0, who: Array.isArray(r) && r[0] ? r[0].reviewer : null, d3: d3 }};
        }}""")
        rep.check(keep["n"] == 1 and keep["who"] == "tester-real-01",
                  f"B2: existing real calibration record must be preserved verbatim: {keep}")
        rep.check(keep["d3"] == 4.5,
                  f"B2: with a real calibration ledger present, D3 backfill unlocks to raw composite 4.5: {keep}")

        # 5c-2) B2 tail: a PREVIOUS-round owner record must NOT unlock the current round's D3
        page.evaluate("""() => {
            const LS = window.LabState;
            const p = JSON.parse(JSON.stringify(LS.get('payload') || LS.defaultPayload()));
            p.round = 'r02';
            p.calibration = { records: [{ reviewer: 'old-owner', reviewer_type: 'owner', round: 'r01', evidence: 'old-log.md', reason: '上一轮确认', dimensions: { D3: 4.5 } }] };
            p.calibrated = true;
            LS.set({ payload: p });
        }""")
        page.click('[data-test="video-apply-score"]')
        page.wait_for_timeout(50)
        stale = page.evaluate(f"""() => {{
            const p = {LAB}.getState().payload || {{}};
            const r = p.calibration && p.calibration.records;
            const d3 = p.dims && p.dims.D3 ? p.dims.D3 : null;
            return {{ n: Array.isArray(r) ? r.length : 0, who: Array.isArray(r) && r[0] ? r[0].reviewer : null,
                     d3: d3 ? d3.score : null, ev: d3 ? d3.evidence : null }};
        }}""")
        rep.check(stale["d3"] is not None and stale["d3"] <= 4.0 + 1e-6 and stale["ev"] == "E2",
                  f"B2 tail: previous-round (r01) owner record must keep current-round (r02) D3 capped at 4.0/E2, never 4.5/E3: {stale}")
        rep.check(stale["n"] == 1 and stale["who"] == "old-owner",
                  f"B2 tail: previous-round record must be preserved verbatim (zero ledger mutation): {stale}")

        # 5c-3) B2 tail control: a SAME-round (r02) owner record unlocking D3 backfills 4.5 / E3
        page.evaluate("""() => {
            const LS = window.LabState;
            const p = JSON.parse(JSON.stringify(LS.get('payload') || LS.defaultPayload()));
            p.round = 'r02';
            p.calibration = { records: [{ reviewer: 'cur-owner', reviewer_type: 'owner', round: 'r02', evidence: 'cur-log.md', reason: '本轮确认', dimensions: { D3: 4.5 } }] };
            p.calibrated = true;
            LS.set({ payload: p });
        }""")
        page.click('[data-test="video-apply-score"]')
        page.wait_for_timeout(50)
        same = page.evaluate(f"""() => {{
            const p = {LAB}.getState().payload || {{}};
            const d3 = p.dims && p.dims.D3 ? p.dims.D3 : null;
            return {{ d3: d3 ? d3.score : null, ev: d3 ? d3.evidence : null }};
        }}""")
        rep.check(same["d3"] == 4.5 and same["ev"] == "E3",
                  f"B2 tail: same-round (r02) owner record unlocking D3 must backfill 4.5/E3: {same}")

        # 5d) P1-5: JS/Python scoring parity on real probe & score JSON
        _video_python_parity(page, rep)

        # 5e) R4: A4 backfill must skip null/untested static_area_ratio, accept genuine 0.0
        _video_a4_null_backfill(page, rep)

        # 5f) R5: raw video-probe.json imports (omit / null / 0.0) drive honest A4 backfill
        _video_probe_null_backfill(page, rep)

        # 6) Width sweep 390 / 1020 / 1340 zero horizontal overflow
        for w in SWEEP_WIDTHS:
            page.set_viewport_size({"width": w, "height": 900})
            page.wait_for_timeout(40)
            ok_w = page.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth")
            rep.check(ok_w, f"video tab horizontal overflow at width={w}")

        rep.check(not external, f"external requests: {external[:3]}")
        rep.check(not errors, f"browser errors: {errors[:3]}")
        rep.notes = {"external": len(external), "errors": len(errors), "cells": charts["cells"], "tracks": charts["tracks"]}
    finally:
        context.close()
    return rep


def run_screens(browser: Browser, out_dir: Path) -> int:
    out_dir.mkdir(parents=True, exist_ok=True)
    written: List[Path] = []
    problems: List[str] = []
    for theme in ("dark", "light"):
        for width in SWEEP_WIDTHS:
            context = browser.new_context(viewport={"width": width, "height": 900}, color_scheme=theme, device_scale_factor=1)
            try:
                page = context.new_page()
                external = block_network(page)
                errors = collect_errors(page)
                for tab in TAB_IDS:
                    page.goto(f"{LAB_PATH.resolve().as_uri()}?theme={theme}&record=1&tab={tab}", wait_until="load")
                    page.wait_for_function(f"() => {LAB} && {LAB}.ready === true", timeout=15000)
                    page.evaluate(f"() => {LAB}.step(90)")
                    page.wait_for_timeout(80)
                    target = out_dir / f"{tab}_{theme}_{width}.png"
                    page.screenshot(path=str(target), full_page=True)
                    written.append(target)
                if external or errors:
                    problems.append(f"{theme}/{width}: external {external[:2]} errors {errors[:2]}")
            finally:
                context.close()
    sizes = [p.stat().st_size for p in written if p.exists()]
    bad = [p.name for p in written if not p.exists() or p.stat().st_size < 2048]
    expected_pngs = len(TAB_IDS) * 2 * len(SWEEP_WIDTHS)
    if len(written) != expected_pngs or bad or problems:
        print(f"[FAIL] screens: {len(written)} files (expected {expected_pngs}), small/missing {bad[:5]}, {problems[:3]}", file=sys.stderr)
        return 1
    print(f"[PASS] screens: {expected_pngs}/{expected_pngs} PNG ({min(sizes)}-{max(sizes)} bytes) -> {out_dir}")
    return 0


def run_core(browser: Browser) -> int:
    context = browser.new_context()
    try:
        page = context.new_page()
        external_urls = block_network(page)
        errors = collect_errors(page)
        passed, total = run_fixtures(page)
        if external_urls:
            print(f"[FAIL] Detected {len(external_urls)} external request(s): {external_urls}", file=sys.stderr)
            return 1
        if errors:
            print(f"[FAIL] Detected {len(errors)} browser error(s): {errors}", file=sys.stderr)
            return 1
        print(f"[PASS] core fixtures {passed}/{total}, {len(external_urls)} external requests, {len(errors)} console errors")
        return 0
    finally:
        context.close()


ALL_TAB_BRANCHES = ("score", "arena", "ladder", "art", "findings", "delta", "steam", "human", "video")


def run_full(browser: Browser) -> int:
    results = []
    results.append(("core", run_core(browser)))
    results.append(("shell", run_shell(browser, ["dark", "light"])))
    for tab in ALL_TAB_BRANCHES:
        results.append((tab, run_tab(browser, tab, ["dark", "light"])))
    results.append(("sweep", run_sweep(browser)))
    results.append(("determinism", run_determinism(browser)))
    failed = [name for name, code in results if code != 0]
    if failed:
        print(f"[FAIL] full self-test: failed branches {failed}", file=sys.stderr)
        return 1
    combos = len(TAB_IDS) * 2 * len(SWEEP_WIDTHS)
    print(f"[PASS] full self-test: core + shell x2 + {len(ALL_TAB_BRANCHES)} tabs x2 themes + {combos}-combo width sweep + presets deep links + determinism")
    return 0


def run_tab(browser: Browser, tab: str, themes: Sequence[str]) -> int:
    runner = {"score": run_score_theme, "arena": run_arena_theme, "ladder": run_ladder_theme, "art": run_art_theme,
              "findings": run_findings_theme, "delta": run_delta_theme, "steam": run_steam_theme, "human": run_human_theme,
              "video": run_video_theme}[tab]
    code = 0
    for theme in themes:
        rep = runner(browser, theme)
        if rep.failures:
            code = 1
            for f in rep.failures:
                print(f"[FAIL] {tab} theme={theme}: {f}", file=sys.stderr)
            continue
        n = rep.notes
        if tab == "score":
            detail = f"5 presets (G1 4.20 poki fail, G3 4.51 steam_release fail, G4, G5, mvp), matrix {n.get('cells')} cells, controls linked"
        elif tab == "arena":
            detail = f"swallow P1 confirmed, clean no findings, B on error-under-load, cheat banner, import {n.get('verdict_shift')}, stateHash {n.get('hash')} x2"
        elif tab == "ladder":
            detail = "layers pass/pass/untested, 11 invariants pass, presets tunneling(3,4) hsl-trap(2) empty-sample(1, 1.00 hint) chain-break(7) fail, controls linked"
        elif tab == "art":
            detail = f"concept gate + P1 fade [{n.get('drift')}], lookalike veto A2<=2.5, thumb A6<=3.0, 128x128 & 120x45 previews non-empty, linked to score tab"
        elif tab == "findings":
            detail = f"ledger P0/P1/P2/B/L + tri-state, path-to-internal reached ({n.get('path')}), bot-capped-gain capped note, task card, bridges"
        elif tab == "delta":
            detail = "regression-alert D2 row alert, version-mismatch blocked, review-dispute banner (\u5148\u8865\u6d4b), merge apply linked"
        elif tab == "steam":
            detail = "s1-demo-overlay-warn ST1 warning / ST5 n/a, s2-untested ST5 + overall untested, s2-ready overall pass, vetoes block, ST8 previews"
        elif tab == "video":
            detail = f"key 9 + ?tab=video, 5 presets, action vs puzzle exemption, {n.get('cells')}-cell 16x9 heatmap, {n.get('tracks')}-track waveforms, JSON import & A4/D3 backfill, 390/1020/1340 ok"
        else:
            detail = f"four questions locked, miniPXI 11 constructs (no item text), owner-unlock {n.get('shift')}, dup-reviewer 1 person, three-humans unlock"
        print(f"[PASS] {tab} theme={theme}: {detail}, {n.get('external')} external requests, {n.get('errors')} console errors")
    return code


def main(argv: Optional[Sequence[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="backslashreplace")  # type: ignore[attr-defined]
        except (AttributeError, ValueError):
            pass
    parser = argparse.ArgumentParser(description="Offline Playwright Chromium self-test for playtest-lab.")
    parser.add_argument("--core-only", action="store_true", help="Run core_harness.html G1-G6 & F1-F6 parity only.")
    parser.add_argument("--tab", default=None, help="Lab tab branch to test; 'shell' checks the lab shell.")
    parser.add_argument("--theme", default=None, choices=["dark", "light"], help="Theme for --tab runs (default: both).")
    parser.add_argument("--screens", default=None, help="Export 48 PNGs (8 tabs x dark/light x 390/1020/1340) into this directory.")
    args = parser.parse_args(argv)

    if args.screens:
        with sync_playwright() as p:
            browser = _launch_chromium(p)
            try:
                return run_screens(browser, Path(args.screens))
            finally:
                browser.close()

    if args.tab is None and not args.core_only:
        with sync_playwright() as p:
            browser = _launch_chromium(p)
            try:
                return run_full(browser)
            finally:
                browser.close()

    if args.tab is not None and not args.core_only:
        if args.tab not in ("shell",) + ALL_TAB_BRANCHES:
            print(f"[FAIL] unsupported --tab {args.tab!r} (available: shell, {', '.join(ALL_TAB_BRANCHES)})", file=sys.stderr)
            return 2
        themes = [args.theme] if args.theme else ["dark", "light"]
        with sync_playwright() as p:
            browser = _launch_chromium(p)
            try:
                return run_shell(browser, themes) if args.tab == "shell" else run_tab(browser, args.tab, themes)
            finally:
                browser.close()

    with sync_playwright() as p:
        browser = _launch_chromium(p)
        try:
            return run_core(browser)
        finally:
            browser.close()


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
