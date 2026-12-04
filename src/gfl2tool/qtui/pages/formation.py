from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer, QSize
from PySide6.QtWidgets import (
    QApplication,
    QDialogButtonBox,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QMenu,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QSplitter,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ... import reference
from ...repository import Repository
from ...services.formations import FormationService
from ...services.dolls import DollCharacterResolver
from ...services.doll_skill_cycles import DollSkillCycleStore
from ...services.formation_preferences import FormationMemberPreferenceStore, FormationSkillCycleAdapter
from ...services.formation_cycle_overlay import FormationCycleOverlayStateStore
from ...services.formation_share import (
    decode_formation_share,
    decode_skill_cycle_share,
    encode_formation_share,
    encode_skill_cycle_share,
    share_code_kind,
)
from ...services.remolding_allocation_priority import RemoldingAllocationPriorityStore
from ...services.remote_assets import site_asset_cache_path
from ...services.remolding_recommendation import RemoldingRecommendationService
from ..data import OwnedDollCatalog, remolding_meta
from ..app_settings import AppSettings
from ...services.inventory_presentation import formation_doll_name
from ..dialogs.doll_picker import DollPickerDialog
from ..dialogs.doll_image_picker import DollImagePickerDialog
from ..dialogs.doll_skill_cycles import DollSkillCycleDialog
from ..dialogs.formation import GameFormationImportDialog, show_saved_formation
from ..dialogs.formation_skill_cycle_order import FormationSkillCycleOrderDialog
from ..dialogs.share_code import prompt_share_code
from ..dialogs.formation_optimize import (FormationOptimizeDialog, _member_remolding_result,
    formation_priority_entries, open_integrated_recommendation)
from ..dialogs.remolding_profiles import TargetProfileDialog
from ..formation_widgets import MemberArtwork, MemberCard, RemoldingPieceSummaryWidget, FormationRosterRow
from ..formation_skill_overlay import FormationSkillCycleOverlayWindow
from ..images import PortraitLoader
from ..widgets import ResultDialog, page_layout, show_error
from .base import DeferredRefreshPage


class FormationPage(DeferredRefreshPage):
    def __init__(
        self,
        repo: Repository,
        catalog: OwnedDollCatalog,
        portraits: PortraitLoader,
        parent=None,
    ):
        super().__init__(parent)
        self.repo = repo
        self.catalog = catalog
        self.portraits = portraits
        self.svc = FormationService(repo)
        self.member_preferences = FormationMemberPreferenceStore(repo.path.parent)
        self.allocation_priorities = RemoldingAllocationPriorityStore(repo.path.parent)
        self.cycle_overlay_states = FormationCycleOverlayStateStore(repo.path.parent)
        self.global_skill_cycles = DollSkillCycleStore(repo.path.parent)
        self._skill_cycle_overlay: FormationSkillCycleOverlayWindow | None = None
        self.plan_id: int | None = None
        self._refresh_token = None
        self._applied_calculation_level = 60

        root = page_layout(self, "제대 편성")
        self._build_toolbar(root)
        self._build_content(root)
        self._connect_signals()

    def _build_toolbar(self, root) -> None:
        toolbar = QHBoxLayout()
        self.new = QPushButton("새 제대")
        self.rename = QPushButton("이름 변경")
        self.import_game = QPushButton("게임 제대 가져오기")
        self.captured_game = QPushButton("저장 장비·전술")
        self.captured_game.setToolTip("계획을 가져올 때 보존한 원본 장비 및 전술을 조회합니다.")
        self.edit_loadouts = QPushButton("장비 편집·최적화", self)
        self.edit_loadouts.hide()
        self.edit_loadouts.setObjectName("AccentButton")
        self.edit_loadouts.setToolTip("공용키·무기·부착물 최종 능력치 최적화 및 장착 계획 편집")
        self.delete = QPushButton("삭제")
        self.delete.setObjectName("DangerButton")
        self.optimize = QPushButton("리몰딩 자동배치")
        self.optimize.setObjectName("AccentButton")
        self.integrated = QPushButton("통합 추천", self)
        self.integrated.hide()
        self.integrated.setToolTip("장비 기여량 기준 부착물·공용키 및 리몰딩 추천. 최종 능력치 최대화와 별개")
        self.skill_cycle_order = QPushButton("스킬 사이클 순서")
        self.skill_cycle_order.setToolTip("스킬사이클 오버레이에서 위에서부터 표시할 인형 순서를 지정합니다.")
        self.skill_cycle_overlay = QPushButton("스킬 사이클 오버레이")
        self.skill_cycle_overlay.setToolTip("지정한 사용 순서대로 현재 제대의 T1~T7 스킬 사이클을 컴팩트하게 띄웁니다.")
        self.share_code = QPushButton("공유 코드")
        self.share_code.setToolTip("스킬 사이클 또는 제대 편성을 공유 코드로 복사하거나, 받은 코드를 불러옵니다.")
        share_menu = QMenu(self.share_code)
        self.share_cycle_action = share_menu.addAction("스킬 사이클 코드 복사")
        self.share_formation_action = share_menu.addAction("제대 코드 복사")
        share_menu.addSeparator()
        self.import_share_action = share_menu.addAction("공유 코드 불러오기")
        self.share_cycle_action.triggered.connect(self._copy_skill_cycle_share_code)
        self.share_formation_action.triggered.connect(self._copy_formation_share_code)
        self.import_share_action.triggered.connect(self._import_share_code)
        self.share_code.setMenu(share_menu)

        for button in (self.new, self.import_game, self.share_code):
            toolbar.addWidget(button)
        self._add_action_menu(toolbar, "제대 관리", (self.rename, self.captured_game, self.delete))
        toolbar.addStretch(1)
        root.addLayout(toolbar)

        toolbar = QHBoxLayout()
        # 2.0.0: keep future equipment routes implemented but not exposed.
        toolbar.addWidget(self.optimize)
        self.integrated.setText("장비·리몰딩 추천")
        self._add_action_menu(toolbar, "스킬 사이클", (self.skill_cycle_order, self.skill_cycle_overlay))
        toolbar.addSpacing(12)
        toolbar.addWidget(QLabel("전역 계산 레벨"))
        self.calculation_level = QSpinBox()
        self.calculation_level.setRange(1, 60)
        self.calculation_level.setPrefix("Lv.")
        self.calculation_level.setValue(60)
        self.calculation_level.setMinimumWidth(110)
        self.calculation_level.setToolTip(
            "리몰딩 계산 레벨입니다. 인형별 설정이 우선합니다."
        )
        toolbar.addWidget(self.calculation_level)
        self.calculation_level_apply = QPushButton("적용")
        self.calculation_level_apply.setToolTip("전역 계산 레벨 변경을 확정합니다. 숫자만 바꿔서는 계산에 반영되지 않습니다.")
        self.calculation_level_apply.setEnabled(False)
        toolbar.addWidget(self.calculation_level_apply)
        toolbar.addStretch(1)
        root.addLayout(toolbar)

    def _add_action_menu(self, layout, title, buttons):
        tool = QToolButton(self)
        tool.setText(title)
        tool.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        menu = QMenu(tool)
        pairs = []
        for button in buttons:
            action = menu.addAction(button.text())
            action.triggered.connect(button.click)
            button.hide()
            pairs.append((action, button))
        def update_actions():
            for action, button in pairs:
                action.setEnabled(button.isEnabled())
        menu.aboutToShow.connect(update_actions)
        tool.setMenu(menu)
        layout.addWidget(tool)

    def _build_content(self, root) -> None:
        self.plans = QListWidget()
        self.plans.setMinimumHeight(180)
        self.plans.setSpacing(5)
        self.plans.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self.plans)

        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(0, 0, 0, 0)
        right_layout.setSpacing(8)

        heading_row = QHBoxLayout()
        heading = QLabel("제대 구성")
        heading.setObjectName("SectionTitle")
        heading_row.addWidget(heading)
        heading_row.addStretch(1)
        self.add_members = QPushButton("인형 추가")
        self.add_members.setObjectName("AccentButton")
        self.add_members.setToolTip("보유 인형 목록에서 남은 제대 자리만큼 한 번에 추가합니다. 최대 6명까지 편성할 수 있습니다.")
        heading_row.addWidget(self.add_members)
        right_layout.addLayout(heading_row)

        scroll = QScrollArea()
        scroll.setObjectName("FormationMemberScroll")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        body = QWidget()
        body.setObjectName("FormationMemberBody")
        cards = QVBoxLayout(body)
        cards.setContentsMargins(0, 0, 4, 0)
        cards.setSpacing(8)
        self.cards: list[MemberCard] = []
        for position in range(1, self.svc.MAX_MEMBERS + 1):
            card = MemberCard(position, self.portraits)
            card.clear.clicked.connect(
                lambda _checked=False, slot=position: self._clear_member(slot)
            )
            card.detailRequested.connect(self._member_detail)
            card.levelRequested.connect(self._edit_member_level)
            card.portraitRequested.connect(self._change_member_portrait)
            card.skillCycleRequested.connect(self._edit_member_skill_cycle)
            cards.addWidget(card)
            self.cards.append(card)
        cards.addStretch(1)
        scroll.setWidget(body)
        right_layout.addWidget(scroll, 1)

        splitter.addWidget(right)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 2)
        splitter.setSizes([185, 615])
        root.addWidget(splitter, 1)

    def _connect_signals(self) -> None:
        self.new.clicked.connect(self._create)
        self.rename.clicked.connect(self._rename)
        self.import_game.clicked.connect(self._import_game)
        self.captured_game.clicked.connect(self._show_captured_game)
        self.edit_loadouts.clicked.connect(self._edit_loadouts)
        self.delete.clicked.connect(self._delete)
        self.optimize.clicked.connect(self._optimize)
        self.integrated.clicked.connect(self._integrated_recommendation)
        self.skill_cycle_order.clicked.connect(self._edit_skill_cycle_order)
        self.skill_cycle_overlay.clicked.connect(self._show_skill_cycle_overlay)
        self.add_members.clicked.connect(self._add_members)
        self.calculation_level.valueChanged.connect(self._calculation_level_pending)
        self.calculation_level_apply.clicked.connect(self._apply_calculation_level)
        self.plans.currentItemChanged.connect(self._plan_selected)

    def invalidate_cache(self) -> None:
        self._refresh_token = None
        self.request_refresh()

    def apply_runtime_settings(self) -> None:
        self.request_refresh()

    def refresh(self) -> None:
        token = (self.repo.state_token(), AppSettings().developer_mode())
        if token == self._refresh_token and self.plan_id is not None:
            return

        # Load first and only commit the revision after a successful refresh.
        # A transient DB/service error must not poison the cache and suppress
        # the next retry with the same repository state token.
        rows = list(self.svc.list())
        previous = self.plan_id
        doll_info = self._doll_info()
        prepared = [(row, self.svc.get(int(row["id"]))) for row in rows]
        self.plans.blockSignals(True)
        try:
            self.plans.clear()
            selected = None
            for index, (row, plan) in enumerate(prepared, 1):
                pid = int(row['id'])
                item = QListWidgetItem()
                item.setData(Qt.ItemDataRole.UserRole, pid)
                item.setText(f"{row['name']} · {row.get('member_count', 0)}/6")
                widget = FormationRosterRow(index, plan, doll_info, self.portraits, self.plans)
                item.setSizeHint(QSize(widget.minimumSizeHint().width(), max(140, widget.sizeHint().height())))
                self.plans.addItem(item)
                self.plans.setItemWidget(item, widget)
                if pid == previous:
                    selected = item
            if self.plans.count():
                self.plans.setCurrentItem(selected or self.plans.item(0))
        finally:
            self.plans.blockSignals(False)
        self._plan_selected(self.plans.currentItem(), None)
        self._refresh_token = token

    def _plan_selected(self, current, _previous) -> None:
        for item in (self.plans.item(i) for i in range(self.plans.count())):
            widget = self.plans.itemWidget(item)
            if widget is not None:
                widget.set_selected(item == current)
        self.plan_id = (
            int(current.data(Qt.ItemDataRole.UserRole))
            if current is not None
            else None
        )
        plan = self.svc.get(self.plan_id) if self.plan_id else None
        self._render_members(plan)

    def _update_formation_actions(self, plan: dict | None = None) -> None:
        if not hasattr(self, "add_members"):
            return
        if self.plan_id is None:
            self.captured_game.setEnabled(False)
            self.edit_loadouts.setEnabled(False)
            self.add_members.setEnabled(False)
            self.optimize.setEnabled(False)
            self.integrated.setEnabled(False)
            self.rename.setEnabled(False)
            self.delete.setEnabled(False)
            self.skill_cycle_order.setEnabled(False)
            self.skill_cycle_overlay.setEnabled(False)
            self.share_cycle_action.setEnabled(False)
            self.share_formation_action.setEnabled(False)
            return
        if plan is None:
            try:
                plan = self.svc.get(self.plan_id)
            except Exception:
                plan = None
        self.captured_game.setEnabled(self.svc.captured_formation(self.plan_id) is not None)
        count = len((plan or {}).get("members", []))
        self.edit_loadouts.setEnabled(count > 0)
        self.add_members.setEnabled(count < self.svc.MAX_MEMBERS)
        self.optimize.setEnabled(count > 0)
        self.integrated.setEnabled(count > 0)
        self.rename.setEnabled(plan is not None)
        self.delete.setEnabled(plan is not None)
        self.skill_cycle_order.setEnabled(count > 0)
        self.skill_cycle_overlay.setEnabled(count > 0)
        self.share_cycle_action.setEnabled(count > 0)
        self.share_formation_action.setEnabled(count > 0)

    def _global_level_override(self) -> int:
        return max(1, min(60, int(self._applied_calculation_level)))

    def _calculation_level_pending(self) -> None:
        pending = max(1, min(60, int(self.calculation_level.value())))
        self.calculation_level_apply.setEnabled(pending != self._global_level_override())

    def _apply_calculation_level(self) -> None:
        self._applied_calculation_level = max(1, min(60, int(self.calculation_level.value())))
        self.calculation_level_apply.setEnabled(False)
        if self.plan_id:
            self._render_members(self.svc.get(self.plan_id))

    def _level_context_for_doll(self, doll_id: int) -> tuple[str, int, int, str] | None:
        resolver = DollCharacterResolver(self.repo)
        key = resolver.character_key_for_doll(int(doll_id))
        if not key:
            return None
        actual = resolver.owned_character_level_for_key(key)
        individual = resolver.character_level_override_for_key(key)
        global_level = self._global_level_override()
        resolved = resolver.calculation_level_for_key(key, global_level)
        source = "개별" if individual is not None else "전역"
        return key, actual, resolved, source

    def _member_level_text(self, member: dict) -> str:
        context = self._level_context_for_doll(int(member.get("doll_id") or 0))
        if context is None:
            return "계산 레벨 · 정보 없음"
        _key, actual, resolved, source = context
        return f"인형 Lv.{actual} · 리몰딩 계산 Lv.{resolved} ({source})"

    def _edit_member_level(self, position: int) -> None:
        if not self.plan_id:
            return
        plan = self.svc.get(self.plan_id)
        member = self._member_at(plan, position)
        if not member:
            return
        context = self._level_context_for_doll(int(member.get("doll_id") or 0))
        if context is None:
            QMessageBox.information(self, "계산 레벨", "이 인형을 리몰딩 계산 기준과 연결하지 못했습니다.")
            return
        key, actual, _resolved, _source = context
        resolver = DollCharacterResolver(self.repo)
        current = resolver.character_level_override_for_key(key) or 0
        value, accepted = QInputDialog.getInt(
            self,
            "인형별 계산 레벨",
            f"{formation_doll_name(member.get('doll_name'), member.get('doll_id'), AppSettings().developer_mode())}의 개별 계산 레벨을 지정하세요.\n"
            f"현재 인형 레벨: Lv.{actual} (계산값과 별개)\n0 = 전역 계산 레벨 Lv.{self._global_level_override()} 사용",
            current,
            0,
            60,
            1,
        )
        if not accepted:
            return
        try:
            RemoldingRecommendationService(self.repo).set_character_level_override(
                key, value if value > 0 else None
            )
        except Exception as exc:
            show_error(self, "계산 레벨 저장 실패", exc)
            return
        self._refresh_token = None
        self.request_refresh()

    def _doll_info(self) -> dict[int, dict]:
        return {
            int(entry["doll_id"]): dict(entry)
            for entry in self.catalog.entries_with_portraits()
        }

    def _member_piece_summary(self, member: dict) -> dict:
        doll_id = int(member.get("doll_id") or 0)
        resolver = self.catalog.resolver
        key = resolver.character_key_for_doll(doll_id)
        if not key:
            return {"groups": [], "required": 0, "assigned": 0, "missing": 0, "reference_unavailable": True}
        pieces: list[dict] = []
        uids = list(member.get("remolding_uids") or [])
        for row in self.repo.remoldings_by_uids(uids):
            meta = remolding_meta(row)
            pieces.append({
                "uid": str(row.get("uid") or ""),
                "remolding_id": int(row.get("remolding_id") or 0),
                "slots": list(meta.get("slots") or []),
                "primary_factor": meta.get("primary_factor"),
            })
        try:
            summary = resolver.recommendation.equipped_piece_display(key, pieces)
        except ValueError:
            return {"groups": [], "required": 0, "assigned": 0, "missing": 0, "reference_unavailable": True}
        unresolved = len(uids) - len(pieces)
        if unresolved > 0:
            summary["unresolved"] = unresolved
            # Missing inventory rows have no confirmed family. Do not label
            # any potentially affected required slot as definitely empty.
            for group in summary["groups"]:
                for piece in group["pieces"]:
                    if piece.get("missing"):
                        piece["unknown"] = True
        return summary

    def _program_doll_meta(self, doll_entry: dict, doll_id: int) -> dict:
        raw = doll_entry.get("program_meta") if isinstance(doll_entry.get("program_meta"), dict) else None
        return dict(raw or reference.program_dolls().get(int(doll_id), {}) or {})

    def _asset_options(self, doll_entry: dict, doll_id: int, *, kind: str) -> list[tuple[str, str, Path]]:
        meta = self._program_doll_meta(doll_entry, doll_id)
        assets = meta.get("assets") if isinstance(meta.get("assets"), dict) else {}
        relatives: list[tuple[str, str]] = []
        if kind == "artwork":
            fullbody = str(assets.get("fullbody") or "").strip()
            if fullbody:
                relatives.append(("기본 전신", fullbody))
            for index, value in enumerate(assets.get("skins") or [], 1):
                relative = str(value or "").strip()
                if relative:
                    relatives.append((f"스킨 {index}", relative))
        else:
            values = [str(value or "").strip() for value in assets.get("portrait_variants") or []]
            if not any(values):
                values = [str(assets.get("portrait") or "").strip()]
            for index, relative in enumerate((value for value in values if value), 1):
                label = "기본 초상화" if index == 1 else f"초상화 {index}"
                relatives.append((label, relative))
        out: list[tuple[str, str, Path]] = []
        seen: set[str] = set()
        for label, relative in relatives:
            clean = relative.replace("\\", "/").lstrip("/")
            if not clean or clean in seen:
                continue
            path = site_asset_cache_path(self.repo.path.parent, clean)
            if path is None:
                continue
            seen.add(clean)
            out.append((label, clean, path))
        return out

    def _selected_asset_path(self, doll_entry: dict, member: dict, position: int, *, kind: str) -> Path | None:
        doll_id = int(member.get("doll_id") or 0)
        pref = self.member_preferences.member(int(self.plan_id or 0), position, doll_id) if self.plan_id else {}
        key = "artwork" if kind == "artwork" else "portrait"
        preferred = str(pref.get(key) or "").strip()
        options = self._asset_options(doll_entry, doll_id, kind=kind)
        for _label, relative, path in options:
            if preferred and relative == preferred:
                return path
        if options:
            return options[0][2]
        fallback_key = "portrait_path"
        fallback = doll_entry.get(fallback_key)
        return Path(str(fallback)) if fallback else None

    def _pick_member_asset(self, position: int, *, kind: str, parent=None) -> bool:
        if not self.plan_id:
            return False
        plan = self.svc.get(self.plan_id)
        member = self._member_at(plan, position)
        if not member:
            return False
        doll_id = int(member.get("doll_id") or 0)
        doll_entry = self._doll_info().get(doll_id, {})
        options = self._asset_options(doll_entry, doll_id, kind=kind)
        if not options:
            QMessageBox.information(self, "이미지 변경", "이 인형에 사용할 동기화 이미지 변형이 없습니다.")
            return False
        current = self._selected_asset_path(doll_entry, member, position, kind=kind)
        dialog = DollImagePickerDialog(
            self.portraits,
            [(label, path) for label, _relative, path in options],
            title="전신 · 스킨 이미지 변경" if kind == "artwork" else "초상화 변경",
            current=current,
            parent=parent or self,
        )
        if dialog.exec() != dialog.DialogCode.Accepted or dialog.result_path is None:
            return False
        selected_relative = next((relative for _label, relative, path in options if str(path) == str(dialog.result_path)), "")
        if not selected_relative:
            return False
        self.member_preferences.update_member(
            self.plan_id, position, doll_id, **({"artwork": selected_relative} if kind == "artwork" else {"portrait": selected_relative})
        )
        self._render_members(self.svc.get(self.plan_id))
        return True

    def _change_member_portrait(self, position: int) -> None:
        self._pick_member_asset(position, kind="portrait")

    def _edit_member_skill_cycle(self, position: int) -> None:
        if not self.plan_id:
            return
        plan = self.svc.get(self.plan_id)
        member = self._member_at(plan, position)
        if not member:
            return
        doll_id = int(member.get("doll_id") or 0)
        name = formation_doll_name(self._doll_info().get(doll_id, {}).get("name") or member.get("doll_name"), doll_id, AppSettings().developer_mode())
        adapter = FormationSkillCycleAdapter(
            self.member_preferences, self.plan_id, position, doll_id
        )
        dialog = DollSkillCycleDialog(
            adapter,
            doll_id=doll_id,
            doll_name=f"{name} · 이 제대 전용",
            parent=self,
            sync_from_label="일반 사이클 불러오기",
            sync_from=lambda: self.global_skill_cycles.actions_for(doll_id),
            sync_to_label="일반 사이클에 저장",
            sync_to=lambda actions: self.global_skill_cycles.set_actions(doll_id, actions),
        )
        dialog.setToolTip(
            "이 제대 슬롯의 사이클과 보유 현황의 일반 사이클은 기본적으로 별도 저장됩니다. "
            "필요할 때만 아래 동기화 버튼으로 값을 복사하세요."
        )
        dialog.exec()

    def _render_members(self, plan: dict | None) -> None:
        members = {
            int(member["position"]): member
            for member in (plan or {}).get("members", [])
        }
        doll_info = self._doll_info()
        for card in self.cards:
            member = members.get(card.position)
            info = doll_info.get(int(member["doll_id"]), {}) if member else {}
            piece_summary = self._member_piece_summary(member) if member else None
            portrait_path = self._selected_asset_path(info, member, card.position, kind="portrait") if member else None
            card.set_member(
                member,
                str(info.get("name") or ""),
                portrait_path,
                piece_summary=piece_summary,
                level_text=self._member_level_text(member) if member else "",
            )
        self._update_formation_actions(plan)

    def _member_at(self, plan: dict, position: int) -> dict | None:
        return next(
            (
                member
                for member in plan.get("members", [])
                if int(member.get("position") or 0) == int(position)
            ),
            None,
        )

    def _member_overview(self, doll_entry: dict, visual: dict, member: dict, position: int, detail_dialog=None) -> QFrame:
        overview = QFrame()
        overview.setObjectName("Panel")
        overview_layout = QHBoxLayout(overview)
        overview_layout.setContentsMargins(10, 10, 10, 10)
        overview_layout.setSpacing(12)
        artwork = MemberArtwork(
            self.portraits,
            self._selected_asset_path(doll_entry, member, position, kind="artwork"),
            self._selected_asset_path(doll_entry, member, position, kind="portrait"),
            overview,
        )
        def change_artwork() -> None:
            if self._pick_member_asset(position, kind="artwork", parent=detail_dialog or self):
                if detail_dialog is not None:
                    detail_dialog.accept()
                    QTimer.singleShot(0, lambda: self._member_detail(position))
        artwork.changeRequested.connect(change_artwork)
        overview_layout.addWidget(artwork)

        summary_host = QFrame()
        summary_host.setObjectName("PanelAlt")
        summary_layout = QVBoxLayout(summary_host)
        summary_layout.setContentsMargins(14, 14, 14, 14)
        summary_layout.setSpacing(8)

        summary_heading = QHBoxLayout()
        summary_title = QLabel("장착 리몰딩")
        summary_title.setObjectName("SectionTitle")
        summary_heading.addWidget(summary_title)
        summary_heading.addStretch(1)
        summary_layout.addLayout(summary_heading)

        phenomenon = dict(visual.get("phenomenon_status") or {})
        desired = dict(phenomenon.get("desired") or {})
        targets = list(visual.get("target_status") or [])
        met_targets = sum(1 for row in targets if row.get("met"))
        stage_status = (
            "미확인" if not phenomenon.get("requirements_known", True)
            else "달성" if desired.get("active") else "미달"
        )
        quick = QLabel(
            f"현상 {phenomenon.get('desired_stage') or '—'} · "
            f"{stage_status} · "
            f"추천 목표 {met_targets}/{len(targets)} · "
            f"코어 Lv.{int(phenomenon.get('character_level', 60))}/60 (계산)"
        )
        quick.setObjectName(
            "SuccessText" if desired.get("active") else "WarningText"
        )
        quick.setWordWrap(True)
        summary_layout.addWidget(quick)

        piece_summary = RemoldingPieceSummaryWidget(columns=2)
        piece_summary.set_summary(dict(visual.get("piece_summary") or {}))
        summary_layout.addWidget(piece_summary, 1)

        overview_layout.addWidget(summary_host, 1)
        overview_layout.setStretch(0, 2)
        overview_layout.setStretch(1, 3)
        return overview

    def _edit_member_targets(
        self,
        dialog: ResultDialog,
        position: int,
        member: dict,
        visual: dict,
        name: str,
    ) -> None:
        editor = TargetProfileDialog(
            self.repo,
            str(visual.get("character_key") or ""),
            dialog,
            initial_targets=dict(visual.get("target_specs") or {}),
            save_global=False,
            title=f"{name}의 목표 스탯 편집",
        )
        if not editor.exec() or editor.result_targets is None:
            return
        try:
            self.svc.set_member(
                self.plan_id,
                position,
                int(member["doll_id"]),
                remolding_uids=list(member.get("remolding_uids") or []),
                remolding_targets=dict(editor.result_targets),
            )
        except Exception as exc:
            show_error(dialog, "목표 스탯 저장 실패", exc)
            return

        dialog.accept()
        self._refresh_token = None
        self.request_refresh()
        QTimer.singleShot(0, lambda: self._member_detail(position))

    def _member_detail(self, position: int) -> None:
        if not self.plan_id:
            return
        plan = self.svc.get(self.plan_id)
        member = self._member_at(plan, position)
        if not member:
            return

        visual = _member_remolding_result(
            self.repo,
            int(member["doll_id"]),
            list(member.get("remolding_uids") or []),
            dict(member.get("remolding_targets") or {}),
            global_level_override=self._global_level_override(),
        )
        if not visual:
            QMessageBox.information(
                self,
                "리몰딩 결과",
                "이 인형의 리몰딩 추천 기준을 연결하지 못했습니다.",
            )
            return

        factors = reference.remolding_rules().get("factor_names", {})
        name = formation_doll_name((visual.get("character") or {}).get("nameKR") or member.get("doll_name"),
                                   member.get("doll_id"), AppSettings().developer_mode())
        doll_entry = self._doll_info().get(int(member["doll_id"]), {})

        dialog = ResultDialog(f"{name} · 장착 결과", self)
        header = QFrame()
        header.setObjectName("PanelAlt")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(14, 10, 14, 10)
        title_host = QVBoxLayout()
        title_label = QLabel(name)
        title_label.setObjectName("PageTitle")
        title_host.addWidget(title_label)
        subtitle = QLabel(f"제대 슬롯 {position}")
        subtitle.setObjectName("Muted")
        title_host.addWidget(subtitle)
        header_layout.addLayout(title_host, 1)

        level_context = self._level_context_for_doll(int(member.get("doll_id") or 0))
        if level_context is not None:
            character_key, actual_level, _resolved_level, _source = level_context
            current_override = DollCharacterResolver(self.repo).character_level_override_for_key(character_key)
            header_layout.addWidget(QLabel(f"인형 Lv.{actual_level} · 계산 Lv."))
            individual_level = QSpinBox()
            individual_level.setRange(0, 60)
            individual_level.setSpecialValueText("전역")
            individual_level.setValue(int(current_override or 0))
            individual_level.setToolTip(
                f"0(전역) = 현재 전역 Lv.{self._global_level_override()} 사용 · 1~60 = 이 인형만 개별 적용"
            )
            header_layout.addWidget(individual_level)
            apply_individual = QPushButton("적용")
            header_layout.addWidget(apply_individual)

            def apply_detail_level() -> None:
                try:
                    value = int(individual_level.value())
                    RemoldingRecommendationService(self.repo).set_character_level_override(
                        character_key, value if value > 0 else None
                    )
                except Exception as exc:
                    show_error(dialog, "계산 레벨 저장 실패", exc)
                    return
                dialog.accept()
                self._refresh_token = None
                self.request_refresh()
                QTimer.singleShot(0, lambda: self._member_detail(position))

            apply_individual.clicked.connect(apply_detail_level)

        dialog.host.addWidget(header)
        dialog.host.addWidget(self._member_overview(doll_entry, visual, member, position, dialog))
        dialog.add_remolding_result(visual, factors, reference.remolding_options())
        dialog.add_stats_comparison(
            phenomenon_status=visual.get("phenomenon_status"),
            aggregate_levels=visual.get("aggregate_levels"),
            target_status=visual.get("target_status"),
            factor_names=factors,
        )

        edit_targets = QPushButton("목표 스탯 편집")
        edit_targets.setObjectName("AccentButton")
        dialog.button_box.addButton(
            edit_targets,
            QDialogButtonBox.ButtonRole.ActionRole,
        )
        edit_targets.clicked.connect(
            lambda: self._edit_member_targets(dialog, position, member, visual, name)
        )
        dialog.exec()

    def _create(self) -> None:
        name, accepted = QInputDialog.getText(self, "새 제대", "제대 이름")
        if not accepted or not name.strip():
            return
        try:
            self.plan_id = self.svc.create(name.strip())
        except Exception as exc:
            show_error(self, "생성 실패", exc)
            return
        self._refresh_token = None
        # A new formation immediately opens the owned-doll roster so users can
        # build the squad in one step instead of creating six empty slot cards.
        self._add_members()
        self.request_refresh()

    def _rename(self) -> None:
        if not self.plan_id:
            return
        plan = self.svc.get(self.plan_id)
        name, accepted = QInputDialog.getText(
            self,
            "제대 이름 변경",
            "새 이름",
            text=str(plan.get("name") or ""),
        )
        if not accepted or not name.strip():
            return
        try:
            self.svc.rename(self.plan_id, name.strip())
        except Exception as exc:
            show_error(self, "이름 변경 실패", exc)
            return
        self._refresh_token = None
        self.request_refresh()

    def _import_game(self) -> None:
        try:
            dialog = GameFormationImportDialog(self.repo, self)
        except Exception as exc:
            show_error(self, '게임 제대 조회 실패', str(exc))
            return
        if not dialog.exec() or dialog.imported_plan_id is None:
            return
        self.plan_id = int(dialog.imported_plan_id)
        self._refresh_token = None
        self.request_refresh()

    def _edit_loadouts(self) -> None:
        if self.plan_id is None:
            return
        from ..dialogs.formation_loadouts import FormationLoadoutDialog
        try:
            if FormationLoadoutDialog(self.repo, self.plan_id, self).exec():
                self._refresh_token = None
                self.request_refresh()
        except Exception as exc:
            show_error(self, '장비 편집 실패', str(exc))

    def _show_captured_game(self) -> None:
        if self.plan_id is None:
            return
        try:
            observation = self.svc.captured_formation(self.plan_id)
            if observation is not None:
                show_saved_formation(observation, self)
        except Exception as exc:
            show_error(self, '저장 장비·전술 조회 실패', str(exc))

    def _delete(self) -> None:
        if not self.plan_id:
            return
        answer = QMessageBox.question(
            self,
            "제대 삭제",
            "선택한 제대 계획을 삭제할까요?",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        deleted_plan_id = int(self.plan_id)
        try:
            self.svc.delete(deleted_plan_id)
            self.allocation_priorities.clear_formation(deleted_plan_id)
            self.cycle_overlay_states.clear_plan(deleted_plan_id)
        except Exception as exc:
            show_error(self, "제대 삭제 실패", exc)
            return
        self.plan_id = None
        self._refresh_token = None
        self.request_refresh()

    def _add_members(self) -> None:
        if not self.plan_id:
            return
        try:
            plan = self.svc.get(self.plan_id)
        except Exception as exc:
            show_error(self, "제대 불러오기 실패", exc)
            return
        existing_ids = {
            int(member.get("doll_id") or 0)
            for member in plan.get("members", [])
            if int(member.get("doll_id") or 0) > 0
        }
        remaining = self.svc.MAX_MEMBERS - len(plan.get("members", []))
        if remaining <= 0:
            QMessageBox.information(self, "인형 추가", "이 제대에는 이미 6명이 편성되어 있습니다.")
            return
        dialog = DollPickerDialog(
            self.repo,
            self.catalog,
            self.portraits,
            parent=self,
            multi_select=True,
            excluded_ids=existing_ids,
            max_selection=remaining,
        )
        if dialog.exec() != dialog.DialogCode.Accepted or not dialog.result_ids:
            return
        # result_entries follows the roster presentation order, which is more
        # intuitive for slot assignment than sorting numeric doll IDs.
        ordered_ids = [
            int(entry.get("doll_id") or 0)
            for entry in dialog.result_entries
            if int(entry.get("doll_id") or 0) > 0
        ]
        if not ordered_ids:
            ordered_ids = [int(value) for value in dialog.result_ids]
        try:
            self.svc.add_members(self.plan_id, ordered_ids)
        except Exception as exc:
            show_error(self, "인형 추가 실패", exc)
            return
        self._refresh_token = None
        self.request_refresh()

    def _clear_member(self, position: int) -> None:
        if not self.plan_id:
            return
        answer = QMessageBox.question(
            self,
            "슬롯 비우기",
            f"제대 슬롯 {position}의 인형을 비울까요?",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        try:
            self.svc.remove_member(self.plan_id, position)
            self.member_preferences.clear_member(self.plan_id, position)
        except Exception as exc:
            show_error(self, "슬롯 비우기 실패", exc)
            return
        self._refresh_token = None
        self.request_refresh()

    def _skill_cycle_member_rows(self, plan: dict) -> list[dict]:
        doll_info = self._doll_info()
        rows: list[dict] = []
        for member in sorted(plan.get("members", []), key=lambda row: int(row.get("position") or 0)):
            position = int(member.get("position") or 0)
            doll_id = int(member.get("doll_id") or 0)
            info = doll_info.get(doll_id, {})
            rows.append({
                "position": position,
                "doll_id": doll_id,
                "name": formation_doll_name(info.get("name") or member.get("doll_name"), doll_id, AppSettings().developer_mode()),
                "element_type": str(info.get("element_type") or ""),
                "actions": list(self.member_preferences.skill_actions(self.plan_id, position, doll_id)),
            })
        return rows

    def _share_order_for_rows(self, rows: list[dict]) -> list[int]:
        if not self.plan_id:
            return []
        available = [int(row.get("doll_id") or 0) for row in rows]
        return self.cycle_overlay_states.order_for(self.plan_id, available)

    def _copy_skill_cycle_share_code(self) -> None:
        if not self.plan_id:
            return
        try:
            plan = self.svc.get(self.plan_id)
            rows = self._skill_cycle_member_rows(plan)
            code = encode_skill_cycle_share(rows)
        except Exception as exc:
            show_error(self, "스킬 사이클 공유", exc)
            return
        QApplication.clipboard().setText(code)
        QMessageBox.information(
            self,
            "스킬 사이클 공유",
            "스킬 사이클 공유 코드를 클립보드에 복사했습니다.\n"
            "인형 식별 정보와 제대 전용 스킬 사이클만 포함되며, 제대 슬롯·리몰딩·보유 현황은 포함되지 않습니다.",
        )

    def _copy_formation_share_code(self) -> None:
        if not self.plan_id:
            return
        try:
            plan = self.svc.get(self.plan_id)
            rows = self._skill_cycle_member_rows(plan)
            code = encode_formation_share(
                str(plan.get("name") or f"제대 {self.plan_id}"),
                rows,
                self._share_order_for_rows(rows),
            )
        except Exception as exc:
            show_error(self, "제대 공유", exc)
            return
        QApplication.clipboard().setText(code)
        QMessageBox.information(
            self,
            "제대 공유",
            "제대 공유 코드를 클립보드에 복사했습니다.\n"
            "편성 인형/슬롯, 제대 전용 스킬 사이클, 스킬 표시 순서만 포함됩니다.\n"
            "리몰딩 배치·목표, 레벨 설정, 보유 현황은 공유하지 않습니다.",
        )

    def _import_share_code(self) -> None:
        code = prompt_share_code(
            self,
            title="공유 코드 불러오기",
            placeholder="받은 GFL2T:// 공유 코드를 붙여넣으세요.",
        )
        if not code:
            return
        try:
            kind = share_code_kind(code)
            if kind == "skill-cycle":
                self._import_skill_cycle_share(code)
            elif kind == "formation":
                self._import_formation_share(code)
            else:
                raise ValueError("지원하지 않는 공유 코드 종류입니다.")
        except Exception as exc:
            show_error(self, "공유 코드 오류", exc)

    def _import_skill_cycle_share(self, code: str) -> None:
        if not self.plan_id:
            raise ValueError("스킬 사이클 코드를 적용할 제대를 먼저 선택하세요.")
        shared = decode_skill_cycle_share(code)
        plan = self.svc.get(self.plan_id)
        current_by_doll = {int(row.get("doll_id") or 0): row for row in plan.get("members", [])}
        updates: list[dict] = []
        missing: list[str] = []
        for member in shared.members:
            current = current_by_doll.get(member.doll_id)
            if current is None:
                missing.append(member.name or str(member.doll_id))
                continue
            updates.append({
                "position": int(current.get("position") or 0),
                "doll_id": member.doll_id,
                "actions": list(member.actions),
            })
        if not updates:
            raise ValueError("현재 제대에 공유 코드와 일치하는 인형이 없습니다.")
        self.member_preferences.set_plan_skill_actions(self.plan_id, updates)
        self._refresh_token = None
        self.request_refresh()
        message = f"현재 제대의 스킬 사이클 {len(updates)}명분을 적용했습니다."
        if missing:
            message += "\n현재 제대에 없어 건너뜀: " + ", ".join(missing)
        QMessageBox.information(self, "스킬 사이클 공유", message)

    def _import_formation_share(self, code: str) -> None:
        shared = decode_formation_share(code)
        plan_id = self.svc.create_shared(
            shared.name,
            [
                {"position": member.position, "doll_id": member.doll_id, "name": member.name}
                for member in shared.members
            ],
        )
        try:
            self.member_preferences.set_plan_skill_actions(
                plan_id,
                [
                    {
                        "position": member.position,
                        "doll_id": member.doll_id,
                        "actions": list(member.actions),
                    }
                    for member in shared.members
                ],
            )
            if shared.order:
                self.cycle_overlay_states.set_order(plan_id, shared.order)
        except Exception as exc:
            # A share import is one user action. Do not leave a half-imported plan
            # behind if one of the sidecar preference writes fails. Preserve any
            # rollback error as diagnostic context instead of hiding it.
            cleanup_errors: list[str] = []
            for label, cleanup in (
                ("스킬 사이클 설정", lambda: self.member_preferences.clear_plan(plan_id)),
                ("오버레이 순서 설정", lambda: self.cycle_overlay_states.clear_plan(plan_id)),
                ("생성된 제대", lambda: self.svc.delete(plan_id)),
            ):
                try:
                    cleanup()
                except Exception as cleanup_exc:
                    cleanup_errors.append(f"{label}: {cleanup_exc}")
            if cleanup_errors and hasattr(exc, "add_note"):
                exc.add_note("공유 제대 롤백 중 추가 오류: " + " / ".join(cleanup_errors))
            raise
        self.plan_id = plan_id
        self._refresh_token = None
        self.request_refresh()
        imported = self.svc.get(plan_id)
        QMessageBox.information(
            self,
            "제대 공유",
            f"'{imported.get('name') or shared.name}' 제대를 새로 만들었습니다.\n"
            f"편성 {len(shared.members)}명과 제대 전용 스킬 사이클을 불러왔습니다.",
        )

    def _edit_skill_cycle_order(self) -> None:
        if not self.plan_id:
            return
        try:
            plan = self.svc.get(self.plan_id)
            rows = self._skill_cycle_member_rows(plan)
        except Exception as exc:
            show_error(self, "스킬사이클 순서", exc)
            return
        if not rows:
            return
        available = [int(row.get("doll_id") or 0) for row in rows]
        dialog = FormationSkillCycleOrderDialog(
            rows,
            self.cycle_overlay_states.order_for(self.plan_id, available),
            self,
        )
        if dialog.exec() != dialog.DialogCode.Accepted:
            return
        try:
            self.cycle_overlay_states.set_order(self.plan_id, dialog.ordered_doll_ids())
        except Exception as exc:
            show_error(self, "스킬사이클 순서 저장 실패", exc)
            return
        if self._skill_cycle_overlay is not None:
            try:
                self._skill_cycle_overlay.close()
            except RuntimeError:
                pass
            self._skill_cycle_overlay = None

    def _show_skill_cycle_overlay(self) -> None:
        if not self.plan_id:
            return
        try:
            plan = self.svc.get(self.plan_id)
            rows = self._skill_cycle_member_rows(plan)
        except Exception as exc:
            show_error(self, "스킬사이클 오버레이", exc)
            return
        if not any(any(str(action or "").strip() for action in row.get("actions") or []) for row in rows):
            QMessageBox.information(
                self,
                "스킬사이클 오버레이",
                "현재 제대에 저장된 제대 전용 스킬 사이클이 없습니다.\n각 인형의 '스킬 사이클'에서 먼저 저장해 주세요.",
            )
            return
        available = [int(row.get("doll_id") or 0) for row in rows]
        ordered_ids = self.cycle_overlay_states.order_for(self.plan_id, available)
        rank = {doll_id: index for index, doll_id in enumerate(ordered_ids)}
        rows.sort(key=lambda row: (rank.get(int(row.get("doll_id") or 0), 999), int(row.get("position") or 0)))
        if self._skill_cycle_overlay is not None:
            try:
                self._skill_cycle_overlay.close()
            except RuntimeError:
                pass
            self._skill_cycle_overlay = None
        overlay = FormationSkillCycleOverlayWindow(
            plan_id=self.plan_id,
            plan_name=str(plan.get("name") or f"제대 {self.plan_id}"),
            members=rows,
            saved_state=self.cycle_overlay_states.state_for(self.plan_id),
        )
        overlay.stateSaved.connect(self._skill_cycle_overlay_state_saved)
        overlay.destroyed.connect(lambda _obj=None, target=overlay: self._forget_skill_cycle_overlay(target))
        self._skill_cycle_overlay = overlay
        overlay.show()
        overlay.raise_()
        overlay.activateWindow()

    def _skill_cycle_overlay_state_saved(self, plan_id: int, state: object) -> None:
        if not isinstance(state, dict):
            return
        try:
            self.cycle_overlay_states.set_state(plan_id, state)
        except Exception as exc:
            self.refreshFailed.emit(f"스킬사이클 오버레이 위치를 저장하지 못했습니다: {exc}")

    def _forget_skill_cycle_overlay(self, overlay: FormationSkillCycleOverlayWindow) -> None:
        if self._skill_cycle_overlay is overlay:
            self._skill_cycle_overlay = None

    def _integrated_recommendation(self) -> None:
        if self.plan_id is None:
            return
        try:
            plan = self.svc.get(self.plan_id)
            entries = formation_priority_entries(self.repo, plan)
            order = self.allocation_priorities.formation_order(
                self.plan_id, [str(entry["character_key"]) for entry in entries])
            if open_integrated_recommendation(self.repo, self.plan_id, order, self,
                                              global_level_override=self._global_level_override()):
                self.request_refresh()
        except Exception as exc:
            show_error(self, "통합 추천 실패", exc)

    def _optimize(self) -> None:
        if not self.plan_id:
            return
        dialog = FormationOptimizeDialog(
            self.repo,
            self.plan_id,
            self,
            global_level_override=self._global_level_override(),
        )
        if dialog.exec():
            self.request_refresh()
