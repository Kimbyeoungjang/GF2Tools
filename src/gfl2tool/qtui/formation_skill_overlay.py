from __future__ import annotations

from typing import Any

from PySide6.QtCore import QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QFontMetrics, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..settings import (
    OVERLAY_MAX_FONT_PT,
    OVERLAY_MIN_FONT_PT,
    windows_hotkey_keys,
)
from . import theme
from .app_settings import AppSettings
from .overlay_runtime import (
    AspectRatioSizeGrip,
    hotkey_active,
    load_windows_user32,
    overlay_font_point_size,
    proportional_overlay_scale,
    scaled_overlay_value,
    set_click_through,
)

DISPLAY_TURNS = 7
TURN_CELL_MIN_WIDTH = 34
TURN_CELL_HORIZONTAL_PADDING = 14
MEMBER_NAME_WIDTH = 108
ORDER_BADGE_WIDTH = 26
ROW_SPACING = 6
MIN_UI_SCALE = 0.65
MAX_UI_SCALE = 2.40


class _FormationCycleAppearanceDialog(QDialog):
    """Live size/opacity controls for the formation skill-cycle overlay."""

    def __init__(self, overlay: "FormationSkillCycleOverlayWindow"):
        super().__init__(overlay)
        self.overlay = overlay
        self.setWindowTitle("스킬 사이클 오버레이 표시 조절")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.resize(460, 285)

        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(10)

        intro = QLabel(
            "크기는 오버레이 전체 배율로 조절됩니다. 우측 하단을 직접 끌어서 "
            "크기를 바꿔도 글자와 셀이 같은 비율로 확대·축소됩니다."
        )
        intro.setWordWrap(True)
        intro.setObjectName("Muted")
        root.addWidget(intro)

        self.scale_value = QLabel()
        self.scale_slider = self._slider(
            int(MIN_UI_SCALE * 100),
            int(MAX_UI_SCALE * 100),
            int(round(overlay.ui_scale * 100)),
            self._scale_changed,
        )
        self._add_slider_row(root, "크기", self.scale_slider, self.scale_value)

        self.opacity_value = QLabel()
        self.opacity_slider = self._slider(35, 100, overlay.opacity.value(), self._opacity_changed)
        self._add_slider_row(root, "투명도", self.opacity_slider, self.opacity_value)

        font_row = QHBoxLayout()
        font_row.addWidget(QLabel("최소 글씨"))
        self.minimum_font = QSpinBox()
        self.minimum_font.setRange(OVERLAY_MIN_FONT_PT, OVERLAY_MAX_FONT_PT)
        self.minimum_font.setSuffix(" pt")
        self.minimum_font.setValue(overlay.minimum_font_point_size)
        self.minimum_font.setToolTip("창을 줄여도 제목·T헤더·캐릭터명·스킬 글씨가 이 크기보다 작아지지 않습니다.")
        self.minimum_font.valueChanged.connect(self._minimum_font_changed)
        font_row.addWidget(self.minimum_font)
        font_row.addStretch(1)
        root.addLayout(font_row)

        size_row = QHBoxLayout()
        size_row.addWidget(QLabel("현재 크기"))
        self.pixel_size = QLabel()
        size_row.addWidget(self.pixel_size)
        size_row.addStretch(1)
        reset = QPushButton("기본 크기")
        reset.clicked.connect(self._reset_scale)
        size_row.addWidget(reset)
        root.addLayout(size_row)

        close_row = QHBoxLayout()
        close_row.addStretch(1)
        close = QPushButton("닫기")
        close.clicked.connect(self.accept)
        close_row.addWidget(close)
        root.addLayout(close_row)
        self._sync_labels()

    @staticmethod
    def _slider(minimum: int, maximum: int, value: int, slot) -> QSlider:
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(minimum, maximum)
        slider.setValue(max(minimum, min(maximum, int(value))))
        slider.valueChanged.connect(slot)
        return slider

    @staticmethod
    def _add_slider_row(root: QVBoxLayout, label: str, slider: QSlider, value_label: QLabel) -> None:
        row = QHBoxLayout()
        name = QLabel(label)
        name.setMinimumWidth(58)
        value_label.setMinimumWidth(72)
        row.addWidget(name)
        row.addWidget(slider, 1)
        row.addWidget(value_label)
        root.addLayout(row)

    def _scale_changed(self, value: int) -> None:
        self.overlay.set_ui_scale(value / 100.0, resize_window=True)
        self._sync_labels()

    def _opacity_changed(self, value: int) -> None:
        self.overlay.opacity.setValue(value)
        self._sync_labels()

    def _minimum_font_changed(self, value: int) -> None:
        self.overlay.set_minimum_font_point_size(value, persist=True)
        self._sync_labels()

    def _reset_scale(self) -> None:
        self.scale_slider.setValue(100)
        self.overlay.set_ui_scale(1.0, resize_window=True)
        self._sync_labels()

    def _sync_labels(self) -> None:
        self.scale_value.setText(f"{int(round(self.overlay.ui_scale * 100))}%")
        self.opacity_value.setText(f"{self.overlay.opacity.value()}%")
        self.pixel_size.setText(f"{self.overlay.width()} × {self.overlay.height()} px")


