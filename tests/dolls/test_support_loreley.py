"""Loreley: rank reference contract; not full combat coverage."""
import pytest

from ._contract import assert_rank_contract
from ._typed_callback import assert_callback


@pytest.mark.parametrize("rank", range(7))
def test_rank_reference(rank):
    assert_rank_contract(1069, "support_loreley", rank)


@pytest.mark.parametrize("rank,root,buff,skill,raw,conditions,root_type", [
    (0, 106904015, 106908012, 106908012, 400, (17,), 'rank_auxiliary'),
    (1, 106904025, 106908022, 106908012, 400, (17, 28), 'rank_auxiliary'),
    (2, 106904025, 106908022, 106908012, 400, (17, 28), 'rank_auxiliary'),
    (3, 106904035, 106908032, 106908032, 800, (17, 28), 'rank_auxiliary'),
    (4, 106904035, 106908032, 106908032, 800, (17, 28), 'rank_auxiliary'),
    (5, 106904035, 106908032, 106908032, 800, (17, 28), 'rank_auxiliary'),
    (6, 106904035, 106908032, 106908032, 800, (17, 28), 'rank_auxiliary'),
])
def test_observed_typed_callback(rank, root, buff, skill, raw, conditions, root_type):
    assert_callback(1069, rank, root, buff, skill, raw, conditions, root_type)
