from __future__ import annotations

from typing import Any

from PySide6.QtCore import QPoint, QSignalBlocker, Qt, QTimer, Signal
from PySide6.QtGui import QCloseEvent, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from ..settings import (
    OVERLAY_MAX_FONT_PT,
    OVERLAY_MIN_FONT_PT,
    OverlayAppearance,
    windows_hotkey_keys,
)
from ..tactics import Tactic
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
from .dialogs.tactic_visuals import TacticVisualSettingsDialog
from .tactic_widgets import TacticGridWidget
from .widgets import dialog_layout


class _OverlayAppearanceDialog(QDialog):
    """Live overlay size and five-group tactic color controls."""

    def __init__(self, overlay: "TacticOverlayWindow"):
        super().__init__(overlay)
        self.overlay = overlay
        self.setWindowTitle("오버레이 표시 조절")
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, True)
        self.resize(500, 330)
        root = dialog_layout(self)

        intro = QLabel(
            "오버레이를 보면서 크기와 투명도를 바로 조절할 수 있습니다. "
            "색상 설정은 별도 창에서 현재 적용 색을 확인하며 변경할 수 있습니다."
        )
        intro.setWordWrap(True)
        intro.setObjectName("Muted")
        root.addWidget(intro)

        self.width_value = QLabel()
        self.width_slider = self._slider(420, 1400, overlay.width(), self._width_changed)
        self._add_slider_row(root, "너비", self.width_slider, self.width_value)

        self.height_value = QLabel()
        self.height_slider = self._slider(520, 1600, overlay.height(), self._height_changed)
        self._add_slider_row(root, "높이", self.height_slider, self.height_value)

        self.opacity_value = QLabel()
        self.opacity_slider = self._slider(25, 100, overlay.opacity_slider.value(), self._opacity_changed)
        self._add_slider_row(root, "투명도", self.opacity_slider, self.opacity_value)

        font_row = QHBoxLayout()
        font_row.addWidget(QLabel("최소 글씨"))
        self.minimum_font = QSpinBox()
        self.minimum_font.setRange(OVERLAY_MIN_FONT_PT, OVERLAY_MAX_FONT_PT)
        self.minimum_font.setSuffix(" pt")
        self.minimum_font.setValue(overlay.minimum_font_point_size)
        self.minimum_font.setToolTip("창을 줄여도 오버레이 글씨가 이 크기보다 작아지지 않습니다.")
        self.minimum_font.valueChanged.connect(self._minimum_font_changed)
        font_row.addWidget(self.minimum_font)
        font_row.addStretch(1)
        root.addLayout(font_row)

        size_row = QHBoxLayout()
        size_row.addWidget(QLabel("크기"))
        reset_size = QPushButton("기본 크기")
        reset_size.clicked.connect(self._reset_size)
        size_row.addWidget(reset_size)
        size_row.addStretch(1)
        root.addLayout(size_row)

        color_row = QHBoxLayout()
        color_row.addWidget(QLabel("색상"))
        colors = QPushButton("색상 설정 새 창에서 열기")
        colors.setObjectName("AccentButton")
        colors.clicked.connect(self._open_tactic_colors)
        color_row.addWidget(colors)
        color_row.addStretch(1)
        root.addLayout(color_row)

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
    def _add_slider_row(root, label: str, slider: QSlider, value_label: QLabel) -> None:
        row = QHBoxLayout()
        name = QLabel(label)
        name.setMinimumWidth(52)
        value_label.setMinimumWidth(70)
        row.addWidget(name)
        row.addWidget(slider, 1)
        row.addWidget(value_label)
        root.addLayout(row)

    def _width_changed(self, value: int) -> None:
        self.overlay.resize(value, self.overlay.height())
        self.overlay._schedule_appearance_persist()
        self._sync_labels()

    def _height_changed(self, value: int) -> None:
        self.overlay.resize(self.overlay.width(), value)
        self.overlay._schedule_appearance_persist()
        self._sync_labels()

    def _opacity_changed(self, value: int) -> None:
        self.overlay.opacity_slider.setValue(value)
        self._sync_labels()

    def _minimum_font_changed(self, value: int) -> None:
        self.overlay.set_minimum_font_point_size(value, persist=True)

    def _reset_size(self) -> None:
        defaults = OverlayAppearance()
        self.overlay.reset_to_default_size()
        width_blocker = QSignalBlocker(self.width_slider)
        height_blocker = QSignalBlocker(self.height_slider)
        self.width_slider.setValue(defaults.width)
        self.height_slider.setValue(defaults.height)
        del width_blocker, height_blocker
        self._sync_labels()

    def _open_tactic_colors(self) -> None:
        TacticVisualSettingsDialog(
            self.overlay._settings,
            on_changed=self.overlay.grid.refresh_theme,
            parent=self,
        ).exec()

    def _sync_labels(self) -> None:
        self.width_value.setText(f"{self.overlay.width()} px")
        self.height_value.setText(f"{self.overlay.height()} px")
        self.opacity_value.setText(f"{self.overlay.opacity_slider.value()}%")


