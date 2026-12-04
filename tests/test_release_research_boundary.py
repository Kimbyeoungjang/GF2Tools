"""Release UI boundary checks; research services remain independently usable."""
from pathlib import Path
import ast

import pytest

ROOT = Path(__file__).resolve().parents[1] / 'src/gfl2tool/qtui'


def source(name):
    return (ROOT / 'dialogs' / name).read_text(encoding='utf-8')


def guarded_actions(name, literals):
    tree = ast.parse(source(name))
    guarded = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.If) and ast.unparse(node.test) == 'self.developer':
            for child in node.body:
                for call in ast.walk(child):
                    if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr in ('addAction', 'addItem'):
                        if call.args and isinstance(call.args[0], ast.Constant):
                            guarded.add(call.args[0].value)
    assert set(literals) <= guarded


def test_primary_menu_and_research_actions():
    text = source('formation_loadouts.py')
    assert "self.primary_button = QPushButton('능력치 목표 설정 및 자동 배치')" in text
    assert "self.primary_button.clicked.connect(lambda: self._optimize_final_panel_keys(joint=True))" in text
    assert "optimize_menu.addAction('부착물 자동 배치 (기여량)'" in text
    guarded_actions('formation_loadouts.py', ['공용키 치명 기대 배치 (연구용)', '공용키 치명 기대 배치 (빈 슬롯 연구용)'])
    assert 'self.hypotheses.setVisible(self.developer)' in text
    assert 'self.hypotheses.setEnabled(self.developer)' in text
    assert text.split('def _optimize_panel_keys', 1)[1].split('\n', 1)[1].startswith('        if not self.developer:\n            return')


def test_integrated_research_entry_and_dispatch():
    name = 'integrated_loadouts.py'
    guarded_actions(name, ['치명 기대 지표 (연구용)'])
    text = source(name)
    for button in ('scenario_button', 'plan_review_button'):
        assert f'self.{button}.setVisible(self.developer)' in text
        assert f"self.{button}.setEnabled(self.developer and bool(result.get('panel_details')))" in text
    for method in ('show_combat_scenario', 'show_plan_review'):
        assert text.split('def ' + method, 1)[1].split('\n', 1)[1].startswith('        if not self.developer:\n            return')
    assert "panel_mode = self.developer and self.goal.currentData() == 'panel_crit'" in text
    assert "'hypotheses': self.developer and self.hypotheses.isChecked()" in text


def test_legacy_options_are_separated():
    guarded_actions('integrated_formation.py', ['치명 기대 지표 (연구용)'])
    text = source('integrated_formation.py')
    assert 'self.developer and self.key_assumption.isChecked()' in text
    assert 'self.developer and self.calibration.isChecked()' in text
    keys = source('key_allocation.py')
    assert 'include_combined=self.developer and self.include_combined.isChecked()' in keys
    assert 'fill_empty=self.developer and self.fill_empty.isChecked()' in keys
    parts = source('part_allocation.py')
    assert 'assume_calibration=self.developer and self.calibration.isChecked()' in parts
    account = source('account_calculator.py')
    assert 'assume_calibration=(self.developer and self.calibration.isChecked())' in account
    assert 'assume_common_keys=(self.developer and self.key_assumption.isChecked())' in account


@pytest.mark.parametrize('developer', [False, True])
def test_native_legacy_research_options(tmp_path, monkeypatch, developer):
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    qt = pytest.importorskip('PySide6.QtWidgets')
    from types import SimpleNamespace
    from gfl2tool.qtui.dialogs import integrated_formation as module
    from gfl2tool.services.key_allocation import CRIT_INDEX
    from gfl2tool.services.part_allocation import CRIT_EXPECTATION
    monkeypatch.setattr(module.AppSettings, 'developer_mode', lambda self: developer)
    app = qt.QApplication.instance() or qt.QApplication([])
    dialog = module.IntegratedFormationDialog(SimpleNamespace(path=tmp_path/'a.db'), 1, [])
    assert (dialog.part_objective.findData(CRIT_EXPECTATION) >= 0) == developer
    assert (dialog.key_objective.findData(CRIT_INDEX) >= 0) == developer
    dialog.key_assumption.setChecked(True)
    dialog.calibration.setChecked(True)
    assert dialog._settings()[2:] == (developer, developer)
    dialog.close()
    app.processEvents()
