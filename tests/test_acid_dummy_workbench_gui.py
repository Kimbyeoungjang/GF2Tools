"""Native Qt checks; optional only in source-only environments."""
import os
import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
QtWidgets = pytest.importorskip('PySide6.QtWidgets', reason='PySide6 not installed')
from gfl2tool.qtui.dialogs.acid_dummy_workbench import AcidDummyWorkbenchDialog
from test_combat_acid_dummy_workbench import inputs, recorded
from test_combat_acid_dummy_statistics import csv_rows


@pytest.fixture(scope='module')
def app():
    instance = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    yield instance


def test_controls_and_partial_result(app):
    dialog = AcidDummyWorkbenchDialog()
    assert dialog.load_button.isEnabled() and not dialog.compare_button.isEnabled()
    dialog.session = recorded(inputs())
    dialog._refresh()
    assert dialog.attach_button.isEnabled() and not dialog.compare_button.isEnabled()
    dialog.session.attach('high', csv_rows([438]))
    dialog._refresh()
    assert dialog.compare_button.isEnabled() and not dialog.export_button.isEnabled()
    dialog._compared(dialog.session.compare())
    dialog._sync()
    assert dialog.export_button.isEnabled() and '미기각' in dialog.output.toPlainText()
    dialog.remove_csv()
    assert not dialog.export_button.isEnabled() and not dialog.compare_button.isEnabled()
    dialog.close()


def test_busy_guards(app):
    dialog = AcidDummyWorkbenchDialog()
    dialog.busy = True
    dialog._sync()
    assert not dialog.load_button.isEnabled() and not dialog.close_button.isEnabled()
    dialog.show()
    dialog.reject()
    assert dialog.isVisible()
    dialog.busy = False
    dialog.close()


def test_account_draft_controls(app):
    from test_combat_acid_dummy_account import report
    dialog = AcidDummyWorkbenchDialog()
    assert dialog.account_button.isEnabled() and not dialog.draft_button.isEnabled()
    dialog._account_loaded(report())
    dialog._finished()
    assert dialog.draft_button.isEnabled() and dialog.reference_button.isEnabled()
    assert not dialog.panel_candidates.isChecked() and not dialog.compare_button.isEnabled()
    dialog.busy = True
    dialog._sync()
    assert not dialog.account_button.isEnabled() and not dialog.panel_candidates.isEnabled()
    dialog.busy = False
    dialog.close()


def test_condition_editor_confirmation_invalidation(app):
    from gfl2tool.qtui.dialogs.acid_dummy_editor import AcidDummyConditionDialog, AcidDummyEditorDialog
    from test_combat_acid_dummy_editor import filled
    from test_combat_acid_dummy_account import report
    r=report()
    dialog=AcidDummyConditionDialog(r,filled(r))
    assert all(c.isChecked() for c in dialog.confirm.values())
    dialog.fields['final_attack'].setText('2000')
    assert not any(c.isChecked() for c in dialog.confirm.values())
    for c in dialog.confirm.values():
        c.setChecked(True)
    dialog._accept_condition()
    assert dialog.value['final_attack']=='2000'
    editor=AcidDummyEditorDialog(r)
    assert not editor.plan_button.isEnabled()
    editor.rows.append(dialog.value)
    editor._refresh(0)
    editor.independent.setChecked(True)
    assert editor.plan_button.isEnabled()
    editor.prepare()
    assert editor.raw is not None


def test_sequence_editor_controls(app):
    from gfl2tool.qtui.dialogs.acid_dummy_editor import AcidDummyEditorDialog
    from test_combat_acid_dummy_sequence import fixture
    r, rows = fixture()
    dialog = AcidDummyEditorDialog(r)
    dialog.rows = rows
    dialog.turns = [1, 1, 2]
    dialog._refresh(0)
    dialog.sequence.setChecked(True)
    dialog.independent.setChecked(True)
    assert not dialog.plan_button.isEnabled()
    dialog.sequence_confirm.setChecked(True)
    assert dialog.plan_button.isEnabled()
    dialog.list.setCurrentRow(1)
    dialog.move_up()
    assert dialog.rows[0]['doll_id'] == 1052
    assert not dialog.independent.isChecked() and not dialog.sequence_confirm.isChecked()
    dialog.independent.setChecked(True)
    dialog.sequence_confirm.setChecked(True)
    dialog.prepare()
    assert dialog.raw is not None
    dialog.close()


