"""Formation-local equipment editor; never writes the account inventory."""
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFormLayout,
    QHBoxLayout, QHeaderView, QInputDialog, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QMessageBox, QProgressBar, QPushButton, QPlainTextEdit, QSpinBox, QTableWidget, QTableWidgetItem, QTabWidget, QToolButton, QVBoxLayout, QWidget)
from PySide6.QtCore import Qt, QThreadPool, QTimer
from ...services.remote_assets import equipment_icon_path, remote_asset_cache_path
from ..asset_icons import AssetComboBox, AssetLabel, CompactComboBox, ICON_PATH_ROLE
from .. import theme
from PySide6.QtGui import QColor, QBrush
from ..images import shared_portrait_loader
from ...services.formation_loadouts import FormationLoadouts, FIELD_LABELS
from ...services.formation_attachment_optimizer import optimize_attachments
from ...services.formation_key_optimizer import optimize_keys, is_effect_derived_key, effect_key_model_token, is_effect_model_requirement
from ...services.formation_preferences import FormationMemberPreferenceStore
from ...services.panel_calculation import display_number
from ...services.recommendation_display import equipment_choices, draft_conflict_labels, equipment_search_indices
from ...services.inventory_presentation import formation_doll_name
from ..app_settings import AppSettings
from ..widgets import ability_weight_grid, configure_table_view, dialog_layout, show_error
from ..workers import run_cancellable_progress_worker
from ..jobs.revision import assignment_revision, assignment_revision_current, assignment_progress_counts


