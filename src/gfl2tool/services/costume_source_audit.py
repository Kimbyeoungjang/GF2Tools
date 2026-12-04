"""Read-only comparison of the two separately captured wardrobe sources.

11101 exposes the doll's current costume state and its 11101 wardrobe map;
11627 may encode a different meaning or reflect another snapshot moment. A mismatch is *not*
proof of corruption, of a fixed packet order, or of staleness.  Never overwrite either source.
"""
from __future__ import annotations

from typing import Any


def compare_costume_sources(document: dict[str, Any]) -> dict[str, Any]:
    """Summarize same-costume-ID state conflicts without mutating the account.

    Do not infer freshness from receipt ordering or infer a part slot from the
    11627 collection.  Return only bounded aggregate counts; never a UID.
    """
    sections = document.get('sections', {})
    statuses = document.get('status', {})
    if (statuses.get('dolls') != 'observed'
            or statuses.get('wardrobe_11627') != 'observed'):
        return {'comparable': False, 'matching': 0, 'conflicting': 0,
                'unknown': 0, 'only_11101': 0, 'only_11627': 0}
    first = sections['dolls']['wardrobe_11101']
    second = sections['wardrobe_11627']
    both = first.keys() & second.keys()
    matching = conflicting = unknown = 0
    for cid in both:
        a, b = first[cid]['state_raw'], second[cid]['state_raw']
        if a is None or b is None:
            unknown += 1
        elif a == b:
            matching += 1
        else:
            conflicting += 1
    return {'comparable': True, 'matching': matching,
            'conflicting': conflicting, 'unknown': unknown,
            'only_11101': len(first.keys() - second.keys()),
            'only_11627': len(second.keys() - first.keys())}
