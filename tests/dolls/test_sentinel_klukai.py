"""Klukai: rank reference contract; not full combat coverage."""
import pytest

from ._contract import assert_rank_contract


@pytest.mark.parametrize("rank", range(7))
def test_rank_reference(rank):
    assert_rank_contract(1052, "sentinel_klukai", rank)


@pytest.mark.parametrize('rank',range(7))
def test_unmodeled_parent_damage_is_not_full_battle(rank):
    from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
    from test_team_followup_mechanics import REV,SEQUENCE_MODEL,member,turn,recast_parent,recast,end
    out=replay_damage_ledger(revision=REV,members=[member(1,1052,rank)],model=SEQUENCE_MODEL,
                             tololo_initial=[],events=[turn(),recast_parent(2,rank),recast(3,rank),end(4)])
    assert out['total']['categories']['engine_hit']['expected_subtotal']==1100
    assert 'klukai_parent_damage_excluded' in out['coverage_flags']
    assert not out['full_battle_confirmed']


@pytest.mark.parametrize('rank',range(7))
def test_recast_uses_child_stability_operand(rank):
    from test_team_followup_mechanics import member,turn,recast_parent,recast,end,run
    from test_team_stability import gauge,loss
    cmd=1 if rank<3 else 3
    events=[turn(),gauge(target=9),recast_parent(3,rank),recast(4,rank,3),loss(5,trigger_hit=4,command_index=cmd,current_after=6),end(6,3)]
    out=run(events,[member(1,1052,rank)])
    ref=out['stability_receipts'][0]['nominal_receipt']
    assert ref['source_skill_id']==events[3]['hit']['selection']['skill_id'] and ref['raw_value']==2
    events[4]['command_index']=3 if cmd==1 else 1
    with pytest.raises(ValueError): run(events,[member(1,1052,rank)])
