"""RC57 regression checks for view models, key labels and input snapshots."""
from pathlib import Path
from unittest.mock import patch
import threading

import pytest

from gfl2tool.services.affinity_plan import planned_affinity_rows
from gfl2tool.services.equipment_descriptions import readable_key_description
from gfl2tool.services.attachment_labels import AttachmentLabelIndex
from gfl2tool.services.integrated_formation_revision import (
    _file_digest, formation_file_token, changed_input_names,
)
from gfl2tool import reference


class Gift:
    def __init__(self, name, category_label):
        self.name, self.category_label = name, category_label


def test_plan_rows_visible_when_goal_reached():
    rows = planned_affinity_rows([Gift('RAM', 'RAM'), Gift('A', '선물 종류 1')], [100, 300], [2, 1])
    assert [(r.name, r.quantity, r.points) for r in rows] == [('RAM', 2, 200), ('A', 1, 300)]
    assert sum(r.points for r in rows) == 500


def test_plan_rows_include_incomplete_stock_plan():
    assert planned_affinity_rows([Gift('A','선물')], [5], [1])[0].points == 5
    assert planned_affinity_rows([Gift('A','선물')], [5], [0]) == ()


def test_plan_rows_reject_bad_length_and_count():
    with pytest.raises(ValueError):
        planned_affinity_rows([Gift('A','선물')], [], [])
    with pytest.raises(ValueError):
        planned_affinity_rows([Gift('A','선물')], [10], [-1])


def test_key_descriptions_do_not_invent_effects():
    text, count = readable_key_description('발동 <color=#3487e0>{0}</color> 및 {1}')
    assert count == 2 and '{0}' not in text and '{1}' not in text
    assert text.count('효과명 미해석') == 2
    assert readable_key_description('공격력 +10%') == ('공격력 +10%', 0)


def test_known_power_map_and_zero_effect():
    labels = AttachmentLabelIndex(reference.program_remolding_catalog())
    assert labels.resolve(10001, 20).effect == '위상 증폭'
    assert labels.resolve(10001, 0).effect == '세트 효과 미지정'
    assert labels.resolve(10001, 9999).effect_known is False


def test_snapshot_detects_real_change(tmp_path):
    db = tmp_path / 'account.db'
    path = tmp_path / 'master_data' / 'tactic_equipment_user.json'
    path.parent.mkdir()
    path.write_text('a')
    old = formation_file_token(db)
    path.write_text('b')
    new = formation_file_token(db)
    assert old != new
    assert changed_input_names(old, new) == ('tactic_equipment_user.json',)


def test_stable_digest_retries_transient_metadata_change(tmp_path):
    path = tmp_path / 'a.json'
    path.write_text('abc')
    real_stat = Path.stat
    called = 0
    def fake_stat(self, *args, **kwargs):
        nonlocal called
        if self == path:
            called += 1
            if called == 1:
                path.write_text('abc')
        return real_stat(self, *args, **kwargs)
    with patch.object(Path, 'stat', fake_stat):
        assert _file_digest(path).startswith('sha256:')
    assert called >= 3


def test_remolding_ui_progress_contract():
    src = (Path(__file__).parents[1] / 'src/gfl2tool/qtui/pages/remolding_optimizer.py').read_text()
    assert 'run_cancellable_progress_worker(' in src
    assert 'on_progress=self._optimization_progress' in src
    assert 'self._solver_summary(result)' in src
    assert "self.optimization_progress.setRange(0, 1)" in src
    assert "단계 진행 중 · 전체 진행률 미산정" in src
    assert "self.optimization_progress.setRange(0, total)" in src
