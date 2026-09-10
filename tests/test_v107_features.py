from __future__ import annotations

import json
from pathlib import Path

from gfl2tool.models import Doll
from gfl2tool.repository import Repository
from gfl2tool.services.formation_cycle_overlay import FormationCycleOverlayStateStore
from gfl2tool.services.formation_support_optimizer import (
    ATTACK_BOOST_KEY,
    ATTACK_COOP_KEY,
    FormationSupportOptimizer,
)
from gfl2tool.services.formations import FormationService
from gfl2tool.services.optimizer import EquipmentOptimizer


ROOT = Path(__file__).resolve().parents[1]


def _multi_element_formation(repo: Repository) -> tuple[FormationService, int]:
    # 클루카이(산성), 샤크리(연소), 나강(산성 서포터), 센타우레이시(연소 서포터)
    repo.replace_dolls([
        Doll(1052, "클루카이", 60, 1),
        Doll(1022, "샤크리", 60, 1),
        Doll(1026, "나강", 60, 1),
        Doll(1028, "센타우레이시", 60, 1),
    ])
    formations = FormationService(repo)
    plan_id = formations.create("복합 속성 제대")
    for position, doll_id in enumerate((1052, 1022, 1026, 1028), 1):
        formations.set_member(plan_id, position, doll_id)
    return formations, plan_id


def test_support_optimizer_spreads_unique_coops_and_prioritizes_dual_carrier(tmp_path: Path) -> None:
    with Repository(tmp_path / "v107.db") as repo:
        formations, plan_id = _multi_element_formation(repo)
        service = FormationSupportOptimizer(repo)
        proposal = service.build_plan(
            plan_id,
            character_priority_order=["klukai", "sharkry", "nagant", "centaureissi"],
        )

        assert proposal["element_labels"] == ["산성", "연소"]
        assert proposal["unassigned_cooperations"] == []
        supports = {row.character_key: row for row in proposal["supports"]}
        assert set(supports) == {"nagant", "centaureissi"}

        assert supports["nagant"].cooperation_keys == ("support_11",)
        assert supports["nagant"].targets[ATTACK_BOOST_KEY]["level"] == 6
        assert supports["nagant"].targets[ATTACK_BOOST_KEY]["priority"] == 1

        # The lower-priority support carries the overflow cooperation job. Both
        # cooperations become priority 1, 공격 강화 is omitted, and the ordinary
        # support profile remains behind them instead of being discarded.
        carrier = supports["centaureissi"]
        assert carrier.cooperation_keys == ("support_8", ATTACK_COOP_KEY)
        assert carrier.simplified is True
        assert ATTACK_BOOST_KEY not in carrier.targets
        assert carrier.targets["support_8"]["priority"] == 1
        assert carrier.targets[ATTACK_COOP_KEY]["priority"] == 1
        ordinary = {
            key: spec for key, spec in carrier.targets.items()
            if key not in {"support_8", ATTACK_COOP_KEY}
        }
        assert ordinary
        assert all(int(spec["priority"]) >= 2 for spec in ordinary.values())

        all_coops = [key for row in supports.values() for key in row.cooperation_keys]
        assert len(all_coops) == len(set(all_coops))

        service.apply_plan(plan_id, proposal)
        saved = {
            int(member["doll_id"]): member["remolding_targets"]
            for member in formations.get(plan_id)["members"]
        }
        assert saved[1026] == supports["nagant"].targets
        assert saved[1028] == supports["centaureissi"].targets


