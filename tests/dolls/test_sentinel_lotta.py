"""Lotta: rank reference contract; not full combat coverage."""
import pytest

from ._contract import assert_rank_contract
from ._typed_callback import assert_callback


@pytest.mark.parametrize("rank", range(7))
def test_rank_reference(rank):
    assert_rank_contract(1041, "sentinel_lotta", rank)


# Source-verified callbacks; the condition code is not an inferred trigger.
@pytest.mark.parametrize("rank,root,buff,skill,raw,conditions", [
    (0, 10410801, 10410801, 10410811, 500, (19, 19)),
    (1, 10410801, 10410801, 10410811, 500, (19, 19)),
    (2, 10410802, 10410802, 10410821, 500, (19, 19)),
    (3, 10410802, 10410802, 10410821, 500, (19, 19)),
    (4, 10410803, 10410803, 10410831, 500, (19, 19)),
    (5, 10410803, 10410803, 10410831, 500, (19, 19)),
    (6, 10410803, 10410803, 10410831, 500, (19, 19)),
])
def test_observed_typed_callback(rank, root, buff, skill, raw, conditions):
    assert_callback(1041, rank, root, buff, skill, raw, conditions)
