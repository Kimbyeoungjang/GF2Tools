"""Manual static calculators; never claim missing account state is imported."""
from PySide6.QtWidgets import QDialog, QVBoxLayout, QFormLayout, QComboBox, QSpinBox, QLabel, QTextBrowser, QTabWidget, QWidget, QDialogButtonBox, QCheckBox, QDoubleSpinBox, QHBoxLayout, QPushButton
from ... import reference
from ...services.account_reference import core_stats, doll_level_stats, phenomena_for_doll, support_base, support_stage, progression_reference
from ...services.equipment_planner import OBJECTIVES, contribution_summary, scenario_totals, scenario_audit, suggest_parts
from ...services.tactic_equipment import ImportedEquipmentStore
from ...services.dolls import expand_linked_owned_doll_rows
from ...services.account_captures import current_capture
from ...services.support_capture import support_inventory_summary
from ...services.support_allocation import suggest_support_chips
from ...services.observed_helix import decode_helix_state, format_observed_helix, analyze_skill_observation, format_skill_observation, format_skill_entries
from ...services.costume_part_state import format_costume_parts
from ..rich_text import game_markup_to_plain_text
from ..app_settings import AppSettings
from .part_allocation import PartAllocationWidget
from .key_allocation import KeyAllocationWidget
from .panel_calculation import AccountPanelWidget

