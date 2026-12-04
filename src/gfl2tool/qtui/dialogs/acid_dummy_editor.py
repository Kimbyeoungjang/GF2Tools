"""Form-based editor for isolated account-derived research conditions."""
import json
from itertools import combinations
from pathlib import Path
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout,
                               QHBoxLayout, QInputDialog, QLabel, QLineEdit, QListWidget,
                               QPlainTextEdit, QPushButton)
from ...atomic_io import atomic_write_bytes
from ...services.doll_combat.acid_dummy_editor import (DOLL_NAMES, CONFIRMATIONS, NUMBER_FIELDS,
    INTEGER_FIELDS, choices, new_condition, build_condition, editor_bytes, sequence_editor_bytes, alternate_condition,
    loadout_template, preview_loadout)
from ...services.doll_combat.acid_stacking_research import SCALARS
from ...services.doll_combat.acid_dummy_multi_editor import burst_formula_template
from ...services.doll_combat.acid_matrix_dynamic import OPERANDS
from ...services.doll_combat.acid_dummy_effect_editor import effect_template, build_effect_sequence, effect_editor_bytes, extra_action_template, ultimate_recast_template
from ...services.doll_combat.acid_dummy_scope_editor import scope_choices
from ...services.combat_effect_rules import STATE_FIELDS
from ...services.combat_key_effects import key_effect_rules
from ..widgets import dialog_layout, show_error

FIELD_NAMES = dict(stage='스테이지', game_build='게임 빌드', final_attack='전투 공격력',
    target_defense='적 유효 방어력', base_bonus_percent='기본 피해 보너스 (%)',
    crit_rate_percent='치명률 (%)', crit_damage_percent='치명피해 (%)', weakness_count='약점 개수 (0~2)',
    cover_reduction_permille='엄폐 감소 (‰)', effective_resistance_raw='유효 저항 (‰)', hp='적 현재 HP', stability='적 안정 지수')
CONFIRM_NAMES = dict(coverage_confirmed='주 행동의 직접 타격 1회 및 측정 범위와 경계를 확인했습니다. 별도 연구 지원은 따로 지정합니다.',
    assume_no_external_changes='선언한 행동 외 다른 인형의 개입 및 외부 변화가 없습니다.', assume_no_death_effects='별도 사망 효과가 없습니다.',
    assume_independent_conditional_hits='치명타 조건부 독립 가정을 사용합니다.',
    operands_confirmed='전투 능력치·장비 발동·피해 보정 및 중복 제외를 확인했습니다.')


def _choice_text(c):
    return f"{DOLL_NAMES[c['doll_id']]} · {c['rank']}돌 · 슬롯 {c['position']} · 스킬 {c['skill_id']} · {c['element']} · {c['coefficient_permille']}‰"


class AcidDummyLoadoutDialog(QDialog):
    """Explicit per-hit gear state form; does not change the account."""
    def __init__(self, report, row, parent=None):
        super().__init__(parent)
        self.report, self.row = report, row
        self.value = None
        self.template = loadout_template(report, row)
        previous = row.get('loadout_profile', {})
        self.setWindowTitle('현재 장비의 타격별 효과 확인')
        root = dialog_layout(self, preferred=(790, 800), minimum=(580, 500))
        note = QLabel('장비 조건을 실제 타격 시점 기준으로 입력하세요. 참/거짓은 true/false, 수치는 정수로 입력합니다. '
                      '피해 종류는 single 또는 area입니다. 미확인 상태는 비워 두고 수동 보정 모드를 사용하세요.')
        note.setWordWrap(True)
        root.addWidget(note)
        labels = dict(hp_permille='공격자 HP 비율 (‰)', out_of_turn='행동 외 타격 (주 행동은 false)',
                      shielded='공격자 보호막', melee='근접 타격', damage_kind='피해 종류 (single/area)', target_boss='보스 대상')
        form = QFormLayout()
        self.fields = {}
        rules = {r['effect_id']: r for rows in key_effect_rules().values() for r in rows}
        for group in ('state', 'key_confirmations'):
            for key in self.template[group]:
                old = previous.get(group, {}).get(key)
                edit = QLineEdit('' if old is None else old if isinstance(old, str) else json.dumps(old))
                edit.setMaxLength(64)
                if group == 'state':
                    label = labels.get(key, STATE_FIELDS.get(key, (key,))[0])
                else:
                    rule = rules[key]
                    label = f"공용키 {key} · {rule['condition']} (최대 {rule['max_stacks']})"
                form.addRow(label, edit)
                self.fields[group, key] = edit
        root.addLayout(form)
        self.loadout_confirm = QCheckBox('CSV의 장착 상태가 실험 시점과 동일합니다.')
        self.overlap = QCheckBox('자동 계산 피해 계수는 기본 피해 보너스에서 제외했으며, 나머지 효과는 유효 능력치에 확인 반영했습니다.')
        root.addWidget(self.loadout_confirm)
        root.addWidget(self.overlap)
        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        root.addWidget(self.output, 1)
        buttons = QHBoxLayout()
        preview = QPushButton('계수 및 제외 효과 확인')
        self.apply_button = QPushButton('확인한 계수 연결')
        self.apply_button.setEnabled(False)
        cancel = QPushButton('취소')
        for button, fn in ((preview, self._preview), (self.apply_button, self._apply), (cancel, self.reject)):
            button.clicked.connect(fn)
            buttons.addWidget(button)
        root.addLayout(buttons)
        for edit in self.fields.values():
            edit.textChanged.connect(self._invalidate)
        self.loadout_confirm.toggled.connect(self._invalidate)
        self.overlap.toggled.connect(self._invalidate)
        self.pending = None

    def _invalidate(self, *_):
        self.pending = None
        self.apply_button.setEnabled(False)
        self.output.clear()

    def _preview(self):
        profile = dict(self.template, state={}, key_confirmations={}, confirmed_loadout=self.loadout_confirm.isChecked(),
                       confirmed_no_overlap=self.overlap.isChecked())
        try:
            for (group, key), edit in self.fields.items():
                value = edit.text().strip()
                profile[group][key] = value if key == 'damage_kind' else json.loads(value)
            resolved = preview_loadout(self.report, self.row, profile)
        except (ValueError, TypeError) as exc:
            show_error(self, '장비 효과 확인 실패', exc)
            return
        self.output.setPlainText(json.dumps({'적용 계수': resolved['terms'], '제외 효과': resolved['excluded']}, ensure_ascii=False, indent=2))
        self.pending = profile
        self.apply_button.setEnabled(True)

    def _apply(self):
        if self.pending is not None:
            self.value = self.pending
            self.accept()


