from __future__ import annotations

from PySide6.QtCore import QCoreApplication, Qt, QTimer, QSize
from PySide6.QtGui import QIcon
from ...services.remote_assets import entity_icon_path
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QGridLayout,
    QInputDialog,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QScrollArea, QFrame, QWidget,
)

from ..app_settings import AppSettings

from ...affinity import (
    affinity_items,
    effective_item_points,
    minimum_item_count,
    needs_pact,
    normalize_doll_name,
    preference_names,
    preference_profile,
    required_affinity,
    stage_capacity,
)
from ...services.affinity_inventory import AffinityInventoryStore, MAX_AFFINITY_ITEM_QUANTITY
from ...services.affinity_item_links import (
    AffinityItemLinkStore, CONFIRMED_RAM_IDS, unambiguous_zero_gift_quantities,
)
from ...services.affinity_plan import optimal_affinity_plan, planned_affinity_rows
from ...services.account_v35 import read_saved_v35
from ...services.calculator_account_state import affinity_state, observed_item_rows
from ...services.account_captures import current_capture
from ..data import OwnedDollCatalog
from ..dialogs.doll_picker import DollPickerDialog
from ..images import PortraitLoader, shared_portrait_loader
from ..asset_icons import AssetLabel
from ..widgets import MetricCard, PortraitLabel, configure_table_view, page_layout, section_panel
from .base import DeferredRefreshPage


