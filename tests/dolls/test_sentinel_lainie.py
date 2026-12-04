"""Lainie: rank reference contract; not full combat coverage."""
import pytest

from ._contract import assert_rank_contract


@pytest.mark.parametrize("rank", range(7))
def test_rank_reference(rank):
    assert_rank_contract(1058, "sentinel_lainie", rank)


@pytest.mark.parametrize('rank',range(7))
def test_dummy_summon_upkeep_checkpoint(rank):
    from test_team_survival import e,m,start,cases
    from test_combat_dummy_validation import fixture
    from test_combat_dummy_state_validation import compare,obs
    _,sid,(gain,upkeep)=next(row for row in cases('summon') if row[0]==rank)
    args=fixture([start(),e(2,'lainie_state_start',unit_id=1,initial_points=upkeep+1-gain,point_cap=6,initial_summon_present=False),
                  e(3,'lainie_summon',unit_id=1,skill_id=sid),start(4,2),
                  e(5,'lainie_round_end',unit_id=1,round=1,observed_remaining_if_shortfall=None),
                  e(6,'lainie_round_end',unit_id=1,round=2,observed_remaining_if_shortfall=0)],
                 [m(1,1058,rank)],turns=2)
    out=compare(args,[obs(3,'points',upkeep+1),obs(3,'summon_present',True),obs(5,'points',1),obs(6,'summon_present',False),obs(6,'points',0)])
    assert out['matched_count']==5 and out['reviewed_transition_match_count']==4
    assert out['results'][-1]['provenance']=='declared_shortfall_observation'
    assert out['results'][2]['provenance']=='reviewed_dedicated_transition'
