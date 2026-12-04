"""Separate navigation pages for existing ability and support calculators."""
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout

from ... import reference
from ...services.support_observations import SupportObservations
from ..dialogs.panel_calculation import AccountPanelWidget
from ...services.integrated_loadouts import uses_v35_capture
from ..dialogs.account_calculator import AccountCalculatorDialog
from ..dialogs.support_observation import SupportObservationDialog
from ..app_settings import AppSettings
from ..widgets import page_layout
from .base import DeferredRefreshPage


class AccountToolsPage(DeferredRefreshPage):
    navigateRequested = Signal(str)

    def __init__(self, repo, section, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.section = section
        self.content = None
        self.token = None
        root = page_layout(self, '능력치 계산' if section == 'ability' else '협동대열 BETA')
        self.status = QLabel('')
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        self.import_button = QPushButton('데이터 동기화')
        self.import_button.clicked.connect(lambda: self.navigateRequested.emit('data_sync'))
        root.addWidget(self.import_button)
        self.body = QVBoxLayout()
        root.addLayout(self.body, 1)
        self.status.hide()
        self.import_button.hide()

    def apply_runtime_settings(self):
        self.invalidate_cache()

    def invalidate_cache(self):
        self.token = None
        self.request_refresh()

    def refresh(self):
        token = (self.repo.state_token(), AppSettings().developer_mode())
        if self.token == token:
            return
        if getattr(self.content, 'stage_handle', None) is not None:
            self.content.cancel_stages()
            self.status.setText('계산 종료 후 메뉴를 다시 열어주세요.')
            self.status.show()
            return
        if self.content is not None:
            self.body.removeWidget(self.content)
            self.content.hide()
            self.content.deleteLater()
            self.content = None
        self.status.hide()
        self.import_button.hide()
        if self.section == 'ability' and not AppSettings().developer_mode():
            self.content = AccountPanelWidget(self.repo, {**reference.bundled_doll_display_names(), **reference.dolls()}, parent=self)
            self.content.load()
        elif self.section == 'support' and uses_v35_capture(self.repo):
            try:
                observation = SupportObservations.from_repo(self.repo)
                if observation is None:
                    raise ValueError('최신 계정 CSV를 다시 가져오세요.')
                self.content = SupportObservationDialog(observation, self, embedded=True, data_root=self.repo.path.parent)
            except (ValueError, OSError, KeyError, TypeError):
                self.status.setText('계정 CSV와 참조 데이터를 확인하세요.')
                self.status.show()
                self.import_button.show()
                return
        else:
            self.content = AccountCalculatorDialog(self.repo, self, section=self.section)
        self.content.setWindowFlags(Qt.WindowType.Widget)
        self.body.addWidget(self.content)
        self.content.show()
        self.token = token

    def close_block_reason(self):
        if getattr(self.content, 'stage_handle', None) is not None:
            return '협동대열 계산을 종료한 후 닫아주세요.'
        return ''

    def on_deactivated(self):
        if getattr(self.content, 'stage_handle', None) is not None:
            self.content.cancel_stages()
