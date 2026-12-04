"""Regression of the actual editor methods, independent of native Qt availability."""
import ast
from pathlib import Path
from types import SimpleNamespace

import pytest

from gfl2tool.repository import Repository
from gfl2tool.qtui.jobs.revision import (
    assignment_progress_counts, assignment_revision, assignment_revision_current,
)

EDITOR = Path(__file__).resolve().parents[1] / 'src/gfl2tool/qtui/dialogs/formation_loadouts.py'


def editor_method(name, **scope):
    # Execute the source method, not a second implementation; native Qt below
    # separately exercises the real widget class where installed.
    tree = ast.parse(EDITOR.read_text(encoding='utf-8'))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'FormationLoadoutDialog')
    node = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == name)
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(EDITOR), 'exec'), scope)
    return scope[name]


class Combo:
    def __init__(self, values):
        self.values = values
        self.index = 0
        self.blocked = False

    def findData(self, value, role):
        return self.values.index(value) if value in self.values else -1

    def blockSignals(self, value):
        old, self.blocked = self.blocked, value
        return old

    def setCurrentIndex(self, index):
        assert self.blocked
        self.index = index


class Asset(Combo):
    refreshed = 0

    def refresh_icons(self):
        self.refreshed += 1


def test_mixed_plain_and_asset_populate_is_atomic():
    part, weapon, key = Combo([None, '', 'p']), Asset([None, '', 'w']), Asset([None, '', 'k'])
    part.blocked = True
    updates = []
    dialog = SimpleNamespace(controls={'1': {'weapon': weapon, 'parts': {'1': part}, 'keys': [key]}},
                             _refresh=lambda: updates.append(True))
    populate = editor_method('_populate', Qt=SimpleNamespace(ItemDataRole=SimpleNamespace(UserRole=1)), AssetComboBox=Asset)
    populate(dialog, {'1': {'weapon': 'w', 'parts': {'1': 'p'}, 'keys': ['k']}})
    assert [weapon.index, part.index, key.index] == [2, 2, 2]
    assert part.blocked and not weapon.blocked and weapon.refreshed == key.refreshed == 1
    assert updates == [True]
    with pytest.raises(ValueError, match='목록'):
        populate(dialog, {'1': {'weapon': '', 'parts': {'1': 'missing'}, 'keys': [None]}})
    assert [weapon.index, part.index, key.index] == [2, 2, 2] and updates == [True]
    populate(dialog, {'1': {'weapon': None, 'parts': {'1': ''}, 'keys': [None]}})
    assert [weapon.index, part.index, key.index] == [0, 1, 0]


@pytest.mark.parametrize('text,expected', [
    ('1/2 · 공용키 후보 평가 32/500', (32, 500)),
    ('무기 후보 평가 2/5', (2,5)),
    ('부착물 후보 평가 0/20', (0,20)),
    ('2/2 · 리몰딩 · 전수탐색 512/2000', (512,2000)),
    ('2/2 · 리몰딩 · 현상 미달 복수 교체 탐색 1/5', (1,5)),
    ('1/2 · 최소 목표 통합 탐색 512/100000', None),
    ('2/2 · 리몰딩 · 제한 탐색 10/100', None),
    ('1/2 · 최종 능력치', None),
    ('부착물 후보 평가 5/4', None),
    ('공용키 후보 평가 0/0', None),
])
def test_progress_counts(text, expected):
    assert assignment_progress_counts(text) == expected