class AcidDummyConditionDialog(QDialog):
    def __init__(self, report, row, parent=None):
        super().__init__(parent)
        self.report = report
        self.original = dict(row)
        self.loadout_profile = row.get('loadout_profile')
        self.value = None
        self.setWindowTitle('단일 타격 실험 조건 편집')
        root = dialog_layout(self, preferred=(760, 840), minimum=(590, 680))
        title = QLabel(next(_choice_text(c) for c in choices(report)
                            if (c['doll_id'], c['skill_id']) == (row['doll_id'], row['skill_id'])))
        title.setWordWrap(True)
        root.addWidget(title)
        member = next(m for m in report['members'] if m['doll_id'] == row['doll_id'])
        gear = member['loadout']
        note = QLabel(f"계정 참조: 무기 {gear['weapon_skill_id']} · 세트 {gear['set_skill_id']} · 공용키 {gear['common_key_ids']} · 리몰딩 {gear['effective_remolding_ids']}\n"
                      '장비 발동은 자동 적용하지 않습니다. 이 행의 별도 피해 및 자동 후속 행동은 범위 밖입니다.')
        note.setWordWrap(True)
        root.addWidget(note)
        form = QFormLayout()
        self.fields = {}
        for field in ('stage', 'game_build') + NUMBER_FIELDS + INTEGER_FIELDS:
            edit = QLineEdit(row[field])
            edit.setMaxLength(128)
            self.fields[field] = edit
            form.addRow(FIELD_NAMES[field], edit)
        self.no_resistance = QCheckBox('유효 저항 없음 (배율 1)')
        self.no_resistance.setChecked(row['no_resistance'])
        form.addRow(self.no_resistance)
        self.broken = QComboBox()
        for label, value in [('선택 필요', None), ('미붕괴', False), ('붕괴', True)]:
            self.broken.addItem(label, value)
        self.broken.setCurrentIndex(0 if row['broken'] is None else 2 if row['broken'] else 1)
        form.addRow('타격 전 안정 붕괴', self.broken)
        self.scope = QComboBox()
        self.scope.addItem('계산 피해 (초과 피해 포함)', 'predicted_damage')
        self.scope.addItem('유효 HP 감소량', 'effective_hp_loss')
        self.scope.setCurrentIndex(self.scope.findData(row['damage_scope']))
        form.addRow('측정 범위', self.scope)
        root.addLayout(form)
        note = QLabel('추가 보정: 한 줄에 계열:원시 천분율 (예: hit_damage:100). 허용 계열: '+', '.join(SCALARS))
        note.setWordWrap(True)
        root.addWidget(note)
        self.terms = QPlainTextEdit(row['terms'])
        self.terms.setMaximumHeight(100)
        root.addWidget(self.terms)
        gear_buttons = QHBoxLayout()
        self.gear_button = QPushButton('장비 발동 조건 연결')
        self.clear_gear_button = QPushButton('장비 연결 해제')
        for button, fn in ((self.gear_button, self._edit_gear), (self.clear_gear_button, self._clear_gear)):
            button.clicked.connect(fn)
            gear_buttons.addWidget(button)
        root.addLayout(gear_buttons)
        self.gear_status = QLabel()
        self.gear_status.setWordWrap(True)
        root.addWidget(self.gear_status)
        self._gear_status()
        self.confirm = {}
        for field in CONFIRMATIONS:
            check = QCheckBox(CONFIRM_NAMES[field])
            check.setChecked(row[field])
            root.addWidget(check)
            self.confirm[field] = check
        for edit in self.fields.values():
            edit.textChanged.connect(self._invalidate)
        self.terms.textChanged.connect(self._invalidate)
        self.broken.currentIndexChanged.connect(self._invalidate)
        self.scope.currentIndexChanged.connect(self._invalidate)
        self.no_resistance.toggled.connect(self._invalidate)
        buttons = QHBoxLayout()
        for label, fn in [('조건 확인', self._accept_condition), ('취소', self.reject)]:
            button = QPushButton(label)
            button.clicked.connect(fn)
            buttons.addWidget(button)
        root.addLayout(buttons)

    def _invalidate(self, *_):
        for check in self.confirm.values():
            check.setChecked(False)

    def _current_row(self):
        row = dict(self.original, **{k: v.text().strip() for k, v in self.fields.items()})
        row.update(broken=self.broken.currentData(), damage_scope=self.scope.currentData(),
                   terms=self.terms.toPlainText(), no_resistance=self.no_resistance.isChecked(),
                   **{k: v.isChecked() for k, v in self.confirm.items()})
        row.pop('loadout_profile', None)
        if self.loadout_profile is not None:
            row['loadout_profile'] = self.loadout_profile
        return row

    def _gear_status(self):
        linked = self.loadout_profile is not None
        self.clear_gear_button.setEnabled(linked)
        self.terms.setReadOnly(linked)
        self.gear_status.setText('장비 계수 연동 중: 수동 추가 보정 불가' if linked else '수동 피해 보정 모드')

    def _edit_gear(self):
        row = self._current_row()
        if row['terms'].strip() or row['broken'] is None:
            show_error(self, '장비 연결 실패', ValueError('수동 보정을 비우고 타격 상태를 먼저 선택하세요.'))
            return
        try:
            dialog = AcidDummyLoadoutDialog(self.report, row, self)
        except (ValueError, TypeError) as exc:
            show_error(self, '장비 연결 실패', exc)
            return
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.loadout_profile = dialog.value
            self._gear_status()
            self._invalidate()

    def _clear_gear(self):
        self.loadout_profile = None
        self._gear_status()
        self._invalidate()

    def _accept_condition(self):
        row = self._current_row()
        try:
            build_condition(self.report, row, 1)
        except (ValueError, TypeError) as exc:
            show_error(self, '조건 확인 실패', exc)
            return
        self.value = row
        self.accept()


