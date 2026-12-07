#!/usr/bin/env python3
"""Nine repository gates plus contract C5 visuals.

Stdlib only. PNG width is read from the IHDR chunk. Pillow is not required.
``fixtures/`` holds offline probe pages, not the GitHub Pages shell, so the
favicon gate does not treat those samples as site documents.
"""

from __future__ import annotations

import argparse
import difflib
import json
import py_compile
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TEXT_EXTS = {
    ".md", ".json", ".yaml", ".py", ".js", ".mjs", ".html", ".ps1", ".sh", ".gd", ".cs", ".txt",
}
CRLF_EXTS = {".ps1", ".sh", ".py", ".js", ".mjs", ".md", ".json", ".yaml"}
SKILLS = (
    "game-playtest-brief",
    "game-playtest-run",
    "game-playtest-eval",
    "game-playtest-gate",
)
CODE_MIRRORS = (
    "godot/playtest_telemetry.gd",
    "phaser/playtest-telemetry.js",
    "unity/PlaytestTelemetry.cs",
)
PLATFORMS = (
    "internal",
    "poki",
    "ios",
    "wechat",
    "wechat_ua",
    "steam_demo",
    "steam_release",
)
DIAGRAMS = (
    "fig01-four-repo-ecosystem.png",
    "fig02-playtest-pipeline-artifacts.png",
    "fig03-three-layer-playability-ladder.png",
    "fig04-scheme-a-weights-and-caps.png",
    "fig05-d11a-subanchors-art-gate.png",
    "fig06-platform-gate-matrix.png",
    "fig07-real-input-evidence-toolchain.png",
    "fig08-findings-lifecycle.png",
    "fig09-whatif-path-to-gate.png",
    "fig10-review-merge-and-delta.png",
    "fig11-steam-s0-s1-s2-st-matrix.png",
    "fig12-human-calibration-layers.png",
    "fig13-video-dynamic-hitfeel-pipeline.png",
)
GIFS = (
    ("gif00-hero-playtest-lab.gif", 3072 * 1024),
    ("gif01-fake-green-vs-honest-untested.gif", 1536 * 1024),
    ("gif02-bot-ceiling-vs-human-unlock.gif", 1536 * 1024),
    ("gif03-art-first-gate-drift.gif", 1536 * 1024),
    ("gif04-persona-arena-real-input.gif", 1536 * 1024),
    ("gif05-seven-red-lines.gif", 1536 * 1024),
    ("gif06-whatif-path-to-gate.gif", 1536 * 1024),
    ("gif07-round-delta-regression.gif", 1536 * 1024),
    ("gif08-steam-st-readiness.gif", 1536 * 1024),
    ("gif09-video-dynamic-hitfeel.gif", 1536 * 1024),
)
TRACKED_PIPELINE = (
    "demo/playtest-lab.html",
    "demo/engine/rules_data.js",
    "demo/engine/tab_video.js",
    "demo/engine/video_charts.js",
    "source-notes/build_lab_data.py",
    "source-notes/scenes.html",
    "source-notes/diagrams.html",
    "source-notes/record_gifs.py",
    "source-notes/render_diagrams.py",
    "source-notes/lab_selftest.py",
)
LAB_SIZE_LIMITS = (
    ("demo/engine/lab_ui.js", 40960),
    ("demo/engine/charts.js", 35840),
    ("demo/engine/tab_video.js", 30720),
    ("demo/engine/video_charts.js", 20480),
)
LINK_RE = re.compile(
    r"(?:\[[^\]]*\]\(|!\[[^\]]*\]\()([^)\s]+)|(?:src|href)=\"([^\"]+)\"|srcset=\"([^\"]+)\"",
    re.IGNORECASE,
)


def rel(path: Path) -> str:
    return path.relative_to(ROOT).as_posix()


