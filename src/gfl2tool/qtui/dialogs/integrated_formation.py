"""Read-only three-resource preview for a saved formation."""
from __future__ import annotations

from pathlib import Path
import json

from PySide6.QtCore import QThreadPool, QTimer
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QHBoxLayout,
    QLabel, QMessageBox, QPushButton, QTextBrowser, QProgressBar,
)

from ... import reference
from ...repository import Repository
from ..app_settings import AppSettings
from ...services.integrated_formation import preview_formation, report_text
from ...services.integrated_formation_export import save_formation_preview
from ...services.integrated_formation_revision import formation_file_token, formation_inputs_current, changed_input_names
from ...services.key_allocation import ATTACK_RATIO, CRIT_INDEX
from ...services.part_allocation import ATTACK_ESTIMATE, CRIT_EXPECTATION
from ..jobs.revision import result_is_current
from ..widgets import BusyButton, CancellableJobDialogMixin, dialog_layout, show_error
from ..workers import run_cancellable_progress_worker


def _calculate(path, plan_id, priority, part_objective, key_objective, key_assumption,
               calibration, request_token, should_cancel, progress, generation, character_level_override=None):
    with Repository(path) as repo:
        worker_start = repo.state_token()
        files_start = formation_file_token(path)
        payload = reference.account_reference()
        from ...services.tactic_equipment import ImportedEquipmentStore
        imported = ImportedEquipmentStore(repo).load()
        result = preview_formation(
            repo, payload, imported, plan_id, priority_keys=priority,
            part_objective=part_objective, key_objective=key_objective,
            assume_key_to_part=key_assumption, assume_calibration=calibration,
            character_level_override=character_level_override,
            should_cancel=should_cancel,
            on_progress=lambda event: progress(json.dumps({**event, "generation": generation}, ensure_ascii=False)),
        )
        return request_token, worker_start, repo.state_token(), files_start, formation_file_token(path), result


