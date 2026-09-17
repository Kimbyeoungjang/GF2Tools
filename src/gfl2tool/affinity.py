from __future__ import annotations

import json
import math
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from importlib import resources
from typing import Any


@dataclass(frozen=True, slots=True)
class AffinityItem:
    name: str
    base: int
    category: int | None = None
    kind: str = "선물"

    @property
    def category_label(self) -> str:
        return "공용 RAM" if self.category is None else f"선물 종류 {self.category}"


@lru_cache(maxsize=1)
def load_affinity_data() -> dict[str, Any]:
    path = resources.files("gfl2tool.resources").joinpath("affinity.json")
    with path.open("r", encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, dict):
        raise ValueError("결합도 기준 데이터 형식이 올바르지 않습니다.")
    return payload


def normalize_doll_name(value: str | None) -> str:
    """Normalize punctuation/spacing variants without merging distinct Doll IDs."""
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    return "".join(ch for ch in text if ch.isalnum())


@lru_cache(maxsize=1)
def level_requirements() -> dict[int, int]:
    raw = load_affinity_data().get("level_requirements") or {}
    return {int(level): int(points) for level, points in raw.items()}


def stage_capacity(level: int) -> int:
    level = int(level)
    if not 1 <= level <= 9:
        raise ValueError("결합도 레벨은 1~9 범위여야 합니다.")
    return int(level_requirements().get(level, 0))


def required_affinity(current_level: int, target_level: int, current_progress: int = 0) -> int:
    """Return points still required from a level/stage-progress state.

    ``current_progress`` is the amount already filled in the *current* level's
    bar.  Level 9 has no following bar and therefore only accepts zero.
    """
    current_level = int(current_level)
    target_level = int(target_level)
    current_progress = int(current_progress)
    if not 1 <= current_level <= 9 or not 1 <= target_level <= 9:
        raise ValueError("결합도 레벨은 1~9 범위여야 합니다.")
    if target_level < current_level:
        raise ValueError("목표 결합도 레벨은 현재 레벨보다 낮을 수 없습니다.")

    capacity = stage_capacity(current_level)
    if current_progress < 0 or current_progress > capacity:
        raise ValueError(f"현재 단계 결합도는 0~{capacity} 범위여야 합니다.")
    if target_level == current_level:
        return 0

    requirements = level_requirements()
    remaining = int(requirements[current_level]) - current_progress
    for level in range(current_level + 1, target_level):
        remaining += int(requirements[level])
    return max(0, remaining)


def needs_pact(current_level: int, target_level: int) -> bool:
    gate = int(load_affinity_data().get("pact_gate_after_level") or 5)
    return int(current_level) <= gate < int(target_level)


@lru_cache(maxsize=1)
def affinity_items() -> tuple[AffinityItem, ...]:
    payload = load_affinity_data()
    rows: list[AffinityItem] = []
    for raw in payload.get("ram") or []:
        rows.append(
            AffinityItem(
                name=str(raw.get("name") or "RAM"),
                base=int(raw.get("base") or 0),
                category=None,
                kind="RAM",
            )
        )
    for raw in payload.get("gifts") or []:
        category = int(raw.get("category") or 0)
        if not 1 <= category <= 5:
            continue
        rows.append(
            AffinityItem(
                name=str(raw.get("name") or "선물"),
                base=int(raw.get("base") or 0),
                category=category,
                kind="선물",
            )
        )
    return tuple(rows)


@lru_cache(maxsize=1)
def _normalized_preferences() -> dict[str, tuple[float, float, float, float, float]]:
    rows = load_affinity_data().get("preferences") or {}
    out: dict[str, tuple[float, float, float, float, float]] = {}
    for name, raw_values in rows.items():
        values = tuple(float(value) for value in list(raw_values or [])[:5])
        if len(values) != 5:
            continue
        out[normalize_doll_name(str(name))] = values  # type: ignore[assignment]
    return out


@lru_cache(maxsize=1)
def _normalized_preference_aliases() -> dict[str, str]:
    rows = load_affinity_data().get("preference_aliases") or {}
    aliases: dict[str, str] = {}
    if not isinstance(rows, dict):
        return aliases
    for alias, canonical in rows.items():
        alias_key = normalize_doll_name(str(alias))
        canonical_key = normalize_doll_name(str(canonical))
        if alias_key and canonical_key:
            aliases[alias_key] = canonical_key
    return aliases


def preference_profile(doll_name: str | None) -> tuple[tuple[float, float, float, float, float], bool]:
    key = normalize_doll_name(doll_name)
    key = _normalized_preference_aliases().get(key, key)
    profile = _normalized_preferences().get(key)
    if profile is None:
        return (1.0, 1.0, 1.0, 1.0, 1.0), False
    return profile, True


def preference_names() -> tuple[str, ...]:
    rows = load_affinity_data().get("preferences") or {}
    return tuple(str(name) for name in rows)


def gift_multiplier(doll_name: str | None, category: int | None) -> float:
    if category is None:
        return 1.0
    category = int(category)
    if not 1 <= category <= 5:
        raise ValueError("선물 종류는 1~5 범위여야 합니다.")
    profile, _known = preference_profile(doll_name)
    return float(profile[category - 1])


def effective_item_points(item: AffinityItem, doll_name: str | None) -> int:
    multiplier = gift_multiplier(doll_name, item.category)
    return int(round(int(item.base) * multiplier))


def minimum_item_count(remaining_points: int, per_item_points: int) -> int:
    remaining_points = max(0, int(remaining_points))
    per_item_points = int(per_item_points)
    if remaining_points <= 0:
        return 0
    if per_item_points <= 0:
        return 0
    return int(math.ceil(remaining_points / per_item_points))