def test_revision_and_review_reject_database_and_sidecar_changes(tmp_path):
    path = tmp_path/'account.db'
    with Repository(path) as repo, Repository(path) as other:
        token = assignment_revision(repo)
        assert assignment_revision_current(repo, token)
        errors, applied = [], []
        current = {'1': 'old'}
        dialog = SimpleNamespace(repo=repo, _assignment_revision=token, _collect=lambda: current,
            engine=SimpleNamespace(validate=lambda data:data), _populate=applied.append, _check_opened_plan=lambda:None)
        scope = dict(assignment_revision_current=assignment_revision_current, show_error=lambda *a: errors.append(a[-1]))
        check = editor_method('_assignment_is_current', **scope)
        dialog._assignment_is_current = lambda draft: check(dialog, draft)
        apply = editor_method('_apply_assignment', **scope)
        apply(dialog, current, {'1':'new'})
        assert applied == [{'1':'new'}] and dialog._applied_revision == token
        other.set_meta('rc581_test','changed')
        assert not assignment_revision_current(repo, token)
        apply(dialog, current, {'1':'stale'})
        assert len(applied) == 1 and errors
        dialog._assignment_revision = assignment_revision(repo)
        (tmp_path/'formation_member_preferences.json').write_text('{}')
        apply(dialog, current, {'1':'stale-file'})
        assert len(applied) == 1 and len(errors) == 2
        dialog._assignment_revision = assignment_revision(repo)
        apply(dialog, {'1':'different'}, {'1':'stale-draft'})
        assert len(applied) == 1 and len(errors) == 3


def test_native_plain_combo_population(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    qt = pytest.importorskip('PySide6.QtWidgets')
    from gfl2tool.qtui.dialogs.formation_loadouts import FormationLoadoutDialog
    app = qt.QApplication.instance() or qt.QApplication([])
    part, weapon = qt.QComboBox(), qt.QComboBox()
    for combo, uid in ((part, 'p'), (weapon, 'w')):
        combo.addItem('unknown', None); combo.addItem('blank', ''); combo.addItem(uid, uid)
    fake = SimpleNamespace(controls={'1': {'weapon':weapon, 'parts':{'1':part}, 'keys':[]}}, _refresh=lambda: None)
    FormationLoadoutDialog._populate(fake, {'1': {'weapon':'w', 'parts':{'1':'p'}, 'keys':[]}})
    assert part.currentData() == 'p' and weapon.currentData() == 'w'
    part.close(); weapon.close(); app.processEvents()


@pytest.mark.parametrize('stage', ['공용키 후보 평가', '무기 후보 평가', '부착물 후보 평가', '장비 후보 안전 축소', '최소 목표 조건 및 공동 배분 탐색'])
def test_cancellation_at_optimizer_stage(monkeypatch, stage):
    from copy import deepcopy
    from test_final_panel_joint import setup, solve
    from gfl2tool.services.formation_attachment_optimizer import AssignmentCancelled
    engine, draft, panel, *_ = setup(monkeypatch)
    original = deepcopy(draft)
    events = []
    minima = {'1': [('crit_pp', 50, False)]} if stage.startswith('최소 목표') else None
    def progress(text):
        events.append(text)
    def cancelled():
        return any(stage in e for e in events)
    with pytest.raises(AssignmentCancelled):
        solve(engine, draft, panel, dict.fromkeys(draft, 'attack'), list(draft),
              progress=progress, should_cancel=cancelled, minimum_goals=minima)
    assert any(stage in e for e in events) and draft == original


def test_late_result_after_cancel_is_discarded():
    tree = ast.parse(EDITOR.read_text(encoding='utf-8'))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == '_AssignmentProgress')
    class Dialog:
        DialogCode = SimpleNamespace(Rejected=0, Accepted=1)
    scope = {'QDialog': Dialog}
    exec(compile(ast.Module(body=[cls], type_ignores=[]), str(EDITOR), 'exec'), scope)
    progress = scope['_AssignmentProgress']
    calls = []
    fake = SimpleNamespace(cancelled=False, result_value=None, error=None,
        handle=SimpleNamespace(cancel=lambda: calls.append('cancel')),
        cancel_button=SimpleNamespace(setEnabled=lambda enabled: calls.append(enabled)),
        label=SimpleNamespace(setText=lambda text: calls.append(text)),
        done=lambda code: calls.append(code))
    progress._result(fake, ('old-result', None))
    progress.reject(fake)
    progress._result(fake, ('late-result', None))
    progress._error(fake, 'late-error')
    progress._finished(fake)
    assert fake.result_value is None and fake.error is None and fake.handle is None
    assert calls == ['cancel', False, '계산 취소 중…', 0]