# Git-ignored, never-published local dirs (installed deps, venvs, caches). Scanning them
# would gate the repo on third-party files it does not own.
LOCAL_ONLY_DIRS = {".git", "__pycache__", "node_modules", ".venv", ".pytest_cache"}


def iter_text_files():
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        if LOCAL_ONLY_DIRS.intersection(path.relative_to(ROOT).parts):
            continue
        if path.suffix.lower() in TEXT_EXTS:
            yield path


def check_encoding(errors: list[str]) -> None:
    for path in iter_text_files():
        raw = path.read_bytes()
        if raw.startswith(b"\xef\xbb\xbf"):
            errors.append(f"[BOM] {rel(path)}")
        if path.suffix.lower() in CRLF_EXTS and b"\r\n" in raw:
            errors.append(f"[CRLF] {rel(path)}")


def _piece(*parts: str) -> str:
    return "".join(parts)


def structural_patterns() -> list[re.Pattern[str]]:
    """Generic shapes only. Real names stay in an optional external list."""
    workspace = _piece("/", "workspace", "/")
    steam_tmp = _piece("/", "tmp", "/", "steam")
    tax_form = _piece("W-8", "BEN-E")
    bot_a = _piece("codex", "-bot")
    bot_b = _piece("kimi", "-bot")
    bot_c = _piece("codex", "-lead-bot")
    lane = "tt-gd-"
    model = _piece("gpt-6", r"\.2")
    bots = "|".join(
        [
            re.escape(bot_a),
            re.escape(bot_b),
            re.escape(bot_c),
            re.escape(lane) + r"[a-z-]+",
            model,
        ]
    )
    sources = (
        re.escape(workspace),
        re.escape(steam_tmp),
        r"[A-Za-z]:[/\\](?:PROJ|Users)[/\\]",
        r"PartnerID\s+\d+",
        re.escape(tax_form),
        r"\b(?:" + bots + r")\b",
    )
    return [re.compile(item) for item in sources]


def load_privacy_terms(path: Path) -> list[str]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    raw = payload.get("terms") if isinstance(payload, dict) else payload
    if not isinstance(raw, list):
        raise ValueError("privacy list must be a JSON array or an object with terms")
    return [term.strip() for term in raw if isinstance(term, str) and term.strip()]


def check_privacy(errors: list[str], privacy_list: str | None) -> None:
    patterns = structural_patterns()
    extra = None
    if privacy_list:
        list_path = Path(privacy_list)
        if not list_path.is_file():
            errors.append(f"[PRIVACY] privacy list not found: {list_path}")
        else:
            try:
                terms = load_privacy_terms(list_path)
            except (OSError, json.JSONDecodeError, ValueError) as exc:
                errors.append(f"[PRIVACY] privacy list unreadable: {exc}")
            else:
                extra = re.compile("|".join(re.escape(term) for term in terms), re.IGNORECASE) if terms else None
    for path in iter_text_files():
        text = path.read_text(encoding="utf-8")
        for pattern in patterns:
            found = pattern.search(text)
            if found:
                errors.append(f"[PRIVACY] {rel(path)}: structural")
                break
        else:
            if extra is not None:
                found = extra.search(text)
                if found:
                    errors.append(f"[PRIVACY] {rel(path)}: external list")


def check_skills(errors: list[str]) -> None:
    for name in SKILLS:
        folder = ROOT / "skills" / name
        skill_md = folder / "SKILL.md"
        if not skill_md.is_file():
            errors.append(f"[SKILL] missing {name}/SKILL.md")
            continue
        text = skill_md.read_text(encoding="utf-8")
        lines = text.splitlines()
        if len(lines) > 60:
            errors.append(f"[SKILL] {name}/SKILL.md has {len(lines)} lines")
        front = re.match(r"^---\n(.*?)\n---\n", text, re.S)
        if not front:
            errors.append(f"[SKILL] {name}/SKILL.md missing frontmatter")
        else:
            keys = [
                line.split(":", 1)[0].strip()
                for line in front.group(1).splitlines()
                if line and not line.startswith(" ")
            ]
            if set(keys) != {"name", "description"}:
                errors.append(f"[SKILL] {name} frontmatter keys: {keys}")
        for extra in ("README.md", "CHANGELOG.md"):
            if (folder / extra).exists() or any(folder.rglob(extra)):
                errors.append(f"[SKILL] {name} contains {extra}")
        for path in folder.rglob("*"):
            if path.is_file() and path.suffix.lower() in TEXT_EXTS and "../../" in path.read_text(encoding="utf-8"):
                errors.append(f"[SKILL] '../../' in {rel(path)}")


