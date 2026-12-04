from fractions import Fraction
from random import Random

import pytest

from gfl2tool.services import formation_key_optimizer as keys
from gfl2tool.services.remolding_cpsat import _level_prefix
from test_formation_key_optimizer_v2 import synthetic


def test_key_pruning_large_pool_matches_full_assignment(monkeypatch):
    engine, draft = synthetic(monkeypatch)
    rng = Random(69)
    original_choices = engine.choices
    extra = {f'new{i:04}': Fraction(rng.randint(-30, 100), rng.choice((1, 2, 7))) for i in range(1000)}
    original_contributions = engine.key_contributions
    monkeypatch.setattr(engine, 'choices', lambda did, category, *a: (
        list(original_choices(did, category, *a)) + list(extra)
        if category == 'keys' else original_choices(did, category, *a)))
    monkeypatch.setattr(engine, 'key_contributions', lambda uid, **kw: (
        {29: extra[uid]} if uid in extra else original_contributions(uid, **kw)))
    widths = []
    solve = keys._maximum_assignment
    def track(matrix, **kwargs):
        widths.append(len(matrix[0]))
        return solve(matrix, **kwargs)
    monkeypatch.setattr(keys, '_maximum_assignment', track)
    # Real engine validates physical UIDs; synthetic additional rows are copied
    # into its inventory to retain this guard in the regression test.
    for uid in extra:
        engine.keys[uid] = dict(engine.keys['a'], uid=uid)
    pruned = keys.optimize_keys(engine, draft, 29, priorities={'1': 3})
    assert widths and widths[-1] <= 3 * pruned.optimized_slots
    assert pruned.loadouts['1']['keys'][2] is None
    assert pruned.loadouts['2']['keys'][1] == 'd'
    reduced_width = widths[-1]
    monkeypatch.setattr(keys, '_prune_position_candidates', lambda candidates, *a: candidates)
    full = keys.optimize_keys(engine, draft, 29, priorities={'1': 3})
    assert widths[-1] > 1000 and reduced_width < widths[-1]
    assert (pruned.before, pruned.after, pruned.changed_slots, pruned.excluded_candidates) == (
        full.before, full.after, full.changed_slots, full.excluded_candidates)


def test_key_pruning_keeps_low_incumbents_and_ties(monkeypatch):
    engine, draft = synthetic(monkeypatch)
    monkeypatch.setattr(engine, 'key_contributions', lambda uid, **kw: {29: Fraction(0)} if uid else {29: None})
    result = keys.optimize_keys(engine, draft, 29)
    assert result.changed_slots == 0
    assert result.loadouts == draft


@pytest.mark.parametrize('size', [0, 1, 5, 100, 1000])
def test_level_prefix_matches_original_sorted_bound(size):
    rng = Random(69 + size)
    resources = [{'level_contributions': {'x': rng.randint(-3, 12)}} if i % 3 else {}
                 for i in range(size)]
    prefix = _level_prefix(resources, 'x', 6)
    assert len(prefix) == min(size, 6) + 1
    for need in range(7):
        previous = sum(sorted((max(0, int(p.get('level_contributions', {}).get('x', 0)))
                               for p in resources), reverse=True)[:need])
        assert prefix[min(need, len(prefix) - 1)] == previous
    assert _level_prefix(resources, 'missing', 6) == (0,) * len(prefix)


def test_bounded_count_against_independent_enumeration():
    from itertools import product
    from gfl2tool.services.optimizer import _bounded_allocation_count
    rng = Random(691)
    for _ in range(120):
        required = tuple(rng.randrange(4) for _ in range(rng.randrange(1, 5)))
        available = rng.randrange(7)
        expected = sum(
            all(assignment.count(i) <= need for i, need in enumerate(required))
            and assignment.count(-1) == max(0, available - sum(required))
            for assignment in product(range(-1, len(required)), repeat=available)
        )
        for cap in (1, 20, 2400):
            assert _bounded_allocation_count(required, available, cap) == min(expected, cap + 1)


def test_bounded_count_large_and_cancel():
    from gfl2tool.services.optimizer import _bounded_allocation_count
    assert _bounded_allocation_count((4, 2) * 50, 5000, 2400) == 2401
    assert _bounded_allocation_count((4, 2) * 50, 50, 2400) == 2401
    checks = iter((False, True))
    with pytest.raises(InterruptedError):
        _bounded_allocation_count((4, 2), 20, 2400, lambda: next(checks))
