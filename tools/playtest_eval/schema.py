"""Core schema constants, enums, and rounding utilities for playtest_eval.

Aligned 100% with data/playtest-rules.v1.2.json and Contract C2.
Pure Python 3.9+ standard library (zero third-party dependencies).
"""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path
from typing import Any, Dict, Iterable, Mapping, Optional, Sequence, Tuple

RULES_VERSION: str = "1.2"
SCORING_VERSION_SCHEME_A: str = "v2.1-art-first"
SCORING_VERSION_RULES: str = "v2.1-scheme-a"
SCORING_VERSION_EQUAL: str = "v2.0-equal"

WEIGHTS_SCHEME_A: Dict[str, int] = {
    "D11A": 30,
    "D3": 8,
    "D1": 6,
    "D5": 6,
    "D6": 6,
    "D7": 5,
    "D8": 4,
    "D9": 3,
    "D12": 10,
    "D2": 6,
    "D10": 6,
    "D4": 5,
    "D11B": 5,
}

ALL_DIMS: Tuple[str, ...] = tuple(WEIGHTS_SCHEME_A.keys())

CANONICAL_DIM_ORDER: Tuple[str, ...] = (
    "D1",
    "D2",
    "D3",
    "D4",
    "D5",
    "D6",
    "D7",
    "D8",
    "D9",
    "D10",
    "D11A",
    "D11B",
    "D12",
)

LEGACY_12_DIMS: Tuple[str, ...] = (
    "D1",
    "D2",
    "D3",
    "D4",
    "D5",
    "D6",
    "D7",
    "D8",
    "D9",
    "D10",
    "D11",
    "D12",
)

GROUPS_SCHEME_A: Dict[str, Dict[str, Any]] = {
    "art": {
        "weight": 38,
        "dims": ("D11A", "D3"),
    },
    "gameplay": {
        "weight": 30,
        "dims": ("D1", "D5", "D6", "D7", "D8", "D9"),
    },
    "uxtech": {
        "weight": 32,
        "dims": ("D12", "D2", "D10", "D4", "D11B"),
    },
}

D11A_SUB_WEIGHTS: Dict[str, int] = {
    "A1": 20,
    "A2": 20,
    "A3": 20,
    "A4": 15,
    "A5": 10,
    "A6": 15,
}

D11A_SUBANCHORS: Tuple[str, ...] = tuple(D11A_SUB_WEIGHTS.keys())

ART_CONCEPT_ITEMS: Tuple[str, ...] = ("A1", "A2", "A3", "A6")
ART_CONCEPT_WEIGHTS: Dict[str, int] = {
    "A1": 20,
    "A2": 20,
    "A3": 20,
    "A6": 15,
}

SUBJECTIVE_DIMS: Tuple[str, ...] = ("D3", "D10", "D11A", "D11B")
BOT_SUBJECTIVE_CAP: float = 4.0
BOT_ONLY_CEILING: float = 4.51

EVIDENCE_CAPS: Dict[str, Optional[float]] = {
    "E3": 5.0,
    "E2": 4.5,
    "E1": 3.5,
    "E0": None,
}

MISSING_SUBMETRIC_CAPS: Dict[str, float] = {
    "D1": 4.5,
    "D7": 4.5,
    "D9": 4.5,
    "D12": 4.0,
    "D11A": 3.5,
}

REVIEW_DELTA_MEAN_MAX: float = 0.3
REVIEW_DELTA_ITEM_MAX: float = 1.0

STATUS_ENUM: Tuple[str, ...] = (
    "pass",
    "fail",
    "untested",
    "warning",
    "not_applicable",
)

BLOCKING_STATUSES: Tuple[str, ...] = ("fail", "untested")

PLATFORM_PROFILES: Tuple[str, ...] = (
    "internal",
    "poki",
    "ios",
    "wechat",
    "wechat_ua",
    "steam_demo",
    "steam_release",
)

STEAM_STAGES: Tuple[str, ...] = ("S0", "S1", "S2")

UNIVERSAL_CORE_DIMS: Tuple[str, ...] = ("D1", "D2", "D11A", "D12")

VALID_GENRES: Tuple[str, ...] = (
    "action",
    "platformer",
    "shooter",
    "card-rpg",
    "tower-defense",
    "management",
    "survival-crafting",
    "puzzle",
    "narrative",
    "pvp-party",
)

