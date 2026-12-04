"""RC27 compact planner and basic/advanced settings contracts."""
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1] / 'src/gfl2tool/qtui'


def test_compact_formation_preserves_concrete_pieces_and_selection():
    page = (ROOT / 'pages/formation.py').read_text(encoding='utf-8')
    cards = (ROOT / 'formation_widgets.py').read_text(encoding='utf-8')
    assert 'QSplitter(Qt.Orientation.Vertical)' in page
    assert 'splitter.addWidget(self.plans)' in page and 'splitter.addWidget(right)' in page
    assert 'widget.sizeHint().height()' in page
    assert 'if len(flat) != len(self._cards)' in cards
    assert 'self.patterns.set_summary(piece_summary)' in cards
    assert 'portrait_column.addWidget(self.name)' in cards
    assert '리몰딩 UID' in cards


def test_equipment_editor_groups_actions_and_saved_plan_guard():
    source = (ROOT / 'dialogs/formation_loadouts.py').read_text(encoding='utf-8')
    assert "sources.setText('기타 불러오기')" in source
    assert "optimize.setText('기타 배치 옵션')" in source
    for name in ('_optimize_attachments', '_optimize_keys', '_advanced_optimization'):
        assert f', self.{name})' in source
    assert 'self.engine.validate(self.engine.current())' in source
    assert 'stale = self._read_opened_plan()' in source
    # The actual method is exercised by test_readable_obsolete_plan_can_be_replaced_but_corruption_cannot.
    assert 'self.initial = self.engine.read_entry(self._opened_entry)' in source
    assert 'self._opened_entry_valid = True' in source
    assert 'captured.setEnabled(False)' in source
    assert 'self._opened_entry_valid = False' in source
    assert 'expected_entry=self._opened_entry' in source


def test_integrated_options_and_uid_display_contract():
    source = (ROOT / 'dialogs/integrated_loadouts.py').read_text(encoding='utf-8')
    assert 'self.advanced.hide()' in source
    assert 'self.advanced_toggle.toggled.connect(self.advanced.setVisible)' in source
    assert 'self.goal.currentIndexChanged.connect(self._select_goal)' in source
    assert 'control.valueChanged.connect(self._weights_changed)' in source
    assert 'self.hide_uids.toggled.connect(self._render_result)' in source
    assert 'self._result_token = None' in source
    assert "'required_sets': {p: c.currentData()" in source
    assert "'protect_external': self.protect.isChecked()" in source
    assert "'hypotheses': self.developer and self.hypotheses.isChecked()" in source


def test_native_integrated_settings_and_privacy_toggle(monkeypatch, tmp_path):
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    qt = pytest.importorskip('PySide6.QtWidgets')
    from gfl2tool.qtui.dialogs import integrated_loadouts as module
    app = qt.QApplication.instance() or qt.QApplication([])
    repo = SimpleNamespace(path=tmp_path / 'test.db', state_token=lambda: (1, 0))
    engine = SimpleNamespace(available_sources=lambda store: (['current'], {}),
                             set_effects=lambda: {1: (3, None, '테스트 세트')},
                             plan={'members': [{'position': 1, 'doll_id': 1, 'doll_name': '테스트'}]})
    monkeypatch.setattr(module.FormationLoadouts, 'from_repo', lambda *a: engine)
    monkeypatch.setattr(module, 'formation_file_token', lambda path: 'unchanged')
    monkeypatch.setattr(module, 'integrated_loadout_report', lambda result, hide_uids: 'hidden' if hide_uids else 'visible')
    dialog = module.IntegratedLoadoutDialog(repo, 1, [])
    try:
        assert dialog.advanced.isHidden()
        assert dialog.coefficients[2].value() == 1
        dialog.goal.setCurrentIndex(dialog.goal.findData(9))
        assert dialog.coefficients[9].value() == 1 and dialog.coefficients[2].value() == 0
        dialog.advanced_toggle.setChecked(True)
        dialog.coefficients[2].setValue(4)
        assert dialog.goal.currentText() == '사용자 지정'
        dialog.sets['1'].setCurrentIndex(1)
        dialog.advanced_toggle.setChecked(False)
        assert '지정 세트 1명' in dialog.settings_summary.text()
        assert dialog.sets['1'].currentData() == 1 and dialog.coefficients[2].value() == 4
        dialog._result = {'test': True}
        dialog._result_token = (repo.state_token(), 'unchanged')
        dialog.apply_button.setEnabled(True)
        dialog._render_result()
        assert dialog.output.toPlainText() == 'hidden'
        dialog.hide_uids.setChecked(False)
        assert dialog.output.toPlainText() == 'visible'
        assert dialog.apply_button.isEnabled()
        dialog.coefficients[2].setValue(5)
        assert dialog._result is None and not dialog.apply_button.isEnabled()
    finally:
        dialog.close()
        app.processEvents()


