"""Read-only summary of captured support formations/chips.

Never infer unknown slot compatibility, absent amplification values or battle buffs.
"""
from __future__ import annotations
from typing import Any


def support_inventory_summary(document: dict[str, Any] | None) -> dict[str, Any]:
    sections = (document or {}).get('sections') or {}
    status = (document or {}).get('status') or {}
    formations_data = sections.get('support_formations')
    chip_data = sections.get('support_chips')
    owned_units = sections.get('support_unit_ids')
    normals = (chip_data or {}).get('normal', {})
    specials = (chip_data or {}).get('special', {})
    normal_assigned: set[str] = set()
    special_assigned: set[str] = set()
    views = []
    special_slots_complete = formations_data is not None
    if formations_data is not None:
        for form in formations_data['formations']:
            normal_uids = [uid for frame in form['frames'].values() for uid in frame['slots'] if uid]
            special_slots_complete = special_slots_complete and form['special_slots'] is not None
            special_uids = [uid for uid in form['special_slots'] or [] if uid]
            normal_assigned.update(normal_uids)
            special_assigned.update(special_uids)
            views.append({
                'position': form['position'],
                'used_capacity': form['used_capacity'],
                'unit_count': sum(unit is not None and bool(unit.get('unit_id')) for unit in form['units']),
                'frame_count': len(form['frames']),
                'normal_slots': len(normal_uids),
                'special_slots': len(special_uids) if form['special_slots'] is not None else None,
                'normal_uids': normal_uids,
                'special_uids': special_uids,
            })
    return {
        'formations_captured': formations_data is not None,
        'chips_captured': chip_data is not None,
        'units_captured': owned_units is not None,
        'level': formations_data.get('level') if formations_data else None,
        'selected_position_raw': formations_data.get('selected_position_raw') if formations_data else None,
        'formations': views,
        'owned_normal': len(normals) if chip_data is not None else None,
        'owned_special': len(specials) if chip_data is not None else None,
        'known_special_levels': sum(1 for chip in specials.values()
                                    if isinstance(chip, dict)
                                    and type(chip.get('current_player_amplification_level')) is int),
        'assigned_normal_unique': len(normal_assigned) if formations_data is not None else None,
        'assigned_special_unique': len(special_assigned) if special_slots_complete else None,
        'free_normal': len(set(normals)-normal_assigned) if chip_data is not None and formations_data is not None else None,
        'free_special': len(set(specials)-special_assigned) if chip_data is not None and special_slots_complete else None,
        'owned_units': len(owned_units) if owned_units is not None else None,
        'status': {key: status.get(key,'missing') for key in ('support_formations','support_chips','support_unit_ids')},
    }
