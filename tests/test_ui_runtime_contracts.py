from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _text(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_default_gui_entrypoint_is_qt_only():
    pyproject = _text("pyproject.toml")
    cli = _text("src/gfl2tool/cli.py")
    main = _text("src/gfl2tool/qtui/mainwindow.py")
    assert 'gfl2gui = "gfl2tool.qtgui:main"' in pyproject
    assert 'gfl2gui-tk' not in pyproject
    assert 'from .qtgui import main as gui_main' in cli
    assert 'gui-tk' not in cli
    assert 'launch_legacy' not in main
    assert not (ROOT / "start_gfl2_tools_legacy.bat").exists()


def test_qt_uses_grouped_model_view_and_pixel_scrolling_for_doll_rosters():
    models = _text("src/gfl2tool/qtui/models.py")
    grouped = _text("src/gfl2tool/qtui/grouped_dolls.py")
    inventory = _text("src/gfl2tool/qtui/pages/inventory.py")
    remolding_recommendation = _text("src/gfl2tool/qtui/pages/remolding_optimizer.py")
    assert "QAbstractListModel" in models
    assert "QSortFilterProxyModel" in models
    assert "QStyledItemDelegate" in models
    assert "ScrollPerPixel" in models
    assert "LayoutMode.Batched" in models
    assert "class ElementGroupedDollView" in grouped
    assert "for element in ELEMENT_ORDER" in grouped
    assert "DollListView" in grouped and "DollCardDelegate" in grouped
    assert "ElementGroupedDollView" in inventory and "ElementGroupedDollView" in remolding_recommendation


def test_qt_keeps_heavy_optimizer_work_off_ui_thread():
    worker = _text("src/gfl2tool/qtui/workers.py")
    remolding_recommendation = _text("src/gfl2tool/qtui/pages/remolding_optimizer.py")
    formation = _text("src/gfl2tool/qtui/dialogs/formation_optimize.py")
    remolding_recommendation_jobs = _text("src/gfl2tool/qtui/jobs/remolding_optimizer.py")
    formation_jobs = _text("src/gfl2tool/qtui/jobs/formation.py")
    assert "QRunnable" in worker
    assert "QThreadPool.globalInstance" in remolding_recommendation
    assert "QThreadPool.globalInstance" in formation
    assert "run_cancellable_worker(" in remolding_recommendation
    assert "run_cancellable_progress_worker(" in formation or "run_cancellable_worker(" in formation
    assert "with Repository(db_path) as repo" in remolding_recommendation_jobs
    assert "with Repository(db_path) as repo" in formation_jobs


def test_qt_has_native_pages_for_all_primary_navigation_sections():
    main = _text("src/gfl2tool/qtui/mainwindow.py")
    for key in ("dashboard", "inventory", "formation", "remolding_optimizer", "tactics", "data_sync"):
        assert f'"{key}"' in main
    for module in ("dashboard.py", "inventory.py", "formation.py", "remolding_optimizer.py", "tactics.py", "data_sync.py"):
        assert (ROOT / "src/gfl2tool/qtui/pages" / module).is_file()


def test_launcher_exposes_only_current_gui_actions():
    launcher = _text("launcher.ps1")
    bootstrap = _text("bootstrap.py")
    assert "'legacy'" not in launcher
    assert "--legacy-gui" not in launcher
    assert "--legacy-gui" not in bootstrap


def test_inventory_does_not_eagerly_rebuild_hidden_remolding_table():
    inventory = _text("src/gfl2tool/qtui/pages/inventory.py")
    refresh = inventory.split("    def refresh(self) -> None:", 1)[1].split("    def _doll_selected", 1)[0]
    assert "self._refresh_remoldings(); self._filters_changed()" not in refresh
    assert "self._filters_changed()" in refresh



def test_qt_moves_advanced_remolding_recommendation_and_formation_dialogs_off_tk():
    score = _text("src/gfl2tool/qtui/dialogs/remolding_scoring.py")
    subset = _text("src/gfl2tool/qtui/dialogs/remolding_subset.py")
    dummy = _text("src/gfl2tool/qtui/dialogs/remolding_characters.py")
    page = _text("src/gfl2tool/qtui/pages/remolding_optimizer.py")
    formation = _text("src/gfl2tool/qtui/pages/formation.py")
    formation_card = _text("src/gfl2tool/qtui/formation_widgets.py")
    assert "class ScoreConfigDialog" in score
    assert "class SubsetAllocationDialog" in subset
    assert "class DummyCharactersDialog" in dummy
    assert "OptionOverrideDialog" in page
    assert "GameFormationImportDialog" in formation
    assert "detailRequested = Signal(int)" in formation_card


def test_qt_restores_visual_remolding_goal_cur_results():
    widgets = _text("src/gfl2tool/qtui/widgets.py")
    remolding_recommendation = _text("src/gfl2tool/qtui/pages/remolding_optimizer.py")
    formation = _text("src/gfl2tool/qtui/pages/formation.py")
    assert "def add_stats_comparison" in widgets
    assert "현상 인자 · 목표 / 현재" in widgets
    assert "추천 스탯 · 목표 / 현재" in widgets
    assert "전체 활성 스탯" in widgets
    assert "dialog.add_stats_comparison" in remolding_recommendation
    assert "_member_remolding_result" in formation
    assert "dialog.add_stats_comparison" in formation






def test_qt_sources_have_no_unresolved_global_names():
    import builtins
    import symtable

    root = ROOT / "src/gfl2tool/qtui"
    failures = []
    for path in sorted(root.rglob("*.py")):
        table = symtable.symtable(path.read_text(encoding="utf-8"), str(path), "exec")
        module_names = set(table.get_identifiers())

        def walk(scope, qual=""):
            for name in scope.get_identifiers():
                symbol = scope.lookup(name)
                if (
                    scope.get_type() != "module"
                    and symbol.is_global()
                    and symbol.is_referenced()
                    and name not in module_names
                    and not hasattr(builtins, name)
                ):
                    failures.append((str(path.relative_to(ROOT)), qual or scope.get_name(), name))
            for child in scope.get_children():
                walk(child, f"{qual}.{child.get_name()}" if qual else child.get_name())

        walk(table)
    assert failures == []


def test_qt_defers_page_refresh_and_owned_remolding_scoring():
    main = _text("src/gfl2tool/qtui/mainwindow.py")
    base = _text("src/gfl2tool/qtui/pages/base.py")
    remolding_recommendation = _text("src/gfl2tool/qtui/pages/remolding_optimizer.py")
    jobs = _text("src/gfl2tool/qtui/jobs/remolding_optimizer.py")
    assert "page.set_active(True)" in main
    assert "self._refresh_timer = QTimer(self)" in base
    assert "self._refresh_timer.timeout.connect(self._dispatch_refresh)" in base
    assert "self._refresh_timer.start(0)" in base
    assert "self._refresh_timer.stop()" in base
    assert "def _start_owned_score" in remolding_recommendation
    assert "QTimer.singleShot(" in remolding_recommendation and "70," in remolding_recommendation
    assert "score_owned_remoldings(" in remolding_recommendation
    assert "with Repository(db_path) as repo" in jobs


def test_qt_remolding_search_filters_cached_grouped_rows_without_db_probe():
    inventory = _text("src/gfl2tool/qtui/pages/inventory.py")
    grouped = _text("src/gfl2tool/qtui/grouped_remoldings.py")
    assert "RemoldingGroupedView" in inventory
    assert "self.remolding_groups.set_filters(" in inventory
    assert "def _filtered_rows" in grouped
    refresh = inventory.split("    def _refresh_remoldings(self) -> None:", 1)[1].split("    def _export_logger_csv", 1)[0]
    assert "self._remolding_cache_token == token" in refresh
    assert "self.remolding_groups.set_rows(self._remolding_cache)" in refresh
















def test_formation_member_cards_do_not_query_sqlite_per_card():
    page = _text("src/gfl2tool/qtui/pages/formation.py")
    card = _text("src/gfl2tool/qtui/formation_widgets.py")
    setter = card.split("    def set_member",1)[1].split("    def mouseReleaseEvent",1)[0]
    render = page.split("    def _render_members",1)[1].split("    def _member_at",1)[0]
    helper = page.split("    def _doll_info",1)[1].split("    def _render_members",1)[0]
    assert "repo.con.execute" not in setter
    assert "doll_info = self._doll_info()" in render
    assert "self.catalog.entries_with_portraits()" in helper


def test_qt_portraits_are_lazy_shared_and_decode_scaled():
    images = _text("src/gfl2tool/qtui/images.py")
    models = _text("src/gfl2tool/qtui/models.py")
    inventory = _text("src/gfl2tool/qtui/pages/inventory.py")
    remolding_recommendation = _text("src/gfl2tool/qtui/pages/remolding_optimizer.py")
    formation = _text("src/gfl2tool/qtui/pages/formation.py")
    assert "def pixmap(" in images
    assert "reader.setScaledSize(" in images
    assert "self._pixmaps: OrderedDict" in images
    assert "dpr_key" in images and "devicePixelRatio" in images
    assert "return self._portraits.pixmap(path, size, dpr=dpr)" in models
    assert "pix.deviceIndependentSize()" in models
    assert "device.devicePixelRatioF()" in models
    # Main rosters must not eagerly decode every portrait at page refresh time.
    for source in (inventory, remolding_recommendation, formation):
        assert ".request_many(" not in source


def test_qt_doll_catalog_uses_lightweight_resolver_not_full_optimizer():
    data = _text("src/gfl2tool/qtui/data.py")
    resolver = _text("src/gfl2tool/services/dolls.py")
    optimizer = _text("src/gfl2tool/services/optimizer.py")
    assert "DollCharacterResolver" in data
    assert "EquipmentOptimizer" not in data
    assert "class DollCharacterResolver" in resolver
    assert "self._doll_resolver = DollCharacterResolver" in optimizer


def test_qt_workers_keep_python_wrappers_alive_until_finished():
    workers = _text("src/gfl2tool/qtui/workers.py")
    assert "_ACTIVE_WORKERS" in workers
    assert "def start_worker(" in workers
    assert "worker.signals.finished.connect" in workers
    qtui = "\n".join(path.read_text(encoding="utf-8") for path in sorted((ROOT / "src/gfl2tool/qtui").rglob("*.py")))
    # All normal background jobs go through the lifetime-safe starter; the only
    # direct pool.start is the helper implementation itself.
    direct = [line for line in qtui.splitlines() if ".start(worker)" in line or ".start(w)" in line]
    assert [line.strip() for line in direct] == ["pool.start(worker)"]


def test_qt_remolding_score_cancelled_jobs_are_not_cached():
    remolding_recommendation = _text("src/gfl2tool/qtui/pages/remolding_optimizer.py")
    jobs = _text("src/gfl2tool/qtui/jobs/remolding_optimizer.py")
    assert "bool(should_cancel())" in jobs
    assert "key, serial, state_token, pieces, rows, cancelled = payload" in remolding_recommendation
    assert "if cancelled or tuple(state_token) != self.repo.state_token():" in remolding_recommendation


def test_qt_hot_tables_do_not_auto_measure_every_refresh():
    for path in sorted((ROOT / "src/gfl2tool/qtui").rglob("*.py")):
        assert "resizeColumnsToContents" not in path.read_text(encoding="utf-8")


def test_inventory_prepares_stale_remolding_table_off_ui_thread():
    inventory = _text("src/gfl2tool/qtui/pages/inventory.py")
    assert "self._remolding_loading_token" in inventory
    assert "QTimer.singleShot(0, self._refresh_remoldings)" in inventory
    assert "with Repository(db) as repo:" in inventory
    assert "run_worker(" in inventory
    assert "def _remoldings_ready" in inventory


def test_qt_roster_favorite_updates_use_doll_id_index():
    models = _text("src/gfl2tool/qtui/models.py")
    data = _text("src/gfl2tool/qtui/data.py")
    assert "self._doll_rows: dict[int, int]" in models
    assert "row = self._doll_rows.get(did)" in models
    assert "self._entry_by_doll_id" in data
    assert "cached = self._entry_by_doll_id.get(did)" in data


def test_remolding_typing_filters_cached_group_view_without_sqlite_revision_probe():
    inventory = _text("src/gfl2tool/qtui/pages/inventory.py")
    section = inventory.split("    def _filters_changed(self) -> None:",1)[1].split("    def _prepare_entries",1)[0]
    assert "self.remolding_groups.set_filters(" in section
    assert "query=self.search.text()" in section
    assert 'main_option=str(self.remolding_major.currentData() or \"\")' in section
    assert 'factor=str(self.remolding_factor.currentData() or \"\")' in section
    assert "state_token" not in section
    assert "_refresh_remoldings()" not in section


def test_formation_member_detail_uses_lightweight_doll_resolver():
    formation = _text("src/gfl2tool/qtui/dialogs/formation_optimize.py")
    helper = formation.split("def _member_remolding_result",1)[1].split("class FormationOptimizeDialog",1)[0]
    assert "DollCharacterResolver(repo)" in helper
    assert "EquipmentOptimizer(repo)" not in helper
    assert "resolver.calculation_level_for_key(" in helper




def test_portrait_loader_rejects_stale_decode_revision():
    images = _text("src/gfl2tool/qtui/images.py")
    ready = images.split("    def _ready(self, payload) -> None:",1)[1]
    assert "self._file_revision(key) != tuple(revision)" in ready
    assert "self.request(key)" in ready


def test_subset_picker_uses_user_categories_instead_of_favorite_priority():
    dialog = _text("src/gfl2tool/qtui/dialogs/remolding_subset.py")
    jobs = _text("src/gfl2tool/qtui/jobs/remolding_optimizer.py")
    assert "DollCategoryStore" in dialog
    assert "allowed_character_keys=self.category_store.keys(category)" in dialog
    assert "priority_character_keys=set()" in jobs
    assert "_favorite_character_keys" not in dialog


def test_all_main_pages_use_deferred_refresh_lifecycle():
    base = _text("src/gfl2tool/qtui/pages/base.py")
    assert "class DeferredRefreshPage(QWidget)" in base
    assert "if not self._page_active or self._refresh_queued" in base
    for rel, cls in (
        ("dashboard.py", "DashboardPage"),
        ("inventory.py", "InventoryPage"),
        ("formation.py", "FormationPage"),
        ("remolding_optimizer.py", "RemoldingOptimizerPage"),
        ("tactics.py", "TacticsPage"),
        ("data_sync.py", "DataSyncPage"),
    ):
        source = _text(f"src/gfl2tool/qtui/pages/{rel}")
        assert f"class {cls}(DeferredRefreshPage)" in source


def test_remolding_recommendation_cancels_hidden_owned_score_work():
    source = _text("src/gfl2tool/qtui/pages/remolding_optimizer.py")
    section = source.split("    def on_deactivated(self) -> None:", 1)[1].split("    def _filter", 1)[0]
    assert "self._owned_job.cancel()" in section
    assert "self._cancel_optimization()" in section
    assert "self._detail_serial += 1" in section
    assert "self._detail_render_token = None" in section


def test_deferred_refresh_reports_errors_and_coalesces_requests():
    base = _text("src/gfl2tool/qtui/pages/base.py")
    main = _text("src/gfl2tool/qtui/mainwindow.py")
    assert "refreshFailed = Signal(str)" in base
    assert "if not self._page_active or self._refresh_queued" in base
    assert "self.refreshFailed.emit(str(exc))" in base
    assert "page.refreshFailed.connect" in main


def test_same_page_navigation_requests_refresh_without_lifecycle_churn():
    main = _text("src/gfl2tool/qtui/mainwindow.py")
    section = main.split("    def show_page(self, key: str) -> None:", 1)[1].split("    def closeEvent", 1)[0]
    assert "and page.page_active" in section
    assert "page.request_refresh()" in section
    assert section.index("page.request_refresh()") < section.index("old.set_active(False)")






def test_remolding_recommendation_worker_jobs_are_qt_independent():
    jobs = _text("src/gfl2tool/qtui/jobs/remolding_optimizer.py")
    page = _text("src/gfl2tool/qtui/pages/remolding_optimizer.py")
    assert "PySide6" not in jobs
    assert "EquipmentOptimizer" in jobs and "RemoldingRecommendationService" in jobs
    assert "best_remolding_set" in page and "allocate_owned_remoldings" in page
    assert "EquipmentOptimizer" not in page




def test_recommendation_profile_dialogs_are_split_from_page():
    page = _text("src/gfl2tool/qtui/pages/remolding_optimizer.py")
    profiles = _text("src/gfl2tool/qtui/dialogs/remolding_profiles.py")
    assert "from ..dialogs.remolding_profiles import TargetProfileDialog" in page
    assert "RemoldingBulkSettingsDialog" in page
    assert "class TargetProfileDialog" not in page and "class SlotProfileDialog" not in page
    assert "class TargetProfileDialog" in profiles and "class SlotProfileDialog" in profiles




def test_snapshot_confirmation_uses_current_user_facing_terminology():
    source = (ROOT / "src/gfl2tool/qtui/pages/backup.py").read_text(encoding="utf-8")
    assert "현재 보유 데이터와 계획 데이터를 스냅샷으로 교체할까요?" in source
    assert "현재 인벤토리/계획" not in source


def test_remolding_meta_uses_major_option_for_physical_family():
    import json
    from gfl2tool.qtui.data import remolding_meta

    row = {
        "slots_json": json.dumps([
            {"option_key": "sentinel_1", "level_contribution": 3},
            {"option_key": "vanguard_11", "level_contribution": 2},
            {"option_key": "vanguard_14", "level_contribution": 1},
        ], ensure_ascii=False)
    }
    meta = remolding_meta(row)
    assert meta["primary_factor"] == "sentinel"
    assert meta["main_option_name"] == "공격 강화"


def test_runtime_theme_replaces_full_application_palette_not_window_snapshot():
    theme = _text("src/gfl2tool/qtui/theme.py")
    main = _text("src/gfl2tool/qtui/mainwindow.py")
    gui = _text("src/gfl2tool/qtgui.py")
    assert "def qt_palette" in theme
    assert 'QStyleFactory.create("Fusion")' in theme
    assert "SH_ToolTip_WakeUpDelay" in theme
    assert "app.setPalette(qt_palette())" in theme
    assert "theme.apply_to_application(app)" in main
    assert "theme.apply_to_application(app)" in gui
    constructor = main.split("    def __init__", 1)[1].split("    def _build_menu", 1)[0]
    assert "setStyleSheet(theme.stylesheet())" not in constructor


def test_tactic_move_tool_uses_direct_mouse_drag_and_keeps_fallback():
    source = _text("src/gfl2tool/qtui/tactic_widgets.py")
    assert "def _begin_move_drag" in source
    assert "def _drag_selected_to" in source
    assert "event.buttons() & Qt.MouseButton.LeftButton" in source
    assert "self.grabMouse()" in source and "self.releaseMouse()" in source
    assert "accessibility fallback" in source


def test_tactic_doll_picker_supports_persistent_multi_selection_feedback():
    grouped = _text("src/gfl2tool/qtui/grouped_dolls.py")
    picker = _text("src/gfl2tool/qtui/dialogs/doll_picker.py")
    tactic_units = _text("src/gfl2tool/qtui/dialogs/tactic_units.py")
    assert "SelectionMode.MultiSelection" in grouped
    assert "def visible_entries" in grouped
    assert "self._multi_selected_ids" in picker
    assert 'setObjectName("SelectionChip")' in picker
    assert "multi_select=True" in tactic_units


def test_data_import_workspace_keeps_bundle_backup_rest_and_manual_ocr_paths():
    data_sync = _text("src/gfl2tool/qtui/pages/data_sync.py")
    assert '"사용자 CSV 묶음 가져오기…"' in data_sync
    assert '"백업 · 복원 열기"' in data_sync
    assert '"프로그램 데이터 업데이트"' in data_sync
    assert '"오프라인 ZIP 가져오기…"' in data_sync
    assert '"공식 API"' in data_sync
    assert "보조 다운로드 주소" not in data_sync
    assert 'self.tabs.addTab(manual_tab, "수동으로 입력")' in data_sync
    assert 'manual_tabs.addTab(self.manual_entry, "직접 입력")' in data_sync
    assert 'manual_tabs.addTab(self.ocr_entry, "리몰딩 OCR")' in data_sync
    assert "setToolTip(DEFAULT_STATIC_API_URL)" in data_sync
    assert "mitmproxy" not in data_sync



def test_remolding_optimizer_has_large_selected_portrait_panel():
    source = _text("src/gfl2tool/qtui/pages/remolding_optimizer.py")
    assert 'setObjectName("SelectedDollPanel")' in source
    assert "self.selected_portrait.setFixedSize(168, 168)" in source
    assert 'badge = QLabel("현재 선택")' in source


def test_v068_inventory_and_formation_detail_workflows_are_immediate():
    inventory = _text("src/gfl2tool/qtui/pages/inventory.py")
    grouped = _text("src/gfl2tool/qtui/grouped_remoldings.py")
    formation = _text("src/gfl2tool/qtui/dialogs/formation_optimize.py")
    remolding = _text("src/gfl2tool/qtui/pages/remolding_optimizer.py")

    assert 'QLabel("선택 리몰딩 상세")' in inventory
    assert 'self.remolding_groups.rowSelected.connect(self._remolding_selected)' in inventory
    assert 'self.tree.setHeaderLabels(["주옵션 / 리몰딩", "클래스", "전체 옵션", "UID"])' in grouped
    assert "self.tree.setCurrentItem(first_child)" in grouped
    assert "self.table.doubleClicked.connect(self._open_member_editor)" in formation
    assert 'QPushButton("인형 자세히 보기")' in formation
    subset = remolding.split("    def _subset(self) -> None:", 1)[1].split("    def _import_target_profiles", 1)[0]
    assert "self._refresh_category_filter()" in subset
    assert "self._filter()" in subset




def test_v069_remolding_tree_uses_qtreewidgetitem_span_api_and_inventory_exposes_equipment():
    grouped = _text("src/gfl2tool/qtui/grouped_remoldings.py")
    inventory = _text("src/gfl2tool/qtui/pages/inventory.py")
    assert "setFirstItemColumnSpanned" not in grouped
    assert "group.setFirstColumnSpanned(True)" in grouped
    for label, key in (("무기", "weapons"), ("공용키", "common_keys"), ("고유키", "fixed_keys"), ("도약키", "expansion_keys")):
        assert f'("{label}", "{key}")' in inventory
    assert 'self.kind.setTabData(self.kind.addTab(label), key)' in inventory
    assert '"weapons": (' in inventory
    assert '"common_keys": (' in inventory
    assert '"fixed_keys": (' in inventory
    assert '"expansion_keys": (' in inventory
    assert 'ImportedEquipmentStore(self.repo).load()' in inventory
    assert 'QPushButton("선택 리몰딩 삭제")' in inventory


def test_v071_tactic_image_review_supports_inline_ocr_correction():
    review = _text("src/gfl2tool/qtui/dialogs/tactic_image_import.py")
    assert 'QLabel("OCR 결과 바로 수정")' in review
    assert 'self.marker_table = QTableWidget(0, 7)' in review
    assert '["종류", "행", "열", "가로", "세로", "표기", "삭제"]' in review
    assert 'self.cycle_edit = QPlainTextEdit()' in review
    assert 'self.result.tactic.steps[index].cycle = self.cycle_edit.toPlainText()[:2000]' in review
    assert 'marker.label = str(text or "")[:24] or "?"' in review


def test_v071_formation_preview_is_visible_before_save_and_warns_on_close():
    source = _text("src/gfl2tool/qtui/dialogs/formation_optimize.py")
    assert 'QPushButton("이 배치 적용 · 저장")' in source
    assert '("추천 패턴", "pattern")' in source
    assert 'self.inline_pattern = RemoldingPieceSummaryWidget(columns=2)' in source
    assert 'self._preview_dirty = bool(prepared)' in source
    assert '"미저장 추천 배치"' in source
    assert 'def closeEvent(self, event: QCloseEvent)' in source






def _lazy_navigation_harness():
    """Execute the actual navigation methods with stand-ins for Qt widgets."""
    import ast
    from types import SimpleNamespace
    from unittest.mock import Mock

    tree = ast.parse(_text("src/gfl2tool/qtui/mainwindow.py"))
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "MainWindow")
    methods = [node for node in cls.body if isinstance(node, ast.FunctionDef)
               and node.name in {"_ensure_page", "show_page", "_finish_page_open", "_finish_pending_page"}]
    namespace = {"show_error": Mock()}
    exec(compile(ast.Module(body=methods, type_ignores=[]), "mainwindow-navigation", "exec"), namespace)

    def make_page():
        page = SimpleNamespace(
            refreshFailed=Mock(), navigateRequested=Mock(), dataChanged=Mock(),
            userBundleImported=Mock(), on_user_bundle_imported=Mock(),
            invalidate_cache=Mock(), request_refresh=Mock(),
            apply_runtime_settings=Mock(), deleteLater=Mock(), page_active=False,
        )
        def activate(active):
            page.page_active = active
        page.set_active = Mock(side_effect=activate)
        return page

    dashboard = make_page()
    dashboard.page_active = True
    window = SimpleNamespace(
        pages={"dashboard": dashboard}, _page_factories={"dashboard": Mock(), "inventory": Mock(side_effect=make_page)},
        _close_prepared=False, _applied_theme="light", current_page="dashboard",
        nav={"dashboard": Mock(), "inventory": Mock()},
        stack=SimpleNamespace(addWidget=Mock(), currentWidget=Mock(return_value=dashboard), setCurrentWidget=Mock()),
        _page_refresh_failed=Mock(), _shared_data_changed=Mock(), _maybe_start_auto_backup=Mock(),
    )
    window._ensure_page = lambda key: namespace["_ensure_page"](window, key)
    window._finish_page_open = lambda key: namespace["_finish_page_open"](window, key)
    window._finish_pending_page = lambda key, serial: namespace["_finish_pending_page"](window, key, serial)
    window.show_page = lambda key: namespace["show_page"](window, key)
    return window, make_page, namespace["show_error"]


