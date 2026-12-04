from __future__ import annotations

from gfl2tool.qtui import theme


def test_theme_switch_updates_runtime_palette_and_choices():
    original = theme.active_theme()
    try:
        assert [key for key, _label in theme.theme_choices()] == ["dark", "light", "midnight", "graphite"]
        assert [label for _key, label in theme.theme_choices()] == [
            "전술 블랙", "클린 화이트", "엘모 네이비", "그리폰 그레이"
        ]

        assert theme.set_active_theme("light") == "light"
        assert theme.BG == "#F2F2EF"
        assert theme.PANEL == "#FFFFFF"
        assert theme.ACCENT == "#E85F14"
        assert theme.FACTOR_PANEL_COLORS["sentinel"] == "#FFF0F0"

        assert theme.set_active_theme("midnight") == "midnight"
        assert theme.ACCENT == "#F26C1C"
        assert theme.INFO == "#50C3CF"
        assert theme.FACTOR_PANEL_COLORS["bulwark"] == "#163342"

        assert theme.set_active_theme("not-a-theme") == "dark"
        assert theme.active_theme() == "dark"
    finally:
        theme.set_active_theme(original)


def _contrast(first: str, second: str) -> float:
    def luminance(color: str) -> float:
        channels = [int(color[i:i+2], 16) / 255 for i in (1, 3, 5)]
        linear = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in channels]
        return sum(x * weight for x, weight in zip(linear, (0.2126, 0.7152, 0.0722)))
    a, b = sorted((luminance(first), luminance(second)))
    return (b + 0.05) / (a + 0.05)


def test_accent_text_and_grid_contrast_all_themes():
    for palette in theme.THEMES.values():
        for background in ('ACCENT', 'ACCENT_HOVER'):
            assert _contrast(palette['ACCENT_TEXT'], palette[background]) >= 4.5
        for background in ('PANEL', 'PANEL_ALT', 'SELECT'):
            assert _contrast(palette['MUTED'], palette[background]) >= 3


def test_native_table_grid_and_selection(monkeypatch):
    import pytest
    monkeypatch.setenv('QT_QPA_PLATFORM', 'offscreen')
    qt = pytest.importorskip('PySide6.QtWidgets')
    from gfl2tool.qtui.widgets import configure_table_view
    app = qt.QApplication.instance() or qt.QApplication([])
    table = qt.QTableView()
    assert configure_table_view(table, sorting=False, select_rows=True, extended_selection=True) is table
    assert table.showGrid()
    assert table.alternatingRowColors()
    assert not table.isSortingEnabled()
    assert table.selectionBehavior() == qt.QAbstractItemView.SelectionBehavior.SelectRows
    assert table.selectionMode() == qt.QAbstractItemView.SelectionMode.ExtendedSelection
    table.close()
    app.processEvents()


def test_special_button_disabled_and_focus_style_all_themes():
    original = theme.active_theme()
    try:
        for key in theme.THEMES:
            theme.set_active_theme(key)
            css = theme.stylesheet()
            disabled = css.split('QPushButton#AccentButton:disabled, QPushButton#DangerButton:disabled', 1)[1].split('}', 1)[0]
            assert f'background: {theme.DISABLED_BG};' in disabled
            assert f'color: {theme.DISABLED_TEXT};' in disabled
            focus = css.split('QPushButton#AccentButton:focus', 1)[1].split('}', 1)[0]
            assert f'border-color: {theme.ACCENT_TEXT};' in focus
            # Do not replace the platform checkbox tick with a color-only indicator.
            assert 'QCheckBox#ChecklistCheckBox::indicator' not in css
    finally:
        theme.set_active_theme(original)
