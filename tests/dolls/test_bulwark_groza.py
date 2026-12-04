"""Groza: rank reference contract; not full combat coverage."""
import pytest

from ._contract import assert_rank_contract
from ._typed_callback import assert_callback


@pytest.mark.parametrize("rank", range(7))
def test_rank_reference(rank):
    assert_rank_contract(1017, "bulwark_groza", rank)


# Source-verified callbacks; the condition code is not an inferred trigger.
@pytest.mark.parametrize("rank,root,buff,skill,raw,conditions", [
    (0, 10170801, 101708016, 101708016, 800, (22, 22, 22, 22)),
    (1, 10170801, 101708016, 101708016, 800, (22, 22, 22, 22)),
    (2, 10170801, 101708016, 101708016, 800, (22, 22, 22, 22)),
    (3, 10170801, 101708016, 101708016, 800, (22, 22, 22, 22)),
    (4, 10170802, 101708016, 101708016, 800, (22, 22, 22, 22)),
    (5, 10170802, 101708016, 101708016, 800, (22, 22, 22, 22)),
    (6, 10170803, 101708016, 101708016, 800, (22, 22, 22, 22)),
])
def test_observed_typed_callback(rank, root, buff, skill, raw, conditions):
    assert_callback(1017, rank, root, buff, skill, raw, conditions)
