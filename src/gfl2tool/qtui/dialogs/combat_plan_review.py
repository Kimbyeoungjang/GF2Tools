"""Read-only JSON-based review of a fixed, audited formation recommendation."""
import json
from decimal import Decimal
from pathlib import Path
from PySide6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QFileDialog, QHBoxLayout, QLabel, QPushButton, QTextBrowser
from ...atomic_io import atomic_text_writer
from ...services.combat_plan_review import compare_plan_review, reviewed_plan_members, scenario_template
from ...services.combat_plan_candidates import compare_plan_candidates, SCHEMA, MAX_CANDIDATES
from ..widgets import dialog_layout, show_error


class CombatPlanReviewDialog(QDialog):
    def __init__(self, preview, parent=None):
        super().__init__(parent)
        self.preview = preview
        self.members = reviewed_plan_members(preview)
        self.names = dict(preview['names'])
        self.setWindowTitle('제대 전투 조건 비교 (연구용)')
        self.resize(720, 480)
        root = dialog_layout(self)
        note = QLabel('조건 양식 저장 → JSON의 미입력(null) 항목 작성 → 비교. 합연산 가정의 직접 타격만 비교하며 제대 계획은 변경하지 않습니다.')
        note.setWordWrap(True)
        root.addWidget(note)
        traits = QCheckBox('현재 리몰딩 조건부 효과 포함 (연구용)')
        traits.setEnabled(set(preview.get('current_remolding_details', {})) == set(self.members))
        traits.setToolTip('현재 장착 특성만 전후 동일 적용. 추천 리몰딩·현상·미해석 특성은 제외.')
        traits.toggled.connect(self.toggle_remolding)
        root.addWidget(traits)
        actions = QHBoxLayout()
        save = QPushButton('조건 양식 저장')
        save.clicked.connect(self.save_template)
        actions.addWidget(save)
        load = QPushButton('조건 파일 비교')
        load.clicked.connect(self.load_review)
        actions.addWidget(load)
        alternatives = QPushButton('후보 파일 비교')
        alternatives.setToolTip('같은 기존 장비와 전투 조건으로 작성한 후보 JSON 2~8개를 비교합니다.')
        alternatives.clicked.connect(self.load_candidates)
        actions.addWidget(alternatives)
        root.addLayout(actions)
        self.output = QTextBrowser()
        root.addWidget(self.output, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def toggle_remolding(self, enabled):
        self.members = reviewed_plan_members(self.preview, include_current_remolding=enabled)
        self.output.clear()

    def save_template(self):
        path, _ = QFileDialog.getSaveFileName(self, '조건 양식 저장', 'gf2-combat-plan-review.json', 'JSON (*.json)')
        if not path:
            return
        try:
            with atomic_text_writer(Path(path)) as handle:
                json.dump(scenario_template(self.members), handle, ensure_ascii=False, indent=2, default=str)
        except (ValueError, OSError, TypeError) as exc:
            show_error(self, '조건 양식 저장 실패', exc)

    def load_review(self):
        path, _ = QFileDialog.getOpenFileName(self, '조건 파일 비교', '', 'JSON (*.json)')
        if not path:
            return
        try:
            with Path(path).open('rb') as handle:
                raw = handle.read(256*1024+1)
            if len(raw)>256*1024:
                raise ValueError('조건 파일은 256 KiB 이하여야 합니다.')
            data = json.loads(raw, parse_float=Decimal)
            expected = json.loads(json.dumps(self.members, default=str))
            if not isinstance(data,dict) or data.get('members') != expected:
                raise ValueError('현재 추천의 능력치·장비와 일치하지 않습니다. 현재 양식을 다시 저장하세요.')
            result = compare_plan_review(**data)
        except (ValueError, OSError, TypeError, KeyError) as exc:
            self.output.clear()
            show_error(self, '조건 비교 실패', exc)
            return
        lines = [f"비교 {result['member_scenario_comparisons']}건 · 감소 {result['regression_count']}건", '직접 타격 연구 모델 · 실제 피해량 미확정', '']
        if result['current_remolding_included']:
            lines.append('현재 장착 리몰딩의 지원 조건부 효과만 반영 · 미반영 특성 ' + str(sum(len(x) for x in result['unmodeled_remolding_ids'].values())) + '개')
        for scenario in result['scenarios']:
            totals = scenario['expected_total']
            lines.append(f"{scenario['name']}: {totals['before']:,.2f} → {totals['after']:,.2f} ({scenario['difference']:+,.2f})")
            for pos,row in scenario['members'].items():
                marker = ' [감소]' if row['difference']<0 else ''
                lines.append(f"  {pos}. {self.names[pos]}: {row['difference']:+,.2f}{marker}")
            lines.append('')
        self.output.setPlainText('\n'.join(lines))

    def load_candidates(self):
        paths, _ = QFileDialog.getOpenFileNames(self, '후보 파일 비교', '', 'JSON (*.json)')
        if not paths:
            return
        try:
            if not 2<=len(paths)<=MAX_CANDIDATES:
                raise ValueError('후보 파일 2~8개를 선택하세요.')
            candidates = []
            expected = json.loads(json.dumps(self.members, default=str))
            for i,path in enumerate(paths,1):
                with Path(path).open('rb') as handle:
                    raw = handle.read(256*1024+1)
                if len(raw)>256*1024:
                    raise ValueError('각 조건 파일은 256 KiB 이하여야 합니다.')
                data = json.loads(raw, parse_float=Decimal)
                candidates.append({'name':f'{i}. {Path(path).name}'[:100], 'review':data})
            if not any(isinstance(item['review'],dict) and item['review'].get('members')==expected for item in candidates):
                raise ValueError('현재 추천에서 저장한 조건 파일을 하나 이상 포함하세요.')
            result = compare_plan_candidates(schema=SCHEMA,candidates=candidates)
        except (ValueError,OSError,TypeError,KeyError) as exc:
            self.output.clear()
            show_error(self, '후보 비교 실패', exc)
            return
        lines = ['직접 타격 연구 모델 · 제대 계획은 변경하지 않습니다.', '']
        for row in result['candidates']:
            status = '비감소' if row['eligible'] else '감소 있음'
            lines.append(f"{row['name']}: {status} · 감소 {row['review']['regression_count']}건")
        lines.extend(['','모든 인형·조건 비감소 및 개선 후보:'])
        lines.extend(result['pareto_front'] or ['없음 — 현재 장비 유지'])
        if len(result['pareto_front'])>1:
            lines.append('조건별 장단점이 있어 단일 최적 후보를 정하지 않습니다.')
        self.output.setPlainText('\n'.join(lines))
