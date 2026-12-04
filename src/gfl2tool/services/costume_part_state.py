"""Read-only, conservative interpretation of observed costume state packing.

In the same account between 2026-11-21 and 2026-11-22, doll 1078's
costume_state_raw changed from 819 (0x333) to 273 (0x111) when the player
changed three avatar parts from third to first. This is strong evidence for
three packed four-bit choices. The 2026-11-22 follow-up captured mixed selections: upper=1, lower=2,
legs=3 produced 801 (0x321). This supports low-to-high nibble order:
upper, lower, legs. It is not a costume unlock formula.
"""
from __future__ import annotations


def costume_part_choices(raw: object) -> tuple[int, int, int] | None:
    """Return (upper, lower, legs) for the observed three-part model.

    Do not parse four-part or zero-padded variants without evidence.
    """
    if type(raw) is not int or not 0x111 <= raw <= 0x333:
        return None
    parts = tuple((raw >> (4 * pos)) & 0xf for pos in range(3))
    return parts if all(part in (1, 2, 3) for part in parts) else None


def format_costume_parts(raw: object) -> str:
    parts = costume_part_choices(raw)
    if parts is None:
        return '미확인' if raw is None else f'원시 {raw} · 미해독'
    return f'상의 {parts[0]} / 하의 {parts[1]} / 다리 {parts[2]}'