class AccountCalculatorDialog(QDialog):

    def __init__(self, repo, parent=None, doll_id=None, *, section=None):
        super().__init__(parent)
        self._embedded = section is not None
        self.developer = AppSettings().developer_mode()
        self.setWindowTitle('능력치 계산')
        self.resize(780, 760)
        self.payload = reference.account_reference()
        self.imported = ImportedEquipmentStore(repo).load()
        capture = current_capture(repo)
        captured_document = capture['document'] if capture and not capture['stale'] else None
        self.captured_dolls = (captured_document or {}).get('sections', {}).get('dolls', {}).get('rows', {})
        self.support_capture = support_inventory_summary(captured_document)
        self.captured_document = captured_document
        self.support_observation = None
        self.support_requires_exact = bool(capture and capture.get('source_schema') in ('exporter-v35/35', 'exporter-v35/36'))
        if self.support_requires_exact:
            from ...services.support_observations import SupportObservations
            try:
                self.support_observation = SupportObservations.from_repo(repo)
            except (ValueError, OSError, KeyError, TypeError):
                pass
        root = QVBoxLayout(self)
        tabs = QTabWidget()
        root.addWidget(tabs)
        if not self.payload.get('items'):
            root.addWidget(QLabel('데이터 동기화에서 최신 프로그램 데이터를 설치하세요.'))
        p = QWidget()
        layout = QVBoxLayout(p)
        form = QFormLayout()
        purpose = QLabel('인형·코어의 성장에 따른 기본 능력치를 비교합니다. 실제 장착 능력치는 계정 능력치 탭, 장비 배분은 제대 편성을 사용하세요.')
        purpose.setWordWrap(True)
        layout.addWidget(purpose)
        layout.addLayout(form)
        self.doll = QComboBox()
        owned = {int(r['doll_id']): int(r['level']) for r in expand_linked_owned_doll_rows(repo.rows('dolls'))}
        self.owned = owned
        names = {**reference.bundled_doll_display_names(), **reference.dolls()}
        for row in self.payload.get('core_links', []):
            did = row['id']
            self.doll.addItem(str(names.get(did) or f'인형 {did}'), did)
        if doll_id is not None:
            i = self.doll.findData(doll_id)
            if i >= 0:
                self.doll.setCurrentIndex(i)
        self.doll_level = QSpinBox()
        self.doll_level.setRange(1, 60)
        self.core_level = QSpinBox()
        self.core_level.setRange(0, 60)
        self.core_level.setSpecialValueText("미입력")
        from .doll_picker import doll_combo_picker
        selector, self.doll_picker = doll_combo_picker(repo, self.doll, self, include_unowned=True)
        form.addRow('인형', selector)
        form.addRow('인형 레벨', self.doll_level)
        form.addRow('코어 레벨', self.core_level)
        if self.captured_dolls:
            from PySide6.QtWidgets import QHBoxLayout, QPushButton
            core_capture_row = QHBoxLayout()
            self.captured_core_note = QLabel('미수집')
            core_capture_row.addWidget(self.captured_core_note)
            self.apply_captured_core = QPushButton('수집값 재적용')
            self.apply_captured_core.clicked.connect(self._apply_captured_core)
            core_capture_row.addWidget(self.apply_captured_core)
            form.addRow('수집 코어', core_capture_row)
            self.captured_affinity_note = QLabel('미수집')
            form.addRow('캡처 결합도', self.captured_affinity_note)
            self.captured_helix_note = QLabel('미수집')
            form.addRow('헬릭스', self.captured_helix_note)
            self.captured_helix_note.setWordWrap(True)
            self.captured_costume_note = QLabel('미수집')
            form.addRow('아바타 파츠', self.captured_costume_note)
            self.captured_expansion_note = QLabel('미수집')
            form.addRow('도약키 장착', self.captured_expansion_note)
            self.captured_skill_note = QLabel('미수집')
            skill_row = QHBoxLayout()
            skill_row.addWidget(self.captured_skill_note)
            skill_detail = QPushButton('상세')
            skill_detail.clicked.connect(self._show_captured_skill_details)
            skill_row.addWidget(skill_detail)
            form.addRow('스킬 설정', skill_row)
        self.promotion = QComboBox()
        self.promotion.addItem('미입력', 0)
        if self.payload.get('doll_class_stages'):
            self.promotion.addItem('레벨 기준 최소 승급 가정', -1)
            for stage in range(1, 6):
                self.promotion.addItem(f'{stage}단계 가정', stage)
        form.addRow('승급 (잠정)', self.promotion)
        self.calibration = QCheckBox('교정량 잠정 공식 사용')
        if self.developer:
            form.addRow(self.calibration)
        else:
            self.calibration.hide()
        self.calibration.toggled.connect(self._refresh_doll)
        self.helix = QSpinBox()
        self.helix.setRange(0, 6)
        self.helix.setSpecialValueText('미반영')
        self.helix.setEnabled(bool(self.payload.get('helix_nodes')))
        form.addRow('헬릭스 기본 노드 수 (수동)', self.helix)
        self.helix.valueChanged.connect(self._refresh_doll)
        self.key_assumption = QCheckBox('장착 공용키 정적 수치 가정')
        self.key_assumption.setEnabled(bool(self.payload.get('common_key_properties')))
        if self.developer:
            form.addRow(self.key_assumption)
        else:
            self.key_assumption.hide()
        self.key_assumption.toggled.connect(self._refresh_doll)
        self.manual = QCheckBox('추가 고정값·비율을 입력하여 가상 합산')
        form.addRow(self.manual)
        self.fixed = {}
        self.percent = {}
        for key, name in (('attack','공격력'), ('defense','방어력'), ('hp','체력')):
            fixed = QDoubleSpinBox()
            fixed.setRange(-100000, 100000)
            fixed.setDecimals(2)
            percent = QDoubleSpinBox()
            percent.setRange(-100, 1000)
            percent.setDecimals(2)
            percent.setSuffix('%')
            self.fixed[key] = fixed
            self.percent[key] = percent
            form.addRow(f'{name} 추가 고정값', fixed)
            form.addRow(f'{name} 추가 비율', percent)
            fixed.setEnabled(False)
            percent.setEnabled(False)
            fixed.valueChanged.connect(self._refresh_doll)
            percent.valueChanged.connect(self._refresh_doll)
        self.manual.toggled.connect(self._manual_changed)
        self.doll_out = QTextBrowser()
        layout.addWidget(self.doll_out)
        tabs.addTab(p, '인형 · 코어')
        tabs.addTab(AccountPanelWidget(repo, names, doll_id), '계정 능력치')
        self.doll.currentIndexChanged.connect(self._doll_changed)
        self.doll_level.valueChanged.connect(self._refresh_doll)
        self.core_level.valueChanged.connect(self._refresh_doll)
        self.promotion.currentIndexChanged.connect(self._refresh_doll)
        self._doll_changed()
        p = QWidget()
        layout = QVBoxLayout(p)
        form = QFormLayout()
        layout.addLayout(form)
        self.support_level = QSpinBox()
        self.support_level.setRange(1, 60)
        form.addRow('협동대열 레벨', self.support_level)
        status = self.support_capture
        if status['formations_captured']:
            lv=status['level']
            if type(lv) is int and 1 <= lv <= 60:
                self.support_level.setValue(lv)
        if status['formations_captured'] or status['chips_captured']:
            self.support_capture_text = QTextBrowser()
            self.support_capture_text.setMinimumHeight(120)
            desc = []
            if status['formations_captured']:
                desc.append(f"수집 편성 {len(status['formations'])}개 · 선택 위치 원시값 {status['selected_position_raw']}")
            if status['chips_captured']:
                desc.append(f"일반 소자 {status['owned_normal']}개 · 특수 소자 {status['owned_special']}개")
                if status['known_special_levels']:
                    desc.append(f"증폭 단계 확인 {status['known_special_levels']}개 (나머지 미확정)")
            if status['chips_captured'] and status['formations_captured']:
                free_special = '—' if status['free_special'] is None else f"{status['free_special']}개"
                desc.append(f"미장착 일반 {status['free_normal']}개 · 미장착 특수 {free_special}")
            for info in status['formations']:
                special_slots = '—' if info['special_slots'] is None else str(info['special_slots'])
                desc.append(f"편성 {info['position']}: 유닛 {info['unit_count']} · 프레임 {info['frame_count']} · 일반 장착 {info['normal_slots']} · 특수 장착 {special_slots}")
            desc.append('소자 장착 가능성·조건부 효과는 미확정입니다.')
            self.support_capture_text.setPlainText('\n'.join(desc))
            layout.addWidget(self.support_capture_text)
        self.chip = QComboBox()
        for r in self.payload.get('support_special', []):
            self.chip.addItem(r.get('name_ko') or str(r['id']), r['id'])
        self.stage = QSpinBox()
        self.stage.setRange(1, 6)
        form.addRow('특수 소자', self.chip)
        form.addRow('증폭 단계 (수동)', self.stage)
        self.support_out = QTextBrowser()
        layout.addWidget(self.support_out)
        tabs.addTab(p, '협동대열 BETA')
        # A conservative, read-only chip planner: only already-occupied normal
        # slots are considered, and same-frame/same-tier static joins must match.
        plan = QWidget()
        plan_layout = QVBoxLayout(plan)
        plan_form = QFormLayout()
        plan_layout.addLayout(plan_form)
        self.support_plan_position = QSpinBox()
        self.support_plan_position.setRange(1, 7)
        plan_form.addRow('편성 위치', self.support_plan_position)
        self.support_plan_goal = QComboBox()
        self.support_plan_goal.addItem('6개 능력치 합계', -1)
        if self.support_observation is not None:
            for i in range(1, 7):
                self.support_plan_goal.addItem(self.support_observation.attr_name(i), i - 1)
        else:
            for attr in self.payload.get('support_attributes', []):
                self.support_plan_goal.addItem(str(attr.get('name_ko') or attr['id']), int(attr['id']) - 1)
        plan_form.addRow('비교 기준', self.support_plan_goal)
        self.support_plan_result = QTextBrowser()
        plan_layout.addWidget(self.support_plan_result)
        tabs.addTab(plan, '소자 배분')
        self.support_plan_position.valueChanged.connect(self._refresh_support_plan)
        self.support_plan_goal.currentIndexChanged.connect(self._refresh_support_plan)
        self._refresh_support_plan()
        self.support_level.valueChanged.connect(self._refresh_support)
        self.chip.currentIndexChanged.connect(self._refresh_support)
        self.stage.valueChanged.connect(self._refresh_support)
        self._refresh_support()
        p = QWidget()
        layout = QVBoxLayout(p)
        form = QFormLayout()
        layout.addLayout(form)
        self.optimize_doll = QComboBox()
        for did in sorted(owned, key=lambda key: str(names.get(key) or key)):
            self.optimize_doll.addItem(str(names.get(did) or did), did)
        current = self.optimize_doll.findData(self.doll.currentData())
        if current >= 0:
            self.optimize_doll.setCurrentIndex(current)
        self.objective = QComboBox()
        for code, label in OBJECTIVES.items():
            self.objective.addItem(label, code)
        form.addRow('인형', self.optimize_doll)
        form.addRow('비교 기준', self.objective)
        self.include_other = QCheckBox('다른 무기에 장착된 파츠 포함')
        self.include_locked = QCheckBox('잠금 상태 1 포함')
        self.include_locked.setChecked(True)
        self.include_models = QCheckBox('같은 유형의 다른 모델 포함 (세트 효과 미반영)')
        self.compare_calibration = QCheckBox('교정량 잠정 공식 사용')
        self.include_uncertain = QCheckBox('잠금 미확인 상태 2·3 포함')
        for check in (self.include_other, self.include_locked, self.include_uncertain, self.include_models, self.compare_calibration):
            if check is not self.compare_calibration or self.developer:
                form.addRow(check)
            else:
                check.hide()
            check.toggled.connect(self._refresh_parts)
        self.parts_out = QTextBrowser()
        layout.addWidget(self.parts_out)
        tabs.addTab(p, '파츠 비교')
        self.optimize_doll.currentIndexChanged.connect(self._refresh_parts)
        self.objective.currentIndexChanged.connect(self._refresh_parts)
        self._refresh_parts()
        tabs.addTab(PartAllocationWidget(repo, self.payload, self.imported, owned, names), '파츠 자동 배분')
        tabs.addTab(KeyAllocationWidget(repo, self.payload, self.imported, owned, names), '키 자동 배분')
        p = QWidget()
        progress_layout = QVBoxLayout(p)
        progress_form = QFormLayout()
        progress_layout.addLayout(progress_form)
        self.room_stage = QSpinBox()
        self.room_stage.setRange(1, 36)
        self.room_stage.setEnabled(bool(self.payload.get('control_room_levels')))
        self.sync_stage = QSpinBox()
        self.sync_stage.setRange(1, 9)
        self.sync_stage.setEnabled(bool(self.payload.get('control_room_sync_levels')))
        self.bond_stage = QSpinBox()
        self.bond_stage.setRange(5, 9)
        self.bond_stage.setEnabled(bool(self.payload.get('love_key_levels')))
        progress_form.addRow('관리실 정적 단계 (수동)', self.room_stage)
        progress_form.addRow('동조 기준 단계 (수동)', self.sync_stage)
        progress_form.addRow('결합도 키 기준 단계 (수동)', self.bond_stage)
        self.progress_out = QTextBrowser()
        progress_layout.addWidget(self.progress_out)
        tabs.addTab(p, '관리실 · 동조')
        for control in (self.room_stage, self.sync_stage, self.bond_stage):
            control.valueChanged.connect(self._refresh_progress)
        self._refresh_progress()
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        root.addWidget(close)
        if section in ('ability', 'support'):
            close.hide()
            for index in range(tabs.count() - 1, -1, -1):
                is_support = tabs.tabText(index) in ('협동대열 BETA', '소자 배분')
                if is_support != (section == 'support'):
                    tabs.removeTab(index)

    def reject(self):
        if not self._embedded:
            super().reject()

    def _manual_changed(self, checked):
        for field in (*self.fixed.values(), *self.percent.values()):
            field.setEnabled(checked)
        self._refresh_doll()

    def _doll_changed(self, *_):
        self.manual.setChecked(False)
        for field in (*self.fixed.values(), *self.percent.values()):
            field.setValue(0)
        self.core_level.setValue(0)
        self.helix.setValue(0)
        self.promotion.setCurrentIndex(0)
        self.doll_level.setValue(max(1, min(60, self.owned.get(self.doll.currentData(), 1))))
        if self.captured_dolls:
            observed = self.captured_dolls.get(str(self.doll.currentData()), {})
            core = observed.get('core') or {}
            affinity = observed.get('affinity') or {}
            core_value = core.get('level')
            self.captured_core_note.setText(
                f"Lv.{core_value}" if type(core_value) is int else '미수집'
            )
            self.apply_captured_core.setEnabled(type(core_value) is int and 0 <= core_value <= 60)
            affinity_value = affinity.get('level')
            xp=affinity.get('cumulative_xp')
            self.captured_affinity_note.setText(
                f"Lv.{affinity_value}" + (f" · 누적 {xp:,}" if type(xp) is int else '')
                if type(affinity_value) is int else '미수집'
            )
            helix_state = decode_helix_state(
                observed.get('helix_values_raw'),
                observed.get('expansion_key_ids_raw'),
                observed.get('expansion_stage_raw'),
            )
            helix_note, key_note = format_observed_helix(helix_state)
            self.captured_helix_note.setText(helix_note)
            self.captured_expansion_note.setText(key_note)
            self.captured_costume_note.setText(format_costume_parts(observed.get('costume_state_raw')))
            self.captured_skill_note.setText(
                format_skill_observation(analyze_skill_observation(observed.get('skill_setting_raw'), self.payload))
            )
            # Auto-fill only the verified numeric core level. Manual override
            # remains possible; unknown helix stages are never inferred.
            if type(core_value) is int and 0 <= core_value <= 60:
                self.core_level.setValue(core_value)
        self._refresh_doll()

    def _show_captured_skill_details(self):
        observed = self.captured_dolls.get(str(self.doll.currentData()), {})
        report = format_skill_entries(observed.get('skill_setting_raw'), self.payload)
        dialog = QDialog(self)
        dialog.setWindowTitle('스킬 설정 상세')
        dialog.resize(640, 570)
        layout = QVBoxLayout(dialog)
        view = QTextBrowser(dialog)
        view.setPlainText(report)
        layout.addWidget(view)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, parent=dialog)
        close.rejected.connect(dialog.reject)
        layout.addWidget(close)
        dialog.exec()

    def _apply_captured_core(self):
        observed = self.captured_dolls.get(str(self.doll.currentData()), {})
        value = (observed.get('core') or {}).get('level')
        if type(value) is int and 0 <= value <= 60:
            self.core_level.setValue(value)

    @staticmethod
    def _stat_line(values):
        return ' / '.join((f'{label} {values[key]:,}' for key, label in (('attack', '공격력'), ('defense', '방어력'), ('hp', '체력')))) if values else '계산 기준 없음'

    def _refresh_doll(self, *_):
        did = self.doll.currentData()
        level = self.core_level.value()
        base = doll_level_stats(self.payload, did, self.doll_level.value())
        core = core_stats(self.payload, did, level)
        summary = contribution_summary(self.payload, self.imported, did, self.doll_level.value(), level, self.promotion.currentData(), assume_calibration=(self.developer and self.calibration.isChecked()), helix_nodes=self.helix.value(), assume_common_keys=(self.developer and self.key_assumption.isChecked()))
        lines = ['인형 레벨 기여 (승급·장비·키 등 제외)', self._stat_line(base), '', '코어 고정 능력치', self._stat_line(core)]
        if self.promotion.currentData():
            promo = summary['promotion']
            lines += ['', '승급 누적 고정값 (잠정)', self._stat_line(promo['fixed']) if promo else '선택 단계 또는 기준 없음']
        for field, label, enabled in (('helix','헬릭스 기본 노드 (수동)', self.helix.value()), ('common_keys','공용키 정적 수치 (잠정)', (self.developer and self.key_assumption.isChecked()))):
            if enabled:
                props=summary.get(field)
                labels={'2':'공격력','3':'체력','5':'방어력','29':'공격력 %','30':'체력 %','32':'방어력 %','9':'치명률 %','10':'치명 배율 %'}
                lines += ['', label, ' / '.join(f'{labels[k]} +{v:g}' for k,v in props.items() if v) or '0' if props is not None else '기준 또는 장착 참조 없음']
        weapon = summary['weapon']
        lines += ['', '장착 무기 (레벨·기본 옵션)']
        if weapon:
            lines += [self._stat_line(weapon['fixed']), ' / '.join(f'{label} +{weapon["ratio"][key]:g}%' for key,label in (('attack','공격력'),('defense','방어력'),('hp','체력'))), f'치명률 +{weapon["crit"]:g}% / 치명타 피해 +{weapon["crit_damage"]:g}%']
        else:
            lines.append('계산 기준 또는 장착 기록 없음')
        lines += ['', '장착 파츠 (잠정 교정 포함)' if (self.developer and self.calibration.isChecked()) else '장착 파츠 (확인된 옵션만)']
        if summary['parts'] is not None:
            lines.append(f"{summary['part_count']}개 · 미확인 옵션 {summary['unknown_options']}개")
            if summary.get('unknown_option_codes'):
                code_text = ', '.join(f'{code}:{n}개' for code,n in sorted(summary['unknown_option_codes'].items()))
                lines.append('미해독 옵션 코드 ' + code_text)
            if (self.developer and self.calibration.isChecked()):
                lines.append(f"잠정 교정 옵션 {summary['tentative_options']}개")
            lines += [f'{label}: +{summary["parts"][code]:g}' + ('%' if code != 1 else '') for code,label in OBJECTIVES.items()]
        else:
            lines.append('장착 파츠 데이터 없음')
        lines += ['', '확인된 엠블럼', self._stat_line(summary['emblem']), '', '미반영: ' + ' · '.join(summary['omitted'])]
        if self.manual.isChecked() or self.promotion.currentData() or self.helix.value() or (self.developer and self.key_assumption.isChecked()):
            total = scenario_totals(summary, {k:v.value() if self.manual.isChecked() else 0 for k,v in self.fixed.items()}, {k:v.value() if self.manual.isChecked() else 0 for k,v in self.percent.items()})
            if total and (not self.promotion.currentData() or summary['promotion']) and (not self.helix.value() or summary['helix'] is not None) and (not (self.developer and self.key_assumption.isChecked()) or summary['common_keys'] is not None):
                lines += ['', '입력값 기준 가상 합산 (최종 능력치 아님)', ' / '.join(f'{label} {total[key]:,.2f}' for key,label in (('attack','공격력'),('defense','방어력'),('hp','체력')))]
                audit = scenario_audit(summary,
                    {k:v.value() if self.manual.isChecked() else 0 for k,v in self.fixed.items()},
                    {k:v.value() if self.manual.isChecked() else 0 for k,v in self.percent.items()})
                for key,label in (('attack','공격력'),('defense','방어력'),('hp','체력')):
                    item = audit['stats'][key]
                    lines.append(f"{label} 산식: ({item['fixed_subtotal']:g}) × (1 + {item['ratio_percent']:g}/100) + {item['emblem_outside']:g}")
                    if key == 'attack':
                        lines.append(f"공격력 민감도: 고정 +1 → +{item['plus_one_flat']:.3f} / 비율 +1%p → +{item['plus_one_percentage_point']:.3f}")
                    lines.append('미반영·주의: ' + ' · '.join(item['warnings']))
        lines += ['', '현상 이미지 (인자 및 실제 장착 상태 미반영)']
        for required, r in phenomena_for_doll(self.payload, did):
            lines.append(f"Lv.{required} · {r.get('name_ko', '')} · {('레벨 미입력' if level == 0 else '레벨 충족' if level >= required else '레벨 미달')}")
            lines.append(game_markup_to_plain_text(r.get('description_ko', '')))
            requirements = r.get('requirements', [])
            if len(requirements) == 4:
                lines.append('필요 인자: ' + ' / '.join((f'{name} {value}' for name, value in zip(('불워크', '뱅가드', '서포트', '센티널'), requirements))))
        self.doll_out.setPlainText('\n'.join(lines))

    def _refresh_parts(self, *_):
        result = suggest_parts(self.payload, self.imported, self.optimize_doll.currentData(),
                               self.objective.currentData(), include_other_equipped=self.include_other.isChecked(),
                               include_locked=self.include_locked.isChecked(), include_unknown_state=self.include_uncertain.isChecked(),
                               include_other_models=self.include_models.isChecked(), assume_calibration=self.developer and self.compare_calibration.isChecked())
        lines = ['현재 장착 슬롯별 같은 유형의 파츠 비교 (세트 효과 미반영)' if self.include_models.isChecked() else '현재 장착 슬롯별 동일 모델·효과 ID의 파츠 비교', '선택한 단일 옵션 기준 · 게임 장비 변경 없음', '']
        if self.developer and self.compare_calibration.isChecked():
            lines.append('교정량 잠정 공식 적용 · 실제 수치 미확정')
        if result['reason']:
            lines.append(result['reason'])
        for row in result['rows']:
            def fmt(value):
                return f'{value:g}' if value is not None else '미확인'
            lines.append(f"{row['name']} · 후보 {row['candidates']}개")
            lines.append(f"현재 {row['old_uid']} : {fmt(row['old_value'])}")
            if row['new_uid']:
                lines.append(f"{'추천' if row['gain'] is not None else '비교 후보'} {row['new_uid']} : {fmt(row['new_value'])} · 차이 {fmt(row['gain'])}")
                if not row['same_model_effect']:
                    lines.append('모델 또는 효과 ID 변경: 세트 효과 별도 확인')
                if row['new_uid'] != row['old_uid'] and row['new_owner']:
                    lines.append(f"다른 무기 장착 중: {row['new_owner']}")
            else:
                lines.append('검증 가능한 후보 없음')
            lines.append('')
        if result['rows'] and all(row['gain'] is not None for row in result['rows']):
            lines.append(f"선택한 옵션의 총 증가량: {sum(row['gain'] for row in result['rows']):g}")
        lines += [f"교정 미확인 제외 {result['excluded_unknown']}개 · 상태 필터 제외 {result['excluded_state']}개", '빈 슬롯 및 전투·세트 효과는 계산하지 않음']
        self.parts_out.setPlainText('\n'.join(lines))

    def _refresh_progress(self, *_):
        rows = [
            ('control_room_levels', self.room_stage, '관리실 단계'),
            ('control_room_sync_levels', self.sync_stage, '동조 기준'),
            ('love_key_levels', self.bond_stage, '결합도 키 기준'),
        ]
        lines = ['정적 Table 필드의 원시 기준값 · 실제 계정 단계 자동 수집 안 됨', '']
        for section, control, label in rows:
            data = progression_reference(self.payload, section, control.value()) if control.isEnabled() else None
            if data is None:
                lines.append(f'{label}: 정적 데이터 없음')
            else:
                value = data.get('requirement_raw', data.get('value_raw'))
                lines.append(f'{label} Lv.{control.value()} · 원시 기준값: {value if value is not None else "생략"}')
        lines += ['', '계산 주의: 레벨 요구량의 누적 방식, 실제 해금 상태 및 공격력 반영 여부 미확정.',
                  '동조와 결합키를 공격력에 자동 가산하지 않습니다.']
        self.progress_out.setPlainText('\n'.join(lines))

    def _refresh_support_plan(self, *_):
        goal = self.support_plan_goal.currentData()
        weights = (1, 1, 1, 1, 1, 1) if goal == -1 else tuple(
            int(i == goal) for i in range(6)
        )
        # Avoid storing snapshots, applying game equipment or assigning unknown
        # special-chip amplification values from a purely static calculation.
        capture = getattr(self, 'captured_document', None)
        if self.support_requires_exact:
            if self.support_observation is None:
                self.support_plan_result.setPlainText('계정과 일치하는 참조 팩을 확인할 수 없습니다.')
                return
            try:
                result = self.support_observation.suggest(self.support_plan_position.value(), weights)
            except (ValueError, KeyError, TypeError):
                self.support_plan_result.setPlainText('편성 또는 참조 자료를 확인할 수 없습니다.')
                return
        else:
            result = suggest_support_chips(
                capture, self.payload, formation_positions=[self.support_plan_position.value()],
                weights=weights,
            )
        if result['status'] != 'ok':
            self.support_plan_result.setPlainText(result['reason'])
            return
        lines = [f"편성 {self.support_plan_position.value()} · 실제 장착 일반 소자 슬롯만 비교",
                 '다른 편성의 장착 소자는 보호 · 소자 장착 자동 변경 없음',
                 '정적 등급·속성·소모 용량 일치 확인 · 조건부 효과 미반영', '']
        if not result['changes']:
            lines.append('선택한 기준에서 교체할 소자가 없습니다.')
        for change in result['changes']:
            lines.append(
                f"프레임 {change['frame_type']} / 슬롯 {change['slot_position']} "
                f"· {change['old_uid']} → {change['new_uid']} "
                f"· 점수 {change['old_score']:g} → {change['new_score']:g}"
            )
        lines.extend(['', f"교체 후보 {len(result['changes'])}개 · 점수 변화 합계 {result['total_gain']:g}",
                      '이 점수는 선택한 소자 속성값의 단순 합계이며 전투 피해량이 아닙니다.'])
        self.support_plan_result.setPlainText('\n'.join(lines))

    def _refresh_support(self, *_):
        base = support_base(self.payload, self.support_level.value())
        stage = support_stage(self.payload, self.chip.currentData(), self.stage.value())
        lines = ['기본 협동대열 (일반 소자 미포함)']
        if base:
            lines.append(f"용량 {base['capacity']} C")
            attrs = {r['id']: r['name_ko'] for r in self.payload.get('support_attributes', [])}
            lines += [f'{attrs.get(i + 1, str(i + 1))}: {v}' for i, v in enumerate(base['attributes'])]
            if base['next_required'] is not None:
                lines.append(f"다음 레벨 재료 {base['next_required']:,}개")
        else:
            lines.append('계산 기준 없음')
        lines += ['', '선택한 특수 소자 강화 정의']
        if stage:
            names = {'9': '치명률', '10': '치명타 피해', '29': '공격력', '30': '체력', '32': '방어력'}
            lines += [f'{names.get(k, k)} 보정: {v / 10:g}%' for k, v in stage.get('property_raw', {}).items()]
            lines.append('조건부 스킬 효과와 실제 증폭 단계 미반영')
        else:
            lines.append('계산 기준 없음')
        self.support_out.setPlainText('\n'.join(lines))
