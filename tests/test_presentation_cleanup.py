"""RC71 presentation cleanup and data revision regression tests."""
from pathlib import Path
from types import SimpleNamespace

import pytest

from gfl2tool.services.inventory_presentation import (
    inventory_doll_entry, item_inventory_reference, item_link_revision,
    remolding_search_text,
)
from gfl2tool.services.inventory_observations import (
    AccountInventoryObservations, affix_display, common_key_evolution,
)


def test_inventory_doll_search_uses_visible_fields_and_preserves_source():
    original = {'name': '클루카이', 'doll_id': 987654, 'factor_label': '정찰',
                'element_label': '탁류', 'search_text': '클루카이 987654'}
    normal = inventory_doll_entry(original)
    assert normal['name'] == '클루카이' and normal['doll_id'] == 987654
    assert '987654' not in normal['search_text']
    assert '탁류' in normal['search_text']
    assert '987654' in inventory_doll_entry(original, developer=True)['search_text']
    assert original['search_text'] == '클루카이 987654'
    missing = {'name': '인형 987654', 'doll_id': 987654}
    assert inventory_doll_entry(missing)['name'] == '이름 없음'
    assert inventory_doll_entry(missing, developer=True)['name'] == '인형 987654'


def test_remolding_search_respects_mode_and_retains_uid():
    row = {'name': '공격강화', 'class_label': '저격', 'attributes': '공격강화 +3',
           'uid': '987654321', 'search_text': '987654321'}
    assert '공격강화 +3' in remolding_search_text(row)
    assert '987654321' not in remolding_search_text(row)
    assert '987654321' in remolding_search_text(row, developer=True)
    assert row['uid'] == '987654321'


def test_item_reference_includes_manual_gift_links_and_ram(tmp_path):
    fake = SimpleNamespace(resolved_links=lambda: {'수동 연결': 99887766, '평범한 RAM': 300003})
    identities, categories, gifts = item_inventory_reference(fake)
    assert 99887766 in gifts and 300003 not in gifts
    assert identities[300003].name == '평범한 RAM'
    assert isinstance(categories, dict)
    path = tmp_path / 'links.json'
    assert item_link_revision(path) is None
    path.write_text('{}')
    before = item_link_revision(path)
    temporary = tmp_path / 'next.json'
    temporary.write_text('{"x":1}')
    temporary.replace(path)
    assert item_link_revision(path) != before
    path.unlink()
    assert item_link_revision(path) is None


def test_unknown_option_codes_are_visible_only_in_developer_mode():
    row = {'stat_code': '9876', 'stat_unit_candidate': 'flat', 'base_stat_milli_candidate': '7000'}
    assert affix_display(row, developer=False)['name'] == '이름 없는 옵션'
    assert affix_display(row)['name'] == '옵션 9876'
    assert affix_display(row, developer=False)['base'] == '7 (후보)'
    key = {'evolution_observation_status': 'structure_candidate',
           'evolution_stat_code_1': '9876', 'evolution_stage_candidate_1': '2'}
    assert common_key_evolution(key, developer=False) == '이름 없는 옵션 2단계 (후보)'
    assert common_key_evolution(key) == '옵션 9876 2단계 (후보)'


def test_doll_detail_does_not_confuse_slot_presence_with_uid_or_level():
    session = {'rows': {'dolls.csv': [{'doll_id': '1', 'weapon_uid': '2'}],
                        'weapons.csv': [{'uid': '2', 'item_id': '3'}],
                        'weapon_slot_observations.csv': [{'weapon_uid': '2', 'wire_position': '1', 'attachment_uid': '4'}],
                        'attachments.csv': [{'uid': '4', 'part_id': '555555'}],
                        'doll_core_slots.csv': [{'doll_id': '1', 'slot': str(i), 'uid': uid} for i, uid in enumerate(('987654', '0', ''), 1)],
                        'doll_key_values.csv': [{'doll_id': '1', 'kind': 'bond_keys', 'position': '1', 'value': '123456'}]}}
    index = AccountInventoryObservations(session)
    normal = index.doll(1, developer=False, name_for=lambda *_: '무기')
    slots = dict(normal['키·스킬'])
    assert [slots[f'코어 슬롯 {i}'] for i in (1, 2, 3)] == ['연결 있음', '빈 슬롯', '미확인']
    assert slots['결약키 1'] == '이름 없음'
    assert '555555' not in dict(normal['장비'])['부착물 위치 1']
    assert '강화' not in dict(normal['장비'])['부착물 위치 1']
    raw = index.doll(1)
    assert dict(raw['키·스킬'])['코어 슬롯 1'] == '987654'
    assert '555555' in dict(raw['장비'])['부착물 위치 1']
    assert '강화' not in dict(raw['장비'])['부착물 위치 1']


def test_qt_remolding_filter_and_selection(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    qt = pytest.importorskip('PySide6.QtWidgets')
    from gfl2tool.qtui.grouped_remoldings import RemoldingGroupedView
    app = qt.QApplication.instance() or qt.QApplication([])
    widget = RemoldingGroupedView({'a': '공격강화'})
    try:
        widget.set_rows([{'name': '공격강화', 'attributes': '공격강화 +3', 'uid': uid, 'main_option_key': 'a'}
                         for uid in ('123456', '987654')])
        group = widget.tree.topLevelItem(0)
        widget.tree.setCurrentItem(group.child(1))
        widget.set_filters(query='공격강화')
        assert widget.tree.currentItem().text(3) == '987654'
        widget.set_filters(query='987654')
        assert widget.tree.topLevelItem(0).childCount() == 0
        widget.set_filters(query='987654', developer=True)
        assert widget.tree.currentItem().text(3) == '987654'
    finally:
        widget.close()
        app.processEvents()


@pytest.mark.parametrize('missing_uid', [False, True])
def test_qt_common_key_counts_independent_of_description(monkeypatch, tmp_path, missing_uid):
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    qt = pytest.importorskip('PySide6.QtWidgets')
    from gfl2tool.qtui.pages.inventory import InventoryPage
    app = qt.QApplication.instance() or qt.QApplication([])
    page = InventoryPage(SimpleNamespace(path=tmp_path/'db'), None, None)
    try:
        page.developer_mode = False
        keys = {'11': {'key_id': 10}, '22': {'key_id': 20}}
        dolls = {'1': {'common_key_ids': [10, 20], 'common_key_uids': [11, 22] + ([33] if missing_uid else [])}}
        catalog = {'common_keys': [{'id': 10, 'name': 'A', 'description': '{0}'}, {'id': 20, 'name': 'B', 'description': '확정'}]}
        tree = page.equipment_trees['common_keys']
        tree.clear()
        page._refresh_key_equipment('common_keys', tree, page.equipment_summaries['common_keys'], catalog, dolls, {1: '인형'}, '', keys)
        assert [tree.topLevelItem(i).text(3) for i in range(2)] == ['—' if missing_uid else '1'] * 2
    finally:
        page.close()
        app.processEvents()


def test_runtime_mode_and_key_count_contract():
    root = Path(__file__).resolve().parents[1] / 'src/gfl2tool/qtui/pages'
    inv = (root / 'inventory.py').read_text()
    optimizer = (root / 'remolding_optimizer.py').read_text()
    assert 'equipped_counts, unresolved_equipment = equipped_key_counts' in inv
    assert 'not unresolved_equipment else' in inv
    assert 'developer=self.developer_mode' in inv
    assert 'set_technical_columns_visible(self.owned, (0,), AppSettings().developer_mode())' in optimizer
    assert 'self._item_reference_cache = (revision, item_inventory_reference(self._item_link_store))' in inv