def test_support_optimizer_allows_cross_element_cooperation_carriers(tmp_path: Path) -> None:
    with Repository(tmp_path / "v107-cross-element.db") as repo:
        repo.replace_dolls([
            Doll(1052, "클루카이", 60, 1),  # 산성 딜러
            Doll(1022, "샤크리", 60, 1),   # 연소 딜러
            Doll(1009, "콜펜", 60, 1),     # 탁류 서포터
            Doll(1028, "센타우레이시", 60, 1),  # 연소 서포터
        ])
        formations = FormationService(repo)
        plan_id = formations.create("속성 불일치 허용")
        for position, doll_id in enumerate((1052, 1022, 1009, 1028), 1):
            formations.set_member(plan_id, position, doll_id)

        proposal = FormationSupportOptimizer(repo).build_plan(
            plan_id,
            character_priority_order=["klukai", "sharkry", "colphne", "centaureissi"],
        )
        assert proposal["unassigned_cooperations"] == []
        supports = {row.character_key: row for row in proposal["supports"]}
        # 콜펜 is hydro, but may carry the corrosion cooperation needed by Klukai.
        assert supports["colphne"].cooperation_keys == ("support_11",)
        assert "support_11" in supports["colphne"].targets
        assert supports["centaureissi"].cooperation_keys == ("support_8", ATTACK_COOP_KEY)

        # Formation optimization must not throw away that intentional cross-element
        # cooperation target when it builds per-character target input.
        service = FormationSupportOptimizer(repo)
        service.apply_plan(plan_id, proposal)
        members = formations.get(plan_id)["members"]
        optimizer = EquipmentOptimizer(repo)
        _, _, _, targets_by_key = optimizer._formation_remolding_inputs(members, None, None)
        assert "support_11" in targets_by_key["colphne"]


def test_formation_cycle_overlay_state_and_member_order_are_plan_local(tmp_path: Path) -> None:
    store = FormationCycleOverlayStateStore(tmp_path)
    store.set_state(3, {"x": 12, "y": 34, "width": 700, "height": 560, "opacity": 87, "scale": 135})
    store.set_state(9, {"x": 90, "opacity": 61})
    store.set_order(3, [1052, 1022, 1026])
    store.set_order(9, [1028, 1009])

    reloaded = FormationCycleOverlayStateStore(tmp_path)
    assert reloaded.state_for(3) == {
        "x": 12,
        "y": 34,
        "width": 700,
        "height": 560,
        "opacity": 87,
        "scale": 135,
    }
    assert reloaded.state_for(9)["opacity"] == 61
    # Missing/new members are appended in current formation order.
    assert reloaded.order_for(3, [1026, 1052, 1100, 1022]) == [1052, 1022, 1026, 1100]
    reloaded.clear_plan(3)
    assert FormationCycleOverlayStateStore(tmp_path).state_for(3) == {}
    assert FormationCycleOverlayStateStore(tmp_path).order_for(3, [1052, 1022]) == [1052, 1022]


def test_formation_cycle_overlay_state_migrates_v1_geometry(tmp_path: Path) -> None:
    path = tmp_path / "formation_cycle_overlay_states.json"
    path.write_text(json.dumps({
        "schema_id": "gfl2-formation-cycle-overlay-state",
        "schema_version": 1,
        "plans": {"7": {"x": 11, "width": 1220, "opacity": 82}},
    }), encoding="utf-8")
    store = FormationCycleOverlayStateStore(tmp_path)
    assert store.state_for(7) == {"x": 11, "width": 1220, "opacity": 82}
    assert store.order_for(7, [1008, 1052]) == [1008, 1052]


