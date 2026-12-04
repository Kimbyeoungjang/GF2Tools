"""V35 integrated preview and explicit local-plan application."""
from pathlib import Path
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox,
    QFileDialog, QFormLayout, QHBoxLayout, QLabel, QMessageBox, QPushButton, QScrollArea, QTableView, QTabWidget, QTextBrowser, QVBoxLayout, QWidget)

from ...repository import Repository
from ..app_settings import AppSettings
from ...services.formation_loadouts import FIELD_LABELS, FormationLoadouts
from ...services.panel_calculation import VALIDATED_PANEL_REFERENCE
from ...services.general_loadout_search import SEARCH_DEPTHS
from ...services.formation_preferences import FormationMemberPreferenceStore
from ...services.formation_attachment_optimizer import AssignmentCancelled, SetUnavailable
from ...services.integrated_formation_revision import formation_file_token
from ...services.integrated_loadouts import (apply_integrated_loadouts, integrated_loadout_report,
    integrated_member_summary, preview_integrated_loadouts, save_integrated_loadout_report)
from ..models import DataTableModel
from ..widgets import ability_weight_grid, configure_table_view, dialog_layout, show_error
from .formation_loadouts import _AssignmentProgress


class IntegratedLoadoutDialog(QDialog):
    def __init__(self, repo, plan_id, priority_keys, parent=None, *, character_level_override=None):
        super().__init__(parent)
        self.repo, self.plan_id = repo, plan_id
        self.developer = AppSettings().developer_mode()
        self.priority_keys = list(priority_keys)
        self.level_override = character_level_override
        engine = FormationLoadouts.from_repo(repo, plan_id)
        self._initial_token = repo.state_token(), formation_file_token(repo.path)
        self._calculating = False
        self._result = None
        self._result_token = None
        self._revision_timer = QTimer(self)
        self._revision_timer.setInterval(2500)
        self._revision_timer.timeout.connect(self._check_result)
        self.setWindowTitle('장비·리몰딩 추천')
        self.resize(1050, 760)
        root = dialog_layout(self)
        config_scroll = QScrollArea()
        config_scroll.setWidgetResizable(True)
        config_scroll.setMinimumHeight(165)
        config_scroll.setMaximumHeight(230)
        config = QWidget()
        form = QFormLayout(config)
        self.source = QComboBox()
        valid, unavailable = engine.available_sources(FormationMemberPreferenceStore(repo.path.parent))
        source_labels = {'current': '현재 장비', 'captured': '게임 저장 장비', 'saved': '저장 장비 계획'}
        for key in valid:
            self.source.addItem(source_labels[key], key)
        if valid:
            self.source.setCurrentIndex(len(valid) - 1)
        else:
            self.source.setEnabled(False)
        if unavailable:
            self.source.setToolTip('\n'.join(f'{source_labels[key]}: {reason}' for key, reason in unavailable.items()))
        form.addRow('기준', self.source)
        self.goal = QComboBox()
        for field, label in FIELD_LABELS.items():
            self.goal.addItem(label, field)
        if self.developer:
            self.goal.addItem('치명 기대 지표 (연구용)', 'panel_crit')
        self.goal.addItem('사용자 지정', None)
        if self.developer and ('current' not in valid or engine.identity != VALIDATED_PANEL_REFERENCE):
            self.goal.model().item(self.goal.findData('panel_crit')).setEnabled(False)
        form.addRow('장비 기여량 목표 (가중합)', self.goal)
        self.search_depth = QComboBox()
        for key, label in SEARCH_DEPTHS.items():
            self.search_depth.addItem(label, key)
        self.search_depth.setCurrentIndex(self.search_depth.findData('balanced'))
        self.search_depth.setEnabled(False)
        self.search_depth.setToolTip('공동 탐색 후보 예산: 빠르게 1/4, 표준 1배, 정밀 4배. 제한 탐색은 최적해를 보장하지 않습니다.')
        if self.developer:
            form.addRow('탐색 깊이', self.search_depth)
        else:
            self.search_depth.hide()
        self.expand_slots = QCheckBox('빈 부착물·동일 무기 확장')
        self.expand_slots.setEnabled(False)
        self.expand_slots.setToolTip('확인된 빈 부착물 슬롯과 동일 모델·등급의 미장착 무기만 추가 탐색합니다. 기존 세트 유지.')
        if self.developer:
            form.addRow(self.expand_slots)
        else:
            self.expand_slots.hide()
        self.fill_empty_keys = QCheckBox('빈 공용키 계획')
        self.fill_empty_keys.setEnabled(False)
        self.fill_empty_keys.setToolTip('모델과 UID가 함께 비어 있는 관측 슬롯만 사용합니다. 슬롯 해금 여부는 게임에서 확인하세요.')
        if self.developer:
            form.addRow(self.fill_empty_keys)
        else:
            self.fill_empty_keys.hide()
        self.static_only = QCheckBox('다른 무기·세트 비교 (능력치만)')
        self.static_only.setEnabled(False)
        self.static_only.setToolTip('제대 내 검증된 무기도 공동 배분합니다. 무기 스킬과 세트 전투 효과는 제외하며 실제 전투 성능은 낮아질 수 있습니다.')
        if self.developer:
            form.addRow(self.static_only)
        else:
            self.static_only.hide()
        self.preserve = QCheckBox('현재 충족 세트 유지')
        self.preserve.setChecked(True)
        form.addRow(self.preserve)
        self.advanced_toggle = QCheckBox('고급 설정')
        form.addRow(self.advanced_toggle)
        self.advanced = QWidget()
        advanced_form = QFormLayout(self.advanced)
        advanced_form.setContentsMargins(0, 0, 0, 0)
        grid, self.coefficients = ability_weight_grid(FIELD_LABELS, 2)
        advanced_form.addRow(grid)
        self.sets = {}
        self.member_goals = {}
        effects = engine.set_effects()
        for member in engine.plan['members']:
            pos = str(member['position'])
            goal = QComboBox()
            goal.addItem('공통 목표 사용', None)
            for field, label in FIELD_LABELS.items():
                goal.addItem(label, field)
            self.member_goals[pos] = goal
            advanced_form.addRow(f"{member['doll_name'] or member['doll_id']} 목표", goal)
            combo = QComboBox()
            combo.addItem('자동 / 기존 세트 유지', None)
            for eid, (count, _, name) in effects.items():
                combo.addItem(f'{name} ({count}개)', eid)
            self.sets[pos] = combo
            advanced_form.addRow(member['doll_name'] or str(member['doll_id']), combo)
        self.protect = QCheckBox('다른 무기·인형의 장착 장비 보호')
        self.protect.setChecked(True)
        self.hypotheses = QCheckBox('연구 가설 적용')
        self.hypotheses.setToolTip('미검증 장비 계산 가설을 사용합니다.')
        advanced_form.addRow(self.protect)
        if self.developer:
            advanced_form.addRow(self.hypotheses)
        else:
            self.hypotheses.hide()
            self.hypotheses.setEnabled(False)
        form.addRow(self.advanced)
        self.advanced.hide()
        self.advanced_toggle.toggled.connect(self.advanced.setVisible)
        self.advanced_toggle.toggled.connect(lambda opened: config_scroll.setMaximumHeight(380 if opened else 230))
        config_scroll.setWidget(config)
        root.addWidget(config_scroll, 2)
        note = QLabel('장비 기여량과 리몰딩 추천입니다. 치명타 등 실제 최종 능력치 목표는 제대 장비 편집의 ‘인형별 최종 능력치 최적화’를 이용하세요.')
        note.setWordWrap(True)
        root.addWidget(note)
        self.settings_summary = QLabel()
        self.settings_summary.setObjectName('Muted')
        self.settings_summary.setWordWrap(True)
        root.addWidget(self.settings_summary)
        self.status = QLabel('계산 → 결과 확인 → 계획 저장')
        self.status.setObjectName('SectionTitle')
        root.addWidget(self.status)
        actions = QHBoxLayout()
        self.run_button = QPushButton('추천 계산')
        self.run_button.setObjectName('AccentButton')
        self.run_button.setEnabled(bool(valid))
        self.run_button.clicked.connect(self.calculate)
        actions.addWidget(self.run_button)
        self.export_button = QPushButton('결과 내보내기')
        self.export_button.setEnabled(False)
        self.export_button.clicked.connect(self.export_result)
        actions.addWidget(self.export_button)
        self.scenario_button = QPushButton('전투 시나리오 (연구용)')
        self.scenario_button.setEnabled(False)
        self.scenario_button.clicked.connect(self.show_combat_scenario)
        actions.addWidget(self.scenario_button)
        self.scenario_button.setVisible(self.developer)
        self.plan_review_button = QPushButton('제대 조건 비교 (연구용)')
        self.plan_review_button.setEnabled(False)
        self.plan_review_button.clicked.connect(self.show_plan_review)
        actions.addWidget(self.plan_review_button)
        self.plan_review_button.setVisible(self.developer)
        self.apply_button = QPushButton('제대 계획에 저장')
        self.apply_button.setEnabled(False)
        self.apply_button.clicked.connect(self.apply_result)
        actions.addWidget(self.apply_button)
        self.hide_uids = QCheckBox('UID 숨기기')
        self.hide_uids.setChecked(True)
        self.hide_uids.setVisible(AppSettings().developer_mode())
        actions.addWidget(self.hide_uids)
        root.addLayout(actions)
        self.output = QTextBrowser()
        self.output.setPlainText('추천 계산 후 결과를 확인하세요. 게임 장비는 변경하지 않습니다.' if valid else
                                 '사용할 수 있는 장비 기준이 없습니다. 계정 CSV와 제대 구성을 확인하세요.\n' +
                                 '\n'.join(f'{source_labels[key]}: {reason}' for key, reason in unavailable.items()))
        self.result_tabs = QTabWidget()
        overview = QWidget()
        overview_layout = QVBoxLayout(overview)
        self.score_summary = QLabel()
        self.score_summary.setWordWrap(True)
        overview_layout.addWidget(self.score_summary)
        self.member_model = DataTableModel([], [
            ('인형', 'name'), ('무기', 'weapon'), ('부착물 교체', 'parts'), ('공용키 교체', 'keys'),
            ('기존 세트', 'sets_before'), ('추천 세트', 'sets_after'),
            ('리몰딩 수', 'remolding'), ('현상·목표', 'note')], self)
        self.member_table = QTableView()
        self.member_table.setModel(self.member_model)
        configure_table_view(self.member_table, widths={0: 135, 1: 60, 2: 85, 3: 85, 4: 110, 5: 110, 6: 95, 7: 220},
                             sorting=False, select_rows=True)
        self.member_table.setWordWrap(True)
        overview_layout.addWidget(self.member_table, 1)
        self.score_note = QLabel('장비 점수는 가중합이며 피해량이 아닙니다. 리몰딩 수는 현재 제대 계획 기준입니다.')
        self.score_note.setObjectName('Muted')
        self.score_note.setWordWrap(True)
        overview_layout.addWidget(self.score_note)
        self.result_tabs.addTab(overview, '인형별 비교')
        self.result_tabs.addTab(self.output, '상세 내역')
        self.result_tabs.setTabEnabled(0, False)
        self.result_tabs.setCurrentIndex(1)
        root.addWidget(self.result_tabs, 3)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        for control in [self.source, self.search_depth, *self.sets.values(), *self.member_goals.values()]:
            control.currentIndexChanged.connect(self._invalidate_result)
        self.goal.currentIndexChanged.connect(self._select_goal)
        for control in self.coefficients.values():
            control.valueChanged.connect(self._weights_changed)
        for control in (self.preserve, self.protect, self.hypotheses, self.expand_slots):
            control.toggled.connect(self._invalidate_result)
        self.expand_slots.toggled.connect(self._select_expansion)
        self.fill_empty_keys.toggled.connect(self._invalidate_result)
        self.static_only.toggled.connect(self._invalidate_result)
        self.static_only.toggled.connect(self._select_expansion)
        self.hide_uids.toggled.connect(self._render_result)
        self._summarize_settings()
        if not valid:
            for control in (self.goal, self.preserve, self.advanced_toggle):
                control.setEnabled(False)
            self.status.setText('장비 기준 없음')

    def _select_goal(self, *_args):
        field = self.goal.currentData()
        panel_mode = self.developer and field == 'panel_crit'
        if panel_mode:
            self.source.setCurrentIndex(self.source.findData('current'))
            self.preserve.setChecked(True)
            self.protect.setChecked(True)
            self.hypotheses.setChecked(False)
            for combo in (*self.sets.values(), *self.member_goals.values()):
                combo.setCurrentIndex(0)
            self.advanced_toggle.setChecked(False)
        self.source.setEnabled(not panel_mode and self.source.count() > 0)
        self.search_depth.setEnabled(panel_mode)
        self.expand_slots.setEnabled(panel_mode)
        self._select_expansion()
        self.preserve.setEnabled(not panel_mode)
        self.advanced_toggle.setEnabled(not panel_mode)
        if panel_mode:
            self._invalidate_result()
            return
        if field is None:
            self.advanced_toggle.setChecked(True)
            return
        for key, spin in self.coefficients.items():
            blocked = spin.blockSignals(True)
            spin.setValue(int(key == field))
            spin.blockSignals(blocked)
        self._invalidate_result()

    def _select_expansion(self, *_args):
        enabled = self.developer and self.goal.currentData() == 'panel_crit' and self.expand_slots.isChecked()
        self.fill_empty_keys.setEnabled(enabled)
        self.static_only.setEnabled(enabled)
        self.preserve.setText('현재 충족 세트 유지 (초기 탐색)' if enabled and self.static_only.isChecked() else '현재 충족 세트 유지')

    def _weights_changed(self, *_args):
        active = [(field, spin.value()) for field, spin in self.coefficients.items() if spin.value()]
        field = active[0][0] if len(active) == 1 and active[0][1] == 1 else None
        blocked = self.goal.blockSignals(True)
        self.goal.setCurrentIndex(self.goal.findData(field) if field is not None else self.goal.count() - 1)
        self.goal.blockSignals(blocked)
        self._invalidate_result()

    def _summarize_settings(self):
        if self.developer and self.goal.currentData() == 'panel_crit':
            self.settings_summary.setText(f'현재 장비 · {"세트 전투 효과 제외" if self.expand_slots.isChecked() and self.static_only.isChecked() else "기존 세트 유지"} · 외부 장착 보호 · 인형별 우선순위 · {self.search_depth.currentText()}' + (' · 확장' if self.expand_slots.isChecked() else '') + (' · 빈 키 계획' if self.expand_slots.isChecked() and self.fill_empty_keys.isChecked() else '') + (' · 무기·세트 능력치만' if self.expand_slots.isChecked() and self.static_only.isChecked() else ''))
            self.settings_summary.setToolTip('검증된 전체 능력치 기반의 공동 키·부착물 추천입니다. 실제 전투 피해량은 아닙니다.')
            return
        goal = ' + '.join(f'{FIELD_LABELS[field]} × {spin.value()}' for field, spin in self.coefficients.items()
                          if spin.value()) or '목표 없음'
        sets = sum(combo.currentData() is not None for combo in self.sets.values())
        self.settings_summary.setText(f'{goal} · 지정 세트 {sets}명 · 기존 세트 {"유지" if self.preserve.isChecked() else "자유"} · '
                                      f'외부 장착 {"보호" if self.protect.isChecked() else "허용"}'
                                      + (f' · 연구 가설 {"사용" if self.hypotheses.isChecked() else "미사용"}' if self.developer else "")
                                      + ''.join(f' · {p}번: {c.currentText()}' for p,c in self.member_goals.items() if c.currentData() is not None))
        self.settings_summary.setToolTip('장비 점수는 피해량이 아닙니다. 리몰딩은 기존 현상·목표·배분 순서를 따릅니다.\n' +
                                         '\n'.join(f'{pos}번: {combo.currentText()}' for pos, combo in self.sets.items() if combo.currentData() is not None))

    def _render_result(self, *_args):
        if self._result is not None:
            self.output.setPlainText(integrated_loadout_report(self._result, hide_uids=self.hide_uids.isChecked()))

    def _show_comparison(self):
        result = self._result
        self.member_model.set_rows(integrated_member_summary(result))
        self.member_table.resizeRowsToContents()
        if result.get('objective_mode') == 'panel_crit':
            scores = result['panel_scores']
            self.score_summary.setText('\n'.join(f'{result["names"][pos]}: '
                + (f'{scores[pos][0]:,.2f} → {scores[pos][1]:,.2f}' if pos in scores else '계산 제외')
                for pos in result['baseline']))
            info = result.get('panel_diagnostics') or {}
            mode = '범위 내 최적해' if info.get('complete') and result.get('expansion') is None else '제한 탐색'
            scope = (f' · 키 {info.get("key_members", 0)}명 / 부착물 {info.get("part_members", 0)}명'
                     if info.get('part_members') else '')
            extra = result.get('expansion') or {}
            warning = (' 빈 공용키 해금 확인 필요.' if extra.get('fill_empty_keys') else '') + (' 무기 스킬·세트 전투 효과 제외.' if extra.get('static_only') else '')
            self.score_note.setText(f'치명 기대 지표 · {mode}{scope}. 실제 전투 피해량은 아니며 리몰딩은 별도 평가합니다.' + warning)
        else:
            self.score_summary.setText(' · '.join(
                f'{label} 점수 {float(result[kind].before):,.3f} → {float(result[kind].after):,.3f}'
                for kind, label in [('parts', '부착물'), ('keys', '공용키')]))
            self.score_note.setText('장비 점수는 가중합이며 피해량이 아닙니다. 리몰딩 수는 현재 제대 계획 기준입니다.')
        self.result_tabs.setTabEnabled(0, True)
        self.result_tabs.setCurrentIndex(0)

    def _invalidate_result(self, *_args):
        self._result = None
        self._result_token = None
        self.export_button.setEnabled(False)
        self.scenario_button.setEnabled(False)
        self.plan_review_button.setEnabled(False)
        self.apply_button.setEnabled(False)
        self._revision_timer.stop()
        self.member_model.set_rows([])
        self.score_summary.clear()
        self.result_tabs.setCurrentIndex(1)
        self.result_tabs.setTabEnabled(0, False)
        self.status.setText('계산 필요')
        self.output.setPlainText('추천 계산을 실행하세요.')
        self._summarize_settings()

    def _check_result(self):
        try:
            current = self.repo.state_token(), formation_file_token(self.repo.path)
            if self._result is not None and current == self._result_token:
                return True
        except (ValueError, RuntimeError, OSError):
            pass
        self._invalidate_result()
        self.output.setPlainText('계산 기준이 변경되었습니다. 다시 계산하세요.')
        return False

    def done(self, result):
        self._revision_timer.stop()
        super().done(result)

    def show_combat_scenario(self):
        if not self.developer:
            return
        if self._result is None or not self._check_result() or not self._result.get('panel_details'):
            return
        from .combat_scenario import CombatScenarioDialog
        CombatScenarioDialog(self._result, self).exec()

    def show_plan_review(self):
        if not self.developer:
            return
        if self._result is None or not self._check_result():
            return
        from .combat_plan_review import CombatPlanReviewDialog
        try:
            CombatPlanReviewDialog(self._result, self).exec()
        except (ValueError, TypeError, KeyError) as exc:
            show_error(self, '제대 조건 비교 불가', exc)

    def apply_result(self):
        if self._result is None or not self._check_result():
            return
        extra = self._result.get('expansion') or {}
        warnings = ('\n빈 공용키는 게임에서 슬롯 해금 여부를 확인하세요.' if extra.get('fill_empty_keys') else '') + ('\n무기 스킬 및 세트 전투 효과가 제외되어 실제 전투 성능과 다를 수 있습니다.' if extra.get('static_only') else '')
        if QMessageBox.question(self, '제대 계획 적용',
                '무기·부착물·공용키·리몰딩 계획을 추천 결과로 교체합니다.' + warnings + '\n게임 및 계정 원본은 변경하지 않습니다. 적용할까요?',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        if not self._check_result():
            return
        try:
            apply_integrated_loadouts(self.repo, self.plan_id, self._result, expected_token=self._result_token)
        except Exception as exc:
            self._invalidate_result()
            show_error(self, '제대 계획 적용 실패', str(exc))
            return
        self._invalidate_result()
        QMessageBox.information(self, '제대 계획 적용', '추천 결과를 제대 계획에 저장했습니다.')
        self.accept()

    def export_result(self):
        if self._result is None or not self._check_result():
            return
        path, selected = QFileDialog.getSaveFileName(self, '통합 추천 저장', 'gf2-formation-preview.md',
            'Markdown (*.md);;CSV (*.csv)')
        if not path:
            return
        ext = '.csv' if selected.startswith('CSV') else '.md'
        target = Path(path).with_suffix(ext)
        if QMessageBox.question(self, '추천 결과 저장', '계정 관련 자료입니다. 외부 공유 전 검토하세요.\n저장할까요?',
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        if not self._check_result():
            return
        try:
            save_integrated_loadout_report(target, self._result, hide_uids=self.hide_uids.isChecked())
        except (ValueError, OSError) as exc:
            show_error(self, '추천 결과 저장 실패', str(exc))

    def calculate(self):
        if self._calculating:
            return
        self._calculating = True
        self.run_button.setEnabled(False)
        try:
            self._calculate_once()
        except Exception as exc:
            self._invalidate_result()
            self.status.setText('계산 실패')
            show_error(self, '장비·리몰딩 추천 실패', str(exc))
        finally:
            self._calculating = False
            self.run_button.setEnabled(self.source.currentData() is not None)

    def _calculate_once(self):
        self._invalidate_result()
        if self.source.currentData() is None:
            self.output.setPlainText('사용 가능한 장비 기준이 없습니다.')
            return
        panel_mode = self.developer and self.goal.currentData() == 'panel_crit'
        coeff = {f: spin.value() for f, spin in self.coefficients.items() if spin.value()}
        if not coeff and not panel_mode:
            self.advanced_toggle.setChecked(True)
            show_error(self, '장비·리몰딩 추천 실패', '하나 이상의 능력치 가중치를 설정하세요.')
            return
        try:
            token = self.repo.state_token(), formation_file_token(self.repo.path)
            if token != self._initial_token:
                raise ValueError('계정 또는 제대가 변경되었습니다. 창을 다시 열어주세요.')
        except (ValueError, RuntimeError, OSError) as exc:
            show_error(self, '장비·리몰딩 추천 실패', str(exc))
            return
        path, pid = self.repo.path, self.plan_id
        options = {'source': self.source.currentData(), 'coefficients': coeff,
                   'objective_mode': 'panel_crit' if panel_mode else 'weighted',
                   'member_coefficients': ({p: {c.currentData(): 1} for p,c in self.member_goals.items() if c.currentData() is not None} or None) if not panel_mode else None,
                   'search_depth': self.search_depth.currentData() if panel_mode else 'balanced',
                   'expand_slots': panel_mode and self.expand_slots.isChecked(),
                   'fill_empty_keys': panel_mode and self.expand_slots.isChecked() and self.fill_empty_keys.isChecked(),
                   'static_only': panel_mode and self.expand_slots.isChecked() and self.static_only.isChecked(),
                   'priority_keys': list(self.priority_keys), 'character_level_override': self.level_override,
                   'required_sets': {p: c.currentData() for p, c in self.sets.items() if c.currentData() is not None},
                   'preserve_sets': self.preserve.isChecked(), 'protect_external': self.protect.isChecked(),
                   'hypotheses': self.developer and self.hypotheses.isChecked()}

        self.status.setText('계산 중…')
        self.output.setPlainText('부착물·공용키·리몰딩 계산 중…')

        def calculate(progress, cancelled):
            stage = '계정 및 제대 검증'
            def report(text):
                nonlocal stage
                stage = text
                progress(text)
            try:
                with Repository(path) as worker:
                    worker_start = worker.state_token()
                    if formation_file_token(path) != token[1]:
                        raise ValueError('계산 기준이 변경되었습니다.')
                    result = preview_integrated_loadouts(worker, pid, **options,
                                                         should_cancel=cancelled, progress=report)
                    if worker.state_token() != worker_start or formation_file_token(path) != token[1]:
                        raise ValueError('계산 기준이 변경되었습니다.')
                    return result, None
            except AssignmentCancelled:
                return None, None
            except SetUnavailable as exc:
                return None, (f'{stage}\n{exc}\n지정 세트와 기존 세트 유지 조건을 확인하세요.\n'
                              '고급 설정에서 외부 장착 보호 여부도 확인할 수 있습니다.')
            except Exception as exc:
                return None, f'{stage}\n{type(exc).__name__}: {exc}'

        task = _AssignmentProgress(calculate, self)
        result = task.run()
        if task.error:
            self.status.setText('계산 실패')
            self.output.setPlainText(task.error)
            show_error(self, '장비·리몰딩 추천 실패', task.error)
        elif result is None:
            self.status.setText('계산 취소' if task.cancelled else '결과 없음')
            self.output.setPlainText('계산 취소' if task.cancelled else '계산 결과를 받지 못했습니다. 다시 계산하세요.')
        if result is not None:
            try:
                if (self.repo.state_token(), formation_file_token(path)) != token:
                    raise ValueError('계산 기준이 변경되었습니다. 다시 계산하세요.')
            except (ValueError, RuntimeError, OSError) as exc:
                self._invalidate_result()
                show_error(self, '장비·리몰딩 추천 실패', str(exc))
                return
            self._result = result
            self._result_token = token
            self.status.setText('계산 완료 · 결과 확인 후 계획 저장')
            self._render_result()
            self._show_comparison()
            self.export_button.setEnabled(True)
            self.scenario_button.setEnabled(self.developer and bool(result.get('panel_details')))
            self.plan_review_button.setEnabled(self.developer and bool(result.get('panel_details')))
            self.apply_button.setEnabled(True)
            self._revision_timer.start()
