"""Basti: rank reference contract; not full combat coverage."""
import pytest

from ._contract import assert_rank_contract
from ._typed_callback import assert_callback


@pytest.mark.parametrize("rank", range(7))
def test_rank_reference(rank):
    assert_rank_contract(1071, "support_basti", rank)


@pytest.mark.parametrize("rank,root,buff,skill,raw,conditions,root_type", [
    (0, 10710401, 107104011, 107104011, 1000, (36,), 'rank_upgrade'),
    (1, 10710401, 107104011, 107104011, 1000, (36,), 'rank_upgrade_history'),
    (2, 10710401, 107104011, 107104011, 1000, (36,), 'rank_upgrade_history'),
    (3, 10710401, 107104011, 107104011, 1000, (36,), 'rank_upgrade_history'),
    (4, 10710402, 107104011, 107104011, 1000, (36,), 'rank_upgrade'),
    (5, 10710403, 107104031, 107104031, 2000, (36,), 'rank_upgrade'),
    (6, 10710403, 107104031, 107104031, 2000, (36,), 'rank_upgrade_history'),
])
def test_observed_typed_callback(rank, root, buff, skill, raw, conditions, root_type):
    assert_callback(1071, rank, root, buff, skill, raw, conditions, root_type)