def test_lazy_navigation_creates_once_and_reuses_state():
    window, _, error = _lazy_navigation_harness()
    assert set(window.pages) == {"dashboard"}
    window.show_page("inventory")
    page = window.pages["inventory"]
    assert page.page_active
    assert not window.pages["dashboard"].page_active
    page.apply_runtime_settings.assert_called_once_with()
    window.stack.currentWidget.return_value = page
    window.show_page("inventory")
    page.request_refresh.assert_called_once_with()
    window.show_page("dashboard")
    window.show_page("inventory")
    window._page_factories["inventory"].assert_called_once_with()
    window.stack.addWidget.assert_called_once_with(page)
    page.refreshFailed.connect.assert_called_once()
    error.assert_not_called()


def test_lazy_navigation_failure_preserves_active_page_and_can_retry():
    window, make_page, error = _lazy_navigation_harness()
    broken = make_page()
    broken.apply_runtime_settings.side_effect = RuntimeError("failed settings")
    window._page_factories["inventory"].side_effect = [broken, make_page()]
    window.show_page("inventory")
    assert window.current_page == "dashboard"
    assert window.pages["dashboard"].page_active
    assert "inventory" not in window.pages
    broken.deleteLater.assert_called_once_with()
    window.nav["dashboard"].setChecked.assert_called_once_with(True)
    window.stack.addWidget.assert_not_called()
    error.assert_called_once()
    window.show_page("inventory")
    assert window.current_page == "inventory"
    assert window.pages["inventory"].page_active


