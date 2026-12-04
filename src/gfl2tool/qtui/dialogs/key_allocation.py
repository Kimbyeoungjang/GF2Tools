"""Read-only physical key distribution, with explicit provisional assumptions."""
from __future__ import annotations

import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QFormLayout, QHBoxLayout,
    QLabel, QListWidget, QListWidgetItem, QPushButton, QTextBrowser,
    QVBoxLayout, QWidget,
)

from ...services.key_allocation import OBJECTIVES, CRIT_INDEX, allocate_keys
from ..app_settings import AppSettings


class KeyAllocationWidget(QWidget):
    def __init__(self, repo, payload, imported, owned, names, parent=None):
        super().__init__(parent)
        self.payload, self.imported, self.owned, self.names = payload, imported, owned, names
        self.developer = AppSettings().developer_mode()
        scopes = [('전체 보유 인형', sorted(owned, key=lambda did: (-owned[did], str(names.get(did) or did), did)))]
        for row in repo.rows('game_formations'):
            members = json.loads(row['members_json'])
            scopes.append((str(row['name']), [m['doll_id'] for m in members if m.get('doll_id') in owned]))
        layout = QVBoxLayout(self)
        form = QFormLayout()
        layout.addLayout(form)
        self.scope = QComboBox()
        for name, ids in scopes:
            self.scope.addItem(name, ids)
        self.objective = QComboBox()
        for key, label in OBJECTIVES.items():
            if self.developer or key != CRIT_INDEX:
                self.objective.addItem(label, key)
        self.include_combined = QCheckBox('결합키 후보 포함 (사용 가능 여부 미검증)')
        self.include_combined.setEnabled(bool(payload.get('combined_key_properties')))
        self.reassign = QCheckBox('선택 대상 인형 간 키 재배분 허용 (하위 우선순위 손실 가능)')
        self.fill_empty = QCheckBox('빈 장착칸 채우기 가정 (해금 여부 미확인)')
        form.addRow('대상', self.scope)
        form.addRow('평가 기준', self.objective)
        if self.developer:
            form.addRow(self.include_combined)
            form.addRow(self.fill_empty)
        else:
            self.include_combined.hide()
            self.fill_empty.hide()
        form.addRow(self.reassign)
        layout.addWidget(QLabel('인형 우선순위 (드래그로 변경)'))
        self.order = QListWidget()
        self.order.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.order.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.order.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.order.setMaximumHeight(180)
        layout.addWidget(self.order)
        buttons = QHBoxLayout()
        refresh = QPushButton('순서 초기화')
        calculate = QPushButton('키 배분 계산')
        calculate.setObjectName('AccentButton')
        buttons.addWidget(refresh)
        buttons.addStretch(1)
        buttons.addWidget(calculate)
        layout.addLayout(buttons)
        self.result = QTextBrowser()
        layout.addWidget(self.result)
        self.scope.currentIndexChanged.connect(self._populate)
        refresh.clicked.connect(self._populate)
        calculate.clicked.connect(self._run)
        self._populate()

    def _populate(self, *_):
        self.order.clear()
        for did in dict.fromkeys(self.scope.currentData() or []):
            item = QListWidgetItem(f'{self.names.get(did) or did} · Lv.{self.owned[did]}')
            item.setData(Qt.ItemDataRole.UserRole, did)
            self.order.addItem(item)
        self.result.clear()

    def _run(self):
        ids = [self.order.item(i).data(Qt.ItemDataRole.UserRole)
               for i in range(self.order.count())]
        data = allocate_keys(
            self.payload, self.imported, [(did, self.owned[did]) for did in ids],
            objective=self.objective.currentData(),
            include_combined=self.developer and self.include_combined.isChecked(),
            allow_reassign=self.reassign.isChecked(),
            fill_empty=self.developer and self.fill_empty.isChecked(),
        )
        lines = ['정적 PropertyData raw/10 기준 · 실제 게임 보너스 미확정',
                 '기존 CSV만 사용 · 장착 변경 및 데이터 저장 없음',
                 f"계산 {len(data['rows'])}명 · 교체 제안 {data['changed']}개 · 미장착 키 {data['unbound_count']}개", '']
        if data['reason']:
            lines.append(data['reason'])
        if self.reassign.isChecked():
            lines.append('주의: 상위 인형 배정으로 하위 인형의 장착키가 달라질 수 있습니다.')
        if self.developer and self.include_combined.isChecked():
            lines.append('주의: 결합키는 출처 인형과 같은 ID만 후보로 허용하지만 실제 착용 가능 여부는 미확인입니다.')
        for entry in data['rows']:
            lines.append(f"{self.names.get(entry['doll_id']) or entry['doll_id']}: "
                         f"{entry['before']:.2f} → {entry['after']:.2f} "
                         f"(+{entry['gain']:.2f}) · {entry['changes']}개 교체")
            if entry['changes']:
                lines.append('  기존 키: ' + ', '.join(str(self.imported['common_keys_by_uid'][u]['key_id']) for u in entry['old_uids']))
                lines.append('  추천 키: ' + ', '.join(str(self.imported['common_keys_by_uid'][u]['key_id']) for u in entry['new_uids']))
        if data['skipped']:
            lines += ['', f"미계산 {len(data['skipped'])}명"]
            lines += [f"{self.names.get(r['doll_id']) or r['doll_id']}: {r['reason']}" for r in data['skipped'][:20]]
        lines += ['', '조건부 키 효과, 실제 키 장착 제한, 헬릭스·관리실·결합도와 세트 효과 미반영',
                  '추천은 우선순위 기반 휴리스틱이며 전역 최적해가 아닙니다.']
        self.result.setPlainText('\n'.join(lines))
