"""Read-only account support room and local normal-chip planning."""
from PySide6.QtCore import Qt, QThreadPool
from ...services.remote_assets import equipment_icon_path
from ..asset_icons import AssetLabel, TreeAssetIcons, ICON_PATH_ROLE
from ..images import shared_portrait_loader
from PySide6.QtGui import QColor, QBrush
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QLabel, QLineEdit, QPushButton, QTabWidget, QTextBrowser, QHBoxLayout, QGridLayout, QFrame, QProgressBar,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget, QScrollArea)
from ..theme import CHANGED_SLOT_BG, CHANGED_SLOT_TEXT, CHANGED_SLOT_BORDER
from ..rich_text import game_markup_to_plain_text
from ..app_settings import AppSettings
from ...services.inventory_presentation import concise_observation
from ...services.equipment_descriptions import readable_key_description
from ...services.support_observations import special_effect_lines
from ..widgets import configure_tree_widget
from ..workers import run_cancellable_worker

# In-game frame order, top to bottom, from slots 01–07.
SUPPORT_SLOT_POSITIONS = {1:(0,0), 2:(0,2), 3:(0,4), 4:(0,6),
                          5:(1,2), 6:(1,4), 7:(2,3)}


def shown(value):
    return '미수집' if value in (None, '') else str(value)


def tree(headers, widths):
    widget = QTreeWidget()
    widget.setHeaderLabels(headers)
    widget.setRootIsDecorated(False)
    configure_tree_widget(widget, widths=widths)
    return widget


def add(widget, *values):
    values = [str(v) for v in values]
    item = QTreeWidgetItem(values)
    for i, value in enumerate(values):
        item.setToolTip(i, value)
    widget.addTopLevelItem(item)
    return item


def add_changed_slot(widget, frame, slot, old, new):
    item = add(widget, frame, f'{slot} · 변경', old, new)
    for col in (0, 1):
        item.setBackground(col, QBrush(QColor(CHANGED_SLOT_BG)))
        item.setForeground(col, QBrush(QColor(CHANGED_SLOT_TEXT)))
        font = item.font(col)
        font.setBold(True)
        item.setFont(col, font)
    return item


