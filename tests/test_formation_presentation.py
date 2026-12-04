from copy import deepcopy
from pathlib import Path

import pytest

from gfl2tool.services.inventory_presentation import formation_doll_name, formation_piece_rows
from gfl2tool.services.recommendation_display import equipment_choices
from test_formation_attachment_optimizer_v2 import synthetic


def test_unknown_doll_name_only_exposes_identity_in_developer_mode():
    for name in (None, '', '1234', '인형 1234'):
        assert formation_doll_name(name, 1234) == '이름 없음'
        assert formation_doll_name(name, 1234, True) == '인형 1234'
    assert formation_doll_name('OTs-14', 1234) == 'OTs-14'
    assert formation_doll_name('클루카이', 1234) == '클루카이'


def test_required_slots_precede_extras_without_mutating_source():
    summary = {'groups': [{'pieces': [{'uid': 'a'}, {'uid': 'extra1', 'extra': True}]},
                           {'pieces': [{'uid': 'b'}, {'uid': '', 'missing': True}]},
                           {'pieces': [{'uid': 'extra2', 'extra': True, 'duplicate': True}]}]}
    original = deepcopy(summary)
    assert [p['uid'] for p in formation_piece_rows(summary)] == ['a', 'b', '', 'extra1', 'extra2']
    assert summary == original
    assert formation_piece_rows(None) == []


def test_gear_choices_hide_uid_preserve_selection_and_show_distinct_stats():
    engine, _ = synthetic()
    labels = equipment_choices(engine, 'parts', ['a', 'b', 'd', 'e'])
    assert set(uid for _, uid in labels) == {'a', 'b', 'd', 'e'}
    by_id = {uid: name for name, uid in labels}
    assert '공격력 +10' in by_id['a'] and '공격력 +20' in by_id['b']
    assert '수치 없음' in by_id['d'] and '수치 없음' in by_id['e']
    assert '동일 1/2' in by_id['d'] and '동일 2/2' in by_id['e']
    assert all(' · #' not in name for name, _ in labels)
    assert labels == equipment_choices(engine, 'parts', ['e', 'd', 'b', 'a'])
    assert all(name.endswith(' · #' + uid) for name, uid in equipment_choices(engine, 'parts', ['a', 'b'], developer=True))


def test_weapon_choices_keep_level_and_hide_numeric_fallback():
    engine, _ = synthetic()
    engine.weapons['10']['level'] = '60'
    engine.weapons['11']['level'] = '46'
    engine.catalog['weapons']['10'] = [1, '']
    labels = equipment_choices(engine, 'weapon', ['10', '11'])
    assert dict((u, n) for n, u in labels) == {'10': '이름 없음 · Lv.60', '11': '이름 없음 · Lv.46'}
    assert equipment_choices(engine, 'weapon', ['10'], developer=True)[0] == ('10 · Lv.60 · #10', '10')


def test_formation_widgets_native_developer_toggle_and_slot_order(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    qt = pytest.importorskip('PySide6.QtWidgets')
    from gfl2tool.qtui import formation_widgets as widgets
    from gfl2tool.qtui.app_settings import AppSettings
    app = qt.QApplication.instance() or qt.QApplication([])
    mode = [False]
    monkeypatch.setattr(AppSettings, 'developer_mode', lambda self: mode[0])
    widget = widgets.RemoldingPieceSummaryWidget()
    summary = {'groups': [{'pieces': [{'uid': 'a', 'label': '저격', 'stats': [{'option_key': 'secret', 'level': 2}]},
                                     {'uid': 'extra', 'extra': True}]},
                         {'pieces': [{'uid': 'b', 'label': '지원', 'missing': True}]}]}
    try:
        widget.set_summary(summary)
        assert [c._piece['uid'] for c in widget._cards] == ['a', 'b', 'extra']
        first = widget._cards[0]
        assert 'secret' not in first.stats.text() and 'UID' not in first.toolTip()
        mode[0] = True
        widget.set_summary(summary)
        assert widget._cards[0] is first
        assert 'secret' in first.stats.text() and 'UID · a' in first.toolTip()
        mode[0] = False
        widget.set_summary(summary)
        assert 'secret' not in first.stats.text() and 'UID' not in first.toolTip()
    finally:
        widget.close()
        app.processEvents()


def test_layout_and_combobox_selection_contract():
    root = Path(__file__).resolve().parents[1] / 'src/gfl2tool/qtui'
    widget = (root / 'formation_widgets.py').read_text(encoding='utf-8')
    editor = (root / 'dialogs/formation_loadouts.py').read_text(encoding='utf-8')
    page = (root / 'pages/formation.py').read_text(encoding='utf-8')
    assert 'self.portrait.setFixedSize(200, 188)' in widget
    assert 'portrait.setFixedSize(100, 96)' in widget
    assert 'self.pattern_title.setText(f"리몰딩 · {count_text}")' in widget
    assert 'self.patterns.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents' not in widget
    assert 'equipment_choices(self.engine, kind' in editor and 'combo.addItem(label, uid)' in editor
    assert 'ScrollBarAsNeeded' in page and 'AppSettings().developer_mode()' in page