def test_editor_opened_plan_guard_ignores_unrelated_preferences(tmp_path):
    from gfl2tool.services.formation_preferences import FormationMemberPreferenceStore
    store = FormationMemberPreferenceStore(tmp_path)
    check = editor_method('_check_opened_plan', FormationMemberPreferenceStore=FormationMemberPreferenceStore)
    fake = SimpleNamespace(repo=SimpleNamespace(path=tmp_path/'db'), _opened_entry_valid=True,
        _opened_entry=None, engine=SimpleNamespace(saved_entry=lambda st: st.load(strict=True).get('equipment_plans',{}).get('1')))
    store.set_skill_actions(1,1,1001,['A'])
    check(fake)
    payload = store.load()
    payload['equipment_plans'] = {'1': {'binding':{},'loadouts':{}}}
    store.save(payload)
    with pytest.raises(ValueError, match='변경'):
        check(fake)
    fake._opened_entry = payload['equipment_plans']['1']
    check(fake)
    fake._opened_entry_valid = False
    with pytest.raises(ValueError, match='변경'):
        check(fake)


def test_draft_conflicts_distinguish_slot_and_kind(monkeypatch):
    from copy import deepcopy
    from test_final_panel_joint import setup
    from gfl2tool.services.recommendation_display import draft_conflict_labels
    engine, draft, *_ = setup(monkeypatch)
    invalid = deepcopy(draft)
    invalid['2']['weapon'] = invalid['1']['weapon']
    invalid['2']['keys'][0] = invalid['1']['keys'][0]
    invalid['1']['keys'][1] = invalid['1']['keys'][0]
    invalid['2']['parts']['1'] = invalid['1']['parts']['1']
    conflicts = draft_conflict_labels(engine, invalid)
    assert len(conflicts) == 3
    assert any('1번 인형 무기 ↔ 2번 인형 무기' in c for c in conflicts)
    assert any('1번 인형 공용키 1 ↔ 1번 인형 공용키 2 ↔ 2번 인형 공용키 1' in c for c in conflicts)
    assert all('#' not in c for c in conflicts)
    invalid['2']['weapon'] = None
    assert any('무기 없이' in c for c in draft_conflict_labels(engine, invalid))
    assert draft_conflict_labels(engine, draft) == []
    # Identical raw strings in separate item namespaces do not collide.
    tiny = SimpleNamespace(members={'1':'1'}, slots=lambda did: {'1':'조준경'})
    assert draft_conflict_labels(tiny, {'1':{'weapon':'same','parts':{'1':'same'},'keys':['same',None,'']}}) == []


def test_live_validation_clears_and_restores_comparison(monkeypatch):
    from copy import deepcopy
    from test_final_panel_joint import setup
    from gfl2tool.services.recommendation_display import draft_conflict_labels
    engine, draft, *_ = setup(monkeypatch)
    class Label:
        def setText(self, text): self.text = text
        def setToolTip(self, text): self.tip = text
    class Button:
        def setEnabled(self, enabled): self.enabled = enabled
    class Item(Label):
        def __init__(self): self.text = ''
        def setTextAlignment(self, _): pass
    class Table:
        def __init__(self): self.items = {}
        def rowCount(self): return 1
        def columnCount(self): return 4
        def item(self,i,j): return self.items.get((i,j))
        def setItem(self,i,j,item): self.items[i,j] = item
    compare = []
    monkeypatch.setattr(engine, 'compare', lambda a,b,**kw: compare.append(b) or {2:(1,2,1)})
    monkeypatch.setattr(engine, 'set_summary', lambda row: ([],0))
    selected = deepcopy(draft)
    fake = SimpleNamespace(tables={p:Table() for p in draft}, controls=dict.fromkeys(draft), engine=engine,
        _collect=lambda: selected, current=draft, baseline=draft, developer=False,
        hypotheses=SimpleNamespace(isChecked=lambda:False), _opened_entry_valid=True,
        _rendered={}, draft_note=Label(), save_button=Button(), primary_button=Button(),
        _highlight_delta=lambda item, delta: setattr(item, 'delta', delta),
        set_labels={p:Label() for p in draft})
    refresh = editor_method('_refresh', draft_conflict_labels=draft_conflict_labels, FIELD_LABELS={2:'공격'},
        QTableWidgetItem=Item, display_number=str, Qt=SimpleNamespace(AlignmentFlag=SimpleNamespace(AlignRight=1,AlignVCenter=2)))
    refresh(fake)
    assert fake.save_button.enabled and fake.primary_button.enabled and len(compare) == 2
    selected['2']['weapon'] = selected['1']['weapon']
    refresh(fake)
    assert not fake.save_button.enabled and not fake.primary_button.enabled
    assert '중복 장착' in fake.draft_note.text and fake.tables['1'].item(0,2).text == '—'
    assert not fake._rendered and len(compare) == 2
    selected['2']['weapon'] = draft['2']['weapon']
    refresh(fake)
    assert fake.save_button.enabled and fake.primary_button.enabled and len(compare) == 4
    assert fake.tables['1'].item(0,2).text == '2'
    assert fake.tables['1'].item(0,2).delta == 1
    selected['2']['weapon'] = '12'
    refresh(fake)
    assert fake.save_button.enabled and not fake.primary_button.enabled
    assert '현재 장비를 불러온 후' in fake.draft_note.text
    fake._opened_entry_valid = False
    refresh(fake)
    assert not fake.save_button.enabled and not fake.primary_button.enabled


