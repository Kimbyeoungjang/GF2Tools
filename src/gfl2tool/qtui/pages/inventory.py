from __future__ import annotations

from collections import Counter
from types import SimpleNamespace
from typing import Any

from PySide6.QtCore import QSize, QThreadPool, QTimer, Qt
from ...services.remote_assets import site_asset_cache_path, entity_icon_path, equipment_icon_path
from ..asset_icons import TreeAssetIcons, ICON_PATH_ROLE
from PySide6.QtWidgets import (
    QComboBox,
    QTabBar,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QSplitter,
    QTextBrowser,
    QStackedWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ... import reference
from ...repository import Repository
from ...services.doll_categories import DollCategoryStore
from ...services.doll_skill_cycles import DollSkillCycleStore
from ...services.formation_preferences import FormationMemberPreferenceStore, formation_cycle_candidates
from ...services.tactic_equipment import ImportedEquipmentStore, TacticEquipmentCatalog
from ...services.equipment_diagnostics import build_equipment_diagnostics
from ...services.attachment_labels import AttachmentLabelIndex
from ...services.equipment_descriptions import readable_key_description
from ...services.item_identity import item_identity
from ...services.account_reference import equipped_key_counts, lock_label, part_options
from ...services.inventory_observations import AccountInventoryObservations, attachment_display, weapon_owner, weapon_rank, observed
from ...services.account_v35 import read_saved_v35
from ...services.account_reference_bridge import reference_for_identity
from ...services.final_panel_weapons import weapon_properties
from ...services.panel_calculation import display_number, VALIDATED_PANEL_REFERENCE
from gf2_account_import.reference_data import load_index
from ..dialogs.inventory_observation import InventoryObservationDialog
from ..app_settings import AppSettings
from ...services.inventory_presentation import (TECHNICAL_COLUMNS, key_family, item_category, COPY_FILTERS, common_key_copy_selection, common_key_copy_summary, common_key_instance_detail,
    item_sort_key, item_inventory_quantity, concise_observation, ITEM_CATEGORIES, attachment_effect_name, attachment_model_name, attachment_reference_view, equipment_search_text, inventory_doll_entry, item_link_revision, item_inventory_reference)
from ...services.affinity_item_links import AffinityItemLinkStore
from ...services.remolding_csv import (
    default_remoldings_csv_name,
    export_remoldings_csv,
)
from ..data import OwnedDollCatalog, remolding_meta
from ..dialogs.category_assign import DollCategoryAssignDialog
from ..dialogs.doll_skill_cycles import DollSkillCycleDialog
from ..grouped_dolls import ElementGroupedDollView
from ..grouped_remoldings import RemoldingGroupedView
from ..images import PortraitLoader
from ..models import DollListModel
from ..rich_text import game_markup_to_plain_text, game_markup_to_qt_html, set_game_rich_text
from .. import theme
from ..theme import ELEMENT_ORDER, FACTOR_ORDER
from ..widgets import configure_tree_widget, page_layout, show_error, set_technical_columns_visible
from ..workers import run_worker
from .base import DeferredRefreshPage


class InventoryPage(DeferredRefreshPage):
    def __init__(
        self,
        repo: Repository,
        catalog: OwnedDollCatalog,
        portraits: PortraitLoader,
        parent=None,
    ):
        super().__init__(parent)
        self.repo = repo
        self.developer_mode = AppSettings().developer_mode()
        self.catalog = catalog
        self.portraits = portraits
        self.pool = QThreadPool.globalInstance()
        self.category_store = DollCategoryStore(repo.path.parent)
        self.skill_cycle_store = DollSkillCycleStore(repo.path.parent)
        self.formation_cycle_store = FormationMemberPreferenceStore(repo.path.parent)

        self._selected_doll_id: int | None = None
        self._observation_cache = None
        self._observation_token = None
        self._selected_remolding_uid: str = ""
        self._refresh_token: tuple[int, int] | None = None
        self._remolding_cache_token: tuple[int, int] | None = None
        self._remolding_cache: list[dict[str, Any]] = []
        self._remolding_loading_token: tuple[int, int] | None = None
        self._remolding_request_serial = 0
        self._attachment_reference_cache = None
        self._item_reference_cache = None
        self._item_link_store = AffinityItemLinkStore(repo.path.parent)
        self._equipment_source_cache: tuple[dict[str, Any], dict[str, Any], dict[int, str]] | None = None
        self._equipment_view_queries: dict[str, tuple] = {}
        self._category_snapshot: dict[str, list[str]] | None = None
        self._pending_equipment_kind = ""
        self._active_kind = "dolls"
        self._tab_searches: dict[str, str] = {}
        self._equipment_filter_timer = QTimer(self)
        self._equipment_filter_timer.setSingleShot(True)
        self._equipment_filter_timer.setInterval(90)
        self._equipment_filter_timer.timeout.connect(self._flush_equipment_filter)

        root = page_layout(self, "보유 현황")
        self._build_toolbar(root)
        self._build_stack(root, portraits)
        self._connect_signals()
        self._kind_changed()
        self._apply_developer_visibility()

    def _build_toolbar(self, root) -> None:
        primary = QHBoxLayout()

        self.kind = QTabBar()
        self.kind.setExpanding(True)
        self.kind.setUsesScrollButtons(True)
        for label, key in (("인형", "dolls"), ("리몰딩", "remoldings"),
                           ("무기", "weapons"), ("부착물", "attachments"),
                           ("공용키", "common_keys"), ("고유키", "fixed_keys"),
                           ("도약키", "expansion_keys"), ("아이템", "items"),
                           ("장비 진단", "equipment_diagnostics")):
            self.kind.setTabData(self.kind.addTab(label), key)
        root.addWidget(self.kind)

        self.search = QLineEdit()
        self.search.setPlaceholderText("인형 이름 또는 ID 검색")
        self.search.setClearButtonEnabled(True)
        primary.addWidget(self.search, 1)

        self.refresh_btn = QPushButton("새로고침")
        primary.addWidget(self.refresh_btn)
        root.addLayout(primary)

        filters = QHBoxLayout()
        factor_names = reference.remolding_rules().get("factor_names", {})
        element_names = reference.remolding_rules().get("element_names", {})

        self.factor = QComboBox()
        self.factor.addItem("직업 전체", "")
        for key in FACTOR_ORDER:
            self.factor.addItem(str(factor_names.get(key, key)), key)

        self.element = QComboBox()
        self.element.addItem("속성 전체", "")
        for key in ELEMENT_ORDER:
            self.element.addItem(str(element_names.get(key, key)), key)

        self.category = QComboBox()
        self.category.addItem("카테고리 전체", "")
        self.doll_actions = QToolButton()
        self.doll_actions.setText("인형 관리")
        self.doll_actions.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(self.doll_actions)
        self.category_add = menu.addAction("카테고리 지정", self._assign_category)
        self.category_remove = menu.addAction("카테고리에서 제거", self._remove_category)
        menu.addSeparator()
        self.skill_cycles = menu.addAction("스킬 사이클", self._edit_selected_skill_cycles)
        self.doll_actions.setMenu(menu)
        self.doll_actions.setEnabled(False)
        self.doll_details = QPushButton("상세 정보")
        self.doll_details.setEnabled(False)
        self.doll_details.clicked.connect(self._show_doll_observation)
        self.skill_cycles.setToolTip("선택 인형의 T1~Tn 반복 스킬 사이클을 편집합니다.")
        for control in (
            self.factor,
            self.element,
            self.category,
            self.doll_actions,
            self.doll_details,
        ):
            filters.addWidget(control)

        self.remolding_major = QComboBox()
        self.remolding_major.addItem("주옵션 전체", "")
        for option in reference.remolding_rules().get("options", []):
            if option.get("isMajor"):
                self.remolding_major.addItem(
                    str(option.get("nameKR") or option.get("key") or "주옵션"),
                    str(option.get("key") or ""),
                )
        self.remolding_major.setVisible(False)
        filters.addWidget(self.remolding_major)

        self.remolding_factor = QComboBox()
        self.remolding_factor.addItem("클래스 전체", "")
        for key in FACTOR_ORDER:
            self.remolding_factor.addItem(str(factor_names.get(key, key)), key)
        self.remolding_factor.setVisible(False)
        filters.addWidget(self.remolding_factor)

        self.key_family = QComboBox()
        self.key_family.addItems(["전체 키", "파생키", "결합키", "기타"])
        filters.addWidget(self.key_family)
        self.key_copy_filter = QComboBox()
        for label, mode in COPY_FILTERS:
            self.key_copy_filter.addItem(label, mode)
        self.key_copy_filter.setToolTip("해당 공용키가 포함된 모델을 표시합니다. 보유·장착 수량은 모델 전체 기준입니다.")
        filters.addWidget(self.key_copy_filter)
        self.item_category = QComboBox()
        self.item_category.addItems(["전체 아이템", *ITEM_CATEGORIES])
        filters.addWidget(self.item_category)
        self.item_sort = QComboBox()
        for label, mode in (("이름순", "name"), ("수량 많은 순", "quantity_desc"), ("수량 적은 순", "quantity_asc")):
            self.item_sort.addItem(label, mode)
        filters.addWidget(self.item_sort)
        self.item_owned = QComboBox()
        self.item_owned.addItems(["보유 수량 전체", "1개 이상"])
        filters.addWidget(self.item_owned)
        self.export_logger = QPushButton("리몰딩 CSV 내보내기")
        self.export_logger.setToolTip(
            "gfl2logger 호환 CSV로 저장합니다."
        )
        filters.addWidget(self.export_logger)
        filters.addStretch(1)
        root.addLayout(filters)

    def _build_stack(self, root, portraits: PortraitLoader) -> None:
        self.stack = QStackedWidget()
        root.addWidget(self.stack, 1)
        self._build_dolls(portraits)
        self._build_remoldings()
        self._build_equipment_pages()

    def _connect_signals(self) -> None:
        self.kind.currentChanged.connect(self._kind_changed)
        self.search.textChanged.connect(self._filters_changed)
        self.factor.currentIndexChanged.connect(self._filters_changed)
        self.element.currentIndexChanged.connect(self._filters_changed)
        self.category.currentIndexChanged.connect(self._filters_changed)
        self.remolding_major.currentIndexChanged.connect(self._filters_changed)
        self.remolding_factor.currentIndexChanged.connect(self._filters_changed)
        self.refresh_btn.clicked.connect(self._manual_refresh)
        self.export_logger.clicked.connect(self._export_logger_csv)
        for control in (self.key_family, self.key_copy_filter, self.item_category, self.item_sort, self.item_owned):
            control.currentIndexChanged.connect(self._filters_changed)

    def _build_dolls(self, portraits: PortraitLoader) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)

        self.doll_reference_status = QLabel()
        self.doll_reference_status.setObjectName("Muted")
        self.doll_reference_status.setWordWrap(True)
        layout.addWidget(self.doll_reference_status)

        self.doll_model = DollListModel(portraits=portraits)
        element_names = reference.remolding_rules().get("element_names", {})
        self.doll_groups = ElementGroupedDollView(
            self.doll_model,
            element_names,
            self,
            card_size=QSize(130, 160),
            grid_size=QSize(134, 164),
            show_favorite=False,
            show_rank=True,
        )
        layout.addWidget(self.doll_groups, 1)
        self.stack.addWidget(page)

        self.doll_groups.entrySelected.connect(self._doll_selected)

    def _build_remoldings(self) -> None:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)

        rules = reference.remolding_rules()
        main_options = {
            str(row.get("key") or ""): str(row.get("nameKR") or row.get("key") or "")
            for row in rules.get("options", [])
            if row.get("isMajor") and row.get("key")
        }
        split = QSplitter(Qt.Orientation.Horizontal)
        self.remolding_groups = RemoldingGroupedView(main_options, self)
        self.remolding_groups.rowSelected.connect(self._remolding_selected)
        split.addWidget(self.remolding_groups)

        detail = QFrame()
        detail.setObjectName("Panel")
        detail.setMinimumWidth(300)
        detail.setMaximumWidth(430)
        detail_layout = QVBoxLayout(detail)
        detail_layout.setContentsMargins(16, 16, 16, 16)
        detail_layout.setSpacing(9)
        title = QLabel("선택 리몰딩 상세")
        title.setObjectName("SectionTitle")
        detail_layout.addWidget(title)
        self.rem_detail_name = QLabel("왼쪽에서 리몰딩을 선택하세요.")
        self.rem_detail_name.setObjectName("AccentText")
        self.rem_detail_name.setWordWrap(True)
        detail_layout.addWidget(self.rem_detail_name)
        self.rem_detail_class = QLabel("클래스 · —")
        self.rem_detail_class.setObjectName("Muted")
        detail_layout.addWidget(self.rem_detail_class)
        self.rem_detail_options = QLabel("전체 옵션\n—")
        self.rem_detail_options.setWordWrap(True)
        self.rem_detail_options.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        detail_layout.addWidget(self.rem_detail_options)
        self.rem_detail_uid = QLabel("UID · —")
        self.rem_detail_uid.setObjectName("Muted")
        self.rem_detail_uid.setWordWrap(True)
        self.rem_detail_uid.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        detail_layout.addWidget(self.rem_detail_uid)
        self.rem_delete = QPushButton("선택 리몰딩 삭제")
        self.rem_delete.setObjectName("DangerButton")
        self.rem_delete.setEnabled(False)
        self.rem_delete.setToolTip("OCR/수동 입력 실수로 추가된 리몰딩을 보유 데이터에서 제거합니다.")
        self.rem_delete.clicked.connect(self._delete_selected_remolding)
        detail_layout.addWidget(self.rem_delete)
        detail_layout.addStretch(1)
        split.addWidget(detail)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 0)
        split.setSizes([900, 340])
        layout.addWidget(split, 1)
        self.stack.addWidget(page)


    def _build_equipment_pages(self) -> None:
        self.equipment_pages: dict[str, QWidget] = {}
        self.equipment_summaries: dict[str, QLabel] = {}
        self.equipment_trees: dict[str, QTreeWidget] = {}
        self.equipment_descriptions: dict[str, QTextBrowser] = {}
        definitions = {
            "equipment_diagnostics": (
                "인형별 장비 진단",
                "CSV로 확인한 무기·키·부착물 장착 관계를 검사합니다. 리몰딩 추천/제대 계획은 실제 게임 장착 상태가 아닙니다.",
                ["인형", "ID", "무기", "고유키", "공용키", "도약키", "무기 부착물", "점검 상태"],
                {0: 155, 1: 75, 2: 190, 3: 80, 4: 80, 5: 80, 6: 110, 7: 125},
            ),
            "weapons": (
                "무기",
                "로그인에서 확인한 무기 인스턴스를 ID/UID와 함께 표시합니다.",
                ["무기", "ID", "UID", "Lv", "돌파", "장착 인형", "무기 종류", "희귀도", "이름 출처", "무기 능력치"],
                {0: 240, 1: 90, 2: 130, 3: 65, 4: 65, 5: 140, 6: 95, 7: 75, 8: 170, 9: 280},
            ),
            "common_keys": (
                "공용키",
                "전체 보유 공용키와 인형에 장착된 공용키를 함께 표시합니다.",
                ["공용키", "ID", "보유 수량", "장착 수량", "장착 인형", "이름 확인", "출처", "종류", "탁본", "효과"],
                {0: 220, 1: 90, 2: 90, 3: 90, 4: 230, 5: 90, 6: 180},
            ),
            "fixed_keys": (
                "고유키",
                "현재 로그인에서 인형과 연결된 고유키를 표시합니다.",
                ["고유키", "ID", "장착 인형", "이름 확인", "출처", "효과"],
                {0: 300, 1: 110, 2: 300, 3: 100, 4: 220},
            ),
            "expansion_keys": (
                "도약키",
                "현재 로그인에서 인형과 연결된 도약키를 표시합니다.",
                ["도약키", "ID", "장착 인형", "이름 확인", "출처", "효과"],
                {0: 300, 1: 110, 2: 300, 3: 100, 4: 220},
            ),
        }
        definitions["attachments"] = ("부착물", "", ["유형", "UID", "강화 수치", "세트 효과", "장착 무기 UID", "잠금", "부착물 옵션", "장착 무기"], {0:150,1:145,2:100,3:150,4:120,5:110,6:230})
        definitions["items"] = ("아이템", "", ["아이템", "ID", "보유 수량", "분류"], {0:300,1:100,2:120})
        for kind, (title, description, headers, widths) in definitions.items():
            page = QWidget()
            layout = QVBoxLayout(page)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(8)

            heading = QHBoxLayout()
            title_label = QLabel(title)
            title_label.setObjectName("SectionTitle")
            heading.addWidget(title_label)
            summary = QLabel("데이터를 불러오는 중…")
            summary.setObjectName("Muted")
            heading.addWidget(summary)
            heading.addStretch(1)
            layout.addLayout(heading)

            tree = QTreeWidget()
            tree.setObjectName(f"InventoryEquipmentTree_{kind}")
            tree.setColumnCount(len(headers))
            tree.setHeaderLabels(headers)
            tree.setRootIsDecorated(False)
            configure_tree_widget(tree, widths=widths, stretch_column=6 if kind == "attachments" else 0)
            layout.addWidget(tree, 1)

            description = QTextBrowser()
            description.setObjectName("EquipmentDescription")
            description.setReadOnly(True)
            description.setOpenExternalLinks(False)
            description.setMinimumHeight(125)
            description.setMaximumHeight(220)
            description.setStyleSheet(
                f"QTextBrowser#EquipmentDescription {{ background: {theme.PANEL_ALT}; color: {theme.TEXT};"
                f" border: 1px solid {theme.INFO}; border-radius: 5px; padding: 9px;"
                " font-size: 11pt; }"
            )
            description.setPlainText("항목을 선택하세요.")
            if kind in {"attachments", "common_keys", "weapons"}:
                legend = QLabel("* 추정 수치 · — 정보 없음")
                legend.setObjectName("Muted")
                layout.addWidget(legend)
            tree.currentItemChanged.connect(
                lambda current, _previous, current_kind=kind: self._equipment_item_selected(current_kind, current)
            )
            layout.addWidget(description)

            self.equipment_pages[kind] = page
            self.equipment_summaries[kind] = summary
            self.equipment_trees[kind] = tree
            self.equipment_descriptions[kind] = description
            self.stack.addWidget(page)

    def _apply_developer_visibility(self):
        for kind, tree in self.equipment_trees.items():
            set_technical_columns_visible(tree, TECHNICAL_COLUMNS.get(kind, ()), self.developer_mode)
            if kind in {"common_keys", "fixed_keys", "expansion_keys"}:
                set_technical_columns_visible(tree, (tree.columnCount() - 1,), False)
        set_technical_columns_visible(self.remolding_groups.tree, (3,), self.developer_mode)
        self.rem_detail_uid.setVisible(self.developer_mode)
        previous = self.item_sort.blockSignals(True)
        try:
            index = self.item_sort.findData("id")
            if self.developer_mode and index < 0:
                self.item_sort.addItem("ID순", "id")
            elif not self.developer_mode and index >= 0:
                if self.item_sort.currentIndex() == index:
                    self.item_sort.setCurrentIndex(0)
                self.item_sort.removeItem(index)
        finally:
            self.item_sort.blockSignals(previous)
        for index in range(self.kind.count()):
            if self.kind.tabData(index) == "equipment_diagnostics":
                self.kind.setTabVisible(index, self.developer_mode)
                if not self.developer_mode and self.kind.currentIndex() == index:
                    self.kind.setCurrentIndex(0)

    def apply_runtime_settings(self):
        enabled = AppSettings().developer_mode()
        if enabled != self.developer_mode:
            self.developer_mode = enabled
            self._equipment_view_queries.clear()
            self._refresh_token = None
            self._apply_developer_visibility()
            self._kind_changed()
            self.request_refresh()

    def _presentation(self, text):
        return concise_observation(text, self.developer_mode)

    def _populate_visible_tree(self, tree, prepared):
        if not self.developer_mode:
            prepared = [(key, [self._presentation(v) for v in values], self._presentation(detail))
                        for key, values, detail in prepared]
        return self._populate_equipment_tree(tree, prepared)

    def refresh_theme(self) -> None:
        for description in self.equipment_descriptions.values():
            description.setStyleSheet(
                f"QTextBrowser#EquipmentDescription {{ background: {theme.PANEL_ALT};"
                f" color: {theme.TEXT}; border: 1px solid {theme.INFO};"
                " border-radius: 5px; padding: 9px; font-size: 11pt; }"
            )

    @staticmethod
    def _equipment_catalog_index(data: dict[str, Any], category: str) -> dict[int, dict[str, Any]]:
        out: dict[int, dict[str, Any]] = {}
        for raw in data.get(category) or []:
            if not isinstance(raw, dict):
                continue
            try:
                item_id = int(raw.get("id") or 0)
            except (TypeError, ValueError):
                continue
            if item_id > 0:
                out[item_id] = dict(raw)
        return out

    @staticmethod
    def _doll_names() -> dict[int, str]:
        return {int(key): str(value) for key, value in reference.bundled_doll_display_names().items()}

    def _display_equipment_name(self, item_id: int, catalog_row: dict[str, Any] | None, prefix: str) -> tuple[str, str, str]:
        row = dict(catalog_row or {})
        name = str(row.get("name") or "").strip()
        source = str(row.get("source") or "").strip()
        if name:
            return name, "확인", source or "Table 이름"
        return (f"{prefix} ID {item_id}" if self.developer_mode else f"이름 없는 {prefix}"), "ID만", source or "—"

    @staticmethod
    def _weapon_owner_index(doll_rows: dict[str, Any]) -> dict[int, int]:
        owners: dict[int, int] = {}
        for raw_doll_id, raw in doll_rows.items():
            if not isinstance(raw, dict):
                continue
            try:
                doll_id = int(raw_doll_id)
                weapon_uid = int(raw.get("weapon_uid") or 0)
            except (TypeError, ValueError):
                continue
            if weapon_uid > 0:
                owners[weapon_uid] = doll_id
        return owners

    @staticmethod
    def _key_owner_index(doll_rows: dict[str, Any], field_name: str) -> dict[int, set[int]]:
        owners: dict[int, set[int]] = {}
        for raw_doll_id, raw in doll_rows.items():
            if not isinstance(raw, dict):
                continue
            try:
                doll_id = int(raw_doll_id)
            except (TypeError, ValueError):
                continue
            for value in raw.get(field_name) or []:
                try:
                    item_id = int(value)
                except (TypeError, ValueError):
                    continue
                if item_id > 0:
                    owners.setdefault(item_id, set()).add(doll_id)
        return owners

    @staticmethod
    def _populate_equipment_tree(
        tree: QTreeWidget, prepared: list[tuple[str, list[str], str]]
    ) -> int:
        for _sort, values, description in sorted(prepared, key=lambda row: (row[0], row[1][1])):
            item = QTreeWidgetItem(values)
            item.setData(0, Qt.ItemDataRole.UserRole, description)
            rich_tooltip = game_markup_to_qt_html(description) if description.strip() else ""
            for column, value in enumerate(values):
                item.setToolTip(column, rich_tooltip or value)
            tree.addTopLevelItem(item)
        return len(prepared)

    def _equipment_item_selected(self, kind: str, item: QTreeWidgetItem | None) -> None:
        label = self.equipment_descriptions.get(str(kind))
        if label is None:
            return
        if item is None or not (item.flags() & Qt.ItemFlag.ItemIsEnabled):
            label.setPlainText("항목을 선택하세요.")
            return
        description = str(item.data(0, Qt.ItemDataRole.UserRole) or "").strip()
        heading = item.text(0) or "선택 항목"
        from html import escape
        if description:
            body = game_markup_to_qt_html(description)
        else:
            body = f"<p style='color:{theme.MUTED}'>등록된 설명이 없습니다.</p>"
        label.setHtml(
            f"<div style='color:{theme.TEXT}; font-size:12pt; font-weight:700; margin-bottom:9px'>"
            + escape(heading) + "</div>"
            + f"<hr style='border:0; border-top:1px solid {theme.BORDER}'/>"
            + "<div style='font-size:11pt; line-height:1.5'>" + body + "</div>"
        )

    def _refresh_equipment_diagnostics(
        self, tree: QTreeWidget, summary: QLabel, catalog: dict[str, Any],
        imported: dict[str, Any], query: str,
    ) -> int:
        definitions = reference.program_dolls()
        names = self._doll_names()
        for doll_id, name in names.items():
            definitions.setdefault(doll_id, {"id": doll_id, "name_ko": name})
        try:
            owned = {int(row["doll_id"]) for row in self.repo.rows("dolls")}
        except (ValueError, KeyError, TypeError):
            owned = set()
        result = build_equipment_diagnostics(
            imported, catalog, definitions, owned_doll_ids=owned,
        )
        prepared: list[tuple[str, list[str], str]] = []
        for row in result["rows"]:
            status = {
                "ok": "연결 확인", "needs_check": "확인 필요", "not_imported": "미수집",
            }.get(row["status"], "미확인")
            count = lambda value: str(value) if value is not None else "—"
            values = [
                row["name"], str(row["doll_id"]), str(row["weapon"]),
                count(row["fixed_keys"]), count(row["common_keys"]),
                count(row["expansion_keys"]), count(row["attachments"]), status,
            ]
            details = "\n".join(row["issues"]) if row["issues"] else "CSV의 장착 관계가 일치합니다. 옵션 수치나 실제 전투 성능은 검증하지 않습니다."
            if row.get("common_key_types") is not None:
                details += f"\n공용키: {row['common_key_types']}종 / {row['common_keys']}개"
            if query and query not in " ".join(values + [details]).casefold():
                continue
            prepared.append((f"{row['name'].casefold()}-{row['doll_id']}", values, details))
        shown = self._populate_visible_tree(tree, prepared)
        info = result["summary"]
        orphan_parts = info.get("unlinked_attachment_weapon_uids")
        part_text = f" · 무기 미조회 부착물 {orphan_parts:,}개" if orphan_parts is not None else ""
        summary.setText(
            f"장비 확인 {info['checked']:,}명 · 미수집 {info['not_imported']:,}명 · "
            f"점검 필요 {info['needs_check']:,}명 · 표시 {shown:,}명{part_text}"
        )
        return shown

    def _refresh_weapon_equipment(
        self,
        tree: QTreeWidget,
        summary: QLabel,
        catalog: dict[str, Any],
        doll_rows: dict[str, Any],
        weapon_rows: dict[str, Any],
        names: dict[int, str],
        query: str,
    ) -> int:
        index = self._equipment_catalog_index(catalog, "weapons")
        owner_index = self._weapon_owner_index(doll_rows)
        prepared: list[tuple[str, list[str], str]] = []
        equipped_count = 0
        # Show weapon-only stats, not the doll's combined panel. Reuse the
        # capture's approved exact growth rules, never an unrelated Table.
        stats_engine = None
        try:
            session = read_saved_v35(self.repo)
            if session and session['reference_data']['sha256'] == VALIDATED_PANEL_REFERENCE:
                index_path = reference_for_identity(VALIDATED_PANEL_REFERENCE, self.repo.path.parent)
                if index_path is not None:
                    stats_engine = SimpleNamespace(snapshot=load_index(index_path),
                        weapons={str(row['uid']): row for row in session['rows'].get('weapons.csv', [])})
        except (ValueError, OSError, KeyError, TypeError):
            pass

        for raw_uid, raw in weapon_rows.items():
            if not isinstance(raw, dict):
                continue
            try:
                uid = int(raw.get("uid") or raw_uid or 0)
                primary_id = int(raw.get("item_id") or 0)
            except (TypeError, ValueError):
                continue

            candidates: list[int] = []
            for value in raw.get("item_id_candidates") or []:
                try:
                    candidate = int(value)
                except (TypeError, ValueError):
                    continue
                if candidate > 0 and candidate not in candidates:
                    candidates.append(candidate)
            if primary_id > 0 and primary_id not in candidates:
                candidates.insert(0, primary_id)

            catalog_hits = [candidate for candidate in candidates if candidate in index]
            resolved_id = (
                primary_id
                if primary_id in index
                else catalog_hits[0]
                if len(catalog_hits) == 1
                else primary_id
            )
            label, verified, source = self._display_equipment_name(
                resolved_id, index.get(resolved_id), "무기"
            )
            owner, owner_note = weapon_owner(raw, owner_index.get(uid, 0))
            if owner > 0:
                equipped_count += 1
            owner_name = owner_note or str(names.get(owner) or ((f"인형 ID {owner}" if self.developer_mode else "인형 정보 없음") if owner else "—"))
            catalog_row = dict(index.get(resolved_id) or {})
            values = [
                label,
                str(resolved_id or "—"),
                str(uid or "—"),
                observed(raw.get("level")),
                weapon_rank(raw),
                owner_name,
                str(catalog_row.get("weapon_type") or "—"),
                {3: "구형", 4: "표준", 5: "정예"}.get(catalog_row.get("rarity"), "—"),
                f"{verified} · {source}",
            ]
            props = weapon_properties(stats_engine, str(uid)) if stats_engine and str(uid) in stats_engine.weapons else None
            names_and_units = ((2, '공격력', ''), (5, '방어력', ''), (3, '체력', ''),
                               (29, '공격 보너스', '%'), (32, '방어 보너스', '%'),
                               (30, '체력 보너스', '%'), (9, '치명타', '%'), (10, '치명타 피해', '%'))
            values.append(' · '.join(f'{name} {display_number(props[code])}{unit}' for code, name, unit in names_and_units
                                      if props and props.get(code)) if props is not None else '—')
            description, unresolved = readable_key_description(catalog_row.get("description"))
            if self.developer_mode and "weapon_skin_reference_status" in raw:
                description += f"\n\n스킨 ID: {observed(raw.get('weapon_skin_item_id'))}\n장착 상태: {owner_name}"
            if unresolved and self.developer_mode:
                description += "\n(일부 효과명은 현재 Table에 치환 정보가 없습니다.)"
            search_haystack = equipment_search_text("weapons", values, game_markup_to_plain_text(self._presentation(description)), developer=self.developer_mode)
            if query and query not in search_haystack:
                continue
            prepared.append((label.casefold(), values, description))

        shown = self._populate_visible_tree(tree, prepared)
        binder = self._tree_icon_binder(tree, QSize(80, 48))
        for i in range(tree.topLevelItemCount()):
            item = tree.topLevelItem(i)
            model = index.get(int(item.text(1))) if item.text(1).isdigit() else None
            path = site_asset_cache_path(self.repo.path.parent, (model or {}).get("image"))
            if path:
                item.setData(0, Qt.ItemDataRole.UserRole + 1, str(path))
        binder.refresh()
        refresh_note = " · 이름 데이터 갱신 필요" if catalog.get("needs_refresh") else ""
        summary.setText(
            f"무기 {len(weapon_rows):,}개 · 장착 {equipped_count:,}개 · 표시 {shown:,}개"
            f"{refresh_note}"
        )
        return shown

    def _tree_icon_binder(self, tree, size=QSize(36, 36)):
        binder = getattr(tree, "_asset_icons", None)
        if binder is None:
            binder = tree._asset_icons = TreeAssetIcons(tree, self.portraits, size)
        return binder

    def _apply_item_icons(self, tree, kind, model_for):
        binder = self._tree_icon_binder(tree)
        for i in range(tree.topLevelItemCount()):
            item = tree.topLevelItem(i)
            path = equipment_icon_path(self.repo.path.parent, kind, model_for(item))
            item.setData(0, ICON_PATH_ROLE, str(path or ""))
        binder.refresh()

    def _refresh_key_equipment(
        self,
        kind: str,
        tree: QTreeWidget,
        summary: QLabel,
        catalog: dict[str, Any],
        doll_rows: dict[str, Any],
        names: dict[int, str],
        query: str,
        imported_common_keys: dict[str, Any] | None = None,
    ) -> tuple[int, str]:
        category_info = {
            "common_keys": ("common_key_ids", "공용키"),
            "fixed_keys": ("fixed_key_ids", "고유키"),
            "expansion_keys": ("expansion_key_ids", "도약키"),
        }
        field_name, label_prefix = category_info[kind]
        index = self._equipment_catalog_index(catalog, kind)
        owners = self._key_owner_index(doll_rows, field_name)
        prepared: list[tuple[str, list[str], str]] = []

        common_inventory = Counter()
        common_instances = {}
        if kind == "common_keys":
            for record in (imported_common_keys or {}).values():
                if not isinstance(record, dict):
                    continue
                try:
                    key_id = int(record.get("key_id") or 0)
                except (TypeError, ValueError):
                    continue
                if key_id > 0:
                    common_inventory[key_id] += 1
                    common_instances.setdefault(key_id, []).append(record)
        equipped_counts, unresolved_equipment = equipped_key_counts(doll_rows, imported_common_keys or {})
        shown_ids = set(owners) | set(common_inventory)
        for item_id in shown_ids:
            doll_ids = owners.get(item_id, set())
            label, verified, source = self._display_equipment_name(
                item_id, index.get(item_id), label_prefix
            )
            owner_text = " · ".join(
                str(names.get(doll_id) or (f"인형 ID {doll_id}" if self.developer_mode else "인형 정보 없음"))
                for doll_id in sorted(doll_ids)
            )
            family = key_family(index.get(item_id), item_id)
            if kind == "common_keys" and self.key_family.currentIndex() and self.key_family.currentText() != family:
                continue
            if kind == "common_keys":
                instances = common_instances.get(item_id, [])
                mode = self.key_copy_filter.currentData() or 'all'
                visible_instances = common_key_copy_selection(instances, mode)
                if mode != 'all' and not visible_instances:
                    continue
                copy_counts = common_key_copy_summary(instances)
                copy_label = ' · '.join(f"{name} {copy_counts[role]}" for role, name in
                                      (('source', '원본'), ('copy', '복각')) if copy_counts[role]) or '—'
                values = [label, str(item_id), str(common_inventory[item_id]) if imported_common_keys is not None else "—",
                          str(equipped_counts[item_id]) if imported_common_keys is not None and not unresolved_equipment else "—",
                          owner_text or "—", verified, source or "—", family, copy_label]
            else:
                values = [label, str(item_id), owner_text or "—", verified, source or "—"]
            catalog_row = dict(index.get(item_id) or {})
            description, unresolved = readable_key_description(catalog_row.get("description"))
            if unresolved and self.developer_mode:
                description += "\n(일부 효과명은 현재 Table에 치환 정보가 없습니다.)"
            values.append(game_markup_to_plain_text(self._presentation(description)))
            if kind == "common_keys":
                if visible_instances:
                    details = [f"{i}. {common_key_instance_detail(row, developer=self.developer_mode)}"
                               for i, row in enumerate(visible_instances, 1)]
                    description += f"\n\n개별 공용키 ({len(visible_instances)}/{len(instances)})\n" + "\n".join(details)
            search_haystack = equipment_search_text(kind, values, game_markup_to_plain_text(self._presentation(description)), developer=self.developer_mode)
            if query and query not in search_haystack:
                continue
            prepared.append((label.casefold(), values, description))

        shown = self._populate_visible_tree(tree, prepared)
        binder = self._tree_icon_binder(tree, QSize(36, 36))
        for i in range(tree.topLevelItemCount()):
            item = tree.topLevelItem(i)
            if not item.text(1).isdigit():
                continue
            key_id = int(item.text(1))
            entity_type = {'common_keys':'common_key', 'fixed_keys':'unique_key', 'expansion_keys':'expansion_key'}[kind]
            if kind == 'common_keys' and key_family(index.get(key_id), key_id) == '결합키':
                entity_type = 'combined_key'
            path = entity_icon_path(self.repo.path.parent, entity_type, key_id)
            if path:
                item.setData(0, Qt.ItemDataRole.UserRole + 1, str(path))
        binder.refresh()

        refresh_note = " · 이름 데이터 갱신 필요" if catalog.get("needs_refresh") else ""
        if kind == "common_keys" and imported_common_keys is not None:
            scope = f"전체 보유 {sum(common_inventory.values()):,}개 ({len(common_inventory):,}종) · 장착 확인 {len(owners):,}종"
        else:
            scope = f"장착 확인 {len(owners):,}종 · 장착 데이터 기준"
        summary.setText(f"{label_prefix} {scope} · 표시 {shown:,}종{refresh_note}")
        return shown, label_prefix

    def _refresh_attachment_inventory(
        self, tree: QTreeWidget, summary: QLabel, imported: dict[str, Any], query: str,
    ) -> int:
        rows = dict(imported.get("attachments_by_uid") or {})
        modern_inventory = any(isinstance(r, dict) and 'normalized_affixes' in r for r in rows.values())
        if modern_inventory and self._attachment_reference_cache is None:
            try:
                self._attachment_reference_cache = attachment_reference_view(self.repo)
            except (OSError, ValueError, KeyError, TypeError):
                self._attachment_reference_cache = ({}, {})
        model_catalog, set_observations = self._attachment_reference_cache or ({}, {})
        tree.headerItem().setText(0, '부착물' if modern_inventory else '유형')
        tree.headerItem().setText(2, '필드 4 (원본)' if modern_inventory else '강화 수치')
        set_technical_columns_visible(tree, (2,), not modern_inventory or self.developer_mode)
        configure_tree_widget(tree, widths={0:230 if modern_inventory else 150})
        labels = AttachmentLabelIndex(reference.program_remolding_catalog())
        static_reference = reference.account_reference()
        static_ready = static_reference.get("source_table_version") == "1212770"
        weapon_names = {key: str(value.get("name") or "장착됨") for key, value in
                        self._equipment_catalog_index(self._equipment_sources()[0], "weapons").items()}
        part_models = {row["id"] for row in static_reference.get("part_models", [])}
        prepared: list[tuple[str, list[str], str]] = []
        equipped = 0
        for raw_uid, raw in rows.items():
            if not isinstance(raw, dict):
                continue
            try:
                uid = int(raw.get("uid") or raw_uid)
                part_id = int(raw.get("part_id") or 0)
                level_raw = int(raw.get("level_raw") or 0)
                effect_id = int(raw.get("effect_id") or 0)
                weapon_uid = int(raw.get("weapon_uid") or 0)
            except (TypeError, ValueError):
                continue
            if weapon_uid > 0:
                equipped += 1
            label = labels.resolve(part_id, effect_id)
            options = part_options(raw) if static_ready and part_id in part_models else []
            option_text = " · ".join(
                f"{o['name']} +{o['value']:g}{'%' if o['percent'] else ''}" if o['value'] is not None
                else f"{o['name'] if self.developer_mode or not str(o['name']).startswith('옵션 ') else '이름 없는 옵션'} 미확인"
                for o in options
            )
            modern = 'normalized_affixes' in raw
            display = attachment_display(raw, developer=self.developer_mode) if modern else None
            if display is not None:
                option_text = display['options']
            # Legacy power-map IDs and V35 derived effect IDs use different namespaces.
            set_observation = set_observations.get(str(uid))
            if set_observation is not None and (set_observation.get('part_model_id') != part_id or set_observation.get('weapon_uid') != weapon_uid):
                set_observation = None
            effect_name = attachment_effect_name(raw, label, developer=self.developer_mode, set_observation=set_observation)
            part_name = attachment_model_name(part_id, model_catalog, developer=self.developer_mode) if modern else label.part_type
            raw_field4 = raw.get('upgrade_level_candidate')
            level_text = (observed(raw_field4) if self.developer_mode else '—') if modern else str(level_raw)
            lock_text = lock_label(raw.get('state_raw'))
            if not self.developer_mode and lock_text.startswith('미확인'):
                lock_text = '—'
            weapon = (imported.get('weapons_by_uid') or {}).get(str(weapon_uid), {})
            weapon_id = int(weapon.get('item_id') or 0) if isinstance(weapon, dict) else 0
            weapon_name = weapon_names.get(weapon_id, '장착됨' if weapon_uid else '—')
            values = [
                part_name, str(uid), level_text, effect_name,
                str(weapon_uid) if weapon_uid else "—", lock_text, option_text or "—", weapon_name,
            ]
            if modern:
                description = (f"부착물 ID: {part_id}\n세트 효과: {effect_name}\n"
                               f"필드 4 (원본): {observed(raw_field4)}\n잠금: {lock_text}\n\n"
                               + display['detail'])
            else:
                description = (f"부착물 ID: {part_id}\n세트 효과: {label.effect}\n"
                               f"원시 옵션값: {raw.get('packed_stats') or '—'}\n"
                               f"원시 교정값: {raw.get('packed_calibration') or '—'}")
            if not self.developer_mode:
                description = (f"세트 효과: {effect_name}\n장착 무기: {weapon_name}\n"
                               + (display['detail'] if modern else option_text or "—"))
            if query and query not in equipment_search_text("attachments", values, self._presentation(description), developer=self.developer_mode, extra=(part_id, effect_id)):
                continue
            prepared.append((f"{part_name.casefold()}-{part_id:012d}-{uid:020d}", values, description))
        shown = self._populate_visible_tree(tree, prepared)
        summary.setText(
            f"보유 {len(rows):,}개 · 무기 장착 {equipped:,}개 · 표시 {shown:,}개"
            if "attachments_by_uid" in imported else "부착물 CSV를 가져오면 보유 현황에 표시됩니다."
        )
        return shown

    def _refresh_item_inventory(
        self, tree: QTreeWidget, summary: QLabel, imported: dict[str, Any], query: str,
    ) -> int:
        rows = dict(imported.get("items_by_id") or {})
        prepared: list[tuple[str, list[str], str]] = []
        available_count = 0
        unknown_count = 0
        revision = item_link_revision(self._item_link_store.path)
        if self._item_reference_cache is None or self._item_reference_cache[0] != revision:
            self._item_reference_cache = (revision, item_inventory_reference(self._item_link_store))
        identities, categories, gift_ids = self._item_reference_cache[1]
        for raw_id, raw in rows.items():
            if not isinstance(raw, dict):
                continue
            try:
                item_id = int(raw.get("item_id") or raw_id)
            except (TypeError, ValueError):
                continue
            quantity = item_inventory_quantity(raw.get("quantity"))
            if quantity is None:
                unknown_count += 1
            elif quantity > 0:
                available_count += 1
            identity = item_identity(item_id, identities=identities)
            category = item_category(identity, item_id, gift_ids, categories.get(item_id))
            if self.item_category.currentIndex() and self.item_category.currentText() != category:
                continue
            if self.item_owned.currentIndex() and (quantity is None or quantity <= 0):
                continue
            title = concise_observation(identity.label, self.developer_mode) if identity else (f"아이템 ID {item_id}" if self.developer_mode else "이름 없는 아이템")
            values = [title, str(item_id), f"{quantity:,}" if quantity is not None else "—", category]
            if query and query not in equipment_search_text("items", values, developer=self.developer_mode):
                continue
            detail = identity.explanation if identity and self.developer_mode else ""
            if identity and identity.status not in {"user_verified", "table_verified"} and not self.developer_mode:
                detail = "* 이름 매칭은 확인이 필요합니다."
            prepared.append((item_sort_key(self.item_sort.currentData(), title, quantity, item_id), values, detail))
        shown = self._populate_visible_tree(tree, prepared)
        self._apply_item_icons(tree, "item", lambda item: item.text(1))
        summary.setText(
            f"아이템 {len(rows):,}종 · 수량 1개 이상 {available_count:,}종 · 표시 {shown:,}종"
            + (f" · 수량 정보 없음 {unknown_count:,}종" if unknown_count else "")
            if "items_by_id" in imported else "아이템 CSV를 가져오면 보유 수량을 확인할 수 있습니다."
        )
        return shown

    def _equipment_sources(self) -> tuple[dict[str, Any], dict[str, Any], dict[int, str]]:
        """Load equipment sidecars once per shared-data revision.

        Search filtering used to read both JSON sidecars on every keystroke.
        Shared-data changes already invalidate this page, so a page-local cache
        keeps filtering entirely in memory without risking stale imported data.
        """
        if self._equipment_source_cache is None:
            self._equipment_source_cache = (
                TacticEquipmentCatalog(self.repo).load(),
                ImportedEquipmentStore(self.repo).load(),
                self._doll_names(),
            )
        return self._equipment_source_cache

    def _schedule_equipment_filter(self, kind: str) -> None:
        self._pending_equipment_kind = str(kind or "")
        self._equipment_filter_timer.start()

    def _flush_equipment_filter(self) -> None:
        kind = self._pending_equipment_kind
        self._pending_equipment_kind = ""
        if not self.page_active or str(self.kind.tabData(self.kind.currentIndex()) or "") != kind:
            return
        self._refresh_equipment_view(kind)

    def _refresh_equipment_view(self, kind: str | None = None) -> None:
        current_kind = str(kind or self.kind.tabData(self.kind.currentIndex()) or "")
        if current_kind not in self.equipment_trees:
            return

        query = self.search.text().casefold().strip()
        filter_state = (query, self.developer_mode, self.key_family.currentIndex(), self.key_copy_filter.currentIndex(), self.item_category.currentIndex(),
                        self.item_sort.currentIndex(), self.item_owned.currentIndex())
        if current_kind == "items":
            filter_state += (item_link_revision(self._item_link_store.path),)
        if self._equipment_view_queries.get(current_kind) == filter_state:
            return
        self._equipment_view_queries.pop(current_kind, None)
        tree = self.equipment_trees[current_kind]
        summary = self.equipment_summaries[current_kind]
        catalog, imported, names = self._equipment_sources()
        doll_rows = dict(imported.get("dolls") or {})
        weapon_rows = dict(imported.get("weapons_by_uid") or {})
        empty_label = "무기"

        tree.setUpdatesEnabled(False)
        try:
            tree.clear()
            detail = self.equipment_descriptions.get(current_kind)
            if detail is not None:
                detail.setPlainText("항목을 선택하세요.")
            if current_kind == "equipment_diagnostics":
                empty_label = "장비 진단"
                shown = self._refresh_equipment_diagnostics(tree, summary, catalog, imported, query)
            elif current_kind == "weapons":
                shown = self._refresh_weapon_equipment(
                    tree, summary, catalog, doll_rows, weapon_rows, names, query
                )
            elif current_kind == "attachments":
                empty_label = "부착물"
                shown = self._refresh_attachment_inventory(tree, summary, imported, query)
            elif current_kind == "items":
                empty_label = "아이템"
                shown = self._refresh_item_inventory(tree, summary, imported, query)
            else:
                shown, empty_label = self._refresh_key_equipment(
                    current_kind, tree, summary, catalog, doll_rows, names, query,
                    imported.get("common_keys_by_uid") if "common_keys_by_uid" in imported else None,
                )

            if shown == 0:
                empty = QTreeWidgetItem(
                    [f"표시할 {empty_label} 데이터가 없습니다."]
                    + [""] * (tree.columnCount() - 1)
                )
                empty.setFlags(Qt.ItemFlag.NoItemFlags)
                tree.addTopLevelItem(empty)
                empty.setFirstColumnSpanned(True)
            self._equipment_view_queries[current_kind] = filter_state
        finally:
            tree.setUpdatesEnabled(True)

    def _remolding_selected(self, row: dict[str, Any]) -> None:
        if not row:
            self._selected_remolding_uid = ""
            self.rem_delete.setEnabled(False)
            self.rem_detail_name.setText("왼쪽에서 리몰딩을 선택하세요.")
            self.rem_detail_class.setText("클래스 · —")
            self.rem_detail_options.setText("전체 옵션\n—")
            self.rem_detail_uid.setText("UID · —")
            return
        self._selected_remolding_uid = str(row.get("uid") or "").strip()
        self.rem_delete.setEnabled(bool(self._selected_remolding_uid))
        set_game_rich_text(self.rem_detail_name, str(row.get("name") or "리몰딩"))
        self.rem_detail_class.setText(f"클래스 · {row.get('class_label') or '—'}")
        attrs = str(row.get("attributes") or "—")
        # One option per line is much faster to scan than a long slash-delimited string.
        parts = [part.strip() for part in attrs.split("/") if part.strip()]
        self.rem_detail_options.setText("전체 옵션\n" + "\n".join(f"• {part}" for part in parts))
        self.rem_detail_uid.setText(f"UID · {row.get('uid') or '—'}")

    def _delete_selected_remolding(self) -> None:
        uid = self._selected_remolding_uid
        if not uid:
            return
        answer = QMessageBox.question(
            self,
            "리몰딩 삭제",
            "선택한 리몰딩을 보유 데이터에서 삭제할까요?\n\n"
            "제대 계획에서 장착 중이면 장착도 해제됩니다. 추천 패턴은 유지됩니다.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            changed = self.repo.delete_remolding(uid)
        except Exception as exc:
            show_error(self, "리몰딩 삭제 실패", exc)
            return
        if not changed:
            QMessageBox.information(self, "리몰딩 삭제", "이미 삭제되었거나 찾을 수 없는 리몰딩입니다.")
        self._selected_remolding_uid = ""
        self.rem_delete.setEnabled(False)
        self._remolding_cache_token = None
        self._remolding_loading_token = None
        self._remolding_request_serial += 1
        self._remolding_cache = []
        self._remolding_selected({})
        QTimer.singleShot(0, self._refresh_remoldings)

    def _kind_changed(self) -> None:
        kind = str(self.kind.tabData(self.kind.currentIndex()) or "dolls")
        if kind != self._active_kind:
            self._tab_searches[self._active_kind] = self.search.text()
            self._active_kind = kind
            blocked = self.search.blockSignals(True)
            self.search.setText(self._tab_searches.get(kind, ""))
            self.search.blockSignals(blocked)
        self._equipment_filter_timer.stop()
        self._pending_equipment_kind = ""
        is_dolls = kind == "dolls"
        is_remoldings = kind == "remoldings"
        stack_indexes = {"dolls": 0, "remoldings": 1}
        for offset, equipment_kind in enumerate(self.equipment_pages, start=2):
            stack_indexes[equipment_kind] = offset
        self.stack.setCurrentIndex(stack_indexes.get(kind, 0))
        self.factor.setVisible(is_dolls)
        self.element.setVisible(is_dolls)
        self.category.setVisible(is_dolls)
        self.doll_actions.setVisible(is_dolls)
        self.doll_details.setVisible(is_dolls)
        self.remolding_major.setVisible(is_remoldings)
        self.remolding_factor.setVisible(is_remoldings)
        self.export_logger.setVisible(is_remoldings)
        self.key_family.setVisible(kind == "common_keys")
        self.key_copy_filter.setVisible(kind == "common_keys")
        for control in (self.item_category, self.item_sort, self.item_owned):
            control.setVisible(kind == "items")

        placeholders = {
            "dolls": "인형 이름 또는 ID 검색",
            "remoldings": "리몰딩 옵션 또는 UID 검색",
            "equipment_diagnostics": "인형 · 무기 · ID · 점검 상태 검색",
            "weapons": "무기 이름 · ID · UID 검색",
            "common_keys": "공용키 이름 또는 ID 검색",
            "fixed_keys": "고유키 이름 또는 ID 검색",
            "expansion_keys": "도약키 이름 또는 ID 검색",
            "attachments": "부착물 유형 또는 장착 무기 UID 검색",
            "items": "아이템 이름 또는 ID 검색",
        }
        if not self.developer_mode:
            placeholders = {"dolls": "인형 검색", "remoldings": "리몰딩 옵션 검색", "weapons": "무기 검색",
                            "common_keys": "공용키 검색", "fixed_keys": "고유키 검색", "expansion_keys": "도약키 검색",
                            "attachments": "부착물 · 세트 효과 · 장착 무기 검색", "items": "아이템 검색"}
        self.search.setPlaceholderText(placeholders.get(kind, "검색"))

        self._filters_changed()
        if is_remoldings:
            QTimer.singleShot(0, self._refresh_remoldings)
        elif kind in self.equipment_trees:
            self._equipment_filter_timer.stop()
            self._refresh_equipment_view(kind)

    def _filters_changed(self) -> None:
        if self.kind.tabData(self.kind.currentIndex()) == "dolls":
            selected = self._selected_doll_id
            self.doll_groups.set_filters(
                query=self.search.text(),
                factor=str(self.factor.currentData() or ""),
                visible_element=str(self.element.currentData() or ""),
                favorites_only=False,
                allowed_character_keys=(
                    set((self._category_snapshot or {}).get(str(self.category.currentData() or ""), []))
                    if self.category.currentData() else None
                ),
            )
            self._selected_doll_id = selected
            self._restore_doll_selection()
            return

        if self.kind.tabData(self.kind.currentIndex()) == "remoldings":
            self.remolding_groups.set_filters(
                query=self.search.text(),
                main_option=str(self.remolding_major.currentData() or ""),
                factor=str(self.remolding_factor.currentData() or ""),
                developer=self.developer_mode,
            )
            return
        kind = str(self.kind.tabData(self.kind.currentIndex()) or "")
        if kind in self.equipment_trees:
            self._schedule_equipment_filter(kind)

    def _prepare_entries(self) -> list[dict[str, Any]]:
        entries: list[dict[str, Any]] = []
        observed = ImportedEquipmentStore(self.repo).load().get("dolls", {})
        for raw in self.catalog.all_reference_entries_with_portraits():
            entry = dict(raw)
            portrait = entry.get("portrait_path")
            entry["portrait_path"] = str(portrait) if portrait else ""
            entry["rank"] = max(0, min(6, int((entry.get("row") or {}).get("rank") or 0)))
            rank_info = observed.get(str(entry.get("doll_id")), {})
            entry["rank_unobserved"] = "rank_observed" in rank_info and rank_info["rank_observed"] is None
            entry["sort_key"] = (0, str(entry.get("name") or "").casefold(), int(entry.get("doll_id") or 0))
            entries.append(inventory_doll_entry(entry, developer=self.developer_mode))
        return entries

    def invalidate_cache(self) -> None:
        self._refresh_token = None
        self._remolding_cache_token = None
        self._remolding_loading_token = None
        self._remolding_request_serial += 1
        self._remolding_cache = []
        self._equipment_source_cache = None
        self._attachment_reference_cache = None
        self._item_reference_cache = None
        self._equipment_view_queries.clear()
        self._category_snapshot = None
        self._observation_cache = None
        self._observation_token = None
        self._equipment_filter_timer.stop()
        self._pending_equipment_kind = ""
        self.request_refresh()

    def _manual_refresh(self) -> None:
        self.invalidate_cache()

    def on_deactivated(self) -> None:
        self._equipment_filter_timer.stop()
        self._pending_equipment_kind = ""

    def refresh(self) -> None:
        self._refresh_categories()
        token = self.repo.state_token()
        if token != self._refresh_token:
            self._equipment_source_cache = None
            self._attachment_reference_cache = None
            self._item_reference_cache = None
            self._equipment_view_queries.clear()
            self._observation_cache = None
            self._observation_token = None
            entries = self._prepare_entries()
            owned_count = sum(bool(entry.get("owned")) for entry in entries)
            if owned_count:
                self.doll_reference_status.setText(
                    f"보유 인형 {owned_count:,}명 · 미보유 및 출시 예정 {len(entries)-owned_count:,}명"
                )
                self.doll_groups.empty.setText("조건에 맞는 인형이 없습니다.")
            else:
                basic_count = len(reference.bundled_doll_display_names()) if self.developer_mode else 0
                self.doll_reference_status.setText(
                    f"보유 인형 없음 · 참조 {basic_count:,}명" if self.developer_mode else "보유 인형 없음"
                )
                self.doll_groups.empty.setText(
                    "보유 인형 데이터가 없습니다. 데이터 동기화에서 가져오세요."
                )
            selected = self._selected_doll_id
            self.doll_model.set_entries(entries)
            self.doll_groups.refresh_sections()
            self._selected_doll_id = selected
            self._refresh_token = token
            self._remolding_cache_token = None

        self._filters_changed()
        if self.kind.tabData(self.kind.currentIndex()) == "remoldings":
            QTimer.singleShot(0, self._refresh_remoldings)
        elif str(self.kind.tabData(self.kind.currentIndex()) or "") in self.equipment_trees:
            self._equipment_filter_timer.stop()
            self._pending_equipment_kind = ""
            self._refresh_equipment_view(str(self.kind.tabData(self.kind.currentIndex()) or ""))

    def _restore_doll_selection(self) -> None:
        selected = self._selected_doll_id
        if selected is not None and self.doll_groups.select_by("doll_id", selected):
            self._doll_selected({"doll_id": selected})
            return
        self.doll_groups.clear_selection()
        self._doll_selected({})

    def _doll_selected(self, entry: dict[str, Any]) -> None:
        self._selected_doll_id = int(entry.get("doll_id") or 0) or None
        enabled = self._selected_doll_id is not None and any(
            int(row.get("doll_id") or 0) == self._selected_doll_id for row in self.catalog.entries())
        self.doll_actions.setEnabled(enabled)
        self.category_add.setEnabled(enabled)
        self.category_remove.setEnabled(enabled and bool(self.category.currentData()))
        self.skill_cycles.setEnabled(enabled)
        self.doll_details.setEnabled(enabled)

    def _show_doll_observation(self) -> None:
        if not self._selected_doll_id:
            return
        try:
            token = self.repo.state_token()
            if self._observation_cache is None or token != self._observation_token:
                session = read_saved_v35(self.repo)
                self._observation_cache = AccountInventoryObservations(session) if session else None
                self._observation_token = token
            if self._observation_cache is None:
                QMessageBox.information(self, "상세 정보", "현재 계정의 Exporter 1.6.0 백업이 필요합니다.")
                return
            catalog, _, names = self._equipment_sources()
            indices = {kind:self._equipment_catalog_index(catalog,kind) for kind in ("weapons","fixed_keys","common_keys","expansion_keys")}
            def name_for(kind, model):
                return self._display_equipment_name(model, indices.get(kind,{}).get(model), "모델")[0]
            sections = self._observation_cache.doll(self._selected_doll_id, name_for=name_for, developer=self.developer_mode)
            if sections is None:
                QMessageBox.information(self, "상세 정보", "선택한 인형의 독립 관측값이 없습니다.")
                return
            InventoryObservationDialog(names.get(self._selected_doll_id, "인형"), sections, self, developer_mode=self.developer_mode).exec()
        except Exception:
            QMessageBox.warning(self, "상세 정보", "저장된 계정 관측값을 확인할 수 없습니다.")

    def _selected_doll_entry(self) -> dict[str, Any]:
        if self._selected_doll_id is None:
            return {}
        for row in range(self.doll_model.rowCount()):
            entry = self.doll_model.entry(row) or {}
            if int(entry.get("doll_id") or -1) == int(self._selected_doll_id):
                return dict(entry)
        return {}

    def _edit_selected_skill_cycles(self) -> None:
        entry = self._selected_doll_entry()
        if not entry:
            QMessageBox.information(self, "스킬 사이클", "먼저 인형을 선택하세요.")
            return
        row = dict(entry.get("row") or {})
        doll_id = int(entry.get("doll_id") or 0)
        DollSkillCycleDialog(
            self.skill_cycle_store,
            doll_id=doll_id,
            doll_name=str(entry.get("name") or "인형"),
            parent=self,
            sync_from_label="제대 사이클 불러오기…",
            sync_from=lambda did=doll_id: self._choose_formation_cycle(did),
            sync_to_label="제대 사이클에 저장…",
            sync_to=lambda actions, did=doll_id: self._save_to_formation_cycle(did, actions),
        ).exec()

    def _formation_cycle_choice(self, doll_id: int, *, require_existing: bool) -> dict[str, Any] | None:
        candidates = formation_cycle_candidates(
            self.repo, self.formation_cycle_store, doll_id, include_empty=not require_existing
        )
        if not candidates:
            QMessageBox.information(
                self, "제대 스킬 사이클",
                "이 인형에 저장된 제대 전용 사이클이 없습니다." if require_existing
                else "이 인형이 배치된 저장 제대를 찾지 못했습니다.",
            )
            return None
        labels = [
            f"{row['plan_name']} · {int(row['position'])}번 슬롯 · "
            + (f"T1~T{len(row['actions'])}" if row["actions"] else "사이클 미설정")
            for row in candidates
        ]
        selected, ok = QInputDialog.getItem(
            self, "제대 스킬 사이클", "대상 제대를 선택하세요.", labels, 0, False
        )
        if not ok:
            return None
        index = labels.index(str(selected)) if str(selected) in labels else -1
        return candidates[index] if index >= 0 else None

    def _choose_formation_cycle(self, doll_id: int) -> list[str] | None:
        choice = self._formation_cycle_choice(doll_id, require_existing=True)
        return list(choice.get("actions") or []) if choice else None

    def _save_to_formation_cycle(self, doll_id: int, actions: list[str]) -> bool:
        choice = self._formation_cycle_choice(doll_id, require_existing=False)
        if not choice:
            return False
        self.formation_cycle_store.set_skill_actions(
            int(choice["plan_id"]), int(choice["position"]), int(doll_id), actions
        )
        return True

    def _selected_character_key(self) -> str:
        if self._selected_doll_id is None:
            return ""
        for row in range(self.doll_model.rowCount()):
            entry = self.doll_model.entry(row) or {}
            if int(entry.get("doll_id") or -1) == int(self._selected_doll_id):
                return str(entry.get("character_key") or "")
        return ""

    def _refresh_categories(self) -> None:
        categories = self.category_store.load()
        if categories == self._category_snapshot:
            return
        self._category_snapshot = categories
        current = str(self.category.currentData() or "")
        self.category.blockSignals(True)
        self.category.clear()
        self.category.addItem("카테고리 전체", "")
        for name in sorted(categories, key=str.casefold):
            self.category.addItem(f"{name} ({len(categories[name])})", name)
        index = self.category.findData(current)
        self.category.setCurrentIndex(index if index >= 0 else 0)
        self.category.blockSignals(False)
        self.category_remove.setEnabled(bool(self.category.currentData()) and self._selected_doll_id is not None)

    def _assign_category(self) -> None:
        key = self._selected_character_key()
        if not key:
            QMessageBox.information(self, "인형 카테고리", "먼저 인형을 선택하세요.")
            return
        dialog = DollCategoryAssignDialog(self.category_store, count=1, parent=self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        name = dialog.result_name
        try:
            self.category_store.assign(name, [key])
        except Exception as exc:
            show_error(self, "인형 카테고리 저장 실패", exc)
            return
        self._refresh_categories()
        self._filters_changed()

    def _remove_category(self) -> None:
        key = self._selected_character_key()
        category = str(self.category.currentData() or "").strip()
        if not key or not category:
            return
        try:
            self.category_store.remove(category, [key])
        except Exception as exc:
            show_error(self, "인형 카테고리 저장 실패", exc)
            return
        self._refresh_categories()
        self._filters_changed()

    def _refresh_remoldings(self) -> None:
        token = self.repo.state_token()
        if (
            self._remolding_cache_token == token
            or self._remolding_loading_token == token
        ):
            return

        self._remolding_loading_token = token
        self._remolding_request_serial += 1
        serial = self._remolding_request_serial
        db = str(self.repo.path)

        def work():
            with Repository(db) as repo:
                prepared: list[dict[str, Any]] = []
                for raw in repo.remolding_inventory_rows():
                    row = dict(raw)
                    meta = remolding_meta(row)
                    name = str(meta["name"])
                    attributes = str(meta["attributes"])
                    uid = str(row.get("uid") or "")
                    primary_factor = str(meta.get("primary_factor") or "")
                    class_label = str(
                        reference.remolding_rules().get("factor_names", {}).get(
                            primary_factor, primary_factor or "—"
                        )
                    )
                    main_option_key = str(meta.get("main_option_key") or "")
                    main_option_name = str(meta.get("main_option_name") or name)
                    sub_attributes = str(meta.get("sub_attributes") or "—")
                    main_level = int(meta.get("main_option_level") or 0)
                    prepared.append(
                        {
                            "name": main_option_name + (f" +{main_level}" if main_level else ""),
                            "main_option_level": main_level,
                            "attributes": attributes,
                            "sub_attributes": sub_attributes,
                            "main_option_key": main_option_key,
                            "primary_factor": primary_factor,
                            "class_label": class_label,
                            "uid": uid,
                            "payload": row,
                        }
                    )
                return serial, token, prepared

        try:
            run_worker(
                self.pool,
                work,
                on_result=self._remoldings_ready,
                on_error=lambda error: self._remoldings_failed(serial, token, error),
            )
        except Exception as exc:
            self._remoldings_failed(serial, token, str(exc))

    def _remoldings_ready(self, payload) -> None:
        serial, token, prepared = payload
        if serial != self._remolding_request_serial:
            return
        if self._remolding_loading_token == token:
            self._remolding_loading_token = None

        if tuple(token) != self.repo.state_token():
            if self.kind.tabData(self.kind.currentIndex()) == "remoldings":
                QTimer.singleShot(0, self._refresh_remoldings)
            return

        self._remolding_cache = list(prepared or [])
        self.remolding_groups.set_rows(self._remolding_cache)
        self._remolding_cache_token = token
        self._filters_changed()

    def _remoldings_failed(self, serial, token, error: str) -> None:
        if serial != self._remolding_request_serial or self._remolding_loading_token != token:
            return
        self._remolding_loading_token = None
        if self.page_active and self.kind.tabData(self.kind.currentIndex()) == "remoldings":
            show_error(self, "리몰딩 목록 갱신 실패", error)

    def _export_logger_csv(self) -> None:
        path, _selected_filter = QFileDialog.getSaveFileName(
            self,
            "리몰딩 CSV 저장",
            default_remoldings_csv_name(),
            "CSV (*.csv)",
        )
        if not path:
            return
        try:
            count = export_remoldings_csv(self.repo, path)
        except Exception as exc:
            show_error(self, "리몰딩 CSV 내보내기 실패", str(exc))
            return
        QMessageBox.information(
            self,
            "리몰딩 CSV 내보내기 완료",
            f"리몰딩 {count:,}개를 gfl2logger 호환 형식으로 저장했습니다.",
        )
