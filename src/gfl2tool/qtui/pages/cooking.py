from __future__ import annotations

from PySide6.QtCore import QRect, QSize, Qt
from PySide6.QtGui import QIcon, QPalette
from ...services.remote_assets import entity_icon_path
from ..asset_icons import AssetComboBox, ICON_PATH_ROLE, StableIconRows
from PySide6.QtWidgets import QApplication, QStyle, QStyleOptionViewItem
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import (
    QProgressBar,
    QComboBox,
    QGridLayout,
    QHeaderView,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
)

from ...cooking import (
    LEVEL_STAGE_CAPACITY,
    cooking_progress_from_state,
    exact_completion_options,
    ingredient_requirements,
    load_permanent_dishes,
)
from ...services.account_v35 import read_saved_v35
from ...services.calculator_account_state import allowed_food_effects, food_state, ingredient_stock, possible_cook_count, INGREDIENT_IDS, PERMANENT_DISH_ITEMS
from ..data import OwnedDollCatalog
from ..dialogs.doll_picker import DollPickerDialog
from ..images import shared_portrait_loader
from ..widgets import MetricCard, configure_table_view, page_layout, section_panel
from .base import DeferredRefreshPage


class DishRows(StableIconRows):
    """Keep the name and effect in separate lines in the food popup."""
    def paint(self, painter, option, index):
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        name, effect = opt.text, str(index.data(Qt.ItemDataRole.ToolTipRole) or '')
        # DecorationRole is authoritative even if the style strips its icon.
        decoration = index.data(Qt.ItemDataRole.DecorationRole)
        icon = decoration if isinstance(decoration, QIcon) else opt.icon
        opt.text = ''
        opt.icon = QIcon()
        style = opt.widget.style() if opt.widget else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, opt.widget)
        rect = option.rect.adjusted(8, 3, -8, -3)
        icon_rect = QRect(rect.left(), rect.center().y()-self.edge//2, self.edge, self.edge)
        icon.paint(painter, icon_rect)
        text_rect = rect.adjusted(self.edge + 10, 0, 0, 0)
        h = text_rect.height() // 2
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        painter.save()
        painter.setClipRect(option.rect)
        role = QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text
        painter.setPen(opt.palette.color(role))
        font = opt.font
        font.setBold(True)
        painter.setFont(font)
        painter.drawText(QRect(text_rect.x(), text_rect.y(), text_rect.width(), h),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         QFontMetrics(font).elidedText(name, Qt.TextElideMode.ElideRight, text_rect.width()))
        font.setBold(False)
        painter.setFont(font)
        painter.drawText(QRect(text_rect.x(), text_rect.y()+h, text_rect.width(), text_rect.height()-h),
                         Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                         QFontMetrics(font).elidedText('효과: '+effect, Qt.TextElideMode.ElideRight, text_rect.width()))
        painter.restore()

    def sizeHint(self, option, index):
        size = super().sizeHint(option, index)
        size.setHeight(max(size.height(), 2 * QFontMetrics(option.font).height() + 12))
        return size


class CookingPage(DeferredRefreshPage):
    def __init__(self, repo, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.dishes = load_permanent_dishes()
        self.catalog = OwnedDollCatalog(repo)
        self.portraits = shared_portrait_loader(self)
        self._selected_doll = None
        self._portrait_path = None
        self.portraits.imageReady.connect(self._portrait_ready)
        self.portraits.imageReady.connect(self._ingredient_ready)
        self._session = None
        self._stock = ingredient_stock(None)
        self._account_token = None
        self._food_context = None
        self._observed_food = None
        self._count_policy = "safe"

        root = page_layout(self, "활동층 요리 계산기")
        formula = QLabel("Lv.1 10 · Lv.2 누적 25 · Lv.3 누적 50 · 일반 성공 +4 · 대성공 +5")
        formula.setObjectName("Muted")
        root.addWidget(formula)

        self.account_status = QLabel('인형 선택 시 CSV의 현재 포만감과 재료 재고를 불러옵니다.')
        self.account_status.setWordWrap(True)
        root.addWidget(self.account_status)
        root.addWidget(self._build_recipe_panel())
        root.addWidget(self._build_progress_panel())
        root.addWidget(self._build_ingredient_panel(), 1)

        self.dish.currentIndexChanged.connect(self._reload_recipes)
        self.recipe.currentIndexChanged.connect(self._recalculate)
        self.cook_count.valueChanged.connect(self._manual_count_changed)
        self.character_count.valueChanged.connect(self._recalculate)
        self.current_level.currentIndexChanged.connect(self._level_changed)
        self.current_fullness.valueChanged.connect(self._recalculate)
        self.normal.valueChanged.connect(self._recalculate)
        self.great.valueChanged.connect(self._recalculate)
        self.use_minimum.clicked.connect(self._apply_minimum_count)
        self.use_safe.clicked.connect(self._apply_safe_count)
        self._reload_dishes()
        self._level_changed()

    def _build_recipe_panel(self):
        panel, layout = section_panel("인형 영구 스탯 요리")
        doll_row = QHBoxLayout()
        self.doll_pick = QPushButton('인형 선택')
        self.doll_pick.clicked.connect(self._pick_doll)
        self.manual_doll = QPushButton('직접 입력')
        self.manual_doll.clicked.connect(self._manual_mode)
        self.portrait = QLabel('인형')
        self.portrait.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.portrait.setFixedSize(76, 76)
        doll_row.addWidget(self.portrait)
        self.doll_pick.setMinimumHeight(40)
        doll_row.addWidget(self.doll_pick)
        doll_row.addWidget(self.manual_doll)
        doll_row.addStretch(1)
        layout.addLayout(doll_row)
        select_row = QHBoxLayout()
        self.dish = AssetComboBox(self.portraits, edge=40, preload_all=True)
        self.dish.setMinimumWidth(280)
        self.dish.view().setItemDelegate(DishRows(self.dish.view(), 40))
        self.recipe = QComboBox()
        select_row.addWidget(QLabel("음식"))
        select_row.addWidget(self.dish, 1)
        select_row.addSpacing(8)
        select_row.addWidget(QLabel("레시피"))
        select_row.addWidget(self.recipe, 2)
        layout.addLayout(select_row)
        self.dish_effect = QLabel("")
        self.dish_effect.setObjectName("SectionTitle")
        self.dish_effect.setWordWrap(True)
        layout.addWidget(self.dish_effect)

        count_row = QHBoxLayout()
        self.character_count = QSpinBox()
        self.character_count.setRange(1, 100)
        self.character_count.setValue(1)
        self.character_count.setSuffix("명")
        self.character_count.setToolTip("같은 조건으로 요리를 먹일 인형 수입니다. 필요 재료와 전체 조리 횟수에 반영됩니다.")
        self.cook_count = QSpinBox()
        self.cook_count.setRange(0, 9999)
        self.cook_count.setValue(13)
        self.cook_count.setToolTip("앞으로 추가 조리할 횟수입니다. 최소/안전 적용 시 성공 횟수에 따라 자동 갱신됩니다.")
        self.use_minimum = QPushButton("최소 횟수 적용")
        self.use_safe = QPushButton("안전 횟수 적용")
        count_row.addWidget(QLabel("먹일 인형 수"))
        count_row.addWidget(self.character_count)
        count_row.addSpacing(12)
        count_row.addWidget(QLabel("인형 1명당 추가 조리 횟수"))
        count_row.addWidget(self.cook_count)
        count_row.addWidget(self.use_minimum)
        count_row.addWidget(self.use_safe)
        count_row.addStretch(1)
        layout.addLayout(count_row)
        return panel

    def _build_progress_panel(self):
        panel, layout = section_panel("현재 포만감")

        current_row = QHBoxLayout()
        self.current_level = QComboBox()
        for level in range(4):
            self.current_level.addItem(f"Lv.{level}", level)
        self.current_fullness = QSpinBox()
        self.current_fullness.setRange(0, LEVEL_STAGE_CAPACITY[0])
        current_row.addWidget(QLabel("현재 단계"))
        current_row.addWidget(self.current_level)
        current_row.addSpacing(12)
        current_row.addWidget(QLabel("현재 단계 포만감"))
        current_row.addWidget(self.current_fullness)
        current_row.addStretch(1)
        layout.addLayout(current_row)

        result_row = QHBoxLayout()
        result_row.addWidget(QLabel("1명 기준 성공 횟수"))
        self.normal = QSpinBox()
        self.normal.setRange(0, 9999)
        self.great = QSpinBox()
        self.great.setRange(0, 9999)
        for box, label in ((self.normal, '일반 성공 +1'), (self.great, '대성공 +1')):
            box.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)
            box.setMinimumWidth(68)
            button = QPushButton(label)
            button.setMinimumHeight(38)
            button.clicked.connect(lambda _checked=False, field=box: field.setValue(field.value() + 1))
            result_row.addWidget(button)
            result_row.addWidget(box)
        reset = QPushButton('횟수 초기화')
        reset.clicked.connect(lambda: (self.normal.setValue(0), self.great.setValue(0)))
        result_row.addWidget(reset)
        result_row.addStretch(1)
        layout.addLayout(result_row)

        metrics = QGridLayout()
        self.points = MetricCard("누적 포만감", "0 / 50")
        self.level = MetricCard("현재 단계", "Lv.0")
        self.next_level = MetricCard("다음 단계까지", "10")
        self.more = MetricCard("Lv.3까지 추가 요리", "1명 기준 10~13회")
        for index, card in enumerate((self.points, self.level, self.next_level, self.more)):
            metrics.addWidget(card, 0, index)
        layout.addLayout(metrics)

        self.fullness_bar = QProgressBar()
        self.fullness_bar.setRange(0, 50)
        self.fullness_bar.setFormat('%v / %m')
        layout.addWidget(self.fullness_bar)
        self.completion = QLabel("")
        self.completion.setObjectName("Muted")
        self.completion.setWordWrap(True)
        layout.addWidget(self.completion)
        return panel

    def _build_ingredient_panel(self):
        panel, layout = section_panel("필요 재료")
        self.ingredient_status = QLabel('')
        self.ingredient_status.setWordWrap(True)
        self.ingredient_status.setToolTip("CSV 시점의 재료 재고와 추가 조리 계획을 비교합니다. 성공 횟수 입력으로 재고를 차감하지 않습니다. 조리 후 최신 CSV로 갱신하세요.")
        layout.addWidget(self.ingredient_status)
        self.ingredients = QTableWidget(0, 4)
        self.ingredients.setIconSize(QSize(36, 36))
        self.ingredients.verticalHeader().setDefaultSectionSize(44)
        self.ingredients.setHorizontalHeaderLabels(["재료", "필요 개수", "CSV 시점 재고", "부족 개수"])
        configure_table_view(self.ingredients, sorting=False, stretch_column=0)
        self.ingredients.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        header = self.ingredients.horizontalHeader()
        for column in (1, 2, 3):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.ResizeToContents)
        layout.addWidget(self.ingredients)
        return panel

    def invalidate_cache(self) -> None:
        self._account_token = None
        super().invalidate_cache()

    def refresh(self) -> None:
        token = self.repo.state_token()
        if token != self._account_token:
            try:
                self._session = read_saved_v35(self.repo)
            except (ValueError, OSError, KeyError, TypeError):
                self._session = None
            self._stock = ingredient_stock(self._session)
            self._account_token = token
            self._load_food_state()
        for i in range(self.dish.count()):
            effect = self.dish.itemData(i).get("effect")
            item_id = PERMANENT_DISH_ITEMS.get(effect, (None, ""))[0]
            path = entity_icon_path(self.repo.path.parent, "item", item_id)
            self.dish.setItemIcon(i, QIcon())
            self.dish.setItemData(i, str(path or ""), ICON_PATH_ROLE)
        self.dish.refresh_icons()
        self._recalculate()

    def _pick_doll(self) -> None:
        dialog = DollPickerDialog(self.repo, self.catalog, self.portraits,
                                  selected_id=self._selected_doll, parent=self)
        if dialog.exec() != dialog.DialogCode.Accepted or not dialog.result_entries:
            return
        entry = dialog.result_entries[0]
        self._selected_doll = int(entry['doll_id'])
        self.doll_pick.setText(str(entry['name']))
        self._portrait_path = entry.get('portrait_path')
        self.portrait.clear()
        self.portrait.setText(str(entry['name']))
        self._portrait_ready(str(self._portrait_path), None)
        self.character_count.setValue(1)
        self.character_count.setEnabled(False)
        self._reload_dishes()

    def _portrait_ready(self, path, _image):
        if self._portrait_path and path == str(self._portrait_path):
            pix = self.portraits.pixmap(path, QSize(76, 76))
            if pix is not None:
                self.portrait.setPixmap(pix)

    def _manual_mode(self) -> None:
        self._selected_doll = None
        self.doll_pick.setText('인형 선택')
        self._portrait_path = None
        self.portrait.clear()
        self.portrait.setText('인형')
        self._reload_dishes()
        self.character_count.setEnabled(True)
        self.current_level.setEnabled(True)
        self._level_changed()

    def _load_food_state(self) -> None:
        effect = self._current_dish().get('effect')
        context = (self._selected_doll, effect)
        state = food_state(self._session, self._selected_doll, effect) if self._selected_doll is not None else None
        # An unrelated DB write or reopening the page must not discard an
        # in-progress cooking session. A different doll/dish or changed observed
        # fullness must never inherit another session's successes.
        changed = context != self._food_context or state != self._observed_food
        self._food_context, self._observed_food = context, state
        if changed:
            fields = (self.normal, self.great, self.current_level, self.current_fullness)
            previous = [field.blockSignals(True) for field in fields]
            try:
                self.normal.setValue(0)
                self.great.setValue(0)
                level = state['level'] if state else 0
                self.current_level.setCurrentIndex(level)
                capacity = LEVEL_STAGE_CAPACITY[level]
                self.current_fullness.setRange(0, capacity)
                self.current_fullness.setSuffix(f" / {capacity}" if capacity else "")
                self.current_fullness.setEnabled(level < 3)
                self.current_fullness.setValue(state['progress'] if state else 0)
            finally:
                for field, blocked in zip(fields, previous):
                    field.blockSignals(blocked)
            self._count_policy = "safe"
        if self._selected_doll is None:
            self.account_status.setText('직접 입력 · CSV 재료 재고는 유지됩니다. 여러 인형은 같은 포만감과 성공 횟수로 계산합니다.')
        elif state is None:
            self.account_status.setText('선택 음식의 포만감이 CSV에 없거나 확인되지 않았습니다. 현재 단계와 포만감을 직접 입력하세요. 표시된 0은 수집값이 아닙니다.')
        else:
            self.account_status.setText(f"CSV 누적 포만감 {state['xp']} / 50 · 실제 조리 성공 횟수는 저장되지 않습니다.")
        self._recalculate()

    def _current_dish(self) -> dict:
        value = self.dish.currentData()
        return dict(value) if isinstance(value, dict) else {}

    def _reload_dishes(self) -> None:
        current = self._current_dish().get("effect")
        allowed = allowed_food_effects(self._selected_doll) if self._selected_doll is not None else None
        self.dish.blockSignals(True)
        self.dish.clear()
        for row in sorted(self.dishes, key=lambda row: PERMANENT_DISH_ITEMS.get(str(row.get("effect") or ""), (None, str(row.get("effect") or "")))[1]):
            if allowed is not None and row.get("effect") not in allowed:
                continue
            effect = str(row.get("effect") or "")
            item_id, name = PERMANENT_DISH_ITEMS.get(effect, (None, effect or "스탯 요리"))
            path = entity_icon_path(self.repo.path.parent, "item", item_id)
            self.dish.add_asset(name, row, path)
            self.dish.setItemData(self.dish.count() - 1, effect, Qt.ItemDataRole.ToolTipRole)
        index = next((i for i in range(self.dish.count()) if self.dish.itemData(i).get("effect") == current), -1)
        self.dish.setCurrentIndex(index if index >= 0 else 0)
        self.dish.blockSignals(False)
        self.dish.refresh_icons()
        self._reload_recipes()

    def _reload_recipes(self) -> None:
        row = self._current_dish()
        self.dish_effect.setText(f"음식 효과  |  {row.get('effect') or '—'}")
        recipes = list(row.get("recipes") or [])
        best = int(row.get("recommended_recipe_index") or 0)
        self.recipe.blockSignals(True)
        self.recipe.clear()
        for index, recipe in enumerate(recipes):
            ingredients = [str(value) for value in recipe.get("ingredients") or []]
            marker = "추천 · " if index == best else ""
            self.recipe.addItem(marker + " + ".join(ingredients), recipe)
        if recipes:
            self.recipe.setCurrentIndex(max(0, min(best, len(recipes) - 1)))
        self.recipe.blockSignals(False)
        self._load_food_state()
        self._recalculate()

    def _level_changed(self) -> None:
        level = int(self.current_level.currentData() or 0)
        capacity = LEVEL_STAGE_CAPACITY[level]
        current = self.current_fullness.value()
        self.current_fullness.blockSignals(True)
        self.current_fullness.setRange(0, capacity)
        self.current_fullness.setValue(min(current, capacity))
        self.current_fullness.setSuffix(f" / {capacity}" if capacity else "")
        self.current_fullness.setEnabled(level < 3)
        self.current_fullness.blockSignals(False)
        self._recalculate()

    def _progress(self):
        return cooking_progress_from_state(
            int(self.current_level.currentData() or 0),
            self.current_fullness.value(),
            self.normal.value(),
            self.great.value(),
        )

    def _manual_count_changed(self, *_args) -> None:
        self._count_policy = "manual"
        self._recalculate()

    def _apply_minimum_count(self) -> None:
        self._count_policy = "minimum"
        self._recalculate()

    def _apply_safe_count(self) -> None:
        self._count_policy = "safe"
        self._recalculate()

    def _update_planned_count(self, progress) -> None:
        if self._count_policy == "manual":
            return
        value = progress.min_more if self._count_policy == "minimum" else progress.max_more
        previous = self.cook_count.blockSignals(True)
        try:
            self.cook_count.setValue(value)
        finally:
            self.cook_count.blockSignals(previous)

    def _recalculate(self) -> None:
        progress = self._progress()
        self._update_planned_count(progress)
        self.points.value.setText(f"{progress.points} / 50")
        self.fullness_bar.setValue(progress.points)
        self.level.value.setText(f"Lv.{progress.level}")
        if progress.next_threshold is None:
            self.next_level.value.setText("완료")
        else:
            self.next_level.value.setText(f"{progress.remaining_to_next} 포인트")
        count = max(1, int(self.character_count.value()))
        if not progress.remaining_total:
            self.more.value.setText("완료")
        elif count == 1:
            self.more.value.setText(f"1명 기준 {progress.min_more}~{progress.max_more}회")
        else:
            self.more.value.setText(
                f"1명 {progress.min_more}~{progress.max_more}회 · 총 {progress.min_more * count}~{progress.max_more * count}회"
            )

        options = exact_completion_options(progress.remaining_total)
        if progress.remaining_total:
            examples = [
                f"대성공 {great} + 일반 {normal}" + (f" (초과 {excess})" if excess else "")
                for great, normal, excess in options[:3]
            ]
            total_min = progress.min_more * count
            total_max = progress.max_more * count
            total_text = (
                f" · {count}명 전체 기준 최소 {total_min}회 / 안전 {total_max}회" if count > 1 else ""
            )
            self.completion.setText(
                f"1명 기준 Lv.3까지 {progress.remaining_total}포인트 남음 · 최소 {progress.min_more}회(전부 대성공) / "
                f"안전 {progress.max_more}회(전부 일반 성공){total_text} · 예: " + " / ".join(examples)
            )
        else:
            self.completion.setText("Lv.3 포만감 50을 모두 채웠습니다. 추가 조리를 중단하세요.")

        recipe = self.recipe.currentData()
        ingredients = list(recipe.get("ingredients") or []) if isinstance(recipe, dict) else []
        totals = ingredient_requirements(ingredients, self.cook_count.value() * max(1, int(self.character_count.value())))
        possible = possible_cook_count(ingredients, self._stock)
        required = self.cook_count.value() * count
        if not ingredients:
            self.ingredient_status.setText('선택한 레시피가 없습니다.')
        elif required == 0:
            self.ingredient_status.setText('추가 조리 계획 없음 · 필요한 재료 0개')
        elif possible is None:
            self.ingredient_status.setText('재고 확인 불가 · CSV의 재료 관측값이 필요합니다.')
        else:
            status = '재료 충분' if possible >= required else '재료 부족'
            self.ingredient_status.setText(f'{status} · CSV 시점 재고 기준 {possible:,}회 조리 가능 / 추가 계획 {required:,}회')
        names = list(dict.fromkeys(ingredients))
        self.ingredients.setRowCount(len(names))
        for row_index, name in enumerate(names):
            amount = totals.get(name, 0)
            stock = self._stock.get(name)
            values = (name, f'{amount:,}', '미수집' if stock is None else f'{stock:,}',
                      '—' if stock is None else f'{max(0, amount-stock):,}')
            for column, value in enumerate(values):
                self.ingredients.setItem(row_index, column, QTableWidgetItem(value))
            cell = self.ingredients.item(row_index, 0)
            path = entity_icon_path(self.repo.path.parent, "item", INGREDIENT_IDS.get(name))
            cell.setData(ICON_PATH_ROLE, str(path or ""))
            pix = self.portraits.pixmap(path, self.ingredients.iconSize()) if path else None
            if pix is not None:
                cell.setIcon(QIcon(pix))

    def _ingredient_ready(self, path, _image):
        for i in range(self.ingredients.rowCount()):
            cell = self.ingredients.item(i, 0)
            if cell and cell.data(ICON_PATH_ROLE) == path:
                pix = self.portraits.pixmap(path, self.ingredients.iconSize())
                if pix is not None:
                    cell.setIcon(QIcon(pix))
