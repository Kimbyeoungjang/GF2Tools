from __future__ import annotations

from typing import Any, Iterable

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon
from ..images import shared_portrait_loader
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
)

from ..widgets import dialog_layout, page_title

KEY_ROLE = Qt.ItemDataRole.UserRole
NAME_ROLE = Qt.ItemDataRole.UserRole + 1


def _clean_order(values: Iterable[object]) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for raw in values:
        key = str(raw or "").strip()
        if key and key not in seen:
            seen.add(key)
            out.append(key)
    return out


class RemoldingAllocationPriorityDialog(QDialog):
    """Shared character-order editor for every multi-character allocation path."""

    def __init__(
        self,
        entries: list[dict[str, Any]],
        initial_order: Iterable[object],
        parent=None,
        *,
        title: str = "리몰딩 배치 우선순위",
        reset_order: Iterable[object] | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)

        self._entries = {
            str(entry.get("character_key") or ""): dict(entry)
            for entry in entries
            if str(entry.get("character_key") or "").strip()
        }
        self._default_order = self._normalized(reset_order if reset_order is not None else self._entries)
        self._initial_order = self._normalized(initial_order)

        root = dialog_layout(self, preferred=(520, 620), minimum=(440, 480))
        root.addWidget(
            page_title(
                title,
                "위에 있는 인형일수록 좋은 리몰딩을 먼저 가져갑니다. "
                "다만 자동 배치는 기존 정책대로 선택된 인형들의 Lv.60 현상 조건을 먼저 최대한 맞춘 뒤, "
                "같은 조건 안에서 이 순서를 우선합니다. 드래그하거나 위/아래 버튼으로 순서를 바꿀 수 있습니다.",
            )
        )

        self.hint = QLabel("")
        self.hint.setObjectName("Muted")
        self.hint.setWordWrap(True)
        root.addWidget(self.hint)

        self.portraits = shared_portrait_loader(self)
        self.list = QListWidget()
        self.list.setIconSize(QSize(48, 48))
        self.list.setUniformItemSizes(True)
        self.portraits.imageReady.connect(self._portrait_ready)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list.setDefaultDropAction(Qt.DropAction.MoveAction)
        root.addWidget(self.list, 1)

        actions = QHBoxLayout()
        self.up = QPushButton("위로")
        self.down = QPushButton("아래로")
        self.reset = QPushButton("기본 순서로")
        actions.addWidget(self.up)
        actions.addWidget(self.down)
        actions.addStretch(1)
        actions.addWidget(self.reset)
        root.addLayout(actions)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.button(QDialogButtonBox.StandardButton.Save).setText("저장")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("취소")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self.up.clicked.connect(lambda: self._move(-1))
        self.down.clicked.connect(lambda: self._move(1))
        self.reset.clicked.connect(self._reset)
        self.list.currentRowChanged.connect(self._update_actions)
        self.list.model().rowsMoved.connect(lambda *_args: self._renumber())

        self._populate(self._initial_order)

    def _normalized(self, order: Iterable[object]) -> list[str]:
        available = list(self._entries)
        allowed = set(available)
        out = [key for key in _clean_order(order) if key in allowed]
        seen = set(out)
        out.extend(key for key in available if key not in seen)
        return out

    def _populate(self, order: Iterable[object]) -> None:
        self.list.clear()
        for key in self._normalized(order):
            entry = self._entries[key]
            name = str(entry.get("name") or entry.get("nameKR") or key)
            subtitle = str(entry.get("subtitle") or "").strip()
            item = QListWidgetItem()
            item.setData(KEY_ROLE, key)
            item.setData(NAME_ROLE, name)
            item.setToolTip(subtitle)
            item.setSizeHint(QSize(0, 56))
            self.list.addItem(item)
            path = entry.get('portrait_path')
            pix = self.portraits.pixmap(path, self.list.iconSize()) if path else None
            if pix is not None:
                item.setIcon(QIcon(pix))
        if self.list.count():
            self.list.setCurrentRow(0)
        self._renumber()

    def _portrait_ready(self, path, _image):
        for row in range(self.list.count()):
            item = self.list.item(row)
            if str(self._entries.get(item.data(KEY_ROLE), {}).get('portrait_path') or '') == path:
                pix = self.portraits.pixmap(path, self.list.iconSize())
                if pix is not None:
                    item.setIcon(QIcon(pix))

    def _renumber(self) -> None:
        for row in range(self.list.count()):
            item = self.list.item(row)
            name = str(item.data(NAME_ROLE) or item.data(KEY_ROLE) or "")
            subtitle = str(item.toolTip() or "").strip()
            suffix = f"  ·  {subtitle}" if subtitle else ""
            item.setText(f"{row + 1}순위  ·  {name}{suffix}")
        self.hint.setText(f"현재 {self.list.count()}명 · 1순위가 가장 먼저 좋은 리몰딩을 배정받습니다.")
        self._update_actions(self.list.currentRow())

    def _move(self, delta: int) -> None:
        row = self.list.currentRow()
        target = row + int(delta)
        if row < 0 or target < 0 or target >= self.list.count():
            return
        item = self.list.takeItem(row)
        self.list.insertItem(target, item)
        self.list.setCurrentRow(target)
        self._renumber()

    def _reset(self) -> None:
        self._populate(self._default_order)

    def _update_actions(self, row: int) -> None:
        self.up.setEnabled(row > 0)
        self.down.setEnabled(0 <= row < self.list.count() - 1)

    def ordered_keys(self) -> list[str]:
        return [
            str(self.list.item(row).data(KEY_ROLE) or "")
            for row in range(self.list.count())
            if str(self.list.item(row).data(KEY_ROLE) or "")
        ]