def test_v107_ui_contracts_expose_compact_ordered_overlay_support_preset_and_rank_rail() -> None:
    formation = (ROOT / "src/gfl2tool/qtui/pages/formation.py").read_text(encoding="utf-8")
    overlay = (ROOT / "src/gfl2tool/qtui/formation_skill_overlay.py").read_text(encoding="utf-8")
    order_dialog = (ROOT / "src/gfl2tool/qtui/dialogs/formation_skill_cycle_order.py").read_text(encoding="utf-8")
    cycle_dialog = (ROOT / "src/gfl2tool/qtui/dialogs/doll_skill_cycles.py").read_text(encoding="utf-8")
    optimize = (ROOT / "src/gfl2tool/qtui/dialogs/formation_optimize.py").read_text(encoding="utf-8")
    inventory = (ROOT / "src/gfl2tool/qtui/pages/inventory.py").read_text(encoding="utf-8")
    models = (ROOT / "src/gfl2tool/qtui/models.py").read_text(encoding="utf-8")

    assert "DISPLAY_TURNS = 7" in overlay
    assert "TURN_CELL_HORIZONTAL_PADDING = 14" in overlay
    assert "QFontMetrics" in overlay
    assert "QGridLayout" in overlay
    assert "QLayout.SizeConstraint.SetFixedSize" not in overlay
    assert "self.member_actions = self._normalized_member_actions()" in overlay
    assert "self.visible_turns = self._visible_turn_count()" in overlay
    assert "self.turn_widths = self._turn_column_widths()" in overlay
    assert 'label = QLabel(f"T{turn}")' in overlay
    assert "self._members_layout.addWidget(label, 0, turn + 1)" in overlay
    assert "cell = QLabel(text)" in overlay
    assert "self._members_layout.addWidget(cell, row_index, turn + 2)" in overlay
    assert 'cell = QLabel(f"T{turn + 1}' not in overlay
    assert "addStretch" not in overlay.split("self._members_layout", 1)[-1].split("self._root_layout.addWidget(self.members_panel", 1)[0]
    assert "QWidget#FormationCycleOverlay {background:transparent;border:none;}" in overlay
    assert "QWidget#FormationCyclePanel {background:transparent;border:none;}" in overlay
    assert "QWidget#FormationCycleTitlePanel {{background:{theme.PANEL}" in overlay
    assert "QLabel#FormationCycleCell {{background:{theme.PANEL_ALT}" in overlay
    assert "QLabel#FormationCycleTurnHeader {{background:{theme.PANEL_ALT}" in overlay
    assert "QPushButton {{background:{theme.BUTTON_BASE}" in overlay
    assert "background:{theme.PANEL};color:{accent}" in overlay
    assert "self._fit_to_content()" in overlay
    assert 'QPushButton("⚙ 표시 설정")' in overlay
    assert "proportional_overlay_scale" in overlay
    assert "def resizeEvent(self, event)" in overlay
    assert '"scale": int(round(self._ui_scale * 100))' in overlay
    assert 'QPushButton("스킬사이클 순서")' in formation
    assert 'QPushButton("스킬사이클 오버레이")' in formation
    assert 'QPushButton("공유 코드")' in formation
    assert 'share_menu.addAction("스킬 사이클 코드 복사")' in formation
    assert 'share_menu.addAction("제대 코드 복사")' in formation
    assert 'share_menu.addAction("공유 코드 불러오기")' in formation
    assert 'QPushButton("공유 코드 복사")' in cycle_dialog
    assert 'QPushButton("공유 코드 불러오기")' in cycle_dialog
    assert "encode_skill_cycle_share" in cycle_dialog
    assert "decode_skill_cycle_share" in cycle_dialog
    assert "order_for(self.plan_id" in formation
    assert "ordered_doll_ids" in order_dialog
    assert 'QPushButton("서포터 인형 최적화")' in optimize
    assert "FormationSupportOptimizer" in optimize
    assert "show_rank=True" in inventory
    assert "for segment in range(6)" in models
    assert 'f"{rank}돌"' not in models


