"""Best-effort human-readable attachment labels from the verified Table.

IDs in imported attachments.csv encode a `weapon_part_types.id` followed by a
4-digit variant. The suffix has no confirmed meaning and is left untouched.
Effect IDs first refer to `weapon_part_power_map.id`, *not* the effect catalog.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Mapping


@dataclass(frozen=True)
class AttachmentLabels:
    part_type: str
    part_type_id: int | None
    effect: str
    effect_known: bool


class AttachmentLabelIndex:
    def __init__(self, catalog: Mapping[str, object]):
        self.types: dict[int, str] = {}
        self.effects: dict[int, str] = {}
        self.power_map: dict[int, tuple[int, str]] = {}
        for item in catalog.get("mod_types", []) or []:
            if not isinstance(item, dict):
                continue
            try:
                key = int(item.get("id") or 0)
            except (ValueError, TypeError):
                continue
            if key > 0 and item.get("name_ko"):
                self.types[key] = str(item["name_ko"])
        for item in catalog.get("power_effects", []) or []:
            if not isinstance(item, dict):
                continue
            try:
                key = int(item.get("id") or 0)
            except (ValueError, TypeError):
                continue
            if key > 0 and item.get("name_ko"):
                self.effects[key] = str(item["name_ko"])
        for item in catalog.get("power_map", []) or []:
            if not isinstance(item, dict):
                continue
            try:
                key = int(item.get("id") or 0)
                effect_id = int(item.get("effect_id") or 0)
            except (ValueError, TypeError):
                continue
            if key > 0 and effect_id > 0:
                self.power_map[key] = (effect_id, str(item.get("effect_name_ko") or ""))

    def resolve(self, part_id: object, effect_id: object) -> AttachmentLabels:
        try:
            raw_part = int(part_id)
        except (TypeError, ValueError):
            raw_part = 0
        try:
            raw_effect = int(effect_id)
        except (TypeError, ValueError):
            raw_effect = None
        # Fixed 4 digit suffix is an observed encoding pattern in this user's
        # CSV, not an official schema guarantee. Never identify a type unless
        # the exact prefix is explicitly present in the installed catalog.
        type_id = raw_part // 10_000 if raw_part >= 10_000 else None
        name = self.types.get(type_id) if type_id is not None else None
        if raw_effect is None:
            effect_label, known = "효과 미확인", False
        elif raw_effect == 0:
            effect_label, known = "세트 효과 미지정", True
        else:
            raw_match = self.power_map.get(raw_effect)
            if raw_match:
                key, supplied_label = raw_match
                label = self.effects.get(key) or supplied_label
                effect_label, known = (label, True) if label else (f"효과 ID {raw_effect} (미확인)", False)
            else:
                effect_label, known = f"효과 ID {raw_effect} (미확인)", False
        return AttachmentLabels(name or "부착물 유형 미확인", type_id if name else None, effect_label, known)
