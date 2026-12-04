from __future__ import annotations

import pytest

from gfl2tool.qtui.layout_geometry import window_size_limits


@pytest.mark.parametrize('available,expected,minimum', [
    (None, (1460, 920), (1180, 720)),
    ((1920, 1040), (1460, 920), (1180, 720)),
    ((1280, 680), (1248, 616), (1180, 616)),
    ((960, 540), (928, 476), (928, 476)),
])
def test_window_sizes_fit_logical_work_area(available, expected, minimum):
    assert window_size_limits((1460, 920), (1180, 720), available) == (expected, minimum)


def test_result_window_fits_small_work_area():
    assert window_size_limits((980, 720), (760, 560), (800, 500)) == ((768, 436), (760, 436))


def test_native_table_stretch_and_cell_tooltip(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    qt = pytest.importorskip('PySide6.QtWidgets')
    from PySide6.QtCore import Qt
    from gfl2tool.qtui.models import DataTableModel
    from gfl2tool.qtui.widgets import configure_table_view
    app = qt.QApplication.instance() or qt.QApplication([])
    table = qt.QTableView()
    model = DataTableModel([{'name': 'A <B>\nC', 'secret': 'private', 'type': '저장'}],
                           [('인형', 'name'), ('형식', 'type')], table)
    table.setModel(model)
    configure_table_view(table, sorting=False, stretch_column=0, widths={1: 100})
    assert not table.horizontalHeader().stretchLastSection()
    assert table.horizontalHeader().sectionResizeMode(0) == qt.QHeaderView.ResizeMode.Stretch
    assert table.columnWidth(1) == 100
    idx = model.index(0, 0)
    assert idx.data() == 'A <B>\nC'
    assert idx.data(Qt.ItemDataRole.ToolTipRole) == '<qt>A &lt;B&gt;<br>C</qt>'
    configure_table_view(table, sorting=False, stretch_last=False)
    assert not table.horizontalHeader().stretchLastSection()
    assert table.horizontalHeader().sectionResizeMode(0) == qt.QHeaderView.ResizeMode.Interactive
    table.close()
    app.processEvents()


def test_dialog_layout_preserves_content_when_work_area_is_small(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    qt = pytest.importorskip('PySide6.QtWidgets')
    from gfl2tool.qtui import widgets
    app = qt.QApplication.instance() or qt.QApplication([])
    parent = qt.QDialog()

    def fit(dialog, preferred, minimum):
        size, low = window_size_limits(preferred, minimum, (800, 500))
        dialog.setMinimumSize(*low)
        dialog.resize(*size)
        return size

    monkeypatch.setattr(widgets, 'fit_window_to_screen', fit)
    layout = widgets.dialog_layout(parent, preferred=(1080, 780), minimum=(860, 640))
    button = qt.QPushButton('확인')
    layout.addWidget(button)
    parent.show()
    app.processEvents()
    scroll = parent.findChild(qt.QScrollArea, 'DialogContentScroll')
    assert scroll is not None
    assert scroll.widget().minimumWidth() >= 860
    assert scroll.widget().minimumHeight() >= 640
    assert scroll.horizontalScrollBar().maximum() > 0
    assert scroll.verticalScrollBar().maximum() > 0
    assert button.window() is parent
    assert parent.size().width() <= 768
    parent.close()
    app.processEvents()


def test_dialog_layout_keeps_direct_layout_on_large_screen(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    qt = pytest.importorskip('PySide6.QtWidgets')
    from gfl2tool.qtui import widgets
    app = qt.QApplication.instance() or qt.QApplication([])
    monkeypatch.setattr(widgets, 'fit_window_to_screen', lambda widget, preferred, minimum: preferred)
    parent = qt.QDialog()
    layout = widgets.dialog_layout(parent, preferred=(980, 680), minimum=(820, 560))
    assert parent.layout() is layout
    assert parent.findChild(qt.QScrollArea, 'DialogContentScroll') is None
    with pytest.raises(ValueError):
        widgets.dialog_layout(qt.QDialog(), preferred=(980, 680))
    parent.close()
    app.processEvents()


def test_tree_stretch_configuration_can_be_replaced(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    qt = pytest.importorskip('PySide6.QtWidgets')
    from gfl2tool.qtui.widgets import configure_tree_widget
    app = qt.QApplication.instance() or qt.QApplication([])
    tree = qt.QTreeWidget()
    tree.setColumnCount(3)
    header = tree.header()
    header.setSectionResizeMode(0, qt.QHeaderView.ResizeMode.ResizeToContents)
    configure_tree_widget(tree, stretch_column=0)
    configure_tree_widget(tree, stretch_column=1)
    assert header.sectionResizeMode(0) == qt.QHeaderView.ResizeMode.ResizeToContents
    assert header.sectionResizeMode(1) == qt.QHeaderView.ResizeMode.Stretch
    configure_tree_widget(tree, stretch_last=False)
    assert not header.stretchLastSection()
    assert header.sectionResizeMode(1) == qt.QHeaderView.ResizeMode.Interactive
    tree.close()
    app.processEvents()


def test_error_dialog_uses_plain_text(monkeypatch):
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    qt = pytest.importorskip('PySide6.QtWidgets')
    from PySide6.QtCore import Qt
    from gfl2tool.qtui import widgets
    app = qt.QApplication.instance() or qt.QApplication([])
    observed = []
    def capture(box):
        observed.append((box.textFormat(), box.text(), box.detailedText()))
        return 0
    monkeypatch.setattr(qt.QMessageBox, 'exec', capture)
    parent = qt.QWidget()
    widgets.show_error(parent, '실패', 'detail\n<b>파일 이름</b>')
    assert observed == [(Qt.TextFormat.PlainText, '<b>파일 이름</b>', 'detail\n<b>파일 이름</b>')]
    parent.close()
    app.processEvents()