GENRE_ALIASES: Dict[str, str] = {
    "roguelite": "action",
    "roguelike": "action",
    "bullet-heaven": "action",
    "survivors": "action",
    "arpg": "action",
    "hack-and-slash": "action",
    "beat-em-up": "action",
    "metroidvania": "platformer",
    "side-scroller": "platformer",
    "parkour": "platformer",
    "precision-platformer": "platformer",
    "fps": "shooter",
    "tps": "shooter",
    "twin-stick": "shooter",
    "shmup": "shooter",
    "shoot-em-up": "shooter",
    "extraction-shooter": "shooter",
    "card": "card-rpg",
    "deckbuilder": "card-rpg",
    "dbg": "card-rpg",
    "rpg": "card-rpg",
    "jrpg": "card-rpg",
    "turn-based": "card-rpg",
    "turnbased": "card-rpg",
    "srpg": "card-rpg",
    "tactics": "card-rpg",
    "td": "tower-defense",
    "auto-battler": "tower-defense",
    "autobattler": "tower-defense",
    "auto-chess": "tower-defense",
    "base-defense": "tower-defense",
    "sim": "management",
    "simulation": "management",
    "tycoon": "management",
    "city-builder": "management",
    "factory": "management",
    "colony-sim": "management",
    "idle": "management",
    "strategy": "management",
    "survival": "survival-crafting",
    "sandbox": "survival-crafting",
    "crafting": "survival-crafting",
    "open-world-survival": "survival-crafting",
    "logic": "puzzle",
    "match3": "puzzle",
    "match-3": "puzzle",
    "sokoban": "puzzle",
    "casual": "puzzle",
    "physics-puzzle": "puzzle",
    "visual-novel": "narrative",
    "vn": "narrative",
    "avg": "narrative",
    "adventure": "narrative",
    "interactive-fiction": "narrative",
    "walking-sim": "narrative",
    "dating-sim": "narrative",
    "pvp": "pvp-party",
    "competitive": "pvp-party",
    "moba": "pvp-party",
    "fighting": "pvp-party",
    "party": "pvp-party",
    "co-op": "pvp-party",
    "coop": "pvp-party",
    "battle-royale": "pvp-party",
    "sports": "pvp-party",
    "racing": "pvp-party",
}


def normalize_genre(raw: Optional[str], default: str = "action") -> str:
    """Normalize a genre string or alias to one of the 10 canonical VALID_GENRES."""
    if not isinstance(raw, str):
        return default
    text = raw.strip().lower()
    if not text:
        return default
    kebab = text.replace("_", "-").replace(" ", "-")
    if text in VALID_GENRES:
        return text
    if kebab in VALID_GENRES:
        return kebab
    if text in GENRE_ALIASES:
        return GENRE_ALIASES[text]
    if kebab in GENRE_ALIASES:
        return GENRE_ALIASES[kebab]
    return default

STEAM_EXTERNAL_ACTION_NOTICE: str = (
    "放行不等于批准。Steamworks、付 $100、开商店页、上传构建、报名 Next Fest、发售，"
    "均须「制作人 / 项目负责人（Owner）」逐次批准。"
)

STEAM_VETO_PREFIX_MAP: Dict[str, str] = {
    "error_or_crash": "v01_error_or_crash",
    "lookalike_majority": "v02_lookalike_majority",
    "ai_watermark_or_garbled_text": "v03_ai_watermark_or_garbled_text",
    "chinese_only_ui": "v04_chinese_only_ui",
    "d11a_below_floor_or_core_untested": "v05_d11a_below_floor_or_core_untested",
    "active_p0_or_blocking_bug": "v06_active_p0_or_blocking_bug",
    "ai_disclosure_missing_or_false": "v07_ai_disclosure_missing_or_false",
    "capsule_disallowed_content": "v08_capsule_disallowed_content",
    "screenshots_or_trailer_invalid": "v09_screenshots_or_trailer_invalid",
    "store_build_mismatch": "v10_store_build_mismatch",
    "install_launch_exit_fail": "v11_install_launch_exit_fail",
    "review_prompt_ads_paid_demo": "v12_review_prompt_ads_paid_demo",
    "blockchain_or_unlicensed_assets": "v13_blockchain_or_unlicensed_assets",
    "input_incomplete": "v14_input_incomplete",
    "first_2h_softlock_or_retention_fail": "v15_first_2h_softlock_or_retention_fail",
}

