"""Release/font contracts. Source archives deliberately do not ship TTF bytes."""
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
FONT_DIR = ROOT / 'src' / 'gfl2tool' / 'resources' / 'fonts'
FONT_MODULE = ROOT / 'src' / 'gfl2tool' / 'qtui' / 'fonts.py'
FONT_RESOURCE_MODULE = ROOT / 'src' / 'gfl2tool' / 'font_resources.py'
FONT_PATH = FONT_DIR / 'PretendardVariable.ttf'


def test_windows_builder_embeds_bundled_pretendard_and_license() -> None:
    text = (ROOT / 'tools' / 'build_executable.py').read_text(encoding='utf-8')
    assert 'font_target = assets / "gfl2tool/resources/fonts/PretendardVariable.ttf"' in text
    assert 'shutil.copy2(DESTINATION, font_target)' in text
    assert '"gfl2tool/resources"' in text
    assert '*asset_args,' in text
    assert 'Pretendard-OFL-1.1.txt' in text
    assert 'audit(version, require_font=True)' in text
    assert 'validate_font(DESTINATION.read_bytes())' in text
    assert (ROOT / 'licenses/Pretendard-OFL-1.1.txt').is_file()


def test_only_approved_variable_font_allowed() -> None:
    bundled_fonts = sorted(path.name for path in FONT_DIR.glob('*.ttf'))
    assert bundled_fonts in ([], ['PretendardVariable.ttf'])
    assert not (ROOT / 'licenses/NotoSansKR-OFL-1.1.txt').exists()


def test_tactic_export_uses_centralized_bundled_font_helper() -> None:
    font_source = FONT_MODULE.read_text(encoding='utf-8')
    resource_source = FONT_RESOURCE_MODULE.read_text(encoding='utf-8')
    tactic_source = (ROOT / 'src/gfl2tool/qtui/tactic_widgets.py').read_text(encoding='utf-8')
    assert 'QFontDatabase.addApplicationFont' in font_source
    assert '"PretendardVariable.ttf"' in resource_source
    assert 'def bundled_font_families' in font_source
    assert 'font.setPixelSize' in font_source
    assert 'from .fonts import export_font' in tactic_source
    assert 'export_font(' in tactic_source


def test_source_release_licenses_font_but_does_not_redistribute_binary() -> None:
    packager = (ROOT / 'tools/package_release.py').read_text(encoding='utf-8')
    assert 'src/gfl2tool/resources/fonts/PretendardVariable.ttf' in packager
    assert 'return True' in packager
    assert (ROOT / 'tools/install_pretendard.py').is_file()
    assert (ROOT / 'licenses/Pretendard-OFL-1.1.txt').is_file()


def test_wheel_package_data_includes_locally_installed_font() -> None:
    pyproject = (ROOT / 'pyproject.toml').read_text(encoding='utf-8')
    assert '"resources/fonts/*.ttf"' in pyproject


def test_labelled_arrows_bypass_qt_font_metrics_and_text_shaping() -> None:
    tactic_source = (ROOT / 'src/gfl2tool/qtui/tactic_widgets.py').read_text(encoding='utf-8')
    start = tactic_source.index('def _draw_arrow_label(')
    end = tactic_source.index('def _draw_cover(', start)
    arrow_source = tactic_source[start:end]
    assert 'render_arrow_label_rgba(' in arrow_source
    assert 'painter.fontMetrics(' not in arrow_source
    assert 'painter.drawText(' not in arrow_source


def test_user_supplied_font_metadata_when_installed() -> None:
    if not FONT_PATH.is_file():
        pytest.skip('User-supplied Pretendard font not present; source ZIP intentionally excludes it')
    from tools.install_pretendard import validate_font
    info = validate_font(FONT_PATH.read_bytes())
    assert 'Pretendard' in info['family']
    assert info['sha256']
