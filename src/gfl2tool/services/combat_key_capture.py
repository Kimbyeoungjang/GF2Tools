"""Read only observed key slots from an explicitly supplied validated bundle.

No missing slot is converted to zero. Source links are not proof of actual
combat activation. UID values are validated but omitted from this projection.
"""
from collections import Counter

from .combat_key_catalog import KEY_CATALOG
from .combat_key_effects import REVISION, key_effect_rules, unmodeled_key_ids, key_confirmation_template
from .combat_key_events import key_event_rules
from .panel_calculation import VALIDATED_PANEL_REFERENCE

_KINDS = {'fixed_keys': (1, 3), 'common_keys': (2, 3), 'bond_keys': (4, 1),
          'expansion_keys': (3, 1)}
_UID_KINDS = {'common_keys': 'common_uids', 'bond_keys': 'bond_uids'}


def current_key_projection(bundle, *, revision, doll_ids):
    if revision != REVISION or bundle.manifest.get('reference_data', {}).get('sha256') != VALIDATED_PANEL_REFERENCE:
        raise ValueError('검증된 리비전의 계정 CSV 필요')
    if (not isinstance(doll_ids, list) or not 1 <= len(doll_ids) <= 128 or
            any(type(i) is not int or i <= 0 for i in doll_ids) or len(set(doll_ids)) != len(doll_ids)):
        raise ValueError('인형 ID 1~128개 필요, 중복 불가')
    requested = set(doll_ids)
    slots, inventory, uses = {}, {}, Counter()
    for row in bundle.rows['common_keys.csv']:
        uid = row['uid']
        if not uid or uid in inventory:
            raise ValueError('키 개체 소유권 중복 또는 누락')
        inventory[uid] = (int(row['key_id']), int(row['key_type']))
    for row in bundle.rows['doll_key_values.csv']:
        did, kind, pos = int(row['doll_id']), row['kind'], int(row['position'])
        slot = (did, kind, pos)
        if slot in slots:
            raise ValueError('키 슬롯 중복')
        slots[slot] = row['value']
        if kind in _UID_KINDS.values() and row['value'] not in ('', '0'):
            uses[row['value']] += 1
    reviewed = key_effect_rules()
    event_rules = key_event_rules()
    output = {}
    for did in sorted(requested):
        rows = []
        for kind, (typ, count) in _KINDS.items():
            # No extra expansion/special slot is inferred from source catalog.
            positions = sorted(set(range(1, count+1)) | {p for d, k, p in slots if d == did and k == kind})
            for pos in positions:
                raw = slots.get((did, kind, pos))
                uid = slots.get((did, _UID_KINDS.get(kind), pos))
                row = {'kind': kind, 'position': pos, 'key_id': None, 'skill_id': None}
                if raw in (None, ''):
                    row['status'] = 'unobserved'
                elif raw == '0':
                    row['status'] = 'empty_observed' if uid in (None, '', '0') else 'unresolved'
                elif not raw.isdecimal() or int(raw) not in KEY_CATALOG:
                    row['status'] = 'unresolved'
                else:
                    kid = int(raw)
                    key_type, sid, prop, owner, parent = KEY_CATALOG[kid]
                    row.update(key_id=kid, skill_id=sid or None, base_property_id=prop or None,
                               parent_key_id=parent or None, source_doll_id=owner or None)
                    allowed_type = key_type == typ or kind == 'expansion_keys' and key_type == 5
                    owner_valid = kind == 'common_keys' or not owner or owner == did
                    uid_valid = kind not in _UID_KINDS or uid in inventory and uses[uid] == 1 and inventory[uid] == (kid, key_type)
                    if not (allowed_type and owner_valid and uid_valid):
                        row['status'] = 'unresolved'
                    else:
                        row['status'] = 'observed_link'
                        row['effect_status'] = ('partial' if unmodeled_key_ids([kid]) else 'reviewed') if kid in reviewed else 'event_reviewed' if kid in event_rules else 'unreviewed' if sid else 'no_direct_skill_reference'
                rows.append(row)
        linked = [r['key_id'] for r in rows if r['status'] == 'observed_link']
        combat_ids = None
        if all(r['status'] in ('observed_link', 'empty_observed') for r in rows):
            try:
                key_confirmation_template(linked)
            except ValueError:
                pass
            else:
                combat_ids = linked
        output[str(did)] = {'slots': rows, 'observed_key_ids': linked, 'complete_observed_key_ids': combat_ids,
                            'missing_or_unresolved_slots': sum(r['status'] in ('unobserved', 'unresolved') for r in rows)}
    return {'revision': revision, 'dolls': output,
            'scope': 'observed model and skill links; no inference of unlock, activation, skill replacement, missing special-key slots or panel effect'}