def test_lazy_navigation_preserves_import_and_checklist_signal_routes():
    window, make_page, _ = _lazy_navigation_harness()
    window.pages["affinity"] = make_page()
    for key in ("data_sync", "checklist"):
        window._page_factories[key] = make_page
    data_sync = window._ensure_page("data_sync")
    data_sync.userBundleImported.connect.assert_any_call(window.pages["affinity"].on_user_bundle_imported)
    data_sync.userBundleImported.connect.call_args_list[1].args[0]()
    window._maybe_start_auto_backup.assert_called_once_with(reason="user-import")
    checklist = window._ensure_page("checklist")
    checklist.dataChanged.connect.assert_called_once_with(window.pages["dashboard"].invalidate_cache)


def test_lazy_navigation_does_not_create_pages_during_shutdown_or_unknown_route():
    window, _, error = _lazy_navigation_harness()
    window.show_page("missing")
    window._close_prepared = True
    window.show_page("inventory")
    window._page_factories["inventory"].assert_not_called()
    assert set(window.pages) == {"dashboard"}
    error.assert_not_called()


def test_lazy_navigation_initial_pages_and_accessible_focus_contract():
    import ast
    main = _text("src/gfl2tool/qtui/mainwindow.py")
    tree = ast.parse(main)
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "MainWindow")
    build = next(node for node in cls.body if isinstance(node, ast.FunctionDef) and node.name == "_build_ui")
    eager = next(node for node in ast.walk(build) if isinstance(node, ast.For)
                 and any(isinstance(call, ast.Call) and getattr(call.func, "attr", "") == "_ensure_page"
                         for call in ast.walk(node)))
    assert ast.literal_eval(eager.iter) == ("dashboard", "affinity", "data_sync", "backup")
    assert 'button.setAccessibleName(label)' in main
    assert 'self.background_activity_progress.setAccessibleName(' in main
    from gfl2tool.qtui import theme
    original = theme.active_theme()
    try:
        for name, _ in theme.theme_choices():
            theme.set_active_theme(name)
            css = theme.stylesheet()
            assert "QPushButton#NavButton:focus" in css
            assert f"border-color: {theme.INFO}" in css.split("QPushButton#NavButton:focus", 1)[1].split("}", 1)[0]
            assert "border-left: 3px solid" in css.split("QPushButton#NavButton:checked:focus", 1)[1].split("}", 1)[0]
    finally:
        theme.set_active_theme(original)


