"""Account-based partial panel, separate from the manual planner."""
from math import floor, ceil
from fractions import Fraction
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QFormLayout, QComboBox, QLabel,
                               QLineEdit, QPushButton, QHBoxLayout, QTextBrowser,
                               QTreeWidget, QTreeWidgetItem)
from ...services.panel_calculation import AccountPanel, METRICS, SOURCES, SECTIONS, RULES, display_number, observed_number
from ...services.panel_research import PanelResearch, SCENARIOS, scenario_assumptions, formula_candidates
from ..widgets import configure_tree_widget
from ..app_settings import AppSettings


class AccountPanelWidget(QWidget):
    def __init__(self, repo, names, doll_id=None, parent=None):
        super().__init__(parent)
        self.repo, self.names, self.initial_id = repo, names, doll_id
        self.panel = None
        self.research = None
        self.overrides = {}
        self.developer = AppSettings().developer_mode()
        root = QVBoxLayout(self)
        self.note = QLabel('연구 전용 · 실측 검증 전' if self.developer else '현재 장착 상태의 최종 능력치 (CSV 기준) · 장비 최적화는 제대 편성에서 실행하세요.')
        self.note.setWordWrap(True)
        root.addWidget(self.note)
        self.load_button = QPushButton('계정 능력치 불러오기')
        self.load_button.clicked.connect(self.load)
        root.addWidget(self.load_button)
        form = QFormLayout()
        root.addLayout(form)
        self.doll = QComboBox()
        self.metric = QComboBox()
        for key, name in METRICS.items():
            self.metric.addItem(name, key)
        from .doll_picker import doll_combo_picker
        selector, self.doll_picker = doll_combo_picker(repo, self.doll, self)
        form.addRow('인형', selector)
        form.addRow('구성 요소 보기', self.metric)
        self.table = QTreeWidget()
        self.table.setHeaderLabels(['구성 요소', '구분', '수치', '상태'])
        self.table.setRootIsDecorated(False)
        configure_tree_widget(self.table, widths={0:150, 1:135, 2:115, 3:110})
        root.addWidget(self.table, 2)
        research_controls = QWidget(self)
        edit = QFormLayout(research_controls)
        root.addWidget(research_controls)
        research_controls.setVisible(self.developer)
        self.table.setVisible(True)
        self.source = QComboBox()
        self.value = QLineEdit()
        self.value.setPlaceholderText('직접 입력 (가상 계산)')
        edit.addRow('미확인 항목', self.source)
        edit.addRow('가상 수치', self.value)
        buttons = QHBoxLayout()
        self.apply = QPushButton('적용')
        self.reset = QPushButton('입력 초기화')
        buttons.addWidget(self.apply)
        buttons.addWidget(self.reset)
        edit.addRow(buttons)
        self.observed = QLineEdit()
        self.observed.setPlaceholderText('게임 표시값 (선택)')
        self.observation_mode = QComboBox()
        self.observation_mode.addItem('상세 화면 (소수 둘째 자리)', 'detail')
        self.observation_mode.addItem('개요 화면 (정수)', 'overview')
        edit.addRow('실측 화면', self.observation_mode)
        self.observation_mode.currentIndexChanged.connect(self.refresh)
        edit.addRow('실측 수치', self.observed)
        self.scenario = QComboBox()
        for key, (name, _) in SCENARIOS.items():
            self.scenario.addItem(name, key)
        self.scenario.setToolTip('가설 선택 · 미확인 항목을 제외해 영향 비교')
        self.research_button = QPushButton('가설 비교')
        self.research_button.setToolTip('계산 결과는 실제 계정에 적용하지 않습니다.')
        self.research_button.clicked.connect(self.load_research)
        self.scenario.currentIndexChanged.connect(self.clear_research)
        edit.addRow(self.scenario, self.research_button)
        self.output = QTextBrowser()
        root.addWidget(self.output, 1)
        self.doll.currentIndexChanged.connect(self.selection_changed)
        self.metric.currentIndexChanged.connect(self.selection_changed)
        self.apply.clicked.connect(self.apply_value)
        self.reset.clicked.connect(self.selection_changed)
        self.observed.textChanged.connect(self.refresh)
        self.source.currentIndexChanged.connect(self.source_changed)
        self.set_loaded(False)

    def set_loaded(self, enabled):
        self.doll_picker.setEnabled(enabled and self.doll.count() > 0)
        for widget in (self.doll, self.metric, self.source, self.value, self.apply, self.reset, self.observed, self.observation_mode, self.scenario, self.research_button):
            widget.setEnabled(enabled and (self.developer or widget in (self.doll, self.metric)))

    def load(self):
        self.load_button.setEnabled(False)
        self.panel = None
        self.research = None
        self.table.clear()
        self.doll.clear()
        self.set_loaded(False)
        self.overrides.clear()
        try:
            panel = AccountPanel.from_repo(self.repo)
            if panel is None:
                self.output.setPlainText('최신 계정 백업을 가져오세요.')
                return
            self.panel = panel
            self.doll.blockSignals(True)
            try:
                developer = AppSettings().developer_mode()
                unknown = 0
                for did in sorted(panel.doll_ids, key=lambda d: (str(self.names.get(d) or d), d)):
                    name = self.names.get(did)
                    if not name:
                        unknown += 1
                        name = f'인형 ID {did}' if developer else f'이름 미등록 인형 {unknown}'
                    self.doll.addItem(str(name), did)
                index = self.doll.findData(self.initial_id)
                if index >= 0:
                    self.doll.setCurrentIndex(index)
            finally:
                self.doll.blockSignals(False)
            self.set_loaded(True)
            self.selection_changed()
        except (ValueError, OSError, KeyError, TypeError):
            self.panel = None
            self.set_loaded(False)
            self.output.setPlainText('계정 또는 참조 데이터 검증 실패')
        finally:
            self.load_button.setEnabled(True)

    def clear_research(self, *_):
        self.research = None
        self.refresh()

    def load_research(self):
        if self.panel is None or not self.developer:
            return
        self.research_button.setEnabled(False)
        self.research = None
        try:
            self.research = PanelResearch.from_repo(self.repo, self.panel, self.scenario.currentData())
            self.refresh()
        except (ValueError, OSError, KeyError, TypeError):
            self.output.setPlainText('계정 또는 가설 검증 실패 · 계정 능력치를 다시 불러오세요.')
        finally:
            self.research_button.setEnabled(True)

    def selection_changed(self, *_):
        self.overrides.clear()
        self.source.clear()
        self.value.clear()
        self.observed.clear()
        if self.panel is None or self.doll.currentData() is None:
            return
        if not self.developer:
            self.refresh()
            return
        data = self.panel.metric(self.doll.currentData(), self.metric.currentData())
        for group, source in data['missing']:
            self.source.addItem(f'{SOURCES.get(source, source)} · {SECTIONS[group]}', (group, source))
        self.apply.setEnabled(bool(data['missing']))
        self.value.setEnabled(bool(data['missing']))
        self.refresh()

    def source_changed(self, *_):
        key = self.source.currentData()
        self.value.setText(self.overrides.get(tuple(key), '') if key is not None else '')

    def apply_value(self):
        if not self.developer or self.panel is None or self.source.currentData() is None:
            return
        key = tuple(self.source.currentData())
        proposed = dict(self.overrides)
        if self.value.text().strip():
            proposed[key] = self.value.text()
        else:
            proposed.pop(key, None)
        try:
            self.panel.metric(self.doll.currentData(), self.metric.currentData(), overrides=proposed)
        except ValueError as exc:
            self.output.setPlainText(str(exc))
            return
        self.overrides = proposed
        self.refresh()

    def refresh(self, *_):
        if self.panel is None or self.doll.currentData() is None:
            return
        if not self.developer:
            did = self.doll.currentData()
            lines = []
            for key, name in METRICS.items():
                result = self.panel.calculated_combat_metric(did, key)
                suffix = '%' if key in ('crit_pp', 'crit_damage_pp') else ''
                if result['value'] is not None:
                    value = display_number(result['value']) + suffix
                elif result.get('display_status') == 'display_tie_unverified':
                    exact = result['exact'] * 100
                    value = f'{display_number(Fraction(floor(exact), 100))} ~ {display_number(Fraction(ceil(exact), 100))} (표시 반올림 미확정)'
                else:
                    value = '계산 불가 · 참조 또는 계정 상태 확인 필요'
                lines.append(f'{name}: {value}')
            self.output.setPlainText('\n'.join(lines))
            self.table.clear()
            detail = self.panel.metric(did, self.metric.currentData(), display_mode='detail')
            for row in detail['rows']:
                value = display_number(row['value'])
                self.table.addTopLevelItem(QTreeWidgetItem([
                    SOURCES.get(row['source'], row['source']), SECTIONS[row['section']], value,
                    '계산 구성값' if row['value'] is not None else '확인 필요']))
            return
        observed = self.observed.text().strip()
        observation_error = None
        if observed:
            try:
                observed_number(observed)
            except ValueError as exc:
                observation_error = str(exc)
                observed = None
        try:
            result = self.panel.metric(self.doll.currentData(), self.metric.currentData(),
                                       overrides=self.overrides, observed=observed,
                                       display_mode=self.observation_mode.currentData())
        except ValueError as exc:
            self.output.setPlainText(str(exc))
            return
        self.table.clear()
        developer = AppSettings().developer_mode()
        for row in result['rows']:
            status = {'manual': '직접 입력', 'unresolved': '미확인', 'candidate': '참고값'}[row['status']]
            bounds = row.get('candidate_range')
            number = ' ~ '.join(map(display_number, bounds)) if bounds is not None else display_number(row['value'])
            item = QTreeWidgetItem([SOURCES.get(row['source'], row['source']), SECTIONS[row['section']],
                                    number, status])
            explanation = {'manual': '직접 입력한 가상 수치 (저장하지 않음)',
                           'unresolved': '데이터 또는 적용 규칙을 확인할 수 없습니다.',
                           'candidate': '현재 데이터로 계산한 참고값입니다.'}[row['status']]
            if bounds is not None:
                explanation = '정적 단계별 참고 범위입니다. 현재 단계는 미확인입니다.'
            if row['basis'] == 'corroborated_first_stage_candidate':
                explanation = '실험·화면과 일치한 모델의 초기 단계 참고값입니다. 현재 증폭 단계는 직접 관측되지 않았습니다.'
            item.setToolTip(3, '\n'.join([explanation, row['basis'], *row['blockers']]) if developer else explanation)
            self.table.addTopLevelItem(item)
        coverage = self.panel.coverage(self.doll.currentData())
        lines = [f"기본 합산 {coverage['total'] - coverage['incomplete']}/{coverage['total']} · 적용 규칙 보류 {coverage['rule_unresolved']}개"]
        for group, data in result['groups'].items():
            suffix = ' (부분합)' if not data['complete'] else ''
            lines.append(f"{SECTIONS[group]}: {display_number(data['subtotal'])}{suffix}")
        label = '가상 합산값' if result['manual_count'] else '합산값 (적용 규칙 보류)' if result['rules'] else '합산 참고값'
        lines.append(f"{label}: {display_number(result['modeled'])}")
        if result['modeled_range'] is not None:
            label = '가상 모델 범위' if result['manual_count'] else '합산 모델 범위 (실측 미검증)'
            lines.append(f"{label}: {' ~ '.join(map(display_number, result['modeled_range']))}")
        if result['predicted'] is not None and result['predicted'] != result['modeled']:
            label = '상세 표시 후보' if result['display_mode'] == 'detail' else '개요 올림 후보'
            lines.append(f"{label}: {display_number(result['predicted'])}")
        if result['manual_count']:
            lines.append(f"가상 입력 {result['manual_count']}개 · 저장 및 추천 미반영")
        if result['remaining']:
            lines.append(f"미확인 구성 요소 {len(result['remaining'])}개")
        lines.extend(RULES.get(rule, rule if developer else '추가 적용 규칙 미검증') for rule in result['rules'])
        if observation_error:
            lines.append(observation_error)
        elif result['observed'] is not None:
            lines.append(f"실측 − 표시 예상값: {display_number(result['residual'])}")
        # Formula comparison uses complete inputs only. No preferred formula
        # is selected automatically from an observation.
        groups = result['groups']
        if self.research is not None:
            compared = self.research.compare(self.doll.currentData(), self.metric.currentData(),
                                             observed=observed, display_mode=result['display_mode'])
            lines.append('')
            lines.append('연구 가설 (가상 입력 미반영)')
            coverage = self.research.coverage(self.doll.currentData())
            lines.append(f"가설 합산 {coverage['total'] - coverage['incomplete']}/{coverage['total']} · 적용 규칙 보류 {coverage['rule_unresolved']}개")
            lines.append(scenario_assumptions(self.research.variant))
            lines.append(f"미확인 항목: {compared['before_missing']} → {compared['after_missing']}")
            for row in compared['changes']:
                section, source = row['key']
                lines.append(f"{SOURCES.get(source, source)} · {SECTIONS[section]}: "
                             f"{display_number(row['before'])} → {display_number(row['after'])}")
            for row in compared['remaining']:
                section, source = row['key']
                lines.append(f'미확인: {SOURCES.get(source, source)} · {SECTIONS[section]}')
            lines.append(f"가설 계산값: {display_number(compared['modeled'])}")
            if compared['predicted'] is not None and compared['predicted'] != compared['modeled']:
                lines.append(f"가설 표시 예상값: {display_number(compared['predicted'])}")
            if compared['observed'] is not None:
                lines.append(f"실측 − 가설 표시 예상값: {display_number(compared['residual'])}")
            lines.extend(RULES.get(rule, rule if developer else '추가 적용 규칙 미검증') for rule in compared['rules'])
            groups = compared['groups']
        candidates = formula_candidates(groups, result['observed'], display_mode=result['display_mode'])
        if candidates:
            lines.append('')
            lines.append('가산 순서·올림 비교 (미검증)')
            for candidate in candidates:
                order = '비율 적용 후' if candidate['position'] == 'after_percent' else '비율 적용 전'
                rounding = {'ceil': '개요 올림', 'hundredths': '상세 소수 둘째 자리', 'none': '원수치'}[candidate['rounding']]
                line = f"{order} · {rounding}: {display_number(candidate['prediction'])}"
                if candidate['residual'] is not None:
                    line += f" (실측 차이 {display_number(candidate['residual'])})"
                lines.append(line)
        evidence = self.panel.results[self.doll.currentData()]
        food = evidence.get('food_state_candidate') or {}
        if self.metric.currentData() in ('attack', 'defense', 'hp'):
            food_status = food.get('status')
            if food_status == 'field_absent':
                lines.append('음식: 초기 상태 · 능력치 +0' if food.get('initial_zero_corroborated') else '음식: 미확인')
            elif food_status in (None, 'unavailable'):
                lines.append('음식: 수집 정보 없음')
            elif food_status == 'partial_byte_layout_candidate':
                stage = food.get(self.metric.currentData() + '_stage')
                if food.get('unmapped_nonzero') is not False:
                    lines.append('음식: 미해석 필드 존재')
                else:
                    lines.append(f'음식 단계 (후보): {display_number(stage)}')
        aux = self.panel.auxiliary(self.doll.currentData())
        lines.append('기본 참조: ' + ' · '.join(f'{name} {display_number(aux.get(key))}' for key, name in
                     (('movement', '이동'), ('stability', '안정'), ('stability_defense_pp', '안정 방어 %p'))))
        self.output.setPlainText('\n'.join(lines))