class _AssignmentProgress(QDialog):
    """Modal worker dialog; closing requests cancellation and waits for finish."""
    def __init__(self, fn, parent):
        super().__init__(parent)
        self.setWindowTitle('자동 배치')
        self.setMinimumWidth(360)
        self.result_value = None
        self.error = None
        self.handle = None
        self.cancelled = False
        layout = QVBoxLayout(self)
        self.label = QLabel('계산 준비 중…')
        self.bar = QProgressBar()
        self.bar.setRange(0, 0)
        self.cancel_button = QPushButton('취소')
        self.cancel_button.clicked.connect(self.reject)
        layout.addWidget(self.label)
        layout.addWidget(self.bar)
        layout.addWidget(self.cancel_button)
        self.fn = fn

    def run(self):
        QTimer.singleShot(0, self._start)
        self.exec()
        return self.result_value

    def _start(self):
        if self.cancelled:
            self._finished()
            return
        try:
            self.handle = run_cancellable_progress_worker(
                QThreadPool.globalInstance(), self.fn,
                on_progress=self._progress, on_result=self._result,
                on_error=self._error, on_finished=self._finished)
        except Exception as exc:
            self.error = f'계산 시작 실패 ({type(exc).__name__}): {exc}'
            self._finished()

    def reject(self):
        self.cancelled = True
        if self.handle is not None:
            self.handle.cancel()
        self.cancel_button.setEnabled(False)
        self.label.setText('계산 취소 중…')

    def _progress(self, text):
        if self.cancelled:
            return
        self.label.setText(text)
        counts = assignment_progress_counts(text)
        if counts is None:
            self.bar.setRange(0, 0)
        else:
            done, total = counts
            self.bar.setRange(0, min(total, 10000))
            self.bar.setValue(done if total <= 10000 else done * 10000 // total)

    def _result(self, result):
        if not self.cancelled:
            self.result_value, self.error = result

    def _error(self, _error):
        if not self.cancelled:
            self.error = '배치 계산에 실패했습니다.'

    def _finished(self):
        self.handle = None
        if self.cancelled:
            self.result_value = None
            self.error = None
        self.done(QDialog.DialogCode.Rejected if self.cancelled else QDialog.DialogCode.Accepted)


class FormationLoadoutDialog(QDialog):
    def __init__(self, repo, plan_id, parent=None):
        super().__init__(parent)
        self._assigning = False
        self._assignment_revision = None
        self._applied_revision = None
        self.developer = AppSettings().developer_mode()
        self.repo = repo
        self.asset_loader = shared_portrait_loader(self)
        self.engine = FormationLoadouts.from_repo(repo, plan_id)
        self.current = self.engine.validate(self.engine.current())
        stale = self._read_opened_plan()
        self.baseline = self.current
        self.setWindowTitle('장비 편집 / 최적화')
        root = dialog_layout(self, preferred=(1100, 740), minimum=(850, 600))
        actions = QHBoxLayout()
        sources = QToolButton()
        sources.setText('기타 불러오기')
        sources.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        source_menu = QMenu(sources)
        current_button = QPushButton('현재 장비 불러오기')
        current_button.clicked.connect(self._load_current)
        actions.addWidget(current_button)
        captured = source_menu.addAction('게임 저장 장비 불러오기', self._load_captured)
        try:
            self.engine.validate(self.engine.captured())
        except (ValueError, KeyError, TypeError, OSError) as exc:
            captured.setEnabled(False)
            sources.setToolTip(f'게임 저장 장비 사용 불가: {exc}')
        sources.setMenu(source_menu)
        actions.addWidget(sources)
        self.hypotheses = QCheckBox('연구 가설 적용')
        self.hypotheses.setToolTip('무기 돌파 영향 없음, 미관측 보정 없음, 공용키 강화 대체 가설')
        actions.addWidget(self.hypotheses)
        self.hypotheses.setVisible(self.developer)
        self.hypotheses.setEnabled(self.developer)
        actions.addStretch(1)
        root.addLayout(actions)
        optimize_row = QHBoxLayout()
        self.attachment_target = QComboBox()
        for field, label in FIELD_LABELS.items():
            self.attachment_target.addItem(label, field)
        legacy_label = QLabel('기본 최대화 목표')
        self.attachment_priority = QCheckBox('선택 인형 우선')
        self.attachment_priority.setToolTip('선택 인형의 목표 수치에 2배 가중치를 적용합니다.')

        optimize = QToolButton()
        optimize.setText('기타 배치 옵션')
        optimize.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        optimize_menu = QMenu(optimize)
        optimize_menu.addAction('공용키 특수효과·능력치 배치', lambda: self._optimize_final_panel_keys(joint=True, key_only=True))
        optimize_menu.addAction('무기 최종 능력치 배치', lambda: self._optimize_final_panel_keys(weapons=True))
        optimize_menu.addAction('부착물 최종 능력치 배치', lambda: self._optimize_final_panel_keys(parts=True))
        optimize_menu.addSeparator()
        optimize_menu.addAction('부착물 자동 배치 (기여량)', self._optimize_attachments)
        optimize_menu.addAction('공용키 자동 배치 (특수효과 키 유지)', self._optimize_keys)
        optimize_menu.addAction('복합 목표·세트 배치 (기여량)', self._advanced_optimization)
        if self.developer:
            optimize_menu.addSeparator()
            optimize_menu.addAction('공용키 치명 기대 배치 (연구용)', self._optimize_panel_keys)
            optimize_menu.addAction('공용키 치명 기대 배치 (빈 슬롯 연구용)', lambda: self._optimize_panel_keys(fill_empty_keys=True))
        optimize.setMenu(optimize_menu)
        self.primary_button = QPushButton('능력치 목표 설정 및 자동 배치')
        self.primary_button.setObjectName('AccentButton')
        self.primary_button.clicked.connect(lambda: self._optimize_final_panel_keys(joint=True))
        optimize_row.addWidget(self.primary_button)
        optimize_row.addWidget(optimize)
        optimize_row.addStretch(1)
        root.addLayout(optimize_row)
        advanced = QCheckBox('기타 배치 설정 표시')
        root.addWidget(advanced)
        legacy_panel = QWidget()
        legacy_row = QHBoxLayout(legacy_panel)
        legacy_row.setContentsMargins(0,0,0,0)
        legacy_row.addWidget(legacy_label)
        legacy_row.addWidget(self.attachment_target)
        legacy_row.addWidget(self.attachment_priority)
        legacy_row.addStretch(1)
        root.addWidget(legacy_panel)
        legacy_panel.hide()
        advanced.toggled.connect(legacy_panel.setVisible)
        self.draft_note = QLabel()
        self.draft_note.setWordWrap(True)
        self.draft_note.setObjectName('SectionTitle')
        root.addWidget(self.draft_note)
        if stale:
            root.addWidget(QLabel('이전 장비 계획 사용 불가 · 현재 장비 표시'))
        self.tabs = QTabWidget()
        root.addWidget(self.tabs, 1)
        self.controls = {}
        self.tables = {}
        self.set_labels = {}
        self._choice_labels = {}
        self._icon_paths = {}
        self._rendered = {}
        for m in self.engine.plan['members']:
            pos, did = str(m['position']), str(m['doll_id'])
            page = QWidget()
            layout = QVBoxLayout(page)
            form = QFormLayout()
            self.controls[pos] = {'weapon':self._combo(did,'weapon'), 'parts':{}, 'keys':[]}
            form.addRow('무기', self._searchable_slot(self.controls[pos]['weapon'], '무기'))
            for slot, label in self.engine.slots(did).items():
                combo = self._combo(did,'parts',slot)
                self.controls[pos]['parts'][slot] = combo
                form.addRow(label,self._searchable_slot(combo,label))
            for i in range(3):
                combo = self._combo(did,'keys')
                self.controls[pos]['keys'].append(combo)
                form.addRow(f'공용키 {i+1}',self._searchable_slot(combo,f'공용키 {i+1}'))
            body = QHBoxLayout()
            editor = QVBoxLayout()
            editor.addWidget(QLabel('장착 장비 선택'))
            editor.addLayout(form)
            editor.addStretch(1)
            body.addLayout(editor, 3)
            comparison = QVBoxLayout()
            comparison.addWidget(QLabel('장비 기여량 (최종 능력치 아님)'))
            set_label = QLabel()
            set_label.setWordWrap(True)
            self.set_labels[pos] = set_label
            comparison.addWidget(set_label)
            table = QTableWidget(len(FIELD_LABELS),4)
            table.setHorizontalHeaderLabels(['능력치','현재 장비','가상 장비','차이'])
            table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
            table.setShowGrid(True)
            table.verticalHeader().setVisible(False)
            table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
            self.tables[pos] = table
            comparison.addWidget(table,1)
            body.addLayout(comparison, 2)
            layout.addLayout(body, 1)
            self.tabs.addTab(page, f"{pos} · {formation_doll_name(m.get('doll_name'), did, self.developer)}")
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        self.save_button = buttons.button(QDialogButtonBox.StandardButton.Save)
        self.save_button.setText("장비 계획 저장")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("취소")
        buttons.accepted.connect(self._save)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        self.hypotheses.toggled.connect(self._refresh)
        self._populate(self.initial if self.initial is not None else self.engine.validate(self.current))

    def _searchable_slot(self, combo, label):
        row = QHBoxLayout()
        row.addWidget(combo, 1)
        search = QToolButton()
        search.setText('검색')
        search.setFixedWidth(52)
        search.setToolTip(f'{label} 보유 목록에서 이름과 능력치 문구 검색')
        search.clicked.connect(lambda: self._search_slot(combo, label))
        row.addWidget(search)
        return row

    def _search_slot(self, combo, label):
        picker = QDialog(self)
        picker.setWindowTitle(f'{label} 검색')
        layout = dialog_layout(picker, preferred=(640, 460), minimum=(360, 280))
        search = QLineEdit()
        search.setPlaceholderText('장비 이름 또는 능력치 문구 (공백으로 조건 추가)')
        search.setClearButtonEnabled(True)
        layout.addWidget(search)
        count = QLabel()
        layout.addWidget(count)
        results = QListWidget()
        results.setWordWrap(False)
        results.setUniformItemSizes(True)
        results.setTextElideMode(Qt.TextElideMode.ElideRight)
        layout.addWidget(results, 1)
        selected_label = QLabel()
        selected_label.setWordWrap(True)
        layout.addWidget(selected_label)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok.setText('선택')
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText('취소')
        layout.addWidget(buttons)
        labels = [combo.itemText(i) for i in range(combo.count())]

        def refresh(query):
            previous = results.currentItem()
            selected = previous.data(Qt.ItemDataRole.UserRole) if previous is not None else None
            results.clear()
            for index in equipment_search_indices(labels, query):
                item = QListWidgetItem(labels[index])
                item.setData(Qt.ItemDataRole.UserRole, index)
                item.setToolTip(labels[index])
                results.addItem(item)
                if index == selected:
                    results.setCurrentItem(item)
            results.setEnabled(True)
            count.setText(f'{results.count():,} / {len(labels):,}개 표시')
            ok.setEnabled(results.currentItem() is not None)

        timer = QTimer(picker)
        timer.setSingleShot(True)
        timer.setInterval(100)
        timer.timeout.connect(lambda: refresh(search.text()))
        def schedule(_text):
            results.setEnabled(False)
            ok.setEnabled(False)
            timer.start()
        search.textChanged.connect(schedule)
        def selected_changed(current, _previous):
            selected_label.setText(current.text() if current is not None else '')
            ok.setEnabled(current is not None and results.isEnabled())
        results.currentItemChanged.connect(selected_changed)
        results.itemDoubleClicked.connect(lambda _item: picker.accept())
        buttons.accepted.connect(picker.accept)
        buttons.rejected.connect(picker.reject)
        refresh('')
        results.setCurrentRow(combo.currentIndex())
        search.setFocus()
        if picker.exec() == QDialog.DialogCode.Accepted and not timer.isActive() and results.currentItem() is not None:
            combo.setCurrentIndex(results.currentItem().data(Qt.ItemDataRole.UserRole))

    def _combo(self,did,kind,slot=None):
        combo = CompactComboBox() if kind == "parts" else AssetComboBox(self.asset_loader, edge=32)
        combo.addItem('정보 없음', None)
        combo.setToolTip('장비 능력치는 확인된 수치 기준입니다. 동일 표시 장비는 목록 번호로 구분합니다.')
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        combo.setMinimumContentsLength(20)
        combo.addItem('빈 슬롯', '')
        cache_key = (None if kind == 'keys' else self.engine.catalog['dolls'][did], kind, slot)
        if cache_key not in self._choice_labels:
            self._choice_labels[cache_key] = equipment_choices(self.engine, kind, self.engine.choices(did, kind, slot),
                                                        developer=self.developer)
        for label, uid in self._choice_labels[cache_key]:
            inventory, field = {"weapon": (self.engine.weapons, "item_id"),
                                "parts": (self.engine.parts, "part_id"),
                                "keys": (self.engine.keys, "key_id")}[kind]
            if kind == "parts":
                combo.addItem(label, uid)
            else:
                model_id = inventory.get(uid, {}).get(field)
                icon_key = (kind, model_id)
                if icon_key not in self._icon_paths:
                    self._icon_paths[icon_key] = equipment_icon_path(self.repo.path.parent, kind, model_id)
                combo.add_asset(label, uid, self._icon_paths[icon_key])
            combo.setItemData(combo.count() - 1, label, Qt.ItemDataRole.ToolTipRole)
        combo.currentIndexChanged.connect(self._refresh)
        return combo

    def _populate(self,data):
        # Resolve every selection before mutating any controls. A missing UID
        # is not equivalent to an unknown/empty slot.
        pending = []
        for pos, controls in self.controls.items():
            row = data[pos]
            pairs = [(controls['weapon'],row['weapon']), *[(c,row['parts'][s]) for s,c in controls['parts'].items()], *zip(controls['keys'],row['keys'])]
            for combo,value in pairs:
                index = combo.findData(value, Qt.ItemDataRole.UserRole) if value is not None else 0
                if index < 0:
                    raise ValueError('장착품 표시 목록 불일치: 창을 다시 열어 주세요.')
                pending.append((combo,index))
        for combo,index in pending:
            blocked = combo.blockSignals(True)
            try:
                combo.setCurrentIndex(index)
            finally:
                combo.blockSignals(blocked)
            if isinstance(combo, AssetComboBox):
                combo.refresh_icons()
        self._refresh()

    def _collect(self):
        return {pos:{'weapon':c['weapon'].currentData(), 'parts':{s:v.currentData() for s,v in c['parts'].items()}, 'keys':[v.currentData() for v in c['keys']]} for pos,c in self.controls.items()}

    def _refresh(self,*_):
        # Signals may be emitted during construction; no partial widget state used.
        if not self.tables or set(self.tables)!=set(self.controls) or len(self.tables)!=len(self.engine.members):
            return
        rows = self._collect()
        hypotheses = self.developer and self.hypotheses.isChecked()
        try:
            self.engine.validate(rows)
        except (ValueError, KeyError, TypeError) as exc:
            # Intermediate swaps are allowed, but invalid drafts must never
            # look like a valid capability comparison or be saved.
            conflicts = draft_conflict_labels(self.engine, rows)
            self.draft_note.setText('배치 확인 필요 · ' + (' / '.join(conflicts[:3]) +
                (f' 외 {len(conflicts)-3}건' if len(conflicts)>3 else '') if conflicts else str(exc)))
            self.draft_note.setToolTip('\n'.join(conflicts))
            self.save_button.setEnabled(False)
            self.primary_button.setEnabled(False)
            self._rendered.clear()
            for pos, table in self.tables.items():
                self.set_labels[pos].setText('배치 수정 후 비교 가능')
                for i in range(table.rowCount()):
                    for j in range(1, table.columnCount()):
                        item = table.item(i,j)
                        if item is not None:
                            item.setText('—')
            return
        self.draft_note.setToolTip('')
        self.save_button.setEnabled(self._opened_entry_valid)
        can_optimize = rows == self.current and not hypotheses and self._opened_entry_valid
        self.primary_button.setEnabled(can_optimize)
        if not self._opened_entry_valid:
            note = '장비 계획 파일을 읽을 수 없습니다. 저장할 수 없습니다.'
        elif can_optimize:
            note = '현재 장비 기준 · 능력치 목표 설정 및 자동 배치 가능'
        else:
            note = '가상 장비 편집 중 · 저장 가능 · 최종 능력치 자동 배치는 현재 장비를 불러온 후 실행'
        self.draft_note.setText(note)
        for pos, table in self.tables.items():
            state = (rows[pos], hypotheses)
            if self._rendered.get(pos) == state:
                continue
            result = self.engine.compare(self.baseline[pos], rows[pos], hypotheses=hypotheses)
            sets, unknown = self.engine.set_summary(rows[pos])
            text = ' · '.join(f'{name} {count}/{required}' + (' (충족 후보)' if count >= required else '')
                              for _, count, required, name in sets)
            self.set_labels[pos].setText('세트: ' + (text or '확인된 세트 없음') +
                                         (f' · 미확인 {unknown}개' if unknown else ''))
            for i,(field,label) in enumerate(FIELD_LABELS.items()):
                for j, text in enumerate((label,*(display_number(v) for v in result[field]))):
                    item = table.item(i, j)
                    if item is None:
                        item = QTableWidgetItem()
                        if j:
                            item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                        table.setItem(i, j, item)
                    item.setText(text)
                    if j >= 2:
                        self._highlight_delta(item, result[field][-1])
            self._rendered[pos] = state

    @staticmethod
    def _highlight_delta(item, delta, *, keep_bold=False):
        changed = delta is not None and delta != 0
        font = item.font()
        font.setBold(bool(changed or keep_bold))
        item.setFont(font)
        item.setForeground(QBrush(QColor(theme.SUCCESS if delta > 0 else theme.DANGER)) if changed else QBrush())

    @staticmethod
    def _changed_equipment(before, after):
        if before['weapon'] != after['weapon']:
            yield 'weapon', None, before['weapon'], after['weapon']
        for kind in ('keys', 'parts'):
            slots = range(len(before[kind])) if kind == 'keys' else before[kind]
            for slot in slots:
                if before[kind][slot] != after[kind][slot]:
                    yield kind, slot, before[kind][slot], after[kind][slot]

    def _visual_cell(self, text, path=None):
        cell = QWidget()
        layout = QHBoxLayout(cell)
        layout.setContentsMargins(5, 3, 5, 3)
        if path:
            layout.addWidget(AssetLabel(self.asset_loader, path, cell, edge=42))
        label = QLabel(text)
        label.setWordWrap(True)
        label.setToolTip(text)
        layout.addWidget(label, 1)
        return cell

    def _visual_changes(self, changes, names):
        table = QTableWidget(len(changes), 4)
        table.setHorizontalHeaderLabels(['인형', '슬롯 / 작업', '기존', '추천'])
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        configure_table_view(table, widths={0: 150, 1: 170}, sorting=False, select_rows=True)
        for row, (p, kind, slot, old, new, action) in enumerate(changes):
            title = '무기' if kind == 'weapon' else f'공용키 {slot+1}' if kind == 'keys' else self.engine.slots(self.engine.members[p])[slot]
            path = remote_asset_cache_path(self.repo.path.parent, int(self.engine.members[p]))
            table.setCellWidget(row, 0, self._visual_cell(names[p], path))
            table.setCellWidget(row, 1, self._visual_cell(title + ('\n'+action if action else '')))
            combo = self.controls[p][kind] if kind == 'weapon' else self.controls[p][kind][slot]
            for col, uid in ((2, old), (3, new)):
                index = combo.findData(uid) if uid is not None else 0
                text = combo.itemText(index) if index >= 0 else '표시 정보 없음'
                path = combo.itemData(index, ICON_PATH_ROLE) if index >= 0 and kind != 'parts' else None
                table.setCellWidget(row, col, self._visual_cell(text, path))
            table.setRowHeight(row, 96)
        return table

    def _optimize_attachments(self):
        self._optimize_equipment(optimize_attachments, '부착물')

    def _optimize_keys(self):
        from functools import partial
        self._optimize_equipment(partial(optimize_keys, preserve_effect_keys=True), '공용키')

    def _optimize_final_panel_keys(self, *, parts=False, weapons=False, joint=False, key_only=False):
        from ...services.final_panel_keys import preview_final_panel_keys
        from ...services.final_panel_parts import preview_final_panel_parts
        from ...services.final_panel_weapons import preview_final_panel_weapons
        from ...services.final_panel_joint import preview_final_panel_joint
        title = ('통합 장비' if joint else '무기' if weapons else '부착물' if parts else '공용키') + ' 최종 능력치 배치'
        preview = preview_final_panel_joint if joint else preview_final_panel_weapons if weapons else preview_final_panel_parts if parts else preview_final_panel_keys
        from ...services.panel_calculation import METRICS
        from ...repository import Repository
        current = self._collect()
        if current != self.current or self.hypotheses.isChecked():
            show_error(self, title, '현재 장비를 불러온 후 실행하세요.' if not self.developer else '현재 장비를 불러오고 연구 가설을 해제하세요.')
            return
        names = {str(m['position']): formation_doll_name(m.get('doll_name'), m['doll_id'], self.developer)
                 for m in self.engine.plan['members']}
        order = list(self.controls)
        if not order:
            return
        if self.attachment_priority.isChecked() and self.tabs.currentIndex() >= 0:
            order.insert(0, order.pop(self.tabs.currentIndex()))
        dialog = QDialog(self)
        dialog.setWindowTitle('인형별 최종 능력치와 우선순위')
        layout = dialog_layout(dialog)
        note = QLabel('필수 목표 → 선택 목표 → 최대화 순으로 계산합니다. 하위 순위 능력치는 감소할 수 있습니다. ' + ('공용키·무기·부착물을 동시에 비교합니다. 기본적으로 동일 모델·세트 및 기존 슬롯을 유지합니다. 예산 제한이 있습니다.' if joint else '무기 교체 시 기존 부착물을 새 무기에 재장착하는 계획입니다. 무기 고유 효과는 비교하지 않습니다.' if weapons else '기본적으로 동일 모델·세트 부착물만 교체하며 탐색 예산에 따라 최고 발견 결과를 표시합니다.' if parts else '기본적으로 현재 장착 공용키만 교체합니다. 빈 슬롯은 해금 확인 후 선택할 수 있습니다.'))
        note.setWordWrap(True)
        layout.addWidget(note)
        kind_checks, locks, required, detail_buttons = {}, {}, {}, {}
        fill_keys = None
        change_sets = None
        include_remolding = None
        search_budget = None
        if joint or parts:
            change_sets = QCheckBox('다른 모델·세트 허용 (정적 능력치만 비교)')
            change_sets.setToolTip('기존 세트가 해제될 수 있습니다. 세트 전투 효과는 최적화 점수에 포함되지 않습니다.')
            layout.addWidget(change_sets)
        if joint or not (parts or weapons):
            fill_keys = QCheckBox('관측된 빈 공용키 슬롯도 후보에 포함 (해금 확인 완료)')
            fill_keys.setToolTip('CSV의 빈 슬롯은 해금 증거가 아닙니다. 해당 인형의 모든 빈 슬롯이 해금되었음을 게임에서 확인한 경우에만 선택하세요.')
            layout.addWidget(fill_keys)
        if joint:
            preserve_effects = QCheckBox('현재 장착한 인형 파생키 특수효과 유지 (권장)')
            preserve_effects.setChecked(True)
            preserve_effects.setToolTip('검증된 인형 출처 및 전투 스킬 ID가 있는 공용키만 유지합니다. 장착품 지정에서 직접 다른 키를 선택하면 우선 적용됩니다. 조건부 효과의 실제 발동/피해량은 계산하지 않습니다.')
            layout.addWidget(preserve_effects)
            from ...services.tactic_equipment import TacticEquipmentCatalog
            from ...services.equipment_descriptions import readable_key_description
            from ..rich_text import game_markup_to_plain_text
            key_descriptions = {str(r.get('id')): game_markup_to_plain_text(readable_key_description(r.get('description'))[0])
                                for r in TacticEquipmentCatalog(self.repo).load().get('common_keys', []) if isinstance(r, dict)}
            key_note = QLabel('장착품 지정에서 특수효과 모델을 선택하면 보유한 원본·탁본 중 목표 능력치에 가장 유리한 키를 공동 배분합니다. 현재 효과 모델은 기본 유지합니다. 발동 조건별 실제 피해량 비교는 아직 지원하지 않습니다.')
            key_note.setWordWrap(True)
            layout.addWidget(key_note)
            kind_row = QHBoxLayout()
            for key, label in (('keys','공용키'),('weapon','무기'),('parts','부착물')):
                check = QCheckBox(label)
                check.setChecked(not key_only or key == "keys")
                kind_checks[key] = check
                kind_row.addWidget(check)
            layout.addLayout(kind_row)
            include_remolding = QCheckBox('리몰딩도 함께 추천하고 제대 계획 저장')
            include_remolding.setToolTip('동일 인형 순위로 현상·특성 목표를 별도 계산합니다. 정적 능력치에는 특성을 합산하지 않습니다.')
            layout.addWidget(include_remolding)
            search_budget = QComboBox()
            for label, budget in [('빠르게 (25,000 노드)',25000),('표준 (100,000 노드)',100000),('정밀 (1,000,000 노드)',1000000)]:
                search_budget.addItem(label,budget)
            search_budget.setCurrentIndex(1)
            budget_row = QHBoxLayout()
            budget_row.addWidget(QLabel('탐색 예산'))
            budget_row.addWidget(search_budget,1)
            layout.addLayout(budget_row)
            fixed_note = QLabel('고정 인형과 선택하지 않은 장비는 유지합니다. 리몰딩은 기존 현상·특성 목표를 사용하며 정적 능력치와 별도로 평가합니다.')
            fixed_note.setWordWrap(True)
            layout.addWidget(fixed_note)
        form = QFormLayout()
        goals, ranks, minimum_goals, minimum_buttons = {}, {}, {}, {}
        default = {2:'attack',29:'attack',5:'defense',32:'defense',3:'hp',30:'hp',9:'crit_pp',10:'crit_damage_pp'}.get(self.attachment_target.currentData(), 'attack')
        for pos in order:
            row = QHBoxLayout()
            combo = QComboBox()
            for key, label in METRICS.items():
                combo.addItem(label, key)
            combo.setCurrentIndex(combo.findData(default))
            rank = QSpinBox()
            rank.setRange(1, len(order))
            rank.setValue(order.index(pos)+1)
            rank.setSuffix('순위')
            row.addWidget(combo)
            row.addWidget(rank)
            if joint:
                minimum_button = QPushButton('최소 목표 설정')
                minimum_buttons[pos] = minimum_button
                minimum_button.setToolTip('치명타 80%, 치명타 피해 160%처럼 최종 능력치의 하한을 지정합니다.')
                def edit_minimums(p=pos, button=minimum_button):
                    from ...services.final_panel_joint import normalize_minimum_goals
                    selected = QDialog(dialog)
                    selected.setWindowTitle(names[p] + ' · 최소 능력치 목표')
                    body = dialog_layout(selected)
                    hint = QLabel('0은 사용 안 함. 필수 목표가 미달이면 적용할 수 없습니다. 미달 시 무시를 선택한 목표는 충족 가능한 경우만 우선하고, 미달 수치를 따로 최대화하지 않습니다. 모든 필수 목표 → 선택 목표 → 최대화 목표 순으로 평가합니다. 같은 그룹에서는 1순위부터 계산합니다.')
                    hint.setWordWrap(True)
                    body.addWidget(hint)
                    form2 = QFormLayout()
                    saved = {m:(i,a,ignore) for i,(m,a,ignore) in enumerate(minimum_goals.get(p,()),1)}
                    controls = {}
                    # Existing priorities are preserved; unused rows follow them.
                    missing = [m for m in METRICS if m not in saved]
                    for m,label in METRICS.items():
                        row2 = QHBoxLayout()
                        amount = QDoubleSpinBox()
                        amount.setDecimals(2)
                        amount.setRange(0, 100000)
                        amount.setSpecialValueText('사용 안 함')
                        if m in ('crit_pp','crit_damage_pp'):
                            amount.setSuffix('%')
                        priority = QSpinBox()
                        priority.setRange(1, len(METRICS))
                        priority.setSuffix('순위')
                        ignore = QCheckBox('미달 시 무시')
                        previous = saved.get(m)
                        if previous:
                            priority.setValue(previous[0])
                            amount.setValue(float(previous[1]))
                            ignore.setChecked(previous[2])
                        else:
                            priority.setValue(len(saved)+missing.index(m)+1)
                        row2.addWidget(amount,1)
                        row2.addWidget(priority)
                        row2.addWidget(ignore)
                        form2.addRow(label + ' ≥', row2)
                        controls[m]=(amount,priority,ignore)
                    body.addLayout(form2)
                    buttons2 = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
                    buttons2.accepted.connect(selected.accept)
                    buttons2.rejected.connect(selected.reject)
                    body.addWidget(buttons2)
                    while selected.exec() == QDialog.DialogCode.Accepted:
                        rows = [(rank.value(),m,str(amount.value()),ignore.isChecked()) for m,(amount,rank,ignore) in controls.items() if amount.value()>0]
                        if len({r[0] for r in rows})!=len(rows):
                            QMessageBox.warning(selected,'순위 확인','사용하는 최소 목표의 순위가 중복되지 않게 설정하세요.')
                            continue
                        normalized = normalize_minimum_goals({p:[r[1:] for r in sorted(rows)]}, goals)
                        minimum_goals.pop(p,None)
                        minimum_goals.update(normalized)
                        count = len(minimum_goals.get(p,()))
                        button.setText(f'최소 목표 ({count})' if count else '최소 목표 설정')
                        break
                minimum_button.clicked.connect(lambda _checked=False, fn=edit_minimums: fn())
                row.addWidget(minimum_button)
                lock = QCheckBox('장비 고정')
                locks[pos] = lock
                row.addWidget(lock)
                detail = QPushButton('장착품 지정')
                detail_buttons[pos] = detail
                def edit_requirements(p=pos, button=detail):
                    selected = QDialog(dialog)
                    selected.setWindowTitle(names[p] + ' · 개별 장착품 지정')
                    body = dialog_layout(selected)
                    hint = QLabel('자동은 자유 배분, 현재 장착품 선택은 고정입니다. 다른 장착품을 지정하면 기존보다 능력치가 낮아질 수 있습니다. 호환·소유권·세트 조건은 계산 시 검증합니다.')
                    hint.setWordWrap(True)
                    body.addWidget(hint)
                    fields = QFormLayout()
                    combos = {}
                    controls = self.controls[p]
                    occupied = [('weapon',None,'무기',controls['weapon']),
                                *[('parts',slot,label,controls['parts'][slot]) for slot,label in self.engine.slots(self.engine.members[p]).items()],
                                *[('keys',i,f'공용키 {i+1}',c) for i,c in enumerate(controls['keys'])]]
                    for kind,slot,label,source in occupied:
                        empty_key = kind == 'keys' and fill_keys.isChecked() and slot in self.engine.observed_empty_key_slots(self.engine.members[p])
                        if not source.currentData() and not empty_key:
                            continue
                        address = (p,kind,slot)
                        choice = AssetComboBox(self.asset_loader, edge=32)
                        choice.addItem('자동 배분', None)
                        if source.currentData():
                            choice.add_asset('현재 장착 고정 · '+source.currentText(), source.currentData(), source.currentData(ICON_PATH_ROLE))
                        if kind == 'keys':
                            model_choices = {}
                            for i in range(source.count()):
                                uid = source.itemData(i)
                                key_row = self.engine.keys.get(uid, {})
                                token = effect_key_model_token(key_row)
                                if token and token not in model_choices:
                                    key_name = self.engine.catalog['key_names'].get(str(key_row['key_id'])) or source.itemText(i).split(' · ')[0]
                                    model_choices[token] = (key_name, source.itemData(i, ICON_PATH_ROLE))
                            for token, (name, icon_path) in sorted(model_choices.items(), key=lambda row: row[1][0]):
                                choice.add_asset('[효과 우선 · 자동 탁본 선택] ' + name, token, icon_path)
                        for i in range(source.count()):
                            uid = source.itemData(i)
                            if uid and uid != source.currentData():
                                special = kind == 'keys' and is_effect_derived_key(self.engine.keys.get(uid))
                                choice.add_asset(('[특수효과] ' if special else '') + source.itemText(i), uid, source.itemData(i, ICON_PATH_ROLE))
                        if kind == 'keys':
                            description = QLabel()
                            description.setWordWrap(True)
                            def describe(_index=None, c=choice, label=description):
                                selected = c.currentData()
                                key = self.engine.keys.get(selected, {})
                                model_id = selected.split(':',1)[1] if is_effect_model_requirement(selected) else str(key.get('key_id'))
                                text = key_descriptions.get(model_id, '')
                                label.setText(text or '자동 배분 / 효과 설명 없음')
                            choice.currentIndexChanged.connect(describe)
                            describe()
                        choice.setCurrentIndex(max(0, choice.findData(required.get(address))))
                        choice.refresh_icons()
                        fields.addRow(label, choice)
                        if kind == 'keys':
                            fields.addRow('', description)
                        combos[address] = choice
                    body.addLayout(fields)
                    actions = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
                    actions.accepted.connect(selected.accept)
                    actions.rejected.connect(selected.reject)
                    body.addWidget(actions)
                    if selected.exec() == QDialog.DialogCode.Accepted:
                        for address,choice in combos.items():
                            required.pop(address,None)
                            if choice.currentData():
                                required[address] = choice.currentData()
                        count = sum(a[0]==p for a in required)
                        button.setText(f'장착품 지정 ({count})' if count else '장착품 지정')
                detail.clicked.connect(lambda _checked=False, p=pos, fn=edit_requirements: fn(p))
                row.addWidget(detail)
            form.addRow(names[pos], row)
            goals[pos], ranks[pos] = combo, rank
        layout.addLayout(form)
        if joint:
            def recommend_effects():
                from ...services.formation_key_optimizer import (EFFECT_SCENARIOS,
                    recommend_scenario_effect_keys, reviewed_direct_hit_choices, confirmed_scenario_labels,
                    DAMAGE_CONTEXT_FIELDS, validate_scenario_damage_context, account_damage_context_fields,
                    recommend_key_replacements, validate_scenario_hit_inputs)
                if not kind_checks['keys'].isChecked():
                    show_error(dialog, '파생키 추천', '공용키를 최적화 범위에 포함하세요.')
                    return
                if not preserve_effects.isChecked():
                    show_error(dialog, '파생키 추천', '기존 특수효과 유지 옵션을 켠 뒤 실행하세요.')
                    return
                if len({w.value() for w in ranks.values()}) != len(order):
                    show_error(dialog, '파생키 추천', '인형 순위를 중복 없이 지정하세요.')
                    return
                selected = QDialog(dialog)
                selected.setWindowTitle('파생키 · 복수 타격 비중 추천')
                body = dialog_layout(selected)
                hint = QLabel('인형별 최대 3가지 타격을 비교합니다. 비중은 파생키 효과 적용 전 기준 피해량의 상대 비중이며, 스킬 사용 횟수와 다릅니다. 0은 비교 제외입니다. 현재 돌파 스킬의 일반 공격·결전기 유형만 자동 판정합니다. 나머지 조건은 직접 지정하세요. 효과 보너스 지표를 비교하며 실제 전체 피해량이나 중첩 효과를 예측하지 않습니다. 기존 파생키와 지정 장착품은 보호합니다. 발동 확인 효과는 해당 타격의 실제 발동 조건을 직접 확인한 경우에만 선택하세요.')
                hint.setWordWrap(True)
                body.addWidget(hint)
                editable = [p for p in sorted(order,key=lambda p:ranks[p].value()) if not locks[p].isChecked()]
                from ... import reference
                from ...services.account_reference import index as reference_index
                from ...services.combat_key_effects import REVISION
                skill_ref = reference.account_reference()
                skill_names = reference_index(skill_ref, 'skill_names') if skill_ref.get('source_table_version') == REVISION else {}
                limits = QHBoxLayout()
                slot_label = QLabel('인형당 추가 파생키 최대 슬롯')
                limits.addWidget(slot_label)
                slot_limit = QSpinBox()
                slot_limit.setRange(1, 3)
                slot_limit.setValue(3)
                limits.addWidget(slot_limit)
                limits.addStretch(1)
                body.addLayout(limits)
                damage_mode = QCheckBox('전투 수치 비교 · 공격력/치명률/치명 피해 포함 (연구식, 최대 3개)')
                body.addWidget(damage_mode)
                replacement_mode = QCheckBox('현재 키 교체 비교 · 기본 능력치 변화 포함 (최대 3슬롯)')
                replacement_mode.setEnabled(False)
                body.addWidget(replacement_mode)
                transfer_mode = QCheckBox('제대 내 장착 중인 키도 재분배 · 참여 인형 피해 지표 하락 금지')
                transfer_mode.setEnabled(False)
                transfer_mode.setToolTip('현재 장착 키 소유권과 패널이 검증된 참여 인형만 교환합니다. 고정 인형·지정 장비·미지원 효과는 보호합니다. 계산량이 증가할 수 있습니다.')
                body.addWidget(transfer_mode)
                replacement_note = QLabel('교체 비교: 최대 변경 슬롯을 선택하세요. 대규모 조합은 탐색 한도를 초과할 수 있습니다. 현재 계정 수치를 불러오고, 모든 평가 대상 기존 파생키 효과를 전투 버프/피해 증감 입력에서 제외하세요. 기존 효과도 선택한 타격 조건으로 다시 계산합니다. 미지원 효과와 다른 장비는 그대로 유지하는 가정입니다. 필수 최소 목표만 교체 후보에서 검사합니다. 다른 슬롯·무기·부착물 변경 후에는 지표가 달라질 수 있습니다.')
                replacement_note.setWordWrap(True)
                replacement_note.setVisible(False)
                body.addWidget(replacement_note)
                def toggle_replacement(enabled):
                    replacement_note.setVisible(enabled)
                    transfer_mode.setEnabled(enabled)
                    if not enabled:
                        transfer_mode.setChecked(False)
                    damage_notice.setVisible(damage_mode.isChecked() and not enabled)
                    slot_label.setText('인형당 최대 교체·추가 슬롯' if enabled else '인형당 추가 파생키 최대 슬롯')
                    # Start conservatively in replacement mode; 2–3 remain selectable.
                    slot_limit.setValue(1 if enabled else 3)
                    contexts.clear()
                    for button in context_buttons.values():
                        button.setText('수치 입력')
                replacement_mode.toggled.connect(toggle_replacement)
                damage_notice = QLabel('공격력 기반 직접 타격만 비교합니다. 효과 채널 내 합산 가정으로 조합을 비교하며 실제 게임 중첩 규칙은 보장하지 않습니다. 기존 전투 효과 및 적 방어력은 직접 확인하세요. 고정 피해, 특수 스케일링, 장비 능력치 변화는 제외합니다. 반올림 전 기대 피해 상대 변화 지표입니다.')
                damage_notice.setWordWrap(True)
                damage_notice.setVisible(False)
                body.addWidget(damage_notice)
                confirmation_labels = confirmed_scenario_labels(include_stat_effects=True)
                ordinary_flags = set(confirmed_scenario_labels())
                owned_models = {str(row.get('key_id')) for row in self.engine.keys.values()}
                confirmation_labels = {flag: label for flag, label in confirmation_labels.items()
                                       if flag.split(':')[1] in owned_models}
                condition_grid = QTableWidget(len(editable)*3, len(EFFECT_SCENARIOS) + 4, selected)
                condition_grid.setHorizontalHeaderLabels(['비교 스킬', '기준 피해 비중', '발동 확인 효과', '비교 전투 수치'] + list(EFFECT_SCENARIOS.values()))
                condition_grid.setVerticalHeaderLabels([f'{names[p]} · {j+1}' for p in editable for j in range(3)])
                condition_grid.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
                condition_grid.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
                controls, skill_choices, available_skills, weights = {}, {}, {}, {}
                confirmations, confirmation_buttons = {}, {}
                contexts, context_buttons = {}, {}

                def edit_damage_context(pos, hit):
                    address = (pos, hit)
                    picker = QDialog(selected)
                    picker.setWindowTitle(f'{names[pos]} · 타격 {hit+1} 기준 전투 수치')
                    panel = dialog_layout(picker)
                    notice = QLabel('교체 비교: 현재 계정 능력치를 불러오세요. 평가 대상 기존 파생키 효과는 모두 제외한 전투 버프·피해 증감을 입력하고 발동 조건을 선택하세요.' if replacement_mode.isChecked() else '추가 추천 키의 특수효과를 제외한 현재 타격 수치를 입력하세요. 기존 효과는 이미 포함하고, 해당 키의 효과는 중복 입력하지 마세요. 수치가 확인되지 않았다면 일반 보너스 비교를 사용하세요.')
                    notice.setWordWrap(True)
                    panel.addWidget(notice)
                    form = QFormLayout()
                    inputs = {}
                    for field, label in DAMAGE_CONTEXT_FIELDS.items():
                        edit = QLineEdit(contexts.get(address, {}).get(field, ''))
                        inputs[field] = edit
                        form.addRow(label, edit)
                    panel.addLayout(form)
                    import_panel = QPushButton('현재 계정의 공격력·치명률·치명 피해 불러오기')
                    def load_panel():
                        from ...services.panel_calculation import AccountPanel
                        try:
                            fields = account_damage_context_fields(self.engine, AccountPanel.from_repo(self.repo), pos)
                        except (ValueError, OSError, KeyError, TypeError) as exc:
                            show_error(picker, '계정 능력치 확인', str(exc))
                            return
                        for field, value in fields.items():
                            inputs[field].setText(value)
                    import_panel.clicked.connect(load_panel)
                    panel.addWidget(import_panel)
                    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
                    def accept_context():
                        values = {field: edit.text().strip() for field, edit in inputs.items()}
                        try:
                            validate_scenario_damage_context(values)
                        except ValueError as exc:
                            show_error(picker, '전투 수치 확인', str(exc))
                            return
                        contexts[address] = values
                        context_buttons[address].setText('수치 입력 완료')
                        picker.accept()
                    buttons.accepted.connect(accept_context)
                    buttons.rejected.connect(picker.reject)
                    panel.addWidget(buttons)
                    picker.resize(500, 320)
                    picker.exec()

                def update_damage_mode(enabled):
                    damage_notice.setVisible(enabled)
                    replacement_mode.setEnabled(enabled)
                    if not enabled:
                        replacement_mode.setChecked(False)
                        contexts.clear()
                    for address, button in context_buttons.items():
                        button.setEnabled(enabled)
                        if not enabled:
                            button.setText('수치 입력')
                            confirmations[address].intersection_update(ordinary_flags)
                            confirmation_buttons[address].setText(f'발동 확인 ({len(confirmations[address])})')
                damage_mode.toggled.connect(update_damage_mode)

                def edit_confirmations(pos, hit):
                    address = (pos, hit)
                    picker = QDialog(selected)
                    picker.setWindowTitle(f'{names[pos]} · 타격 {hit+1} 발동 확인 효과')
                    panel = dialog_layout(picker)
                    notice = QLabel('해당 타격에서 효과가 발동하는 경우만 체크하세요. 속성·범위·지속 시간 등 모든 조건을 충족해야 합니다. 중첩 단계는 같은 키에서 하나만 선택하세요. 위상 피해 수신 효과는 연구 지표로 비교합니다. 체크하지 않은 효과는 평가하지 않습니다.')
                    notice.setWordWrap(True)
                    panel.addWidget(notice)
                    listing = QListWidget(picker)
                    for flag, label in confirmation_labels.items():
                        if not damage_mode.isChecked() and flag not in ordinary_flags:
                            continue
                        model = flag.split(':')[1]
                        name = self.engine.catalog['key_names'].get(model, model)
                        item = QListWidgetItem(f'{name} · {label}')
                        item.setData(Qt.ItemDataRole.UserRole, flag)
                        item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                        item.setCheckState(Qt.CheckState.Checked if flag in confirmations[address] else Qt.CheckState.Unchecked)
                        listing.addItem(item)
                    panel.addWidget(listing)
                    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
                    buttons.accepted.connect(picker.accept)
                    buttons.rejected.connect(picker.reject)
                    panel.addWidget(buttons)
                    picker.resize(640, 420)
                    if picker.exec() == QDialog.DialogCode.Accepted:
                        confirmations[address] = {listing.item(i).data(Qt.ItemDataRole.UserRole) for i in range(listing.count())
                                                  if listing.item(i).checkState() == Qt.CheckState.Checked}
                        confirmation_buttons[address].setText(f'발동 확인 ({len(confirmations[address])})')
                for i,p in enumerate(editable):
                    choices = reviewed_direct_hit_choices(self.engine, p)
                    available_skills[p] = choices
                    for hit in range(3):
                        row_index = i*3+hit
                        address = (p, hit)
                        combo = CompactComboBox()
                        combo.addItem('직접 조건 선택', None)
                        for skill in choices:
                            sid = skill['skill_id']
                            name = skill_names.get(sid, {}).get('name_ko') or f"스킬 {skill['slot']} (ID {sid})"
                            category = EFFECT_SCENARIOS.get(skill['predicate'], '기타 직접 타격')
                            combo.addItem(f"{name} · {category}", sid)
                        combo.setToolTip('현재 돌파의 검토된 직접 타격만 표시. 자동 발동 또는 변형·협동·소환 공격은 판정하지 않습니다.')
                        condition_grid.setCellWidget(row_index,0,combo)
                        skill_choices[address] = combo
                        weight = QSpinBox()
                        weight.setRange(0,1000)
                        weight.setValue(100 if hit == 0 else 0)
                        weight.setSpecialValueText('제외')
                        condition_grid.setCellWidget(row_index,1,weight)
                        weights[address] = weight
                        confirmations[address] = set()
                        confirmation = QPushButton('발동 확인 (0)')
                        confirmation.setEnabled(bool(confirmation_labels))
                        confirmation.clicked.connect(lambda _=False, p=p, h=hit: edit_confirmations(p, h))
                        confirmation_buttons[address] = confirmation
                        condition_grid.setCellWidget(row_index,2,confirmation)
                        context_button = QPushButton('수치 입력')
                        context_button.setEnabled(False)
                        context_button.clicked.connect(lambda _=False, p=p, h=hit: edit_damage_context(p,h))
                        context_buttons[address] = context_button
                        condition_grid.setCellWidget(row_index,3,context_button)
                        for j,predicate in enumerate(EFFECT_SCENARIOS, 4):
                            check = QCheckBox()
                            condition_grid.setCellWidget(row_index,j,check)
                            controls[p,hit,predicate] = check
                        def update_category(_index=None, pos=p, h=hit, c=combo, entries=choices):
                            confirmations[pos,h].clear()
                            confirmation_buttons[pos,h].setText('발동 확인 (0)')
                            contexts.pop((pos,h), None)
                            context_buttons[pos,h].setText('수치 입력')
                            chosen = next((x for x in entries if x['skill_id'] == c.currentData()), None)
                            for predicate in EFFECT_SCENARIOS:
                                box = controls[pos,h,predicate]
                                box.setChecked(chosen is not None and chosen['predicate'] == predicate)
                                box.setEnabled(chosen is None or predicate not in ('basic_attack','ultimate_attack'))
                        combo.currentIndexChanged.connect(update_category)
                        update_category()
                def select_category(predicate):
                    missing = []
                    for pos in editable:
                        combo = skill_choices[pos,0]
                        matches = [r for r in available_skills[pos] if r['predicate'] == predicate]
                        if len(matches) == 1:
                            combo.setCurrentIndex(combo.findData(matches[0]['skill_id']))
                            weights[pos,0].setValue(100)
                        else:
                            combo.setCurrentIndex(0)
                            for condition in EFFECT_SCENARIOS:
                                controls[pos,0,condition].setChecked(False)
                            confirmations[pos,0].clear()
                            confirmation_buttons[pos,0].setText('발동 확인 (0)')
                            contexts.pop((pos,0), None)
                            context_buttons[pos,0].setText('수치 입력')
                            missing.append(names[pos])
                    skill_status.setText('첫 타격 직접 선택 필요: ' + ', '.join(missing) if missing else '첫 타격에 검토된 직접 스킬을 선택했습니다. 다른 타격은 유지합니다.')
                bulk = QHBoxLayout()
                for predicate, label in (('basic_attack','첫 타격 일반 공격 일괄 선택'), ('ultimate_attack','첫 타격 결전기 일괄 선택')):
                    button = QPushButton(label)
                    button.clicked.connect(lambda _=False, p=predicate: select_category(p))
                    bulk.addWidget(button)
                body.addLayout(bulk)
                skill_status = QLabel('')
                skill_status.setWordWrap(True)
                body.addWidget(skill_status)
                body.addWidget(condition_grid)
                condition_grid.verticalHeader().setDefaultSectionSize(42)
                selected.resize(1050, 580)
                actions = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
                def read_hit_inputs():
                    profiles = {p: [dict(skill_id=skill_choices[p,h].currentData(),
                        conditions=[k for k in EFFECT_SCENARIOS if controls[p,h,k].isChecked()] + sorted(confirmations[p,h]),
                        weight=weights[p,h].value()) for h in range(3) if weights[p,h].value() > 0]
                        for p in editable}
                    profiles = {p: entries for p, entries in profiles.items() if entries}
                    damage_contexts = None
                    if damage_mode.isChecked():
                        damage_contexts = {p: [contexts.get((p,h)) for h in range(3) if weights[p,h].value() > 0]
                                           for p in profiles}
                    return profiles, damage_contexts
                def accept_hit_inputs():
                    try:
                        profiles, contexts_snapshot = read_hit_inputs()
                        validate_scenario_hit_inputs(self.engine, profiles, damage_contexts=contexts_snapshot)
                    except (ValueError, KeyError, TypeError) as exc:
                        show_error(selected, '비교 타격 입력 확인', str(exc))
                        return
                    selected.accept()
                actions.accepted.connect(accept_hit_inputs)
                actions.rejected.connect(selected.reject)
                body.addWidget(actions)
                if selected.exec() != QDialog.DialogCode.Accepted:
                    return
                try:
                    profiles, damage_contexts = read_hit_inputs()
                    effect_order = sorted(order,key=lambda p:ranks[p].value())
                    effect_options = dict(locked=tuple(p for p,w in locks.items() if w.isChecked()),
                        goals={p:w.currentData() for p,w in goals.items()}, minimum_goals=dict(minimum_goals),
                        hit_profiles=profiles,
                        max_effect_slots=slot_limit.value(), fill_empty_keys=fill_keys.isChecked(),
                        damage_contexts=damage_contexts)
                    effect_required = dict(required)
                    replacement = replacement_mode.isChecked()
                    transfer = replacement and transfer_mode.isChecked()
                    panel_snapshot = None
                    if replacement:
                        from ...services.panel_calculation import AccountPanel
                        panel_snapshot = AccountPanel.from_repo(self.repo)
                    def solve_effects(engine, draft, _field, *, progress, should_cancel):
                        if replacement:
                            return recommend_key_replacements(engine, panel_snapshot, draft, effect_order, effect_required,
                                hit_profiles=effect_options['hit_profiles'], damage_contexts=damage_contexts,
                                locked=effect_options['locked'], minimum_goals=effect_options['minimum_goals'],
                                fill_empty_keys=effect_options['fill_empty_keys'], max_effect_slots=effect_options['max_effect_slots'],
                                allow_member_transfers=transfer, progress=progress, should_cancel=should_cancel)
                        return recommend_scenario_effect_keys(engine, draft, {}, effect_order, effect_required,
                            progress=progress, should_cancel=should_cancel, **effect_options)
                    result = self._run_assignment(solve_effects, current, 0)
                    if result is None:
                        return
                except (ValueError, OSError, KeyError) as exc:
                    show_error(dialog, '파생키 추천 실패', str(exc))
                    return
                lines = []
                from fractions import Fraction
                for p, entries in result['profile_evidence'].items():
                    for evidence in entries:
                        skill = evidence['skill']
                        label = '직접 조건'
                        if skill:
                            sid = skill['skill_id']
                            label = skill_names.get(sid, {}).get('name_ko') or f'스킬 ID {sid}'
                        lines.append(f"{names[p]} · {label} · 비중 {evidence['weight']}")
                        conditions = []
                        for flag in evidence['conditions']:
                            if flag in EFFECT_SCENARIOS:
                                conditions.append(EFFECT_SCENARIOS[flag])
                            elif flag in confirmation_labels:
                                model = flag.split(':')[1]
                                key_name = self.engine.catalog['key_names'].get(model, model)
                                conditions.append(f'{key_name}: {confirmation_labels[flag]}')
                        lines.append('  발동 조건: ' + (' / '.join(conditions) if conditions else '없음'))
                displayed_replacements = set()
                for row in result['proposals']:
                    name = self.engine.catalog['key_names'].get(row['model'], row['model'])
                    weighted = Fraction(*row['weighted_units']) / 10
                    if replacement:
                        old_model = str(self.engine.keys.get(row['old_uid'], {}).get('key_id', ''))
                        old_name = self.engine.catalog['key_names'].get(old_model, old_model or '빈 슬롯')
                        pos = row['position']
                        if pos not in displayed_replacements:
                            displayed_replacements.add(pos)
                            count = sum(r['position'] == pos for r in result['proposals'])
                            lines.append(f"{names[pos]} · {count}슬롯 동시 변경 · 전체 교체 기대 피해 지표 +{float(weighted):.2f}%")
                            metrics = row['final_metrics']
                            before = row['before_metrics']
                            lines.append('  ' + ' / '.join(f'{label} {float(Fraction(*before[key])):.2f} → {float(Fraction(*metrics[key])):.2f} ({float(Fraction(*metrics[key])-Fraction(*before[key])):+.2f})' for key,label in (('attack','공격력'),('crit_pp','치명률%'),('crit_damage_pp','치명 피해%'))))
                        source = row.get('source_position')
                        origin = f" (기존 {names[source]} 장착)" if source else ''
                        lines.append(f"  공용키 {row['slot']+1}: {old_name} → {name}{origin}")
                        continue
                    metric_label = '개별 효과 단독 기대 피해 지표' if result['score_kind'] == 'unrounded_attack_scaled_research_gain' else '비중 반영 보너스 지표'
                    suffix = '%' if result['score_kind'] == 'unrounded_attack_scaled_research_gain' else '%p'
                    labels = [EFFECT_SCENARIOS.get(flag, confirmation_labels.get(flag, flag)) for flag in row.get('active_flags', [row['predicate']])]
                    lines.append(f"{names[row['position']]} · 공용키 {row['slot']+1}: {name} · {' / '.join(labels)} · {metric_label} +{float(weighted):.2f}{suffix}")
                for p, units in result['joint_damage_units'].items():
                    if not replacement and any(row['position'] == p for row in result['proposals']):
                        lines.append(f"{names[p]} · 조합 기대 피해 변화 지표 +{float(Fraction(*units)/10):.2f}% (채널 합산 가정)")
                lines.extend(f'{names[p]}: {reason}' for p,reason in result['skipped'].items())
                text = '\n'.join(lines) or '선택한 타격 조건이 없습니다.'
                review = QDialog(dialog)
                review.setWindowTitle('파생키 추천 · 지정 확인' if result['proposals'] else '파생키 추천')
                review_layout = dialog_layout(review)
                details = QPlainTextEdit()
                details.setReadOnly(True)
                details.setPlainText(text)
                review_layout.addWidget(details, 1)
                if result['proposals']:
                    review_notice = '추천 UID와 해당 인형의 나머지 장착 공용키를 지정할까요? 다른 장비 및 빈 슬롯 변경 시 지표는 다시 계산해야 합니다.' if replacement else '이 효과 모델을 장착품 지정에 추가할까요? 보너스 지표는 실제 피해량이 아닙니다. 최소 능력치 목표는 이후 검증하며 미달 시 적용이 차단됩니다.'
                    if transfer:
                        review_notice += '\n재분배 참여 인형의 유지 키도 지정합니다. 실제 게임에서는 기존 장착을 먼저 해제한 뒤 교환하세요.'
                    notice = QLabel(review_notice)
                    notice.setWordWrap(True)
                    review_layout.addWidget(notice)
                    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
                    buttons.button(QDialogButtonBox.StandardButton.Ok).setText('장착품 지정에 추가')
                else:
                    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
                buttons.accepted.connect(review.accept)
                buttons.rejected.connect(review.reject)
                review_layout.addWidget(buttons)
                review.resize(760, 520)
                if review.exec() != QDialog.DialogCode.Accepted or not result['proposals']:
                    return
                if not self._assignment_is_current(current):
                    return
                required.update(result.get('retained_requirements', {}))
                for row in result['proposals']:
                    p = row['position']
                    required[p,'keys',row['slot']] = row['requirement']
                for p, button in detail_buttons.items():
                    count = sum(a[0] == p for a in required)
                    button.setText(f'장착품 지정 ({count})' if count else '장착품 지정')
            effect_button = QPushButton('복수 타격·파생키 조합 추천')
            effect_button.clicked.connect(recommend_effects)
            layout.addWidget(effect_button)
            from ...services.final_panel_presets import FinalPanelPresetStore
            presets = FinalPanelPresetStore(self.repo.path.parent)
            preset_row = QHBoxLayout()
            preset_choice = QComboBox()
            preset_row.addWidget(preset_choice, 1)
            load_button = QPushButton('불러오기')
            goals_button = QPushButton('목표·순위만')
            save_button = QPushButton('저장')
            delete_button = QPushButton('삭제')
            for button in (load_button, goals_button, save_button, delete_button):
                preset_row.addWidget(button)
            layout.addWidget(QLabel('제대별 최적화 프리셋 · 장착품은 현재 계정 백업에서만 복원'))
            layout.addLayout(preset_row)

            def fresh_engine():
                fresh = FormationLoadouts.from_repo(self.repo, self.engine.plan['id'])
                if fresh._binding() != self.engine._binding():
                    raise ValueError('계정 또는 제대 구성이 변경되었습니다. 창을 다시 열어 주세요.')
                return fresh

            def refresh_presets(selected=None):
                try:
                    entries = presets.names(self.engine)
                except (ValueError, OSError) as exc:
                    show_error(dialog, '프리셋 조회 실패', str(exc))
                    entries = []
                preset_choice.clear()
                for name in entries:
                    preset_choice.addItem(name, name)
                if selected in entries:
                    preset_choice.setCurrentIndex(preset_choice.findData(selected))
                for button in (load_button, goals_button, delete_button):
                    button.setEnabled(bool(entries))

            def save_preset():
                name, ok = QInputDialog.getText(dialog, '프리셋 저장', '프리셋 이름', text=preset_choice.currentData() or '')
                if not ok:
                    return
                name = name.strip()
                try:
                    engine = fresh_engine()
                    overwrite = name in presets.names(engine)
                    if overwrite and QMessageBox.question(dialog, '프리셋 덮어쓰기', '같은 이름의 설정을 바꿀까요?') != QMessageBox.StandardButton.Yes:
                        return
                    # Do not normalize duplicate ranks into an arbitrary order.
                    if len({w.value() for w in ranks.values()}) != len(order):
                        raise ValueError('각 인형의 순위를 중복 없이 지정하세요.')
                    presets.save(engine, name, {p:w.currentData() for p,w in goals.items()},
                                 sorted(order,key=lambda p:ranks[p].value()),
                                 dict(kinds=tuple(k for k,w in kind_checks.items() if w.isChecked()),
                                      locked_members=tuple(p for p,w in locks.items() if w.isChecked()),
                                      required_slots=dict(required),fill_empty_keys=fill_keys.isChecked(),
                                      allow_set_changes=change_sets.isChecked(), minimum_goals=dict(minimum_goals),
                                      preserve_effect_keys=preserve_effects.isChecked()), overwrite=overwrite)
                    refresh_presets(name)
                except (ValueError, OSError) as exc:
                    show_error(dialog, '프리셋 저장 실패', str(exc))

            def load_preset(goals_only=False):
                try:
                    if goals_only and QMessageBox.question(dialog, '목표·순위만 복원',
                            '현재 장비 고정·필수 지정과 기타 범위 설정을 초기화하고 목표와 순위만 복원할까요?') != QMessageBox.StandardButton.Yes:
                        return
                    saved_goals, saved_order, opts = presets.load(fresh_engine(),preset_choice.currentData(),goals_only=goals_only)
                    if opts['fill_empty_keys'] and QMessageBox.question(dialog, '빈 슬롯 해금 재확인',
                            '해당 인형의 모든 빈 공용키 슬롯이 해금되었음을 게임에서 확인했습니까? 아니오를 선택하면 프리셋을 적용하지 않습니다.') != QMessageBox.StandardButton.Yes:
                        return
                    for p in saved_order:
                        goals[p].setCurrentIndex(goals[p].findData(saved_goals[p]))
                        ranks[p].setValue(saved_order.index(p)+1)
                        locks[p].setChecked(p in opts['locked_members'])
                    for k,w in kind_checks.items():
                        w.setChecked(k in opts['kinds'])
                    fill_keys.setChecked(opts['fill_empty_keys'])
                    change_sets.setChecked(opts['allow_set_changes'])
                    preserve_effects.setChecked(opts.get('preserve_effect_keys', True))
                    required.clear()
                    required.update(opts['required_slots'])
                    minimum_goals.clear()
                    minimum_goals.update(opts.get('minimum_goals',{}))
                    for p,button in minimum_buttons.items():
                        count=len(minimum_goals.get(p,()))
                        button.setText(f'최소 목표 ({count})' if count else '최소 목표 설정')
                    for p,button in detail_buttons.items():
                        count = sum(a[0]==p for a in required)
                        button.setText(f'장착품 지정 ({count})' if count else '장착품 지정')
                except (ValueError, OSError) as exc:
                    show_error(dialog, '프리셋 복원 실패', str(exc))

            def delete_preset():
                if QMessageBox.question(dialog, '프리셋 삭제', '선택한 최적화 프리셋을 삭제할까요?') != QMessageBox.StandardButton.Yes:
                    return
                try:
                    presets.delete(fresh_engine(),preset_choice.currentData())
                    refresh_presets()
                except (ValueError, OSError) as exc:
                    show_error(dialog, '프리셋 삭제 실패', str(exc))

            load_button.clicked.connect(lambda _checked=False: load_preset())
            goals_button.clicked.connect(lambda _checked=False: load_preset(True))
            save_button.clicked.connect(save_preset)
            delete_button.clicked.connect(delete_preset)
            refresh_presets()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        layout.addWidget(buttons)
        while dialog.exec() == QDialog.DialogCode.Accepted:
            if len({w.value() for w in ranks.values()}) != len(order):
                QMessageBox.warning(dialog, '우선순위 확인', '각 인형의 순위를 중복 없이 지정하세요.')
            elif joint and (not any(w.isChecked() for w in kind_checks.values()) or all(w.isChecked() for w in locks.values())):
                QMessageBox.warning(dialog, '최적화 범위 확인', '장비 종류와 고정하지 않은 인형을 각각 하나 이상 선택하세요.')
            elif joint and any(locks[p].isChecked() or not kind_checks[k].isChecked() for p,k,_ in required):
                QMessageBox.warning(dialog, '필수 장착품 확인', '장착품을 지정한 인형과 장비 종류는 최적화 범위에 포함해야 합니다. 지정 내용을 해제하거나 범위를 다시 선택하세요.')
            elif joint and change_sets.isChecked() and not kind_checks['parts'].isChecked():
                QMessageBox.warning(dialog, '세트 변경 확인', '부착물을 최적화 대상에 포함하세요.')
            elif joint and fill_keys.isChecked() and not kind_checks['keys'].isChecked():
                QMessageBox.warning(dialog, '빈 슬롯 확인', '공용키를 최적화 대상에 포함하세요.')
            elif joint and not fill_keys.isChecked() and any(k=='keys' and not current[p]['keys'][slot] for p,k,slot in required):
                QMessageBox.warning(dialog, '빈 슬롯 확인', '빈 공용키 슬롯 지정은 해금 확인 옵션이 필요합니다.')
            elif joint and len({(k,u) for (_,k,_),u in required.items() if not is_effect_model_requirement(u)}) != sum(not is_effect_model_requirement(u) for u in required.values()):
                QMessageBox.warning(dialog, '필수 장착품 확인', '동일 장비를 여러 슬롯에 지정할 수 없습니다.')
            else:
                break
        else:
            return
        selected_goals = {p:w.currentData() for p,w in goals.items()}
        selected_order = sorted(order, key=lambda p:ranks[p].value())
        options = dict(kinds=tuple(k for k,w in kind_checks.items() if w.isChecked()),
                       locked_members=tuple(p for p,w in locks.items() if w.isChecked()),
                       required_slots=dict(required), minimum_goals=dict(minimum_goals)) if joint else {}
        if joint:
            options['preserve_effect_keys'] = preserve_effects.isChecked() and 'keys' in options['kinds']
        if fill_keys is not None:
            options['fill_empty_keys'] = fill_keys.isChecked()
        if change_sets is not None:
            options['allow_set_changes'] = change_sets.isChecked()
        path, plan_id = self.repo.path, self.engine.plan['id']
        combined = bool(joint and include_remolding.isChecked())
        if joint:
            options['node_budget'] = search_budget.currentData()
        if combined:
            from ...services.integrated_loadouts import preview_goal_integrated_loadouts, apply_integrated_loadouts
            from ...services.integrated_formation_revision import formation_file_token
            preview = preview_goal_integrated_loadouts
            try:
                expected_token = self.repo.state_token(), formation_file_token(path)
            except (OSError, ValueError) as exc:
                show_error(self, '계산 기준 확인 실패', str(exc))
                return
        def solve(_engine, draft, _field, *, progress, should_cancel):
            with Repository(path) as repo:
                return preview(repo, plan_id, draft, selected_goals, selected_order,
                                                progress=progress, should_cancel=should_cancel, **options)
        result = self._run_assignment(solve, current, 0)
        if result is None:
            return
        if result['binding'] != self.engine._binding():
            show_error(self, '자동 배치 실패', '계정 백업 또는 제대 구성이 변경되었습니다.')
            return
        lines = []
        for p in result['order']:
            label = f"{names[p]} · {METRICS[selected_goals[p]]}"
            if p in result['scores']:
                a,b = result['scores'][p]
                lines.append(f'{label}: {display_number(a)} → {display_number(b)} ({display_number(b-a)})')
            elif p in result.get('locked_members', ()):
                lines.append(f'{label}: 사용자 장비 고정 · 변경 없음')
            else:
                lines.append(f'{label}: 계산 제외 · {result["skipped"][p]}')
        for p, rows in result.get('minimum_goals', {}).items():
            for target in rows:
                metric = target['metric']
                unit = '%' if metric in ('crit_pp','crit_damage_pp') else ''
                val = target['actual']
                if target['met']:
                    state = '충족'
                elif target['reason']:
                    state = '계산 불가 · ' + target['reason']
                elif not target['search_complete']:
                    state = '미달 · 탐색 예산 제한 (불가능 확정 아님)'
                else:
                    state = '미달 · 검증 후보와 상위 목표 기준'
                if not target['met'] and target['ignore']:
                    state += ' · 무시 허용'
                lines.append(f"{names[p]} · {METRICS[metric]} ≥ {display_number(target['target'])}{unit} : "
                             f"{display_number(val) + unit if val is not None else '—'} · {state}")
        if not result.get('mandatory_met', True):
            lines.append('필수 최소 목표 미충족: 배치를 적용할 수 없습니다. 목표 또는 순위를 수정하세요.')
        lines.append(f'변경 {result["changed"]}개 · 허용 슬롯 범위 내 ' + ('우선순위 최적해' if result.get('optimal', True) else '예산 제한 내 최고 발견 결과'))
        if result.get('fill_empty_keys'):
            lines.append(f'빈 공용키 슬롯 추가 장착 {result["filled_empty_keys"]}개 · 사용자 해금 확인 기준')
        if joint:
            labels = {'keys':'공용키','weapon':'무기','parts':'부착물'}
            lines.append('최적화 대상: ' + ' · '.join(labels[k] for k in result['selected_kinds']))
            lines.append(f'탐색 노드 {result["nodes"]:,}/{result["node_budget"]:,} · ' + ('세트 변경 허용 (전투 효과 제외)' if result.get('allow_set_changes') else '동일 모델·세트 유지'))
            lines.append('변경: 공용키 {keys} · 무기 {weapon} · 부착물 {parts}'.format(**result['changed_by_kind']))
            if result.get('required_slots'):
                lines.append(f'필수 장착 슬롯 {len(result["required_slots"])}개 · 지정 조건 우선 적용')
            if result.get('required_effect_models'):
                lines.append(f'특수효과 모델 {len(result["required_effect_models"])}슬롯 유지·선택 · 보유 키 공동 배분 (발동 피해량 미계산)')
                for (pos, _, slot), token in result['required_effect_models'].items():
                    model_id = token.split(':', 1)[1]
                    name = self.engine.catalog['key_names'].get(model_id) or '특수효과 키'
                    lines.append(f'{names[pos]} · 공용키 {slot+1} · {name}')
        if parts:
            lines.append(f'탐색 노드 {result["nodes"]:,}/{result["node_budget"]:,} · ' + ('세트 변경 허용 (전투 효과 제외)' if result.get('allow_set_changes') else '동일 모델·세트 유지'))
        if 'candidate_edges_before' in result:
            lines.append(f'슬롯별 후보 연결 {result["candidate_edges_before"]:,} → {result["candidate_edges_after"]:,} (안전 제거)')
        if result.get('equivalent_resources_pruned'):
            lines.append(f'동등 장비 여분 {result["equivalent_resources_pruned"]:,}개 탐색 제외 (보유 수량 유지)')
        if result.get('allow_set_changes'):
            lines.append('세트 전투 효과 제외 · 전투 성능 최적해 아님')
            for p, change in result['set_changes'].items():
                for label, key in (('기존','before'),('추천','after')):
                    summary = ', '.join(f'{name} {n}/{need}' for _,n,need,name in change[key]) or '없음'
                    lines.append(f'{names[p]} · {label} 세트: {summary}')
                if change['removed']:
                    lines.append('세트 해제: ' + ', '.join(change['removed']))
                if change['added']:
                    lines.append('신규 세트 충족: ' + ', '.join(change['added']))
        if weapons or (joint and result['changed_by_kind']['weapon']):
            lines.append('기존 부착물 재장착 필요 · 무기 고유 효과 및 교정 효과 변경 가능')
        if combined:
            solver_info = result['remolding'].get('solver', {})
            lines.append('리몰딩: ' + ('허용 후보 내 최적성 증명' if solver_info.get('optimal') else '최적해 미보장')
                         + ' · 변경 인형 ' + str(result['remolding_changed']) + '명')
            lines.append('장비와 리몰딩은 별도 목적함수입니다. 전투 또는 전체 통합 최적해를 보장하지 않습니다.')
        lines.append('검토된 패널 계산식 기준이며 실제 게임 표시 및 전투 피해는 미검증입니다.')
        summary = '\n'.join(lines)
        from ...services.final_panel_comparison import (format_panel_comparison, STATUS_LABELS,
                                                       minimum_goal_summary, minimum_goal_status)
        guide_text = ''
        guide = None
        if result['changed']:
            from ...services.final_panel_transfer import build_transfer_guide, format_transfer_guide
            try:
                guide = build_transfer_guide(self.engine, current, result)
                def item_label(p, kind, slot, uid):
                    controls = self.controls[p]
                    combo = controls[kind] if kind == 'weapon' else controls[kind][slot]
                    index = combo.findData(uid)
                    if index < 0:
                        raise ValueError('장착품 표시 목록 불일치')
                    return combo.itemText(index)
                guide_text = format_transfer_guide(self.engine, guide, names, item_label)
            except ValueError as exc:
                show_error(self, '장착 변경 가이드 생성 실패', str(exc))
                return
        review = QDialog(self)
        review.setWindowTitle('최종 능력치 및 장착 변경 가이드')
        review.resize(900, 640)
        body = dialog_layout(review)
        tabs = QTabWidget()
        body.addWidget(tabs)
        table = QTableWidget()
        table.setColumnCount(6)
        table.setHorizontalHeaderLabels(['인형', '능력치', '기존', '추천', '변화', '계산 상태'])
        table.setRowCount(sum(len(rows) for rows in result['panel_comparison'].values()))
        table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        configure_table_view(table, widths={0: 135, 1: 125, 2: 110, 3: 110, 4: 110},
                             sorting=False, select_rows=True)
        row_index = 0
        for p, metrics in result['panel_comparison'].items():
            for metric, row in metrics.items():
                percent = metric in ('crit_pp', 'crit_damage_pp')
                def number(value, suffix='', signed=False):
                    if value is None:
                        return '미확인'
                    return ('+' if signed and value > 0 else '') + display_number(value) + suffix
                goal = metric == selected_goals[p]
                vals = (names[p], METRICS[metric] + (' [목표]' if goal else ''),
                        number(row['before'], '%' if percent else ''),
                        number(row['after'], '%' if percent else ''),
                        number(row['delta'], '%p' if percent else '', signed=True),
                        STATUS_LABELS.get(row['status'], '계산 미확인'))
                for col, value in enumerate(vals):
                    item = QTableWidgetItem(value)
                    if 2 <= col <= 4:
                        item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                    if goal:
                        font = item.font()
                        font.setBold(True)
                        item.setFont(font)
                    if col in (3, 4):
                        self._highlight_delta(item, row['delta'], keep_bold=goal)
                    table.setItem(row_index, col, item)
                row_index += 1
        tabs.addTab(table, '전체 능력치 비교')
        details = QPlainTextEdit()
        details.setReadOnly(True)
        details.setPlainText(summary)
        summary_panel = QWidget()
        summary_layout = QVBoxLayout(summary_panel)
        details.setMaximumHeight(190)
        summary_layout.addWidget(details)
        changes = []
        for p, before in current.items():
            after = result['loadouts'][p]
            for kind, slot, old, new in self._changed_equipment(before, after):
                changes.append((p, kind, slot, old, new, ''))
        summary_layout.addWidget(self._visual_changes(changes, names), 1)
        tabs.addTab(summary_panel, '최적화 요약')
        if guide is not None:
            guide_panel = QWidget()
            guide_layout = QVBoxLayout(guide_panel)
            note = QLabel('현재 CSV 기준 · 순서대로 수동 변경 · 무기 순환 교환은 게임에서 확인')
            note.setWordWrap(True)
            guide_layout.addWidget(note)
            changes = []
            for number, step in enumerate(guide['steps'], 1):
                action = step['action']
                if action == 'weapon_cycle':
                    changes.extend((m['position'], 'weapon', None, m['old'], m['uid'],
                                    f'{number}. 순환 교환 · 확인 필요') for m in step['moves'])
                    continue
                p, kind, slot, uid = (step[x] for x in ('position', 'kind', 'slot', 'uid'))
                verb = {'remove':'해제','attach':'장착','replace':'교체'}[action]
                old, new = (uid, '') if action == 'remove' else (step['weapon'], uid) if action == 'replace' else ('', uid)
                if kind == 'parts':
                    verb += ' · ' + item_label(p, 'weapon', None, step['weapon'])
                changes.append((p, kind, slot, old, new, f'{number}. {verb}'))
            guide_layout.addWidget(self._visual_changes(changes, names), 1)
            tabs.addTab(guide_panel, '장착 변경 순서')
        if combined:
            from ...services.recommendation_display import shown_remoldings
            remolding_view = QPlainTextEdit()
            remolding_view.setReadOnly(True)
            text = []
            for p in result['order']:
                row = result['remolding']['members'][int(p)]
                text.append(names[p] + ' · ' + row['notes'].get('remolding',''))
                text.extend('  ' + label for label in shown_remoldings(result,row['remolding_uids'],not self.developer))
            remolding_view.setPlainText('\n'.join(text))
            tabs.addTab(remolding_view, '리몰딩 추천')
        if result.get('minimum_goals'):
            target_table = QTableWidget()
            target_table.setColumnCount(7)
            target_table.setHorizontalHeaderLabels(['인형', '조건', '능력치', '기존', '최소 목표', '추천', '판정'])
            target_table.setRowCount(sum(len(rows) for rows in result['minimum_goals'].values()))
            target_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
            configure_table_view(target_table, widths={0:120,1:80,2:120,3:95,4:100,5:95},
                                 sorting=False, select_rows=True)
            row_index = 0
            for p in result['order']:
                for target in result['minimum_goals'].get(p, ()):
                    metric = target['metric']
                    unit = '%' if metric in ('crit_pp','crit_damage_pp') else ''
                    before = result['panel_comparison'][p][metric]['before']
                    actual = target['actual']
                    fmt = lambda val: display_number(val) + unit if val is not None else '—'
                    values = (names[p], '선택' if target['ignore'] else '필수', METRICS[metric],
                              fmt(before), '≥ ' + fmt(target['target']), fmt(actual), minimum_goal_status(target))
                    for col,value in enumerate(values):
                        item = QTableWidgetItem(value)
                        if 3 <= col <= 5:
                            item.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                        if col == 6 and not target['met']:
                            font = item.font()
                            font.setBold(True)
                            item.setFont(font)
                            item.setToolTip(target.get('reason') or ('상위 목표 및 검증 후보에 따른 미달입니다.'
                                if target['search_complete'] else '탐색 한도 도달: 불가능하다고 확정할 수 없습니다.'))
                        target_table.setItem(row_index,col,item)
                    row_index += 1
            tab_index = tabs.addTab(target_table, '최소 목표 판정')
            counts = minimum_goal_summary(result)
            target_note = QLabel('필수 {required_met}/{required_total} · 선택 {optional_met}/{optional_total}'.format(**counts)
                                 + (' · 적용 가능' if result.get('mandatory_met',True) else ' · 필수 목표 미충족: 적용 불가'))
            target_note.setObjectName('SectionTitle')
            body.addWidget(target_note)
            tabs.setCurrentIndex(tab_index)
        body.addWidget(QLabel('치명타 변화는 %p · 미확인 항목은 임의 계산하지 않음 · 전투 효과 제외'))
        copy_row = QHBoxLayout()
        def copy_report(text):
            from PySide6.QtWidgets import QApplication
            QApplication.clipboard().setText(text)
        copy_stats = QPushButton('전체 능력치 비교 복사')
        copy_stats.clicked.connect(lambda: copy_report(format_panel_comparison(result, names)))
        copy_row.addWidget(copy_stats)
        if guide_text:
            copy = QPushButton('장착 변경 가이드 복사')
            copy.clicked.connect(lambda: copy_report(guide_text))
            copy_row.addWidget(copy)
        body.addLayout(copy_row)
        has_changes = bool(result['changed'] or result.get('remolding_changed'))
        if has_changes and result.get('mandatory_met', True):
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
            buttons.button(QDialogButtonBox.StandardButton.Ok).setText('장비·리몰딩 계획 저장' if combined else '로컬 배치 후보 적용')
            buttons.accepted.connect(review.accept)
            buttons.rejected.connect(review.reject)
        else:
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
            buttons.rejected.connect(review.reject)
        body.addWidget(buttons)
        if review.exec() == QDialog.DialogCode.Accepted and has_changes and result.get('mandatory_met', True):
            if combined:
                if not self._assignment_is_current(current):
                    return
                try:
                    apply_integrated_loadouts(self.repo, plan_id, result, expected_token=expected_token)
                except Exception as exc:
                    show_error(self, '통합 계획 저장 실패', str(exc))
                    return
                self.accept()
            else:
                self._apply_assignment(current, result['loadouts'])

    def _optimize_panel_keys(self, *, fill_empty_keys=False):
        if not self.developer:
            return
        from ...services.integrated_loadouts import preview_current_panel_keys
        from ...repository import Repository
        current = self._collect()
        if current != self.current or self.hypotheses.isChecked():
            show_error(self, '공용키 치명 기대 배치', '현재 장비를 불러오고 연구 가설을 해제하세요.')
            return
        path, plan_id = self.repo.path, self.engine.plan['id']
        pos = (list(self.controls)[self.tabs.currentIndex()]
               if self.attachment_priority.isChecked() and self.tabs.currentIndex() >= 0 else None)
        def solve(_engine, draft, _field, *, progress, should_cancel):
            # A fresh worker connection; never use the GUI-thread repository.
            with Repository(path) as repo:
                return preview_current_panel_keys(repo, plan_id, draft, selected_position=pos,
                                                  progress=progress, should_cancel=should_cancel, fill_empty_keys=fill_empty_keys)
        result = self._run_assignment(solve, current, 0)
        if result is None:
            return
        if result['binding'] != self.engine._binding():
            show_error(self, '자동 배치 실패', '계정 백업 또는 제대 구성이 변경되었습니다.')
            return
        names = {str(m['position']): formation_doll_name(m.get('doll_name'), m['doll_id'], self.developer)
                 for m in self.engine.plan['members']}
        summary = '\n'.join(f'{names[p]}: {a:,.2f} → {b:,.2f}' for p,(a,b) in result['scores'].items())
        summary += f"\n변경 {result['changed']}개 · 계산 제외 {result['skipped']}명\n공동 배분 · " + ('제한 탐색' if result['limited'] else '범위 내 최적해')
        if fill_empty_keys:
            summary += f"\n빈 공용키 {result['expansion']['filled_keys']}개 · 슬롯 해금 여부는 게임에서 확인하세요."
        if not result['changed']:
            QMessageBox.information(self, '공용키 치명 기대 배치', summary)
        elif QMessageBox.question(self, '배치 후보 적용', summary) == QMessageBox.StandardButton.Yes:
            self._apply_assignment(current, result['loadouts'])

    def _set_changes(self, before, after):
        lines = []
        names = {str(m['position']): formation_doll_name(m.get('doll_name'), m['doll_id'], self.developer) for m in self.engine.plan['members']}
        for pos in before:
            old = {name for _, n, required, name in self.engine.set_summary(before[pos])[0] if n >= required}
            new = {name for _, n, required, name in self.engine.set_summary(after[pos])[0] if n >= required}
            if old != new:
                changes = [*(f'-{name}' for name in sorted(old - new)), *(f'+{name}' for name in sorted(new - old))]
                lines.append(f'{names[pos]}: ' + ', '.join(changes))
        return '\n세트 충족 후보 변화:\n' + '\n'.join(lines) if lines else ''

    def _optimize_equipment(self, solver, kind):
        positions = list(self.controls)
        priorities = None
        if self.attachment_priority.isChecked() and self.tabs.currentIndex() >= 0:
            priorities = {positions[self.tabs.currentIndex()]: 2}
        current = self._collect()
        result = self._run_assignment(solver, current, self.attachment_target.currentData(),
                                      hypotheses=self.developer and self.hypotheses.isChecked(), priorities=priorities)
        if result is None:
            return
        label = FIELD_LABELS[result.field]
        score = '가중 점수' if priorities else '수치 합계'
        summary = (f'{label} {score}: {display_number(result.before)} → {display_number(result.after)}\n'
                   f'변경 {result.changed_slots} / 계산 {result.optimized_slots} · 보호 {result.protected_slots}\n'
                   f'미확인 후보 제외 {result.excluded_candidates}\n'
                   '세트 및 전투 효과 제외 · 계산 가능한 슬롯 기준')
        if kind == '부착물':
            summary += self._set_changes(current, result.loadouts)
        if not result.changed_slots:
            QMessageBox.information(self, f'{kind} 자동 배치', summary)
            return
        if QMessageBox.question(self, '배치 후보 적용', summary) == QMessageBox.StandardButton.Yes:
            self._apply_assignment(current, result.loadouts)

    def _advanced_optimization(self):
        dialog = QDialog(self)
        dialog.setWindowTitle('복합 목표·세트 배치')
        root = dialog_layout(dialog)
        form = QFormLayout()
        kind = QComboBox()
        kind.addItem('부착물', 'parts')
        kind.addItem('공용키', 'keys')
        form.addRow('배치 대상', kind)
        grid, spins = ability_weight_grid(FIELD_LABELS, self.attachment_target.currentData())
        form.addRow(grid)
        member_controls = {}
        current = self._collect()
        effects = self.engine.set_effects()
        selected_pos = list(self.controls)[self.tabs.currentIndex()] if self.tabs.currentIndex() >= 0 else None
        form.addRow(QLabel('인형별 세트 · 우선 가중치 (1~100)'))
        for m in self.engine.plan['members']:
            pos = str(m['position'])
            combo = QComboBox()
            combo.addItem('제약 없음', None)
            for eid, (count, _, name) in effects.items():
                combo.addItem(f'{name} ({count}개)', eid)
            combo.setEnabled(bool(current[pos]['weapon']))
            weight = QSpinBox()
            weight.setRange(1, 100)
            weight.setValue(2 if self.attachment_priority.isChecked() and pos == selected_pos else 1)
            row = QHBoxLayout()
            row.addWidget(combo, 1)
            row.addWidget(weight)
            form.addRow(formation_doll_name(m.get('doll_name'), m['doll_id'], self.developer), row)
            member_controls[pos] = combo, weight
        preserve = QCheckBox('현재 충족 세트 유지')
        preserve.setToolTip('새 세트를 지정하지 않은 인형의 현재 충족 세트를 유지합니다.')
        form.addRow(preserve)

        def change_kind(*_):
            enabled = kind.currentData() == 'parts'
            preserve.setEnabled(enabled)
            for pos, (combo, _) in member_controls.items():
                combo.setEnabled(enabled and bool(current[pos]['weapon']))

        kind.currentIndexChanged.connect(change_kind)
        root.addLayout(form)
        note = QLabel('가중치 0: 제외 · 피해량 아님 · 지정 세트 우선')
        note.setToolTip('고정값과 %p의 가중합입니다. 지정 세트 충족을 위해 점수가 낮아질 수 있습니다.')
        note.setWordWrap(True)
        root.addWidget(note)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dialog.accept)
        buttons.rejected.connect(dialog.reject)
        root.addWidget(buttons)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        coeff = {f: spin.value() for f, spin in spins.items() if spin.value()}
        if not coeff:
            show_error(self, '자동 배치 실패', '하나 이상의 능력치 가중치를 설정하세요.')
            return
        parts = kind.currentData() == 'parts'
        required = {pos: combo.currentData() for pos, (combo, _) in member_controls.items()
                    if parts and combo.currentData() is not None}
        priorities = {pos: weight.value() for pos, (_, weight) in member_controls.items()}
        kwargs = {'coefficients': coeff, 'priorities': priorities, 'hypotheses': self.developer and self.hypotheses.isChecked()}
        if parts:
            kwargs.update(required_sets=required, preserve_sets=preserve.isChecked())
        solver = optimize_attachments if parts else optimize_keys
        result = self._run_assignment(solver, current, next(iter(coeff)), **kwargs)
        if result is None:
            return
        summary = (f'가중 점수: {display_number(result.before)} → {display_number(result.after)}\n'
                   f'변경 {result.changed_slots} / 계산 {result.optimized_slots} · 보호 {result.protected_slots}\n'
                   f'미확인 후보 제외 {result.excluded_candidates}')
        if required:
            summary += '\n지정 세트 충족 후보: ' + ', '.join(effects[eid][2] for eid in required.values())
        if parts and preserve.isChecked():
            summary += '\n기존 충족 세트 유지 (지정 없는 인형)'
        if parts:
            summary += self._set_changes(current, result.loadouts)
        if not result.changed_slots:
            QMessageBox.information(self, '자동 배치', summary)
        elif QMessageBox.question(self, '배치 후보 적용', summary) == QMessageBox.StandardButton.Yes:
            self._apply_assignment(current, result.loadouts)

    def _read_opened_plan(self):
        store = FormationMemberPreferenceStore(self.repo.path.parent)
        try:
            self._opened_entry = self.engine.saved_entry(store)
            self._opened_entry_valid = True
        except (ValueError, KeyError, TypeError, OSError):
            self._opened_entry = None
            self._opened_entry_valid = False
        self.initial = None
        if self._opened_entry_valid:
            try:
                self.initial = self.engine.read_entry(self._opened_entry)
            except (ValueError, KeyError, TypeError, OSError):
                # A readable but obsolete entry can be replaced explicitly.
                # An unreadable file cannot safely be overwritten.
                self.initial = None
        return not self._opened_entry_valid or (self.initial is None and self._opened_entry is not None)

    def _check_opened_plan(self):
        store = FormationMemberPreferenceStore(self.repo.path.parent)
        if not self._opened_entry_valid or self.engine.saved_entry(store) != self._opened_entry:
            raise ValueError('장비 계획이 변경되었거나 읽을 수 없습니다. 창을 다시 열어 주세요.')

    def _assignment_is_current(self, current):
        try:
            self._check_opened_plan()
            if (self._assignment_revision is None or self._collect() != current
                    or not assignment_revision_current(self.repo, self._assignment_revision)):
                raise ValueError('계산 이후 계정 데이터 또는 장비 계획이 변경되었습니다. 다시 계산하세요.')
        except (OSError, ValueError) as exc:
            show_error(self, '자동 배치 실패', str(exc))
            return False
        return True

    def _apply_assignment(self, current, loadouts):
        # Recheck after the review modal as well as immediately after solving.
        if not self._assignment_is_current(current):
            return
        try:
            self._populate(self.engine.validate(loadouts))
        except (ValueError, KeyError, TypeError) as exc:
            show_error(self, '자동 배치 실패', str(exc))
            return
        self._applied_revision = self._assignment_revision

    def _run_assignment(self, solver, current, field, **kwargs):
        # Only the detached account snapshot and plain inputs enter the worker.
        # The repository and Qt widgets remain on the GUI thread.
        engine = self.engine
        if self._assigning:
            return None
        self._assignment_revision = None
        try:
            self._check_opened_plan()
            revision = assignment_revision(self.repo)
            path, plan_id = self.repo.path, engine.plan['id']
        except (OSError, ValueError, KeyError, TypeError) as exc:
            show_error(self, '계산 기준 확인 실패', str(exc))
            return None

        def calculate(progress, cancelled):
            try:
                if cancelled():
                    return None, None
                progress('계산 기준 검증 중…')
                from ...repository import Repository
                with Repository(path) as repo:
                    fresh = FormationLoadouts.from_repo(repo, plan_id)
                    if fresh._binding() != engine._binding():
                        raise ValueError('계정 또는 제대 구성이 변경되었습니다. 창을 다시 열어 주세요.')
                if cancelled():
                    return None, None
                result = solver(fresh, current, field, **kwargs,
                                progress=progress, should_cancel=cancelled)
                return (None, None) if cancelled() else (result, None)
            except (ValueError, RuntimeError) as exc:
                return (None, None) if cancelled() else (None, str(exc))

        self._assigning = True
        try:
            task = _AssignmentProgress(calculate, self)
            result = task.run()
        finally:
            self._assigning = False
        if task.error:
            show_error(self, '자동 배치 실패', task.error)
        if result is None:
            return None
        self._assignment_revision = revision
        if not self._assignment_is_current(current):
            self._assignment_revision = None
            return None
        return result

    def _load_current(self):
        try:
            self._populate(self.current)
            self._applied_revision = None
        except (ValueError, KeyError, TypeError, OSError) as exc:
            show_error(self, '현재 장비 불러오기 실패', str(exc))

    def _load_captured(self):
        try:
            self._populate(self.engine.validate(self.engine.captured()))
            self._applied_revision = None
        except (ValueError, KeyError, TypeError, OSError) as exc:
            show_error(self,'저장 장비 불러오기 실패',str(exc))

    def _save(self):
        try:
            if self._applied_revision is not None and not assignment_revision_current(self.repo, self._applied_revision):
                raise ValueError('추천 이후 계정 또는 제대 데이터가 변경되었습니다. 다시 계산하세요.')
            self._check_opened_plan()
            self.engine.save(self.repo,self._collect(), expected_entry=self._opened_entry)
        except Exception as exc:
            show_error(self,'장비 계획 저장 실패',str(exc))
            return
        self.accept()
