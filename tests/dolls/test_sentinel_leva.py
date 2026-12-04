"""Leva: rank reference contract; not full combat coverage."""
import pytest

from ._contract import assert_rank_contract


@pytest.mark.parametrize("rank", range(7))
def test_rank_reference(rank):
    assert_rank_contract(1056, "sentinel_leva", rank)


@pytest.mark.parametrize('rank',range(7))
def test_status_forecast_rank_and_cap(rank):
    from ._status_forecast import assert_forecast_cap, assert_forecast_buff
    assert_forecast_cap(1056,rank,600,2 if rank==0 else 3,105601011 if rank==0 else 105601012)
    assert_forecast_buff(1056,rank,600)


@pytest.mark.parametrize('rank',range(7))
def test_observed_callback_state(rank):
    from ._followup_state import assert_status_state_observation
    assert_status_state_observation(1056,rank)
