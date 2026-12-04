from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal, QSettings
from datetime import datetime, timezone, timedelta
import hashlib
from PySide6.QtWidgets import (
    QCheckBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
)

from ... import reference
from ...repository import Repository
from ...services.checklist import CATEGORIES, CATEGORY_LABELS, ChecklistStore
from ..widgets import MetricCard, page_layout, section_panel
from .base import DeferredRefreshPage


_METRICS = (
    ("dolls", "보유 인형"),
    ("remoldings", "보유 리몰딩"),
    ("formations", "제대 편성"),
    ("data_sync", "게임 데이터 버전"),
)

_WORKFLOWS = (
    ("보유 현황", "inventory", "보유 현황 열기"),
    ("제대 편성", "formation", "제대 편성 열기"),
    ("리몰딩 최적화", "remolding_optimizer", "최적화 열기"),
    ("요리 계산기", "cooking", "요리 계산기 열기"),
    ("택틱 · 오버레이", "tactics", "택틱 편집기 열기"),
    ("데이터 동기화", "data_sync", "데이터 동기화 열기"),
)


class _ImmediateCheckBox(QCheckBox):
    """Toggle on mouse press so fast checklist sweeps never lose a click.

    QAbstractButton normally changes state on mouse release. When users rapidly
    sweep through several checklist rows, a release can land outside the row
    after the pointer has already moved to the next item. Toggling on press
    makes the visual state immediate while keyboard interaction keeps Qt's
    normal checkbox behaviour.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._left_press_toggled = False

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.isEnabled():
            self._left_press_toggled = True
            self.setChecked(not self.isChecked())
            self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._left_press_toggled:
            self._left_press_toggled = False
            event.accept()
            return
        super().mouseReleaseEvent(event)


class DashboardPage(DeferredRefreshPage):
    navigateRequested = Signal(str)

    def __init__(self, repo: Repository, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.checklist = ChecklistStore(repo.path.parent)
        self._hero_target = "data_sync"
        self._checklist_payload: dict | None = None
        self._checklist_dirty = False
        self._pending_checks: dict[tuple[str, str], bool] = {}
        self._checklist_structure = None
        self._check_widgets = {}
        self._category_titles = {}
        self._checklist_period_timer = QTimer(self)
        self._checklist_period_timer.setInterval(60_000)
        self._checklist_period_timer.timeout.connect(self._refresh_checklist_period)
        self._checklist_period_timer.timeout.connect(self._refresh_data_notice)
        self._checklist_save_timer = QTimer(self)
        self._checklist_save_timer.setSingleShot(True)
        self._checklist_save_timer.setInterval(1200)
        self._checklist_save_timer.timeout.connect(self._flush_checklist_changes)

        root = page_layout(self, "대시보드")
        root.addWidget(self._build_workflow_panel())
        self.hero = self._build_status_hero()
        root.addWidget(self.hero)
        root.addLayout(self._build_metrics_grid())
        root.addWidget(self._build_checklist_panel())
        root.addStretch(1)

    def _build_status_hero(self) -> QFrame:
        panel = QFrame()
        panel.setObjectName("Panel")
        layout = QHBoxLayout(panel)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(16)

        text = QVBoxLayout()
        text.setSpacing(5)
        title_row = QHBoxLayout()
        self.hero_title = QLabel("보유 데이터 확인 중")
        self.hero_title.setObjectName("SectionTitle")
        title_row.addWidget(self.hero_title)
        title_row.addStretch(1)
        text.addLayout(title_row)
        layout.addLayout(text, 1)

        self.hero_action = QPushButton("데이터 동기화 열기")
        self.hero_action.setObjectName("AccentButton")
        self.hero_action.clicked.connect(lambda: self.navigateRequested.emit(self._hero_target))
        layout.addWidget(self.hero_action)
        snooze = QPushButton("7일간 다시 보지 않기")
        snooze.clicked.connect(self._snooze_data_notice)
        layout.addWidget(snooze)
        panel.hide()
        return panel

    def _build_metrics_grid(self) -> QGridLayout:
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(10)
        self.cards: dict[str, MetricCard] = {}
        for index, (key, label) in enumerate(_METRICS):
            card = MetricCard(label)
            self.cards[key] = card
            grid.addWidget(card, 0, index)
        return grid

    def _build_checklist_panel(self) -> QFrame:
        panel, layout = section_panel("체크리스트")
        heading = QHBoxLayout()
        self.checklist_summary = QLabel("")
        self.checklist_summary.setObjectName("Muted")
        heading.addWidget(self.checklist_summary)
        heading.addStretch(1)
        manage = QPushButton("체크리스트 관리")
        manage.clicked.connect(lambda: self.navigateRequested.emit("checklist"))
        heading.addWidget(manage)
        layout.addLayout(heading)

        self.checklist_grid = QGridLayout()
        self.checklist_grid.setHorizontalSpacing(16)
        self.checklist_grid.setVerticalSpacing(12)
        layout.addLayout(self.checklist_grid)
        return panel

    @staticmethod
    def _clear_layout(layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            child = item.widget()
            if child is not None:
                child.deleteLater()
            nested = item.layout()
            if nested is not None:
                DashboardPage._clear_layout(nested)

    def _refresh_checklist_period(self) -> None:
        try:
            self._render_checklist()
        except Exception as exc:
            self.refreshFailed.emit(str(exc))

    def _render_checklist(self, payload: dict | None = None) -> None:
        # A refresh can arrive while the user is rapidly checking rows. Never
        # force a synchronous disk write or replace the live in-memory state in
        # that case; doing so made the checkbox appear to lag or briefly ignore
        # clicks on Windows. Calendar/reset reloads still happen whenever there
        # are no unsaved local edits.
        if payload is None:
            if self._checklist_dirty and self._checklist_payload is not None:
                payload = self._checklist_payload
            else:
                payload = self.checklist.load()
                self._checklist_payload = payload
        structure = tuple(
            (category, tuple((row["id"], row["label"]) for row in payload["items"][category]))
            for category in CATEGORIES
        )
        if structure == self._checklist_structure:
            for category in CATEGORIES:
                for row in payload["items"][category]:
                    widget = self._check_widgets[(category, row["id"])]
                    if widget.isChecked() == bool(row["checked"]):
                        continue
                    previous = widget.blockSignals(True)
                    try:
                        widget.setChecked(bool(row["checked"]))
                    finally:
                        widget.blockSignals(previous)
            self._update_checklist_summary(payload)
            return
        self._clear_layout(self.checklist_grid)
        self._check_widgets.clear()
        self._category_titles.clear()
        for column, category in enumerate(CATEGORIES):
            box = QFrame()
            box.setObjectName("ChecklistCategoryCard")
            box.setMinimumWidth(300)
            box.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
            box_layout = QVBoxLayout(box)
            box_layout.setContentsMargins(14, 12, 14, 14)
            box_layout.setSpacing(8)
            box_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
            rows = payload["items"][category]
            done = sum(1 for row in rows if row.get("checked"))
            title = QLabel(f"{CATEGORY_LABELS[category]}  {done}/{len(rows)}")
            title.setObjectName("SectionTitle")
            title.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
            box_layout.addWidget(title)
            self._category_titles[category] = title
            for row in rows:
                checkbox = _ImmediateCheckBox(str(row.get("label") or ""))
                checkbox.setObjectName("ChecklistCheckBox")
                checkbox.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
                checkbox.setChecked(bool(row.get("checked")))
                checkbox.setToolTip(str(row.get("label") or ""))
                item_id = str(row.get("id") or "")
                checkbox.toggled.connect(
                    lambda checked, c=category, i=item_id: self._checklist_toggled(c, i, checked)
                )
                self._check_widgets[(category, item_id)] = checkbox
                box_layout.addWidget(checkbox)
            # Daily has more rows than weekly/monthly. Keep every category
            # anchored to the top and leave the remaining shared card height
            # genuinely blank instead of stretching the few rows vertically.
            box_layout.addStretch(1)
            self.checklist_grid.addWidget(box, 0, column, alignment=Qt.AlignmentFlag.AlignTop)
        for column in range(len(CATEGORIES)):
            self.checklist_grid.setColumnStretch(column, 1)
        self._checklist_structure = structure
        self._update_checklist_summary(payload)

    def _update_checklist_summary(self, payload: dict) -> None:
        for category, title in self._category_titles.items():
            rows = payload["items"][category]
            title.setText(f"{CATEGORY_LABELS[category]}  {sum(bool(row['checked']) for row in rows)}/{len(rows)}")
        self.checklist_summary.setText(
            " · ".join(
                f"{CATEGORY_LABELS[category]} "
                f"{sum(1 for row in payload['items'][category] if row.get('checked'))}/{len(payload['items'][category])}"
                for category in CATEGORIES
            )
        )

    def _checklist_toggled(self, category: str, item_id: str, checked: bool) -> None:
        payload = self._checklist_payload
        if payload is None or category not in CATEGORIES:
            self.request_refresh()
            return
        for item in payload["items"][category]:
            if str(item.get("id") or "") == str(item_id):
                item["checked"] = bool(checked)
                self._pending_checks[(category, item_id)] = bool(checked)
                self._checklist_dirty = True
                self._update_checklist_summary(payload)
                # Re-arm a deliberately relaxed timer for every click. Mouse
                # state changes are immediate; disk I/O happens only after the
                # user has stopped interacting for a moment.
                self._checklist_save_timer.start()
                return
        self.request_refresh()

    def _flush_checklist_changes(self, *, durable: bool = True) -> None:
        if not self._checklist_dirty or self._checklist_payload is None:
            return
        payload = self._checklist_payload
        try:
            self._checklist_payload = self.checklist.merge_checks(
                payload["periods"], self._pending_checks, durable=durable
            )
        except Exception as exc:
            self._checklist_dirty = True
            self.refreshFailed.emit(f"체크리스트 저장에 실패했습니다: {exc}")
            return
        self._checklist_dirty = False
        self._pending_checks.clear()
        if self.page_active:
            self._render_checklist(self._checklist_payload)

    def on_activated(self) -> None:
        self._checklist_period_timer.start()
        if self._checklist_dirty:
            self._checklist_save_timer.start()

    def on_deactivated(self) -> None:
        self._checklist_period_timer.stop()
        if self._checklist_save_timer.isActive():
            self._checklist_save_timer.stop()
        self._flush_checklist_changes(durable=True)

    def prepare_close(self) -> None:
        self._flush_checklist_changes(durable=True)
        if self._checklist_dirty:
            raise RuntimeError("체크리스트를 저장하지 못했습니다.")
        super().prepare_close()

    def _build_workflow_panel(self) -> QFrame:
        panel, layout = section_panel("주요 작업")
        grid = QGridLayout()
        grid.setSpacing(6)
        for index, (title, page_key, button_text) in enumerate(_WORKFLOWS):
            button = QPushButton(title)
            button.setToolTip(button_text)
            button.clicked.connect(lambda _checked=False, key=page_key: self.navigateRequested.emit(key))
            grid.addWidget(button, index // 6, index % 6)
            grid.setColumnStretch(index % 6, 1)
        layout.addLayout(grid)
        return panel

    def _notice_settings(self):
        # Scope dismissal to this local database, not another account installation.
        identity = hashlib.sha256(str(self.repo.path.resolve()).encode()).hexdigest()
        return QSettings("GFL2 Tools", "GFL2 Tools"), f"dashboard/{identity}/snooze_until"

    def _snooze_data_notice(self):
        settings, key = self._notice_settings()
        settings.setValue(key, (datetime.now(timezone.utc) + timedelta(days=7)).isoformat())
        self.hero.hide()

    def refresh(self) -> None:
        self._render_checklist()
        summary = self.repo.inventory_summary()
        doll_count = int(summary.get("dolls", 0))
        remolding_count = int(summary.get("remoldings", 0))
        data_ready = doll_count > 0 or remolding_count > 0
        formation_count = summary.get("formation_plans", 0)

        self.cards["dolls"].value.setText(f"{doll_count:,}")
        self.cards["remoldings"].value.setText(f"{remolding_count:,}")
        self.cards["formations"].value.setText(f"{formation_count:,}")
        version = reference.program_version()
        game_version = str(version.get("game_version") or "").strip()
        data_version = str(version.get("data_version") or "").strip()
        self.cards["data_sync"].value.setText(game_version or "미설치")
        self.cards["data_sync"].value.setToolTip(
            f"게임 버전 {game_version or '미상'} · 데이터 {data_version or '미상'}"
        )

        self._refresh_data_notice(data_ready)

    def _refresh_data_notice(self, data_ready=None):
        from ...services.remote_catalog import RemoteCatalogBootstrap
        if data_ready is None:
            summary = self.repo.inventory_summary()
            data_ready = bool(summary.get('dolls') or summary.get('remoldings'))
        installed = RemoteCatalogBootstrap(self.repo.path.parent).installed_identity()
        baseline = self.repo.get_meta("dashboard_user_data_version")
        # Existing/manual data with no known import version is not called stale.
        # Establish a baseline so subsequent catalog changes can be detected.
        if data_ready and baseline is None and installed:
            self.repo.set_meta("dashboard_user_data_version", installed)
            baseline = installed
        changed = bool(data_ready and baseline and installed and installed != baseline)
        settings, key = self._notice_settings()
        try:
            snoozed = datetime.fromisoformat(str(settings.value(key, ""))) > datetime.now(timezone.utc)
        except (ValueError, TypeError):
            snoozed = False
        self.hero_title.setText("사용자 데이터 업데이트 필요" if changed else "보유 데이터 삽입")
        self.hero_action.setText("데이터 동기화")
        self.hero.setVisible((not data_ready or changed) and not snoozed)
