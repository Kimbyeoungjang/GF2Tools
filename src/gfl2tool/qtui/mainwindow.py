from __future__ import annotations

import os
import re
from pathlib import Path

from PySide6.QtCore import QThreadPool, QTimer
from PySide6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .. import __version__, reference
from ..repository import Repository
from ..runtime_paths import install_root
from ..services.app_update import ApplicationUpdater
from ..services.automatic_backup import auto_backup_due, create_automatic_backup
from ..services.remote_catalog import RemoteCatalogBootstrap
from ..settings import recommended_worker_count
from . import theme
from .tactic_widgets import apply_visual_settings
from .app_settings import AppSettings
from .data import OwnedDollCatalog, invalidate_presentation_caches
from .images import PortraitLoader
from .icons import nav_icon, nav_icon_size
from . import pages
from .widgets import fit_window_to_screen, show_error
from .workers import active_worker_count, run_cancellable_progress_worker, run_progress_worker, run_worker


PROJECT_ROOT = install_root()


class MainWindow(QMainWindow):
    SIDEBAR_WIDTH = 218
    DEFAULT_SIZE = (1460, 920)
    MINIMUM_SIZE = (1180, 720)

    PAGE_ORDER = [
        ("dashboard", "대시보드"),
        ("checklist", "체크리스트"),
        ("inventory", "보유 현황"),
        ("formation", "제대 편성"),
        ("ability", "능력치 계산"),
        ("support", "협동대열 BETA"),
        ("remolding_optimizer", "리몰딩 최적화"),
        ("cooking", "요리 계산기"),
        ("affinity", "결합도 계산기"),
        ("tactics", "택틱 · 오버레이"),
        ("data_sync", "데이터 동기화"),
    ]
    UTILITY_ORDER = [
        ("backup", "백업 · 복원"),
        ("settings", "설정"),
    ]

    def __init__(self, db_path: str | Path = "data/gfl2.db", *, portraits=None):
        super().__init__()
        self.db_path = Path(db_path)
        self.settings = AppSettings()
        self.remote_catalog = RemoteCatalogBootstrap(self.db_path.parent)
        self.remote_catalog.recover_interrupted_install()
        self.repo = Repository(self.db_path)
        reference.configure_override_root(self.repo.path.parent)
        self.application_updater = ApplicationUpdater(PROJECT_ROOT)
        self._app_update_checking = False
        self._pending_app_update = None
        self._close_after_program_job = False
        self._background_activity_owner: str | None = None
        self._background_activity_generation = 0
        self._auto_backup_retry_pending = False
        self._auto_backup_running = False
        self._auto_backup_handle = None
        self._applied_theme: str | None = None
        self._close_prepared = False
        self._close_retry_pending = False
        self._repo_closed = False

        self.catalog = OwnedDollCatalog(self.repo)
        self.portraits = portraits or PortraitLoader(self)
        self.portraits.setParent(self)
        QApplication.instance()._gf2_portrait_loader = self.portraits

        self.setWindowTitle(f"GFL2 Tools · v{__version__}")
        fit_window_to_screen(self, self.DEFAULT_SIZE, self.MINIMUM_SIZE)

        self._build_ui()
        self._apply_runtime_settings()
        self.show_page("dashboard")
        # Program self-update is checked first. Program-data updates start only
        # after that check completes, avoiding two startup update dialogs at once.
        QTimer.singleShot(0, self._initialize_startup_updates)
        QTimer.singleShot(2500, self._maybe_start_auto_backup)

    def _build_ui(self) -> None:
        root = QWidget()
        root.setObjectName("AppRoot")
        self.setCentralWidget(root)

        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        sidebar = QFrame()
        sidebar.setObjectName("Sidebar")
        sidebar_layout = QVBoxLayout(sidebar)
        sidebar_layout.setContentsMargins(12, 16, 12, 14)
        sidebar_layout.setSpacing(5)

        title = QLabel("GFL2 TOOLS")
        title.setObjectName("BrandTitle")
        sidebar_layout.addWidget(title)

        subtitle = QLabel(f"로컬 플래너 · v{__version__}")
        subtitle.setObjectName("BrandSubtitle")
        sidebar_layout.addWidget(subtitle)
        sidebar_layout.addSpacing(12)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        self.nav: dict[str, QPushButton] = {}
        for key, label in self.PAGE_ORDER:
            sidebar_layout.addWidget(self._nav_button(key, label))

        sidebar_layout.addStretch(1)
        sidebar_layout.addWidget(self._build_background_activity())
        separator = QFrame()
        separator.setObjectName("SidebarSeparator")
        separator.setFrameShape(QFrame.Shape.HLine)
        sidebar_layout.addWidget(separator)
        for key, label in self.UTILITY_ORDER:
            sidebar_layout.addWidget(self._nav_button(key, label))

        sidebar_scroll = QScrollArea(root)
        sidebar_scroll.setObjectName("SidebarScroll")
        sidebar_scroll.setFrameShape(QFrame.Shape.NoFrame)
        sidebar_scroll.setWidgetResizable(True)
        sidebar_scroll.setFixedWidth(self.SIDEBAR_WIDTH)
        sidebar_scroll.setWidget(sidebar)
        outer.addWidget(sidebar_scroll)

        self.stack = QStackedWidget()
        self._loading_page = QWidget()
        loading_layout = QVBoxLayout(self._loading_page)
        loading_layout.addStretch(1)
        self._loading_label = QLabel("불러오는 중…")
        self._loading_label.setObjectName("SectionTitle")
        from PySide6.QtCore import Qt
        self._loading_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        loading_layout.addWidget(self._loading_label)
        loading_progress = QProgressBar()
        loading_progress.setRange(0, 1)
        loading_progress.hide()
        loading_progress.setTextVisible(False)
        loading_progress.setMaximumWidth(260)
        loading_layout.addWidget(loading_progress, alignment=Qt.AlignmentFlag.AlignCenter)
        loading_layout.addStretch(1)
        self.stack.addWidget(self._loading_page)
        self._pending_page = None
        self._page_request_serial = 0
        outer.addWidget(self.stack, 1)

        # Only pages with startup duties are constructed now. In particular,
        # affinity must receive imports even if its screen has never been opened.
        self.pages = {}
        self._page_factories = {
            "dashboard": lambda: pages.DashboardPage(self.repo),
            "checklist": lambda: pages.ChecklistPage(self.repo),
            "inventory": lambda: pages.InventoryPage(self.repo, self.catalog, self.portraits),
            "formation": lambda: pages.FormationPage(self.repo, self.catalog, self.portraits),
            "ability": lambda: self._create_account_tools_page("ability"),
            "support": lambda: self._create_account_tools_page("support"),
            "remolding_optimizer": lambda: pages.RemoldingOptimizerPage(self.repo, self.catalog, self.portraits),
            "cooking": lambda: pages.CookingPage(self.repo),
            "affinity": lambda: pages.AffinityPage(self.repo, self.catalog, self.portraits),
            "tactics": lambda: pages.TacticsPage(self.repo, self.catalog, self.portraits),
            "data_sync": lambda: pages.DataSyncPage(self.repo, self.catalog, self.portraits),
            "backup": lambda: pages.BackupPage(self.repo, self.settings),
            "settings": lambda: pages.SettingsPage(self.repo, self.settings),
        }
        self.current_page = "dashboard"
        for key in ("dashboard", "affinity", "data_sync", "backup"):
            self._ensure_page(key)

    def _create_account_tools_page(self, mode: str):
        from .pages.account_tools import AccountToolsPage

        return AccountToolsPage(self.repo, mode)

    def _ensure_page(self, key: str):
        """Create a page once, wiring signals before making it navigable."""
        if key in self.pages:
            return self.pages[key]
        page = self._page_factories[key]()
        try:
            page.refreshFailed.connect(
                lambda message, page_key=key: self._page_refresh_failed(page_key, message)
            )
            if key in ("dashboard", "ability", "support", "data_sync"):
                page.navigateRequested.connect(self.show_page)
            if key == "checklist":
                page.dataChanged.connect(self.pages["dashboard"].invalidate_cache)
            elif key == "data_sync":
                page.dataChanged.connect(self._shared_data_changed)
                page.userBundleImported.connect(self.pages["affinity"].on_user_bundle_imported)
                page.userBundleImported.connect(lambda: self._maybe_start_auto_backup(reason="user-import"))
            elif key == "backup":
                page.dataChanged.connect(self._shared_data_changed)
                page.csvRestoreRequested.connect(self._restore_csv_from_backup)
                page.exitRequested.connect(self.close)
                page.autoBackupSettingsChanged.connect(lambda: self._maybe_start_auto_backup(reason="settings-enabled"))
            elif key == "settings":
                page.settingsChanged.connect(self._apply_runtime_settings)
                page.updateCheckRequested.connect(lambda: self._initialize_application_update(manual=True))
                page.dataChanged.connect(self._shared_data_changed)
            # Lazy pages are created under the current theme and receive the
            # same runtime settings as pages that existed at startup.
            if self._applied_theme is not None:
                apply_settings = getattr(page, "apply_runtime_settings", None)
                if callable(apply_settings):
                    apply_settings()
            self.stack.addWidget(page)
        except Exception:
            page.deleteLater()
            raise
        self.pages[key] = page
        return page

    def _build_background_activity(self) -> QFrame:
        frame = QFrame()
        frame.setObjectName("PanelAlt")
        layout = QVBoxLayout(frame)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(5)
        self.background_activity_label = QLabel("")
        self.background_activity_label.setObjectName("Muted")
        self.background_activity_label.setWordWrap(True)
        self.background_activity_progress = QProgressBar()
        self.background_activity_progress.setRange(0, 1)
        self.background_activity_progress.hide()
        self.background_activity_progress.setTextVisible(False)
        self.background_activity_progress.setAccessibleName("백그라운드 작업 진행률")
        self.background_activity_progress.setFixedHeight(8)
        layout.addWidget(self.background_activity_label)
        layout.addWidget(self.background_activity_progress)
        self.background_activity_cancel = QPushButton("다운로드 취소")
        self.background_activity_cancel.clicked.connect(self._cancel_startup_program_data)
        self.background_activity_cancel.hide()
        layout.addWidget(self.background_activity_cancel)
        frame.setVisible(False)
        self.background_activity_frame = frame
        return frame

    def _set_background_activity(self, owner: str, text: str) -> None:
        self._background_activity_generation += 1
        self._background_activity_owner = str(owner)
        self.background_activity_label.setText(str(text or "처리 중…"))
        self.background_activity_progress.setRange(0, 1)
        self.background_activity_progress.hide()
        if owner == "program-data-update":
            self.background_activity_progress.setRange(0, 0)
            self.background_activity_progress.show()
        self.background_activity_cancel.setVisible(owner == "program-data-update")
        self.background_activity_cancel.setEnabled(owner == "program-data-update")
        self.background_activity_frame.setVisible(True)

    def _update_background_activity(self, owner: str, text: str) -> None:
        if self._background_activity_owner != str(owner):
            return
        message = str(text or "처리 중…")
        self.background_activity_label.setText(message)
        match = re.search(r"(?<!\d)(\d{1,3})%", message)
        if match is not None:
            self.background_activity_progress.show()
            self.background_activity_progress.setRange(0, 100)
            self.background_activity_progress.setValue(max(0, min(100, int(match.group(1)))))
        else:
            if owner == "program-data-update":
                self.background_activity_progress.setRange(0, 0)
                self.background_activity_progress.show()
            else:
                self.background_activity_progress.setRange(0, 1)
                self.background_activity_progress.hide()

    def _clear_background_activity(self, owner: str, *, delay_ms: int = 0) -> None:
        owner = str(owner)
        generation = self._background_activity_generation
        def clear() -> None:
            if self._background_activity_owner != owner or self._background_activity_generation != generation:
                return
            self._background_activity_owner = None
            self.background_activity_frame.setVisible(False)
            self.background_activity_label.clear()
            self.background_activity_cancel.hide()
        if delay_ms > 0:
            QTimer.singleShot(delay_ms, clear)
        else:
            clear()

    def _has_user_data_for_backup(self) -> bool:
        try:
            summary = self.repo.inventory_summary()
            if int(summary.get("dolls", 0)) > 0 or int(summary.get("remoldings", 0)) > 0:
                return True
            return bool(summary.get("formation_plans", 0))
        except Exception:
            return False

    def _maybe_start_auto_backup(self, *, reason: str = "startup") -> None:
        if self._close_prepared or self._auto_backup_running or not self.settings.automatic_backup_enabled():
            return
        if not self._has_user_data_for_backup():
            return
        interval = self.settings.automatic_backup_interval_days()
        if not auto_backup_due(self.repo.path.parent, interval):
            return
        if (self._app_update_checking or self._background_activity_owner is not None
                or self.pages['data_sync'].close_block_reason() or self.pages['backup'].close_block_reason()):
            if not self._auto_backup_retry_pending:
                self._auto_backup_retry_pending = True
                def retry():
                    self._auto_backup_retry_pending = False
                    self._maybe_start_auto_backup(reason=reason)
                QTimer.singleShot(1000, retry)
            return

        self._auto_backup_running = True
        self._set_background_activity("auto-backup", "자동 백업 · 준비 중…")

        def progress(text: str) -> None:
            self._update_background_activity("auto-backup", f"자동 백업 · {text}")

        def completed(result) -> None:
            path = str(result.get("path") or "") if isinstance(result, dict) else ""
            self._update_background_activity("auto-backup", "자동 백업 · 완료")
            backup_page = self.pages.get("backup")
            if backup_page is not None:
                backup_page.status.setText(f"자동 백업 완료 · {path}")
                backup_page.request_refresh()
            self._clear_background_activity("auto-backup", delay_ms=3500)

        def failed(message: str) -> None:
            self._update_background_activity("auto-backup", "자동 백업 · 실패")
            backup_page = self.pages.get("backup")
            if backup_page is not None:
                backup_page.status.setText("자동 백업 실패 · 백업 · 복원 화면에서 설정을 확인하세요.")
            self._clear_background_activity("auto-backup", delay_ms=7000)

        def finished() -> None:
            self._auto_backup_running = False
            self._auto_backup_handle = None

        try:
            settings_payload = self.settings.snapshot()
            self._auto_backup_handle = run_cancellable_progress_worker(
                QThreadPool.globalInstance(),
                lambda report, should_cancel: create_automatic_backup(
                    self.repo.path,
                    settings_payload=settings_payload,
                    reason=reason,
                    progress=report,
                    should_cancel=should_cancel,
                ),
                on_progress=progress,
                on_result=completed,
                on_error=failed,
                on_finished=finished,
            )
        except Exception as exc:
            finished()
            failed(str(exc))

    def _initialize_startup_updates(self) -> None:
        self._initialize_application_update(manual=False, on_done=self._initialize_remote_catalog)

    def _initialize_application_update(self, *, manual: bool, on_done=None) -> None:
        if self._close_prepared:
            return
        if manual and (self._auto_backup_running or self.pages['data_sync'].close_block_reason()
                       or self.pages['backup'].close_block_reason()):
            QMessageBox.information(self, "프로그램 업데이트", "백업 또는 데이터 작업이 끝난 뒤 다시 확인하세요.")
            return
        if self._app_update_checking:
            if manual:
                QMessageBox.information(self, "프로그램 업데이트", "이미 최신 버전을 확인하고 있습니다.")
            return
        release_url = self.settings.program_update_release_url().strip()
        if not release_url:
            if manual:
                QMessageBox.information(
                    self,
                    "프로그램 업데이트",
                    "프로그램 업데이트 주소가 설정되지 않았습니다.\n설정 → 프로그램 업데이트에서 주소를 입력해 주세요.",
                )
            if callable(on_done):
                on_done()
            return
        if not manual and not self.settings.program_update_auto_check():
            if callable(on_done):
                on_done()
            return

        self._app_update_checking = True

        def finish_startup() -> None:
            self._app_update_checking = False
            if not self._close_prepared and callable(on_done):
                on_done()

        def checked(result) -> None:
            if self._close_prepared:
                finish_startup()
                return
            if not result.reachable:
                if manual:
                    QMessageBox.warning(self, "프로그램 업데이트 확인 실패", result.message)
                finish_startup()
                return
            if not result.update_available:
                if manual:
                    QMessageBox.information(self, "프로그램 업데이트", result.message)
                finish_startup()
                return
            release_notes = str(getattr(result, "release_notes", "") or "").strip()
            if len(release_notes) > 5000:
                release_notes = release_notes[:5000].rstrip() + "\n… (일부만 표시)"
            notes_block = f"\n\n업데이트 내용\n{release_notes}" if release_notes else ""
            answer = QMessageBox.question(
                self,
                "GF2Tools 업데이트",
                f"새 프로그램 버전이 있습니다.\n"
                f"현재: v{result.current_version}\n"
                f"최신: v{result.latest_version}"
                f"{notes_block}\n\n"
                "저장과 종료가 정상적으로 완료되면 업데이트를 적용합니다.\n"
                "업데이트가 완료되면 자동으로 재시작합니다. 다시 실행될 때까지 잠시 기다려 주세요.\n\n"
                "지금 업데이트할까요?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if self._close_prepared or answer != QMessageBox.StandardButton.Yes:
                finish_startup()
                return

            def staged(staged_update) -> None:
                if self._close_prepared:
                    self._clear_background_activity("program-update")
                    finish_startup()
                    return
                try:
                    blocker = self._close_blocker()
                    if blocker:
                        self._clear_background_activity("program-update")
                        QMessageBox.information(self, "업데이트 보류", blocker)
                        finish_startup()
                        return
                except Exception as exc:
                    self._clear_background_activity("program-update")
                    show_error(self, "프로그램 업데이트 준비 실패", exc)
                    finish_startup()
                    return
                # Do not start the helper until all page saves, worker joins
                # and repository closure have completed successfully.
                self._pending_app_update = (staged_update, finish_startup)
                self._update_background_activity("program-update", "프로그램 업데이트 · 종료 및 저장 확인 중…")
                self.close()

            def stage_failed(message: str) -> None:
                if self._close_prepared:
                    self._clear_background_activity("program-update")
                    finish_startup()
                    return
                QMessageBox.warning(
                    self,
                    "프로그램 업데이트 실패",
                    "업데이트를 준비하지 못했습니다. 현재 버전은 그대로 유지됩니다.\n\n" + str(message),
                )
                self._clear_background_activity("program-update")
                finish_startup()

            self._set_background_activity("program-update", "프로그램 업데이트 · 다운로드 준비 중…")
            try:
                run_progress_worker(
                    QThreadPool.globalInstance(),
                    lambda progress: self.application_updater.stage_latest(release_url, progress=progress, approved=result),
                    on_progress=lambda text: self._update_background_activity("program-update", f"프로그램 업데이트 · {text}"),
                    on_result=staged,
                    on_error=stage_failed,
                    on_finished=lambda: None,
                )
            except Exception as exc:
                stage_failed(str(exc))

        def check_failed(message: str) -> None:
            if manual and not self._close_prepared:
                QMessageBox.warning(self, "프로그램 업데이트 확인 실패", str(message))
            finish_startup()

        try:
            run_worker(
                QThreadPool.globalInstance(),
                lambda: self.application_updater.check_for_update(release_url, automatic=not manual),
                on_result=checked,
                on_error=check_failed,
            )
        except Exception as exc:
            check_failed(str(exc))

    def _cancel_startup_program_data(self) -> bool:
        page = self.pages.get("data_sync")
        if page is None or not page.cancel_program_job():
            return False
        self.background_activity_cancel.setEnabled(False)
        self._update_background_activity("program-data-update", "취소 요청됨 · 현재 작업 정리 중…")
        return True

    def _initialize_remote_catalog(self) -> None:
        if self._close_prepared:
            return
        page = self.pages['data_sync']
        if page.close_block_reason() or self.pages['backup'].close_block_reason() or self._auto_backup_running:
            QTimer.singleShot(1000, self._initialize_remote_catalog)
            return
        try:
            state = self.remote_catalog.startup_sync()
        except Exception as exc:
            self._page_refresh_failed("dashboard", f"프로그램 데이터 초기화 파일을 준비하지 못했습니다: {exc}")
            return
        if not state.configured:
            return

        activity_owner = "program-data-update"
        page._program_job_busy(True)

        def set_status(text: str) -> None:
            page = self.pages.get("data_sync")
            status = getattr(page, "program_data_status", None)
            if status is not None:
                status.setText(text)

        def show_activity(text: str) -> None:
            if self._background_activity_owner == activity_owner:
                self._update_background_activity(activity_owner, text)
            else:
                self._set_background_activity(activity_owner, text)

        def finish_activity(text: str, *, delay_ms: int = 2800) -> None:
            page._program_job_busy(False)
            self.background_activity_cancel.hide()
            self._update_background_activity(activity_owner, text)
            self.background_activity_progress.hide()
            self._clear_background_activity(activity_owner, delay_ms=delay_ms)

        def install_completed(result) -> None:
            if result.cancelled or page._program_cancel_requested:
                set_status(result.message)
                finish_activity("프로그램 데이터 · 취소 완료")
                if result.changed:
                    self._shared_data_changed()
                return
            if result.failed:
                install_failed(result.message)
                return
            set_status(result.message)
            if result.changed:
                finish_activity("프로그램 데이터 · 업데이트 완료", delay_ms=3500)
                self._shared_data_changed()
                QMessageBox.information(self, "프로그램 데이터 업데이트", result.message)
            else:
                finish_activity("프로그램 데이터 · 이미 최신 상태", delay_ms=2200)

        def install_failed(message: str) -> None:
            if page._program_cancel_requested:
                finish_activity("프로그램 데이터 · 취소 완료")
                return
            text = (
                "프로그램 데이터 자동 업데이트에 실패했습니다.\n"
                "데이터 동기화 → 오프라인 패키지 가져오기에서 수동 다운로드한 ZIP을 선택해 주세요.\n\n"
                + str(message)
            )
            set_status("자동 업데이트 실패 · 오프라인 패키지를 직접 가져와 주세요.")
            finish_activity("프로그램 데이터 · 업데이트 실패", delay_ms=7000)
            QMessageBox.warning(self, "프로그램 데이터 업데이트 실패", text)

        def checked(result) -> None:
            if page._program_cancel_requested:
                finish_activity("프로그램 데이터 · 확인 취소")
                return
            set_status(result.message)
            if not result.reachable:
                finish_activity("프로그램 데이터 · 확인 실패", delay_ms=6000)
                QMessageBox.warning(
                    self,
                    "프로그램 데이터 확인 실패",
                    result.message,
                )
                return
            if not result.update_available:
                finish_activity("프로그램 데이터 · 최신 데이터 확인 완료", delay_ms=2200)
                return

            show_activity("프로그램 데이터 · 새 데이터 발견 · 업데이트 확인 대기")
            answer = QMessageBox.question(
                self,
                "새 프로그램 데이터",
                f"새 프로그램 데이터가 있습니다.\n"
                f"현재: {self.remote_catalog.installed_display_version() or '미설치'}\n"
                f"최신: {result.latest_game_version or '버전 미상'}\n\n"
                "지금 업데이트할까요?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
            if answer != QMessageBox.StandardButton.Yes:
                set_status(f"업데이트 보류 · 현재 데이터 {self.remote_catalog.installed_display_version() or '미설치'}")
                finish_activity("프로그램 데이터 · 업데이트 보류", delay_ms=3000)
                return
            set_status("프로그램 데이터 업데이트 중…")
            show_activity("프로그램 데이터 · 다운로드 및 설치 중…")
            try:
                page._program_handle = run_cancellable_progress_worker(
                    QThreadPool.globalInstance(),
                    lambda progress, cancelled: self.remote_catalog.sync_now(prepare_images=True, progress=progress, cancelled=cancelled),
                    on_progress=install_progress,
                    on_result=install_completed,
                    on_error=install_failed,
                )
            except Exception as exc:
                install_failed(str(exc))

        def install_progress(text: str) -> None:
            if not page._program_cancel_requested:
                page.program_progress(text)
                show_activity(text)

        def check_failed(message: str) -> None:
            install_failed(message)

        self._set_background_activity(activity_owner, "프로그램 데이터 · 업데이트 확인 중…")
        try:
            page._program_handle = run_cancellable_progress_worker(
                QThreadPool.globalInstance(),
                lambda progress, cancelled: self.remote_catalog.check_for_update(progress=progress, cancelled=cancelled),
                on_progress=install_progress,
                on_result=checked,
                on_error=check_failed,
            )
        except Exception as exc:
            check_failed(str(exc))

    def _nav_button(self, key: str, label: str) -> QPushButton:
        button = QPushButton(label)
        button.setObjectName("NavButton")
        button.setAccessibleName(label)
        button.setCheckable(True)
        button.setIcon(nav_icon(key))
        button.setIconSize(nav_icon_size())
        button.clicked.connect(lambda _checked=False, page=key: self.show_page(page))
        self.nav_group.addButton(button)
        self.nav[key] = button
        return button


    def _refresh_nav_icons(self) -> None:
        """Rebuild sidebar icons after a theme change so every icon stays legible."""
        for key, button in getattr(self, "nav", {}).items():
            button.setIcon(nav_icon(key))
            button.setIconSize(nav_icon_size())

    def _apply_runtime_settings(self) -> None:
        requested_theme = self.settings.theme()
        selected_theme = theme.set_active_theme(requested_theme)
        if selected_theme != requested_theme:
            self.settings.set_theme(selected_theme)
            self.settings.sync()
        QThreadPool.globalInstance().setMaxThreadCount(recommended_worker_count())
        apply_visual_settings(self.settings.tactic_visuals())

        pages = getattr(self, "pages", {})
        for page in pages.values():
            apply_settings = getattr(page, "apply_runtime_settings", None)
            if callable(apply_settings):
                apply_settings()

        if selected_theme == self._applied_theme:
            return
        self._applied_theme = selected_theme
        self._refresh_nav_icons()

        app = QApplication.instance()
        if app is not None:
            self.setStyleSheet("")
            theme.apply_to_application(app)

        for page in pages.values():
            refresh_theme = getattr(page, "refresh_theme", None)
            if callable(refresh_theme):
                refresh_theme()
            page.update()
            for child in page.findChildren(QWidget):
                child_refresh = getattr(child, "refresh_theme", None)
                if callable(child_refresh):
                    child_refresh()
                child.update()

    def _restore_csv_from_backup(self, path: str) -> None:
        self.show_page("data_sync")
        self.pages["data_sync"].import_user_bundle_path(path)

    def _shared_data_changed(self) -> None:
        """Invalidate shared presentation state after import/master/image changes."""
        invalidate_presentation_caches()
        self.catalog.invalidate()
        self.portraits.invalidate_changed()
        for page in self.pages.values():
            page.invalidate_cache()

        current = self.pages.get(getattr(self, "current_page", ""))
        if current is not None:
            current.request_refresh()

    def _page_refresh_failed(self, key: str, message: str) -> None:
        if not self._close_prepared and self.current_page == key:
            show_error(self, "화면 갱신 실패", message)

    def show_page(self, key: str) -> None:
        if self._close_prepared or key not in self._page_factories:
            return
        if key not in self.pages and hasattr(self, "_loading_page"):
            self._page_request_serial += 1
            serial = self._page_request_serial
            self._pending_page = key
            self._loading_label.setText(dict(self.PAGE_ORDER).get(key, key) + " 불러오는 중…")
            self.stack.setCurrentWidget(self._loading_page)
            self.nav[key].setChecked(True)
            QTimer.singleShot(30, lambda: self._finish_pending_page(key, serial))
            return
        self._pending_page = None
        self._finish_page_open(key)

    def _finish_pending_page(self, key, serial):
        if self._pending_page == key and self._page_request_serial == serial:
            self._finish_page_open(key)

    def _finish_page_open(self, key):
        if self._close_prepared:
            return
        self._pending_page = None
        try:
            page = self._ensure_page(key)
        except Exception as exc:
            # A clicked exclusive button changes selection before this slot.
            # Restore the previous page selection and leave the factory retryable.
            self.nav[self.current_page].setChecked(True)
            if self.current_page in self.pages:
                self.stack.setCurrentWidget(self.pages[self.current_page])
            show_error(self, "화면 열기 실패", exc)
            return

        if self.current_page == key and self.stack.currentWidget() is page and page.page_active:
            self.nav[key].setChecked(True)
            page.request_refresh()
            return

        old = self.pages.get(getattr(self, "current_page", ""))
        if old is not None:
            old.set_active(False)

        self.current_page = key
        self.stack.setCurrentWidget(page)
        self.nav[key].setChecked(True)

        try:
            page.set_active(True)
        except Exception as exc:
            show_error(self, "화면 갱신 실패", exc)

    def _close_blocker(self) -> str | None:
        for key, page in self.pages.items():
            try:
                reason = page.close_block_reason()
            except Exception as exc:
                raise RuntimeError(f"{key} 화면 상태를 확인하지 못했습니다.") from exc
            if reason:
                return str(reason)
        return None

    def _prepare_pages_for_close(self) -> None:
        for key, page in self.pages.items():
            try:
                page.prepare_close()
            except Exception as exc:
                raise RuntimeError(f"{key} 화면을 정리하지 못했습니다.") from exc

    def _abort_pending_application_update(self) -> None:
        pending = self._pending_app_update
        self._pending_app_update = None
        if pending is not None:
            self._clear_background_activity("program-update")
            _, finish_startup = pending
            finish_startup()

    def _resume_after_close_failure(self) -> None:
        self._close_prepared = False
        self.portraits.resume_requests()
        self.centralWidget().setEnabled(True)
        page = self.pages.get(self.current_page)
        if page is not None:
            page.set_active(True)
        self._abort_pending_application_update()

    def _retry_close(self) -> None:
        if self._close_retry_pending:
            return
        self._close_retry_pending = True

        def retry():
            self._close_retry_pending = False
            if self._close_prepared and not self._repo_closed:
                self.close()

        QTimer.singleShot(100, retry)

    def _wait_for_program_cancel_then_close(self):
        if not self._close_after_program_job:
            return
        page = self.pages.get("data_sync")
        if page is not None and page.close_block_reason():
            QTimer.singleShot(150, self._wait_for_program_cancel_then_close)
            return
        self._close_after_program_job = False
        self.close()

    def closeEvent(self, event):  # noqa: N802
        if self._repo_closed:
            event.accept()
            return

        if not self._close_prepared:
            try:
                blocker = self._close_blocker()
            except RuntimeError as exc:
                self._abort_pending_application_update()
                show_error(self, "종료 준비 실패", exc)
                event.ignore()
                return
            if blocker:
                page = self.pages.get("data_sync")
                if page is not None and page.close_block_reason() and page._program_handle is not None:
                    if not self._close_after_program_job:
                        answer = QMessageBox.question(self, "종료", "프로그램 데이터 다운로드를 취소하고 안전하게 종료할까요?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
                        if answer == QMessageBox.StandardButton.Yes:
                            self._cancel_startup_program_data()
                            self._close_after_program_job = True
                            QTimer.singleShot(150, self._wait_for_program_cancel_then_close)
                    event.ignore()
                    return
                self._abort_pending_application_update()
                QMessageBox.information(self, "작업 진행 중", blocker)
                event.ignore()
                return

            # Block navigation and new portrait requests before flushing pages.
            self._close_prepared = True
            self.centralWidget().setEnabled(False)
            self.portraits.suspend_requests()
            try:
                self._prepare_pages_for_close()
            except RuntimeError as exc:
                self._resume_after_close_failure()
                show_error(self, "종료 준비 실패", exc)
                event.ignore()
                return
            if self._auto_backup_handle is not None:
                self._auto_backup_handle.cancel()

        # Do not clear queued runnables: their finished signals release the
        # worker registry. Poll actual pool completion without blocking the GUI.
        try:
            if (active_worker_count() > 0
                    or not QThreadPool.globalInstance().waitForDone(0)
                    or not self.portraits.pool.waitForDone(0)):
                event.ignore()
                self._retry_close()
                return
            self.portraits.invalidate()
            self.repo.close()
        except Exception as exc:
            self._resume_after_close_failure()
            show_error(self, "종료 실패", exc)
            event.ignore()
            return

        self._repo_closed = True
        pending = self._pending_app_update
        self._pending_app_update = None
        if pending is not None:
            staged_update, _ = pending
            self._app_update_checking = False
            try:
                self.application_updater.launch_staged_update(staged_update, parent_pid=os.getpid())
            except Exception as exc:
                # The repository is already closed: do not resume this GUI.
                # No helper was started, so the existing installation is intact.
                show_error(self, "업데이트 실행 실패 · 프로그램 종료 후 다시 실행하세요", exc)
        event.accept()
