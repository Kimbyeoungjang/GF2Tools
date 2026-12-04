from gfl2tool.services.equipment_diagnostics import build_equipment_diagnostics


def test_equipment_diagnostics_does_not_guess_missing_source():
    result = build_equipment_diagnostics({}, {}, {1001: {"name_ko": "캐롤릭"}}, owned_doll_ids={1001})
    assert result["rows"][0]["status"] == "not_imported"
    assert result["rows"][0]["attachments"] is None
    assert result["summary"]["without_weapon"] == 0


def test_equipment_diagnostics_reconciles_weapon_and_attachment_links():
    raw = {
        "dolls": {"1001": {"weapon_uid": 50, "common_key_ids": [2, 3], "fixed_key_ids": [3], "expansion_key_ids": []}},
        "weapons_by_uid": {"50": {"uid": 50, "item_id": 123, "equipped_doll_id": 1001}, "100": {"uid": 100, "item_id": 12}},
        "attachments_by_uid": {"10": {"uid": 10, "weapon_uid": 50}, "11": {"uid": 11, "weapon_uid": 999}},
        "common_keys_by_uid": {"20": {"uid": 20, "key_id": 2}},
    }
    catalog = {"weapons": [{"id": 123, "name": "테스트 무기", "weapon_type_code": "HG"}]}
    dolls = {1001: {"name_ko": "테스트 인형", "weapon_type_code": "HG"}}
    result = build_equipment_diagnostics(raw, catalog, dolls)
    row = result["rows"][0]
    assert row["status"] == "ok"
    assert row["weapon"] == "테스트 무기"
    assert row["common_keys"] == 2 and row["attachments"] == 1
    assert result["summary"]["unlinked_attachment_weapon_uids"] == 1
    assert result["summary"]["available_weapons"] == 1


def test_equipment_diagnostics_detects_conflicts_and_weapon_type():
    raw = {"dolls": {"1": {"weapon_uid": 2}, "3": {"weapon_uid": 2}},
           "weapons_by_uid": {"2": {"item_id": 9, "equipped_doll_id": 3}}}
    catalog = {"weapons": [{"id": 9, "weapon_type_code": "RF"}]}
    dolls = {1: {"weapon_type_code": "HG"}, 3: {"weapon_type_code": "RF"}}
    result = build_equipment_diagnostics(raw, catalog, dolls)
    assert all(row["status"] == "needs_check" for row in result["rows"])
    assert len(result["rows"][0]["issues"]) == 3
    assert len(result["rows"][1]["issues"]) == 1


def test_duplicate_legal_key_kind_is_two_physical_instances_not_bad_link():
    raw = {
        'dolls': {'1001': {
            'weapon_uid': 0, 'common_key_ids': [2222], 'common_key_uids': [11, 12],
        }},
        'weapons_by_uid': {},
        'common_keys_by_uid': {'11': {'uid': 11, 'key_id': 2222},
                               '12': {'uid': 12, 'key_id': 2222}},
    }
    result = build_equipment_diagnostics(raw, {}, {1001: {'name_ko': '테스트'}})
    row = result['rows'][0]
    assert row['status'] == 'ok'
    assert row['common_keys'] == 2 and row['common_key_types'] == 1


def test_missing_physical_key_uid_is_reported_without_crash():
    raw = {'dolls': {'1001': {'common_key_ids': [12], 'common_key_uids': [1]}},
           'weapons_by_uid': {}, 'common_keys_by_uid': {}}
    result = build_equipment_diagnostics(raw, {}, {1001: {'name_ko': '테스트'}})
    assert result['rows'][0]['status'] == 'needs_check'
    assert any('UID 1' in issue for issue in result['rows'][0]['issues'])
