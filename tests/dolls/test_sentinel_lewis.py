"""Lewis: rank reference contract; not full combat coverage."""
import pytest

from ._contract import assert_rank_contract
from ._typed_callback import assert_callback


@pytest.mark.parametrize("rank", range(7))
def test_rank_reference(rank):
    assert_rank_contract(1062, "sentinel_lewis", rank)


@pytest.mark.parametrize("rank,root,buff,skill,raw,conditions,root_type", [
    (0, 106208011, 10620801, 10620811, 1100, (22, 22, 22, 22), 'rank_auxiliary'),
    (1, 106208021, 10620802, 10620812, 1300, (22, 22, 22, 22), 'rank_auxiliary'),
    (2, 106208021, 10620802, 10620812, 1300, (22, 22, 22, 22), 'rank_auxiliary'),
    (3, 106208021, 10620802, 10620812, 1300, (22, 22, 22, 22), 'rank_auxiliary'),
    (4, 106208021, 10620802, 10620812, 1300, (22, 22, 22, 22), 'rank_auxiliary'),
    (5, 106208021, 10620802, 10620812, 1300, (22, 22, 22, 22), 'rank_auxiliary'),
    (6, 106208031, 10621803, 10621813, 1400, (22, 22, 22, 22), 'rank_auxiliary'),
])
def test_observed_typed_callback(rank, root, buff, skill, raw, conditions, root_type):
    assert_callback(1062, rank, root, buff, skill, raw, conditions, root_type)