STEAM_VETO_STAGE_APPLICABILITY: Dict[str, Tuple[str, ...]] = {
    "S0": (
        "lookalike_majority",
        "ai_watermark_or_garbled_text",
        "ai_disclosure_missing_or_false",
        "capsule_disallowed_content",
        "screenshots_or_trailer_invalid",
        "blockchain_or_unlicensed_assets",
    ),
    "S1": (
        "error_or_crash",
        "lookalike_majority",
        "ai_watermark_or_garbled_text",
        "chinese_only_ui",
        "d11a_below_floor_or_core_untested",
        "active_p0_or_blocking_bug",
        "ai_disclosure_missing_or_false",
        "capsule_disallowed_content",
        "screenshots_or_trailer_invalid",
        "store_build_mismatch",
        "install_launch_exit_fail",
        "review_prompt_ads_paid_demo",
        "blockchain_or_unlicensed_assets",
        "input_incomplete",
    ),
    "S2": tuple(STEAM_VETO_PREFIX_MAP.keys()),
}

DEFAULT_RULES_PATH: Path = (
    Path(__file__).resolve().parents[2] / "data" / "playtest-rules.v1.2.json"
)


def round_half_up(value: Optional[float], digits: int = 2) -> Optional[float]:
    """Snap to 6 decimals first, then round half-up to `digits` decimal places.

    Matches the frontend JS Contract C2 display rounding specification.
    """
    if value is None:
        return None
    snapped = round(float(value), 6)
    dec = Decimal(f"{snapped:.6f}")
    if digits <= 0:
        quant = Decimal("1")
    else:
        quant = Decimal("1." + "0" * digits)
    return float(dec.quantize(quant, rounding=ROUND_HALF_UP))


def round_to_half(value: Optional[float]) -> Optional[float]:
    """Round a score to the nearest 0.5 step using half-up semantics."""
    if value is None:
        return None
    doubled = round_half_up(float(value) * 2.0, 0)
    return doubled / 2.0 if doubled is not None else None


def combine_statuses(statuses: Iterable[str]) -> str:
    """Resolve overall status with strict priority: fail > untested > pass.

    `warning` and `not_applicable` never block and do not downgrade `pass`.
    """
    seen = set()
    for st in statuses:
        if st not in STATUS_ENUM:
            raise ValueError(f"Unknown status value: {st!r}")
        seen.add(st)
    if "fail" in seen:
        return "fail"
    if "untested" in seen:
        return "untested"
    return "pass"


def load_rules_json(path: Optional[Path | str] = None) -> Dict[str, Any]:
    """Load the single-source-of-truth rules JSON file."""
    target = Path(path) if path is not None else DEFAULT_RULES_PATH
    with target.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"Rules file must contain a JSON object: {target}")
    return data


def validate_rules_integrity(rules: Mapping[str, Any]) -> None:
    """Verify key invariants of a loaded rules dictionary."""
    weights = rules.get("scheme_a_weights", WEIGHTS_SCHEME_A)
    if sum(weights.values()) != 100:
        raise ValueError(f"scheme_a_weights must sum to 100, got {sum(weights.values())}")
    sub_weights = rules.get("d11a_sub_weights", D11A_SUB_WEIGHTS)
    if sum(sub_weights.values()) != 100:
        raise ValueError(f"d11a_sub_weights must sum to 100, got {sum(sub_weights.values())}")


def get_core_dims(
    rules: Optional[Mapping[str, Any]] = None,
    genre: Optional[str] = None,
    config: Optional[Mapping[str, Any]] = None,
) -> Tuple[str, ...]:
    """Return non-excludable core dimensions for a genre/config."""
    core: list[str] = []
    if config and isinstance(config.get("core_dims"), Sequence) and not isinstance(config.get("core_dims"), str):
        core.extend(str(d) for d in config["core_dims"])
    if genre and rules and isinstance(rules.get("genres"), Mapping):
        norm_genre = normalize_genre(str(genre))
        g_spec = rules["genres"].get(norm_genre)
        if isinstance(g_spec, Mapping) and isinstance(g_spec.get("core_dims"), Sequence):
            for d in g_spec["core_dims"]:
                if str(d) not in core:
                    core.append(str(d))
    if not core:
        core.extend(UNIVERSAL_CORE_DIMS)
    else:
        for must_dim in ("D11A", "D12"):
            if must_dim not in core:
                core.append(must_dim)
    return tuple(core)
