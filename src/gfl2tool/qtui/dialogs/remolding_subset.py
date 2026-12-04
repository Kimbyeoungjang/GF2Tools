from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from PySide6.QtCore import QSize, Qt, QThreadPool
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSplitter,
    QProgressBar,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from ... import reference
from ...repository import Repository
from ...services.doll_categories import DollCategoryStore
from ...services.remolding_allocation_priority import RemoldingAllocationPriorityStore
from ..images import PortraitLoader
from ..jobs.revision import result_is_current
from ..jobs.remolding_optimizer import allocate_owned_remoldings, remolding_progress_state, write_allocation_archive
from .category_assign import DollCategoryAssignDialog
from .remolding_priority import RemoldingAllocationPriorityDialog
from ..models import (
    DataTableModel,
    DollCardDelegate,
    DollFilterProxy,
    DollListModel,
    DollListView,
    ENTRY_ROLE,
    TABLE_ROW_ROLE,
)
from ..widgets import (
    BusyButton,
    CancellableJobDialogMixin,
    ResultDialog,
    configure_table_view,
    dialog_layout,
    replace_table_model,
    show_error,
)
from ..workers import run_cancellable_progress_worker


class SubsetAllocationDialog(CancellableJobDialogMixin, QDialog):
    """Allocate owned remoldings across a visually selected character subset."""

    def __init__(
        self,
        repo: Repository,
        entries: list[dict[str, Any]],
        portraits: PortraitLoader,
        parent=None,
        *,
        character_level_override: int = 60,
    ):
        super().__init__(parent)
        self.repo = repo
        self.repo_path = Path(repo.path)
        self.entries = [dict(entry) for entry in entries]
        self.portraits = portraits
        self.pool = QThreadPool.globalInstance()
        self.category_store = DollCategoryStore(repo.path.parent)
        self.priority_store = RemoldingAllocationPriorityStore(repo.path.parent)
        self.result: dict | None = None
        self._result_token = None
        self.character_level_override = max(0, min(60, int(character_level_override)))
        self._job_active = False
        self._job_handle = None

        self.setWindowTitle("선택 캐릭터 리몰딩 자동 배치")
        self.setWindowFlag(Qt.WindowType.WindowMaximizeButtonHint, True)

        root = dialog_layout(self, preferred=(1240, 820), minimum=(980, 680))
        self._build_toolbar(root)
        self._build_content(root)
        self._build_actions(root)
        self._connect_signals()
        self._refresh_categories()
        self._filter()

    def _build_toolbar(self, root) -> None:
        toolbar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("인형 검색")
        self.search.setClearButtonEnabled(True)
        toolbar.addWidget(self.search, 1)

        self.category_filter = QComboBox()
        self.category_filter.addItem("카테고리 전체", "")
        toolbar.addWidget(self.category_filter)
        self.assign_category = QPushButton("선택 → 카테고리")
        self.remove_category = QPushButton("카테고리에서 제거")
        toolbar.addWidget(self.assign_category)
        toolbar.addWidget(self.remove_category)
        self.select_all = QPushButton("현재 목록 전체 선택")
        self.clear = QPushButton("선택 해제")
        toolbar.addWidget(self.select_all)
        toolbar.addWidget(self.clear)
        root.addLayout(toolbar)

    def _build_content(self, root) -> None:
        splitter = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(splitter, 1)

        self.model = DollListModel(self.entries, portraits=self.portraits)
        self.proxy = DollFilterProxy(self)
        self.proxy.setSourceModel(self.model)
        self.proxy.sort(0)

        self.view = DollListView()
        self.view.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        self.view.setGridSize(QSize(132, 142))
        self.view.setModel(self.proxy)
        self.delegate = DollCardDelegate(self.view, show_favorite=False)
        self.view.setItemDelegate(self.delegate)
        splitter.addWidget(self.view)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        self.status = QLabel("계산할 캐릭터를 카드에서 선택하세요.")
        self.status.setObjectName("Muted")
        right_layout.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.hide()
        right_layout.addWidget(self.progress)

        selected_title = QLabel("선택 인형")
        selected_title.setObjectName("SectionTitle")
        right_layout.addWidget(selected_title)
        self.selected_preview = QListWidget()
        self.selected_preview.setViewMode(QListView.ViewMode.IconMode)
        self.selected_preview.setFlow(QListView.Flow.LeftToRight)
        self.selected_preview.setWrapping(True)
        self.selected_preview.setResizeMode(QListView.ResizeMode.Adjust)
        self.selected_preview.setMovement(QListView.Movement.Static)
        self.selected_preview.setIconSize(QSize(82, 82))
        self.selected_preview.setGridSize(QSize(112, 118))
        self.selected_preview.setMinimumHeight(128)
        self.selected_preview.setMaximumHeight(270)
        self.selected_preview.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.selected_preview.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.selected_preview.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.selected_preview.setToolTip("선택 인형은 창 폭에 맞춰 자동 줄바꿈되며 세로로만 스크롤됩니다.")
        right_layout.addWidget(self.selected_preview)

        self.table = QTableView()
        self.table.setToolTip(
            "행을 더블클릭하면 장착 리몰딩과 목표 / 현재 전체 스탯을 엽니다."
        )
        right_layout.addWidget(self.table, 2)

        self.detail = QLabel("")
        self.detail.setWordWrap(True)
        self.detail.setAlignment(Qt.AlignmentFlag.AlignTop)
        right_layout.addWidget(self.detail, 1)

        splitter.addWidget(right)
        splitter.setStretchFactor(0, 3)
        splitter.setStretchFactor(1, 2)

    def _build_actions(self, root) -> None:
        actions = QHBoxLayout()
        self.calc = BusyButton("선택 대상 계산")
        self.calc.setObjectName("AccentButton")
        self.priority_btn = QPushButton("선택 배치 우선순위")
        self.priority_btn.setToolTip("현재 선택한 인형끼리 좋은 리몰딩을 먼저 배정받을 순서를 정합니다.")
        self.export = QPushButton("결과 JSON 저장")
        self.export.setEnabled(False)
        self.cancel_btn = QPushButton("취소")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(self.cancel_active_job)
        self.search_mode = QComboBox()
        for label, mode in [('빠르게 (휴리스틱)', 'fast'), ('자동 최적화', 'auto'), ('정확 (증명 필수)', 'exact')]:
            self.search_mode.addItem(label, mode)
        self.search_mode.setCurrentIndex(1)
        actions.addWidget(self.search_mode)
        actions.addWidget(self.calc)
        actions.addWidget(self.cancel_btn)
        actions.addWidget(self.priority_btn)
        actions.addWidget(self.export)
        actions.addStretch(1)

        self.close_btn = QPushButton("닫기")
        actions.addWidget(self.close_btn)
        root.addLayout(actions)

    def _connect_signals(self) -> None:
        self.search.textChanged.connect(self._filter)
        self.category_filter.currentIndexChanged.connect(self._filter)
        self.assign_category.clicked.connect(self._assign_category)
        self.remove_category.clicked.connect(self._remove_from_category)
        self.select_all.clicked.connect(self.view.selectAll)
        self.clear.clicked.connect(self.view.clearSelection)
        self.calc.clicked.connect(self._calculate)
        self.priority_btn.clicked.connect(self._edit_priority_order)
        self.export.clicked.connect(self._export)
        self.table.clicked.connect(self._show_detail)
        self.table.doubleClicked.connect(self._open_detail)
        self.close_btn.clicked.connect(self.reject)
        self.view.selectionModel().selectionChanged.connect(self._selection_changed)
        self.portraits.imageReady.connect(self._selected_portrait_ready)
        self._update_selected_preview()

    def _refresh_categories(self) -> None:
        current = str(self.category_filter.currentData() or "")
        self.category_filter.blockSignals(True)
        self.category_filter.clear()
        self.category_filter.addItem("카테고리 전체", "")
        for name in self.category_store.names():
            self.category_filter.addItem(f"{name} ({len(self.category_store.keys(name))})", name)
        index = self.category_filter.findData(current)
        self.category_filter.setCurrentIndex(index if index >= 0 else 0)
        self.category_filter.blockSignals(False)
        self.remove_category.setEnabled(bool(self.category_filter.currentData()))

    def _filter(self) -> None:
        category = str(self.category_filter.currentData() or "").strip()
        self.proxy.set_filters(
            query=self.search.text(),
            favorites_only=False,
            allowed_character_keys=self.category_store.keys(category) if category else None,
        )
        self.remove_category.setEnabled(bool(category))

    def _assign_category(self) -> None:
        keys = self._ordered_selected_keys()
        if not keys:
            QMessageBox.information(self, "인형 카테고리", "먼저 카테고리에 넣을 인형을 선택하세요.")
            return
        dialog = DollCategoryAssignDialog(self.category_store, count=len(keys), parent=self)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        name = dialog.result_name
        try:
            self.category_store.assign(name, keys)
        except Exception as exc:
            show_error(self, "인형 카테고리 저장 실패", exc)
            return
        self._refresh_categories()
        self._filter()
        self.status.setText(f"선택 {len(keys)}명을 '{str(name).strip()}' 카테고리에 추가했습니다.")

    def _remove_from_category(self) -> None:
        keys = self._selected_keys()
        category = str(self.category_filter.currentData() or "").strip()
        if not keys or not category:
            return
        try:
            self.category_store.remove(category, keys)
        except Exception as exc:
            show_error(self, "인형 카테고리 저장 실패", exc)
            return
        self._refresh_categories()
        self._filter()

    def _selected_keys(self) -> list[str]:
        selected: list[str] = []
        seen: set[str] = set()
        for index in self.view.selectionModel().selectedIndexes():
            entry = index.data(ENTRY_ROLE) or {}
            key = str(entry.get("character_key") or "")
            if key and key not in seen:
                seen.add(key)
                selected.append(key)
        return selected

    def _ordered_selected_keys(self) -> list[str]:
        return self.priority_store.global_order(self._selected_keys())

    def _edit_priority_order(self) -> None:
        keys = self._selected_keys()
        if len(keys) < 2:
            QMessageBox.information(self, "선택 배치 우선순위", "인형을 2명 이상 선택하세요.")
            return
        entries = [
            {
                "character_key": key,
                "name": str(self._entry_for_key(key).get("name") or key),
                "subtitle": str(self._entry_for_key(key).get("element_label") or ""),
                "portrait_path": str(self._entry_for_key(key).get("portrait_path") or ""),
            }
            for key in keys
        ]
        dialog = RemoldingAllocationPriorityDialog(
            entries,
            self.priority_store.global_order(keys),
            self,
            title="선택 인형 리몰딩 배치 우선순위",
            reset_order=keys,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            self.priority_store.update_global_subset(dialog.ordered_keys())
        except Exception as exc:
            show_error(self, "배치 우선순위 저장 실패", exc)
            return
        self._clear_result()
        self._update_selected_preview()
        ordered = self._ordered_selected_keys()
        first = str(self._entry_for_key(ordered[0]).get("name") or ordered[0]) if ordered else "—"
        self.status.setText(f"선택 {len(ordered)}명 · 현재 1순위 {first} · 계산 시 이 순서를 반영합니다.")

    def _selection_changed(self, _selected=None, _deselected=None) -> None:
        self._clear_result()
        keys = self._selected_keys()
        self.priority_btn.setEnabled(not self._job_active and len(keys) >= 2)
        if keys:
            ordered = self.priority_store.global_order(keys)
            first = str(self._entry_for_key(ordered[0]).get("name") or ordered[0]) if ordered else "—"
            self.status.setText(f"선택 {len(keys)}명 · 1순위 {first} · 이 인형들만 중복 없이 자동 배치합니다.")
            self.status.setObjectName("AccentText")
        else:
            self.status.setText("계산할 캐릭터를 카드에서 선택하세요.")
            self.status.setObjectName("Muted")
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)
        self._update_selected_preview()

    def _entry_for_key(self, character_key: str) -> dict[str, Any]:
        return next(
            (entry for entry in self.entries if str(entry.get("character_key") or "") == str(character_key)),
            {},
        )

    def _update_selected_preview(self) -> None:
        keys = self._ordered_selected_keys()
        self.selected_preview.clear()
        if not keys:
            item = QListWidgetItem("선택 없음")
            item.setFlags(Qt.ItemFlag.NoItemFlags)
            self.selected_preview.addItem(item)
            return
        for key in keys:
            entry = self._entry_for_key(key)
            item = QListWidgetItem(str(entry.get("name") or key))
            item.setData(Qt.ItemDataRole.UserRole, str(entry.get("portrait_path") or ""))
            path = str(entry.get("portrait_path") or "")
            image = self.portraits.get(path) if path else None
            if image is not None and not image.isNull():
                pixmap = QPixmap.fromImage(image).scaled(
                    self.selected_preview.iconSize(),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                item.setIcon(QIcon(pixmap))
            elif path:
                self.portraits.request(path)
            self.selected_preview.addItem(item)

    def _selected_portrait_ready(self, path: str, _image) -> None:
        if any(
            str(self.selected_preview.item(row).data(Qt.ItemDataRole.UserRole) or "") == str(path)
            for row in range(self.selected_preview.count())
        ):
            self._update_selected_preview()

    def _clear_result(self) -> None:
        self.result = None
        self._result_token = None
        self.export.setEnabled(False)
        replace_table_model(self.table, None)
        self.detail.clear()

    def cancel_active_job(self) -> bool:
        if not super().cancel_active_job():
            return False
        self.cancel_btn.setEnabled(False)
        self.status.setText("취소 요청됨")
        return True

    def _set_selection_enabled(self, enabled: bool) -> None:
        for widget in (self.view, self.search, self.category_filter, self.assign_category,
                       self.remove_category, self.select_all, self.clear):
            widget.setEnabled(enabled)
        self.remove_category.setEnabled(enabled and bool(self.category_filter.currentData()))
        self.priority_btn.setEnabled(enabled and len(self._selected_keys()) >= 2)
        self.search_mode.setEnabled(enabled)

    def _calculate(self) -> None:
        if self._job_active:
            return
        keys = self._ordered_selected_keys()
        if not keys:
            QMessageBox.information(self, "선택 자동 배치", "한 명 이상 선택하세요.")
            return
        database = str(self.repo_path)
        request_token = self.repo.state_token()
        level = self.character_level_override
        mode = self.search_mode.currentData()
        self._clear_result()
        self._job_active = True
        self.calc.set_busy(True, "계산 중…")
        self.close_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self._set_selection_enabled(False)
        self.status.setText(f"{len(keys)}명 계산 중…")
        self.progress.setRange(0, 0)
        self.progress.show()
        try:
            self._job_handle = run_cancellable_progress_worker(
                self.pool,
                lambda progress, should_cancel: allocate_owned_remoldings(
                    database, keys, request_token, should_cancel,
                    character_level_override=level, character_priority_order=keys, search_mode=mode,
                    on_progress=lambda event: progress(json.dumps(event, ensure_ascii=False)),
                ),
                on_progress=self._job_progress,
                on_result=self._allocation_ready,
                on_error=self._job_error,
                on_finished=self._finish_job,
            )
        except Exception as exc:
            self._job_error(str(exc))
            self._finish_job()

    def _job_progress(self, raw):
        if self._job_handle is None or self._job_handle.cancelled:
            return
        try:
            detail, total, done = remolding_progress_state(json.loads(raw))
            self.status.setText(detail)
            self.progress.setRange(0, total)
            self.progress.setValue(done)
            self.progress.setFormat("현재 단계 %p%" if total else "단계 진행 중 · 전체 진행률 미산정")
        except (ValueError, TypeError, AttributeError):
            return

    def _job_error(self, error: str) -> None:
        if self._job_handle is not None and self._job_handle.cancelled:
            return
        self.status.setText("계산 실패")
        show_error(self, "배치 계산 실패", error)

    def _finish_job(self) -> None:
        if self._job_handle is not None and self._job_handle.cancelled:
            self._clear_result()
            self.status.setText("계산 취소")
        self._job_handle = None
        self._job_active = False
        self.progress.hide()
        self.calc.set_busy(False)
        self.close_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self._set_selection_enabled(True)

    def _allocation_ready(self, payload) -> None:
        if self._job_handle is None or self._job_handle.cancelled:
            return
        request_token, worker_start, worker_end, result = payload
        if not result_is_current(
            request_token,
            worker_start,
            worker_end,
            self.repo.state_token(),
        ):
            self.status.setText(
                "계산 중 보유 데이터가 변경되었습니다. 다시 계산하세요."
            )
            return
        self._result_token = request_token
        self._show_result(result)

    def _show_result(self, result: dict) -> None:
        self.result = result
        prepared: list[dict] = []
        for row_index, row in enumerate(result.get("rows", [])):
            phenomenon = row.get("phenomenon_status") or {}
            desired = phenomenon.get("desired") or {}
            target = row.get("target_status") or []
            piece_count = len(row.get("pieces") or [])
            missing = int(row.get("missing") or 0)
            score = float(row.get("score") or 0)
            name = str(
                (row.get("character") or {}).get("nameKR")
                or row.get("character_key")
            )
            prepared.append(
                {
                    "row_index": row_index,
                    "name": name,
                    "priority": int(row.get("allocation_priority") or 0),
                    "priority_text": (
                        f"{int(row.get('allocation_priority'))}순위"
                        if row.get("allocation_priority")
                        else "—"
                    ),
                    "allocation": f"{piece_count}/{piece_count + missing}",
                    "score": score,
                    "score_text": f"{score:,.0f}",
                    "phenomenon": (
                        f"{phenomenon.get('desired_stage', '—')} "
                        f"{'미확인' if not phenomenon.get('requirements_known', True) else '✓' if desired.get('active') else '미달'}"
                    ),
                    "target": f"{sum(1 for item in target if item.get('met'))}/{len(target)}",
                }
            )

        model = DataTableModel(
            prepared,
            [
                ("인형", "name"),
                ("우선", "priority_text"),
                ("배치", "allocation"),
                ("점수", "score_text"),
                ("현상", "phenomenon"),
                ("목표", "target"),
            ],
            self,
            sort_getters=["name", "priority", "allocation", "score", "phenomenon", "target"],
        )
        replace_table_model(self.table, model)
        configure_table_view(self.table, select_rows=True)
        self.status.setText(
            f"{result.get('characters', 0)}명 · "
            f"총점 {float(result.get('total_score') or 0):,.0f} · "
            f"미배치 슬롯 {int(result.get('missing_slots') or 0)} · "
            + ("최적해 확인" if result.get("solver", {}).get("optimal") else "최적해 미보장")
            + " · 행을 더블클릭하면 자세히 볼 수 있습니다."
        )
        self.export.setEnabled(True)
        if model.rowCount():
            self.table.selectRow(0)
            self._show_detail(model.index(0, 0))

    def _result_row(self, index) -> dict | None:
        if not self.result or not index.isValid():
            return None
        payload = self.table.model().index(index.row(), 0).data(TABLE_ROW_ROLE) or {}
        row_index = payload.get("row_index")
        rows = self.result.get("rows") or []
        if row_index is None or int(row_index) >= len(rows):
            return None
        return rows[int(row_index)]

    def _show_detail(self, index) -> None:
        row = self._result_row(index)
        if row is None:
            return

        factors = reference.remolding_rules().get("factor_names", {})
        options = reference.remolding_options()
        lines = [
            f"{(row.get('character') or {}).get('nameKR', '')} · "
            f"{float(row.get('score') or 0):,.0f}점",
            f"배치 {len(row.get('pieces') or [])}개 · "
            f"부족 {int(row.get('missing') or 0)}개",
            "",
        ]
        for index_value, piece in enumerate(row.get("pieces") or [], 1):
            attributes: list[str] = []
            for slot in piece.get("slots") or []:
                meta = options.get(str(slot.get("option_key") or ""), {})
                name = meta.get("nameKR") or slot.get("name") or "옵션"
                level = int(
                    slot.get("level_contribution") or slot.get("variant") or 0
                )
                attributes.append(str(name) + (f" +{level}" if level else ""))
            factor = piece.get("primary_factor")
            lines.append(
                f"{index_value}. {factors.get(factor, factor)} · "
                f"{' / '.join(attributes)}"
            )
        self.detail.setText("\n".join(lines))

    def _open_detail(self, index) -> None:
        row = self._result_row(index)
        if row is None:
            return
        factors = reference.remolding_rules().get("factor_names", {})
        name = str(
            (row.get("character") or {}).get("nameKR")
            or row.get("character_key")
            or "배치 결과"
        )
        dialog = ResultDialog(f"{name} · 리몰딩 결과", self)
        dialog.add_title(name)
        dialog.add_remolding_result(row, factors, reference.remolding_options())
        dialog.add_stats_comparison(
            phenomenon_status=row.get("phenomenon_status"),
            aggregate_levels=row.get("aggregate_levels"),
            target_status=row.get("target_status"),
            factor_names=factors,
        )
        dialog.exec()

    def _export(self) -> None:
        if not self.result:
            return
        path, _filter = QFileDialog.getSaveFileName(
            self,
            "선택 캐릭터 리몰딩 결과 저장",
            "gfl2-remolding-selected-allocation.json",
            "JSON (*.json)",
        )
        if path:
            if self._result_token != self.repo.state_token():
                self._clear_result()
                self.status.setText("보유 데이터 변경 · 다시 계산하세요.")
                return
            try:
                write_allocation_archive(path, self.result)
            except (OSError, ValueError, TypeError) as exc:
                show_error(self, '배치 결과 저장 실패', exc)
