"""Sabrina: rank reference contract; not full combat coverage."""
import pytest

from ._contract import assert_rank_contract
from ._typed_callback import assert_callback


@pytest.mark.parametrize("rank", range(7))
def test_rank_reference(rank):
    assert_rank_contract(1029, "bulwark_sabrina", rank)


# Source-verified callbacks; the condition code is not an inferred trigger.
@pytest.mark.parametrize("rank,root,buff,skill,raw,conditions", [
    (0, 10290401, 102904011, 102904012, 800, (22, 22, 22, 22)),
    (1, 10290401, 102904011, 102904012, 800, (22, 22, 22, 22)),
    (2, 10290401, 102904011, 102904012, 800, (22, 22, 22, 22)),
    (3, 10290401, 102904011, 102904012, 800, (22, 22, 22, 22)),
    (4, 10290402, 102904021, 102904022, 800, (22, 22, 22, 22)),
    (5, 10290403, 102904031, 102904022, 800, (22, 22, 22, 22)),
    (6, 10290403, 102904031, 102904022, 800, (22, 22, 22, 22)),
])
def test_observed_typed_callback(rank, root, buff, skill, raw, conditions):
    assert_callback(1029, rank, root, buff, skill, raw, conditions)
