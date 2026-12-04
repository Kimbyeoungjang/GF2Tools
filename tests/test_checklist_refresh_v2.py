from __future__ import annotations

from datetime import date

import pytest

from gfl2tool.services.checklist import ChecklistStore


def test_delayed_checks_merge_only_touched_rows(tmp_path):
    store = ChecklistStore(tmp_path)
    day = date(2026, 11, 26)
    old = store.load(today=day)
    daily = old['items']['daily']
    first, second, removed = (row['id'] for row in daily[:3])
    latest = store.load(today=day)
    latest['items']['daily'][0]['label'] = '새 이름'
    latest['items']['daily'][1]['checked'] = True
    latest['items']['daily'].pop(2)
    latest['items']['daily'].append({'id': 'new', 'label': '추가', 'checked': False})
    store.replace_items(latest['items'], today=day)
    merged = store.merge_checks(old['periods'], {('daily', first): True, ('daily', removed): True}, today=day)
    rows = {row['id']: row for row in merged['items']['daily']}
    assert rows[first]['checked'] and rows[first]['label'] == '새 이름'
    assert rows[second]['checked']
    assert removed not in rows and not rows['new']['checked']
    assert store.load(today=day) == merged


def test_delayed_checks_never_restore_previous_period(tmp_path):
    store = ChecklistStore(tmp_path)
    sunday = date(2026, 11, 29)
    old = store.load(today=sunday)
    changes = {(c, rows[0]['id']): True for c, rows in old['items'].items()}
    monday = store.merge_checks(old['periods'], changes, today=date(2026, 11, 30))
    assert not monday['items']['daily'][0]['checked']
    assert not monday['items']['weekly'][0]['checked']
    assert monday['items']['monthly'][0]['checked']
    december = store.merge_checks(old['periods'], changes, today=date(2026, 12, 1))
    assert not any(rows[0]['checked'] for rows in december['items'].values())


def test_unchanged_check_batch_does_not_write(tmp_path, monkeypatch):
    store = ChecklistStore(tmp_path)
    day = date(2026, 11, 26)
    old = store.load(today=day)
    def fail(*args, **kwargs):
        pytest.fail('unchanged checks must not write')
    monkeypatch.setattr(store, 'save', fail)
    assert store.merge_checks(old['periods'], {('daily', old['items']['daily'][0]['id']): False}, today=day) == old


def test_editor_rejects_stale_draft(tmp_path):
    store = ChecklistStore(tmp_path)
    day = date(2026, 11, 26)
    original = store.load(today=day)
    draft = store.load(today=day)['items']
    draft['daily'][0]['label'] = '편집'
    store.set_checked('weekly', original['items']['weekly'][0]['id'], True, today=day)
    with pytest.raises(ValueError, match='변경'):
        store.replace_items(draft, expected=original, today=day)
    current = store.load(today=day)
    assert current['items']['weekly'][0]['checked']
    assert current['items']['daily'][0]['label'] != '편집'
    with pytest.raises(ValueError, match='변경'):
        store.replace_items(draft, expected=current, today=date(2026, 11, 27))


def test_checklist_widgets_reused_and_editor_draft_preserved(tmp_path, monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    pytest.importorskip('PySide6')
    from PySide6.QtWidgets import QApplication
    from gfl2tool.qtui.pages.checklist import ChecklistPage
    from gfl2tool.qtui.pages.dashboard import DashboardPage
    from gfl2tool.repository import Repository
    app = QApplication.instance() or QApplication([])
    with Repository(tmp_path / 'db.sqlite') as repo:
        dashboard = DashboardPage(repo)
        dashboard._render_checklist()
        key, checkbox = next(iter(dashboard._check_widgets.items()))
        checkbox.setChecked(True)
        assert '1/8' in dashboard._category_titles['daily'].text()
        dashboard._render_checklist()
        assert dashboard._check_widgets[key] is checkbox
        dashboard._flush_checklist_changes()
        editor = ChecklistPage(repo)
        editor.refresh()
        item = editor.lists['daily'].item(0)
        item.setText('편집 중')
        editor.refresh()
        assert editor.lists['daily'].item(0) is item
        assert item.text() == '편집 중'
        dashboard.deleteLater()
        editor.deleteLater()
        app.processEvents()


def test_checklist_merge_detects_restore_between_read_and_write(tmp_path, monkeypatch):
    store = ChecklistStore(tmp_path / 'data')
    day = date(2026, 12, 3)
    old = store.load(today=day)
    actual_save = store.save
    restored = store.load(today=day)
    restored['items']['daily'][0]['label'] = 'Restored'

    def concurrent_restore(payload, **kwargs):
        actual_save(restored)
        actual_save(payload, **kwargs)

    monkeypatch.setattr(store, 'save', concurrent_restore)
    with pytest.raises(ValueError, match='변경'):
        store.merge_checks(old['periods'], {('daily', old['items']['daily'][0]['id']): True}, today=day)
    assert store.load(today=day) == restored


def test_checklist_writes_blocked_during_backup_and_pending_restore(tmp_path):
    from gfl2tool.services.data_operation_guard import exclusive_data_root, DataOperationBusy
    from gfl2tool.services.data_backup import PENDING_RESTORE_NAME
    store = ChecklistStore(tmp_path / 'data')
    day = date(2026, 12, 3)
    old = store.load(today=day)
    item_id = old['items']['daily'][0]['id']
    store.set_checked('daily', item_id, True, today=day)
    original = store.path.read_bytes()
    with exclusive_data_root(store.data_dir):
        with pytest.raises(DataOperationBusy):
            store.set_checked('daily', item_id, False, today=day)
    (tmp_path / PENDING_RESTORE_NAME).write_text('{"schema": 1}')
    with pytest.raises(ValueError, match='복원'):
        store.set_checked('daily', item_id, False, today=day)
    assert not store.load(today=date(2026, 12, 4))['items']['daily'][0]['checked']
    assert store.path.read_bytes() == original
