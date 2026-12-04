"""Nagant: rank reference contract; not full combat coverage."""
import pytest

from ._contract import assert_rank_contract
from ._typed_callback import assert_callback


@pytest.mark.parametrize("rank", range(7))
def test_rank_reference(rank):
    assert_rank_contract(1026, "support_nagant", rank)


# Source-verified callbacks; the condition code is not an inferred trigger.
@pytest.mark.parametrize("rank,root,buff,skill,raw,conditions", [
    (0, 10260801, 102608014, 102608014, 500, (13,)),
    (1, 10260801, 102608014, 102608014, 500, (13,)),
    (2, 10260801, 102608014, 102608014, 500, (13,)),
    (3, 10260801, 102608014, 102608014, 500, (13,)),
    (4, 10260801, 102608014, 102608014, 500, (13,)),
    (5, 10260802, 102608024, 102608024, 800, (13,)),
    (6, 10260803, 102608034, 102608034, 800, (13,)),
])
def test_observed_typed_callback(rank, root, buff, skill, raw, conditions):
    assert_callback(1026, rank, root, buff, skill, raw, conditions)