def read_source_zip(zip_path: Path) -> dict[str, str]:
    with zipfile.ZipFile(zip_path) as archive:
        infos = [info for info in archive.infolist() if not info.is_dir()]
        names = [info.filename.replace("\\", "/") for info in infos]
        if not names:
            raise ValueError(f"empty zip: {zip_path}")
        if len(names) != 16:
            raise ValueError(f"expected 16 zip files, got {len(names)}")
        tops = {name.split("/", 1)[0] for name in names}
        prefix = ""
        if len(tops) == 1 and all("/" in name for name in names):
            prefix = next(iter(tops)) + "/"
        texts: dict[str, str] = {}
        for info, name in zip(infos, names):
            rel_name = name[len(prefix):] if prefix else name
            texts[rel_name] = archive.read(info).decode("utf-8-sig")
        return texts


def _parse_config_text(text: str) -> object:
    kept = []
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("//") or stripped.startswith("#"):
            continue
        kept.append(line)
    return json.loads("\n".join(kept))


def _numeric_leaves(obj: object, prefix: str = "$") -> dict[str, float]:
    found: dict[str, float] = {}
    if isinstance(obj, bool) or obj is None:
        return found
    if isinstance(obj, (int, float)):
        found[prefix] = float(obj)
        return found
    if isinstance(obj, dict):
        for key, value in obj.items():
            child = f"{prefix}.{key}" if prefix else str(key)
            found.update(_numeric_leaves(value, child))
        return found
    if isinstance(obj, list):
        for index, value in enumerate(obj):
            found.update(_numeric_leaves(value, f"{prefix}[{index}]"))
        return found
    return found


def _effective_len(text: str) -> int:
    return len(re.sub(r"\s+", "", text))


def _heading_count(text: str) -> int:
    return sum(1 for line in text.splitlines() if re.match(r"^#{1,6}\s+\S", line))


def _h2_ids(text: str) -> list[str]:
    found = []
    for line in text.splitlines():
        match = re.match(r"^##\s+(\d+(?:\.\d+)*)", line)
        if match:
            found.append(match.group(1))
    return found


def _number_tokens(line: str) -> list[str]:
    return re.findall(r"\d+(?:\.\d+)?", line)


def _line_skeleton(line: str) -> str:
    return re.sub(r"\d+(?:\.\d+)?", "#", line)


def _markdown_rule_drift(original_text: str, current_text: str) -> list[str]:
    """Flag in-place threshold edits after redaction lines no longer share a skeleton.

    Desensitized paragraphs and the rewritten appendix keep different skeletons, so
    they are not treated as the same rule line. An equal-length 0.5 -> 0.9 edit keeps
    the skeleton and changes the number tokens.
    """
    original_lines = original_text.splitlines()
    current_lines = current_text.splitlines()
    drift: list[str] = []
    matcher = difflib.SequenceMatcher(a=original_lines, b=current_lines, autojunk=False)
    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal":
            continue
        used: set[int] = set()
        for left in original_lines[i1:i2]:
            skeleton = _line_skeleton(left)
            for offset, right in enumerate(current_lines[j1:j2]):
                if offset in used or _line_skeleton(right) != skeleton:
                    continue
                used.add(offset)
                original_numbers = _number_tokens(left)
                current_numbers = _number_tokens(right)
                if original_numbers != current_numbers:
                    drift.append(f"{original_numbers} -> {current_numbers}")
                break
        if len(drift) >= 4:
            break
    return drift