def test_native_remolding_piece_reuse(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    qt = pytest.importorskip('PySide6.QtWidgets')
    from gfl2tool.qtui.formation_widgets import RemoldingPieceSummaryWidget
    app = qt.QApplication.instance() or qt.QApplication([])
    widget = RemoldingPieceSummaryWidget()
    def summary(level):
        return {'groups': [{'pieces': [{'factor': 'sentinel', 'label': '저격', 'display_index': 1,
                                      'stats': [{'name': '공격', 'level': level}]}]}]}
    try:
        widget.set_summary(summary(2))
        card = widget._cards[0]
        widget.set_summary(summary(2))
        assert widget._cards[0] is card
        widget.set_summary(summary(3))
        assert widget._cards[0] is card and '공격 +3' in card.stats.text()
    finally:
        widget.close()
        app.processEvents()


def test_remolding_menus_and_comparison_contract():
    page = (ROOT / 'pages/remolding_optimizer.py').read_text(encoding='utf-8')
    for label in ('카테고리 관리', '배치 설정', '고급 설정'):
        assert f'setText("{label}")' in page
    for attr, callback in [('category_add', '_assign_selected_category'),
                           ('category_remove', '_remove_selected_from_category'),
                           ('priority_btn', '_edit_allocation_priority'),
                           ('calculation_method_btn', '_open_calculation_method'),
                           ('score_btn', '_edit_scoring'), ('bulk_settings_btn', '_bulk_settings'),
                           ('import_targets_btn', '_import_target_profiles'),
                           ('export_targets_btn', '_export_target_profiles'),
                           ('advanced_character_btn', '_advanced_character_profiles')]:
        assert f'self.{attr}.triggered.connect(self.{callback})' in page
    source = (ROOT / 'dialogs/integrated_loadouts.py').read_text(encoding='utf-8')
    assert "self.result_tabs.addTab(overview, '인형별 비교')" in source
    assert "self.result_tabs.addTab(self.output, '상세 내역')" in source
    assert 'self.member_model.set_rows(integrated_member_summary(result))' in source
    assert 'self.member_model.set_rows([])' in source
    assert 'self._show_comparison()' in source


def test_native_integrated_comparison_clears_stale_rows(monkeypatch, tmp_path):
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    qt = pytest.importorskip('PySide6.QtWidgets')
    from gfl2tool.qtui.dialogs import integrated_loadouts as module
    app = qt.QApplication.instance() or qt.QApplication([])
    repo = SimpleNamespace(path=tmp_path / 'test.db', state_token=lambda: (1, 0))
    engine = SimpleNamespace(available_sources=lambda store: (['current'], {}),
                             set_effects=lambda: {},
                             plan={'members': [{'position': 6, 'doll_id': 1, 'doll_name': '테스트'}]})
    monkeypatch.setattr(module.FormationLoadouts, 'from_repo', lambda *a: engine)
    monkeypatch.setattr(module, 'formation_file_token', lambda path: 'unchanged')
    dialog = module.IntegratedLoadoutDialog(repo, 1, [])
    try:
        assert not dialog.result_tabs.isTabEnabled(0)
        dialog._result = {'baseline': {'6': {'parts': {'1': 'a'}, 'keys': ['k']}},
                          'loadouts': {'6': {'parts': {'1': 'b'}, 'keys': ['k']}},
                          'names': {'6': '테스트'}, 'sets': {'6': ([], [])},
                          'remolding': {'members': {6: {'remolding_uids': ['r']}}},
                          'parts': SimpleNamespace(before=1, after=2),
                          'keys': SimpleNamespace(before=3, after=3)}
        dialog._show_comparison()
        assert dialog.result_tabs.currentIndex() == 0
        assert dialog.member_model.rowCount() == 1
        assert dialog.member_model.rows()[0]['name'] == '6번 · 테스트'
        assert dialog.member_model.rows()[0]['parts'] == 1
        assert '부착물 점수' in dialog.score_summary.text()
        dialog._invalidate_result()
        assert dialog.member_model.rowCount() == 0
        assert not dialog.result_tabs.isTabEnabled(0)
        assert dialog.result_tabs.currentIndex() == 1
        assert not dialog.apply_button.isEnabled()
    finally:
        dialog.close()
        app.processEvents()
