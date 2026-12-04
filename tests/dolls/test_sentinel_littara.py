"""Littara: rank reference contract; not full combat coverage."""
import pytest

from ._contract import assert_rank_contract
from ._typed_callback import assert_callback


@pytest.mark.parametrize("rank", range(7))
def test_rank_reference(rank):
    assert_rank_contract(1038, "sentinel_littara", rank)


# Source-verified callbacks; the condition code is not an inferred trigger.
@pytest.mark.parametrize("rank,root,buff,skill,raw,conditions", [
    (0, 10380801, 10380801, 103808011, 300, (17,)),
    (1, 10380801, 10380801, 103808011, 300, (17,)),
    (2, 10380801, 10380801, 103808011, 300, (17,)),
    (3, 10380802, 10380802, 103808022, 500, (17,)),
    (4, 10380802, 10380802, 103808022, 500, (17,)),
    (5, 10380802, 10380802, 103808022, 500, (17,)),
    (6, 10380803, 10380803, 103808031, 500, (17,)),
])
def test_observed_typed_callback(rank, root, buff, skill, raw, conditions):
    assert_callback(1038, rank, root, buff, skill, raw, conditions)
