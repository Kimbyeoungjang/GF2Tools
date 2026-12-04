"""Daiyan: rank reference contract; not full combat coverage."""
import pytest

from ._contract import assert_rank_contract


@pytest.mark.parametrize("rank", range(7))
def test_rank_reference(rank):
    assert_rank_contract(1032, "vanguard_daiyan", rank)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('count',[0,1,4])
def test_affine_stability_at_hit(rank,count):
    from gfl2tool.services.doll_combat.profile import _rank_catalog
    from test_team_followup_mechanics import member,turn,daiyan_start,daiyan_attack,run
    from test_team_stability import gauge,loss
    for row in _rank_catalog()[0][1032,rank]:
        sid=row['skill_id']
        if sid not in (10320101,10320401,10320402,10320403,10320501,10320502):
            continue
        events=[turn(),daiyan_start(2,3,0),gauge(3,target=9),daiyan_attack(4,rank,count,sid),loss(5,trigger_hit=4,current_after=7)]
        out=run(events,[member(1,1032,rank)])
        rec=out['stability_receipts'][0]['nominal_receipt']
        assert rec['raw_value']==(1 if sid==10320101 else 2)+4*count
        assert rec['confirmed_raw_input']==count and rec['source_skill_id']==sid
        assert not rec['automatic_rule_confirmed']
        assert out['stability_states'][9]['current']==7
        assert out['expected_total']==run(events[:-1],[member(1,1032,rank)])['expected_total']
        with pytest.raises(ValueError,match='일차식 안정 명령'):
            run(events[:-1]+[dict(events[-1],command_index=0)],[member(1,1032,rank)])


def test_affine_stability_uses_hit_selection_not_later_stacks():
    from test_team_followup_mechanics import member,turn,daiyan_start,daiyan_attack,daiyan_stack,run
    from test_team_stability import gauge,loss
    events=[turn(),daiyan_start(2,3,0),gauge(3,target=9),daiyan_attack(4,0,2),
            daiyan_stack(5,'confirmed_action_start'),loss(6,trigger_hit=4,current_after=1)]
    out=run(events,[member(1,1032,0)])
    assert out['stability_receipts'][0]['nominal_receipt']['raw_value']==9
    assert out['daiyan_states'][1]['ordinary']==4
    with pytest.raises(ValueError):
        run(events+[loss(7,trigger_hit=4,current_after=0)],[member(1,1032,0)])