class TacticOverlayWindow(QWidget):
    stateSaved = Signal(str, object)

    def __init__(
        self,
        tactic: Tactic,
        *,
        start_index: int = 0,
        saved_state: dict[str, Any] | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.tactic = Tactic.from_dict(tactic.to_dict(include_id=True), preserve_id=True)
        self.index = max(0, min(int(start_index), len(self.tactic.steps) - 1))
        self.locked = False
        self._drag_origin: QPoint | None = None
        self._window_origin: QPoint | None = None
        self._key_state: dict[str, bool] = {}
        self._global_hotkeys: dict[str, tuple[tuple[int, ...], object]] = {}
        self._user32 = load_windows_user32()
        self._settings = AppSettings()
        self._appearance = self._settings.overlay_appearance()
        self._ui_scale = 1.0
        self._base_width = OverlayAppearance().width
        self._base_height = OverlayAppearance().height
        self._applying_scale = False
        self._size_persist_timer = QTimer(self)
        self._size_persist_timer.setSingleShot(True)
        self._size_persist_timer.setInterval(180)
        self._size_persist_timer.timeout.connect(self._persist_appearance_size)
        self.setWindowTitle("GFL2 택틱 오버레이")
        self.setWindowFlags(
            Qt.WindowType.Tool
            | Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setObjectName("TacticOverlay")
        self._build_ui()
        self._restore_state(saved_state or {})
        self.apply_runtime_settings()
        self._global_poll = QTimer(self)
        self._global_poll.setInterval(50)
        self._global_poll.timeout.connect(self._poll_global_hotkeys)
        if self._user32 is not None:
            self._global_poll.start()
        self._refresh()

    @property
    def minimum_font_point_size(self) -> int:
        return int(self._appearance.minimum_font_pt)

    def _build_ui(self) -> None:
        self._root_layout = QVBoxLayout(self)
        self._root_layout.setContentsMargins(8, 8, 8, 8)
        self._root_layout.setSpacing(6)

        self._title_row = QHBoxLayout()
        self.title_label = QLabel()
        self.title_label.setObjectName("OverlayTitle")
        self._title_row.addWidget(self.title_label, 1)
        self.appearance_button = QPushButton("⚙ 표시 설정")
        self.appearance_button.setToolTip("오버레이가 떠 있는 상태에서 크기·투명도를 조절하고 색상 설정 창을 엽니다.")
        self.appearance_button.clicked.connect(self._show_appearance_dialog)
        self._title_row.addWidget(self.appearance_button)
        self._root_layout.addLayout(self._title_row)

        self.grid = TacticGridWidget(self.tactic, editable=False)
        self.grid.setMinimumSize(360, 360)
        self._root_layout.addWidget(self.grid, 1)

        self.cycle = QLabel()
        self.cycle.setWordWrap(True)
        self.cycle.setObjectName("OverlayCycle")
        self._root_layout.addWidget(self.cycle)

        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setObjectName("OverlayNote")
        self._root_layout.addWidget(self.note)

        self.controls_widget = QWidget(self)
        self._controls_layout = QHBoxLayout(self.controls_widget)
        self._controls_layout.setContentsMargins(0, 0, 0, 0)
        self.previous_button = QPushButton("◀ 이전")
        self.next_button = QPushButton("다음 ▶")
        self.lock_button = QPushButton("🔓 조작 가능")
        self.close_button = QPushButton("닫기")
        self.size_grip = AspectRatioSizeGrip(self.controls_widget, target=self)
        # Keep the visual affordance compact but give the lower-right resize
        # handle a more forgiving mouse hit area than Qt's tiny default.
        self.size_grip.setFixedSize(26, 26)
        self.size_grip.setToolTip("끌어서 오버레이 크기 조절 · Shift를 누른 채 끌면 현재 비율 유지")
        self.previous_button.clicked.connect(self.previous_step)
        self.next_button.clicked.connect(self.next_step)
        self.lock_button.clicked.connect(self.toggle_lock)
        self.close_button.clicked.connect(self.close)
        self._controls_layout.addWidget(self.previous_button)
        self._controls_layout.addWidget(self.next_button)
        self._controls_layout.addWidget(self.lock_button)
        self._controls_layout.addStretch(1)
        self._controls_layout.addWidget(self.close_button)
        self._controls_layout.addWidget(self.size_grip)
        self._root_layout.addWidget(self.controls_widget)

        # Opacity is adjusted from the display-settings dialog.  Keep the
        # slider as an internal value/signal source for saved-state backwards
        # compatibility, but do not duplicate the control in the overlay.
        self.opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.opacity_slider.setParent(self)
        self.opacity_slider.setRange(25, 100)
        self.opacity_slider.setValue(84)
        self.opacity_slider.valueChanged.connect(self._opacity_changed)
        self.opacity_slider.hide()

        QShortcut(QKeySequence("Left"), self, activated=self.previous_step)
        QShortcut(QKeySequence("Right"), self, activated=self.next_step)
        QShortcut(QKeySequence("Space"), self, activated=self.toggle_lock)

    def _restore_state(self, state: dict[str, Any]) -> None:
        try:
            opacity = max(25, min(100, int(state.get("opacity", 84))))
            self.opacity_slider.setValue(opacity)
            if state.get("x") is not None and state.get("y") is not None:
                self.move(int(state["x"]), int(state["y"]))
            if state.get("width") is not None and state.get("height") is not None:
                self.resize(int(state["width"]), int(state["height"]))
        except (TypeError, ValueError):
            return

    def _refresh(self) -> None:
        step = self.tactic.steps[self.index]
        self.grid.set_step_index(self.index)
        turn, total = self._turn_counter()
        self.title_label.setText(
            f"{self.tactic.title}  ·  {step.name}  ({turn}/{total})"
        )
        has_cycles = any(item.cycle.strip() for item in self.tactic.steps)
        self.cycle.setVisible(has_cycles)
        self.cycle.setText("스킬 사이클 · " + (step.cycle.strip() or "—"))
        note = step.note.strip()
        self.note.setVisible(bool(note))
        self.note.setText(note)

    @staticmethod
    def _is_formation_step_name(value: str) -> bool:
        normalized = "".join(str(value or "").split())
        return normalized in {"제대배치", "제대편성", "배치"}

    def _turn_counter(self) -> tuple[int, int]:
        """Return an overlay page counter with formation placement as turn 0."""
        formation_flags = [self._is_formation_step_name(step.name) for step in self.tactic.steps]
        if not any(formation_flags):
            return self.index + 1, len(self.tactic.steps)
        total = sum(1 for flag in formation_flags if not flag)
        if formation_flags[self.index]:
            return 0, total
        current = sum(1 for flag in formation_flags[: self.index + 1] if not flag)
        return current, total

    def previous_step(self) -> None:
        self.index = max(0, self.index - 1)
        self._refresh()

    def next_step(self) -> None:
        self.index = min(len(self.tactic.steps) - 1, self.index + 1)
        self._refresh()

    def toggle_lock(self) -> None:
        self.locked = not self.locked
        self.lock_button.setText("🔒 클릭 통과" if self.locked else "🔓 조작 가능")
        self._set_chrome_visible(not self.locked)
        self._set_click_through(self.locked)

    def _set_chrome_visible(self, visible: bool) -> None:
        """Hide interaction chrome while click-through mode is active."""
        self.appearance_button.setVisible(bool(visible))
        self.controls_widget.setVisible(bool(visible))

    def _set_click_through(self, enabled: bool) -> None:
        set_click_through(self, self._user32, enabled)

    def _apply_ui_scale(self, scale: float) -> None:
        if self._applying_scale:
            return
        self._applying_scale = True
        try:
            self._ui_scale = max(0.65, min(2.40, float(scale)))
            margin = scaled_overlay_value(8, self._ui_scale)
            self._root_layout.setContentsMargins(margin, margin, margin, margin)
            self._root_layout.setSpacing(scaled_overlay_value(6, self._ui_scale))
            self._controls_layout.setSpacing(scaled_overlay_value(6, self._ui_scale))
            grid_min = scaled_overlay_value(360, self._ui_scale, minimum=240)
            self.grid.setMinimumSize(grid_min, grid_min)
            grip = scaled_overlay_value(26, self._ui_scale, minimum=18)
            self.size_grip.setFixedSize(grip, grip)
            self._apply_appearance_style()
            self.updateGeometry()
        finally:
            self._applying_scale = False

    def _apply_appearance_style(self) -> None:
        # The same readability floor is applied to chrome and board labels, while
        # normal resizing still scales everything proportionally above that floor.
        scale = self._ui_scale
        minimum_font_pt = self.minimum_font_point_size
        title_pt = overlay_font_point_size(11.0, scale, minimum_font_pt)
        body_pt = overlay_font_point_size(10.0, scale, minimum_font_pt)
        button_pt = overlay_font_point_size(9.0, scale, minimum_font_pt)
        radius = scaled_overlay_value(5, scale)
        pad_v = scaled_overlay_value(3, scale)
        pad_h = scaled_overlay_value(7, scale)
        self.setStyleSheet(
            "QWidget#TacticOverlay {"
            f"background-color: {theme.PANEL}; color: {theme.TEXT}; border: 1px solid {theme.ACCENT};"
            "}"
            f"QLabel#OverlayTitle {{ color: {theme.ACCENT}; font-size: {title_pt:.2f}pt; font-weight: 700; }}"
            f"QLabel#OverlayCycle, QLabel#OverlayNote {{ color: {theme.TEXT}; font-size: {body_pt:.2f}pt; }}"
            f"QPushButton {{ font-size: {button_pt:.2f}pt; border-radius: {radius}px; padding: {pad_v}px {pad_h}px; }}"
        )
        self.grid.set_minimum_font_point_size(minimum_font_pt)
        self.grid.refresh_theme()

    def _persist_appearance(self) -> None:
        self._settings.set_overlay_appearance(self._appearance)
        self._settings.sync()

    def _persist_appearance_size(self) -> None:
        self._appearance = OverlayAppearance(
            width=self.width(),
            height=self.height(),
            background=self._appearance.background,
            text=self._appearance.text,
            accent=self._appearance.accent,
            minimum_font_pt=self._appearance.minimum_font_pt,
        ).normalized()
        self._persist_appearance()

    def _schedule_appearance_persist(self) -> None:
        """Debounce QSettings writes while a resize grip or slider is moving."""
        self._size_persist_timer.start()

    def set_minimum_font_point_size(self, point_size: int, *, persist: bool = True) -> None:
        payload = self._appearance.as_dict()
        payload["minimum_font_pt"] = int(point_size)
        self._appearance = OverlayAppearance(**payload).normalized()
        self._apply_ui_scale(self._ui_scale)
        if persist:
            self._persist_appearance()

    def reset_to_default_size(self) -> None:
        defaults = OverlayAppearance()
        self.resize(defaults.width, defaults.height)
        self._apply_ui_scale(1.0)
        self._schedule_appearance_persist()

    def set_appearance_color(self, key: str, value: str, *, persist: bool = True) -> None:
        payload = self._appearance.as_dict()
        payload[key] = value
        self._appearance = OverlayAppearance(**payload).normalized()
        self._apply_appearance_style()
        if persist:
            self._persist_appearance()

    def _show_appearance_dialog(self) -> None:
        if self.locked:
            self.toggle_lock()
        _OverlayAppearanceDialog(self).exec()

    def _opacity_changed(self, value: int) -> None:
        self.setWindowOpacity(value / 100.0)

    def apply_runtime_settings(self) -> None:
        app_settings = AppSettings()
        settings = app_settings.overlay_hotkeys()
        appearance = app_settings.overlay_appearance()
        self._appearance = appearance
        self.resize(appearance.width, appearance.height)
        self._apply_ui_scale(
            proportional_overlay_scale(
                self.width(),
                self.height(),
                self._base_width,
                self._base_height,
            )
        )
        actions = {
            "previous": (settings.previous, self.previous_step),
            "next": (settings.next, self.next_step),
            "toggle_lock": (settings.toggle_lock, self.toggle_lock),
        }
        resolved: dict[str, tuple[tuple[int, ...], object]] = {}
        for name, (sequence, action) in actions.items():
            try:
                resolved[name] = (windows_hotkey_keys(sequence), action)
            except ValueError:
                defaults = AppSettings.DEFAULT_HOTKEYS.as_dict()
                resolved[name] = (windows_hotkey_keys(defaults[name]), action)
        self._global_hotkeys = resolved
        self._key_state.clear()

    def _poll_global_hotkeys(self) -> None:
        if self._user32 is None:
            self._global_poll.stop()
            return
        try:
            for name, (keys, action) in self._global_hotkeys.items():
                active = hotkey_active(self._user32, keys)
                previous = self._key_state.get(name, False)
                if active and not previous:
                    action()
                self._key_state[name] = active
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
        delta = event.globalPosition().toPoint() - self._drag_origin
        self.move(self._window_origin + delta)

    def mouseReleaseEvent(self, event):  # noqa: N802
        self._drag_origin = None
        self._window_origin = None
        return super().mouseReleaseEvent(event)

    def resizeEvent(self, event):  # noqa: N802
        super().resizeEvent(event)
        if not hasattr(self, "_appearance") or self._applying_scale:
            return
        scale = proportional_overlay_scale(
            self.width(),
            self.height(),
            self._base_width,
            self._base_height,
        )
        if abs(scale - self._ui_scale) >= 0.01:
            self._apply_ui_scale(scale)
        if self.isVisible():
            self._schedule_appearance_persist()

    def _state(self) -> dict[str, int]:
        return {
            "x": int(self.x()),
            "y": int(self.y()),
            "width": int(self.width()),
            "height": int(self.height()),
            "opacity": int(self.opacity_slider.value()),
        }

    def closeEvent(self, event: QCloseEvent):  # noqa: N802
        self._global_poll.stop()
        self._size_persist_timer.stop()
        self._persist_appearance_size()
        if self.locked:
            self._set_click_through(False)
        self.stateSaved.emit(self.tactic.tactic_id, self._state())
        super().closeEvent(event)
