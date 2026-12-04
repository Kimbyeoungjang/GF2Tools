from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
AFFINITY_PAGE = ROOT / "src/gfl2tool/qtui/pages/affinity.py"
MAINWINDOW = ROOT / "src/gfl2tool/qtui/mainwindow.py"


def test_affinity_uses_same_grouped_doll_picker_as_formation() -> None:
    source = AFFINITY_PAGE.read_text(encoding="utf-8")
    assert "from ..dialogs.doll_picker import DollPickerDialog" in source
    assert "DollPickerDialog(" in source
    assert 'include_unowned=True' in source
    assert 'QPushButton("인형 선택")' in source
    assert "AffinityDollPickerDialog" not in source


def test_affinity_optimal_gift_panel_shows_ranked_needed_counts() -> None:
    source = AFFINITY_PAGE.read_text(encoding="utf-8")
    assert 'section_panel("최적의 선물 개수")' in source
    assert "best_gift_cards = QHBoxLayout" in source
    assert "ScrollBarAlwaysOff" in source
    assert "AssetLabel(self.portraits, path, edge=64)" in source
    assert 'f"× {quantity:,}"' in source
    assert "optimal_affinity_plan" in source
    assert "self.plan_boxes" in source
    assert "self.item_link_store.resolved_links()" in source


def test_startup_program_data_work_is_visible_in_sidebar_activity_area() -> None:
    source = MAINWINDOW.read_text(encoding="utf-8")
    assert 'activity_owner = "program-data-update"' in source
    assert 'self._set_background_activity(activity_owner, "프로그램 데이터 · 업데이트 확인 중…")' in source
    assert 'show_activity("프로그램 데이터 · 다운로드 및 설치 중…")' in source
    assert "on_progress=install_progress" in source
    assert "page._program_handle = run_cancellable_progress_worker(" in source
    assert "_wait_for_program_cancel_then_close" in source


def test_update_ui_hides_internal_implementation_details() -> None:
    main_source = MAINWINDOW.read_text(encoding="utf-8")
    data_sync_source = (ROOT / "src/gfl2tool/qtui/pages/data_sync.py").read_text(encoding="utf-8")
    settings_source = (ROOT / "src/gfl2tool/qtui/pages/settings.py").read_text(encoding="utf-8")

    assert "게임 버전 숫자가 같아도 v2" not in main_source
    assert "확인 경로:" not in main_source
    assert "source manifest와 SHA-256" not in main_source
    assert "manifest.json의 schema_id" not in data_sync_source
    assert "GitHub Release → GitHub raw" not in data_sync_source
    assert 'form.addRow("Release 주소"' not in settings_source


def test_affinity_inventory_ui_accepts_ten_thousands() -> None:
    source = AFFINITY_PAGE.read_text(encoding="utf-8")
    assert "MAX_AFFINITY_ITEM_QUANTITY" in source
    assert "quantity.setRange(0, MAX_AFFINITY_ITEM_QUANTITY)" in source