class AffinityPage(DeferredRefreshPage):
    """Doll affinity calculator using the in-game level and gift tables."""

    def __init__(
        self,
        repo,
        catalog: OwnedDollCatalog | None = None,
        portraits: PortraitLoader | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.repo = repo
        self.catalog = catalog or OwnedDollCatalog(repo)
        self.portraits = portraits or shared_portrait_loader(self)
        self.items = list(affinity_items())
        self.quantity_boxes: list[QSpinBox] = []
        self.plan_boxes: list[QSpinBox] = []
        self._effective_values: list[int] = [0] * len(self.items)
        self._selected_doll_name = ""
        self._selected_portrait_path = ""
        self._doll_entries: list[dict] = []
        self._doll_entry_by_key: dict[str, dict] = {}
        self._account_session = None
        self._account_sync_token = None
        self._account_invalidated = False
        self._account_oath = None

        self.inventory_store = AffinityInventoryStore(self.repo.path.parent)
        self.item_link_store = AffinityItemLinkStore(self.repo.path.parent)
        self._saved_quantities = self.inventory_store.load()
        self._save_timer = QTimer(self)
        self._save_timer.setSingleShot(True)
        self._save_timer.setInterval(250)
        self._save_timer.timeout.connect(self._save_inventory)
        app = QCoreApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self._save_inventory)

        root = page_layout(
            self,
            "인형 결합도 계산기",
            "",
        )
        root.addWidget(self._build_target_panel())
        root.addWidget(self._build_preference_panel())
        root.addWidget(self._build_summary_panel())
        root.addWidget(self._build_need_panel())
        root.addWidget(self._build_item_panel(), 1)

        # Catalog/portrait loading waits for the first page activation.
        self.current_level.valueChanged.connect(self._level_changed)
        self.target_level.valueChanged.connect(self._recalculate)
        self.current_progress.valueChanged.connect(self._recalculate)
        self.doll_pick.clicked.connect(self._pick_doll)
        self.reset_quantities.clicked.connect(self._reset_quantities)
        self.auto_plan.clicked.connect(self._auto_plan)
        self.clear_plan.clicked.connect(self._clear_plan)
        self.link_item_id.clicked.connect(self._link_selected_item_id)
        self.link_screenshot_candidates.clicked.connect(self._confirm_screenshot_links)
        self.unlink_item_id.clicked.connect(self._unlink_selected_item_id)
        self.item_search.textChanged.connect(self._apply_item_filter)
        self.item_category.currentIndexChanged.connect(self._apply_item_filter)
        self.owned_only.toggled.connect(self._apply_item_filter)
        self.portraits.imageReady.connect(self._selected_image_ready)
        self.portraits.imageReady.connect(self._gift_image_ready)

        self._level_changed()
        self._apply_item_filter()

    def _build_target_panel(self):
        panel, layout = section_panel("계산 조건")
        row = QHBoxLayout()

        self.doll_portrait = PortraitLabel()
        self.doll_portrait.setFixedSize(72, 72)
        self.doll_portrait.setToolTip("현재 선택된 인형")
        row.addWidget(self.doll_portrait)

        doll_text = QVBoxLayout()
        self.doll_name = QLabel("인형 선택")
        self.doll_name.setObjectName("SectionTitle")
        self.doll_pick = QPushButton("인형 선택")
        self.doll_pick.setObjectName("AccentButton")
        self.doll_pick.setMinimumWidth(160)
        self.doll_pick.setToolTip("제대 편성과 같은 속성별 인형 선택 화면을 엽니다.")
        doll_text.addWidget(self.doll_name)
        doll_text.addWidget(self.doll_pick)
        row.addLayout(doll_text)

        row.addSpacing(14)
        self.current_level = QSpinBox()
        self.current_level.setRange(1, 9)
        self.current_level.setValue(1)
        self.current_level.setPrefix("Lv.")

        self.current_progress = QSpinBox()
        self.current_progress.setRange(0, stage_capacity(1))
        self.current_progress.setValue(0)
        self.current_progress.setSuffix(f" / {stage_capacity(1):,}")

        self.target_level = QSpinBox()
        self.target_level.setRange(1, 9)
        self.target_level.setValue(9)
        self.target_level.setPrefix("Lv.")

        row.addWidget(QLabel("현재 레벨"))
        row.addWidget(self.current_level)
        row.addSpacing(8)
        row.addWidget(QLabel("현재 단계 결합도"))
        row.addWidget(self.current_progress)
        row.addSpacing(12)
        row.addWidget(QLabel("목표 레벨"))
        row.addWidget(self.target_level)
        row.addStretch(1)
        layout.addLayout(row)

        self.pact_notice = QLabel("")
        self.pact_notice.setObjectName("WarningText")
        self.pact_notice.setWordWrap(True)
        layout.addWidget(self.pact_notice)
        return panel

    def _build_preference_panel(self):
        panel, layout = section_panel(
            "선물 선호 배율",
            "",
        )
        grid = QGridLayout()
        self.preference_cards: list[MetricCard] = []
        for category in range(1, 6):
            card = MetricCard(f"선물 종류 {category}", "×1.00")
            self.preference_cards.append(card)
            grid.addWidget(card, 0, category - 1)
        layout.addLayout(grid)

        self.preference_note = QLabel("")
        self.preference_note.setObjectName("Muted")
        self.preference_note.setWordWrap(True)
        layout.addWidget(self.preference_note)
        return panel

    def _build_summary_panel(self):
        panel, layout = section_panel("계산 결과")
        grid = QGridLayout()
        self.required_card = MetricCard("필요 결합도", "0")
        self.selected_card = MetricCard("사용 계획 결합도", "0")
        self.remaining_card = MetricCard("부족 결합도", "0")
        self.excess_card = MetricCard("초과 결합도", "0")
        for index, card in enumerate(
            (self.required_card, self.selected_card, self.remaining_card, self.excess_card)
        ):
            grid.addWidget(card, 0, index)
        layout.addLayout(grid)
        return panel


    def _build_need_panel(self):
        panel, layout = section_panel("최적의 선물 개수")

        self.need_summary = QLabel("")
        self.need_summary.setObjectName("SectionTitle")
        self.need_summary.setWordWrap(True)
        layout.addWidget(self.need_summary)

        self.need_detail = QLabel("")
        self.need_detail.setObjectName("Muted")
        self.need_detail.setWordWrap(True)
        self.need_detail.setToolTip("아래 목록은 단일 선물 기준 · 자동 조합은 RAM과 선물을 함께 계산")
        layout.addWidget(self.need_detail)

        actions = QHBoxLayout()
        self.auto_plan = QPushButton("보유 재고로 최적 조합 만들기")
        self.auto_plan.setToolTip("재고 내 목표 초과 결합도를 먼저 최소화하고 동률이면 사용 개수를 최소화합니다. 효율이 낮은 선물과 RAM도 사용할 수 있으며 실제 아이템은 소비하지 않습니다.")
        self.clear_plan = QPushButton("사용 계획 비우기")
        actions.addWidget(self.auto_plan)
        actions.addWidget(self.clear_plan)
        actions.addStretch(1)
        layout.addLayout(actions)

        self.best_gift_scroll = QScrollArea()
        self.best_gift_scroll.setWidgetResizable(True)
        self.best_gift_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.best_gift_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.best_gift_scroll.setFixedHeight(190)
        host = QWidget()
        self.best_gift_cards = QHBoxLayout(host)
        self.best_gift_cards.setContentsMargins(0, 0, 0, 0)
        self.best_gift_cards.setSpacing(8)
        self.best_gift_cards.addStretch(1)
        self.best_gift_scroll.setWidget(host)
        self._gift_card_signature = None
        layout.addWidget(self.best_gift_scroll)
        return panel

    def _build_item_panel(self):
        panel, layout = section_panel(
            "RAM · 선물",
            "",
        )

        controls = QHBoxLayout()
        self.item_search = QLineEdit()
        self.item_search.setPlaceholderText("RAM 또는 선물 이름 검색")
        self.item_search.setClearButtonEnabled(True)
        controls.addWidget(self.item_search, 1)

        self.item_category = QComboBox()
        self.item_category.addItem("전체 종류", "all")
        self.item_category.addItem("공용 RAM", "ram")
        for category in range(1, 6):
            self.item_category.addItem(f"선물 종류 {category}", str(category))
        controls.addWidget(self.item_category)

        self.owned_only = QCheckBox("보유 중만")
        controls.addWidget(self.owned_only)

        self.item_filter_status = QLabel("")
        self.item_filter_status.setObjectName("Muted")
        controls.addWidget(self.item_filter_status)

        link_controls = QHBoxLayout()
        self.link_item_id = QPushButton("ID 직접 연결")
        self.link_item_id.setToolTip("선택한 선물의 아이템 ID를 지정합니다.")
        link_controls.addWidget(self.link_item_id)
        self.link_screenshot_candidates = QPushButton("ID 일괄 연결")
        self.link_screenshot_candidates.setToolTip("확인되지 않은 선물 ID는 연결 전 검토합니다.")
        link_controls.addWidget(self.link_screenshot_candidates)
        self.unlink_item_id = QPushButton("연결 해제")
        link_controls.addWidget(self.unlink_item_id)
        self.account_note = QLabel("CSV 보유 수량 자동 반영 · 확인된 ID만")
        self.account_note.setWordWrap(True)
        link_controls.addWidget(self.account_note)
        self.reset_quantities = QPushButton("수량 초기화")
        controls.addWidget(self.reset_quantities)
        layout.addLayout(controls)
        link_controls.addStretch(1)
        layout.addLayout(link_controls)
        self._apply_developer_controls()

        self.table = QTableWidget(len(self.items), 10)
        self.table.setHorizontalHeaderLabels(
            [
                "구분",
                "아이템",
                "기본 결합도",
                "선호 배율",
                "1개 결합도",
                "보유 수량",
                "사용 계획",
                "계획 결합도",
                "전체 필요",
                "추가 필요",
            ]
        )
        configure_table_view(self.table, sorting=False, stretch_column=1, select_rows=True)
        self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.setIconSize(QSize(32, 32))
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setMinimumHeight(560)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        for column in range(2, 10):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)

        for row, item in enumerate(self.items):
            self.table.setItem(row, 0, self._cell(item.category_label))
            self.table.setItem(row, 1, self._cell(item.name, align_left=True))
            self.table.setItem(row, 2, self._cell(f"{item.base:,}"))
            self.table.setItem(row, 3, self._cell("×1.00"))
            self.table.setItem(row, 4, self._cell(f"{item.base:,}"))

            quantity = QSpinBox()
            quantity.setRange(0, MAX_AFFINITY_ITEM_QUANTITY)
            quantity.setValue(int(self._saved_quantities.get(item.name, 0)))
            quantity.setAlignment(Qt.AlignmentFlag.AlignRight)
            quantity.setToolTip("현재 보유하고 있는 수량")
            quantity.valueChanged.connect(self._quantity_changed)
            quantity.editingFinished.connect(self._save_inventory)
            self.quantity_boxes.append(quantity)
            self.table.setCellWidget(row, 5, quantity)

            planned = QSpinBox()
            planned.setRange(0, quantity.value())
            planned.setAlignment(Qt.AlignmentFlag.AlignRight)
            planned.setToolTip("이 인형에 사용할 예정 수량입니다. 보유 수량을 넘지 못하며 다른 인형에게는 자동으로 차감되지 않습니다.")
            planned.valueChanged.connect(self._recalculate)
            self.plan_boxes.append(planned)
            self.table.setCellWidget(row, 6, planned)

            self.table.setItem(row, 7, self._cell("0"))
            self.table.setItem(row, 8, self._cell("0"))
            self.table.setItem(row, 9, self._cell("0"))

        layout.addWidget(self.table)
        self._refresh_item_link_status()
        return panel

    @staticmethod
    def _cell(text: str, *, align_left: bool = False) -> QTableWidgetItem:
        cell = QTableWidgetItem(str(text))
        alignment = (
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter
            if align_left
            else Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter
        )
        cell.setTextAlignment(alignment)
        return cell

    def _load_dolls(self) -> None:
        current_key = normalize_doll_name(self._selected_doll_name)
        catalog_by_key: dict[str, dict] = {}
        for raw in self.catalog.all_reference_entries_with_portraits():
            entry = dict(raw)
            key = normalize_doll_name(str(entry.get("name") or ""))
            if key:
                catalog_by_key.setdefault(key, entry)

        # Keep every current program-catalog Doll selectable so newly added Dolls
        # automatically appear after a data update.  Preference-only names that
        # are not yet present in the catalog remain as graceful fallback rows.
        entries: list[dict] = [dict(entry) for entry in catalog_by_key.values()]
        known_keys = {normalize_doll_name(str(entry.get("name") or "")) for entry in entries}
        for preference_name in preference_names():
            key = normalize_doll_name(preference_name)
            if key in known_keys:
                continue
            source = {
                "doll_id": 0,
                "name": preference_name,
                "factor_label": "분류 미확인",
                "element_label": "속성 미확인",
                "favorite": False,
                "portrait_path": "",
                "search_text": preference_name.casefold(),
                "sort_key": (1, key, 0),
            }
            entries.append(source)

        entries.sort(key=lambda entry: normalize_doll_name(str(entry.get("name") or "")))
        self._doll_entries = entries
        self._doll_entry_by_key = {
            normalize_doll_name(str(entry.get("name") or "")): entry for entry in entries
        }
        if current_key and current_key in self._doll_entry_by_key:
            selected = str(self._doll_entry_by_key[current_key].get("name") or "")
        elif entries:
            selected = str(entries[0].get("name") or "")
        else:
            selected = ""
        self._set_selected_doll(selected, recalculate=False)

    def _apply_developer_controls(self) -> None:
        enabled = AppSettings().developer_mode()
        for button in (self.link_item_id, self.link_screenshot_candidates, self.unlink_item_id):
            button.setVisible(enabled)

    def apply_runtime_settings(self) -> None:
        self._apply_developer_controls()
        self._refresh_item_link_status()

    def invalidate_cache(self) -> None:
        self._account_invalidated = True
        self._gift_card_signature = None
        super().invalidate_cache()

    def refresh(self) -> None:
        self._apply_developer_controls()
        self._refresh_item_link_status()
        previous_doll = self._selected_doll_name
        self._load_dolls()
        self._refresh_account()
        if previous_doll != self._selected_doll_name:
            self._load_selected_account_state()
        self._doll_changed()
        self._apply_item_filter()

    def _pick_doll(self) -> None:
        current_entry = self._doll_entry_by_key.get(normalize_doll_name(self._selected_doll_name), {})
        selected_id = int(current_entry.get("doll_id") or 0) or None
        dialog = DollPickerDialog(
            self.repo,
            self.catalog,
            self.portraits,
            selected_id=selected_id,
            parent=self,
            include_unowned=True,
        )
        if dialog.exec() != dialog.DialogCode.Accepted or not dialog.result_entries:
            return
        selected = dict(dialog.result_entries[0])
        name = str(selected.get("name") or "").strip()
        if not name:
            return
        # Keep the local entry cache in sync even when a newly downloaded Doll
        # did not exist when this page was first constructed.
        self._doll_entry_by_key[normalize_doll_name(name)] = selected
        self._set_selected_doll(name)

    def _set_selected_doll(self, name: str, *, recalculate: bool = True) -> None:
        selected = str(name or "").strip()
        if selected != self._selected_doll_name and hasattr(self, "plan_boxes"):
            # A temporary plan for Doll A must never be shown as Doll B's usage.
            self._clear_plan(recalculate=False)
        self._selected_doll_name = selected
        self.doll_name.setText(self._selected_doll_name or "인형 선택")
        self._render_selected_portrait()
        if recalculate:
            self._load_selected_account_state()
            self._doll_changed()

    def _render_selected_portrait(self) -> None:
        entry = self._doll_entry_by_key.get(normalize_doll_name(self._selected_doll_name), {})
        path = str(entry.get("portrait_path") or "")
        self._selected_portrait_path = path
        image = self.portraits.get(path) if path else None
        self.doll_portrait.set_image(image, 68, 68)
        if path and image is None:
            self.portraits.request(path)

    def _selected_image_ready(self, path: str, image) -> None:
        if str(path) == self._selected_portrait_path:
            self.doll_portrait.set_image(image, 68, 68)

    def _level_changed(self) -> None:
        current_level = int(self.current_level.value())
        capacity = stage_capacity(current_level)

        previous = int(self.current_progress.value())
        self.current_progress.blockSignals(True)
        self.current_progress.setRange(0, capacity)
        self.current_progress.setValue(min(previous, capacity))
        self.current_progress.setSuffix(f" / {capacity:,}" if capacity else "")
        self.current_progress.setEnabled(capacity > 0)
        self.current_progress.blockSignals(False)

        self.target_level.blockSignals(True)
        target = max(current_level, int(self.target_level.value()))
        self.target_level.setRange(current_level, 9)
        self.target_level.setValue(target)
        self.target_level.blockSignals(False)
        self._recalculate()

    def _doll_changed(self) -> None:
        self._refresh_preference_cards()
        self._recalculate()

    def _refresh_preference_cards(self) -> None:
        profile, known = preference_profile(self._selected_doll_name)
        for card, multiplier in zip(self.preference_cards, profile):
            card.value.setText(f"×{multiplier:.2f}")
        if known:
            self.preference_note.clear()
            self.preference_note.hide()
        else:
            self.preference_note.setText("선호 배율 데이터가 없어 모든 선물을 ×1.00으로 계산합니다.")
            self.preference_note.show()

    def _required_points(self) -> int:
        return required_affinity(
            self.current_level.value(),
            self.target_level.value(),
            self.current_progress.value(),
        )

    def _selected_affinity_item_name(self) -> str:
        row = int(self.table.currentRow())
        return self.items[row].name if 0 <= row < len(self.items) else ""

    def _set_gift_icon(self, cell, item_id):
        path = entity_icon_path(self.repo.path.parent, 'item', item_id)
        cell.setData(Qt.ItemDataRole.UserRole + 1, str(path) if path else '')
        pix = self.portraits.pixmap(path, QSize(32, 32)) if path else None
        cell.setIcon(QIcon(pix) if pix is not None else QIcon())

    def _gift_image_ready(self, path, _image):
        matching = [cell for row in range(self.table.rowCount())
                    if (cell := self.table.item(row, 1)) is not None
                    and cell.data(Qt.ItemDataRole.UserRole + 1) == path]
        if not matching:
            return
        pix = self.portraits.pixmap(path, QSize(32, 32))
        if pix is not None:
            icon = QIcon(pix)
            for cell in matching:
                cell.setIcon(icon)

    def _render_gift_cards(self, rows):
        signature = tuple(rows)
        if self._gift_card_signature == signature:
            return
        self._gift_card_signature = signature
        while self.best_gift_cards.count():
            item = self.best_gift_cards.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        for name, item_id, quantity, detail in rows:
            card = QFrame()
            card.setObjectName("PanelAlt")
            card.setFixedWidth(146)
            box = QVBoxLayout(card)
            box.setContentsMargins(5, 4, 5, 4)
            box.setSpacing(2)
            path = entity_icon_path(self.repo.path.parent, 'item', item_id)
            icon = AssetLabel(self.portraits, path, edge=64)
            icon.setToolTip(name)
            box.addWidget(icon, alignment=Qt.AlignmentFlag.AlignHCenter)
            count = QLabel(f"× {quantity:,}")
            count.setObjectName("SectionTitle")
            count.setAlignment(Qt.AlignmentFlag.AlignCenter)
            box.addWidget(count)
            title = QLabel(name)
            title.setAlignment(Qt.AlignmentFlag.AlignCenter)
            title.setWordWrap(True)
            title.setToolTip(name)
            box.addWidget(title)
            note = QLabel(detail)
            note.setObjectName("Muted")
            note.setAlignment(Qt.AlignmentFlag.AlignCenter)
            note.setToolTip(detail)
            box.addWidget(note)
            self.best_gift_cards.addWidget(card)
        self.best_gift_cards.addStretch(1)

    def _refresh_item_link_status(self) -> None:
        links = self.item_link_store.resolved_links()
        if hasattr(self, "table"):
            for row, item in enumerate(self.items):
                cell = self.table.item(row, 1)
                if cell is not None:
                    item_id = links.get(item.name)
                    self._set_gift_icon(cell, item_id)
                    label = "RAM" if item.name in CONFIRMED_RAM_IDS else "연결"
                    cell.setToolTip((f"{label} ID: {item_id}" if item_id else "아이템 ID 미연결")
                                    if AppSettings().developer_mode() else ("수량 연동 지원" if item_id else "수량 직접 입력"))

    def _confirm_screenshot_links(self) -> None:
        """Opt-in gift ID links based on visually inferred screenshot matches.

        The original Table does not ship a complete ID->name dictionary.  Do
        not silently turn positional inference into verified data; user must
        accept before source quantities can be used in affinity calculations.
        """
        records = observed_item_rows(self._account_session)
        if not records:
            QMessageBox.information(self, "선물 ID 연결", "사용자 CSV를 먼저 가져오세요.")
            return
        existing = self.item_link_store.load()
        pending = AffinityItemLinkStore.screenshot_link_candidates(existing, records)
        if not pending:
            QMessageBox.information(self, "선물 ID 연결", "새로 연결할 선물 후보가 없습니다.")
            return
        preview = "\n".join(f"{name} · {item_id}" for name, item_id in list(sorted(pending.items()))[:10])
        answer = QMessageBox.question(
            self, "선물 ID 연결",
            f"선물 ID {len(pending)}종을 연결할까요?\n"
            "미확인 매칭은 나중에 변경할 수 있습니다.\n\n"
            f"{preview}" + ("\n…" if len(pending) > 10 else ""),
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self.item_link_store.save({**existing, **pending})
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "선물 ID 연결 실패", str(exc))
            return
        self._refresh_item_link_status()
        self._refresh_account()

    def _link_selected_item_id(self) -> None:
        name = self._selected_affinity_item_name()
        if not name:
            QMessageBox.information(self, "아이템 ID 연결", "먼저 연결할 아이템 행을 선택하세요.")
            return
        if name in CONFIRMED_RAM_IDS:
            QMessageBox.information(self, "아이템 ID 연결", "RAM은 이미 확인된 ID로 자동 연결되어 있습니다.")
            return
        items = observed_item_rows(self._account_session)
        if not items:
            QMessageBox.information(self, "아이템 ID 연결", "먼저 데이터 동기화에서 items.csv가 포함된 사용자 ZIP을 가져오세요.")
            return
        previous = self.item_link_store.load()
        text, ok = QInputDialog.getText(
            self, "아이템 ID 연결", f"{name}의 아이템 ID",
            text=str(previous.get(name) or ""),
        )
        if not ok:
            return
        try:
            item_id = int(text.strip())
        except ValueError:
            QMessageBox.warning(self, "연결 실패", "아이템 ID는 양의 정수여야 합니다.")
            return
        if item_id <= 0 or str(item_id) not in items:
            QMessageBox.warning(self, "연결 실패", "현재 사용자 CSV에 없는 아이템 ID입니다. ID를 확인하세요.")
            return
        for other_name, other_id in previous.items():
            if other_name != name and other_id == item_id:
                QMessageBox.warning(self, "연결 실패", f"이 ID는 이미 '{other_name}'에 연결되어 있습니다.")
                return
        previous[name] = item_id
        try:
            self.item_link_store.save(previous)
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, "연결 실패", str(exc))
            return
        self._refresh_item_link_status()
        self._refresh_account()

    def _unlink_selected_item_id(self) -> None:
        name = self._selected_affinity_item_name()
        links = self.item_link_store.load()
        if not name or name in CONFIRMED_RAM_IDS or name not in links:
            return
        links.pop(name)
        try:
            self.item_link_store.save(links)
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, "연결 해제 실패", str(exc))
            return
        self._refresh_item_link_status()
        self._refresh_account()

    def _refresh_account(self, *, force=False) -> None:
        capture = current_capture(self.repo)
        identity = (capture.get('id'), capture.get('source_sha256')) if capture and not capture.get('stale') else None
        token = (identity, tuple(sorted(self.item_link_store.resolved_links().items())))
        previous = self._account_sync_token
        if not force and not self._account_invalidated and token == previous:
            return
        entry = self._doll_entry_by_key.get(normalize_doll_name(self._selected_doll_name), {})
        old_session_available = self._account_session is not None
        old_state = affinity_state(self._account_session, entry.get('doll_id'))
        try:
            self._account_session = read_saved_v35(self.repo)
        except (ValueError, OSError, KeyError, TypeError):
            self._account_session = None
        self._account_sync_token = token
        self._account_invalidated = False
        new_state = affinity_state(self._account_session, entry.get('doll_id'))
        changed_capture = previous is None or identity != previous[0]
        if force or changed_capture or old_state != new_state or old_session_available != (self._account_session is not None):
            self._clear_plan(recalculate=False)
            self._load_selected_account_state()
        if self._account_session is not None and (force or token != previous or old_state != new_state or not old_session_available):
            self._sync_linked_item_counts(ask=False, report=False)
        if self._account_session is None:
            self.account_note.setText('현재 CSV 관측 없음 · 저장된 수량은 직접 입력값으로 유지됩니다.')
        self._recalculate()

    def _load_selected_account_state(self) -> None:
        entry = self._doll_entry_by_key.get(normalize_doll_name(self._selected_doll_name), {})
        state = affinity_state(self._account_session, entry.get('doll_id'))
        self._account_oath = state['oath'] if state else None
        if state is None:
            self.current_level.setValue(1)
            self.current_progress.setValue(0)
            self.account_note.setText('현재 결합도 관측 없음 · 직접 입력 / CSV에서 확인된 수량만 자동 반영')
        else:
            self.current_level.setValue(state['level'])
            self.current_progress.setValue(state['progress'])
            oath = {True:'결약 완료', False:'결약 전', None:'결약 확인 필요'}[state['oath']]
            self.account_note.setText(f"CSV 결합도 Lv.{state['level']} · {oath} · CSV 미수집 수량은 기존 입력 유지")

    def on_user_bundle_imported(self) -> None:
        """Refresh only verified account values, even if this page was inactive."""
        self._load_dolls()
        self._refresh_account(force=True)

    def _sync_linked_item_counts(self, *, ask: bool = True, report: bool = False) -> None:
        items = observed_item_rows(self._account_session)
        if not items:
            if report:
                QMessageBox.information(self, "보유 수량 반영", "먼저 사용자 CSV를 가져오세요.")
            return
        links = self.item_link_store.resolved_links()
        values, missing = self.item_link_store.quantities_for_links(links, items)
        # For ambiguous IDs with *all* observed quantities zero, each possible
        # gift name is necessarily out of stock. No guessed ID link is saved.
        unlinked_zeros = unambiguous_zero_gift_quantities(items, links)
        values.update(unlinked_zeros)
        if not values:
            if report:
                QMessageBox.information(self, "보유 수량 반영", "연결된 아이템이 없거나 CSV에서 확인할 수 없습니다.")
            return
        if ask:
            answer = QMessageBox.question(
                self, "보유 수량 반영",
                f"아이템 {len(values)}종의 보유 수량을 반영할까요?",
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        changed = 0
        self._save_timer.stop()
        for row, item in enumerate(self.items):
            if item.name in values:
                box = self.quantity_boxes[row]
                if box.value() != values[item.name]:
                    changed += 1
                box.blockSignals(True)
                box.setValue(values[item.name])
                box.blockSignals(False)
        self._quantity_changed()
        self._save_timer.stop()
        self._save_inventory()
        self._refresh_item_link_status()
        if report:
            QMessageBox.information(
                self, "CSV 수량 반영 완료",
                f"반영 {len(values)}종 · 변경 {changed}종"
                + (f" · CSV에 없는 {len(missing)}종은 기존 수량 유지" if missing else ""),
            )

    def _quantity_changed(self, *_args) -> None:
        for owned, planned in zip(self.quantity_boxes, self.plan_boxes):
            previous = planned.blockSignals(True)
            try:
                planned.setMaximum(owned.value())
            finally:
                planned.blockSignals(previous)
        self._recalculate()
        if self.owned_only.isChecked():
            self._apply_item_filter()
        self._save_timer.start()

    def _inventory_counts(self) -> dict[str, int]:
        return {
            item.name: int(quantity.value())
            for item, quantity in zip(self.items, self.quantity_boxes)
            if int(quantity.value()) > 0
        }

    def _save_inventory(self) -> None:
        try:
            self.inventory_store.save(self._inventory_counts())
        except (OSError, ValueError) as exc:
            self.refreshFailed.emit(f"결합도 아이템 보유 수량을 저장하지 못했습니다: {exc}")

    def _clear_plan(self, *_args, recalculate: bool = True) -> None:
        for planned in self.plan_boxes:
            planned.blockSignals(True)
            planned.setValue(0)
            planned.blockSignals(False)
        if recalculate:
            self._recalculate()

    def _auto_plan(self) -> None:
        required = self._required_points()
        values = [effective_item_points(item, self._selected_doll_name) for item in self.items]
        stock = [quantity.value() for quantity in self.quantity_boxes]
        try:
            result = optimal_affinity_plan(required, values, stock)
        except (ValueError, RuntimeError) as exc:
            QMessageBox.warning(self, "조합 계산 실패", str(exc))
            return
        for planned, count in zip(self.plan_boxes, result.quantities):
            planned.blockSignals(True)
            planned.setValue(count)
            planned.blockSignals(False)
        self._recalculate()
        if not result.complete:
            QMessageBox.information(
                self, "재료 부족",
                f"현재 보유 재고로는 결합도가 {result.remaining:,} 부족합니다. "
                "사용할 수 있는 항목만 사용 계획에 넣었습니다.",
            )

    def _recalculate(self, *_args) -> None:
        if not hasattr(self, "table"):
            return

        doll_name = self._selected_doll_name
        required = self._required_points()
        planned_total = 0
        profile, _known = preference_profile(doll_name)

        for row, (item, quantity, planned) in enumerate(
            zip(self.items, self.quantity_boxes, self.plan_boxes)
        ):
            multiplier = 1.0 if item.category is None else float(profile[item.category - 1])
            effective = effective_item_points(item, doll_name)
            self._effective_values[row] = effective
            row_total = effective * planned.value()
            planned_total += row_total

            self.table.item(row, 3).setText(f"×{multiplier:.2f}")
            self.table.item(row, 4).setText(f"{effective:,}")
            self.table.item(row, 7).setText(f"{row_total:,}")

        remaining = max(0, required - planned_total)
        excess = max(0, planned_total - required)
        for row, effective in enumerate(self._effective_values):
            total_needed = minimum_item_count(required, effective)
            single_needed = minimum_item_count(remaining, effective)
            available = self.quantity_boxes[row].value() - self.plan_boxes[row].value()
            self.table.item(row, 8).setText(f"{total_needed:,}개")
            self.table.item(row, 9).setText(
                f"{single_needed:,}개" if single_needed <= available else f"{single_needed:,}개 (부족)"
            )

        self.required_card.value.setText(f"{required:,}")
        self.selected_card.value.setText(f"{planned_total:,}")
        self.remaining_card.value.setText(f"{remaining:,}")
        self.excess_card.value.setText(f"{excess:,}")
        self._refresh_need_summary(remaining)

        if self._account_oath is not True and needs_pact(self.current_level.value(), self.target_level.value()):
            self.pact_notice.setText(
                "Lv.5 → Lv.6: 먼저 결약이 필요합니다." if self._account_oath is False else
                "Lv.5 → Lv.6: 결약 여부를 확인하세요 (CSV에서 확인되지 않음).")
            self.pact_notice.show()
        else:
            self.pact_notice.clear()
            self.pact_notice.hide()

    def _refresh_need_summary(self, remaining: int) -> None:
        remaining = max(0, int(remaining))
        links = self.item_link_store.resolved_links()
        planned_rows = planned_affinity_rows(
            self.items, self._effective_values, [int(box.value()) for box in self.plan_boxes]
        )
        if planned_rows:
            self._render_gift_cards([(item.name, links.get(item.name), item.quantity,
                                      f"+{item.points:,}") for item in planned_rows])
            self.need_summary.setText("계획 완료" if remaining <= 0 else f"계획 적용 · {remaining:,} 부족")
            self.need_detail.setText(
                f"{sum(row.quantity for row in planned_rows):,}개 사용 · "
                f"{sum(row.points for row in planned_rows):,} 결합도"
            )
            return
        if remaining <= 0:
            self._render_gift_cards([])
            self.need_summary.setText("계획 완료")
            self.need_detail.clear()
            return

        candidates: list[tuple[int, int, int, str, str, int]] = []
        for item, effective, quantity, planned in zip(
            self.items, self._effective_values, self.quantity_boxes, self.plan_boxes
        ):
            if item.kind != "선물" or effective <= 0:
                continue
            count = minimum_item_count(remaining, effective)
            if count > quantity.value() - planned.value():
                continue
            excess = max(0, count * effective - remaining)
            candidates.append((count, excess, -effective, item.name, item.category_label, effective))
        candidates.sort()
        if candidates:
            best_count, best_excess, _neg, best_name, best_category, best_effective = candidates[0]
            self.need_summary.setText(f"단일 선물 (최소 개수): {best_name} · {best_count:,}개")
            self.need_detail.setText(
                f"부족 {remaining:,} · {best_category} · 1개 {best_effective:,} · 초과 {best_excess:,}"
            )
        else:
            self.need_summary.setText("한 종류의 선물로는 부족량을 채울 수 없습니다.")
            self.need_detail.setText(
                f"부족 {remaining:,} · RAM과 선물 조합 필요"
            )
        self._render_gift_cards([(name, links.get(name), count, f"초과 {excess:,}")
                                 for count, excess, _negative, name, _category, _effective in candidates[:5]])

    def _apply_item_filter(self, *_args) -> None:
        if not hasattr(self, "table"):
            return
        query = self.item_search.text().strip().casefold()
        category = str(self.item_category.currentData() or "all")
        owned_only = self.owned_only.isChecked()
        visible = 0
        for row, (item, quantity) in enumerate(zip(self.items, self.quantity_boxes)):
            matches_query = not query or query in item.name.casefold()
            if category == "all":
                matches_category = True
            elif category == "ram":
                matches_category = item.category is None
            else:
                matches_category = item.category == int(category)
            matches_owned = not owned_only or int(quantity.value()) > 0
            show = matches_query and matches_category and matches_owned
            self.table.setRowHidden(row, not show)
            visible += int(show)
        self.item_filter_status.setText(f"{visible}/{len(self.items)}")

    def _reset_quantities(self) -> None:
        answer = QMessageBox.question(
            self,
            "보유 수량 초기화",
            "저장된 RAM·선물 보유 수량을 모두 0으로 초기화할까요?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._save_timer.stop()
        for quantity in self.quantity_boxes:
            quantity.blockSignals(True)
            quantity.setValue(0)
            quantity.blockSignals(False)
        for planned in self.plan_boxes:
            planned.blockSignals(True)
            planned.setRange(0, 0)
            planned.blockSignals(False)
        self._save_inventory()
        self._recalculate()
        self._apply_item_filter()
