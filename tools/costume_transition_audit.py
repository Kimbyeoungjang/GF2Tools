"""Privacy-safe, read-only transitions between 11101 costume observations.

11627 is independent; absence of a 11627 section is *not* evidence that
its contents were erased or became equal to 11101.
"""
from __future__ import annotations

from typing import Any
from gfl2tool.services.costume_part_state import costume_part_choices


def compare_costume_snapshots(before: dict[str, Any], after: dict[str, Any]) -> dict[str, Any]:
    status_before = before.get('status', {})
    status_after = after.get('status', {})
    if status_before.get('dolls') != 'observed' or status_after.get('dolls') != 'observed':
        raise ValueError('two observed doll costume snapshots required')
    original = before['sections']['dolls']['wardrobe_11101']
    updated = after['sections']['dolls']['wardrobe_11101']
    common = original.keys() & updated.keys()
    changed = 0
    unknown = 0
    known_part_changes = {'상의': 0, '하의': 0, '다리': 0}
    for costume in common:
        old = original[costume]['state_raw']
        new = updated[costume]['state_raw']
        if old == new:
            continue
        changed += 1
        a, b = costume_part_choices(old), costume_part_choices(new)
        if a is None or b is None:
            unknown += 1
            continue
        for i, name in enumerate(known_part_changes):
            known_part_changes[name] += int(a[i] != b[i])
    return {
        'source': '11101',
        'compared': len(common),
        'changed_costumes': changed,
        'unknown_part_changes': unknown,
        'changed_parts': known_part_changes,
        'missing_from_after': len(original.keys() - updated.keys()),
        'new_in_after': len(updated.keys() - original.keys()),
        'source_11627_before': status_before.get('wardrobe_11627', 'missing'),
        'source_11627_after': status_after.get('wardrobe_11627', 'missing'),
        'source_11627_comparable_across_snapshots': (
            status_before.get('wardrobe_11627') == 'observed' and
            status_after.get('wardrobe_11627') == 'observed'
        ),
    }