def compare_zip_contents(errors: list[str], pack: Path, texts: dict[str, str]) -> None:
    yaml_names = sorted(name for name in texts if name.endswith((".yaml", ".yml")))
    md_names = sorted(name for name in texts if name.endswith(".md"))
    if len(yaml_names) != 7:
        errors.append(f"[RULES] expected 7 YAML configs in the source zip, got {len(yaml_names)}")
    if len(md_names) < 8:
        errors.append(f"[RULES] expected at least 8 Markdown files in the source zip, got {len(md_names)}")
    for name in yaml_names:
        packed_path = pack / name
        try:
            original = _numeric_leaves(_parse_config_text(texts[name]))
            current = _numeric_leaves(_parse_config_text(packed_path.read_text(encoding="utf-8-sig")))
        except (OSError, json.JSONDecodeError, UnicodeError) as exc:
            errors.append(f"[RULES] {name} config parse failed: {exc}")
            continue
        if original != current:
            missing = sorted(set(original) - set(current))[:8]
            changed = sorted(key for key in original.keys() & current.keys() if original[key] != current[key])[:8]
            extra = sorted(set(current) - set(original))[:8]
            errors.append(
                f"[RULES] {name} weight/threshold numbers differ missing={missing} changed={changed} extra={extra}"
            )
    for name in md_names:
        packed_path = pack / name
        try:
            current_text = packed_path.read_text(encoding="utf-8-sig")
        except (OSError, UnicodeError) as exc:
            errors.append(f"[RULES] {name} unreadable: {exc}")
            continue
        original_text = texts[name]
        original_len = _effective_len(original_text)
        current_len = _effective_len(current_text)
        if original_len == 0 or current_len < original_len * 0.4:
            errors.append(f"[RULES] {name} effective length {current_len} < 40% of {original_len}")
        original_heads = _heading_count(original_text)
        current_heads = _heading_count(current_text)
        if original_heads and current_heads < original_heads * 0.8:
            errors.append(f"[RULES] {name} heading count {current_heads} < 80% of {original_heads}")
        missing_ids = [item for item in _h2_ids(original_text) if item not in _h2_ids(current_text)]
        if missing_ids:
            errors.append(f"[RULES] {name} missing section ids {missing_ids[:8]}")
        drift = _markdown_rule_drift(original_text, current_text)
        if drift:
            errors.append(f"[RULES] {name} markdown rule numbers changed: {drift}")


