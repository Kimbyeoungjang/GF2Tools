from copy import deepcopy
from itertools import permutations, product
from pathlib import Path
import os

import pytest

from gfl2tool.services.formation_attachment_optimizer import (
    AssignmentCancelled, SetUnavailable, optimize_attachments,
)
from test_formation_composite_optimizer_v2 import example


def test_multiple_sets_match_exhaustive(monkeypatch):
    engine, draft, values = example(monkeypatch)
    original = deepcopy(draft)
    values[''] = {2: 0, 9: 0}
    coeff = {2: 2, 9: 3}
    weights = {'1': 3, '2': 2}

    def objective(slots):
        points = sum(sum(values[u][f] * w for f, w in coeff.items()) * weights[str(i + 1)]
                     for pair in slots for i, u in enumerate(pair))
        unchanged = sum(u == draft[str(i + 1)]['parts'][str(s + 1)]
                        for s, pair in enumerate(slots) for i, u in enumerate(pair))
        return points, unchanged

    pools = [set(permutations([f'{s}a', f'{s}b', f'{s}c', '', ''], 2)) for s in range(1, 5)]
    expected = max(objective(slots) for slots in product(*pools)
                   if sum(p[0].endswith('a') for p in slots) >= 3
                   and sum(p[1].endswith(('b', 'c')) for p in slots) >= 3)
    progress = []
    result = optimize_attachments(engine, draft, 2, coefficients=coeff, priorities=weights,
                                  required_sets={'1': 1, '2': 2}, progress=progress.append)
    actual = [tuple(result.loadouts[str(i)]['parts'][str(s)] for i in (1, 2)) for s in range(1, 5)]
    assert objective(actual) == expected
    assert progress == ['세트 조합 0/16', '세트 조합 16/16']
    assert draft == original
    assert engine.validate(result.loadouts) == result.loadouts
    assert optimize_attachments(engine, result.loadouts, 2, coefficients=coeff, priorities=weights,
                                required_sets={'1': 1, '2': 2}).changed_slots == 0


def test_preserve_and_override(monkeypatch):
    engine, draft, values = example(monkeypatch)
    result = optimize_attachments(engine, draft, 2, preserve_sets=True)
    assert result.after >= result.before
    for pos, effect in [('1', 2), ('2', 1)]:
        assert sum(engine.part_set(u)[0] == effect for u in result.loadouts[pos]['parts'].values()) >= 3
    with pytest.raises(SetUnavailable):
        optimize_attachments(engine, draft, 2, preserve_sets=True, required_sets={'1': 1})
    swapped = optimize_attachments(engine, draft, 2, preserve_sets=True, required_sets={'1': 1, '2': 2})
    assert sum(engine.part_set(u)[0] == 1 for u in swapped.loadouts['1']['parts'].values()) >= 3
    assert sum(engine.part_set(u)[0] == 2 for u in swapped.loadouts['2']['parts'].values()) >= 3
    with pytest.raises(SetUnavailable):
        optimize_attachments(engine, draft, 2, required_set=('1', 1), required_sets={'1': 2})


def test_protected_slot_and_joint_infeasibility(monkeypatch):
    engine, draft, values = example(monkeypatch)
    values['1a'][2] = None
    result = optimize_attachments(engine, draft, 2, required_sets={'1': 2, '2': 1})
    assert result.loadouts['2']['parts']['1'] == '1a'
    assert result.protected_slots == 1
    assert result.optimized_slots == 7
    with pytest.raises(SetUnavailable):
        optimize_attachments(engine, draft, 2, required_sets={'1': 1, '2': 1})
    with pytest.raises(SetUnavailable):
        optimize_attachments(engine, draft, 2, required_sets={'999': 1})
    with pytest.raises(SetUnavailable):
        optimize_attachments(engine, draft, 2, required_sets={'1': True})


def test_cancel_has_no_partial_result(monkeypatch):
    engine, draft, _ = example(monkeypatch)
    original = deepcopy(draft)
    seen = []
    with pytest.raises(AssignmentCancelled):
        optimize_attachments(engine, draft, 2, required_sets={'1': 2, '2': 1},
                             should_cancel=lambda: bool(seen), progress=seen.append)
    assert seen == ['세트 조합 0/16']
    assert draft == original
    with pytest.raises(AssignmentCancelled):
        optimize_attachments(engine, draft, 2, should_cancel=lambda: True)


