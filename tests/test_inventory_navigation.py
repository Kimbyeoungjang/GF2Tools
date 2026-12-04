"""Inventory tabs, selection safety and recommendation preflight."""
from pathlib import Path
from types import SimpleNamespace

import pytest

from gfl2tool.services.formation_loadouts import FormationLoadouts

ROOT = Path(__file__).resolve().parents[1] / 'src/gfl2tool/qtui'


def test_empty_formation_is_not_a_calculable_source():
    engine = SimpleNamespace(current=lambda: {}, captured=lambda: {}, read=lambda store: None,
                             validate=lambda draft: draft)
    valid, unavailable = FormationLoadouts.available_sources(engine, None)
    assert valid == []
    assert set(unavailable) == {'current', 'captured', 'saved'}
    assert '인형을 먼저 배치' in unavailable['current']
    assert '장비 계획' in unavailable['saved']


def test_missing_saved_source_does_not_block_current_or_captured():
    draft = {'1': {'weapon': None, 'parts': {}, 'keys': [None] * 3}}
    engine = SimpleNamespace(current=lambda: draft, captured=lambda: draft,
                             read=lambda store: None, validate=lambda data: data)
    valid, unavailable = FormationLoadouts.available_sources(engine, None)
    assert valid == ['current', 'captured']
    assert set(unavailable) == {'saved'}


def test_inventory_navigation_and_initial_visibility_contract():
    source = (ROOT / 'pages/inventory.py').read_text(encoding='utf-8')
    assert 'self._connect_signals()\n        self._kind_changed()' in source
    assert 'self._tab_searches[self._active_kind] = self.search.text()' in source
    assert 'self.search.setText(self._tab_searches.get(kind, ""))' in source
    assert 'self.doll_actions.setText("인형 관리")' in source
    assert 'self.doll_actions.setVisible(is_dolls)' in source
    assert 'self.export_logger.setVisible(is_remoldings)' in source
    assert 'self.doll_groups.clear_selection()\n        self._doll_selected({})' in source


def test_native_inventory_tab_search_and_hidden_selection(monkeypatch, tmp_path):
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    qt = pytest.importorskip('PySide6.QtWidgets')
    from gfl2tool.qtui.pages.inventory import InventoryPage
    app = qt.QApplication.instance() or qt.QApplication([])
    monkeypatch.setattr(InventoryPage, '_refresh_equipment_view', lambda *a: None)
    monkeypatch.setattr(InventoryPage, '_refresh_remoldings', lambda *a: None)
    page = InventoryPage(SimpleNamespace(path=tmp_path / 'test.db'), None, None)
    try:
        assert not page.doll_actions.isEnabled()
        page.show()
        page.doll_model.set_entries([
            {'doll_id': 1, 'name': 'Alpha', 'element_type': 'acid', 'character_key': 'alpha', 'search_text': 'alpha'},
            {'doll_id': 2, 'name': 'Beta', 'element_type': 'acid', 'character_key': 'beta', 'search_text': 'beta'},
        ])
        page.doll_groups.refresh_sections()
        app.processEvents()
        assert page.export_logger.isHidden()
        assert page.doll_groups.select_by('doll_id', 1)
        assert page.doll_details.isEnabled()
        page.search.setText('Beta')
        assert page._selected_doll_id is None
        assert [row['doll_id'] for row in page.doll_groups.visible_entries()] == [2]
        assert not page.doll_details.isEnabled()
        assert not page.doll_actions.isEnabled()
        page.kind.setCurrentIndex(2)  # weapon
        assert page.search.text() == ''
        assert page.doll_actions.isHidden()
        page.search.setText('weapon query')
        page.kind.setCurrentIndex(0)
        assert page.search.text() == 'Beta'
        assert not page.doll_actions.isEnabled()
        page.kind.setCurrentIndex(2)
        assert page.search.text() == 'weapon query'
        page.kind.setCurrentIndex(1)
        assert not page.export_logger.isHidden()
    finally:
        page.close()
        app.processEvents()