def check_rules(errors: list[str], source_zip: str | None) -> None:
    pack = ROOT / "source-notes" / "rule-pack-2026-11-30"
    packed = {path.relative_to(pack).as_posix() for path in pack.rglob("*") if path.is_file()}
    if len(packed) < 16:
        errors.append(f"[RULES] rule pack has {len(packed)} files, need at least 16")
    if source_zip:
        zip_path = Path(source_zip)
        if not zip_path.is_file():
            errors.append(f"[RULES] source zip not found: {zip_path}")
        else:
            try:
                texts = read_source_zip(zip_path)
            except (OSError, zipfile.BadZipFile, ValueError, UnicodeError) as exc:
                errors.append(f"[RULES] {exc}")
            else:
                zipped = set(texts)
                if zipped != packed:
                    missing = sorted(zipped - packed)
                    extra = sorted(packed - zipped)
                    errors.append(f"[RULES] zip/pack mismatch missing={missing} extra={extra}")
                else:
                    compare_zip_contents(errors, pack, texts)
    rules_path = ROOT / "data" / "playtest-rules.v1.2.json"
    try:
        rules = json.loads(rules_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        errors.append(f"[RULES] {rules_path.name}: {exc}")
        rules = None
    if isinstance(rules, dict):
        weights = rules.get("scheme_a_weights") or {}
        subs = rules.get("d11a_sub_weights") or {}
        if sum(weights.values()) != 100 or len(weights) != 13:
            errors.append(f"[RULES] scheme A weights sum/count invalid: {sum(weights.values())}/{len(weights)}")
        if sum(subs.values()) != 100:
            errors.append(f"[RULES] D11A subweights sum to {sum(subs.values())}")
        present = set((rules.get("platforms") or {}))
        if not set(PLATFORMS) <= present:
            errors.append(f"[RULES] missing platforms: {sorted(set(PLATFORMS) - present)}")
    for path in sorted((ROOT / "configs").glob("*.yaml")):
        try:
            json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append(f"[RULES] configs/{path.name} is not JSON: {exc}")
    generator = ROOT / "source-notes" / "gen_guide_tables.py"
    if generator.is_file():
        targets = [
            name
            for name in ("游戏试玩评测指南.md", "README.md")
            if (ROOT / name).is_file()
        ]
        if targets:
            proc = subprocess.run(
                [sys.executable, "-B", str(generator), "--check", "--files", *targets],
                cwd=ROOT,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
            )
            if proc.returncode != 0:
                detail = (proc.stdout + proc.stderr).strip()
                errors.append(f"[RULES] gen_guide_tables --check failed:\n{detail}")


def check_sync(errors: list[str]) -> None:
    for mirror in CODE_MIRRORS:
        source = ROOT / "code" / mirror
        copy = ROOT / "skills" / "game-playtest-run" / "examples" / mirror
        if not source.is_file() or not copy.is_file():
            errors.append(f"[SYNC] missing code mirror {mirror}")
        elif source.read_bytes() != copy.read_bytes():
            errors.append(f"[SYNC] byte drift {mirror}")
    cli = ROOT / "tools" / "playtest_eval_cli.py"
    if not cli.is_file():
        errors.append("[SYNC] missing tools/playtest_eval_cli.py")
    else:
        blob = cli.read_bytes()
        for name in SKILLS:
            copy = ROOT / "skills" / name / "scripts" / "playtest_eval_cli.py"
            if not copy.is_file() or copy.read_bytes() != blob:
                errors.append(f"[SYNC] CLI drift skills/{name}/scripts/playtest_eval_cli.py")

    root_configs = ROOT / "configs"
    root_templates = ROOT / "templates"
    art_first_files = sorted(p.name for p in root_configs.glob("art-first*.yaml") if p.is_file())
    if len(art_first_files) < 8:
        errors.append(f"[SYNC] expected 8 root art-first*.yaml configs, got {len(art_first_files)}")
    for skill_name in ("game-playtest-eval", "game-playtest-gate"):
        skill_cfg_dir = ROOT / "skills" / skill_name / "configs"
        for fname in art_first_files:
            dst = skill_cfg_dir / fname
            if not dst.is_file():
                errors.append(f"[SYNC] missing skills/{skill_name}/configs/{fname}")

    for name in SKILLS:
        skill_dir = ROOT / "skills" / name
        cfg_dir = skill_dir / "configs"
        if cfg_dir.is_dir():
            for cfg_copy in sorted(cfg_dir.iterdir()):
                if not cfg_copy.is_file():
                    continue
                cfg_src = root_configs / cfg_copy.name
                if not cfg_src.is_file():
                    errors.append(f"[SYNC] orphan skill config {rel(cfg_copy)}")
                elif cfg_copy.read_bytes() != cfg_src.read_bytes():
                    errors.append(f"[SYNC] config drift {rel(cfg_copy)}")
        tpl_dir = skill_dir / "templates"
        if tpl_dir.is_dir():
            for tpl_copy in sorted(tpl_dir.iterdir()):
                if not tpl_copy.is_file():
                    continue
                if name == "game-playtest-run" and tpl_copy.name == "miniPXI.md":
                    continue
                if tpl_copy.name == "calibration.template.yaml":
                    tpl_src = root_configs / "calibration.template.yaml"
                else:
                    tpl_src = root_templates / tpl_copy.name
                if not tpl_src.is_file():
                    errors.append(f"[SYNC] orphan skill template {rel(tpl_copy)}")
                elif tpl_copy.read_bytes() != tpl_src.read_bytes():
                    errors.append(f"[SYNC] template drift {rel(tpl_copy)}")


def check_python(errors: list[str]) -> None:
    py_files = [path for path in iter_text_files() if path.suffix.lower() == ".py"]
    utf8_targets = [ROOT / "tools" / "playtest_eval_cli.py"] + sorted(
        (ROOT / "tools" / "playtest_eval").glob("video_*.py")
    )
    if len(utf8_targets) < 5:
        errors.append(f"[PY] expected playtest_eval_cli.py + 4 video_*.py modules, got {len(utf8_targets)}")
    for path in utf8_targets:
        if not path.is_file():
            errors.append(f"[PY] missing UTF-8 header target: {rel(path)}")
            continue
        lines = path.read_text(encoding="utf-8").splitlines()
        if len(lines) < 2 or lines[1].strip() != "# -*- coding: utf-8 -*-":
            errors.append(f"[PY] {rel(path)} line 2 must be '# -*- coding: utf-8 -*-'")
    with tempfile.TemporaryDirectory() as tmp:
        for path in py_files:
            source = path.read_text(encoding="utf-8")
            try:
                compile(source, str(path), "exec")
                py_compile.compile(str(path), cfile=str(Path(tmp) / (path.stem + ".pyc")), doraise=True)
            except (SyntaxError, py_compile.PyCompileError, ValueError) as exc:
                errors.append(f"[PY] {rel(path)}: {exc}")
    env = dict(**{key: value for key, value in __import__("os").environ.items()})
    env["PYTHONPATH"] = str(ROOT / "tools")
    commands = [
        [sys.executable, "-B", "-m", "playtest_eval", "--self-test"],
        [sys.executable, "-B", str(ROOT / "tools" / "playtest_eval_cli.py"), "--self-test"],
        [sys.executable, "-B", str(ROOT / "skills" / "game-playtest-eval" / "scripts" / "playtest_eval_cli.py"), "--self-test"],
    ]
    for command in commands:
        proc = subprocess.run(
            command,
            cwd=ROOT,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode != 0:
            tail = (proc.stdout + "\n" + proc.stderr).strip().splitlines()
            errors.append("[PY] self-test failed: " + " ".join(command[-2:]) + " :: " + " | ".join(tail[-8:]))


def check_pages(errors: list[str], skip_visuals: bool) -> None:
    marker = ROOT / ".nojekyll"
    if not marker.is_file() or marker.stat().st_size != 0:
        errors.append("[PAGES] .nojekyll must exist and be 0 bytes")
    for name in ("index.html", "demo/index.html"):
        path = ROOT / name
        if not path.is_file():
            errors.append(f"[PAGES] missing {name}")
            continue
        text = path.read_text(encoding="utf-8")
        if "playtest-lab.html" not in text or "location.replace" not in text:
            errors.append(f"[PAGES] {name} missing playtest-lab redirect")
    if not skip_visuals:
        lab = ROOT / "demo" / "playtest-lab.html"
        if not lab.is_file():
            errors.append("[PAGES] missing demo/playtest-lab.html")
    for path in iter_text_files():
        if path.suffix.lower() != ".html":
            continue
        if rel(path).startswith("fixtures/"):
            continue
        if "image/svg+xml" not in path.read_text(encoding="utf-8"):
            errors.append(f"[PAGES] missing inline svg favicon: {rel(path)}")


def _clean_target(raw: str) -> str:
    target = raw.strip().strip("<>")
    if not target or target.startswith(("#", "http://", "https://", "mailto:", "data:")):
        return ""
    target = target.split("#", 1)[0].split("?", 1)[0].strip()
    while target.startswith("./"):
        target = target[2:]
    return target.replace("\\", "/")


def _deferred(target: str) -> bool:
    if target == "README.md" or target.endswith("/README.md"):
        return True
    if target == "demo/playtest-lab.html" or target.endswith("/demo/playtest-lab.html"):
        return True
    return target == "images" or target.startswith("images/")


def _link_targets(text: str) -> list[str]:
    found = []
    for match in LINK_RE.finditer(text):
        chunks = [match.group(1), match.group(2)]
        if match.group(3):
            chunks.extend(part.strip().split()[0] for part in match.group(3).split(",") if part.strip())
        for chunk in chunks:
            if chunk:
                found.append(chunk)
    return found


def check_links(errors: list[str], skip_visuals: bool) -> None:
    docs = [ROOT / "游戏试玩评测指南.md"]
    if not skip_visuals:
        docs.extend([ROOT / "README.md", ROOT / "source-notes" / "README.md"])
    for doc in docs:
        if not doc.is_file():
            if skip_visuals and doc.name == "README.md":
                continue
            errors.append(f"[LINK] missing {doc.relative_to(ROOT) if doc.is_absolute() else doc}")
            continue
        for raw in _link_targets(doc.read_text(encoding="utf-8")):
            target = _clean_target(raw)
            if not target:
                continue
            resolved = (doc.parent / target).resolve()
            if resolved.exists():
                continue
            if skip_visuals and _deferred(target):
                continue
            errors.append(f"[LINK] broken {target} in {rel(doc)}")


def png_width(path: Path) -> int:
    raw = path.read_bytes()
    if raw[:8] != b"\x89PNG\r\n\x1a\n" or raw[12:16] != b"IHDR":
        raise ValueError(f"not a PNG: {rel(path)}")
    return int.from_bytes(raw[16:20], "big")


def git_tracked() -> set[str]:
    proc = subprocess.run(
        ["git", "ls-files"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "git ls-files failed")
    return {line.replace("\\", "/") for line in proc.stdout.splitlines() if line}


def check_visuals(errors: list[str]) -> None:
    for theme in ("light", "dark"):
        folder = ROOT / "images" / "diagrams" / theme
        found = {path.name for path in folder.glob("*.png")} if folder.is_dir() else set()
        if found != set(DIAGRAMS):
            errors.append(f"[VISUAL] images/diagrams/{theme} names differ: missing={sorted(set(DIAGRAMS) - found)} extra={sorted(found - set(DIAGRAMS))}")
            continue
        for name in DIAGRAMS:
            path = folder / name
            try:
                width = png_width(path)
            except ValueError as exc:
                errors.append(f"[VISUAL] {exc}")
                continue
            if width < 1800:
                errors.append(f"[VISUAL] {rel(path)} width {width} < 1800")
            if path.stat().st_size > 250 * 1024:
                errors.append(f"[VISUAL] {rel(path)} exceeds 250 KB")
    for name, limit in LAB_SIZE_LIMITS:
        path = ROOT / name
        if not path.is_file():
            errors.append(f"[VISUAL] missing {name}")
        elif path.stat().st_size > limit:
            errors.append(f"[VISUAL] {name} size {path.stat().st_size} B > {limit} B")
    for name, limit in GIFS:
        path = ROOT / "images" / name
        if not path.is_file():
            errors.append(f"[VISUAL] missing images/{name}")
        elif path.stat().st_size > limit:
            errors.append(f"[VISUAL] images/{name} exceeds {limit} bytes")
    for name in ("lab-screenshot.png", "lab-screenshot-light.png"):
        path = ROOT / "images" / name
        if not path.is_file():
            errors.append(f"[VISUAL] missing images/{name}")
        elif path.stat().st_size > 450 * 1024:
            errors.append(f"[VISUAL] images/{name} exceeds 450 KB")
    try:
        tracked = git_tracked()
    except RuntimeError as exc:
        errors.append(f"[VISUAL] {exc}")
        tracked = set()
    for name in TRACKED_PIPELINE:
        if name not in tracked:
            errors.append(f"[VISUAL] not tracked by git ls-files: {name}")
    builder = ROOT / "source-notes" / "build_lab_data.py"
    if builder.is_file():
        proc = subprocess.run(
            [sys.executable, "-B", str(builder), "--check"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if proc.returncode != 0:
            errors.append("[VISUAL] build_lab_data.py --check failed: " + (proc.stdout + proc.stderr).strip())
    else:
        errors.append("[VISUAL] missing source-notes/build_lab_data.py")
    readme = ROOT / "source-notes" / "README.md"
    if not readme.is_file():
        errors.append("[VISUAL] missing source-notes/README.md")
        return
    text = readme.read_text(encoding="utf-8")
    gif_counts = {int(item) for item in re.findall(r"(?<!\d)(\d+)\s*张[^\n]{0,40}?GIF", text, re.I)}
    gif_counts.update(int(item) for item in re.findall(r"(?<![A-Za-z])GIF(?![A-Za-z])[^\n]{0,40}?(?<!\d)(\d+)\s*张", text, re.I))
    diagram_counts = {int(item) for item in re.findall(r"(?<!\d)(\d+)\s*张[^\n]{0,40}?图解", text)}
    diagram_counts.update(int(item) for item in re.findall(r"图解[^\n]{0,40}?(?<!\d)(\d+)\s*张", text))
    if gif_counts != {len(GIFS)}:
        errors.append(f"[VISUAL] README GIF count {sorted(gif_counts) or 'missing'} != {len(GIFS)}")
    if not diagram_counts or not diagram_counts <= {len(DIAGRAMS), len(DIAGRAMS) * 2}:
        errors.append(f"[VISUAL] README diagram count {sorted(diagram_counts) or 'missing'} != {len(DIAGRAMS)} or {len(DIAGRAMS) * 2}")
    if diagram_counts and not ({len(DIAGRAMS), len(DIAGRAMS) * 2} & diagram_counts):
        errors.append(f"[VISUAL] README diagram count does not match the locked {len(DIAGRAMS)}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Playtest guide repository gate.")
    parser.add_argument("--skip-visuals", action="store_true", help="Skip unfinished visual, lab, README, and pipeline tracking checks.")
    parser.add_argument("--source-zip", default="", help="Optional original rule-pack zip to compare against the 16 extracted files.")
    parser.add_argument("--privacy-list", default="", help="Optional external JSON term list. Structural patterns always run.")
    args = parser.parse_args(argv)
    errors: list[str] = []
    gates = (
        ("1 encoding", lambda: check_encoding(errors)),
        ("2 privacy", lambda: check_privacy(errors, args.privacy_list or None)),
        ("3 skills", lambda: check_skills(errors)),
        ("4 rules", lambda: check_rules(errors, args.source_zip or None)),
        ("5 sync", lambda: check_sync(errors)),
        ("6 python", lambda: check_python(errors)),
        ("7 pages", lambda: check_pages(errors, args.skip_visuals)),
        ("8 links", lambda: check_links(errors, args.skip_visuals)),
        ("9 visuals", lambda: None if args.skip_visuals else check_visuals(errors)),
    )
    for _name, fn in gates:
        fn()
    if errors:
        print("[FAIL] Repository gate failed:")
        for item in errors:
            print("  -", item)
        return 1
    mode = "skip-visuals" if args.skip_visuals else "full"
    print(f"[PASS] Repository gate passed (9/9, {mode}, rule pack and configs consistent, skills self-contained, CLI mirrored, self-tests green).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
