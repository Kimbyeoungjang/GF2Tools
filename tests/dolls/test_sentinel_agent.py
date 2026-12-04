"""Agent: rank reference contract; not full combat coverage."""
import pytest

from ._contract import assert_rank_contract
from ._typed_callback import assert_callback


@pytest.mark.parametrize("rank", range(7))
def test_rank_reference(rank):
    assert_rank_contract(1083, "sentinel_agent", rank)


@pytest.mark.parametrize("rank,root,buff,skill,raw,conditions,root_type", [
    (0, 108308011, 108308016, 1083080111, 800, (22, 22), 'rank_auxiliary'),
    (1, 108308011, 108308016, 1083080111, 800, (22, 22), 'rank_auxiliary'),
    (2, 108308011, 108308016, 1083080111, 800, (22, 22), 'rank_auxiliary'),
    (3, 108308021, 108308016, 1083080111, 800, (22, 22), 'rank_auxiliary'),
    (4, 108308021, 108308016, 1083080111, 800, (22, 22), 'rank_auxiliary'),
    (5, 108308031, 108308036, 1083080311, 800, (22, 22), 'rank_auxiliary'),
    (6, 108308031, 108308036, 1083080311, 800, (22, 22), 'rank_auxiliary'),
])
def test_observed_typed_callback(rank, root, buff, skill, raw, conditions, root_type):
    assert_callback(1083, rank, root, buff, skill, raw, conditions, root_type)
