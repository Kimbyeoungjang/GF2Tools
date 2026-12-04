from copy import deepcopy
from fractions import Fraction
from itertools import permutations
from random import Random
from types import SimpleNamespace
import json

from gfl2tool.services import formation_attachment_optimizer as optimizer
from gfl2tool.services.recommendation_display import equipment_label, remolding_labels, shown_remoldings
from gfl2tool.services.integrated_formation import report_text
from gfl2tool import reference
from test_integrated_formation_joint_resources import _preview
from test_formation_attachment_optimizer_v2 import synthetic


def test_pruning_preserves_exact_score_and_retention_across_constraints():
    rng = Random(68)
    for n in range(1, 4):
        for _ in range(40):
            candidates = [str(i) for i in range(8)]
            values = {u: Fraction(rng.randint(-3, 6), 3) for u in candidates}
            values[''] = Fraction(0)
            sets = {u: rng.choice([None, 1, 2]) for u in candidates}
            sets[''] = None
            originals = rng.sample(candidates, n)
            slots = [(str(i), '1', u) for i, u in enumerate(originals)]
            weights = [rng.randrange(1, 5) for _ in slots]
            forced = [rng.choice([None, 1, 2]) for _ in slots]
            retained = optimizer._prune_candidates(candidates, slots, values.get, sets.get)
            assert set(originals) <= set(retained)
            def best(pool):
                return max(((sum(values[u] * w for u, w in zip(p, weights)),
                             sum(u == old for u, old in zip(p, originals)))
                            for p in permutations(pool + [''] * n, n)
                            if all(f is None or sets[u] == f for f, u in zip(forced, p))), default=None)
            assert best(retained) == best(candidates)


def test_large_single_pool_pruned_without_score_loss(monkeypatch):
    engine, draft = synthetic()
    for i in range(500):
        uid = f'new{i:04}'
        engine.parts[uid] = dict(engine.parts['a'], uid=uid)
        engine.affixes[uid] = [dict(engine.affixes['a'][0], amplified_stat_milli_candidate=str((i+1)*1000))]
    widths = []
    solve = optimizer._maximum_assignment
    def track(matrix, **kwargs):
        widths.append(len(matrix[0]))
        return solve(matrix, **kwargs)
    monkeypatch.setattr(optimizer, '_maximum_assignment', track)
    pruned = optimizer.optimize_attachments(engine, draft, 2)
    assert widths and max(widths) <= 6
    widths.clear()
    monkeypatch.setattr(optimizer, '_prune_candidates', lambda candidates, *a: candidates)
    full = optimizer.optimize_attachments(engine, draft, 2)
    assert max(widths) > 500
    assert (pruned.after, pruned.changed_slots) == (full.after, full.changed_slots)


def test_equipment_label_differentiates_same_model_and_keeps_unknown():
    engine, _ = synthetic()
    assert equipment_label(engine, 'parts', 'a') == 'P · 공격력 +10 · #a'
    assert equipment_label(engine, 'parts', 'b') == 'P · 공격력 +20 · #b'
    assert '수치 없음' in equipment_label(engine, 'parts', 'd')
    assert '공격력 +40' in equipment_label(engine, 'parts', 'd', True)


def test_remolding_snapshot_hides_raw_codes_and_keeps_missing_separate():
    code, meta = next(iter(reference.remolding_code_index().items()))
    rows = [{'uid': 'private1', 'slots_json': json.dumps([{'code': code, 'variant': 2}, {'code': 'privatecode'}])},
            {'uid': 'private2', 'slots_json': '{'}]
    result = {'remolding_labels': remolding_labels(rows, ['private1', 'private2'])}
    masked = shown_remoldings(result, ['private1', 'private2'], True)
    assert masked == [f"{meta['name']} 2 / 옵션 정보 없음", '옵션 정보 없음']
    assert 'private' not in str(masked)
    assert '#private1' in shown_remoldings(result, ['private1'], False)[0]


def test_legacy_report_masks_physical_ids_without_mutating_result():
    result = _preview()
    result['display_names'] = {'keys': {'k_old':'기존 키','k_new':'추천 키'}, 'parts': {'a':'기존 파츠','b':'다른 파츠','c':'추천 파츠'}}
    original = deepcopy(result)
    report = report_text(result, hide_uids=True)
    assert '추천 키' in report and '추천 파츠' in report
    assert not any(uid in report for uid in ('k_old','k_new','#c','r1','r2'))
    assert 'k_new' in report_text(result, hide_uids=False)
    assert result == original


def test_legacy_export_includes_names_with_masked_ids():
    from gfl2tool.services.integrated_formation_export import format_csv, format_markdown
    result = _preview()
    result['display_names'] = {'keys': {'k_old':'기존 키','k_new':'추천 키'}, 'parts': {'a':'기존 파츠','b':'다른 파츠','c':'추천 파츠'}}
    result['remolding_labels'] = {'r1': '공격강화 3'}
    for render in (format_csv, format_markdown):
        text = render(result, hide_uids=True)
        assert '추천 키' in text and '추천 파츠' in text and '공격강화 3' in text
        assert 'k_old' not in text and 'k_new' not in text and 'r1' not in text
