from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
FONT_DIR = ROOT / "src" / "gfl2tool" / "resources" / "fonts"
FONT_MODULE = ROOT / "src" / "gfl2tool" / "qtui" / "fonts.py"
FONT_RESOURCE_MODULE = ROOT / "src" / "gfl2tool" / "font_resources.py"


def test_windows_builder_embeds_bundled_pretendard_and_license() -> None:
    text = (ROOT / "tools" / "build_executable.py").read_text(encoding="utf-8")
    assert "src' / 'gfl2tool' / 'resources" in text
    assert "Pretendard-OFL-1.1.txt" in text
    assert (ROOT / "licenses" / "Pretendard-OFL-1.1.txt").is_file()
    assert (FONT_DIR / "PretendardVariable.ttf").is_file()


def test_only_the_pretendard_variable_font_is_bundled() -> None:
    bundled_fonts = sorted(path.name for path in FONT_DIR.glob("*.ttf"))
    assert bundled_fonts == ["PretendardVariable.ttf"]
    assert not (ROOT / "licenses" / "NotoSansKR-OFL-1.1.txt").exists()


def test_tactic_export_uses_centralized_bundled_font_helper() -> None:
    font_source = FONT_MODULE.read_text(encoding="utf-8")
    resource_source = FONT_RESOURCE_MODULE.read_text(encoding="utf-8")
    tactic_source = (ROOT / "src" / "gfl2tool" / "qtui" / "tactic_widgets.py").read_text(encoding="utf-8")
    assert 'QFontDatabase.addApplicationFont' in font_source
    assert '"PretendardVariable.ttf"' in resource_source
    assert "def bundled_font_families" in font_source
    assert "font.setPixelSize" in font_source
    assert "from .fonts import export_font" in tactic_source
    assert "export_font(" in tactic_source


def test_source_release_vendors_pretendard_with_ofl_notice() -> None:
    assert (FONT_DIR / "PretendardVariable.ttf").is_file()
    assert (ROOT / "licenses" / "Pretendard-OFL-1.1.txt").is_file()


def test_wheel_package_data_includes_bundled_font() -> None:
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert '"resources/fonts/*.ttf"' in pyproject


def test_labelled_arrows_bypass_qt_font_metrics_and_text_shaping() -> None:
    tactic_source = (ROOT / "src" / "gfl2tool" / "qtui" / "tactic_widgets.py").read_text(encoding="utf-8")
    start = tactic_source.index("def _draw_arrow_label(")
    end = tactic_source.index("def _draw_cover(", start)
    arrow_source = tactic_source[start:end]
    assert "render_arrow_label_rgba(" in arrow_source
    assert "painter.fontMetrics(" not in arrow_source
    assert "painter.drawText(" not in arrow_source
