from __future__ import annotations

import sys
from functools import lru_cache
from typing import Any, Iterable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QSizeGrip


GWL_EXSTYLE = -20
WS_EX_TRANSPARENT = 0x00000020
WS_EX_LAYERED = 0x00080000


@lru_cache(maxsize=1)
def load_windows_user32() -> Any | None:
    """Return the small user32 surface needed by overlays, or None off Windows."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes

        user32 = ctypes.WinDLL("user32", use_last_error=True)
        get_style = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
        set_style = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
        get_style.argtypes = [wintypes.HWND, ctypes.c_int]
        get_style.restype = ctypes.c_ssize_t
        set_style.argtypes = [wintypes.HWND, ctypes.c_int, ctypes.c_ssize_t]
        set_style.restype = ctypes.c_ssize_t
        user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
        user32.GetAsyncKeyState.restype = ctypes.c_short
        return user32
    except (AttributeError, OSError, TypeError):
        return None


def set_click_through(widget: Any, user32: Any | None, enabled: bool) -> None:
    """Apply Qt and native Windows click-through state to an overlay widget."""
    widget.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, bool(enabled))
    if user32 is None:
        return
    try:
        hwnd = int(widget.winId())
        get_style = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
        set_style = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
        style = int(get_style(hwnd, GWL_EXSTYLE))
        if enabled:
            style |= WS_EX_TRANSPARENT | WS_EX_LAYERED
        else:
            style &= ~WS_EX_TRANSPARENT
        set_style(hwnd, GWL_EXSTYLE, style)
    except (AttributeError, OSError, TypeError, ValueError):
        return



def proportional_overlay_scale(
    width: int,
    height: int,
    base_width: int,
    base_height: int,
    *,
    minimum: float = 0.65,
    maximum: float = 2.40,
) -> float:
    """Return a bounded proportional scale that fits inside the resized window.

    Using the smaller axis keeps text and chrome from overflowing when a user
    resizes an overlay with a non-matching aspect ratio.  Both the tactic and
    formation-cycle overlays use this same rule so lower-right resizing feels
    consistent.
    """
    safe_base_width = max(1, int(base_width))
    safe_base_height = max(1, int(base_height))
    scale = min(
        max(1, int(width)) / safe_base_width,
        max(1, int(height)) / safe_base_height,
    )
    return max(float(minimum), min(float(maximum), float(scale)))


def scaled_overlay_value(value: int | float, scale: float, *, minimum: int = 1) -> int:
    """Scale one overlay geometry value while keeping it usable."""
    return max(int(minimum), int(round(float(value) * float(scale))))


def overlay_font_point_size(base_point_size: float, scale: float, minimum_point_size: float) -> float:
    """Scale overlay text without dropping below the user's readability floor."""
    return max(float(minimum_point_size), float(base_point_size) * float(scale))


def aspect_ratio_resize_size(
    start_width: int,
    start_height: int,
    delta_x: int,
    delta_y: int,
    *,
    minimum_width: int = 1,
    minimum_height: int = 1,
    maximum_width: int = 16_777_215,
    maximum_height: int = 16_777_215,
) -> tuple[int, int]:
    """Resize from the lower-right while preserving the starting aspect ratio."""
    width = max(1, int(start_width))
    height = max(1, int(start_height))
    dx = int(delta_x)
    dy = int(delta_y)

    # Follow the axis the user moved more strongly relative to the current size.
    if abs(dx) / width >= abs(dy) / height:
        requested_scale = (width + dx) / width
    else:
        requested_scale = (height + dy) / height

    min_scale = max(
        max(1, int(minimum_width)) / width,
        max(1, int(minimum_height)) / height,
    )
    max_scale = min(
        max(1, int(maximum_width)) / width,
        max(1, int(maximum_height)) / height,
    )
    if max_scale < min_scale:
        max_scale = min_scale
    scale = max(min_scale, min(max_scale, requested_scale))
    return max(1, int(round(width * scale))), max(1, int(round(height * scale)))


class AspectRatioSizeGrip(QSizeGrip):
    """QSizeGrip that keeps the current window ratio while Shift is held at drag start."""

    def __init__(self, parent, *, target=None):
        super().__init__(parent)
        self._target = target or parent.window()
        self._ratio_drag = False
        self._press_global = None
        self._start_size: tuple[int, int] | None = None

    def mousePressEvent(self, event):  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            self._ratio_drag = bool(event.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            if self._ratio_drag:
                self._press_global = event.globalPosition().toPoint()
                self._start_size = (self._target.width(), self._target.height())
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):  # noqa: N802
        if self._ratio_drag and self._press_global is not None and self._start_size is not None:
            delta = event.globalPosition().toPoint() - self._press_global
            width, height = aspect_ratio_resize_size(
                self._start_size[0],
                self._start_size[1],
                delta.x(),
                delta.y(),
                minimum_width=self._target.minimumWidth(),
                minimum_height=self._target.minimumHeight(),
                maximum_width=self._target.maximumWidth(),
                maximum_height=self._target.maximumHeight(),
            )
            self._target.resize(width, height)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):  # noqa: N802
        if self._ratio_drag:
            self._ratio_drag = False
            self._press_global = None
            self._start_size = None
            event.accept()
            return
        super().mouseReleaseEvent(event)


def hotkey_active(user32: Any | None, keys: Iterable[int]) -> bool:
    """Return whether every virtual key in a hotkey chord is currently pressed."""
    if user32 is None:
        return False
    try:
        return all(bool(user32.GetAsyncKeyState(int(key)) & 0x8000) for key in keys)
    except (AttributeError, OSError, TypeError, ValueError):
        return False