def test_v107_overlay_resize_scales_both_overlay_chrome_and_skill_cells() -> None:
    formation_overlay = (ROOT / "src/gfl2tool/qtui/formation_skill_overlay.py").read_text(encoding="utf-8")
    tactic_overlay = (ROOT / "src/gfl2tool/qtui/tactic_overlay.py").read_text(encoding="utf-8")
    runtime = (ROOT / "src/gfl2tool/qtui/overlay_runtime.py").read_text(encoding="utf-8")
    tactic_widgets = (ROOT / "src/gfl2tool/qtui/tactic_widgets.py").read_text(encoding="utf-8")

    assert "def proportional_overlay_scale(" in runtime
    assert "def scaled_overlay_value(" in runtime
    assert "def overlay_font_point_size(" in runtime
    assert 'QPushButton("⚙ 표시 설정")' in formation_overlay
    assert "class _FormationCycleAppearanceDialog" in formation_overlay
    assert "self.overlay.set_ui_scale(value / 100.0, resize_window=True)" in formation_overlay
    assert "cell.setFixedSize(width, row_height)" in formation_overlay
    assert "header.setFixedSize(width, header_height)" in formation_overlay
    assert "overlay_font_point_size" in formation_overlay
    assert 'QLabel("최소 글씨")' in formation_overlay
    assert "self.overlay.set_minimum_font_point_size(value, persist=True)" in formation_overlay
    assert "def resizeEvent(self, event)" in formation_overlay
    assert "proportional_overlay_scale(" in formation_overlay

    assert "self._apply_ui_scale(scale)" in tactic_overlay
    assert "title_pt = overlay_font_point_size(11.0, scale, minimum_font_pt)" in tactic_overlay
    assert "body_pt = overlay_font_point_size(10.0, scale, minimum_font_pt)" in tactic_overlay
    assert "button_pt = overlay_font_point_size(9.0, scale, minimum_font_pt)" in tactic_overlay
    assert 'QLabel("최소 글씨")' in tactic_overlay
    assert 'QPushButton("기본 크기")' in tactic_overlay
    assert "self.grid.set_minimum_font_point_size(minimum_font_pt)" in tactic_overlay
    assert "self.grid.setMinimumSize(grid_min, grid_min)" in tactic_overlay
    assert "self._schedule_appearance_persist()" in tactic_overlay
    assert "def set_minimum_font_point_size(" in tactic_widgets
    assert "minimum_font_point_size=self._minimum_font_point_size" in tactic_widgets
    assert "minimum_label_pixel_size=min_font_pt * (96.0 / 72.0)" in tactic_widgets


def test_v107_overlay_final_touch_defaults_shift_ratio_and_large_share_import() -> None:
    settings = (ROOT / "src/gfl2tool/settings.py").read_text(encoding="utf-8")
    runtime = (ROOT / "src/gfl2tool/qtui/overlay_runtime.py").read_text(encoding="utf-8")
    formation_overlay = (ROOT / "src/gfl2tool/qtui/formation_skill_overlay.py").read_text(encoding="utf-8")
    tactic_overlay = (ROOT / "src/gfl2tool/qtui/tactic_overlay.py").read_text(encoding="utf-8")
    share_dialog = (ROOT / "src/gfl2tool/qtui/dialogs/share_code.py").read_text(encoding="utf-8")
    cycle_dialog = (ROOT / "src/gfl2tool/qtui/dialogs/doll_skill_cycles.py").read_text(encoding="utf-8")
    formation = (ROOT / "src/gfl2tool/qtui/pages/formation.py").read_text(encoding="utf-8")

    assert "DEFAULT_OVERLAY_MIN_FONT_PT = 10" in settings
    assert "class AspectRatioSizeGrip(QSizeGrip)" in runtime
    assert "Qt.KeyboardModifier.ShiftModifier" in runtime
    assert "aspect_ratio_resize_size(" in runtime
    assert "AspectRatioSizeGrip(self, target=self)" in formation_overlay
    assert "AspectRatioSizeGrip(self.controls_widget, target=self)" in tactic_overlay
    assert "Shift를 누른 채 끌면 현재 비율 유지" in formation_overlay
    assert "Shift를 누른 채 끌면 현재 비율 유지" in tactic_overlay
    assert "SHARE_CODE_DIALOG_SIZE = (700, 390)" in share_dialog
    assert "self.resize(1040, 760)" in cycle_dialog
    assert "self.setMinimumSize(760, 560)" in cycle_dialog
    assert "prompt_share_code(" in cycle_dialog
    assert "prompt_share_code(" in formation
