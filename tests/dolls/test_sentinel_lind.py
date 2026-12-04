"""Lind: rank reference contract; not full combat coverage."""
import pytest

from ._contract import assert_rank_contract
from ._typed_callback import assert_callback


@pytest.mark.parametrize("rank", range(7))
def test_rank_reference(rank):
    assert_rank_contract(1059, "sentinel_lind", rank)


# Source-verified callbacks; the condition code is not an inferred trigger.
@pytest.mark.parametrize("rank,root,buff,skill,raw,conditions", [
    (0, 10590801, 105908011, 105908012, 800, (21,)),
    (1, 10590801, 105908011, 105908012, 800, (21,)),
    (2, 10590801, 105908011, 105908012, 800, (21,)),
    (3, 10590803, 105908031, 105908032, 1200, (21,)),
    (4, 10590803, 105908031, 105908032, 1200, (21,)),
    (5, 10590803, 105908031, 105908032, 1200, (21,)),
    (6, 10590803, 105908031, 105908032, 1200, (21,)),
])
def test_observed_typed_callback(rank, root, buff, skill, raw, conditions):
    assert_callback(1059, rank, root, buff, skill, raw, conditions)
