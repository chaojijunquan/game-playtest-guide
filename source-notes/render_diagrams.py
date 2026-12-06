#!/usr/bin/env python3
"""Render the 13 dual-theme (light/dark) 2x PNG diagrams from source-notes/diagrams.html.

Usage:
    python -B source-notes/render_diagrams.py              # all 13 figures x 2 themes = 26 PNGs
    python -B source-notes/render_diagrams.py fig01 fig13  # selected figure(s)

Output: images/diagrams/{light,dark}/figNN-*.png (width >= 1800px, size <= 250 KB).
"""
from __future__ import annotations

import os
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional, Sequence

from PIL import Image
from playwright.sync_api import Browser, Page, Playwright, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
HTML = ROOT / "source-notes" / "diagrams.html"
OUT = ROOT / "images" / "diagrams"

MIN_WIDTH_PX = 1800
MAX_BYTES = 250 * 1024  # 256,000 B

FIGS: Dict[str, str] = {
    "fig01": "fig01-four-repo-ecosystem",
    "fig02": "fig02-playtest-pipeline-artifacts",
    "fig03": "fig03-three-layer-playability-ladder",
    "fig04": "fig04-scheme-a-weights-and-caps",
    "fig05": "fig05-d11a-subanchors-art-gate",
    "fig06": "fig06-platform-gate-matrix",
    "fig07": "fig07-real-input-evidence-toolchain",
    "fig08": "fig08-findings-lifecycle",
    "fig09": "fig09-whatif-path-to-gate",
    "fig10": "fig10-review-merge-and-delta",
    "fig11": "fig11-steam-s0-s1-s2-st-matrix",
    "fig12": "fig12-human-calibration-layers",
    "fig13": "fig13-video-dynamic-hitfeel-pipeline",
}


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


def _attach_gates(page: Page) -> tuple[List[str], List[str]]:
    external_urls: List[str] = []
    errors: List[str] = []

    def _handle_route(route: Any) -> None:
        url = str(route.request.url)
        if url.startswith("file://") or url.startswith("data:") or url.startswith("about:"):
            route.continue_()
        else:
            external_urls.append(url)
            route.abort()

    page.route("**/*", _handle_route)
    page.on("console", lambda msg: errors.append(f"console.{msg.type}: {msg.text}") if msg.type == "error" else None)
    page.on("pageerror", lambda exc: errors.append(f"pageerror: {exc}"))
    return external_urls, errors


def _optimize_png(path: Path) -> None:
    """Losslessly optimize PNG; if still over MAX_BYTES, apply high-quality 256-color palette quantization."""
    if path.stat().st_size <= MAX_BYTES:
        return
    with Image.open(path) as img:
        img.save(path, format="PNG", optimize=True, compress_level=9)
    if path.stat().st_size <= MAX_BYTES:
        return
    with Image.open(path) as img:
        quant = img.convert("RGB").quantize(colors=256, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
        quant.save(path, format="PNG", optimize=True, compress_level=9)


def clean_stale_pngs() -> None:
    expected = {f"{stem}.png" for stem in FIGS.values()}
    for theme in ("light", "dark"):
        d = OUT / theme
        if not d.exists():
            continue
        for p in sorted(d.glob("fig*.png")):
            if p.name not in expected:
                p.unlink()
                print(f"  [CLEAN] removed stale {theme}/{p.name}")


def render(selected: Sequence[str], clean: bool) -> int:
    if not HTML.is_file():
        print(f"[FAIL] missing {HTML}", file=sys.stderr)
        return 1
    if clean:
        clean_stale_pngs()

    failures: List[str] = []
    with sync_playwright() as p:
        browser = _launch_chromium(p)
        try:
            context = browser.new_context(viewport={"width": 1100, "height": 960}, device_scale_factor=2)
            try:
                page = context.new_page()
                external_urls, errors = _attach_gates(page)
                base_uri = HTML.resolve().as_uri()

                for theme in ("light", "dark"):
                    (OUT / theme).mkdir(parents=True, exist_ok=True)
                    for fig in selected:
                        ext_before = len(external_urls)
                        err_before = len(errors)
                        page.set_viewport_size({"width": 1100, "height": 960})
                        page.goto(f"{base_uri}?fig={fig}&theme={theme}", wait_until="load")
                        page.wait_for_function("() => window.FIG_READY === true", timeout=15000)
                        page.wait_for_timeout(50)

                        # Expand viewport height if figure is taller than 900 CSS px to prevent clipping
                        fig_h = page.evaluate("() => Math.ceil(document.querySelector('#fig').getBoundingClientRect().height) + 64")
                        if fig_h > 960:
                            page.set_viewport_size({"width": 1100, "height": int(fig_h)})
                            page.wait_for_timeout(30)

                        out = OUT / theme / f"{FIGS[fig]}.png"
                        page.locator("#fig").screenshot(path=str(out))
                        _optimize_png(out)

                        with Image.open(out) as im:
                            w, h = im.size
                        sz = out.stat().st_size
                        kb = sz / 1024.0

                        if len(external_urls) > ext_before:
                            failures.append(f"{theme}/{fig}: external request(s) {external_urls[ext_before:]}")
                        if len(errors) > err_before:
                            failures.append(f"{theme}/{fig}: console/page error(s) {errors[err_before:]}")
                        if w < MIN_WIDTH_PX:
                            failures.append(f"{theme}/{fig}: width {w}px < {MIN_WIDTH_PX}px")
                        if sz > MAX_BYTES:
                            failures.append(f"{theme}/{fig}: size {sz} B > {MAX_BYTES} B")

                        print(f"  [OK] {theme}/{out.name} ({w}x{h}, {kb:.1f} KB)")
            finally:
                context.close()
        finally:
            browser.close()

    if failures:
        for msg in failures:
            print(f"[FAIL] {msg}", file=sys.stderr)
        return 1
    print(f"[PASS] rendered {len(selected) * 2} diagram PNG(s) with 0 external requests and 0 console errors")
    return 0


def main(argv: Sequence[str]) -> int:
    full_run = len(argv) == 0
    sel = list(argv) if argv else list(FIGS)
    bad = [f for f in sel if f not in FIGS]
    if bad:
        print(f"[FAIL] unknown figure(s): {bad}; choose from {list(FIGS)}", file=sys.stderr)
        return 2
    return render(sel, clean=full_run)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