def test_readable_obsolete_plan_can_be_replaced_but_corruption_cannot(tmp_path):
    from gfl2tool.services.formation_preferences import FormationMemberPreferenceStore
    read = editor_method('_read_opened_plan', FormationMemberPreferenceStore=FormationMemberPreferenceStore)
    entry = {'binding':{}, 'loadouts':{'1':'obsolete'}}
    def invalid(_): raise ValueError('obsolete slots')
    fake = SimpleNamespace(repo=SimpleNamespace(path=tmp_path/'db'),
        engine=SimpleNamespace(saved_entry=lambda store:entry, read_entry=invalid))
    assert read(fake) and fake._opened_entry_valid and fake._opened_entry == entry and fake.initial is None
    def corrupt(_): raise ValueError('invalid json')
    fake.engine.saved_entry = corrupt
    assert read(fake) and not fake._opened_entry_valid and fake._opened_entry is None


def test_equipment_search_preserves_original_indices_and_duplicate_labels():
    from gfl2tool.services.recommendation_display import equipment_search_indices
    labels = ['정보 없음','빈 슬롯','소염기 · 공격력 +10, 치명타 +5%',
              '소염기 · 공격력 +10, 치명타 +5%', '소염기 · 방어력 +20', 'AR Scope']
    assert equipment_search_indices(labels,'') == list(range(len(labels)))
    assert equipment_search_indices(labels,'소염기 치명타') == [2,3]
    assert equipment_search_indices(labels,'  ar   scope ') == [5]
    assert equipment_search_indices(labels,'공격력 방어력') == []
    assert equipment_search_indices(labels,'빈 슬롯') == [1]


def test_native_equipment_search_dialog(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM','offscreen')
    qt = pytest.importorskip('PySide6.QtWidgets')
    from gfl2tool.qtui.dialogs.formation_loadouts import FormationLoadoutDialog
    app = qt.QApplication.instance() or qt.QApplication([])
    parent, combo = qt.QDialog(), qt.QComboBox()
    for label, uid in [('빈 슬롯',''),('AR 공격 +10','a'),('AR 공격 +10','b'),('AR 방어 +5','c')]:
        combo.addItem(label,uid)
    def execute(dialog):
        dialog.findChild(qt.QLineEdit).setText('공격')
        results = dialog.findChild(qt.QListWidget)
        assert results.count() == 2
        results.setCurrentRow(1)
        return qt.QDialog.DialogCode.Accepted
    monkeypatch.setattr(qt.QDialog, 'exec', execute)
    FormationLoadoutDialog._search_slot(parent,combo,'부착물')
    assert combo.currentData() == 'b'
    parent.close(); app.processEvents()
