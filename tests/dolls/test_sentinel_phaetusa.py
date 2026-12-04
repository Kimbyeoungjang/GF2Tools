"""Phaetusa: rank reference contract; not full combat coverage."""
import pytest

from ._contract import assert_rank_contract
from ._typed_callback import assert_callback


@pytest.mark.parametrize("rank", range(7))
def test_rank_reference(rank):
    assert_rank_contract(1060, "sentinel_phaetusa", rank)


@pytest.mark.parametrize("rank,root,buff,skill,raw,conditions,root_type", [
    (0, 106008011, 106008012, 106008012, 900, (22, 22, 22), 'rank_auxiliary'),
    (1, 106008011, 106008012, 106008012, 900, (22, 22, 22), 'rank_auxiliary'),
    (2, 106008011, 106008012, 106008012, 900, (22, 22, 22), 'rank_auxiliary'),
    (3, 106008021, 106008012, 106008012, 900, (22, 22, 22), 'rank_auxiliary'),
    (4, 106008021, 106008012, 106008012, 900, (22, 22, 22), 'rank_auxiliary'),
    (5, 106008031, 106008032, 106008032, 1200, (22, 22, 22), 'rank_auxiliary'),
    (6, 106008031, 106008032, 106008032, 1200, (22, 22, 22), 'rank_auxiliary'),
])
def test_observed_typed_callback(rank, root, buff, skill, raw, conditions, root_type):
    assert_callback(1060, rank, root, buff, skill, raw, conditions, root_type)
