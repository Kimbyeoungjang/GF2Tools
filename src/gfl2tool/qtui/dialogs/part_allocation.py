"""Read-only account-wide weapon part allocation interface."""
from __future__ import annotations

import json

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout,
    QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton, QSpinBox,
    QDialog, QDialogButtonBox, QLineEdit, QMessageBox,
    QTextBrowser, QVBoxLayout, QWidget,
)

from ...services.part_allocation import ALLOCATION_OBJECTIVES, ATTACK_ESTIMATE, CRIT_EXPECTATION, allocate_parts, _measured_attack_base, uses_modern_part_observations
from ...services.equipment_planner import equipped_weapon
from ..app_settings import AppSettings


class PartAllocationWidget(QWidget):
    def __init__(self, repo, payload, imported, owned, names, parent=None):
        super().__init__(parent)
        self.repo = repo
        self.developer = AppSettings().developer_mode()
        self.payload = payload
        self.imported = imported
        self.owned = owned
        self.names = names
        self.contexts = {}
        self.measured_panels = {}
        self.modern = uses_modern_part_observations(imported)
        scopes = [('전체 보유 인형', sorted(owned, key=lambda did: (-owned[did], str(names.get(did) or did), did)))]
        for row in repo.rows('game_formations'):
            members = json.loads(row['members_json'])
            scopes.append((str(row['name']), [m['doll_id'] for m in members if m.get('doll_id') in owned]))
        for plan in repo.rows('formation_plans'):
            members = [r['doll_id'] for r in repo.rows('formation_members', order_by='position')
                       if r['plan_id'] == plan['id'] and r['doll_id'] in owned]
            scopes.append(('계획 · ' + str(plan['name']), members))
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.scope = QComboBox()
        for name, members in scopes:
            self.scope.addItem(name, members)
        self.objective = QComboBox()
        for code, label in ALLOCATION_OBJECTIVES.items():
            if code == CRIT_EXPECTATION and not self.developer:
                continue
            if code in (ATTACK_ESTIMATE, CRIT_EXPECTATION):
                label += ' (전체 능력치)' if self.modern else ' (부분합 또는 실측)'
            self.objective.addItem(label, code)
        form.addRow('대상', self.scope)
        if self.modern:
            self.objective.setCurrentIndex(self.objective.findData(ATTACK_ESTIMATE))
        form.addRow('배분 기준', self.objective)
        self.locked = QCheckBox('잠금 상태 1 포함')
        self.locked.setChecked(True)
        self.uncertain = QCheckBox('잠금 미확인 상태 2·3 포함')
        self.models = QCheckBox('같은 유형의 다른 모델 포함 (세트 효과 미반영)')
        self.calibration = QCheckBox('교정량 잠정 공식 사용')
        self.reuse = QCheckBox('교체한 파츠를 다음 인형에게 재배분')
        self.reuse.setChecked(True)
        for check in (self.locked, self.uncertain, self.models, self.reuse, self.calibration):
            if check is not self.calibration or (self.developer and not self.modern):
                form.addRow(check)
            else:
                check.hide()
        self.key_assumption = QCheckBox('장착 공용키 정적 수치 가정')
        self.key_assumption.setEnabled(bool(payload.get('common_key_properties')))
        if self.developer and not self.modern:
            form.addRow(self.key_assumption)
        else:
            self.key_assumption.hide()
        self.minimum_promotion = QCheckBox('미입력 인형: 레벨 기준 최소 승급 가정')
        self.minimum_promotion.setEnabled(bool(payload.get('doll_class_stages')))
        if self.developer and not self.modern:
            form.addRow(self.minimum_promotion)
        else:
            self.minimum_promotion.hide()
        layout.addLayout(form)
        layout.addWidget(QLabel('배분 우선순위 (위에서부터)'))
        self.order = QListWidget()
        self.order.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.order.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.order.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.order.setMaximumHeight(145)
        layout.addWidget(self.order)
        manual = QFormLayout()
        self.context_doll = QLabel('')
        self.core = QSpinBox()
        self.core.setRange(0, 60)
        self.core.setSpecialValueText('미입력')
        self.helix = QSpinBox()
        self.helix.setRange(0, 6)
        self.helix.setSpecialValueText('미반영')
        self.promotion = QComboBox()
        self.promotion.addItem('미입력', 0)
        if payload.get('doll_class_stages'):
            self.promotion.addItem('레벨 기준 최소 승급 가정', -1)
            for stage in range(1, 6):
                self.promotion.addItem(f'{stage}단계 가정', stage)
        self.flat = QDoubleSpinBox()
        self.flat.setRange(-10000, 100000)
        self.flat.setDecimals(2)
        self.pct = QDoubleSpinBox()
        self.pct.setRange(-100, 1000)
        self.pct.setDecimals(2)
        self.pct.setSuffix('%')
        self.crit = QDoubleSpinBox()
        self.crit.setRange(-100, 1000)
        self.crit.setDecimals(2)
        self.crit.setSuffix('%p')
        self.crit_damage = QDoubleSpinBox()
        self.crit_damage.setRange(-100, 1000)
        self.crit_damage.setDecimals(2)
        self.crit_damage.setSuffix('%p')
        manual.addRow('선택 인형', self.context_doll)
        self.measured_button = QPushButton('실측 기준 입력')
        self.measured_button.clicked.connect(self._edit_measured)
        manual.addRow('종합 공격력', self.measured_button)

        if not self.modern:
            manual.addRow('코어 레벨', self.core)
            manual.addRow('헬릭스 기본 노드 수 (수동)', self.helix)
            manual.addRow('승급 (잠정)', self.promotion)
            manual.addRow('추가 고정 공격력', self.flat)
            manual.addRow('추가 공격력 비율', self.pct)
            manual.addRow('추가 치명률', self.crit)
            manual.addRow('추가 치명타 배율', self.crit_damage)
        layout.addLayout(manual)
        buttons = QHBoxLayout()
        reset = QPushButton('순서 초기화')
        run = QPushButton('배분 계산')
        run.setObjectName('AccentButton')
        buttons.addWidget(reset)
        buttons.addStretch(1)
        buttons.addWidget(run)
        layout.addLayout(buttons)
        self.output = QTextBrowser()
        layout.addWidget(self.output, 1)
        self.scope.currentIndexChanged.connect(self._populate)
        reset.clicked.connect(self._populate)
        self.order.currentItemChanged.connect(self._context_changed)
        for field in (self.core, self.helix, self.flat, self.pct, self.crit, self.crit_damage):
            field.valueChanged.connect(self._save_context)
        self.promotion.currentIndexChanged.connect(self._save_context)
        run.clicked.connect(self._run)
        self.objective.currentIndexChanged.connect(self._objective_changed)
        self._objective_changed()
        self._populate()

    def _objective_changed(self, *_):
        if self.modern:
            enabled = self.objective.currentData() not in (ATTACK_ESTIMATE, CRIT_EXPECTATION)
            self.models.setEnabled(enabled)
            if not enabled:
                self.models.setChecked(False)

    def _name(self, did):
        return str(self.names.get(did) or did)

    def _populate(self, *_):
        self.order.clear()
        for did in dict.fromkeys(self.scope.currentData() or []):
            item = QListWidgetItem(f'{self._name(did)} · Lv.{self.owned[did]}')
            item.setData(Qt.ItemDataRole.UserRole, did)
            self.order.addItem(item)
        if self.order.count():
            self.order.setCurrentRow(0)
        self.output.clear()

    def _context_changed(self, current, _previous):
        did = current.data(Qt.ItemDataRole.UserRole) if current else None
        ctx = self.contexts.get(did, {})
        self.context_doll.setText(self._name(did) if current else '없음')
        for field, key in ((self.core,'core_level'), (self.helix,'helix_nodes'), (self.flat,'additional_fixed'), (self.pct,'additional_percent'), (self.crit,'additional_crit'), (self.crit_damage,'additional_crit_damage')):
            field.blockSignals(True)
            field.setValue(ctx.get(key, 0))
            field.setEnabled(current is not None and (field is not self.helix or bool(self.payload.get('helix_nodes'))))
            field.blockSignals(False)
        self.promotion.blockSignals(True)
        self.promotion.setCurrentIndex(max(0, self.promotion.findData(ctx.get('promotion_stage',0))))
        self.promotion.setEnabled(current is not None)
        self.promotion.blockSignals(False)
        self.measured_button.setEnabled(current is not None)
        self.measured_button.setText('실측 기준 수정' if did in self.measured_panels else '실측 기준 입력')

    def _edit_measured(self):
        item = self.order.currentItem()
        if item is None:
            return
        did = item.data(Qt.ItemDataRole.UserRole)
        dialog = QDialog(self)
        dialog.setWindowTitle(self._name(did) + ' · 실측 기준')
        layout = QVBoxLayout(dialog)
        note = QLabel('현재 CSV와 같은 장비 상태의 상세 능력치 합계를 입력하세요. 파츠 포함, 엠블럼은 고정값에서 제외. 수동 보정값은 적용하지 않습니다.')
        note.setWordWrap(True)
        layout.addWidget(note)
        form = QFormLayout()
        fields = {}
        for key, label in (('fixed', '공격력 고정값 합계'), ('bonus_percent', '공격 보너스 합계 (%)'),
                           ('emblem', '엠블럼 공격력'), ('attack', '최종 상세 공격력'),
                           ('crit_rate', '치명타 (%) · 선택'), ('crit_damage', '치명타 피해 (%) · 선택')):
            edit = QLineEdit(str(self.measured_panels.get(did, {}).get(key, '')))
            form.addRow(label, edit)
            fields[key] = edit
        layout.addLayout(form)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        clear = buttons.addButton('실측 기준 삭제', QDialogButtonBox.ButtonRole.ResetRole)
        clear.clicked.connect(lambda: dialog.done(2))
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        while True:
            result = dialog.exec()
            if result == 2:
                self.measured_panels.pop(did, None)
                break
            if result != QDialog.DialogCode.Accepted:
                return
            measured = {key: edit.text().strip() for key, edit in fields.items() if edit.text().strip()}
            try:
                _, weapon = equipped_weapon(self.imported, did)
                _measured_attack_base(self.imported, did, self.owned[did], weapon, {'measured_panel': measured})
            except ValueError as exc:
                QMessageBox.warning(dialog, '실측 기준 확인', str(exc))
                continue
            self.measured_panels[did] = measured
            break
        self.measured_button.setText('실측 기준 수정' if did in self.measured_panels else '실측 기준 입력')
        self.output.clear()


    def _save_context(self, *_):
        item = self.order.currentItem()
        if item is not None:
            self.contexts[item.data(Qt.ItemDataRole.UserRole)] = {
                'core_level':self.core.value(), 'helix_nodes':self.helix.value(), 'promotion_stage':self.promotion.currentData(), 'additional_fixed':self.flat.value(),
                'additional_percent':self.pct.value(), 'additional_crit':self.crit.value(), 'additional_crit_damage':self.crit_damage.value(),
            }

    def _run(self, *_):
        ids = [self.order.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.order.count())]
        objective = self.objective.currentData()
        contexts = {did: dict(self.contexts.get(did, {})) for did in ids}
        if self.developer and self.key_assumption.isChecked():
            for context in contexts.values():
                context['assume_common_keys'] = True
        if self.developer and self.minimum_promotion.isChecked():
            for context in contexts.values():
                if not context.get('promotion_stage'):
                    context['promotion_stage'] = -1
        payload = self.payload
        if self.modern:
            from ...services.panel_part_baseline import prepare_panel_part_inputs
            try:
                payload, contexts = prepare_panel_part_inputs(self.repo, self.imported, [(did,self.owned[did]) for did in ids])
            except (ValueError, OSError, KeyError, TypeError) as exc:
                self.output.setPlainText(str(exc))
                return
        for did in ids:
            if did in self.measured_panels and (not self.modern or did not in contexts):
                contexts[did] = {'measured_panel': self.measured_panels[did]}
        result = allocate_parts(payload,self.imported,[(did,self.owned[did]) for did in ids],
                                objective=objective,contexts=contexts,include_locked=self.locked.isChecked(),
                                include_unknown_state=self.uncertain.isChecked(),include_other_models=self.models.isChecked(),
                                reuse_released=self.reuse.isChecked(), assume_calibration=self.developer and self.calibration.isChecked())
        lines = [f"{len(result['rows'])}명 계산 · {result['changed']}개 교체 제안"]
        if objective in (ATTACK_ESTIMATE, CRIT_EXPECTATION):
            lines.append('공격력 = 고정값 합 × (1 + 비율 합/100) + 엠블럼')
            if self.modern:
                lines.append('전체 능력치 또는 실측 기준이 확인되지 않은 인형은 종합 계산 제외')
            else:
                lines.append('실측 기준 미입력 시 부분 합산(잠정) · 실제 최종 수치 아님')
            if not self.modern and any(not r.get('measured_basis') for r in result['rows']):
                lines.append('부분합: 공용키 정적 가정' if self.key_assumption.isChecked() else '부분합: 키 미반영')
        if objective == CRIT_EXPECTATION:
            lines.append('치명 기대 지표 = 공격력 계산값 × [1 + 제한 치명률 × (치명 배율 − 1)] · 실제 피해량 아님')
        if self.calibration.isChecked():
            lines.append('교정량 잠정 공식 적용 · 인게임 검증 전')
        lines.extend(['미확인 현재 옵션은 유지 · 다른 인형 장착품 보존', '세트·전투 효과 미반영', ''])
        if result['reason']:
            lines.append(result['reason'])
        for row in result['rows']:
            label = ALLOCATION_OBJECTIVES[objective]
            if row['estimate']:
                label += ' (전체 능력치)' if row.get('calculated_basis') else ' (실측 기준)' if row.get('measured_basis') else ' (부분 합산·잠정)'
            lines.append(f"{self._name(row['doll_id'])} · {label} {row['before']:,.2f} → {row['after']:,.2f} (+{row['gain']:,.2f})")
            if row.get('search_mode') == 'beam':
                lines.append('대규모 조합 근사 탐색 · 최적해 보장 없음')
            if row['estimate']:
                if row.get('calculated_basis'):
                    lines.append('현재 CSV 전체 능력치 기준 · 전투 효과 제외')
                elif row.get('measured_basis'):
                    lines.append('현재 실측 구성값과 장착 파츠를 대조한 기준 · 전투 효과 제외')
                lines.append(f"파츠 고정값 {row['before_fixed']:g} → {row['after_fixed']:g} / 비율 {row['before_percent']:g}% → {row['after_percent']:g}%")
                if row.get('crit_estimate'):
                    lines.append(f"치명률 {row['before_crit']:g}% → {row['after_crit']:g}% / 치명 배율 {row['before_crit_damage']:g}% → {row['after_crit_damage']:g}% (잠정)")
                if row['tradeoff']:
                    lines.append('능력치 간 교환: 입력 조건에 따라 추천이 달라질 수 있음')
                if contexts.get(row['doll_id'],{}).get('helix_nodes'):
                    lines.append(f"헬릭스 기본 노드 {contexts[row['doll_id']]['helix_nodes']}개 (수동 가정)")
                if row['promotion_stage']:
                    lines.append('승급: ' + ('최소 단계 가정' if row['promotion_stage']==-1 else f"{row['promotion_stage']}단계 가정"))
                if row['core_level'] or row['additional_fixed'] or row['additional_percent']:
                    lines.append(f"수동 보정: 코어 Lv.{row['core_level']} / 고정 {row['additional_fixed']:g} / 비율 {row['additional_percent']:g}%")
            if row['frozen_slots']:
                lines.append(f"미확인 슬롯 {row['frozen_slots']}개 유지 · 확인된 기여만 합산")
            for slot in row['rows']:
                if slot['old_uid'] != slot['new_uid']:
                    caution = '' if slot['same_model_effect'] else ' (세트 효과 확인 필요)'
                    lines.append(f"  {slot['slot_name']}: {slot['old_uid']} → {slot['new_uid']}{caution}")
            lines.append('')
        for row in result['skipped']:
            lines.append(f"{self._name(row['doll_id'])}: {row['reason']}")
        lines.append('우선순위 순차 배분 · 계정 변경 없음')
        self.output.setPlainText('\n'.join(lines))
