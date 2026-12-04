"""Tololo: rank reference contract; not full combat coverage."""
import pytest

from ._contract import assert_rank_contract


@pytest.mark.parametrize("rank", range(7))
def test_rank_reference(rank):
    assert_rank_contract(1025, "sentinel_tololo", rank)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('points',[0,6])
def test_dummy_extra_action_checkpoint(rank,points):
    from gfl2tool.services.doll_combat.dummy_validation import select_dummy_path
    from test_batch_search import tololo_config
    from test_combat_dummy_validation import fixture
    from test_combat_dummy_state_validation import compare,obs
    protocol=fixture()['protocol']
    chosen=select_dummy_path(scenario=tololo_config(rank,points),path=[dict(turn=1,unit_id=1,action_id='tololo')],protocol=protocol)
    args=dict(protocol=protocol,scenario=chosen['scenario'])
    out=compare(args,[obs(3,'extra_action_granted',bool(points))])
    assert out['matched_count']==1


@pytest.mark.parametrize('rank',range(7))
def test_dedicated_attack_stability(rank):
    from test_team_sequence import run,turn,action,attack
    from test_team_stability import gauge,loss
    from test_team_followup_mechanics import member
    sid=10250701 if rank<2 else 10250702
    es=[turn(),gauge(target=9),action(3),attack(4,3,'physical' if rank<2 else 'water',sid,rank),loss(5,trigger_hit=4,command_index=2,current_after=5)]
    out=run(es,[member(3,1025,rank)],[dict(unit_id=3,initial_points=0,initial_stacks=0)])
    assert out['stability_receipts'][0]['nominal_receipt']['raw_value']==3
    assert out['stability_states'][9]['current']==5


def test_external_gain_is_not_independent_dummy_validation():
    from test_team_sequence import turn,action,attack
    from test_team_followup_mechanics import member
    from test_combat_dummy_validation import fixture
    from test_combat_dummy_state_validation import compare,obs
    args=fixture([turn(),action(2),attack(3,2,'physical',10250702,2,other_confirmed_gain=1)], [member(3,1025,2)])
    args['scenario']['tololo_initial']=[dict(unit_id=3,initial_points=0,initial_stacks=0)]
    out=compare(args,[obs(3,'points',3),obs(3,'extra_action_granted',False),obs(3,'stacks',0)])
    assert out['matched_count']==3 and out['declared_or_mixed_count']==3
    assert out['reviewed_transition_match_count']==0
    assert out['results'][0]['provenance']=='declared_mixed_external_gain'


@pytest.mark.parametrize('killed',[True,False])
def test_tololo_declared_kill_cross_check(killed):
    from test_combat_enemy_state import start,loss
    from test_team_sequence import turn,regular,support,run,event,action,attack as tololo_attack
    events=[turn(),start(),action(3),tololo_attack(4,target_killed=killed),loss(5,4,hp=1000 if killed else 100)]
    assert run(events)['enemy_hit_receipts'][0]['observed_killed']==killed
    events[-1]=loss(5,4,hp=100 if killed else 1000)
    with pytest.raises(ValueError): run(events)

