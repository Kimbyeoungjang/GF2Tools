from collections import OrderedDict
from datetime import date
import json
import random
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from gfl2tool.cooking import exact_completion_options
from gfl2tool.repository import Repository
from gfl2tool.services.affinity_plan import optimal_affinity_plan
from gfl2tool.services.checklist import ChecklistStore
from test_job_lifecycle import methods


def test_affinity_scaled_scores_match_unscaled_tie_order():
    rand = random.Random(333)
    for _ in range(150):
        values = [rand.randrange(0, 15) for _ in range(6)]
        stock = [rand.randrange(0, 6) for _ in values]
        required = rand.randrange(1, 100)
        baseline = optimal_affinity_plan(required, values, stock)
        scale = rand.randrange(2, 50)
        offset = rand.randrange(scale)
        actual = optimal_affinity_plan(required * scale - offset,
                                       [value * scale for value in values], stock)
        assert actual.quantities == baseline.quantities
        assert actual.points == baseline.points * scale


@pytest.mark.parametrize('limit', [0, 1, 4, 40, 300])
def test_cooking_prefix_matches_original_grid(limit):
    for remaining in range(51):
        max_count = (remaining + 3) // 4 + 2
        expected = sorted((great + normal, great * 5 + normal * 4 - remaining, great, normal)
                          for great in range(max_count + 1) for normal in range(max_count + 1)
                          if great * 5 + normal * 4 >= remaining)
        assert exact_completion_options(remaining, limit=limit) == (
            [(great, normal, excess) for _, excess, great, normal in expected[:max(1, limit)]]
            if remaining else [(0, 0, 0)])


@pytest.mark.parametrize('schema', ['invalid', [], {}, None])
def test_invalid_checklist_schema_preserves_original(tmp_path, schema):
    store = ChecklistStore(tmp_path)
    store.path.write_text(json.dumps({'schema': schema}))
    payload = store.load(today=date(2026, 11, 26))
    assert payload['schema'] == 1
    assert len(payload['items']['daily']) == 8
    assert json.loads(store.path.read_text()) == {'schema': schema}
    with pytest.raises(ValueError):
        store.reset_defaults()


def test_normalized_checklist_persists_and_return_values_are_independent(tmp_path):
    store = ChecklistStore(tmp_path)
    day = date(2026, 11, 26)
    raw = store.load(today=day)
    raw['items']['daily'][0]['label'] = '  편집  '
    store.save(raw)
    first = store.load(today=day)
    assert json.loads(store.path.read_text()) == first
    first['items']['daily'][0]['label'] = '메모리 변경'
    assert store.load(today=day)['items']['daily'][0]['label'] == '편집'


def test_dashboard_summary_counts_saved_plans_without_loading_rows(tmp_path):
    with Repository(tmp_path / 'db.sqlite') as repo:
        assert repo.inventory_summary()['formation_plans'] == 0
        repo.con.execute("INSERT INTO formation_plans(name, created_at, updated_at) VALUES ('test', 'now', 'now')")
        assert repo.inventory_summary()['formation_plans'] == 1


def test_backup_rejected_start_restores_controls():
    reject = Mock(side_effect=RuntimeError('pool closed'))
    fn = methods('pages/backup.py', 'BackupPage', '_start_job', run_cancellable_progress_worker=reject)._start_job
    page = SimpleNamespace(_job_active=False, _set_job_active=Mock(), _finish_job=Mock(), _job_error=Mock(), _job_progress=Mock(), pool=Mock())
    button = Mock()
    fn(page, button, 'working', Mock(), Mock())
    page._set_job_active.assert_called_once_with(True, button, 'working')
    page._finish_job.assert_called_once_with(button)
    page._job_error.assert_called_once_with('pool closed')
    page._job_active = True
    fn(page, button, 'working', Mock(), Mock())
    assert reject.call_count == 1


def test_portrait_failure_cache_bounded_and_pending_released():
    fn = methods('images.py', 'PortraitLoader', '_remember_failure', '_failed_ready')
    page = SimpleNamespace(_failed=OrderedDict(), _pending={'3'}, max_items=2, imageFailed=Mock(),
                           _requests_suspended=False)
    page._remember_failure = lambda *args: fn._remember_failure(page, *args)
    for i in range(4):
        fn._failed_ready(page, str(i), (1, i))
    assert list(page._failed) == ['2', '3']
    assert not page._pending
    assert page.imageFailed.emit.call_count == 4