def test_break_profile_editor_controls(app):
    from gfl2tool.qtui.dialogs.acid_dummy_editor import AcidDummyEditorDialog
    from test_combat_acid_dummy_sequence import fixture
    from test_combat_acid_dummy_break_profiles import set_alternate
    r, rows = fixture()
    set_alternate(rows[1], final_attack='2000')
    dialog = AcidDummyEditorDialog(r)
    dialog.rows = rows
    dialog.turns = [1, 1, 2]
    dialog._refresh(1)
    dialog.independent.setChecked(True)
    assert not dialog.plan_button.isEnabled()
    assert not dialog.edit_button.isEnabled()
    assert dialog.clear_alternate_button.isEnabled()
    dialog.sequence.setChecked(True)
    assert dialog.alternate_button.isEnabled()
    dialog.independent.setChecked(True)
    dialog.sequence_confirm.setChecked(True)
    assert dialog.plan_button.isEnabled()
    dialog.move_up()
    assert dialog.rows[0]['alternate']['final_attack'] == '2000'
    assert not dialog.independent.isChecked() and not dialog.sequence_confirm.isChecked()
    dialog.clear_alternate()
    assert 'alternate' not in dialog.rows[0] and dialog.edit_button.isEnabled()
    dialog.close()


def test_loadout_editor_preview_invalidation(app):
    from gfl2tool.qtui.dialogs.acid_dummy_editor import AcidDummyLoadoutDialog, AcidDummyConditionDialog
    from test_combat_acid_dummy_editor import filled, report
    r = report()
    row = filled(r)
    dialog = AcidDummyLoadoutDialog(r, row)
    values = dict(hp_permille='1000', out_of_turn='false', shielded='false', melee='false',
                  damage_kind='single', nearby_allies_5='2')
    for key, value in values.items():
        dialog.fields['state', key].setText(value)
    dialog.loadout_confirm.setChecked(True)
    dialog.overlap.setChecked(True)
    dialog._preview()
    assert dialog.apply_button.isEnabled() and '100' in dialog.output.toPlainText()
    dialog.fields['state', 'nearby_allies_5'].setText('0')
    assert not dialog.apply_button.isEnabled() and dialog.pending is None
    dialog._preview()
    dialog._apply()
    editor = AcidDummyConditionDialog(r, dict(row, loadout_profile=dialog.value))
    assert editor.terms.isReadOnly()
    editor._clear_gear()
    assert not editor.terms.isReadOnly() and not any(c.isChecked() for c in editor.confirm.values())
    editor.close()


def test_scoped_editor_resets_confirmation(app, monkeypatch):
    from gfl2tool.qtui.dialogs.acid_dummy_editor import AcidDummyEditorDialog
    from test_combat_acid_dummy_sequence import fixture
    from gfl2tool.services.doll_combat.acid_dummy_workbench import parse_statistical_input
    r, rows = fixture()
    dialog = AcidDummyEditorDialog(r)
    dialog.rows, dialog.turns = rows, [1, 1, 2]
    dialog._refresh(0)
    dialog.sequence.setChecked(True)
    monkeypatch.setattr(QtWidgets.QInputDialog, 'getItem', lambda *a: ('인형 페리티아', True))
    dialog.edit_damage_scope()
    assert dialog.damage_filter == {'doll_id':1021}
    dialog.scope_confirm.setChecked(True)
    dialog.sequence_confirm.setChecked(True)
    dialog.independent.setChecked(True)
    protocol = parse_statistical_input(dialog._bytes())['experiments'][0]['protocol']
    assert protocol['assume_receipt_counter_matches'] is True
    dialog.list.setCurrentRow(1)
    dialog.move_up()
    assert dialog.damage_filter is None and not dialog.scope_confirm.isChecked()
    assert not dialog.independent.isChecked()
    dialog.close()