def test_native_lazy_navigation_smoke(monkeypatch, tmp_path):
    import pytest
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    qt = pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtCore import QSettings
    from gfl2tool.qtui import mainwindow as module
    from gfl2tool.qtui.app_settings import AppSettings
    app = qt.QApplication.instance() or qt.QApplication([])
    settings = AppSettings(QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat))
    monkeypatch.setattr(module, "AppSettings", lambda: settings)
    monkeypatch.setattr(module.MainWindow, "_initialize_startup_updates", lambda self: None)
    monkeypatch.setattr(module.MainWindow, "_maybe_start_auto_backup", lambda self, **kw: None)
    window = module.MainWindow(tmp_path / "data" / "gfl2.db")
    try:
        assert set(window.pages) == {"dashboard", "affinity", "data_sync", "backup"}
        assert window.stack.count() == 5
        window.show_page("checklist")
        assert window.stack.currentWidget() is window._loading_page
        assert "checklist" not in window.pages
        window._finish_pending_page("checklist", window._page_request_serial)
        page = window.pages["checklist"]
        assert window.stack.currentWidget() is page
        window.show_page("dashboard")
        window.show_page("checklist")
        assert window.pages["checklist"] is page
        assert window.stack.count() == 6
    finally:
        window.close()
        app.processEvents()


def test_ui_packages_defer_public_exports_in_fresh_process():
    import subprocess
    import sys
    import os
    code = '''
import sys
from types import ModuleType
from gfl2tool.qtui import pages, dialogs
for package, child, export in [(pages, "inventory", "InventoryPage"),
                               (dialogs, "formation_optimize", "FormationOptimizeDialog")]:
    prefix = package.__name__ + "."
    assert not any(name.startswith(prefix) for name in sys.modules)
    assert export in package.__all__ and export in dir(package)
    module = ModuleType(prefix + child)
    fake_class = type(export, (), {})
    setattr(module, export, fake_class)
    sys.modules[module.__name__] = module
    assert getattr(package, export) is fake_class
    assert package.__dict__[export] is fake_class
    assert getattr(package, export) is fake_class
    assert not hasattr(package, "MissingExport")
assert "PySide6" not in sys.modules
'''
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, check=True)