def test_group_cache_reuses_assignment(monkeypatch):
    import gfl2tool.services.formation_attachment_optimizer as optimizer
    engine, draft, _ = example(monkeypatch)
    calls = []
    solve = optimizer._maximum_assignment

    def counted(scores):
        calls.append(len(scores))
        return solve(scores)

    monkeypatch.setattr(optimizer, '_maximum_assignment', counted)
    optimize_attachments(engine, draft, 2, required_sets={'1': 1, '2': 2})
    assert len(calls) <= 16  # 4 pools, at most 4 restriction masks each, not 16*4


def test_real_preserve_all_sets(tmp_path):
    raw = os.environ.get('GF2_V35_TEST_ZIP')
    if not raw:
        pytest.skip('external private fixture not supplied')
    from gfl2tool.repository import Repository
    from gfl2tool.services.data_exchange import import_user_csv_bundle
    from gfl2tool.services.formations import FormationService
    from gfl2tool.services.formation_loadouts import FormationLoadouts
    count = constrained = multiple = 0
    with Repository(tmp_path / 'db') as repo:
        import_user_csv_bundle(repo, Path(raw))
        svc = FormationService(repo)
        for g in svc.list_game_formations():
            pid = svc.import_game_formation(g['id'])
            engine = FormationLoadouts.from_repo(repo, pid)
            draft = engine.captured()
            constraints = {pos: eid for pos, row in draft.items()
                           for eid, n, required, _ in engine.set_summary(row)[0] if n >= required}
            result = optimize_attachments(engine, draft, 2, preserve_sets=True,
                                          coefficients={2: 1, 9: 4, 29: 4}, hypotheses=True)
            assert result.after >= result.before
            assert engine.validate(result.loadouts) == result.loadouts
            for pos, eid in constraints.items():
                assert any(e == eid and n >= r for e, n, r, _ in engine.set_summary(result.loadouts[pos])[0])
            assert engine.captured() == draft
            count += 1
            constrained += len(constraints)
            multiple += int(len(constraints) > 1)
    assert count and multiple
    print(f'formations={count}, preserved_set_conditions={constrained}, multi_member_formations={multiple}')


def test_six_members_same_set(monkeypatch):
    from types import SimpleNamespace
    from gfl2tool.services.formation_loadouts import FormationLoadouts
    import gfl2tool.services.formation_attachment_optimizer as optimizer
    catalog = {'schema': 1, 'reference_sha256': 'test',
               'dolls': {str(i): 1 for i in range(1, 7)},
               'weapons': {'10': [1, 'W']}, 'parts': {}, 'types': {}, 'key_names': {}}
    rows = {'weapons.csv': [{'uid': f'w{i}', 'item_id': '10'} for i in range(1, 7)],
            'attachments.csv': []}
    for slot in range(1, 5):
        catalog['types'][str(slot)] = [1, slot, 'Slot']
        catalog['parts'][str(slot)] = [slot, 'P']
        for member in range(1, 7):
            rows['attachments.csv'].append({'uid': f'{slot}-{member}', 'part_id': str(slot)})
    session = {'bundle_sha256': 'archive', 'reference_data': {'sha256': 'test'}, 'rows': rows}
    plan = {'id': 1, 'created_at': 'test', 'members': [{'position': i, 'doll_id': i} for i in range(1, 7)]}
    engine = FormationLoadouts(session, SimpleNamespace(sha256='test'), plan, catalog=catalog)
    from fractions import Fraction
    monkeypatch.setattr(engine, 'part_contributions', lambda uid, **kw: {2: Fraction(1)})
    monkeypatch.setattr(engine, 'part_set', lambda uid: (1, 'candidate'))
    monkeypatch.setattr(engine, 'set_effects', lambda: {1: (3, 1001, 'Set A')})
    draft = {str(i): {'weapon': f'w{i}', 'parts': {str(s): f'{s}-{i}' for s in range(1, 5)},
                      'keys': [None] * 3} for i in range(1, 7)}
    progress, calls = [], []
    solve = optimizer._maximum_assignment

    def counted(scores):
        calls.append(len(scores))
        return solve(scores)

    monkeypatch.setattr(optimizer, '_maximum_assignment', counted)
    result = optimize_attachments(engine, draft, 2, preserve_sets=True, progress=progress.append)
    assert progress[0] == '세트 조합 0/4096'
    assert progress[-1] == '세트 조합 4096/4096'
    assert len(calls) == 256
    assert result.after == 24 and result.changed_slots == 0
    assert result.loadouts == draft
