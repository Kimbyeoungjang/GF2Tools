"""Sharkry: rank reference contract; not full combat coverage."""
import pytest

from ._contract import assert_rank_contract


@pytest.mark.parametrize("rank", range(7))
def test_rank_reference(rank):
    assert_rank_contract(1022, "sentinel_sharkry", rank)


@pytest.mark.parametrize('rank',range(7))
def test_status_forecast_rank_and_cap(rank):
    from ._status_forecast import assert_forecast_cap, assert_forecast_buff
    assert_forecast_cap(1022,rank,800,3,10220904)
    assert_forecast_buff(1022,rank,800)


@pytest.mark.parametrize('rank',range(7))
def test_observed_callback_state(rank):
    from ._followup_state import assert_status_state_observation
    assert_status_state_observation(1022,rank)
