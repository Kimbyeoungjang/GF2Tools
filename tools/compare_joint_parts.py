"""Show the RC43 synthetic joint-part allocation counterexample, without CSVs."""
from __future__ import annotations

import json
from decimal import Decimal

from gfl2tool.services.account_reference import empty_reference
from gfl2tool.services.joint_part_audit import compare_joint_parts


def make_case():
    payload = empty_reference()
    payload.update(
        source_table_version='1212770',
        doll_base_properties=[
            {'id': 1, 'property_raw': {'2': 100, '3': 100, '5': 100}},
            {'id': 2, 'property_raw': {'2': 1000, '3': 100, '5': 100}},
        ],
        doll_level_rates=[{'id': 60, 'property_raw': {'2': 1000, '3': 1000, '5': 1000}}],
        weapon_models=[{'id': 123, 'weapon_type_id': 4, 'property_raw': {'2': 100}}],
        weapon_level_rates=[{'id': 60, 'property_raw': {'2': 1000, '3': 1000, '5': 1000}}],
        part_models=[{'id': 11, 'part_type_id': 1}],
        part_types=[{'id': 1, 'slot_type_raw': 1, 'weapon_type_id': 4}],
    )
    def part(owner, packed):
        return {'part_id': 11, 'weapon_uid': owner, 'state_raw': 0,
                'effect_id': 0, 'packed_stats': packed, 'packed_calibration': 0}
    account = {
        'dolls': {'1': {'weapon_uid': 81}, '2': {'weapon_uid': 82}},
        'weapons_by_uid': {
            '81': {'item_id': 123, 'level': 60, 'equipped_doll_id': 1},
            '82': {'item_id': 123, 'level': 60, 'equipped_doll_id': 2},
        },
        'attachments_by_uid': {
            'a': part(81, 0), 'b': part(82, 0),
            'c': part(0, (29 * 256 + 200) << 16),
        },
    }
    return payload, account


def main():
    payload, account = make_case()
    report = compare_joint_parts(payload, account, [(1, 60), (2, 60)])
    print(json.dumps(report, ensure_ascii=False, indent=2,
                     default=lambda obj: str(obj) if isinstance(obj, Decimal) else TypeError()))
    if report['status'] != 'exact' or report['greedy_total'] != 1340 or report['team_total'] != 1520:
        raise SystemExit('RC43 expected comparison mismatch')


if __name__ == '__main__':
    main()
