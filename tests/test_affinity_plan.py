from itertools import product
import random

import pytest

from gfl2tool.services.affinity_plan import optimal_affinity_plan


def test_no_stock_or_zero_target():
    assert optimal_affinity_plan(0, [40, 100], [9, 9]).quantities == (0, 0)
    result = optimal_affinity_plan(100, [40, 100], [0, 0])
    assert not result.complete and result.remaining == 100


def test_reachable_overfill_then_item_count():
    result = optimal_affinity_plan(95, [60, 40, 100], [2, 2, 1])
    assert result.complete and result.points == 100
    assert result.item_count == 1  # pick the single 100-point RAM


def test_bounded_and_insufficient():
    result = optimal_affinity_plan(240, [100, 60, 40], [0, 1, 2])
    assert not result.complete
    assert result.quantities == (0, 1, 2)
    assert result.remaining == 100


def test_exact_match_has_priority_over_using_fewer_items():
    result = optimal_affinity_plan(120, [100, 60, 40], [2, 2, 5])
    assert result.complete and result.points == 120 and result.item_count == 2


def test_random_small_cases_match_exhaustive_reference():
    rand = random.Random(1811)
    for _ in range(120):
        size = rand.randint(1, 4)
        values = [rand.choice([0, 3, 5, 7, 10]) for _ in range(size)]
        caps = [rand.randint(0, 3) for _ in range(size)]
        required = rand.randint(0, 35)
        actual = optimal_affinity_plan(required, values, caps)
        all_choices = [counts for counts in product(*(range(k + 1) for k in caps))
                       if all(v or not count for v, count in zip(values, counts))]
        options = [(sum(v*n for v,n in zip(values, counts)), sum(counts)) for counts in all_choices]
        satisfying = [(points - required, num) for points, num in options if points >= required]
        if satisfying:
            assert (actual.excess, actual.item_count) == min(satisfying)
        else:
            assert actual.points == max(points for points, _ in options)
        assert actual.points == sum(v*n for v,n in zip(values, actual.quantities))
        assert all(0 <= x <= y for x,y in zip(actual.quantities, caps))


@pytest.mark.parametrize('invalid', [-1, 150001, 1.0, True])
def test_bad_targets_fail(invalid):
    with pytest.raises(ValueError):
        optimal_affinity_plan(invalid, [40], [1])


def test_bad_quantities_fail():
    for invalid in [-1, True, '100']:
        with pytest.raises(ValueError):
            optimal_affinity_plan(100, [40], [invalid])


def test_realistic_large_inventory():
    result = optimal_affinity_plan(41500, [40, 60, 100], [13577, 6114, 459])
    assert result.complete and result.points == 41500
    assert result.item_count == 415


def test_high_count_does_not_overflow_compact_reconstruction():
    result = optimal_affinity_plan(70_000, [1], [100_000])
    assert result.complete and result.quantities == (70_000,)


def test_oversized_stat_value_is_rejected():
    with pytest.raises(ValueError):
        optimal_affinity_plan(100, [10_001], [1])
