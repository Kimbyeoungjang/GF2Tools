"""Qt-free regressions for RC2 visual review, inventory and stage contracts."""
from pathlib import Path

import pytest

from gfl2tool.tactics import TacticMarker, TacticStep
from gfl2tool.tactic_board_correction import resize_detected_grid, correct_marker_geometry
from gfl2tool.services.item_identity import item_identity_map
from gfl2tool.affinity import affinity_items

ROOT = Path(__file__).resolve().parents[1]


def read(relative):
    return (ROOT / relative).read_text(encoding="utf-8")


def test_grid_resize_preserves_boss_size_and_clamps_arrow_destination():
    boss = TacticMarker(kind="boss", row=7, col=8, width=4, height=3)
    arrow = TacticMarker(kind="arrow", row=5, col=3, to_row=10, to_col=9)
    step = TacticStep(name="T1", rows=12, cols=12, markers=[boss, arrow])
    resize_detected_grid(step, 4, 5)
    assert (step.rows, step.cols) == (4, 5)
    assert (boss.row, boss.col, boss.width, boss.height) == (1, 1, 4, 3)
    assert (arrow.row, arrow.to_row, arrow.to_col) == (3, 3, 4)


def test_marker_geometry_validation_and_bounds():
    terrain = TacticMarker(kind="blocked")
    correct_marker_geometry(terrain, 8, 8, row=2, col=3, width=6, height=7)
    assert (terrain.row, terrain.col, terrain.width, terrain.height) == (2, 3, 5, 6)
    with pytest.raises(ValueError, match="격자 밖"):
        correct_marker_geometry(terrain, 8, 8, row=100, col=2, width=1, height=1)
    with pytest.raises(ValueError, match="4~24"):
        resize_detected_grid(TacticStep(), 3, 5)
    with pytest.raises(ValueError, match="최소 1칸"):
        correct_marker_geometry(terrain, 8, 8, row=2, col=3, width=0, height=1)


def test_target_editor_uses_visible_plain_text_integer_input():
    source = read("src/gfl2tool/qtui/dialogs/remolding_profiles.py")
    stepper = source.split("class StepperBox(QWidget)", 1)[1].split("class TargetProfileDialog", 1)[0]
    assert 'self.spin = QLineEdit(' in stepper
    assert 'QIntValidator(self.minimum, self.maximum' in stepper
    assert 'font-size: 14pt;' in stepper
    assert 'QSpinBox()' not in stepper


def test_tactic_review_exposes_board_marker_sizes_and_add_remove():
    source = read("src/gfl2tool/qtui/dialogs/tactic_image_import.py")
    for name in ('grid_rows', 'grid_cols', 'width_spin', 'height_spin',
                 '_add_manual_marker', '_remove_manual_marker', 'correct_marker_geometry'):
        assert name in source
    assert '"보스"' in source and '"엄폐"' in source and '"이동 불가"' in source


def test_stage_progress_is_honest_and_bounded():
    source = read("src/gfl2tool/tactic_image_import.py")
    for phase in ("1/5", "2/5", "3/5", "4/5", "5/5"):
        assert phase in source
    assert '남은 단계' in source


def test_inventory_restores_tabs_when_names_and_options_are_supported():
    source = read("src/gfl2tool/qtui/pages/inventory.py")
    toolbar = source.split('def _build_toolbar', 1)[1].split('def _build_stack', 1)[0]
    assert '("아이템", "items")' in toolbar
    assert '("부착물", "attachments")' in toolbar
    assert 'self.kind = QTabBar()' in toolbar
    assert '"items_by_id"' in source
    assert 'QTextBrowser' in source


def test_screenshot_links_require_confirmation_and_do_not_change_ram_ids():
    source = read("src/gfl2tool/qtui/pages/affinity.py")
    assert '선물 ID 연결' in source
    assert 'QMessageBox.question(' in source.split('def _confirm_screenshot_links',1)[1].split('def _link_selected_item_id',1)[0]
    names = {item.name for item in affinity_items()}
    matches = {value.name: key for key, value in item_identity_map().items() if value.name in names}
    assert matches['평범한 RAM'] == 300003
    assert matches['대용량 RAM'] == 300004
    assert matches['차세대 RAM'] == 300005
    assert len(matches) >= 33
