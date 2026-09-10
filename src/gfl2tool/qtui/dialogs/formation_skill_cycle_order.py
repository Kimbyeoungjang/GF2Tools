from __future__ import annotations

from typing import Any, Iterable

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QListWidget,
    QListWidgetItem,
    QPushButton,
)

from ..widgets import dialog_layout, page_title

DOLL_ID_ROLE = Qt.ItemDataRole.UserRole
NAME_ROLE = Qt.ItemDataRole.UserRole + 1


class FormationSkillCycleOrderDialog(QDialog):
    """Edit the top-to-bottom Doll order used by a formation cycle overlay."""

    def __init__(
        self,
        members: list[dict[str, Any]],
        initial_order: Iterable[object],
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("스킬사이클 순서")
        self.resize(500, 560)
        self.setMinimumSize(420, 440)

        self._members = {
            int(row.get("doll_id") or 0): dict(row)
            for row in members
            if int(row.get("doll_id") or 0) > 0
        }
        self._formation_order = [
            int(row.get("doll_id") or 0)
            for row in sorted(members, key=lambda item: int(item.get("position") or 0))
            if int(row.get("doll_id") or 0) > 0
        ]
        self._initial_order = self._normalized(initial_order)

        root = dialog_layout(self)
        root.addWidget(page_title(
            "스킬사이클 사용 순서",
            "오버레이는 아래 순서를 위에서부터 그대로 표시합니다. "
            "실제 전투에서 먼저 확인하거나 사용해야 할 인형을 위로 올려 두세요. "
            "드래그하거나 위/아래 버튼으로 정렬할 수 있습니다.",
        ))

        self.list = QListWidget()
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.list.setDefaultDropAction(Qt.DropAction.MoveAction)
        root.addWidget(self.list, 1)

        actions = QHBoxLayout()
        self.up = QPushButton("위로")
        self.down = QPushButton("아래로")
        self.reset = QPushButton("제대 순서로")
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
        self.reset.clicked.connect(lambda: self._populate(self._formation_order))
        self.list.currentRowChanged.connect(self._update_actions)
        self.list.model().rowsMoved.connect(lambda *_args: self._renumber())
        self._populate(self._initial_order)

    def _normalized(self, order: Iterable[object]) -> list[int]:
        available = list(self._formation_order)
        allowed = set(available)
        out: list[int] = []
        seen: set[int] = set()
        for raw in order:
            try:
                doll_id = int(raw)
            except (TypeError, ValueError):
                continue
            if doll_id in allowed and doll_id not in seen:
                seen.add(doll_id)
                out.append(doll_id)
        out.extend(doll_id for doll_id in available if doll_id not in seen)
        return out

    def _populate(self, order: Iterable[object]) -> None:
        self.list.clear()
        for doll_id in self._normalized(order):
            member = self._members[doll_id]
            name = str(member.get("name") or member.get("doll_name") or doll_id)
            item = QListWidgetItem()
            item.setData(DOLL_ID_ROLE, doll_id)
            item.setData(NAME_ROLE, name)
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)
        self._renumber()

    def _renumber(self) -> None:
        for row in range(self.list.count()):
            item = self.list.item(row)
            name = str(item.data(NAME_ROLE) or item.data(DOLL_ID_ROLE) or "")
            item.setText(f"{row + 1}  ·  {name}")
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

    def _update_actions(self, row: int) -> None:
        self.up.setEnabled(row > 0)
        self.down.setEnabled(0 <= row < self.list.count() - 1)

    def ordered_doll_ids(self) -> list[int]:
        return [
            int(self.list.item(row).data(DOLL_ID_ROLE))
            for row in range(self.list.count())
            if self.list.item(row).data(DOLL_ID_ROLE) is not None
        ]
