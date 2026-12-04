from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QFormLayout,
    QHBoxLayout,
    QKeySequenceEdit,
    QLineEdit,
    QLabel,
    QMessageBox,
    QPushButton,
)

from ... import __version__
from ...repository import Repository
from ...services.app_update import ApplicationUpdater
from ...settings import OverlayHotkeys, validate_overlay_hotkeys
from .. import theme
from ..app_settings import AppSettings
from ..widgets import page_layout, section_panel
from .base import DeferredRefreshPage


class SettingsPage(DeferredRefreshPage):
    settingsChanged = Signal()
    dataChanged = Signal()
    updateCheckRequested = Signal()

    def __init__(self, repo: Repository, settings: AppSettings, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.settings = settings
        root = page_layout(self, "설정")
        root.addWidget(self._build_general_panel())
        root.addWidget(self._build_program_update_panel())
        root.addWidget(self._build_overlay_panel())
        root.addStretch(1)
        root.addLayout(self._build_actions())

    def _build_general_panel(self):
        panel, layout = section_panel("일반")
        form = QFormLayout()
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(10)

        self.theme_combo = QComboBox()
        for key, label in theme.theme_choices():
            self.theme_combo.addItem(label, key)
        form.addRow("테마", self.theme_combo)
        self.developer_mode = QCheckBox("ID · UID · 출처 · 진단 및 연구용 기능 표시")
        form.addRow("개발자 모드", self.developer_mode)
        self.dummy_research_button = QPushButton("허수아비 실측 검증 (연구용)")
        self.dummy_research_button.setVisible(self.settings.developer_mode())
        self.dummy_research_button.clicked.connect(self._open_dummy_research)
        form.addRow("", self.dummy_research_button)

        layout.addLayout(form)
        return panel

    def _open_dummy_research(self):
        if not self.settings.developer_mode():
            return
        from ..dialogs.acid_dummy_workbench import AcidDummyWorkbenchDialog
        AcidDummyWorkbenchDialog(self).exec()

    def _build_program_update_panel(self):
        panel, layout = section_panel("프로그램 업데이트")
        form = QFormLayout()
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(10)

        form.addRow("현재 버전", QLabel(f"v{__version__}"))
        self.program_update_url = QLineEdit()
        self.program_update_url.setPlaceholderText(AppSettings.DEFAULT_PROGRAM_UPDATE_RELEASE_URL)
        self.program_update_url.setClearButtonEnabled(True)
        form.addRow("업데이트 주소", self.program_update_url)

        self.program_update_auto = QCheckBox("시작 시 업데이트 확인")
        form.addRow("", self.program_update_auto)
        layout.addLayout(form)

        row = QHBoxLayout()
        row.addStretch(1)
        check = QPushButton("업데이트 확인")
        check.setToolTip("현재 입력한 업데이트 주소와 자동 확인 설정을 저장하고 확인합니다.")
        check.clicked.connect(self._request_update_check)
        row.addWidget(check)
        layout.addLayout(row)
        return panel

    def _validated_update_url(self) -> str | None:
        try:
            return ApplicationUpdater.normalize_release_url(self.program_update_url.text())
        except ValueError as exc:
            QMessageBox.information(self, "프로그램 업데이트", str(exc))
            return None

    def _request_update_check(self) -> None:
        release_url = self._validated_update_url()
        if release_url is None:
            return
        self.settings.set_program_update_release_url(release_url)
        self.settings.set_program_update_auto_check(self.program_update_auto.isChecked())
        self.settings.sync()
        self.updateCheckRequested.emit()

    def _build_overlay_panel(self):
        panel, layout = section_panel("오버레이 전역 단축키")
        form = QFormLayout()
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(10)

        self.hotkey_previous = self._hotkey_editor()
        self.hotkey_next = self._hotkey_editor()
        self.hotkey_lock = self._hotkey_editor()
        form.addRow("이전 단계", self.hotkey_previous)
        form.addRow("다음 단계", self.hotkey_next)
        form.addRow("클릭 통과 전환", self.hotkey_lock)
        layout.addLayout(form)
        return panel

    @staticmethod
    def _hotkey_editor() -> QKeySequenceEdit:
        editor = QKeySequenceEdit()
        editor.setMaximumSequenceLength(1)
        editor.setClearButtonEnabled(True)
        return editor

    def _build_actions(self):
        row = QHBoxLayout()
        row.addStretch(1)
        reset = QPushButton("기본값 복원")
        save = QPushButton("설정 저장")
        save.setObjectName("AccentButton")
        reset.clicked.connect(self._reset_defaults)
        save.clicked.connect(self._save)
        row.addWidget(reset)
        row.addWidget(save)
        return row

    def refresh(self) -> None:
        self.developer_mode.setChecked(self.settings.developer_mode())
        self.dummy_research_button.setVisible(self.settings.developer_mode())
        selected = theme.active_theme()
        index = self.theme_combo.findData(selected)
        self.theme_combo.setCurrentIndex(max(0, index))
        self.program_update_url.setText(self.settings.program_update_release_url())
        self.program_update_auto.setChecked(self.settings.program_update_auto_check())
        hotkeys = self.settings.overlay_hotkeys()
        self.hotkey_previous.setKeySequence(QKeySequence(hotkeys.previous))
        self.hotkey_next.setKeySequence(QKeySequence(hotkeys.next))
        self.hotkey_lock.setKeySequence(QKeySequence(hotkeys.toggle_lock))

    @staticmethod
    def _portable(editor: QKeySequenceEdit) -> str:
        return editor.keySequence().toString(QKeySequence.SequenceFormat.PortableText)

    def _validated_hotkeys(self) -> OverlayHotkeys | None:
        hotkeys = OverlayHotkeys(
            previous=self._portable(self.hotkey_previous),
            next=self._portable(self.hotkey_next),
            toggle_lock=self._portable(self.hotkey_lock),
        )
        try:
            return validate_overlay_hotkeys(hotkeys)
        except ValueError as exc:
            QMessageBox.information(self, "오버레이 단축키", str(exc))
            return None

    def _save(self) -> None:
        hotkeys = self._validated_hotkeys()
        if hotkeys is None:
            return
        release_url = self._validated_update_url()
        if release_url is None:
            return
        self.settings.set_developer_mode(self.developer_mode.isChecked())
        self.dummy_research_button.setVisible(self.settings.developer_mode())
        self.settings.set_theme(str(self.theme_combo.currentData() or AppSettings.DEFAULT_THEME))
        self.settings.set_program_update_release_url(release_url)
        self.settings.set_program_update_auto_check(self.program_update_auto.isChecked())
        self.settings.set_overlay_hotkeys(hotkeys)
        self.settings.sync()
        self.settingsChanged.emit()
        QMessageBox.information(self, "설정", "설정을 저장했습니다.")

    def _reset_defaults(self) -> None:
        answer = QMessageBox.question(
            self,
            "기본값 복원",
            "테마, 프로그램 업데이트 설정과 오버레이 단축키를 기본값으로 되돌릴까요?\n택틱/오버레이 표시 색상과 크기는 유지됩니다.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.settings.set_developer_mode(False)
        self.settings.set_theme(AppSettings.DEFAULT_THEME)
        self.settings.set_program_update_release_url(AppSettings.DEFAULT_PROGRAM_UPDATE_RELEASE_URL)
        self.settings.set_program_update_auto_check(True)
        self.settings.set_overlay_hotkeys(AppSettings.DEFAULT_HOTKEYS)
        self.settings.sync()
        self.refresh()
        self.settingsChanged.emit()