class FormationSkillCycleOverlayWindow(QWidget):
    """Compact, resizable formation overlay showing ordered member skill cycles."""

    stateSaved = Signal(int, object)

    def __init__(
        self,
        *,
        plan_id: int,
        plan_name: str,
        members: list[dict[str, Any]],
        saved_state: dict[str, Any] | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.plan_id = int(plan_id)
        self.plan_name = str(plan_name or f"제대 {plan_id}")
        self.members = [dict(row) for row in members[:6]]
        self.member_actions = self._normalized_member_actions()
        self.visible_turns = self._visible_turn_count()
        self.turn_widths = self._turn_column_widths()
        self.locked = False
        self._drag_origin: QPoint | None = None
        self._window_origin: QPoint | None = None
        self._user32 = load_windows_user32()
        self._key_state = False
        self._settings = AppSettings()
        self._minimum_font_pt = self._settings.formation_cycle_minimum_font_pt()
        self._ui_scale = 1.0
        self._base_width = 320
        self._base_height = 130
        self._scaling_ready = False
        self._applying_scale = False

        self._turn_headers: list[QLabel] = []
        self._order_labels: list[QLabel] = []
        self._name_labels: list[tuple[QLabel, str]] = []
        self._skill_cells: list[list[QLabel]] = []

        self.setWindowTitle("GFL2 제대 스킬 사이클 오버레이")
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setAutoFillBackground(False)
        self.setObjectName("FormationCycleOverlay")
        self._build_ui()
        self._apply_ui_scale(1.0)
        self._fit_to_content()
        self._base_width = max(1, self.width())
        self._base_height = max(1, self.height())
        self._scaling_ready = True
        self.setMinimumSize(
            scaled_overlay_value(self._base_width, MIN_UI_SCALE),
            scaled_overlay_value(self._base_height, MIN_UI_SCALE),
        )
        self._restore_state(saved_state or {})

        QShortcut(QKeySequence("Space"), self, activated=self.toggle_lock)
        self._global_poll = QTimer(self)
        self._global_poll.setInterval(50)
        self._global_poll.timeout.connect(self._poll_toggle_hotkey)
        if self._user32 is not None:
            self._global_poll.start()

    @property
    def ui_scale(self) -> float:
        return float(self._ui_scale)

    @property
    def minimum_font_point_size(self) -> int:
        return int(self._minimum_font_pt)

    @staticmethod
    def _action_text(value: object) -> str:
        return str(value or "").strip()

    def _normalized_member_actions(self) -> list[tuple[str, ...]]:
        """Return one fixed T1..T7 text tuple per visible member."""
        normalized: list[tuple[str, ...]] = []
        for member in self.members:
            raw = member.get("actions")
            values = list(raw)[:DISPLAY_TURNS] if isinstance(raw, (list, tuple)) else []
            values.extend([""] * (DISPLAY_TURNS - len(values)))
            normalized.append(tuple(self._action_text(value) for value in values))
        return normalized

    def _visible_turn_count(self) -> int:
        """Only reserve columns through the last cycle that actually has content."""
        highest = 0
        for actions in self.member_actions:
            for index, action in enumerate(actions, 1):
                if action:
                    highest = max(highest, index)
        return max(1, highest)

    def _turn_column_widths(self) -> list[int]:
        """Size each T column from its longest displayed action plus small breathing room."""
        metrics_font = self.font()
        metrics_font.setPointSizeF(9.0)
        metrics = QFontMetrics(metrics_font)
        widths: list[int] = []
        for turn in range(self.visible_turns):
            samples = [f"T{turn + 1}"]
            samples.extend(actions[turn] or "—" for actions in self.member_actions)
            longest = max(metrics.horizontalAdvance(text) for text in samples)
            widths.append(max(TURN_CELL_MIN_WIDTH, longest + TURN_CELL_HORIZONTAL_PADDING))
        return widths

    def _build_ui(self) -> None:
        self._root_layout = QVBoxLayout(self)
        self._root_layout.setContentsMargins(5, 5, 5, 5)
        self._root_layout.setSpacing(4)

        self._header_layout = QHBoxLayout()
        self.title_panel = QWidget(self)
        self.title_panel.setObjectName("FormationCycleTitlePanel")
        self._title_layout = QVBoxLayout(self.title_panel)
        self._title_layout.setContentsMargins(9, 5, 9, 5)
        self._title_layout.setSpacing(1)
        self.title = QLabel(f"{self.plan_name} · 스킬 사이클")
        self.title.setObjectName("FormationCycleTitle")
        self.subtitle = QLabel("사용 순서대로 위→아래")
        self.subtitle.setObjectName("FormationCycleSubtitle")
        self._title_layout.addWidget(self.title)
        self._title_layout.addWidget(self.subtitle)
        self._header_layout.addWidget(self.title_panel, 1)

        self.appearance_button = QPushButton("⚙ 표시 설정")
        self.appearance_button.setToolTip("크기·투명도를 조절합니다. 창 모서리를 직접 끌어도 내용이 함께 확대됩니다.")
        self.appearance_button.clicked.connect(self._show_appearance_dialog)
        self._header_layout.addWidget(self.appearance_button)

        self.lock_button = QPushButton("🔓")
        self.lock_button.setToolTip("조작 가능 / 클릭 통과 전환")
        self.lock_button.clicked.connect(self.toggle_lock)
        self.close_button = QPushButton("×")
        self.close_button.setToolTip("닫기")
        self.close_button.clicked.connect(self.close)
        self._header_layout.addWidget(self.lock_button)
        self._header_layout.addWidget(self.close_button)
        self._root_layout.addLayout(self._header_layout)

        self.members_panel = QWidget(self)
        self.members_panel.setObjectName("FormationCyclePanel")
        self.members_panel.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._members_layout = QGridLayout(self.members_panel)
        self._members_layout.setContentsMargins(0, 0, 0, 0)
        self._members_layout.setHorizontalSpacing(ROW_SPACING)
        self._members_layout.setVerticalSpacing(4)

        if self.members:
            self._order_header = QWidget(self.members_panel)
            self._name_header = QWidget(self.members_panel)
            self._members_layout.addWidget(self._order_header, 0, 0)
            self._members_layout.addWidget(self._name_header, 0, 1)

            for turn in range(1, self.visible_turns + 1):
                label = QLabel(f"T{turn}")
                label.setObjectName("FormationCycleTurnHeader")
                label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                label.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
                self._turn_headers.append(label)
                self._members_layout.addWidget(label, 0, turn + 1)

            for row_index, (member, actions) in enumerate(zip(self.members, self.member_actions), 1):
                self._add_member_row(row_index, member, actions)
        else:
            self._order_header = None
            self._name_header = None
            empty = QLabel("제대에 편성된 인형이 없습니다.")
            empty.setObjectName("FormationCycleSubtitle")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._members_layout.addWidget(empty, 0, 0)
        self._root_layout.addWidget(self.members_panel, 0, Qt.AlignmentFlag.AlignLeft)

        self.footer_widget = QWidget(self)
        self._footer_layout = QHBoxLayout(self.footer_widget)
        self._footer_layout.setContentsMargins(0, 0, 0, 0)
        hint = QLabel("Space/설정 단축키: 클릭 통과")
        hint.setObjectName("FormationCycleSubtitle")
        self._footer_layout.addWidget(hint, 1)
        self.opacity = QSlider(Qt.Orientation.Horizontal)
        self.opacity.setRange(35, 100)
        self.opacity.setValue(90)
        self.opacity.setToolTip("오버레이 투명도")
        self.opacity.valueChanged.connect(lambda value: self.setWindowOpacity(value / 100.0))
        self._footer_layout.addWidget(self.opacity)
        self.size_grip = AspectRatioSizeGrip(self, target=self)
        self.size_grip.setToolTip("끌어서 크기 조절 · Shift를 누른 채 끌면 현재 비율 유지")
        self._footer_layout.addWidget(self.size_grip)
        self._root_layout.addWidget(self.footer_widget)

    def _add_member_row(
        self,
        row_index: int,
        member: dict[str, Any],
        actions: tuple[str, ...],
    ) -> None:
        order = QLabel(str(row_index))
        order.setObjectName("FormationCycleOrder")
        order.setAlignment(Qt.AlignmentFlag.AlignCenter)
        order.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self._order_labels.append(order)
        self._members_layout.addWidget(order, row_index, 0)

        name = str(member.get("name") or member.get("doll_name") or member.get("doll_id") or f"순서 {row_index}")
        name_label = QLabel(name)
        name_label.setObjectName("FormationCycleName")
        name_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        name_label.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        element = str(member.get("element_type") or "")
        accent = theme.ELEMENT_COLORS.get(element, theme.ACCENT)
        self._name_labels.append((name_label, accent))
        self._members_layout.addWidget(name_label, row_index, 1)

        row_cells: list[QLabel] = []
        for turn in range(self.visible_turns):
            text = actions[turn] or "—"
            cell = QLabel(text)
            cell.setObjectName("FormationCycleCell")
            cell.setAlignment(Qt.AlignmentFlag.AlignCenter)
            cell.setWordWrap(False)
            cell.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            cell.setToolTip(f"{name} · T{turn + 1}\n{text}")
            row_cells.append(cell)
            self._members_layout.addWidget(cell, row_index, turn + 2)
        self._skill_cells.append(row_cells)

    def _fit_to_content(self) -> None:
        """Open at natural content size so partially filled formations leave no blank row."""
        if self.layout() is not None:
            self.layout().activate()
        hint = self.sizeHint()
        self.resize(max(320, hint.width()), max(130, hint.height()))

    def set_minimum_font_point_size(self, point_size: int, *, persist: bool = True) -> None:
        value = max(OVERLAY_MIN_FONT_PT, min(OVERLAY_MAX_FONT_PT, int(point_size)))
        if value == self._minimum_font_pt:
            return
        self._minimum_font_pt = value
        self._apply_ui_scale(self._ui_scale)
        if persist:
            self._settings.set_formation_cycle_minimum_font_pt(value)
            self._settings.sync()

    def set_ui_scale(self, scale: float, *, resize_window: bool) -> None:
        scale = max(MIN_UI_SCALE, min(MAX_UI_SCALE, float(scale)))
        self._apply_ui_scale(scale)
        if resize_window and self._scaling_ready:
            self.resize(
                scaled_overlay_value(self._base_width, scale),
                scaled_overlay_value(self._base_height, scale),
            )

    def _apply_ui_scale(self, scale: float) -> None:
        if self._applying_scale:
            return
        scale = max(MIN_UI_SCALE, min(MAX_UI_SCALE, float(scale)))
        self._applying_scale = True
        try:
            self._ui_scale = scale
            margin = scaled_overlay_value(5, scale)
            self._root_layout.setContentsMargins(margin, margin, margin, margin)
            self._root_layout.setSpacing(scaled_overlay_value(4, scale))
            self._title_layout.setContentsMargins(
                scaled_overlay_value(9, scale),
                scaled_overlay_value(5, scale),
                scaled_overlay_value(9, scale),
                scaled_overlay_value(5, scale),
            )
            self._title_layout.setSpacing(scaled_overlay_value(1, scale))
            self._members_layout.setHorizontalSpacing(scaled_overlay_value(ROW_SPACING, scale))
            self._members_layout.setVerticalSpacing(scaled_overlay_value(4, scale))

            minimum_font_pt = self.minimum_font_point_size
            cell_pt = overlay_font_point_size(9.0, scale, minimum_font_pt)
            name_pt = overlay_font_point_size(9.0, scale, minimum_font_pt)
            button_pt = overlay_font_point_size(9.0, scale, minimum_font_pt)
            cell_font = self.font()
            cell_font.setPointSizeF(cell_pt)
            cell_metrics = QFontMetrics(cell_font)
            name_font = self.font()
            name_font.setPointSizeF(name_pt)
            name_metrics = QFontMetrics(name_font)
            button_font = self.font()
            button_font.setPointSizeF(button_pt)
            button_metrics = QFontMetrics(button_font)
            cell_padding_h = scaled_overlay_value(4, scale)
            cell_padding_v = scaled_overlay_value(2, scale)
            name_padding = scaled_overlay_value(3, scale)

            order_width = max(
                scaled_overlay_value(ORDER_BADGE_WIDTH, scale),
                cell_metrics.height() + scaled_overlay_value(6, scale),
            )
            longest_name_width = max(
                (name_metrics.horizontalAdvance(label.text()) for label, _accent in self._name_labels),
                default=0,
            )
            name_width = max(
                scaled_overlay_value(MEMBER_NAME_WIDTH, scale),
                longest_name_width + name_padding * 2 + scaled_overlay_value(8, scale),
            )
            row_height = max(
                scaled_overlay_value(28, scale),
                cell_metrics.height() + cell_padding_v * 2 + scaled_overlay_value(6, scale),
            )
            header_height = max(
                scaled_overlay_value(22, scale),
                cell_metrics.height() + scaled_overlay_value(6, scale),
            )
            if self._order_header is not None:
                self._order_header.setFixedWidth(order_width)
                self._name_header.setFixedWidth(name_width)
                self._members_layout.setColumnMinimumWidth(0, order_width)
                self._members_layout.setColumnMinimumWidth(1, name_width)

            turn_widths: list[int] = []
            for turn, (header, base_width) in enumerate(zip(self._turn_headers, self.turn_widths)):
                samples = [header.text()]
                samples.extend(actions[turn] or "—" for actions in self.member_actions)
                content_width = max(cell_metrics.horizontalAdvance(text) for text in samples)
                width = max(
                    scaled_overlay_value(base_width, scale),
                    content_width + cell_padding_h * 2 + scaled_overlay_value(6, scale),
                )
                turn_widths.append(width)
                column = turn + 2
                header.setFixedSize(width, header_height)
                self._members_layout.setColumnMinimumWidth(column, width)

            for order in self._order_labels:
                order.setFixedSize(order_width, order_width)
            for name_label, _accent in self._name_labels:
                name_label.setFixedSize(name_width, row_height)
            for row in self._skill_cells:
                for cell, width in zip(row, turn_widths):
                    cell.setFixedSize(width, row_height)

            button_padding_h = scaled_overlay_value(7, scale)
            self.lock_button.setFixedWidth(max(
                scaled_overlay_value(42, scale),
                button_metrics.horizontalAdvance(self.lock_button.text()) + button_padding_h * 2 + 6,
            ))
            self.close_button.setFixedWidth(max(
                scaled_overlay_value(36, scale),
                button_metrics.horizontalAdvance(self.close_button.text()) + button_padding_h * 2 + 6,
            ))
            self.opacity.setFixedWidth(scaled_overlay_value(110, scale))
            grip = scaled_overlay_value(24, scale, minimum=18)
            self.size_grip.setFixedSize(grip, grip)
            self._apply_style()
            self.members_panel.updateGeometry()
            self.updateGeometry()
        finally:
            self._applying_scale = False

    def _apply_style(self) -> None:
        scale = self._ui_scale
        minimum_font_pt = self.minimum_font_point_size
        title_pt = overlay_font_point_size(14.0, scale, minimum_font_pt)
        subtitle_pt = overlay_font_point_size(9.0, scale, minimum_font_pt)
        cell_pt = overlay_font_point_size(9.0, scale, minimum_font_pt)
        button_pt = overlay_font_point_size(9.0, scale, minimum_font_pt)
        radius = scaled_overlay_value(5, scale)
        padding_v = scaled_overlay_value(2, scale)
        padding_h = scaled_overlay_value(4, scale)
        button_padding_v = scaled_overlay_value(3, scale)
        button_padding_h = scaled_overlay_value(7, scale)
        self.setStyleSheet(
            "QWidget#FormationCycleOverlay {background:transparent;border:none;}"
            f"QWidget#FormationCycleTitlePanel {{background:{theme.PANEL};border:1px solid {theme.BORDER};border-radius:{scaled_overlay_value(7, scale)}px;}}"
            f"QLabel#FormationCycleTitle {{background:transparent;color:{theme.ACCENT};font-size:{title_pt:.2f}pt;font-weight:800;}}"
            f"QLabel#FormationCycleSubtitle {{color:{theme.MUTED};font-size:{subtitle_pt:.2f}pt;}}"
            "QWidget#FormationCyclePanel {background:transparent;border:none;}"
            f"QLabel#FormationCycleOrder {{background:{theme.SELECT};color:{theme.ACCENT};font-size:{cell_pt:.2f}pt;font-weight:900;border:1px solid {theme.BORDER};border-radius:{scaled_overlay_value(13, scale)}px;}}"
            f"QLabel#FormationCycleTurnHeader {{background:{theme.PANEL_ALT};color:{theme.ACCENT};border:1px solid {theme.BORDER};border-radius:{radius}px;font-size:{cell_pt:.2f}pt;font-weight:900;}}"
            f"QLabel#FormationCycleCell {{background:{theme.PANEL_ALT};color:{theme.TEXT};border:1px solid {theme.BORDER};border-radius:{radius}px;padding:{padding_v}px {padding_h}px;font-size:{cell_pt:.2f}pt;}}"
            f"QPushButton {{background:{theme.BUTTON_BASE};color:{theme.TEXT};border:1px solid {theme.BUTTON_BORDER};border-radius:{radius}px;padding:{button_padding_v}px {button_padding_h}px;font-size:{button_pt:.2f}pt;font-weight:700;}}"
            f"QPushButton:hover {{background:{theme.BUTTON_HOVER};}}"
            f"QPushButton:pressed {{background:{theme.BUTTON_PRESSED};}}"
        )
        name_pt = overlay_font_point_size(9.0, scale, minimum_font_pt)
        name_padding = scaled_overlay_value(3, scale)
        name_radius = scaled_overlay_value(6, scale)
        for name_label, accent in self._name_labels:
            name_label.setStyleSheet(
                f"background:{theme.PANEL};color:{accent};font-size:{name_pt:.2f}pt;font-weight:800;"
                f"border:1px solid {accent};border-radius:{name_radius}px;padding:{name_padding}px;"
            )

    def _restore_state(self, state: dict[str, Any]) -> None:
        try:
            if state.get("x") is not None and state.get("y") is not None:
                self.move(int(state["x"]), int(state["y"]))
            if state.get("opacity") is not None:
                self.opacity.setValue(max(35, min(100, int(state["opacity"]))))
            scale_percent = int(state.get("scale", 100))
            self.set_ui_scale(scale_percent / 100.0, resize_window=True)
        except (TypeError, ValueError):
            self.set_ui_scale(1.0, resize_window=True)

    def _show_appearance_dialog(self) -> None:
        if self.locked:
            self.toggle_lock()
        _FormationCycleAppearanceDialog(self).exec()

    def toggle_lock(self) -> None:
        self.locked = not self.locked
        self.lock_button.setText("🔒" if self.locked else "🔓")
        self.lock_button.setToolTip("클릭 통과 중" if self.locked else "조작 가능 / 클릭 통과 전환")
        self.appearance_button.setVisible(not self.locked)
        self.close_button.setVisible(not self.locked)
        self.opacity.setVisible(not self.locked)
        self.size_grip.setVisible(not self.locked)
        self._set_click_through(self.locked)

    def _set_click_through(self, enabled: bool) -> None:
        set_click_through(self, self._user32, enabled)

    def _poll_toggle_hotkey(self) -> None:
        if self._user32 is None:
            self._global_poll.stop()
            return
        try:
            sequence = self._settings.overlay_hotkeys().toggle_lock
            try:
                keys = windows_hotkey_keys(sequence)
            except ValueError:
                keys = windows_hotkey_keys(AppSettings.DEFAULT_HOTKEYS.toggle_lock)
            active = hotkey_active(self._user32, keys)
            if active and not self._key_state:
                self.toggle_lock()
            self._key_state = active
        except (AttributeError, OSError, TypeError, ValueError):
            self._global_poll.stop()

    def mousePressEvent(self, event):  # noqa: N802
        if self.locked or event.button() != Qt.MouseButton.LeftButton:
            return super().mousePressEvent(event)
        self._drag_origin = event.globalPosition().toPoint()
        self._window_origin = self.pos()

    def mouseMoveEvent(self, event):  # noqa: N802
        if self.locked or self._drag_origin is None or self._window_origin is None:
            return super().mouseMoveEvent(event)
        self.move(self._window_origin + (event.globalPosition().toPoint() - self._drag_origin))

    def mouseReleaseEvent(self, event):  # noqa: N802
        self._drag_origin = None
        self._window_origin = None
        return super().mouseReleaseEvent(event)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if not self._scaling_ready or self._applying_scale:
            return
        scale = proportional_overlay_scale(
            self.width(),
            self.height(),
            self._base_width,
            self._base_height,
            minimum=MIN_UI_SCALE,
            maximum=MAX_UI_SCALE,
        )
        if abs(scale - self._ui_scale) >= 0.01:
            self._apply_ui_scale(scale)

    def _state(self) -> dict[str, int]:
        return {
            "x": int(self.x()),
            "y": int(self.y()),
            "width": int(self.width()),
            "height": int(self.height()),
            "opacity": int(self.opacity.value()),
            "scale": int(round(self._ui_scale * 100)),
        }

    def closeEvent(self, event: QCloseEvent):  # noqa: N802
        self._global_poll.stop()
        if self.locked:
            self._set_click_through(False)
        self.stateSaved.emit(self.plan_id, self._state())
        super().closeEvent(event)
