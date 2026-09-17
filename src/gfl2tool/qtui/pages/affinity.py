from __future__ import annotations

from PySide6.QtCore import QCoreApplication, Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QGridLayout,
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
)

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
from ..data import OwnedDollCatalog
from ..dialogs.doll_picker import DollPickerDialog
from ..images import PortraitLoader
from ..widgets import MetricCard, PortraitLabel, page_layout, section_panel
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
        self.portraits = portraits or PortraitLoader(self)
        self.items = list(affinity_items())
        self.quantity_boxes: list[QSpinBox] = []
        self._effective_values: list[int] = [0] * len(self.items)
        self._selected_doll_name = ""
        self._selected_portrait_path = ""
        self._doll_entries: list[dict] = []
        self._doll_entry_by_key: dict[str, dict] = {}

        self.inventory_store = AffinityInventoryStore(self.repo.path.parent)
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
            "현재 결합도에서 목표 레벨까지 필요한 결합도와 RAM·선물 필요 수량을 계산합니다.",
        )
        root.addWidget(self._build_target_panel())
        root.addWidget(self._build_preference_panel())
        root.addWidget(self._build_summary_panel())
        root.addWidget(self._build_need_panel())
        root.addWidget(self._build_item_panel(), 1)

        self._load_dolls()
        self.current_level.valueChanged.connect(self._level_changed)
        self.target_level.valueChanged.connect(self._recalculate)
        self.current_progress.valueChanged.connect(self._recalculate)
        self.doll_pick.clicked.connect(self._pick_doll)
        self.reset_quantities.clicked.connect(self._reset_quantities)
        self.item_search.textChanged.connect(self._apply_item_filter)
        self.item_category.currentIndexChanged.connect(self._apply_item_filter)
        self.owned_only.toggled.connect(self._apply_item_filter)
        self.portraits.imageReady.connect(self._selected_image_ready)

        self._level_changed()
        self._doll_changed()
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
            "RAM에는 선호 배율이 적용되지 않습니다.",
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
        self.selected_card = MetricCard("보유 결합도", "0")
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

        hint = QLabel("보유분을 반영해 필요한 수량이 적은 선물부터 표시합니다.")
        hint.setObjectName("Muted")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.need_summary = QLabel("")
        self.need_summary.setObjectName("SectionTitle")
        self.need_summary.setWordWrap(True)
        layout.addWidget(self.need_summary)

        self.need_detail = QLabel("")
        self.need_detail.setObjectName("Muted")
        self.need_detail.setWordWrap(True)
        layout.addWidget(self.need_detail)

        self.best_gift_table = QTableWidget(0, 5)
        self.best_gift_table.setHorizontalHeaderLabels(
            ["선물", "종류", "1개 결합도", "필요 개수", "예상 초과"]
        )
        self.best_gift_table.verticalHeader().setVisible(False)
        self.best_gift_table.setAlternatingRowColors(True)
        self.best_gift_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.best_gift_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.best_gift_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.best_gift_table.setMaximumHeight(205)
        header = self.best_gift_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column in range(1, 5):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.best_gift_table)
        return panel

    def _build_item_panel(self):
        panel, layout = section_panel(
            "RAM · 선물",
            "보유 수량은 자동 저장됩니다.",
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

        self.reset_quantities = QPushButton("보유 수량 전체 초기화")
        controls.addWidget(self.reset_quantities)
        layout.addLayout(controls)

        self.table = QTableWidget(len(self.items), 9)
        self.table.setHorizontalHeaderLabels(
            [
                "구분",
                "아이템",
                "기본 결합도",
                "선호 배율",
                "1개 결합도",
                "보유 수량",
                "보유 결합도",
                "전체 필요",
                "추가 필요",
            ]
        )
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(34)
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setMinimumHeight(560)

        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for column in range(2, 9):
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

            self.table.setItem(row, 6, self._cell("0"))
            self.table.setItem(row, 7, self._cell("0"))
            self.table.setItem(row, 8, self._cell("0"))

        layout.addWidget(self.table)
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

    def refresh(self) -> None:
        self._load_dolls()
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
        self._selected_doll_name = str(name or "").strip()
        self.doll_name.setText(self._selected_doll_name or "인형 선택")
        self._render_selected_portrait()
        if recalculate:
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

    def _quantity_changed(self, *_args) -> None:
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
        except OSError as exc:
            self.refreshFailed.emit(f"결합도 아이템 보유 수량을 저장하지 못했습니다: {exc}")

    def _recalculate(self, *_args) -> None:
        if not hasattr(self, "table"):
            return

        doll_name = self._selected_doll_name
        required = self._required_points()
        inventory_total = 0
        profile, _known = preference_profile(doll_name)

        for row, (item, quantity) in enumerate(zip(self.items, self.quantity_boxes)):
            multiplier = 1.0 if item.category is None else float(profile[item.category - 1])
            effective = effective_item_points(item, doll_name)
            self._effective_values[row] = effective
            row_total = effective * int(quantity.value())
            inventory_total += row_total

            self.table.item(row, 3).setText(f"×{multiplier:.2f}")
            self.table.item(row, 4).setText(f"{effective:,}")
            self.table.item(row, 6).setText(f"{row_total:,}")

        remaining = max(0, required - inventory_total)
        excess = max(0, inventory_total - required)

        for row, effective in enumerate(self._effective_values):
            total_needed = minimum_item_count(required, effective)
            additional_after_inventory = minimum_item_count(remaining, effective)
            self.table.item(row, 7).setText(f"{total_needed:,}개")
            self.table.item(row, 8).setText(f"{additional_after_inventory:,}개")

        self.required_card.value.setText(f"{required:,}")
        self.selected_card.value.setText(f"{inventory_total:,}")
        self.remaining_card.value.setText(f"{remaining:,}")
        self.excess_card.value.setText(f"{excess:,}")
        self._refresh_need_summary(remaining)

        if needs_pact(self.current_level.value(), self.target_level.value()):
            self.pact_notice.setText("Lv.5 → Lv.6 구간을 진행하려면 먼저 결약이 필요합니다.")
            self.pact_notice.show()
        else:
            self.pact_notice.clear()
            self.pact_notice.hide()


    def _refresh_need_summary(self, remaining: int) -> None:
        remaining = max(0, int(remaining))
        self.best_gift_table.setRowCount(0)
        if remaining <= 0:
            self.need_summary.setText("추가 선물 0개")
            self.need_detail.setText("현재 입력한 보유 아이템만으로 목표 결합도를 달성할 수 있습니다.")
            return

        candidates: list[tuple[int, int, int, str, str, int]] = []
        for item, effective in zip(self.items, self._effective_values):
            if item.kind != "선물" or effective <= 0:
                continue
            count = minimum_item_count(remaining, effective)
            excess = max(0, count * effective - remaining)
            candidates.append(
                (count, excess, -effective, item.name, item.category_label, effective)
            )
        candidates.sort()
        if not candidates:
            self.need_summary.setText("계산 가능한 선물이 없습니다.")
            self.need_detail.setText(f"현재 부족 결합도: {remaining:,}")
            return

        best_count, best_excess, _neg, best_name, best_category, best_effective = candidates[0]
        self.need_summary.setText(f"{best_name} · {best_count:,}개")
        self.need_detail.setText(
            f"부족 결합도 {remaining:,} · {best_category} · 1개 {best_effective:,} · "
            f"예상 초과 {best_excess:,}"
        )

        top = candidates[:5]
        self.best_gift_table.setRowCount(len(top))
        for row, (count, excess, _negative, name, category, effective) in enumerate(top):
            self.best_gift_table.setItem(row, 0, self._cell(name, align_left=True))
            self.best_gift_table.setItem(row, 1, self._cell(category, align_left=True))
            self.best_gift_table.setItem(row, 2, self._cell(f"{effective:,}"))
            self.best_gift_table.setItem(row, 3, self._cell(f"{count:,}개"))
            self.best_gift_table.setItem(row, 4, self._cell(f"{excess:,}"))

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
        self.item_filter_status.setText(f"{visible}/{len(self.items)}개 표시")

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
        self._save_inventory()
        self._recalculate()
        self._apply_item_filter()
