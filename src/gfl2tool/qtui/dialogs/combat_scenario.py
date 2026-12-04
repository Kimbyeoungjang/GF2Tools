"""Optional manual one-hit-group comparison of already audited panel stats."""
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel,
                               QLineEdit, QPushButton, QTextBrowser, QScrollArea, QWidget)
from ...services.combat_scenarios import compare_combat_scenarios
from ...services.combat_effect_rules import compare_effect_scenarios, REVISION, ELEMENTS, required_effect_state_fields
from ..widgets import dialog_layout, show_error


class CombatScenarioDialog(QDialog):
    def __init__(self, result, parent=None):
        super().__init__(parent)
        self.result = result
        self.setWindowTitle('전투 시나리오 비교 (연구용)')
        self.resize(700, 780)
        root = dialog_layout(self)
        note = QLabel('계산 시점의 능력치로 비교합니다. 공격력 계수, 기타 전투 공격력/치명 버프와 기타 고정 피해 0을 가정합니다. '
                      '선택 시 확인된 무기·세트 효과만 적용합니다. 기타 효과는 수동으로 입력하세요.')
        note.setWordWrap(True)
        root.addWidget(note)
        form = QFormLayout()
        self.member = QComboBox()
        for pos in result['panel_details']:
            self.member.addItem(result['names'][pos], pos)
        form.addRow('인형', self.member)
        self.fields = {}
        for key, label, initial in (('target_defense','대상 유효 방어력','0'),
                                    ('skill_multiplier','스킬 배율 (1 = 100%)','1'),
                                    ('cover_multiplier','엄폐 계수','1'),
                                    ('count','타격 횟수','1'),
                                    ('before_bonus','기존 기타 피해 증감 (%)','0'),
                                    ('after_bonus','추천 기타 피해 증감 (%)','0')):
            field = QLineEdit(initial)
            field.setMaxLength(32)
            self.fields[key] = field
            form.addRow(label, field)
        self.weakness = QComboBox()
        for i in range(3):
            self.weakness.addItem(str(i), i)
        form.addRow('약점 수', self.weakness)
        self.reviewed = QCheckBox('확인된 무기·세트 효과 적용 (합연산 가정)')
        self.reviewed.setToolTip('장착 인형의 직접 타격만 계산합니다. 다른 아군·소환물·자동 스택 변화·인형·키·리몰딩 효과는 미포함입니다. 기타 피해 증감에서 중복 입력하지 마세요. 방어력은 해당 무기 효과 적용 전 값입니다.')
        form.addRow(self.reviewed)
        self.hp = QLineEdit('1000')
        self.hp.setMaxLength(4)
        form.addRow('현재 체력 (1000 = 100%)', self.hp)
        self.element = QComboBox()
        for value, label in zip(ELEMENTS, ('물리','연소','전도','빙결','산성','탁류'), strict=True):
            self.element.addItem(label, value)
        form.addRow('피해 속성', self.element)
        self.kind = QComboBox()
        self.kind.addItem('단일', 'single')
        self.kind.addItem('범위', 'area')
        form.addRow('피해 유형', self.kind)
        self.out_of_turn = QCheckBox('턴 외 공격')
        self.shielded = QCheckBox('보호막 보유')
        self.melee = QCheckBox('근접 피해')
        for widget in (self.out_of_turn,self.shielded,self.melee):
            form.addRow(widget)
        self.status = QLabel()
        self.status.setWordWrap(True)
        form.addRow(self.status)
        self.extra_area = QWidget()
        self.extra_form = QFormLayout(self.extra_area)
        self.extra_fields = {}
        form.addRow(self.extra_area)
        scroll_body = QWidget()
        scroll_body.setLayout(form)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(scroll_body)
        root.addWidget(scroll, 3)
        button = QPushButton('비교 계산')
        button.clicked.connect(self.calculate)
        root.addWidget(button)
        self.output = QTextBrowser()
        self.output.setPlainText('공격력 계수, 기타 전투 공격력/치명 버프 및 기타 고정 피해 0을 가정합니다. 입력 조건은 직접 확인하세요.')
        root.addWidget(self.output, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self.member.currentIndexChanged.connect(self.refresh_reviewed)
        self.reviewed.toggled.connect(self.output.clear)
        self.reviewed.toggled.connect(self.update_context_controls)
        self.hp.textChanged.connect(self.output.clear)
        self.element.currentIndexChanged.connect(self.output.clear)
        self.kind.currentIndexChanged.connect(self.output.clear)
        for widget in (self.out_of_turn,self.shielded,self.melee):
            widget.toggled.connect(self.output.clear)
        self.refresh_reviewed()
        self.weakness.currentIndexChanged.connect(self.output.clear)
        for field in self.fields.values():
            field.textChanged.connect(self.output.clear)

    def update_context_controls(self):
        for widget in (self.hp,self.element,self.kind,self.out_of_turn,self.shielded,self.melee):
            widget.setEnabled(self.reviewed.isChecked())
        self.extra_area.setVisible(self.reviewed.isChecked() and bool(self.extra_fields))

    def refresh_reviewed(self):
        selection = self.result.get('reviewed_effect_selection', {}).get(self.member.currentData(), {})
        reasons = [selection.get(side, {}).get('reason', '효과 정보 없음') for side in ('before','after')
                   if 'weapon_skill_id' not in selection.get(side,{})]
        self.reviewed.setChecked(False)
        self.reviewed.setEnabled(not reasons)
        self.status.setText(' · '.join(dict.fromkeys(reasons)) if reasons else '장착 인형의 확인된 무기·세트 효과만 적용 가능')
        while self.extra_form.rowCount():
            self.extra_form.removeRow(0)
        self.extra_fields = {}
        if not reasons:
            for side,label in (('before','기존'),('after','추천')):
                fields = required_effect_state_fields(**selection[side])
                for key,(name,lo,hi) in fields.items():
                    if key == 'hit_weakness_count':
                        continue  # Use the shared weakness selector, never duplicate the input.
                    if lo is None:
                        field=QComboBox()
                        field.addItem('선택 필요',None)
                        field.addItem('예',True)
                        field.addItem('아니오',False)
                        field.currentIndexChanged.connect(self.output.clear)
                    else:
                        field=QLineEdit()
                        field.setMaxLength(5)
                        field.setPlaceholderText(f'{lo}~{hi}')
                        field.textChanged.connect(self.output.clear)
                    self.extra_fields[side,key]=(field,lo)
                    self.extra_form.addRow(f'{label} · {name}',field)
        self.update_context_controls()
        self.output.clear()

    def calculate(self):
        try:
            pos = self.member.currentData()
            pair = self.result['panel_details'][pos]
            value = {k: field.text().strip() for k, field in self.fields.items()}
            common = {k:value[k] for k in ('target_defense','skill_multiplier','cover_multiplier')}
            common.update(count=int(value['count']), weakness_count=self.weakness.currentData())
            for side in ('before','after'):
                common[side] = dict(attack_buff_percent=0, crit_rate_bonus_pp=0, crit_damage_bonus_pp=0,
                                    damage_bonus_percent=value[side+'_bonus'], fixed_damage=0)
            if self.reviewed.isChecked():
                selected = self.result['reviewed_effect_selection'][pos]
                state = dict(hp_permille=int(self.hp.text()),out_of_turn=self.out_of_turn.isChecked(),
                             damage_kind=self.kind.currentData(),element=self.element.currentData(),
                             shielded=self.shielded.isChecked(),melee=self.melee.isChecked())
                for side in ('before','after'):
                    extra = {}
                    for (owner,key),(field,lo) in self.extra_fields.items():
                        if owner != side:
                            continue
                        extra[key] = field.currentData() if lo is None else int(field.text())
                    if 'hit_weakness_count' in required_effect_state_fields(**selected[side]):
                        extra['hit_weakness_count'] = common['weakness_count']
                    common[side+'_context'] = dict(selected[side],state=dict(state,**extra))
                comparison = compare_effect_scenarios(**pair,hits=[common],revision=REVISION,stacking_model='assume_additive')
            else:
                comparison = compare_combat_scenarios(**pair, hits=[common])
        except (ValueError, TypeError, KeyError) as exc:
            self.output.clear()
            show_error(self, '계산 오류', exc)
            return
        totals = comparison['expected_total']
        lines = ['가정한 조건의 결과 (실제 피해량 미검증)',
                 '공격력 계수 · 기타 전투 공격력/치명 버프 및 고정 피해 0', '']
        for side, label in (('before','기존'),('after','추천')):
            stats, row = pair[side], comparison['groups'][0][side]
            lines.extend([f'{label}: 공격 {stats["attack"]:,.2f} · 치명률 {stats["crit_rate"]:,.2f}% · 치명 피해 {stats["crit_damage"]:,.2f}%',
                          f'일반 {row["normal_hit"]:,} / 치명 {row["critical_hit"]:,} / 기대 합계 {totals[side]:,.2f}'])
        lines.append(f'기대 합계 변화: {comparison["difference"]:+,.2f}')
        if comparison.get('effect_trace'):
            lines.extend(['','확인된 효과 부분 합계 (합연산 가정)'])
            for side,label in (('before','기존'),('after','추천')):
                effect = comparison['effect_trace'][0][side]
                lines.append(f'{label}: 피해 증감 {effect["assumed_additive_damage_percent"]:+,.1f}% · 공격력 {effect["assumed_attack_buff_percent"]:+,.1f}% · 치명률 {effect["assumed_crit_rate_bonus_pp"]:+,.1f}%p · 치명 피해 {effect["assumed_crit_damage_bonus_pp"]:+,.1f}%p · 방어 무시 {effect["assumed_defense_ignore_percent"]:,.1f}% · 고정 피해 {effect["assumed_fixed_damage"]:,}')
                separate = {'own_summon_damage':'자신 소환물 피해','own_summon_heal':'자신 소환물 치료',
                            'field_summon_damage':'전장 소환물 피해','release_heal':'주는 치료',
                            'accept_heal':'받는 치료','behit_damage':'받는 피해','aoe_behit_damage':'받는 범위 피해',
                            'shield_effect_rate':'보호막 부여','max_hp_bonus':'최대 체력',
                            'self_defense_bonus':'자신 방어력','target_heal_received':'대상 받는 치료',
                            'own_summon_water_damage':'자신 소환물 탁류 피해','own_summon_electric_damage':'자신 소환물 전도 피해',
                            'own_summon_crit_mult':'자신 소환물 치명 피해','stability_recovery_points':'응급 회복 안정 지수'}
                for item in effect['effects']:
                    if item['active'] and item['channel'] in separate:
                        magnitude = f'{item["points"]:+,}점' if "points" in item else f'{item["percent"]:+,.1f}%'
                        lines.append(f'{label} · 별도 효과: {separate[item["channel"]]} {magnitude} (피해 합계 제외)')
            lines.append('기타 인형·소환물·스킬·키·리몰딩·치료·받는 피해·스택 변화 및 발동 순서는 계산하지 않음')
        notices = self.result.get('combat_effect_changes', {}).get(pos, [])
        if notices:
            lines.extend(['', *notices])
        self.output.setPlainText('\n'.join(lines))