class IntegratedFormationDialog(CancellableJobDialogMixin, QDialog):
    def __init__(self, repo, plan_id: int, priority_keys: list[str], parent=None, *, character_level_override=None):
        super().__init__(parent)
        self.setWindowTitle('장비·리몰딩 추천 (읽기 전용)')
        self.resize(830, 630)
        self.repo = repo
        self.developer = AppSettings().developer_mode()
        self.db_path = str(repo.path)
        self.plan_id = int(plan_id)
        self.priority_keys = list(priority_keys)
        self.level_override = character_level_override
        self.pool = QThreadPool.globalInstance()
        self._job_handle = None
        self._cancel_requested = False
        self._progress_generation = 0
        self._result = None
        self._result_token = None
        self._result_files = None
        self._active_files = None
        self._active_settings = None
        # A displayed recommendation must not remain actionable after an
        # external account/sidecar update. Poll only while a result exists.
        self._revision_timer = QTimer(self)
        self._revision_timer.setInterval(2500)
        self._revision_timer.timeout.connect(self._check_visible_result)
        root = dialog_layout(self)
        note = QLabel('키 · 파츠 · 리몰딩을 동일한 인형 우선순위로 계산합니다. 실제 장착/저장은 변경하지 않습니다.')
        note.setWordWrap(True)
        root.addWidget(note)
        form = QFormLayout()
        self.part_objective = QComboBox()
        self.part_objective.addItem('공격력 (잠정)', ATTACK_ESTIMATE)
        if self.developer:
            self.part_objective.addItem('치명 기대 지표 (연구용)', CRIT_EXPECTATION)
        self.key_objective = QComboBox()
        self.key_objective.addItem('공격력 비율 (잠정)', ATTACK_RATIO)
        if self.developer:
            self.key_objective.addItem('치명 기대 지표 (연구용)', CRIT_INDEX)
        self.key_assumption = QCheckBox('구형 CSV: 추천 키 능력치 연동 (잠정)')
        self.key_assumption.setToolTip('최신 검증 백업에서는 추천 공용키를 자동 반영합니다.')
        self.calibration = QCheckBox('파츠 교정량 추정 공식 사용')
        form.addRow('파츠 평가', self.part_objective)
        form.addRow('키 평가', self.key_objective)
        if self.developer:
            form.addRow(self.key_assumption)
            form.addRow(self.calibration)
        else:
            self.key_assumption.hide()
            self.calibration.hide()
        root.addLayout(form)
        self.run_button = BusyButton('통합 추천 계산')
        self.run_button.clicked.connect(self.calculate)
        actions = QHBoxLayout()
        self.run_button.setObjectName('AccentButton')
        actions.addWidget(self.run_button)
        self.cancel_button = QPushButton('계산 취소')
        self.cancel_button.setEnabled(False)
        self.cancel_button.clicked.connect(self.cancel_calculation)
        actions.addWidget(self.cancel_button)
        self.progress_label = QLabel('')
        self.progress_label.setWordWrap(True)
        self.progress_label.setVisible(False)
        root.addWidget(self.progress_label)
        self.progress_bar = QProgressBar()
        self.progress_bar.setTextVisible(True)
        self.progress_bar.setVisible(False)
        root.addWidget(self.progress_bar)
        self.export_button = QPushButton('결과 내보내기')
        self.export_button.setEnabled(False)
        self.export_button.clicked.connect(self.export_result)
        actions.addWidget(self.export_button)
        self.hide_uid_export = QCheckBox('내보낼 때 장착 UID 숨기기')
        self.hide_uid_export.setChecked(True)
        self.hide_uid_export.setVisible(AppSettings().developer_mode())
        actions.addWidget(self.hide_uid_export)
        root.addLayout(actions)
        self.output = QTextBrowser()
        self.output.setPlaceholderText('계산 결과가 여기에 표시됩니다.')
        root.addWidget(self.output, 1)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self.part_objective.currentIndexChanged.connect(self._invalidate_result)
        self.key_objective.currentIndexChanged.connect(self._invalidate_result)
        self.key_assumption.toggled.connect(self._invalidate_result)
        self.calibration.toggled.connect(self._invalidate_result)

    def _invalidate_result(self, *_args):
        had_result = self._result is not None
        self._revision_timer.stop()
        self._result = None
        self._result_token = None
        self._result_files = None
        self.export_button.setEnabled(False)
        if had_result:
            self.output.setPlainText('계산 조건이나 계정 데이터가 변경됐습니다. 다시 계산하세요.')

    def _check_visible_result(self):
        if self._result is not None and not self._preview_is_current():
            self._invalidate_result()

    def _settings(self):
        return (self.part_objective.currentData(), self.key_objective.currentData(),
                self.developer and self.key_assumption.isChecked(), self.developer and self.calibration.isChecked())

    def cancel_active_job(self) -> bool:
        # Also covers the standard Close/X path in CancellableJobDialogMixin.
        accepted = super().cancel_active_job()
        if accepted:
            self._cancel_requested = True
            self.cancel_button.setEnabled(False)
            self.output.setPlainText('계산 취소 요청 중…')
            self.progress_label.setText('계산 취소 요청 중…')
        return accepted

    def cancel_calculation(self):
        if self._job_handle is not None and not self._cancel_requested:
            self.cancel_active_job()

    def calculate(self):
        if self._job_handle is not None:
            return
        self._cancel_requested = False
        self._progress_generation += 1
        generation = self._progress_generation
        self._invalidate_result()
        self._active_settings = self._settings()
        try:
            self._active_files = formation_file_token(self.db_path)
            token = self.repo.state_token()
        except Exception as exc:
            show_error(self, '통합 추천 오류', exc)
            return
        self.run_button.set_busy(True, '계산 중…')
        self.cancel_button.setEnabled(True)
        self.output.setPlainText('통합 추천을 계산하고 있습니다…')
        self.progress_label.setVisible(True)
        self.progress_bar.setVisible(True)
        self.progress_label.setText('계산 준비 중…')
        self.progress_bar.setRange(0, 0)
        # Read Qt control values on the GUI thread before the worker starts.
        part_mode, key_mode, use_key, use_cal = self._active_settings
        priority = list(self.priority_keys)
        level = self.level_override
        for control in (self.part_objective, self.key_objective, self.key_assumption, self.calibration):
            control.setEnabled(False)
        try:
            self._job_handle = run_cancellable_progress_worker(
                self.pool,
                lambda progress, should_cancel: _calculate(
                    self.db_path, self.plan_id, priority,
                    part_mode, key_mode, use_key, use_cal,
                    token, should_cancel, progress, generation, level),
                on_progress=self._progress, on_result=self._ready,
                on_error=self._failed, on_finished=self._finished,
            )
        except Exception as exc:
            self._finished()
            self._failed(str(exc))

    def _progress(self, raw):
        # Queued signals can arrive after cancellation or completion.
        if self._cancel_requested or self._job_handle is None:
            return
        try:
            event = json.loads(raw)
            if event.get("generation") != self._progress_generation:
                return
            stage = str(event['stage'])
            step, steps = int(event['stage_index']), int(event['stage_total'])
            if not (1 <= step <= steps <= 5):
                return
            member, members = event.get('member_index'), event.get('member_total')
            done, total = event.get('work_done'), event.get('work_total')
            detail = str(event.get('detail') or '')
            unit = str(event.get('work_unit') or '작업')
            if done is not None and total is not None:
                done, total = int(done), int(total)
                if not (0 <= done <= total and 0 < total):
                    return
            label = f'단계 {step}/{steps} · {stage}'
            if member is not None and members is not None:
                member, members = int(member), int(members)
                if not 1 <= member <= members:
                    return
                label += f' · 인형 {member}/{members}'
            if detail:
                label += f' · {detail}'
            if done is not None and total is not None:
                label += f' · {done:,}/{total:,} {unit}'
                # QProgressBar takes 32-bit integers. Scale only the bar; the
                # exact integer counts remain visible in the label.
                if total <= 2_147_483_647:
                    self.progress_bar.setRange(0, total)
                    self.progress_bar.setValue(done)
                else:
                    self.progress_bar.setRange(0, 1000)
                    self.progress_bar.setValue(done * 1000 // total)
            else:
                self.progress_bar.setRange(0, 0)
            self.progress_label.setText(label)
        except (ValueError, KeyError, TypeError, OverflowError):
            return

    def _ready(self, payload):
        # A queued Qt result signal can arrive after a user-initiated cancel.
        # Never make such a preview actionable, even if all revisions match.
        if (self._cancel_requested or
                (self._job_handle is not None and self._job_handle.cancelled)):
            self._invalidate_result()
            self.output.setPlainText('계산이 취소됐습니다.')
            return
        request, worker_start, worker_end, files_start, files_end, result = payload
        try:
            current_files = formation_file_token(self.db_path)
            current_token = self.repo.state_token()
        except Exception:
            current_files = None
            current_token = None
        if (current_token is None
                or not result_is_current(request, worker_start, worker_end, current_token)
                or not formation_inputs_current(self._active_files, files_start, files_end, current_files)
                or self._settings() != self._active_settings):
            mismatch = changed_input_names(self._active_files or (), current_files or ())
            if not mismatch and files_start != files_end:
                mismatch = changed_input_names(files_start, files_end)
            if mismatch:
                detail = ", ".join(mismatch[:3])
                self.output.setPlainText(f'계산 기준 파일 변경: {detail} · 다시 계산하세요.')
            else:
                self.output.setPlainText('계정 또는 계산 조건이 변경됐습니다. 다시 계산하세요.')
            self.progress_label.setText('계산 결과 확인 필요')
            return
        self._result = result
        self._result_token = current_token
        self._result_files = current_files
        self.export_button.setEnabled(True)
        self.progress_label.setText('계산 완료 · 모든 단계')
        self.progress_bar.setRange(0, 1)
        self.progress_bar.setValue(1)
        self.output.setPlainText(report_text(result, hide_uids=not AppSettings().developer_mode()))
        self._revision_timer.start()

    def _failed(self, error):
        self._invalidate_result()
        if self._cancel_requested or (self._job_handle is not None and self._job_handle.cancelled):
            # A close/reject request cancelled the cooperative calculation.
            # This is not a fault and must not open a modal error dialog.
            self.output.setPlainText('계산이 취소됐습니다.')
            return
        self.progress_bar.setVisible(False)
        self.progress_label.setText('계산 실패')
        self.output.setPlainText('통합 추천 계산에 실패했습니다.')
        show_error(self, '통합 추천 오류', error)

    def _finished(self):
        if self._cancel_requested and self._result is None:
            self.output.setPlainText('계산이 취소됐습니다.')
            self.progress_label.setText('계산 취소됨')
            self.progress_bar.setVisible(False)
        self._job_handle = None
        # Keep the cancellation decision sticky until the *next* calculation.
        # Qt's queued result/finished callbacks can otherwise revive a result.
        self.run_button.set_busy(False)
        self.cancel_button.setEnabled(False)
        for control in (self.part_objective, self.key_objective, self.key_assumption, self.calibration):
            control.setEnabled(True)

    def _preview_is_current(self) -> bool:
        if self._result is None or self._result_token is None or self._result_files is None:
            return False
        try:
            if self.repo.state_token() != self._result_token or self._settings() != self._active_settings:
                return False
            return formation_file_token(self.db_path) == self._result_files
        except Exception:
            # During profile restore or backup the DB may be temporarily
            # unavailable. Treat any read failure as stale, never as valid.
            return False

    def done(self, result):
        self._revision_timer.stop()
        super().done(result)

    def export_result(self):
        if self._result is None or self._result_token is None:
            return
        if not self._preview_is_current():
            self._invalidate_result()
            self.output.setPlainText('계정 또는 계산 조건이 변경됐습니다. 다시 계산하세요.')
            return
        path, selected = QFileDialog.getSaveFileName(
            self, '통합 추천 결과 저장', 'gf2-formation-preview.md',
            'Markdown (*.md);;CSV (*.csv)',
        )
        if not path:
            return
        extension = Path(path).suffix.lower()
        output_format = 'csv' if selected.startswith('CSV') else 'md'
        if extension not in ('.csv', '.md'):
            path += '.' + output_format
        elif extension != '.' + output_format:
            path = str(Path(path).with_suffix('.' + output_format))
        if not self._preview_is_current():
            self._invalidate_result()
            self.output.setPlainText('계정 또는 계산 조건이 변경됐습니다. 다시 계산하세요.')
            return
        hide_uids = self.hide_uid_export.isChecked()
        answer = QMessageBox.question(
            self, '추천 결과 저장',
            ('추천 결과에는 인형 이름 등 계정 정보가 포함됩니다.\n'
             + ('장착 UID는 숨겨서 저장합니다.' if hide_uids
                else '실제 장착 UID도 포함됩니다. 외부 공유에 주의하세요.')
             + '\n파일로 저장할까요?'),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        # Check once more after the modal confirmation: saved previews must
        # never silently refer to a different DB revision.
        if not self._preview_is_current():
            self._invalidate_result()
            self.output.setPlainText('계정 또는 계산 조건이 변경됐습니다. 다시 계산하세요.')
            return
        try:
            save_formation_preview(path, self._result, output_format=output_format,
                                   hide_uids=hide_uids)
        except Exception as exc:
            show_error(self, '통합 추천 내보내기 실패', exc)
            return
        QMessageBox.information(self, '내보내기', '추천 결과를 저장했습니다.')
