"""Developer-only file-based dummy statistical research dialog."""
import json
from pathlib import Path

from PySide6.QtCore import QThreadPool, Qt
from PySide6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QListWidget,
                               QPushButton, QTextBrowser)

from ...atomic_io import atomic_write_bytes
from ...services.doll_combat.acid_dummy_workbench import (
    StatisticalWorkbench, read_limited, MAX_INPUT_BYTES, MAX_REPORT_BYTES,
)
from ...services.doll_combat.dummy_observation_csv import MAX_BYTES
from ..widgets import dialog_layout, show_error
from ..workers import run_worker


class AcidDummyWorkbenchDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle('허수아비 실측 검증 · 개발자 연구용')
        self.session = None
        self.account_draft = None
        self.busy = False
        self.pool = QThreadPool.globalInstance()
        root = dialog_layout(self, preferred=(900, 680), minimum=(680, 540))
        note = QLabel('조건 JSON → 계획 저장/확인 → CSV 양식 작성 및 불러오기 → 통계 검정. '
                      '독립 반복 및 동일 행동 경로 확인이 필요합니다. 미기각은 공식 확정이 아닙니다. '
                      '게임 자동 수집이나 계정 데이터 변경은 하지 않습니다.')
        note.setWordWrap(True)
        root.addWidget(note)
        row = QHBoxLayout()
        self.load_button = self._button(row, '조건 JSON 열기', self.load_input)
        self.save_plan_button = self._button(row, '계획 기록 저장', self.save_plan)
        self.verify_button = self._button(row, '저장 계획 확인', self.verify_plan)
        root.addLayout(row)
        row = QHBoxLayout()
        self.account_button = self._button(row, '계정 CSV ZIP으로 초안 생성', self.load_account_draft)
        self.draft_button = self._button(row, '조건 초안 저장', self.save_account_draft)
        self.edit_button = self._button(row, '전투 조건 편집', self.edit_account_draft)
        self.reference_button = self._button(row, '계정 후보 기록 저장', self.save_account_reference)
        root.addLayout(row)
        self.panel_candidates = QCheckBox('계산 패널 후보를 초안에 반영 (실측 확인 필요)')
        root.addWidget(self.panel_candidates)
        self.status = QLabel('조건 JSON을 선택하세요.')
        self.status.setWordWrap(True)
        root.addWidget(self.status)
        self.experiments = QListWidget()
        root.addWidget(self.experiments, 1)
        self.detail = QLabel()
        self.detail.setWordWrap(True)
        self.detail.setTextFormat(Qt.TextFormat.PlainText)
        root.addWidget(self.detail)
        row = QHBoxLayout()
        self.template_button = self._button(row, '선택 CSV 양식 저장', self.save_template)
        self.attach_button = self._button(row, '선택 CSV 불러오기', self.attach_csv)
        self.remove_button = self._button(row, '선택 CSV 제거', self.remove_csv)
        root.addLayout(row)
        self.output = QTextBrowser()
        root.addWidget(self.output, 2)
        row = QHBoxLayout()
        self.compare_button = self._button(row, '실측 통계 검정', self.compare)
        self.export_button = self._button(row, '검정 결과 저장', self.export_result)
        row.addStretch(1)
        self.close_button = self._button(row, '닫기', self.reject)
        root.addLayout(row)
        self.experiments.currentRowChanged.connect(self._sync)
        self._sync()

    @staticmethod
    def _button(row, label, callback):
        button = QPushButton(label)
        button.clicked.connect(callback)
        row.addWidget(button)
        return button

    def _selected(self):
        index = self.experiments.currentRow()
        if self.session is not None and 0 <= index < len(self.session.plan['experiments']):
            return self.session.plan['experiments'][index]['label']
        return None

    def _sync(self, *_):
        active = not self.busy
        ready = active and self.session is not None
        recorded = ready and self.session.recorded
        label = self._selected()
        attached = self.session.attached_labels if ready else ()
        self.load_button.setEnabled(active)
        self.account_button.setEnabled(active)
        self.draft_button.setEnabled(active and self.account_draft is not None and bool(self.account_draft['statistical_input']['experiments']))
        self.reference_button.setEnabled(active and self.account_draft is not None)
        self.panel_candidates.setEnabled(self.draft_button.isEnabled())
        self.edit_button.setEnabled(self.draft_button.isEnabled())
        self.close_button.setEnabled(active)
        self.experiments.setEnabled(ready)
        self.save_plan_button.setEnabled(ready)
        self.verify_button.setEnabled(ready)
        self.template_button.setEnabled(recorded and label is not None)
        self.attach_button.setEnabled(recorded and label is not None)
        self.remove_button.setEnabled(recorded and label in attached)
        self.compare_button.setEnabled(recorded and bool(attached))
        self.export_button.setEnabled(ready and self.session.result is not None)
        if ready and label is not None:
            p = self.session.experiment(label)['protocol']
            scope = {'predicted_damage': '전체 계산 피해', 'effective_hp_loss': '유효 HP 감소량'}[p['damage_scope']]
            selector = p.get('damage_filter')
            if selector:
                scope += ' / 분리: ' + ', '.join(f'{k}={v}' for k,v in selector.items()) + ' (사용자 확인 가정)'
            self.detail.setText(f"스테이지: {p['stage']} · 빌드: {p['game_build']} · 조건: {p['setup_label']}\n측정 범위: {scope} · 종료 {p['turns']}턴 · 수동 경로 확인")
        else:
            self.detail.clear()

    def _refresh(self):
        previous = self.experiments.currentRow()
        self.experiments.clear()
        if self.session is None:
            self._sync()
            return
        plan = self.session.plan
        for e in plan['experiments']:
            label = e['label']
            state = 'CSV 확인 완료' if label in self.session.attached_labels else 'CSV 미입력'
            self.experiments.addItem(f"{label} · {e['fixed_runs']}회 · {e['protocol']['turns']}턴 · {state}")
        if self.experiments.count():
            self.experiments.setCurrentRow(max(0, min(previous, self.experiments.count()-1)))
        record = '계획 기록 확인 완료' if self.session.recorded else '계획 기록 저장/확인 필요'
        self.status.setText(f"{record} · 총 {plan['total_requested_runs']}회 · 개별 유의수준 {plan['per_test_alpha']}")
        self._sync()

    def _show_plan(self):
        plan = self.session.plan
        self.output.setPlainText('\n'.join([
            f"계획 토큰: {plan['plan_token']}",
            f"전체 가설 {len(plan['candidates'])}개 · 구분 가능 쌍 {plan['bounded_pair_count']}개",
            f"미구분 쌍 {len(plan['unresolved_pairs'])}개 · 제외 조건/대비 {len(plan['skipped'])}개",
            '실측 조건과 경로가 일치하는 모든 고정 표본을 기록하세요.',
            'CSV의 same_setup, completed, path_matches는 직접 확인 후 true/false를 입력하세요.',
            'damage에는 계획의 피해 집계 범위에 맞는 정수값을 입력하세요.',
            '계획 기록은 로컬 계산 일치 확인용이며 사전 등록 시각을 증명하지 않습니다.',
            '분리 피해의 실제 집계 일치는 별도 확인 가정이며 게임에서 검증된 공식이 아닙니다.',
        ] + (['지원·강산 명목 원장 확률 분포는 저장한 계획 JSON의 nominal_effect_previews에 포함됩니다. 실제 게임 상태가 아닙니다.']
             if plan.get('nominal_effect_previews') else []) +
             (['강산 방어 가설 3종: 행동 시작 중첩·유효 방어력과 확률 분포는 nominal_defense_previews에 저장됩니다. 실제 공식 미확정.']
              if plan.get('nominal_defense_previews') else []) +
             (['통계 대비 상한 초과: 예측만 제공하며 고정 표본을 배정하지 않습니다.']
              if any(p['reason']=='nominal_defense_contrast_budget_exceeded' for p in plan['skipped']) else []) +
             [f"분리 피해 {p['label']}: 분포 {len(p['distribution_groups'])}그룹 · 제외 {len(p['excluded_candidate_ids'])}가설 · "
              + ('예측만 (집계 미확인)' if p['receipt_scope_requires_game_counter_check'] else '사용자 집계 확인 가정')
              + ' · 상세는 scoped_damage_previews' for p in plan.get('scoped_damage_previews', [])]))

    def _start(self, fn, callback):
        self.busy = True
        self._sync()
        self.status.setText('계산 중 · 완료 전에는 창을 닫을 수 없습니다.')
        try:
            run_worker(self.pool, fn, on_result=callback, on_error=self._error, on_finished=self._finished)
        except Exception as exc:
            self._finished()
            show_error(self, '연구 계산 시작 실패', exc)

    def _error(self, error):
        self.output.clear()
        show_error(self, '연구 계산 실패', error.strip().splitlines()[-1] if error.strip() else '알 수 없는 오류')

    def _finished(self):
        self.busy = False
        if self.session is None:
            self.status.setText('계정 초안 · 수동 확인 필요' if self.account_draft is not None else '조건 JSON을 선택하세요.')
        self._refresh()

    def load_input(self):
        path, _ = QFileDialog.getOpenFileName(self, '조건 JSON 열기', '', 'JSON (*.json)')
        if not path:
            return
        self.session = None
        self.account_draft = None
        self.experiments.clear()
        self.output.clear()
        self._start(lambda: StatisticalWorkbench(read_limited(path, MAX_INPUT_BYTES)), self._loaded)

    def load_account_draft(self):
        path, _ = QFileDialog.getOpenFileName(self, '검증된 계정 CSV ZIP 선택', '', 'ZIP (*.zip)')
        if not path:
            return
        from ...services.doll_combat.acid_dummy_account import read_account_dummy_draft
        self.session = None
        self.account_draft = None
        self.experiments.clear()
        self.output.clear()
        self._start(lambda: read_account_dummy_draft(path), self._account_loaded)

    def _account_loaded(self, draft):
        self.account_draft = draft
        self.panel_candidates.setChecked(False)
        lines = ['계정 기반 단일 타격 초안 · 실제 발동 및 전투 능력치 미확인',
                 '전투 조건 편집에서 인형과 스킬을 선택하거나 조건 초안을 저장해 수동 편집하세요.',
                 '패널 후보 반영은 선택 사항입니다. 장비 발동 효과와 적 상태를 별도 확인하세요.']
        for row in draft['members']:
            lines.append(f"\n인형 {row['doll_id']} · 돌파 {row['rank']} · 선택 스킬 {row['selected_skill_id']}")
            if row['reasons']:
                lines.append('제외 사유: '+', '.join(row['reasons']))
            for field, metric in row['panel_candidates'].items():
                lines.append(f"{field}: {metric['candidate'] if metric['candidate'] is not None else metric['status']}")
        self.output.setPlainText('\n'.join(lines))

    def edit_account_draft(self):
        from .acid_dummy_editor import AcidDummyEditorDialog
        if self.busy or self.account_draft is None:
            return
        dialog = AcidDummyEditorDialog(self.account_draft, use_panel_candidates=self.panel_candidates.isChecked(), parent=self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        raw = dialog.raw
        self.session = None
        self.experiments.clear()
        self.output.clear()
        self._start(lambda: StatisticalWorkbench(raw), self._loaded)

    def save_account_draft(self):
        from ...services.doll_combat.acid_dummy_account import export_draft_input
        data = export_draft_input(self.account_draft, use_panel_candidates=self.panel_candidates.isChecked())
        self._save('조건 초안 저장', 'gf2-account-dummy-draft.json', 'JSON (*.json)', self._json_bytes(data))

    def save_account_reference(self):
        self._save('계정 후보 기록 저장', 'gf2-account-dummy-reference.json', 'JSON (*.json)',
                   self._json_bytes(self.account_draft))

    def _loaded(self, session):
        self.session = session
        self._show_plan()

    def _save(self, title, filename, filter_text, raw):
        path, _ = QFileDialog.getSaveFileName(self, title, filename, filter_text)
        if not path:
            return False
        try:
            atomic_write_bytes(Path(path), raw)
        except OSError as exc:
            show_error(self, title+' 실패', exc)
            return False
        return True

    @staticmethod
    def _json_bytes(value):
        return json.dumps(value, ensure_ascii=False, indent=2).encode('utf-8')

    def save_plan(self):
        raw = self._json_bytes(self.session.plan)
        if self._save('계획 기록 저장', 'gf2-statistical-plan.json', 'JSON (*.json)', raw):
            self.session.verify_record(raw)
            self._refresh()

    def verify_plan(self):
        path, _ = QFileDialog.getOpenFileName(self, '저장 계획 확인', '', 'JSON (*.json)')
        if not path:
            return
        try:
            self.session.verify_record(read_limited(path, MAX_REPORT_BYTES))
        except (ValueError, OSError, TypeError) as exc:
            show_error(self, '계획 기록 확인 실패', exc)
            return
        self._refresh()

    def save_template(self):
        self._save('CSV 양식 저장', 'gf2-dummy-runs.csv', 'CSV (*.csv)', self.session.template(self._selected()))

    def attach_csv(self):
        path, _ = QFileDialog.getOpenFileName(self, '실측 CSV 불러오기', '', 'CSV (*.csv)')
        if not path:
            return
        try:
            self.session.attach(self._selected(), read_limited(path, MAX_BYTES))
        except (ValueError, OSError, TypeError) as exc:
            show_error(self, '실측 CSV 확인 실패', exc)
            return
        self._show_plan()
        self._refresh()

    def remove_csv(self):
        self.session.remove(self._selected())
        self._show_plan()
        self._refresh()

    def compare(self):
        self.session.result = None
        self.output.clear()
        self._start(self.session.compare, self._compared)

    def _compared(self, result):
        lines = ['통계 검정 완료' if result['complete'] else '부분 실측 검정 · 미완료 실험 존재']
        for key, name in [('statistically_rejected_candidate_ids', '통계적 기각'),
                          ('outside_support_candidate_ids', '예측 범위 외'),
                          ('not_rejected_tested_candidate_ids', '미기각'),
                          ('untested_candidate_ids', '미검정')]:
            ids = result[key]
            lines.append(f"{name} {len(ids)}개: {', '.join(map(str, ids)) or '없음'}")
        lines.append('미완료 실험: '+(', '.join(result['pending_experiments']) or '없음'))
        for row in result['results']:
            if row.get('damage_filter'):
                lines.append(f"{row['label']} 분리 집계: {row['damage_filter']} (사용자 확인 가정)")
        lines.append('미기각은 공식 확정이 아닙니다. 상세 대비 및 유의확률은 결과 JSON에 저장됩니다.')
        lines.append('\n가설 ID 대응표:')
        for candidate in self.session.plan['candidates']:
            axes = ', '.join(f'{k}={v}' for k, v in sorted(candidate['axes'].items()))
            lines.append(f"{candidate['candidate_id']}: {candidate['variant']} · {axes}")
        self.output.setPlainText('\n'.join(lines))

    def export_result(self):
        self._save('검정 결과 저장', 'gf2-statistical-result.json', 'JSON (*.json)', self._json_bytes(self.session.result))

    def reject(self):
        if not self.busy:
            super().reject()

    def closeEvent(self, event):
        if self.busy:
            event.ignore()
        else:
            super().closeEvent(event)