class AcidDummyEditorDialog(QDialog):
    def __init__(self, report, *, use_panel_candidates=False, parent=None):
        super().__init__(parent)
        self.report = report
        self.use_panel_candidates = use_panel_candidates
        self.rows = []
        self.turns = []
        self.effects = None
        self.damage_filter = None
        self.raw = None
        self.setWindowTitle('계정 기반 허수아비 전투 조건 편집')
        root = dialog_layout(self, preferred=(880, 720), minimum=(620, 520))
        note = QLabel('현재 돌파의 검토된 스킬만 선택합니다. 최대 6개 독립 단일 타격 조건을 구성합니다. '
                      '같은 스킬의 다른 조건도 추가 가능합니다. 고정 연속 행동 모드는 한 실험으로 묶습니다. 계정 패널 후보는 전투 실측값이 아닙니다.')
        note.setWordWrap(True)
        root.addWidget(note)
        self.list = QListWidget()
        root.addWidget(self.list, 1)
        controls = QHBoxLayout()
        self.add_button = QPushButton('인형·스킬 선택 및 추가')
        self.edit_button = QPushButton('선택 조건 수정')
        self.remove_button = QPushButton('선택 조건 제거')
        for button, fn in ((self.add_button, self.add_row), (self.edit_button, self.edit_row), (self.remove_button, self.remove_row)):
            button.clicked.connect(fn)
            controls.addWidget(button)
        root.addLayout(controls)
        self.sequence = QCheckBox('고정 연속 행동 (적 1기, 최대 6행동, 턴별 인형 주 행동 1회)')
        root.addWidget(self.sequence)
        sequence_controls = QHBoxLayout()
        self.turn_button = QPushButton('선택 행동 턴 지정')
        self.up_button = QPushButton('위로')
        self.down_button = QPushButton('아래로')
        for button, fn in ((self.turn_button, self.set_turn), (self.up_button, self.move_up), (self.down_button, self.move_down)):
            button.clicked.connect(fn)
            sequence_controls.addWidget(button)
        root.addLayout(sequence_controls)
        profile_controls = QHBoxLayout()
        self.alternate_button = QPushButton('반대 붕괴 상태 보정 편집')
        self.clear_alternate_button = QPushButton('반대 상태 보정 제거')
        for button, fn in ((self.alternate_button, self.edit_alternate), (self.clear_alternate_button, self.clear_alternate)):
            button.clicked.connect(fn)
            profile_controls.addWidget(button)
        root.addLayout(profile_controls)
        effect_controls = QHBoxLayout()
        self.effect_button = QPushButton('지원·강산 연구 설정 편집 (JSON)')
        self.clear_effect_button = QPushButton('연구 설정 제거')
        self.effect_status = QLabel('직접 타격만')
        self.effect_button.clicked.connect(self.edit_effects)
        self.clear_effect_button.clicked.connect(self.clear_effects)
        for widget in (self.effect_button, self.clear_effect_button, self.effect_status):
            effect_controls.addWidget(widget)
        root.addLayout(effect_controls)
        scope_controls = QHBoxLayout()
        self.scope_button = QPushButton('분리 피해 범위 선택')
        self.scope_clear = QPushButton('전체 피해로 복귀')
        self.scope_status = QLabel('전체 피해')
        self.scope_status.setWordWrap(True)
        self.scope_button.clicked.connect(self.edit_damage_scope)
        self.scope_clear.clicked.connect(self.clear_damage_scope)
        for widget in (self.scope_button, self.scope_clear, self.scope_status):
            scope_controls.addWidget(widget)
        root.addLayout(scope_controls)
        self.scope_confirm = QCheckBox('선택한 분리 피해를 실제로 동일한 경계·집계 방식으로 측정할 수 있다고 확인했습니다. (미확인 시 예측만)')
        root.addWidget(self.scope_confirm)
        self.scope_confirm.toggled.connect(self._scope_confirmation_changed)
        self.sequence_confirm = QCheckBox('선언 순서·초기 적 상태 동일·상태별 보정값이 모든 해당 분기에서 유효함을 확인했습니다.')
        root.addWidget(self.sequence_confirm)
        sequence_note = QLabel('각 행의 HP·안정 지수·붕괴는 공통 초기 상태입니다. 반대 상태 보정을 추가하지 않으면 양쪽에 동일 보정이 적용됩니다. 기본 모드는 직접 타격만 포함합니다. 별도 연구 설정으로 선언 지원과 명목 강산 원장을 연결할 수 있습니다. 독성 수명·강산 틱은 별도 다중 턴 연구 설정으로 선택합니다. 다중 적 사망 폭발과 조건부 추가 행동은 별도 연구 설정에서 선택할 수 있습니다. 추가 행동은 턴 내 순서 탐색이며 예측 전용입니다. 연구 모드는 적 전멸 시 종료할 수 있습니다.')
        sequence_note.setWordWrap(True)
        root.addWidget(sequence_note)
        self.sequence.toggled.connect(self._sequence_changed)
        self.sequence_confirm.toggled.connect(self._sync)
        self.independent = QCheckBox('독립·동일분포 반복 가정 확인 (게임 독립성 미검증)')
        root.addWidget(self.independent)
        form = QFormLayout()
        self.error = QLineEdit('1/20')
        self.error.setMaxLength(32)
        self.max_runs = QLineEdit('200')
        self.max_runs.setMaxLength(3)
        form.addRow('전체 허용 오류 확률 (분수)', self.error)
        form.addRow('조건당 반복 상한 (1~200)', self.max_runs)
        root.addLayout(form)
        buttons = QHBoxLayout()
        self.save_button = QPushButton('완성 조건 JSON 저장')
        self.plan_button = QPushButton('실험 계획 생성')
        cancel = QPushButton('취소')
        for button, fn in ((self.save_button, self.save_input), (self.plan_button, self.prepare), (cancel, self.reject)):
            button.clicked.connect(fn)
            buttons.addWidget(button)
        root.addLayout(buttons)
        self.list.currentRowChanged.connect(self._sync)
        self.independent.toggled.connect(self._sync)
        self._sync()

    def _sync(self, *_):
        selected = 0 <= self.list.currentRow() < len(self.rows)
        self.add_button.setEnabled(len(self.rows) < 6 and bool(choices(self.report)))
        self.edit_button.setEnabled(selected and 'alternate' not in self.rows[self.list.currentRow()])
        self.edit_button.setToolTip('상태별 보정이 있으면 먼저 반대 상태 보정을 제거하세요.')
        self.remove_button.setEnabled(selected)
        sequence = self.sequence.isChecked()
        self.turn_button.setEnabled(sequence and selected)
        self.up_button.setEnabled(sequence and selected and self.list.currentRow() > 0)
        self.down_button.setEnabled(sequence and selected and self.list.currentRow() < len(self.rows)-1)
        self.sequence_confirm.setEnabled(sequence)
        self.effect_button.setEnabled(sequence and len(self.rows) >= 2)
        self.clear_effect_button.setEnabled(self.effects is not None)
        defense = ((self.effects or {}).get('acid') or {}).get('defense_research')
        burst_formula = (((self.effects or {}).get('acid') or {}).get('multi_target') or {}).get('formula')
        fallback = (((self.effects or {}).get('acid') or {}).get('multi_target') or {}).get('fallback')
        self.effect_status.setText(('다중 적 독성·사망 폭발 연구' + (' · 사망 대상 대체' if fallback is not None else '') + (' · 폭발 공식' if burst_formula is not None else '') + (' · 방어 가설 3종' if defense is not None else '')) if 'multi_target' in ((self.effects or {}).get('acid') or {}) else
                                   ('독성 수명·강산 틱 연구' + (' · 방어 가설 3종' if defense is not None else '')) if 'lifecycle' in ((self.effects or {}).get('acid') or {}) else
                                   '강산 방어 가설 3종 비교' if defense is not None else
                                   '지원·강산 연구 설정 확인됨' if self.effects is not None else '직접 타격만')
        extra = 'extra_actions' in (self.effects or {})
        if extra:
            self.effect_status.setText(self.effect_status.text()+' · 추가 행동 (예측 전용)')
        self.sequence_confirm.setText('선언 행동·공통 초기 상태·순서 독립 피해 입력 확인 (추가 행동 탐색)' if extra else '선언 순서·초기 적 상태 동일·상태별 보정값이 모든 해당 분기에서 유효함을 확인했습니다.')
        self.scope_button.setEnabled(sequence and len(self.rows) >= 2)
        self.scope_clear.setEnabled(self.damage_filter is not None)
        self.scope_confirm.setEnabled(sequence and self.damage_filter is not None and not extra)
        self.scope_status.setText(self._scope_text(self.damage_filter) if self.damage_filter else '전체 피해')
        self.alternate_button.setEnabled(sequence and selected)
        self.clear_alternate_button.setEnabled(selected and 'alternate' in self.rows[self.list.currentRow()])
        ready = bool(self.rows) and self.independent.isChecked()
        if sequence:
            ready = ready and len(self.rows) >= 2 and self.sequence_confirm.isChecked()
        elif any('alternate' in row for row in self.rows):
            ready = False
        self.save_button.setEnabled(ready)
        self.plan_button.setEnabled(ready)

    def _refresh(self, index):
        self.effects = None
        self.damage_filter = None
        self.scope_confirm.setChecked(False)
        self.list.clear()
        # Older callers may supply isolated rows directly.
        if len(self.turns) != len(self.rows):
            self.turns = [1]*len(self.rows)
        for turn, row in zip(self.turns, self.rows):
            prefix = f"{turn}턴 · " if self.sequence.isChecked() else ""
            profile = " · 상태별 보정" if "alternate" in row else ""
            if "loadout_profile" in row:
                profile += " · 장비 연결"
            self.list.addItem(prefix+f"{DOLL_NAMES[row['doll_id']]} · {row['skill_id']} · {row['stage']} · 공격 {row['final_attack']} / 방어 {row['target_defense']}"+profile)
        if self.rows:
            self.list.setCurrentRow(min(index, len(self.rows)-1))
        self.sequence_confirm.setChecked(False)
        self.independent.setChecked(False)
        self._sync()

    def add_row(self):
        available = choices(self.report)
        if not available or len(self.rows) >= 6:
            return
        labels = [_choice_text(c) for c in available]
        selected, ok = QInputDialog.getItem(self, '인형 및 스킬 선택', '현재 돌파 검토 스킬', labels, 0, False)
        if not ok:
            return
        c = available[labels.index(selected)]
        row = new_condition(self.report, c['doll_id'], c['skill_id'], use_panel_candidates=self.use_panel_candidates)
        if self.sequence.isChecked() and self.rows:
            # Prefill only shared initial/protocol fields; all confirmations stay false.
            for field in ('stage', 'game_build', 'damage_scope', 'hp', 'stability', 'broken'):
                row[field] = self.rows[0][field]
        dialog = AcidDummyConditionDialog(self.report, row, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.rows.append(dialog.value)
            self.turns.append(self.turns[-1] if self.turns else 1)
            self._refresh(len(self.rows)-1)

    def edit_row(self):
        index = self.list.currentRow()
        if 0 <= index < len(self.rows) and 'alternate' not in self.rows[index]:
            base = self.rows[index]
            dialog = AcidDummyConditionDialog(self.report, base, self)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.rows[index] = dialog.value
                self._refresh(index)

    def edit_alternate(self):
        index = self.list.currentRow()
        if not self.sequence.isChecked() or not 0 <= index < len(self.rows):
            return
        row = self.rows[index]
        base = {k: v for k, v in row.items() if k != 'alternate'}
        alternate = row.get('alternate')
        if alternate is None:
            alternate = dict(base, broken=not base['broken'], **dict.fromkeys(CONFIRMATIONS, False))
            alternate.pop('loadout_profile', None)
        dialog = AcidDummyConditionDialog(self.report, alternate, self)
        dialog.setWindowTitle('반대 안정 붕괴 상태의 유효 피해 보정')
        for field in ('stage', 'game_build', 'hp', 'stability'):
            dialog.fields[field].setReadOnly(True)
        dialog.broken.setEnabled(False)
        dialog.scope.setEnabled(False)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            try:
                alternate_condition(self.report, base, dialog.value)
            except (ValueError, TypeError) as exc:
                show_error(self, '반대 상태 보정 확인 실패', exc)
                return
            self.rows[index] = dict(base, alternate=dialog.value)
            self._refresh(index)

    def clear_alternate(self):
        index = self.list.currentRow()
        if 0 <= index < len(self.rows) and 'alternate' in self.rows[index]:
            self.rows[index] = {k: v for k, v in self.rows[index].items() if k != 'alternate'}
            self._refresh(index)

    def remove_row(self):
        index = self.list.currentRow()
        if 0 <= index < len(self.rows):
            self.rows.pop(index)
            self.turns.pop(index)
            self._refresh(index)

    def _sequence_changed(self, *_):
        self._refresh(self.list.currentRow())

    def set_turn(self):
        index = self.list.currentRow()
        if 0 <= index < len(self.rows):
            value, ok = QInputDialog.getInt(self, '행동 턴', '턴 (1~6)', self.turns[index], 1, 6)
            if ok:
                self.turns[index] = value
                self._refresh(index)

    def _move(self, offset):
        index = self.list.currentRow()
        other = index+offset
        if 0 <= index < len(self.rows) and 0 <= other < len(self.rows):
            self.rows[index], self.rows[other] = self.rows[other], self.rows[index]
            self.turns[index], self.turns[other] = self.turns[other], self.turns[index]
            self._refresh(other)

    def move_up(self):
        self._move(-1)

    def move_down(self):
        self._move(1)

    def edit_effects(self):
        try:
            if self.effects is None:
                modes = ['지원 공격', '강산 원장', '지원 공격 + 강산 원장', '독성 수명·강산 틱', '지원 공격 + 독성 수명·강산 틱']
                mode, ok = QInputDialog.getItem(self, '연구 효과 선택', '명시적 조건 연구', modes, 0, False)
                if not ok:
                    return
                count = 1
                if mode in modes[3:]:
                    count, ok = QInputDialog.getInt(self, '연구 대상 수', '적 수 (2~3기는 고정 대상·사망 폭발 연구)', 1, 1, 3)
                    if not ok:
                        return
                value = effect_template(self.report, self.rows, self.turns, support=mode in (modes[0], modes[2], modes[4]), acid=mode != modes[0], lifecycle=mode in modes[3:], target_count=count)
                if count > 1:
                    burst_modes = ['고정 피해', '공식 · 고정 방어', '공식 · 경계 강산 방어']
                    burst, ok = QInputDialog.getItem(self, '사망 폭발 연구', '피해 입력 방식', burst_modes, 0, False)
                    if not ok:
                        return
                    if burst != burst_modes[0]:
                        multi = value['acid']['multi_target']
                        multi['damage'] = []
                        multi['formula'] = burst_formula_template(count, dynamic=burst == burst_modes[2])
                    target_modes = ['고정 대상', '사망 대상만 명시 순서로 대체']
                    target_mode, ok = QInputDialog.getItem(self, '공격 대상 연구', '대상 선택 방식', target_modes, 0, False)
                    if not ok:
                        return
                    if target_mode == target_modes[1]:
                        value['acid']['multi_target']['fallback'] = dict(assume_first_alive_legal=False,
                            choices=[dict(base_case_id=None,target_id=None,operands=[dict.fromkeys(OPERANDS),dict.fromkeys(OPERANDS)])])
                        if value['support'] is not None:
                            choice = value['acid']['multi_target']['fallback']['choices'][0]
                            choice['base_case_id'] = value['support']['rules'][0]['source_case_id']
                            choice['support'] = dict(enabled=False)
                has_fallback = bool(((value.get('acid') or {}).get('multi_target') or {}).get('fallback'))
                extra_modes = ['사용 안 함']
                if not has_fallback:
                    extra_modes += ['명시적 추가 행동 가설', '클루카이 결전기 재시전 가설']
                if count > 1:
                    extra_modes.append('추가 행동 및 사망 대상 대체 가설')
                extra_mode, ok = QInputDialog.getItem(self, '추가 행동 연구', '턴 내 순서 탐색 (실측 검정 제외)', extra_modes, 0, False)
                if not ok:
                    return
                if extra_mode == '명시적 추가 행동 가설':
                    value['extra_actions'] = extra_action_template()
                elif extra_mode == '클루카이 결전기 재시전 가설':
                    value['extra_actions'] = ultimate_recast_template(self.rows, target_count=count)
                elif extra_mode == '추가 행동 및 사망 대상 대체 가설':
                    value['extra_actions'] = extra_action_template()
                    value['extra_actions']['assume_first_alive_fallback'] = False
                    value['extra_actions']['grants'][0]['fallback'] = [dict(target_id=None,operands=[dict.fromkeys(OPERANDS),dict.fromkeys(OPERANDS)],support=None)]
                if count > 1 and value['support'] is not None and value['support']['leap']:
                    leap_modes = ['중심 대상만', '명시 추가 대상 (예측 전용)']
                    leap_mode, ok = QInputDialog.getItem(self, '도약 지원 범위 연구', '도약 지원 대상 가정', leap_modes, 0, False)
                    if not ok:
                        return
                    if leap_mode == leap_modes[1]:
                        value['support']['declared_leap_area'] = dict(assume_declared_targets=False,
                            rules=[dict(source_case_id=r['source_case_id'], targets=[dict(target_id=None,
                                operands=[dict.fromkeys(OPERANDS),dict.fromkeys(OPERANDS)])]) for r in value['support']['rules']])
            else:
                value = self.effects
            text, ok = QInputDialog.getMultiLineText(self, '지원·강산 연구 설정',
                '자원 규칙과 지원 미붕괴/붕괴 유효 피해 입력. null 저항은 저항 없음. enabled 및 확인 항목은 명시적으로 지정하세요. 강산 기본은 명목 원장. 클루카이 2돌 이상 defense_research를 {"assume_base_defense_excludes_strong_acid": true, "assume_action_start_snapshot": true}로 입력하면 미적용/단일/중첩 방어 가설을 비교합니다. 모든 직접·지원 방어력 입력은 강산 제외 값이어야 합니다. 직접·지원 방어 가설은 틱 및 폭발 공식과 독립입니다. 폭발 formula 사용 시 damage=[] 및 전체 대상 미붕괴/붕괴 유효 입력을 확인하세요. critical=null과 crit_rate_percent를 입력하면 독립 치명타 분기, 고정 치명타는 crit_rate_percent 필드를 삭제하고 critical=true/false로 지정합니다. 모든 타격이 고정 치명타이면 assume_independent_death_hits도 삭제하세요. 동적 폭발 방어는 single_percent/per_stack_percent 및 경계 스냅샷 가정을 확인하세요. 5돌 독성 추가 보너스는 자동 적용하지 않습니다. 독성 수명 연구는 각 턴 사이 적 행동 종료 1회와 수명 감소 1회를 가정합니다. tick_order는 tick_first/grant_first, duration_order는 before_action_end/after_action_end, factor_permille은 명시 배율입니다. 마지막 아군 행동 이후 틱은 제외합니다. 다중 대상: 대상 1은 기존 초기 상태, 추가 대상은 별도 초기 상태, 행동별 고정 대상 번호·전체 거리·방향별 명시 폭발 피해 또는 공식과 전파 순서를 입력합니다. confirmed_static_death_chain은 고정 거리 및 연쇄 순서 가정입니다. 각 턴 사이 대상 번호 오름차순으로 자기 대상 틱 및 수명 감소를 처리합니다. fallback을 추가하면 원래 대상 사망 시 choices 배열의 첫 생존 대상만 공격합니다. assume_first_alive_legal, base_case_id(1부터 행동 순번), target_id 및 미붕괴/붕괴 operands 두 개를 확인하세요. 지원 선택 시 대체 범위 공격마다 support={"enabled": false} 또는 enabled=true, moved_before 및 normal 미붕괴/붕괴 피해 입력을 명시하세요. 도약 장착 시 leap 입력도 필요합니다. 지원 불가능한 스킬은 support 필드를 삭제하세요. extra_actions는 순서 독립 피해 및 필수 일반 비용 가정의 예측 전용입니다. grants에 source_case_id, trigger(cast_complete/direct_target_killed), recipient_doll_id, 등록 skill_id, target_id, 두 operands 및 support(null 또는 명시 규칙)를 입력하세요. 결전기 재시전은 trigger=ultimate_recast, recast_resource_mode=normal_cost 또는 normal_cost_ignore_cooldown, ultimate_area의 모든 후보 범위·보스·피해 입력과 가정을 확인하세요. 독성 수명 필수. 6돌은 global_ultimate의 참조 공격력, 전체 중심별 틱 범위·배율, 자기 자신을 포함한 모든 방향의 강제 폭발 피해 및 가정을 명시하세요. 일반 사망 폭발과 별개 입력이며 틱은 적 행동 종료나 수명 감소를 발생시키지 않습니다. 동적 강산 방어는 제외합니다. 추가 행동 대상 대체는 2~3기 독성 수명에서 assume_first_alive_fallback=true와 grants별 fallback 배열(target_id, 두 operands, support)을 사용합니다. 주 행동 대체와 함께 가능하나 결전기 재시전 및 동적 직접 방어는 제외합니다. 도약 범위 declared_leap_area는 예측 전용입니다. assume_declared_targets=true 및 활성 지원 출발 ID별 rules가 필요합니다. 비활성 출발은 삭제하고 추가 대상이 없는 출발은 targets=[]로 지정하세요. 대상별 operands 두 개를 입력하세요. 출발 ID: 주 행동 1부터, 주 대체 31부터, 추가 행동 21부터, 추가 대체 91부터. 동적 직접 방어와 혼용 불가. 실제 사거리·자동전투 정책 미확정. 타격별 입력은 모든 해당 분기에 유효해야 하며 적 전멸 시 종료를 허용합니다.',
                json.dumps(value, ensure_ascii=False, indent=2))
            if not ok:
                return
            if len(text.encode('utf-8')) > 256*1024:
                raise ValueError('연구 설정 크기 제한 초과')
            value = json.loads(text)
            build_effect_sequence(self.report, self.rows, self.turns, value, confirm_fixed_sequence=True)
        except (ValueError, TypeError) as exc:
            show_error(self, '연구 설정 확인 실패', exc)
            return
        self.effects = value
        self.damage_filter = None
        self.scope_confirm.setChecked(False)
        self.sequence_confirm.setChecked(False)
        self.independent.setChecked(False)
        self._sync()

    def clear_effects(self):
        self.effects = None
        self.damage_filter = None
        self.scope_confirm.setChecked(False)
        self.sequence_confirm.setChecked(False)
        self.independent.setChecked(False)
        self._sync()

    @staticmethod
    def _scope_text(scope):
        labels = dict(turn='턴', doll_id='인형', skill_id='스킬', source='출처')
        source_names = dict(declared_cast='주 행동 직접 타격', hypothetical_skill_choice='대체 대상 직접 타격', hypothetical_extra_action='조건부 추가 행동', ultimate_secondary='결전기 추가 대상', hypothetical_peritya_support='페리티아 지원', strong_acid_tick='강산 틱 (다음 턴 경계)', toxic_death_burst='독성 사망 폭발')
        return ' · '.join(f"{labels[k]} {DOLL_NAMES.get(v, v) if k == 'doll_id' else source_names.get(v, v) if k == 'source' else v}"
                          for k, v in scope.items())

    def _scope_confirmation_changed(self, *_):
        self.independent.setChecked(False)
        self._sync()

    def edit_damage_scope(self):
        # Only combinations of the same declared receipt key can be selected.
        options = {}
        for key in scope_choices(self.rows, self.turns, self.effects):
            for size in range(1, len(key)+1):
                for fields in combinations(key, size):
                    scope = {k: key[k] for k in fields}
                    options[self._scope_text(scope)] = scope
        if not options:
            return
        labels = sorted(options, key=lambda label: (len(options[label]), label))
        selected, ok = QInputDialog.getItem(self, '분리 피해 선택', '선언된 피해 기록의 교집합 (실제 집계 별도 확인)', labels, 0, False)
        if ok:
            self.damage_filter = options[selected]
            self.scope_confirm.setChecked(False)
            self.independent.setChecked(False)
            self._sync()

    def clear_damage_scope(self):
        self.damage_filter = None
        self.scope_confirm.setChecked(False)
        self.independent.setChecked(False)
        self._sync()

    def _bytes(self):
        if self.sequence.isChecked() and self.effects is not None:
            return effect_editor_bytes(self.report, self.rows, self.turns, self.effects,
                confirm_fixed_sequence=self.sequence_confirm.isChecked(),
                damage_filter=self.damage_filter, assume_receipt_counter_matches=self.scope_confirm.isChecked(),
                assume_independent_runs=self.independent.isChecked(),
                error_probability=self.error.text().strip(), max_runs=int(self.max_runs.text()))
        if self.sequence.isChecked():
            return sequence_editor_bytes(self.report, self.rows, self.turns,
                confirm_fixed_sequence=self.sequence_confirm.isChecked(),
                damage_filter=self.damage_filter, assume_receipt_counter_matches=self.scope_confirm.isChecked(),
                assume_independent_runs=self.independent.isChecked(),
                error_probability=self.error.text().strip(), max_runs=int(self.max_runs.text()))
        return editor_bytes(self.report, self.rows, assume_independent_runs=self.independent.isChecked(),
                            error_probability=self.error.text().strip(), max_runs=int(self.max_runs.text()))

    def save_input(self):
        try:
            raw = self._bytes()
            path, _ = QFileDialog.getSaveFileName(self, '완성 조건 JSON 저장', 'gf2-dummy-conditions.json', 'JSON (*.json)')
            if path:
                atomic_write_bytes(Path(path), raw)
        except (ValueError, TypeError, OSError) as exc:
            show_error(self, '조건 저장 실패', exc)

    def prepare(self):
        try:
            self.raw = self._bytes()
        except (ValueError, TypeError) as exc:
            show_error(self, '조건 확인 실패', exc)
            return
        self.accept()