class SupportObservationDialog(QDialog):
    def __init__(self, observation, parent=None, *, embedded=False, data_root=None):
        super().__init__(parent)
        self._embedded = embedded
        self.o = observation
        self.data_root = data_root
        self.asset_loader = shared_portrait_loader(self)
        self.developer_mode = AppSettings().developer_mode()
        self.setWindowTitle('협동대열 BETA')
        self.resize(960, 720)
        root = QVBoxLayout(self)
        normals = len(self.o.chip_rows('normal', developer=self.developer_mode)) if 'support_chips.csv' in self.o.rows else None
        specials = len(self.o.chip_rows('special', developer=self.developer_mode)) if 'support_chips.csv' in self.o.rows else None
        overview = QHBoxLayout()
        for title, value in (("대열 레벨", self.o.settings.get('level')), ("일반 소자", normals),
                             ("특수 소자", specials), ("지원 유닛", None if self.o.owned_units is None else len(self.o.owned_units))):
            card = QFrame()
            card.setObjectName("Panel")
            box = QVBoxLayout(card)
            name = QLabel(title)
            name.setObjectName("Muted")
            box.addWidget(name)
            number = QLabel(concise_observation(shown(value), self.developer_mode))
            number.setObjectName("SectionTitle")
            box.addWidget(number)
            overview.addWidget(card, 1)
        root.addLayout(overview)
        self.position = QComboBox()
        for pos in sorted(self.o.forms):
            self.position.addItem(f'편성 {pos}', pos)
        root.addWidget(self.position)
        tabs = QTabWidget()
        root.addWidget(tabs, 1)
        formation = QWidget()
        layout = QVBoxLayout(formation)
        self.capacity = QLabel()
        layout.addWidget(self.capacity)
        self.capacity_bar = QProgressBar()
        self.capacity_bar.setTextVisible(False)
        layout.addWidget(self.capacity_bar)
        self.attr_cards = {}
        cards = QGridLayout()
        for i in range(1, 7):
            card = QFrame()
            card.setObjectName("PanelAlt")
            box = QVBoxLayout(card)
            box.addWidget(QLabel(self.o.attr_name(i, developer=self.developer_mode)))
            value = QLabel("—")
            value.setObjectName("SectionTitle")
            box.addWidget(value)
            self.attr_cards[str(i)] = value
            cards.addWidget(card, (i-1)//3, (i-1)%3)
        layout.addLayout(cards)
        self.attrs = tree(['능력치', '관측값', '레벨 기준 (후보)', '일반 소자 합'], {0:130,1:100,2:160,3:130})
        layout.addWidget(self.attrs)
        self.attrs.setVisible(self.developer_mode)
        self.frame_scroll = QScrollArea()
        self.frame_scroll.setWidgetResizable(True)
        self.frame_content = QWidget()
        self.frame_grid = QGridLayout(self.frame_content)
        self.frame_scroll.setWidget(self.frame_content)
        layout.addWidget(self.frame_scroll, 3)
        self.slots = tree(['프레임', '슬롯', '소자', '부하량*'], {0:100,1:75,2:400,3:170})
        layout.addWidget(self.slots, 2)
        self.slots.setVisible(self.developer_mode)
        tabs.addTab(formation, '편성')
        units = QWidget()
        layout = QVBoxLayout(units)
        self.unit_cards = QHBoxLayout()
        layout.addLayout(self.unit_cards)
        self.unit_filter = QComboBox()
        self.unit_filter.setAccessibleName('스킬 상세 유닛 선택')
        self._unit_details = {}
        layout.addWidget(self.unit_filter)
        self.unit_text = QTextBrowser()
        self.unit_filter.currentIndexChanged.connect(self.refresh_unit_text)
        layout.addWidget(self.unit_text)
        tabs.addTab(units, '지원 유닛·스킬')
        chips = QWidget()
        layout = QVBoxLayout(chips)
        self.kind = QComboBox()
        self.kind.addItem('일반 소자', 'normal')
        self.kind.addItem('특수 소자', 'special')
        layout.addWidget(self.kind)
        self.search = QLineEdit()
        self.search.setPlaceholderText('소자 이름 · 모델 ID · UID 검색' if self.developer_mode else '소자 검색')
        self.search.setClearButtonEnabled(True)
        layout.addWidget(self.search)
        self.chips = tree(['소자', '장착 편성', '능력치', '증폭'], {0:290,1:100,2:330,3:90})
        self.chip_icons = TreeAssetIcons(self.chips, self.asset_loader)
        layout.addWidget(self.chips, 2)
        self.chip_detail = QTextBrowser()
        layout.addWidget(self.chip_detail)
        tabs.addTab(chips, '보유 소자')
        planner = QWidget()
        layout = QVBoxLayout(planner)
        form = QFormLayout()
        self.goal = QComboBox()
        self.goal.addItem('6개 능력치 합계', -1)
        for i in range(1,7):
            self.goal.addItem(self.o.attr_name(i, developer=self.developer_mode), i-1)
        form.addRow('비교 기준', self.goal)
        self.full = QCheckBox('빈 슬롯 포함 전체 배치')
        form.addRow(self.full)
        layout.addLayout(form)
        button = QPushButton('계산')
        button.clicked.connect(self.refresh_plan)
        layout.addWidget(button)
        self.plan_text = QTextBrowser()
        self.plan_text.setMinimumHeight(150)
        layout.addWidget(self.plan_text,2)
        self.plan_grid_widget = QWidget()
        self.plan_grid = QGridLayout(self.plan_grid_widget)
        self.plan_grid.setContentsMargins(0, 0, 0, 0)
        self.plan_grid_scroll = QScrollArea()
        self.plan_grid_scroll.setWidgetResizable(True)
        self.plan_grid_scroll.setWidget(self.plan_grid_widget)
        layout.addWidget(self.plan_grid_scroll, 3)
        self.plan_grid_scroll.hide()
        self.plan_changes = tree(["프레임", "슬롯", "현재 소자", "추천 소자"], {0:110, 1:65, 2:260, 3:260})
        layout.addWidget(self.plan_changes, 2)
        tabs.addTab(planner, '소자 배분')
        stage_planner = QWidget()
        stage_layout = QVBoxLayout(stage_planner)
        self.stage_form = QFormLayout()
        self.stage_choices = {}
        self.stage_handle = None
        stage_layout.addLayout(self.stage_form)
        self.stage_calculate = QPushButton('목표 배치 계산')
        self.stage_calculate.clicked.connect(self.calculate_stages)
        stage_layout.addWidget(self.stage_calculate)
        self.stage_cancel = QPushButton('취소')
        self.stage_cancel.setEnabled(False)
        self.stage_cancel.clicked.connect(self.cancel_stages)
        stage_layout.addWidget(self.stage_cancel)
        self.stage_progress = QProgressBar()
        self.stage_progress.setRange(0, 0)
        self.stage_progress.hide()
        stage_layout.addWidget(self.stage_progress)
        self.stage_text = QTextBrowser()
        self.stage_text.setMinimumHeight(150)
        stage_layout.addWidget(self.stage_text, 2)
        self.stage_grid_widget = QWidget()
        self.stage_grid = QGridLayout(self.stage_grid_widget)
        self.stage_grid.setContentsMargins(0, 0, 0, 0)
        self.stage_grid_scroll = QScrollArea()
        self.stage_grid_scroll.setWidgetResizable(True)
        self.stage_grid_scroll.setWidget(self.stage_grid_widget)
        stage_layout.addWidget(self.stage_grid_scroll, 3)
        self.stage_grid_scroll.hide()
        self.stage_changes = tree(["프레임", "슬롯", "현재 소자", "추천 소자"], {0:110, 1:65, 2:260, 3:260})
        stage_layout.addWidget(self.stage_changes, 2)
        tabs.addTab(stage_planner, '스킬 목표')
        self.finished.connect(self.cancel_stages)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)
        buttons.setVisible(not embedded)
        self.position.currentIndexChanged.connect(self.refresh_formation)
        self.kind.currentIndexChanged.connect(self.refresh_chips)
        self.search.textChanged.connect(self.refresh_chips)
        self.chips.currentItemChanged.connect(self.refresh_chip_detail)
        self.goal.currentIndexChanged.connect(self._clear_plan)
        self.full.toggled.connect(self._clear_plan)
        self.refresh_formation()
        self.refresh_chips()

    def reject(self):
        if not self._embedded:
            self.cancel_stages()
            super().reject()

    @staticmethod
    def _clear_cards(layout):
        while layout.count():
            item = layout.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()

    def refresh_formation(self, *_):
        pos = self.position.currentData()
        self.attrs.clear()
        self.slots.clear()
        self._clear_cards(self.frame_grid)
        self._clear_cards(self.unit_cards)
        self._clear_plan()
        self.stage_changes.clear()
        self._clear_cards(self.stage_grid)
        self.stage_grid_scroll.hide()
        self.refresh_stage_options(pos)
        row = self.o.forms.get(pos, {})
        verified_limit = self.o.capacity_limit(pos)
        maximum = verified_limit if verified_limit is not None else row.get('level_capacity_candidate')
        suffix = "" if verified_limit is not None else "*" if maximum not in (None, '') else ""
        self.capacity.setText(concise_observation(f"부하량 {shown(row.get('used_capacity'))} / {shown(maximum)}{suffix}", self.developer_mode))
        self.capacity.setToolTip("레벨 기준 및 장착 슬롯과 일치" if verified_limit is not None else "최대 부하량의 일치 여부를 확인하지 못했습니다.")
        try:
            capacity = int(maximum)
            used = int(row['used_capacity'])
            self.capacity_bar.setRange(0, max(1, capacity))
            self.capacity_bar.setValue(min(used, capacity))
            self.capacity_bar.show()
        except (KeyError, TypeError, ValueError):
            self.capacity_bar.hide()
        for value in self.attr_cards.values():
            value.setText("—")
        for r in sorted(self.o.attributes.get(pos, []), key=lambda r: int(r['attribute_id'])):
            if str(r['attribute_id']) in self.attr_cards:
                self.attr_cards[str(r['attribute_id'])].setText(concise_observation(shown(r['value']), self.developer_mode))
            item = add(self.attrs, self.o.attr_name(r['attribute_id'], developer=self.developer_mode), shown(r['value']), shown(r['level_base_candidate']), shown(r['normal_chip_sum']))
            if r.get('attribute_sum_status') != 'catalog_consistent_candidate':
                item.setToolTip(1, '레벨 기준 및 일반 소자 합과의 일치 미확인')
        rules = {str(r['id']):r for r in self.o.reference['support_slots']}
        for r in sorted(self.o.frames.get(pos, []), key=lambda r:(int(r['frame_id']),int(r['slot_position']))):
            add(self.slots, self.o.attr_name(r['frame_id'], developer=self.developer_mode), r['slot_position'], self.o.chip_name('normal', r['uid'], developer=self.developer_mode),
                shown(rules.get(r['static_slot_id'], {}).get('capacity_cost')) if r['uid'] else '—')
        for r in sorted(self.o.specials.get(pos, []), key=lambda r:int(r['slot_position'])):
            add(self.slots, '특수', r['slot_position'], self.o.chip_name('special',r['uid'], developer=self.developer_mode), '—')
        # Each frame has its own card and clearly bounded slot rows.
        groups = {str(i): [] for i in range(1, 7)}
        for r in self.o.frames.get(pos, []):
            groups.setdefault(str(r['frame_id']), []).append(r)
        groups['special'] = list(self.o.specials.get(pos, []))
        observed_slots = {(int(r['frame_id']), int(r['slot_position'])): r for r in self.o.frames.get(pos, [])}
        for index, (frame, rows) in enumerate(groups.items()):
            if frame != 'special':
                self.frame_grid.addWidget(self._frame_board(int(frame), observed_slots, {}), index // 3, index % 3)
                continue
            card = QFrame()
            card.setObjectName("Panel")
            box = QVBoxLayout(card)
            name = QLabel("특수 소자" if frame == 'special' else self.o.attr_name(frame, developer=self.developer_mode))
            name.setObjectName("SectionTitle")
            box.addWidget(name)
            for r in sorted(rows, key=lambda r: int(r['slot_position'])):
                kind = 'special' if frame == 'special' else 'normal'
                chip = QLabel(f"{r['slot_position']}  ·  " + concise_observation(self.o.chip_name(kind, r['uid'], developer=self.developer_mode), self.developer_mode))
                chip.setWordWrap(True)
                chip.setObjectName("Muted" if not r['uid'] else "PanelAlt")
                chip.setContentsMargins(6, 4, 6, 4)
                line = QHBoxLayout()
                path = self._chip_icon(kind, r['uid'])
                if path:
                    line.addWidget(AssetLabel(self.asset_loader, path, edge=40))
                line.addWidget(chip, 1)
                box.addLayout(line)
            if not rows:
                box.addWidget(QLabel("정보 없음"))
            box.addStretch(1)
            self.frame_grid.addWidget(card, index // 3, index % 3)
        self.unit_filter.blockSignals(True)
        self.unit_filter.clear()
        self._unit_details = {}
        all_lines = []
        for r in sorted(self.o.units.get(pos, []), key=lambda r:int(r['slot_position'])):
            lines = []
            card = QFrame()
            card.setObjectName("Panel")
            card_box = QVBoxLayout(card)
            card_box.addWidget(QLabel(f"슬롯 {r['slot_position']}"))
            self.unit_cards.addWidget(card, 1)
            if r['present'] != '1':
                card_box.addWidget(QLabel("빈 슬롯"))
                all_lines.append(f"{r['slot_position']}번 · 빈 슬롯")
                continue
            data = self.o.unit_detail(r, developer=self.developer_mode)
            card_name = QLabel(data['name'])
            card_name.setWordWrap(True)
            card_name.setObjectName("SectionTitle")
            card_box.addWidget(card_name)
            card_box.addWidget(QLabel("스킬 단계 " + concise_observation(shown((data['stage'] or {}).get('observed_stage')), self.developer_mode)))
            lines += [f"{r['slot_position']}번 · {data['name']}"]
            if self.developer_mode:
                lines.append(f"스킬 ID {shown(r['skill_id'])}")
            stage = data['stage'] or {}
            lines.append(f"스킬 단계 {shown(stage.get('observed_stage'))}" + (" · 개별 유닛 레벨 미확인" if self.developer_mode else ""))
            thresholds = stage.get('thresholds') or {}
            lines.append(f"능력치 조건 충족 단계 (후보) {shown(thresholds.get('highest_met_candidate'))}")
            following = thresholds.get('next_stage') or {}
            for req in following.get('requirements', []):
                lines.append(f"다음 단계 · {self.o.attr_name(req['attribute_id'], developer=self.developer_mode)} {req['required']} (부족 {shown(req['shortfall'])})")
            if data['ammunition']:
                lines.append('탄약: ' + ' · '.join(data['ammunition']))
            if data['description']:
                lines.append(game_markup_to_plain_text(readable_key_description(data['description'])[0]))
            for skill in data['combat']:
                lines.append(game_markup_to_plain_text(skill.get('name_ko') or (str(skill['skill_id']) if self.developer_mode else '스킬 이름 없음')))
                lines.append(game_markup_to_plain_text(readable_key_description((skill.get('screen_description_ko') if not self.developer_mode else None) or skill.get('description_ko'))[0]))
            lines.append('')
            slot = int(r['slot_position'])
            self._unit_details[slot] = '\n'.join(lines)
            self.unit_filter.addItem(f"{slot} · {data['name']}", slot)
            all_lines.extend(lines)
        if self.o.owned_units is not None:
            all_lines.append('보유 유닛: ' + ' · '.join(self.o.text('support_unit',r['unit_id']) or (r['unit_id'] if self.developer_mode else '이름 없음') for r in self.o.owned_units))
        self._unit_details[None] = '\n'.join(all_lines)
        self.unit_filter.addItem('전체 유닛', None)
        self.unit_filter.blockSignals(False)
        self.refresh_unit_text()

    def refresh_unit_text(self, *_):
        self.unit_text.setPlainText(concise_observation(self._unit_details.get(self.unit_filter.currentData()) or '미수집', self.developer_mode))

    def _chip_icon(self, kind, uid):
        record = self.o.chips.get((kind, uid), {})
        return equipment_icon_path(self.data_root, "support", record.get("model_id")) if self.data_root else None

    def refresh_chips(self, *_):
        previous = self.chips.blockSignals(True)
        try:
            self.chips.clear()
            self.chip_detail.clear()
            query = self.search.text().strip().casefold()
            kind = self.kind.currentData()
            for r in self.o.chip_rows(kind, developer=self.developer_mode):
                if query and query not in (r['name']+' '+r['model_id']+' '+r['uid'] if self.developer_mode else r['name']).casefold():
                    continue
                attrs = ' · '.join(f"{self.o.attr_name(i, developer=self.developer_mode)} {r[f'attr_{i}']}" for i in range(1,7) if r[f'attr_{i}'] not in ('','0'))
                placement = ', '.join(str(x[0]) for x in r['assignments'])
                stage = shown(r.get('player_amplification_level')) if kind == 'special' else '—'
                item = add(self.chips, r['name'], placement or '—', attrs or '—', stage)
                item.setToolTip(0, f"{r['name']} · UID {r['uid']}" if self.developer_mode else r['name'])
                item.setData(0, Qt.ItemDataRole.UserRole, (kind, r['uid']))
                item.setData(0, ICON_PATH_ROLE, str(self._chip_icon(kind, r['uid']) or ''))
        finally:
            self.chips.blockSignals(previous)
        self.chip_icons.refresh()

    def refresh_chip_detail(self, item, *_):
        if item is None:
            self.chip_detail.clear()
            return
        identity = item.data(0, Qt.ItemDataRole.UserRole)
        if not isinstance(identity, (list, tuple)) or len(identity) != 2:
            self.chip_detail.clear()
            return
        kind, uid = identity
        row = self.o.chips.get((kind, uid))
        if row is None or kind != self.kind.currentData():
            self.chip_detail.clear()
            return
        lines = [self.o.chip_name(kind,row['uid'], developer=self.developer_mode)]
        if self.developer_mode:
            lines.append(f"모델 ID {row['model_id']} · UID {row['uid']}")
        if kind == 'special':
            lines.append(f"증폭 {shown(row.get('player_amplification_level'))}")
            detail = self.o.special_effect_detail(row)
            screen = self.o.special_screen_reference(row)
            if screen:
                label = {'screen_observation': '효과 상세 정보',
                         'upgrade_preview': '효과 상세 정보 (강화 예상 화면 기준)',
                         'unobserved_stage_reference': '1단계 기준 효과 (현재 단계 아님)'}[screen['basis']]
                lines.append(label)
                lines.extend(screen['lines'])
            if detail['effects'] and (not screen or self.developer_mode):
                lines.append('효과 상세 정보' if not screen else '효과 참조 인자')
                lines.extend(special_effect_lines(detail['effects'], developer=self.developer_mode))
            if detail['status'] != 'linked_reference':
                lines.append({'unknown_stage': '증폭 단계 확인 필요',
                              'stage_mismatch': '증폭 참조 불일치',
                              'partial_reference': '일부 효과 참조 누락',
                              'missing_reference': '효과 참조 없음'}[detail['status']])
        else:
            lines.extend(f"{self.o.attr_name(i, developer=self.developer_mode)}: {shown(row[f'attr_{i}'])}" for i in range(1,7))
        self.chip_detail.setPlainText(concise_observation('\n'.join(lines), self.developer_mode))

    def _clear_plan(self, *_):
        self.plan_text.clear()
        self.plan_changes.clear()
        self._clear_cards(self.plan_grid)
        self.plan_grid_scroll.hide()

    def _frame_board(self, frame, slots, changes):
        card = QFrame()
        card.setObjectName('Panel')
        board = QGridLayout(card)
        title = QLabel(self.o.attr_name(frame, developer=self.developer_mode) + ' 프레임')
        title.setObjectName('SectionTitle')
        board.addWidget(title, 0, 0, 1, 8)
        for col in range(8):
            board.setColumnStretch(col, 1)
        for slot, (floor, col) in SUPPORT_SLOT_POSITIONS.items():
            key = (frame, slot)
            record = slots.get(key)
            change = changes.get(key)
            uid = record.get('uid') if record else None
            label = '변경' if change else '장착' if uid else '—'
            cell = QLabel(f'{slot:02d}\n{label}')
            cell.setMinimumSize(42, 45)
            cell.setAlignment(Qt.AlignmentFlag.AlignCenter)
            if change:
                old = self.o.chip_name('normal', change['old_uid'], developer=self.developer_mode)
                new = self.o.chip_name('normal', change['new_uid'], developer=self.developer_mode)
                cell.setToolTip(f'{old} → {new}')
                cell.setStyleSheet(f'background:{CHANGED_SLOT_BG}; color:{CHANGED_SLOT_TEXT}; border:2px solid {CHANGED_SLOT_BORDER}; border-radius:4px; font-weight:bold;')
            else:
                cell.setObjectName('PanelAlt')
                cell.setToolTip(self.o.chip_name('normal', uid, developer=self.developer_mode) if uid else '빈 슬롯 또는 잠금 상태 미확인')
            # Keep old/new art inside the highlighted slot, with a text fallback.
            old_path = self._chip_icon('normal', change['old_uid']) if change else None
            new_path = self._chip_icon('normal', change['new_uid'] if change else uid)
            holder = QWidget()
            stack = QVBoxLayout(holder)
            stack.setContentsMargins(0, 0, 0, 0)
            stack.setSpacing(2)
            icons = QHBoxLayout()
            icons.setSpacing(2)
            icons.addStretch(1)
            if change:
                before = AssetLabel(self.asset_loader, old_path, edge=30) if old_path else QLabel('—')
                before.setFixedSize(30, 30)
                before.setToolTip(old)
                icons.addWidget(before)
                icons.addWidget(QLabel('→'))
            after = AssetLabel(self.asset_loader, new_path, edge=36) if new_path else QLabel('')
            after.setFixedSize(36, 36)
            after.setToolTip(new if change else cell.toolTip())
            icons.addWidget(after)
            icons.addStretch(1)
            stack.addLayout(icons)
            cell.setFixedHeight(45)
            stack.addWidget(cell)
            holder.setToolTip(cell.toolTip())
            board.addWidget(holder, floor+1, col, 1, 2)
        return card

    def _show_plan_grid(self, pos, changes, *, stage=False):
        grid = self.stage_grid if stage else self.plan_grid
        widget = self.stage_grid_scroll if stage else self.plan_grid_scroll
        self._clear_cards(grid)
        changes = {(int(r['frame_type']), int(r['slot_position'])): r
                   for r in changes if r['old_uid'] != r['new_uid']}
        slots = {(int(r['frame_id']), int(r['slot_position'])): r
                 for r in self.o.frames.get(pos, [])}
        frames = sorted({frame for frame, _ in slots} | {frame for frame, _ in changes})
        if not frames:
            return
        legend = QLabel(f'변경 슬롯 {len(changes)}개 · 노란 테두리만 교체')
        grid.addWidget(legend, 0, 0, 1, 3)
        for index, frame in enumerate(frames):
            grid.addWidget(self._frame_board(frame, slots, changes), 1 + index//3, index%3)
        widget.show()

    def refresh_plan(self, *_):
        self._clear_plan()
        pos = self.position.currentData()
        if pos is None:
            return
        goal = self.goal.currentData()
        weights = (1,)*6 if goal == -1 else tuple(int(i==goal) for i in range(6))
        try:
            result = self.o.suggest(pos, weights, full_layout=self.full.isChecked())
        except (ValueError, KeyError, TypeError):
            self.plan_text.setPlainText('편성 또는 참조 자료를 확인할 수 없습니다.')
            return
        if result['status'] != 'ok':
            self.plan_text.setPlainText(result['reason'])
            return
        lines = [f"선택 점수 {result['current_total']} → {result['suggested_total']} (+{result['total_gain']})"]
        if 'suggested_capacity' in result:
            lines.append(f"부하량 {result['current_capacity']} → {result['suggested_capacity']} / {result['capacity_limit']} (후보)")
        for i,(a,b) in enumerate(zip(result['current_attributes'],result['suggested_attributes']),1):
            lines.append(f"{self.o.attr_name(i, developer=self.developer_mode)} 소자 합: {a} → {b}")
        lines.append('관측된 다른 편성·특수 소자 보호 · 전투 효과 미반영')
        self._show_plan_grid(pos, result['changes'])
        for r in result['changes']:
            old = self.o.chip_name('normal',r['old_uid'], developer=self.developer_mode)
            new = self.o.chip_name('normal',r['new_uid'], developer=self.developer_mode)
            if self.developer_mode and r['old_uid']:
                old += f" [{r['old_uid']}]"
            if self.developer_mode and r['new_uid']:
                new += f" [{r['new_uid']}]"
            add_changed_slot(self.plan_changes, self.o.attr_name(r['frame_type'], developer=self.developer_mode), r['slot_position'], old, new)
        if not result['changes']:
            lines.append('변경 없음')
        self.plan_text.setPlainText(concise_observation('\n'.join(lines), self.developer_mode))


    def refresh_stage_options(self, position):
        while self.stage_form.rowCount():
            self.stage_form.removeRow(0)
        self.stage_choices.clear()
        self.stage_text.clear()
        for slot, stage in sorted(self.o.stage_options(position).items()):
            combo = QComboBox()
            combo.addItem('제약 없음', None)
            for row in stage['thresholds']['stages']:
                level = row['stage']
                combo.addItem(f"단계 {level}" + (' (현재)' if level == stage['observed_stage'] else ''), level)
            combo.setCurrentIndex(combo.findData(stage['observed_stage']))
            combo.currentIndexChanged.connect(self.stage_text.clear)
            name = self.o.text('support_unit',stage['unit_id']) or str(stage['unit_id'])
            self.stage_form.addRow(f'{slot}번 · {name}', combo)
            self.stage_choices[slot] = combo
        self.stage_calculate.setEnabled(bool(self.stage_choices))
        if not self.stage_choices:
            self.stage_text.setPlainText('검증된 스킬 단계 없음')

    def calculate_stages(self, *_):
        if self.stage_handle is not None:
            return
        self.stage_changes.clear()
        self._clear_cards(self.stage_grid)
        self.stage_grid_scroll.hide()
        position = self.position.currentData()
        targets = {slot: combo.currentData() for slot,combo in self.stage_choices.items()
                   if combo.currentData() is not None}
        if not targets:
            self.stage_text.setPlainText('목표 단계를 선택하세요.')
            return
        self.position.setEnabled(False)
        self.stage_calculate.setEnabled(False)
        self.stage_cancel.setEnabled(True)
        for combo in self.stage_choices.values():
            combo.setEnabled(False)
        self.stage_text.setPlainText('목표 배치 계산 중…')
        self.stage_progress.show()
        observation = self.o
        try:
            self.stage_handle = run_cancellable_worker(
                QThreadPool.globalInstance(),
                lambda cancelled: observation.suggest_stages(position, targets, should_cancel=cancelled, isolate_solver=True),
                on_result=self.show_stage_result, on_error=self.stage_error, on_finished=self.stage_finished)
        except Exception as exc:
            self.stage_error(type(exc).__name__)
            self.stage_finished()

    def cancel_stages(self, *_):
        if self.stage_handle is not None:
            self.stage_handle.cancel()
            self.stage_cancel.setEnabled(False)

    def stage_error(self, error):
        if self.stage_handle and self.stage_handle.cancelled:
            self.stage_text.setPlainText('계산 취소')
            return
        # Worker errors contain tracebacks, potentially including account paths.
        # Expose only the exception class; validated data failures already carry
        # their own actionable reason in show_stage_result().
        import re
        last = str(error).strip().splitlines()[-1] if str(error).strip() else ''
        kind = last.split(':', 1)[0].strip()
        if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_.]{0,79}', kind):
            kind = 'UnknownError'
        self.stage_text.setPlainText(f'스킬 목표 계산 중 오류가 발생했습니다 ({kind}). 다시 계산해 주세요.')

    def stage_finished(self):
        self.stage_progress.hide()
        self.stage_handle = None
        self.position.setEnabled(True)
        self.stage_calculate.setEnabled(bool(self.stage_choices))
        self.stage_cancel.setEnabled(False)
        for combo in self.stage_choices.values():
            combo.setEnabled(True)

    def show_stage_result(self, result):
        if self.stage_handle and self.stage_handle.cancelled:
            self.stage_text.setPlainText('계산 취소')
            return
        if result['status'] != 'ok':
            self.stage_text.setPlainText(result['reason'])
            return
        outcome = ('목표 조건 충족' if result['targets_met'] else
                   '목표 조건 충족 불가 (확인된 제약 내)' if result['optimal'] else '목표 미충족 · 추가 탐색 가능')
        lines = [outcome, '최적해 검증' if result['optimal'] else '배치 후보 · 최적성 미검증',
                 f"부하량 {result['current_capacity']} → {result['suggested_capacity']} / {result['capacity_limit']} (후보)"]
        for row in result['unit_stages']:
            lines.append(f"{row['name']} · 단계 {row['observed_stage']} → {shown(row['suggested_stage'])} (목표 {shown(row['target_stage'])})")
        lines.append('')
        for i, (old,new,need,short) in enumerate(zip(result['current_panel'],result['suggested_panel'],
                                                     result['required'],result['shortfalls']),1):
            lines.append(f"{self.o.attr_name(i, developer=self.developer_mode)} {old} → {new} · 요구 {need} · 부족 {short}")
        lines.append('능력치 조건만 비교 · 실제 발동 및 전투 효과 미검증')
        self._show_plan_grid(self.position.currentData(), result['changes'], stage=True)
        for row in result['changes']:
            old = self.o.chip_name('normal',row['old_uid'], developer=self.developer_mode)
            new = self.o.chip_name('normal',row['new_uid'], developer=self.developer_mode)
            if self.developer_mode and row['old_uid']:
                old += f" [{row['old_uid']}]"
            if self.developer_mode and row['new_uid']:
                new += f" [{row['new_uid']}]"
            add_changed_slot(self.stage_changes, self.o.attr_name(row['frame_type'], developer=self.developer_mode), row['slot_position'], old, new)
        if not result['changes']:
            lines.append('변경 없음')
        if result.get("method") == "weighted_search_solver_process_failed":
            lines.append("정수 최적화 비정상 종료 · 검증된 배치 후보만 표시")
        self.stage_text.setPlainText(concise_observation('\n'.join(lines), self.developer_mode))
