from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QDialogButtonBox, QHBoxLayout, QLabel, QLineEdit, QMessageBox,
    QPushButton, QTableView,
)

from ... import reference
from ...repository import Repository
from ...services.saved_formations import detail_rows
from .inventory_observation import InventoryObservationDialog
from ...services.formations import FormationService
from ..models import DataTableModel, TABLE_ROW_ROLE
from ..widgets import configure_table_view, dialog_layout, show_error


def show_saved_formation(group, parent):
    catalog = reference.dataset_payload('tactic_equipment_catalog')
    names = {kind: {str(row['id']): row['name'] for row in catalog.get(kind, []) if row.get('id') and row.get('name')}
             for kind in ('weapons', 'common_keys', 'fixed_keys', 'expansion_keys')}
    dialog = InventoryObservationDialog(group['name'], detail_rows(group, reference.dolls(), names), parent,
                                        note_text='저장 시점의 장비·전술 · 현재 장착 및 스킬 사이클과 별개')
    dialog.exec()


class GameFormationImportDialog(QDialog):
    """Copy one imported game formation into the editable planner."""

    def __init__(self, repo: Repository, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.service = FormationService(repo)
        self.imported_plan_id: int | None = None
        self.setWindowTitle("게임 제대 가져오기")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)

        root = dialog_layout(self, preferred=(820, 560), minimum=(680, 440))
        title = QLabel("게임 제대 선택")
        title.setObjectName("PageTitle")
        title.setToolTip("선택한 게임 편성을 새 제대 계획으로 복사합니다. 게임 안의 원본 편성은 변경하지 않습니다.")
        root.addWidget(title)

        self.table = QTableView()
        root.addWidget(self.table, 1)

        rename = QHBoxLayout()
        rename.addWidget(QLabel("새 계획 이름"))
        self.name = QLineEdit()
        self.name.setPlaceholderText("비우면 원래 이름 + 복사본")
        rename.addWidget(self.name, 1)
        root.addLayout(rename)
        options = QHBoxLayout()
        self.restore_remoldings = QCheckBox("저장 리몰딩 복원")
        self.restore_remoldings.setToolTip("확인된 리몰딩만 원래 순서대로 제대 계획에 복사합니다. 미확인 참조나 중복이 있으면 전체 가져오기를 중단합니다.")
        self.preview = QPushButton("장비·전술 보기")
        self.preview.clicked.connect(self._preview)
        options.addWidget(self.restore_remoldings)
        options.addStretch(1)
        options.addWidget(self.preview)
        root.addLayout(options)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("가져오기")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("취소")
        buttons.accepted.connect(self._import)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self.table.doubleClicked.connect(lambda _idx: self._import())
        self._load()
        self.table.selectionModel().currentChanged.connect(self._selection_changed)
        self._selection_changed()

    def _load(self) -> None:
        prepared = []
        for row in self.service.list_game_formations():
            names = list(row.get("member_names") or [])
            observation = row.get('observation')
            if observation:
                slot_names = []
                names_by_id = reference.dolls()
                for slot in observation['slots']:
                    did = int(slot['doll_id'] or 0)
                    slot_names.append(f"{slot['slot_position']}: {names_by_id.get(did, did) if did else '—'}")
                display = ' · '.join(slot_names)
            else:
                display = ' · '.join(names) or '—'
            prepared.append({
                "formation_id": int(row["id"]),
                "name": str(row.get("name") or f"제대 {row['id']}"),
                "members": display,
                "observation": observation,
                "source": "저장 시점" if observation else "기존 형식",
                "member_count": len(names),
            })
        model = DataTableModel(
            prepared, [("게임 제대", "name"), ("구성 인형", "members"), ("인원", "member_count"), ("형식", "source")], self,
            sort_getters=["name", "members", "member_count", "source"],
        )
        self.table.setModel(model)
        configure_table_view(self.table, widths={0: 180, 2: 70, 3: 105}, stretch_column=1, select_rows=True)
        if model.rowCount():
            self.table.selectRow(0)

    def _selected_row(self):
        idx = self.table.currentIndex()
        return self.table.model().index(idx.row(), 0).data(TABLE_ROW_ROLE) or {} if idx.isValid() else {}

    def _selection_changed(self, *_):
        available = self._selected_row().get('observation') is not None
        self.preview.setEnabled(available)
        self.restore_remoldings.setEnabled(available)
        if not available:
            self.restore_remoldings.setChecked(False)

    def _preview(self):
        observation = self._selected_row().get('observation')
        if observation is not None:
            try:
                show_saved_formation(observation, self)
            except Exception as exc:
                show_error(self, '저장 제대 조회 실패', str(exc))

    def _import(self) -> None:
        idx = self.table.currentIndex()
        if not idx.isValid():
            QMessageBox.information(self, "게임 제대 가져오기", "가져올 게임 제대를 선택하세요.")
            return
        row = self.table.model().index(idx.row(), 0).data(TABLE_ROW_ROLE) or {}
        formation_id = row.get("formation_id")
        if formation_id is None:
            return
        try:
            self.imported_plan_id = self.service.import_game_formation(
                int(formation_id),
                self.name.text().strip() or None,
                restore_remoldings=self.restore_remoldings.isChecked(),
            )
        except Exception as exc:
            show_error(self, "가져오기 실패", str(exc))
            return
        self.accept()
