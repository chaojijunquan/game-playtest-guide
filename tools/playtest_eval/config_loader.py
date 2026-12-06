"""Pure standard-library loader for rules JSON and YAML/JSON configs.

Supports:
- JSON-compatible YAML 1.2 files (and simple block-style YAML fallback)
- Recursive `extends` resolution with deep dictionary merge
- Automatic Steam defaults merge (`art-first-steam-defaults.yaml`) for Steam profiles
- Direct loading of `data/playtest-rules.v1.2.json`
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Set, Tuple, Union

from .schema import DEFAULT_RULES_PATH, load_rules_json, validate_rules_integrity

PathLike = Union[str, Path]


def deep_merge(base: Mapping[str, Any], override: Mapping[str, Any]) -> Dict[str, Any]:
    """Recursively merge two mappings; override wins on non-mapping values."""
    merged: Dict[str, Any] = copy.deepcopy(dict(base))
    for key, val in override.items():
        if key in merged and isinstance(merged[key], dict) and isinstance(val, Mapping):
            merged[key] = deep_merge(merged[key], val)
        else:
            merged[key] = copy.deepcopy(val)
    return merged


def _parse_scalar(raw: str) -> Any:
    text = raw.strip()
    if not text or text in ("null", "Null", "NULL", "~"):
        return None
    if text in ("true", "True", "TRUE"):
        return True
    if text in ("false", "False", "FALSE"):
        return False
    if (text.startswith('"') and text.endswith('"')) or (
        text.startswith("'") and text.endswith("'")
    ):
        if text.startswith('"'):
            try:
                return json.loads(text)
            except json.JSONDecodeError:
                return text[1:-1]
        return text[1:-1].replace("''", "'")
    if (text.startswith("[") and text.endswith("]")) or (
        text.startswith("{") and text.endswith("}")
    ):
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass
    try:
        return int(text)
    except ValueError:
        pass
    try:
        return float(text)
    except ValueError:
        pass
    return text


def _strip_yaml_comment(line: str) -> str:
    in_single = False
    in_double = False
    escaped = False
    for idx, ch in enumerate(line):
        if escaped:
            escaped = False
            continue
        if ch == "\\" and in_double:
            escaped = True
            continue
        if ch == "'" and not in_double:
            in_single = not in_single
        elif ch == '"' and not in_single:
            in_double = not in_double
        elif ch == "#" and not in_single and not in_double:
            if idx == 0 or line[idx - 1].isspace():
                return line[:idx]
    return line


def _parse_simple_yaml(text: str) -> Any:
    """Minimal pure-stdlib fallback parser for simple block-style YAML."""
    raw_lines = text.splitlines()
    tokens: List[Tuple[int, str]] = []
    for raw_line in raw_lines:
        cleaned = _strip_yaml_comment(raw_line).rstrip()
        if not cleaned.strip():
            continue
        if cleaned.strip() in ("---", "..."):
            continue
        indent = len(cleaned) - len(cleaned.lstrip(" "))
        tokens.append((indent, cleaned.lstrip(" ")))

    if not tokens:
        return {}

    def parse_block(index: int, min_indent: int) -> Tuple[Any, int]:
        indent, content = tokens[index]
        if content.startswith("- ") or content == "-":
            items: List[Any] = []
            while index < len(tokens):
                cur_indent, cur_content = tokens[index]
                if cur_indent < min_indent or cur_indent != indent:
                    break
                if not (cur_content.startswith("- ") or cur_content == "-"):
                    break
                rest = cur_content[1:].strip()
                index += 1
                if not rest:
                    if index < len(tokens) and tokens[index][0] > cur_indent:
                        val, index = parse_block(index, tokens[index][0])
                        items.append(val)
                    else:
                        items.append(None)
                elif ":" in rest and not rest.startswith(('"', "'", "[", "{")):
                    # Inline mapping inside list item
                    key_part, _, val_part = rest.partition(":")
                    item_dict: Dict[str, Any] = {
                        key_part.strip(): _parse_scalar(val_part) if val_part.strip() else None
                    }
                    if index < len(tokens) and tokens[index][0] > cur_indent:
                        sub_val, index = parse_block(index, tokens[index][0])
                        if isinstance(sub_val, dict):
                            item_dict.update(sub_val)
                    items.append(item_dict)
                else:
                    items.append(_parse_scalar(rest))
            return items, index

        mapping: Dict[str, Any] = {}
        while index < len(tokens):
            cur_indent, cur_content = tokens[index]
            if cur_indent < min_indent or cur_indent != indent:
                break
            if cur_content.startswith("- ") or cur_content == "-":
                break
            if ":" not in cur_content:
                raise ValueError(f"Unsupported YAML syntax near: {cur_content!r}")
            key_part, _, val_part = cur_content.partition(":")
            key = str(_parse_scalar(key_part.strip()))
            rest = val_part.strip()
            index += 1
            if rest:
                mapping[key] = _parse_scalar(rest)
            elif index < len(tokens) and tokens[index][0] > cur_indent:
                sub_val, index = parse_block(index, tokens[index][0])
                mapping[key] = sub_val
            else:
                mapping[key] = None
        return mapping, index

    parsed, _ = parse_block(0, tokens[0][0])
    return parsed


def load_json_or_yaml(path: PathLike) -> Any:
    """Load a JSON or YAML file using pure Python standard library."""
    file_path = Path(path)
    text = file_path.read_text(encoding="utf-8")
    stripped = text.lstrip()
    if stripped.startswith("{") or stripped.startswith("["):
        return json.loads(text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return _parse_simple_yaml(text)


def _resolve_extend_path(ref: str, base_dir: Path) -> Path:
    candidates: List[Path] = []
    ref_path = Path(ref)
    if ref_path.is_absolute():
        candidates.append(ref_path)
    else:
        candidates.append(base_dir / ref_path)
        if not ref_path.suffix:
            for ext in (".yaml", ".yml", ".json"):
                candidates.append(base_dir / f"{ref}{ext}")
        repo_configs = Path(__file__).resolve().parents[2] / "configs"
        if repo_configs != base_dir:
            candidates.append(repo_configs / ref_path)
            if not ref_path.suffix:
                for ext in (".yaml", ".yml", ".json"):
                    candidates.append(repo_configs / f"{ref}{ext}")

    for cand in candidates:
        if cand.is_file():
            return cand.resolve()
    raise FileNotFoundError(f"Cannot resolve extended config {ref!r} from {base_dir}")


def _is_steam_config(cfg: Mapping[str, Any]) -> bool:
    profile = cfg.get("profile")
    if isinstance(profile, Mapping) and profile.get("platform") == "steam":
        return True
    gate = cfg.get("gate")
    if isinstance(gate, Mapping):
        pp = gate.get("platform_profile")
        if isinstance(pp, str) and pp.startswith("steam"):
            return True
    return False


def _find_steam_defaults(base_dir: Path) -> Optional[Path]:
    for directory in (base_dir, Path(__file__).resolve().parents[2] / "configs"):
        cand = directory / "art-first-steam-defaults.yaml"
        if cand.is_file():
            return cand.resolve()
    return None


def _load_config_recursive(path: Path, seen: Set[Path]) -> Dict[str, Any]:
    resolved = path.resolve()
    if resolved in seen:
        raise ValueError(f"Circular config extends detected involving: {resolved}")
    seen_next = set(seen)
    seen_next.add(resolved)

    raw = load_json_or_yaml(resolved)
    if not isinstance(raw, dict):
        raise ValueError(f"Config file must parse to a mapping: {resolved}")

    merged: Dict[str, Any] = {}
    extends = raw.get("extends")
    if extends:
        extend_list = [extends] if isinstance(extends, str) else list(extends)
        for ref in extend_list:
            parent_path = _resolve_extend_path(str(ref), resolved.parent)
            parent_cfg = _load_config_recursive(parent_path, seen_next)
            merged = deep_merge(merged, parent_cfg)

    own = {k: v for k, v in raw.items() if k != "extends"}

    # Auto-merge Steam defaults for Steam configs (unless this file IS steam defaults)
    if (
        resolved.name != "art-first-steam-defaults.yaml"
        and (_is_steam_config(own) or _is_steam_config(merged))
    ):
        defaults_path = _find_steam_defaults(resolved.parent)
        if defaults_path is not None and defaults_path not in seen_next:
            steam_defaults = _load_config_recursive(defaults_path, seen_next)
            merged = deep_merge(merged, steam_defaults)

    merged = deep_merge(merged, own)
    return merged


def load_config(path: PathLike) -> Dict[str, Any]:
    """Load a config YAML/JSON file with recursive `extends` and Steam defaults merge."""
    return _load_config_recursive(Path(path), set())


def load_rules(path: Optional[PathLike] = None) -> Dict[str, Any]:
    """Load and validate `data/playtest-rules.v1.2.json`."""
    target = Path(path) if path is not None else DEFAULT_RULES_PATH
    rules = load_rules_json(target)
    validate_rules_integrity(rules)
    return rules
