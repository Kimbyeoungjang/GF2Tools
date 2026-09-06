from __future__ import annotations

from functools import lru_cache
from typing import Sequence

from PySide6.QtGui import QFont, QFontDatabase

from ..font_resources import bundled_font_path


_FALLBACK_FAMILIES = (
    "Pretendard Variable",
    "Pretendard",
    "SUIT Variable",
    "SUIT",
    "Apple SD Gothic Neo",
    "Malgun Gothic",
    "Segoe UI",
)


@lru_cache(maxsize=1)
def bundled_font_families() -> tuple[str, ...]:
    """Register the bundled Pretendard variable font and return its families.

    The single variable font covers the weight range used by tactic rendering,
    so separate Regular/Medium/SemiBold/Bold/ExtraBold files are unnecessary.
    """

    path = bundled_font_path()
    if not path.is_file():
        return ()

    font_id = QFontDatabase.addApplicationFont(str(path))
    if font_id < 0:
        return ()

    families: list[str] = []
    for raw_family in QFontDatabase.applicationFontFamilies(font_id):
        family = str(raw_family).strip()
        if family and family not in families:
            families.append(family)
    return tuple(families)


def export_font(
    *,
    pixel_size: float | None = None,
    point_size: float | None = None,
    families: Sequence[str] | None = None,
    weight: QFont.Weight = QFont.Weight.Normal,
    bold: bool | None = None,
) -> QFont:
    """Create the font used by exported tactic images.

    Bundled Pretendard is preferred for deterministic Korean rendering. System
    fonts are only fallbacks for development environments where the resource is
    missing or cannot be registered.
    """

    preferred_families = tuple(families) if families else (
        *bundled_font_families(),
        *_FALLBACK_FAMILIES,
    )

    font = QFont()
    font.setFamilies(list(dict.fromkeys(preferred_families)))
    font.setStyleHint(QFont.StyleHint.SansSerif, QFont.StyleStrategy.PreferQuality)
    try:
        font.setHintingPreference(QFont.HintingPreference.PreferFullHinting)
    except AttributeError:
        pass

    if pixel_size is not None:
        font.setPixelSize(max(1, int(round(pixel_size))))
    elif point_size is not None:
        font.setPointSizeF(max(1.0, float(point_size)))

    font.setWeight(weight)
    if bold is not None:
        font.setBold(bool(bold))
    return font
