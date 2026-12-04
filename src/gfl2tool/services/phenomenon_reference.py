"""Static phenomenon requirements for the remolding planner.

The four positions were cross-checked against 372 historical stage definitions
in Table 1212770 (371 matches; Colphne's flower bud requires Support 9, not 8).
These are factor thresholds, not the six physical slot types or combat effects.
"""
from __future__ import annotations

from collections import defaultdict
from typing import Any

from .account_reference import index
from .remolding_character_fallback import provisional_key_redirects

FACTORS = ("bulwark", "vanguard", "support", "sentinel")
STAGES = ("배아", "떡잎", "꽃눈", "꽃봉오리", "꽃망울", "꽃")
LEVELS = (1, 10, 20, 30, 45, 60)


def static_phenomena(payload: dict, doll_id: int) -> dict[str, dict[str, Any]]:
    """Resolve all six stages by the actual core links, or return no override.

    A malformed/partial table must not replace a complete legacy rule. The
    caller supplies the version-matched account_reference payload.
    """
    link = index(payload, "core_links").get(doll_id)
    core_id = link.get("core_id") if link else None
    if type(core_id) is not int:
        return {}
    core = index(payload, "cores").get(core_id, {})
    ids = core.get("phenomenon_ids")
    if (not isinstance(ids, list) or len(ids) != 6
            or any(type(i) is not int or i <= 0 for i in ids) or len(set(ids)) != 6):
        return {}
    definitions = index(payload, "phenomena")
    result = {}
    for stage, level, pid in zip(STAGES, LEVELS, ids):
        row = definitions.get(pid, {})
        values = row.get("requirements")
        if (row.get("name_ko") != stage or not isinstance(values, list) or len(values) != 4
                or any(type(v) is not int or v < 0 for v in values) or not any(values)):
            return {}
        result[stage] = {
            "phenomenon_id": pid,
            "min_level": level,
            "requirements": {factor: value for factor, value in zip(FACTORS, values) if value},
            "description_ko": row.get("description_ko") if isinstance(row.get("description_ko"), str) else "",
        }
    return result


def character_phenomena(payload: dict, characters: dict, program_dolls: dict) -> dict[str, dict]:
    """Join only unambiguous published Doll identities, not custom display names."""
    if not payload.get("core_links"):
        return {}
    candidates: dict[str, set[int]] = defaultdict(set)
    redirects = provisional_key_redirects(characters, program_dolls)
    for key, char in characters.items():
        did = char.get("dollId")
        if type(did) is int and did in program_dolls and not key.startswith("dummy_"):
            candidates[key].add(did)
    for source, key in redirects.items():
        if not key.startswith("dummy_"):
            candidates[key].add(int(source.split("_", 1)[1]))
    by_id: dict[int, set[str]] = defaultdict(set)
    for key, ids in candidates.items():
        for did in ids:
            by_id[did].add(key)
    output = {}
    for key, ids in candidates.items():
        if len(ids) != 1:
            continue
        did = next(iter(ids))
        if len(by_id[did]) != 1:
            continue
        rows = static_phenomena(payload, did)
        if rows:
            output[key] = rows
    return output
