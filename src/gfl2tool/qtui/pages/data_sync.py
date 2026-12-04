from __future__ import annotations

import json
import re
import zipfile
from pathlib import Path

from PySide6.QtCore import QThreadPool, Signal, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QFileDialog,
    QDialog,
    QDialogButtonBox,
    QTextEdit,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QProgressBar,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ...repository import Repository
from ...services.data_exchange import import_user_csv_bundle
from ...services.remote_catalog import DEFAULT_STATIC_API_URL, RemoteCatalogBootstrap
from ...services.account_snapshot_diff import compare_user_csv_bundles, format_snapshot_diff, summarize_user_csv_bundle
from ...services.exporter_version import EXPORTER_RELEASES_URL, inspect_exporter_bundle
from ...services.account_captures import format_capture_summary
from ...services.tactic_equipment import ImportedEquipmentStore
from ...services.data_quality import build_data_quality_snapshot, format_data_quality_snapshot
from ..data import OwnedDollCatalog
from ..data_entry import ManualInventoryWidget, OcrInventoryWidget
from ..images import PortraitLoader, shared_portrait_loader
from ..widgets import BusyButton, page_layout, section_panel, show_error
from ..workers import run_worker, run_cancellable_progress_worker
from .base import DeferredRefreshPage


class DataSyncPage(DeferredRefreshPage):
    """Three explicit synchronization paths: user bundle, GF2Tools backup, REST catalog."""

    dataChanged = Signal()
    userBundleImported = Signal()
    navigateRequested = Signal(str)

    def __init__(
        self, repo: Repository, catalog: OwnedDollCatalog | None = None,
        portraits: PortraitLoader | None = None, parent=None,
    ):
        super().__init__(parent)
        self.repo = repo
        self.catalog = catalog or OwnedDollCatalog(repo)
        self.portraits = portraits or shared_portrait_loader(self)
        self.remote_catalog = RemoteCatalogBootstrap(self.repo.path.parent)
        self.pool = QThreadPool.globalInstance()
        self._program_job_active = False
        self._program_handle = None
        self._program_cancel_requested = False

        root = page_layout(
            self,
            "데이터 동기화",
            "사용자 데이터와 프로그램 데이터를 가져오거나 직접 입력합니다.",
        )
        self.tabs = QTabWidget()

        import_tab = QWidget()
        import_layout = QVBoxLayout(import_tab)
        import_layout.setContentsMargins(10, 10, 10, 10)
        import_layout.setSpacing(10)
        import_layout.addWidget(self._build_user_bundle_panel())
        import_layout.addWidget(self._build_backup_panel())
        import_layout.addWidget(self._build_rest_panel())
        import_layout.addStretch(1)
        self.tabs.addTab(import_tab, "데이터 가져오기")

        manual_tab = QWidget()
        manual_layout = QVBoxLayout(manual_tab)
        manual_layout.setContentsMargins(10, 10, 10, 10)
        manual_layout.setSpacing(8)
        manual_tabs = QTabWidget()
        self.manual_entry = ManualInventoryWidget(self.repo, self.catalog, self.portraits)
        self.manual_entry.dataChanged.connect(self._changed)
        manual_tabs.addTab(self.manual_entry, "직접 입력")
        self.ocr_entry = OcrInventoryWidget(self.repo, self.catalog, self.portraits)
        self.ocr_entry.dataChanged.connect(self._changed)
        manual_tabs.addTab(self.ocr_entry, "리몰딩 OCR")
        manual_layout.addWidget(manual_tabs, 1)
        self.tabs.addTab(manual_tab, "수동으로 입력")

        root.addWidget(self.tabs, 1)

    def _build_user_bundle_panel(self):
        panel, layout = section_panel(
            "사용자 데이터",
            "CSV Exporter에서 저장한 계정 ZIP을 가져옵니다.",
        )
        row = QHBoxLayout()
        button = QPushButton("사용자 CSV 묶음 가져오기…")
        button.setObjectName("AccentButton")
        button.clicked.connect(self._import_user_bundle)
        row.addWidget(button)
        compare_button = QPushButton("사용자 CSV 2개 비교…")
        compare_button.setToolTip("서로 다른 시점에 추출한 ZIP의 보유 변화만 비교합니다. 현재 데이터는 변경하지 않습니다.")
        compare_button.clicked.connect(self._compare_user_bundles)
        row.addWidget(compare_button)
        capture_button = QPushButton("계정 상세 정보")
        capture_button.setToolTip("가져온 계정 상태를 확인합니다.")
        capture_button.clicked.connect(self._show_account_capture)
        row.addWidget(capture_button)
        row.addStretch(1)
        layout.addLayout(row)
        note = QLabel("보유 인형 · 장비 · 리몰딩 · 게임 제대")
        note.setObjectName("Muted")
        note.setWordWrap(True)
        layout.addWidget(note)
        return panel

    def _suggest_exporter_update(self, path: str | Path) -> None:
        """Inform only after successful legacy import; never block CSV import."""
        try:
            info = inspect_exporter_bundle(path)
        except (OSError, ValueError, KeyError, zipfile.BadZipFile, json.JSONDecodeError):
            return
        if not (info.is_exporter and info.legacy):
            return
        message = QMessageBox(self)
        message.setWindowTitle("CSV Exporter 업데이트")
        message.setIcon(QMessageBox.Icon.Information)
        message.setText("이 ZIP은 구버전 CSV Exporter에서 생성되었습니다.")
        message.setInformativeText(
            "기존 데이터는 정상적으로 가져왔습니다. "
            "신규 계정 정보를 수집하려면 최신 CSV Exporter를 사용하세요."
        )
        open_button = message.addButton("최신 Exporter 다운로드", QMessageBox.ButtonRole.AcceptRole)
        message.addButton("나중에", QMessageBox.ButtonRole.RejectRole)
        message.exec()
        if message.clickedButton() is open_button:
            QDesktopServices.openUrl(QUrl(EXPORTER_RELEASES_URL))

    def _show_account_capture(self) -> None:
        QMessageBox.information(self, "계정 상세 정보", format_capture_summary(self.repo))

    def _build_backup_panel(self):
        panel, layout = section_panel(
            "백업 · 복원",
            "기존 GF2Tools 백업은 백업 · 복원에서 관리합니다.",
        )
        row = QHBoxLayout()
        button = QPushButton("백업 · 복원 열기")
        button.clicked.connect(lambda: self.navigateRequested.emit("backup"))
        row.addWidget(button)
        row.addStretch(1)
        layout.addLayout(row)
        return panel

    def _build_rest_panel(self):
        panel, layout = section_panel(
            "프로그램 기본 데이터",
            "기본 데이터를 업데이트하거나 오프라인 ZIP으로 설치합니다.",
        )
        address = QLabel("공식 API")
        address.setToolTip(DEFAULT_STATIC_API_URL)
        address.setObjectName("Muted")
        layout.addWidget(address)

        row = QHBoxLayout()
        self.program_sync_btn = BusyButton("프로그램 데이터 업데이트")
        self.program_sync_btn.setObjectName("AccentButton")
        self.program_sync_btn.setToolTip("최신 프로그램 데이터를 확인하고 설치합니다.")
        self.program_sync_btn.clicked.connect(self._sync_program_catalog)
        self.offline_import_btn = BusyButton("오프라인 ZIP 가져오기…")
        self.offline_import_btn.setToolTip("미리 받은 프로그램 데이터 ZIP을 설치합니다.")
        self.offline_import_btn.clicked.connect(self._import_offline_program_package)
        row.addWidget(self.program_sync_btn)
        row.addWidget(self.offline_import_btn)
        self.program_cancel_btn = QPushButton("다운로드 취소")
        self.program_cancel_btn.clicked.connect(self.cancel_program_job)
        self.program_cancel_btn.hide()
        row.addWidget(self.program_cancel_btn)
        self.diagnostics_btn = QPushButton("데이터 연결 점검…")
        self.diagnostics_btn.setToolTip("설치된 Table과 사용자 데이터의 ID 연결 상태를 읽기 전용으로 확인합니다.")
        self.diagnostics_btn.clicked.connect(self._show_data_quality)
        row.addWidget(self.diagnostics_btn)
        row.addStretch(1)
        layout.addLayout(row)

        self.program_data_status = QLabel("현재 데이터: 확인 중")
        self.program_data_status.setObjectName("Muted")
        self.program_data_status.setWordWrap(True)
        layout.addWidget(self.program_data_status)
        self.program_data_progress = QProgressBar()
        self.program_data_progress.setAccessibleName("프로그램 데이터 작업 진행률")
        self.program_data_progress.hide()
        layout.addWidget(self.program_data_progress)
        return panel

    def refresh(self) -> None:
        if self._program_job_active:
            return
        current = self.remote_catalog.installed_display_version()
        self.program_data_status.setText(f"현재 데이터: {current or '미설치'}")

    def on_deactivated(self) -> None:
        self.ocr_entry.stop_continuous()

    def _changed(self) -> None:
        self.catalog.invalidate()
        self.dataChanged.emit()

    def _import_user_bundle(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "사용자 CSV 묶음 가져오기", "", "GFL2 사용자 ZIP (*.zip);;ZIP (*.zip)"
        )
        if path:
            self.import_user_bundle_path(path)

    def import_user_bundle_path(self, path: str) -> None:
        """Shared preview/confirmation and import for CSV selected on either page."""
        try:
            preview = summarize_user_csv_bundle(path, data_root=self.repo.path.parent)
        except (OSError, ValueError, zipfile.BadZipFile, RuntimeError) as exc:
            show_error(self, "사용자 CSV 확인 실패", exc)
            return
        current = self.repo.inventory_summary()
        lines = ["현재 저장된 데이터를 이 CSV로 교체합니다.", ""]
        for filename, label, key in (
            ("dolls.csv", "인형", "dolls"),
            ("remoldings.csv", "리몰딩", "remoldings"),
            ("weapons.csv", "무기", None),
            ("items.csv", "아이템 종류", None),
        ):
            if filename in preview:
                current_count = int(current.get(key) or 0) if key else None
                text = f"{current_count:,} → " if current_count is not None else ""
                lines.append(f"{label}: {text}{preview[filename]:,}개")
        lines.extend(("", "기존 데이터로 되돌리려면 이전 백업이 필요합니다. 가져올까요?"))
        if QMessageBox.question(
            self, "사용자 CSV 가져오기 미리보기", "\n".join(lines),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return
        try:
            counts = import_user_csv_bundle(self.repo, path, replace=True)
        except Exception as exc:
            show_error(self, "사용자 CSV 묶음 가져오기 실패", exc)
            return
        # Verify the committed data, not just the input ZIP's row counts.
        # Both supplied exporter ZIPs pass the importer in isolation; if users
        # still see stale UI, a result/status report distinguishes the import
        # from a later page refresh or an incorrect working data directory.
        actual = self.repo.inventory_summary()
        equipment = ImportedEquipmentStore(self.repo).load()
        mismatches = [
            name for name, expected, seen in (
                ("인형", counts.get("dolls", 0), actual.get("dolls", -1)),
                ("리몰딩", counts.get("remoldings", 0), actual.get("remoldings", -1)),
                ("제대", counts.get("formations", 0), actual.get("game_formations", -1)),
                ("무기", counts.get("weapons", 0), len(equipment.get("weapons_by_uid") or {})),
            ) if expected != seen
        ]
        if not mismatches:
            try:
                self.repo.set_meta("dashboard_user_data_version", str(self.remote_catalog.installed_identity() or ""))
            except (OSError, ValueError, RuntimeError):
                mismatches.append("데이터 버전 기록")
        self._changed()
        self.userBundleImported.emit()
        summary = " · ".join(
            f"{label} {counts.get(key, 0):,}" for key, label in (
                ("dolls", "인형"), ("remoldings", "리몰딩"), ("formations", "제대"),
                ("equipment_dolls", "장비 인형"), ("weapons", "무기"),
            )
        )
        if counts.get("v35_csv_count"):
            summary += f"\nCSV {counts['v35_csv_count']}종 · 돌파 미관측 {counts['rank_unobserved']}명"
        if mismatches:
            QMessageBox.warning(self, "가져오기 확인 필요",
                                f"불러오기는 완료됐지만 저장 결과의 수량이 다릅니다: {', '.join(mismatches)}\n"
                                "현재 데이터 화면을 새로고침하거나 저장 경로를 확인하세요.")
        else:
            QMessageBox.information(self, "사용자 데이터 가져오기", f"저장 및 확인 완료\n{summary}")
        self._suggest_exporter_update(path)

    def _compare_user_bundles(self) -> None:
        before, _ = QFileDialog.getOpenFileName(
            self, "이전 시점 사용자 CSV ZIP 선택", "", "사용자 CSV ZIP (*.zip)"
        )
        if not before:
            return
        after, _ = QFileDialog.getOpenFileName(
            self, "나중 시점 사용자 CSV ZIP 선택", "", "사용자 CSV ZIP (*.zip)"
        )
        if not after:
            return
        try:
            report = format_snapshot_diff(compare_user_csv_bundles(before, after, data_root=self.repo.path.parent))
        except (OSError, ValueError, zipfile.BadZipFile, RuntimeError) as exc:
            show_error(self, "사용자 CSV 비교 실패", exc)
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("사용자 CSV 보유 변화")
        dialog.resize(700, 560)
        layout = QVBoxLayout(dialog)
        note = QLabel("두 파일을 읽기 전용으로 비교했습니다. 인형이나 장비 데이터는 변경하지 않았습니다.")
        note.setWordWrap(True)
        layout.addWidget(note)
        result = QTextEdit()
        result.setReadOnly(True)
        result.setPlainText(report)
        layout.addWidget(result, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.exec()

    def _show_data_quality(self) -> None:
        try:
            report = format_data_quality_snapshot(build_data_quality_snapshot(self.repo))
        except Exception as exc:
            show_error(self, "데이터 연결 점검 실패", exc)
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("데이터 연결 점검")
        dialog.resize(720, 590)
        layout = QVBoxLayout(dialog)
        note = QLabel("현재 설치된 프로그램 데이터와 사용자 보유 정보를 읽기 전용으로 분석합니다. 자동 수정하지 않습니다.")
        note.setWordWrap(True)
        layout.addWidget(note)
        output = QTextEdit()
        output.setReadOnly(True)
        output.setPlainText(report)
        layout.addWidget(output, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        dialog.exec()

    def _program_job_busy(self, busy: bool, *, offline: bool = False) -> None:
        self._program_job_active = busy
        if not busy:
            self._program_handle = None
            self._program_cancel_requested = False
        self.program_data_progress.setVisible(busy and not offline)
        if busy and not offline:
            self.program_data_progress.setRange(0, 0)
        self.program_cancel_btn.setVisible(busy and not offline)
        self.program_cancel_btn.setEnabled(busy and not offline)
        self.diagnostics_btn.setEnabled(not busy)
        if offline:
            self.offline_import_btn.set_busy(busy, "오프라인 패키지 확인 중…")
            self.program_sync_btn.setEnabled(not busy)
        else:
            self.program_sync_btn.set_busy(busy, "최신 프로그램 데이터 확인 중…")
            self.offline_import_btn.setEnabled(not busy)

    def cancel_program_job(self) -> bool:
        if not self._program_job_active or self._program_handle is None:
            return False
        self._program_cancel_requested = True
        self._program_handle.cancel()
        self.program_cancel_btn.setEnabled(False)
        self.program_data_status.setText("취소 요청됨 · 현재 네트워크 요청 또는 안전한 설치 단계가 끝나면 중단합니다.")
        return True

    def program_progress(self, text: str) -> None:
        if not self._program_cancel_requested:
            self.program_data_status.setText(text)
            match = re.search(r"(?<!\d)(\d{1,3})%", text)
            self.program_data_progress.setRange(0, 100 if match else 0)
            if match:
                self.program_data_progress.setValue(min(100, int(match.group(1))))

    def _program_sync_result(self, result) -> None:
        self.program_data_status.setText(result.message)
        if result.changed:
            self._changed()
        if result.cancelled or self._program_cancel_requested:
            return
        if result.failed:
            QMessageBox.warning(self, "프로그램 데이터 다운로드 실패", result.message)
        else:
            QMessageBox.information(self, "프로그램 데이터 다운로드", result.message)

    def _program_sync_error(self, error: str) -> None:
        if not self._program_cancel_requested:
            show_error(self, "프로그램 데이터 다운로드 실패", error)

    def _sync_program_catalog(self) -> None:
        if self._program_job_active:
            return
        self._program_job_busy(True)
        try:
            self._program_handle = run_cancellable_progress_worker(
                self.pool,
                lambda progress, cancelled: self.remote_catalog.sync_now(prepare_images=True, progress=progress, cancelled=cancelled),
                on_progress=self.program_progress,
                on_result=self._program_sync_result,
                on_error=self._program_sync_error,
                on_finished=lambda: self._program_job_busy(False),
            )
        except Exception as exc:
            self._program_job_busy(False)
            self._program_sync_error(str(exc))

    def _offline_sync_result(self, result) -> None:
        self.program_data_status.setText(result.message)
        if result.changed:
            self._changed()
        QMessageBox.information(self, "오프라인 프로그램 데이터", result.message)

    def _import_offline_program_package(self) -> None:
        if self._program_job_active:
            return
        path, _ = QFileDialog.getOpenFileName(
            self,
            "GF2Tools 오프라인 데이터 패키지 가져오기",
            "",
            "GF2Tools 오프라인 패키지 (gfl2-gf2tools-offline-table*.zip);;ZIP (*.zip)",
        )
        if not path or self._program_job_active:
            return
        self._program_job_busy(True, offline=True)
        try:
            run_worker(
                self.pool,
                lambda selected=path: self.remote_catalog.install_offline_package(selected),
                on_result=self._offline_sync_result,
                on_error=lambda error: show_error(self, "오프라인 프로그램 데이터 가져오기 실패", error),
                on_finished=lambda: self._program_job_busy(False, offline=True),
            )
        except Exception as exc:
            self._program_job_busy(False, offline=True)
            self._program_sync_error(str(exc))


    def close_block_reason(self) -> str:
        return "프로그램 데이터 설치 중입니다." if self._program_job_active else ""
