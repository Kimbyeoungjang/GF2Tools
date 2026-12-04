"""Conservative remolding identities for Dolls without a hand-authored rule.

The program Doll catalog knows a Doll's duty, *not* its elemental attack,
individual remolding slots, skill tags, or phenomenon thresholds.  Never infer
those facts from another Doll of the same duty.  A 4+2 distribution is only an
editable starting point, not a claim about the game's exact requirements.
"""
from __future__ import annotations

import re
from typing import Any, Iterable


_DUTY_NAMES = {
    "센티널": "sentinel", "센티넬": "sentinel", "뱅가드": "vanguard",
    "불워크": "bulwark", "서포트": "support",
}
_DUTY_CODES = {
    "suppress": "sentinel", "scout": "vanguard",
    "guard": "bulwark", "assist": "support",
}
_DUTY_IDS = {1: "bulwark", 2: "vanguard", 3: "support", 4: "sentinel"}
# This order is an editable, class-based starting point.  It is NOT an exact
# slot requirement and is never used to calculate phenomenon thresholds.
_ROLE_FAMILIES = {
    "sentinel": ("sentinel", "vanguard", "bulwark"),
    "vanguard": ("vanguard", "sentinel", "bulwark"),
    "bulwark": ("bulwark", "support", "sentinel"),
    "support": ("support", "bulwark", "sentinel"),
}
# Typical allocations across the existing rule catalog, *not* confirmed
# information about the newly released Doll. Bulwarks more often use 3+2+1.
_ROLE_STARTING_COUNTS = {
    "sentinel": (4, 2, 0),
    "vanguard": (4, 2, 0),
    "bulwark": (3, 2, 1),
    "support": (4, 2, 0),
}


def _ascii_key(value: object) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


def _known_aliases(characters: dict[str, dict[str, Any]]) -> tuple[dict[str, str], dict[str, str]]:
    names: dict[str, str] = {}
    resource_keys: dict[str, str] = {}
    for key, char in characters.items():
        resource_keys.setdefault(_ascii_key(key), key)
        for field in ("nameKR", "phenomenonSourceName"):
            name = str(char.get(field) or "").strip()
            if name:
                names.setdefault(name, key)
    return names, resource_keys


def _exact_rule_key(meta: dict[str, Any], names: dict[str, str], keys: dict[str, str]) -> str:
    name = str(meta.get("name_ko") or meta.get("name") or "").strip()
    resource_key = _ascii_key(meta.get("resource_name"))
    candidates = [resource_key]
    for suffix in ("ssr", "sr", "r"):
        if resource_key.endswith(suffix):
            candidates.append(resource_key[:-len(suffix)])
    # Resource names are a more stable identity than translated display names.
    # Variants may share a localized name; prefer the explicit resource token.
    return next((keys[value] for value in candidates if value in keys), "") or names.get(name, "")


def provisional_key_redirects(
    exact: dict[str, dict[str, Any]], program_dolls: dict[int, dict[str, Any]],
) -> dict[str, str]:
    """Map an old provisional Doll ID key to its newly published exact rule."""
    names, keys = _known_aliases(exact)
    redirects = {}
    for did, meta in program_dolls.items():
        target = _exact_rule_key(meta, names, keys)
        if target:
            redirects[f"doll_{int(did)}"] = target
    return redirects


def duty_from_catalog(meta: dict[str, Any]) -> str:
    explicit = _ascii_key(meta.get("doll_type") or meta.get("dollType"))
    if explicit in _ROLE_FAMILIES:
        return explicit
    code = str(meta.get("duty_code") or "").strip().lower()
    if code in _DUTY_CODES:
        return _DUTY_CODES[code]
    ko = str(meta.get("duty_ko") or "").strip()
    if ko in _DUTY_NAMES:
        return _DUTY_NAMES[ko]
    try:
        return _DUTY_IDS.get(int(meta.get("duty_id")), "")
    except (TypeError, ValueError):
        return ""


def _element_from_catalog(meta: dict[str, Any], elements: set[str]) -> str:
    # Current program_dolls.json has NO element field. Only accept a
    # future explicitly typed, recognized element, never guess 'physical'.
    for field in ("element_type", "elementType"):
        value = str(meta.get(field) or "").strip().lower()
        if value in elements:
            return value
    return ""


def extend_with_uncatalogued_characters(
    characters: dict[str, dict[str, Any]],
    program_dolls: dict[int, dict[str, Any]],
    owned_rows: Iterable[dict[str, Any]] = (),
    *,
    known_elements: Iterable[str] = (),
) -> dict[str, dict[str, Any]]:
    """Add provisional profiles without altering published character rules.

    A stable `doll_<id>` key avoids accidental collisions when names or
    translations change. A profile can later be overridden through the same
    editor/SQLite table used for manually defined characters.
    """
    result = dict(characters)
    names, keys = _known_aliases(result)
    raw_rows = {int(did): dict(row) for did, row in program_dolls.items() if int(did) > 0}
    for row in owned_rows:
        try:
            did = int(row.get("doll_id") or 0)
        except (ValueError, TypeError):
            continue
        if did > 0:
            raw_rows.setdefault(did, {"name_ko": row.get("name")})

    for did, meta in sorted(raw_rows.items()):
        name = str(meta.get("name_ko") or meta.get("name") or "").strip()
        # Never shadow an exact, hand-authored rule with an approximate profile.
        if _exact_rule_key(meta, names, keys):
            continue
        key = f"doll_{did}"
        if key in result:
            continue
        role = duty_from_catalog(meta)
        families = _ROLE_FAMILIES.get(role, ())
        slots = [
            {"factorType": factor, "count": count}
            for factor, count in zip(families, _ROLE_STARTING_COUNTS.get(role, ()))
            if count > 0
        ]
        result[key] = {
            "id": 100_000 + did,
            "dollId": did,
            "key": key,
            "nameKR": name or f"인형 {did}",
            "dollType": role,
            "elementType": _element_from_catalog(meta, set(known_elements)),
            "slotTypes": list(families),
            "imagoformType": None,
            "customSlotDistribution": slots,
            "tags": [],
            "profileSource": "role_fallback" if role else "manual_required",
        }
    return result
