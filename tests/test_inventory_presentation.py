from gfl2tool.services.inventory_presentation import (
    key_family, item_category, item_sort_key, concise_observation, technical_label,
)


def test_inventory_family_and_category_filters():
    assert key_family({"source": "기준·파생키"}) == "파생키"
    assert key_family({"key_family": "combined"}) == "결합키"
    assert key_family({}) == "기타"
    assert item_category(None, 300003, set(), 122) == "RAM"
    assert item_category(None, 300006, {300006}, 122) == "선물"
    assert item_category("재화", 2, set(), 1) == "재화"
    assert item_category("재료", 123, set(), 172) == "요리"
    assert item_category("소자", 123, set(), 202) == "협동대열"
    assert item_category(None, 42, set()) == "이름 없음"


def test_quantity_sort_and_display_only_uncertainty():
    rows = [("가", 2, 1), ("나", 10, 2), ("다", 0, 3)]
    assert [r[1] for r in sorted(rows, key=lambda r: item_sort_key("quantity_desc", *r))] == [10, 2, 0]
    raw = "공격력 +4%\n효과명 미해석 보유 시 피해 증가"
    assert concise_observation(raw) == "공격력 +4%\n[효과명] 보유 시 피해 증가\n※ 일부 효과명은 확인이 필요합니다."
    assert concise_observation(raw, True) == raw
    assert concise_observation("10 (후보)") == "10*"
    assert concise_observation("미확인") == "—"
    assert technical_label("무기 UID") and not technical_label("공격력")


def test_modern_set_id_is_not_a_legacy_power_map_id():
    from gfl2tool.services.attachment_labels import AttachmentLabels
    from gfl2tool.services.inventory_presentation import attachment_effect_name
    legacy = AttachmentLabels("조준경", 1, "다른 세트", True)
    assert attachment_effect_name({"normalized_affixes": [], "effect_id": 2, "set_name_candidate": "실제 후보"}, legacy) == "실제 후보*"
    assert attachment_effect_name({"normalized_affixes": [], "effect_id": None}, legacy) == "—"
    assert attachment_effect_name({"effect_id": 2}, legacy) == "다른 세트"


def test_search_does_not_match_hidden_fields_in_normal_mode():
    from gfl2tool.services.inventory_presentation import equipment_search_text
    values = ["무기", "999001", "881122", "60", "1", "클루카이", "AR", "5", "내부 출처"]
    text = equipment_search_text("weapons", values, "공격력", extra=("raw-extra",))
    assert "클루카이" in text and "공격력" in text
    assert all(x not in text for x in ("999001", "881122", "내부 출처", "raw-extra"))
    text = equipment_search_text("weapons", values, developer=True, extra=("raw-extra",))
    assert all(x in text for x in ("999001", "881122", "내부 출처", "raw-extra"))
    assert "991122" not in equipment_search_text("attachments", ["조준경", "991122", "—", "위상 타격", "229911"])


def test_exact_attachment_names_and_absent_set_distinction():
    from gfl2tool.services.inventory_presentation import attachment_model_name, attachment_effect_name
    from gfl2tool.services.loadout_reference import bundled_compatibility
    from gfl2tool.services.attachment_labels import AttachmentLabels
    catalog = bundled_compatibility()
    assert len(catalog['parts']) == 780
    for ident, (_, name) in catalog['parts'].items():
        assert attachment_model_name(ident, catalog) == name
    assert attachment_model_name(10119999, catalog) == '이름 없음'
    assert attachment_model_name(10119999, catalog, developer=True) == '부착물 10119999'
    assert attachment_model_name(10111121, {}) == '이름 없음'
    legacy = AttachmentLabels('조준경', 1, '다른 세트', True)
    row = {'normalized_affixes': [], 'set_name_candidate': '잘못된 이전 값'}
    assert attachment_effect_name(row, legacy, set_observation={'status':'no_static_set_plan'}) == '세트 효과 없음'
    assert attachment_effect_name(row, legacy, set_observation={'status':'field_absent_with_set_plan'}) == '—'
    assert attachment_effect_name(row, legacy, set_observation={'status':'screen_corroborated_set_id_candidate','set_name_ko':'위상 타격'}) == '위상 타격*'


def test_reference_view_does_not_fall_back_to_unrelated_catalog(monkeypatch, tmp_path):
    from types import SimpleNamespace
    from gfl2tool.services import account_v35, account_reference_bridge, loadout_reference
    from gfl2tool.services.inventory_presentation import attachment_reference_view
    from gf2_account_import import reference_data
    part = {'uid':1,'part_model_id':10111121,'weapon_uid':0,'status':'no_static_set_plan'}
    session = {'reference_data':{'sha256':'a'*64},'semantics':{'attachment_sets':{'parts':[part]}}}
    repo = SimpleNamespace(path=tmp_path/'db')
    monkeypatch.setattr(account_v35, 'read_saved_v35', lambda _: session)
    monkeypatch.setattr(account_reference_bridge, 'reference_for_identity', lambda identity, root: None)
    assert attachment_reference_view(repo) == ({}, {'1':part})
    monkeypatch.setattr(account_reference_bridge, 'reference_for_identity', lambda identity, root: tmp_path/'index')
    monkeypatch.setattr(reference_data, 'load_index', lambda _: SimpleNamespace(sha256='a'*64))
    def unavailable(*args):
        raise ValueError('wrong identity')
    monkeypatch.setattr(loadout_reference, 'resolve_compatibility', unavailable)
    assert attachment_reference_view(repo) == ({}, {'1':part})
    expected = {'parts':{'10111121':[1011,'조준경']}}
    monkeypatch.setattr(loadout_reference, 'resolve_compatibility', lambda *args: expected)
    assert attachment_reference_view(repo) == (expected, {'1':part})
    monkeypatch.setattr(account_v35, 'read_saved_v35', lambda _: None)
    assert attachment_reference_view(repo) == ({}, {})
