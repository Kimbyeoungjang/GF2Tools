"""Peritya: rank reference contract; not full combat coverage."""
import pytest

from ._contract import assert_rank_contract


@pytest.mark.parametrize("rank", range(7))
def test_rank_reference(rank):
    assert_rank_contract(1021, "sentinel_peritya", rank)


@pytest.mark.parametrize('rank',range(7))
def test_dummy_cooldown_reduction_checkpoint(rank):
    from test_team_resources import init,cast,h,link,m,start
    from test_combat_dummy_validation import fixture
    from test_combat_dummy_state_validation import compare,obs
    from gfl2tool.services.doll_combat.profile import _rank_catalog
    sid=next(r['skill_id'] for r in _rank_catalog()[0][1021,rank] if r['skill_id'] in (10210701,10210702))
    args=fixture([init(1,1,[(sid,0)]),start(2),cast(3,1,sid,cooldown=4),h(4,1,sid,rank),h(5,1,sid,rank,target=98),link(6,1,3,[4,5],True)],[m(1,1021,rank)])
    out=compare(args,[obs(3,'cooldown',4,sid),obs(6,'cooldown',2,sid)])
    assert out['matched_count']==2 and out['results'][1]['provenance']=='reviewed_receipt_transition'


from copy import deepcopy
from ._followup_state import peritya
from test_observed_summon_callbacks import replay
from test_team_resources import cast


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('after',[2,3,6])
def test_peritya_state_and_next_cast(rank,after):
    ms,es=peritya(rank,after)
    original=deepcopy(es)
    out=replay(es+[cast(6,1,10210101,spent=after)],ms)
    r=out['observed_callback_attacks'][0]['followup_state_receipt']
    assert r['potential']['raw_operand']==1
    assert r['potential']['observed_gain']==after-2
    assert not r['potential']['nominal_gain_confirmed']
    assert not out['team_resource_wasted_gain_complete'][1]
    assert out['team_observed_followup_gains']==[r['potential']]
    assert out['team_resource_states'][1]['remaining_points']==0
    assert out['stability_states'][9]==dict(maximum=10,current=0,broken=True)
    assert r['stability']['nominal_receipt']['raw_value']==1
    assert es==original
    assert out['expected_total']==replay(es[:4],ms)['expected_total']




@pytest.mark.parametrize('rank',range(7))
def test_callback_target_hp_snapshot_after_trigger(rank):
    from test_combat_callback_equipment import context,gear_context,GEAR_STATE
    from test_observed_summon_callbacks import LOTTA,turn,area,callback
    from test_team_equipment import gear
    from test_combat_enemy_state import start as enemy_start,loss
    # First hit has its own HP observation; the callback uses the new HP.
    ctx=gear_context(GEAR_STATE|dict(fixed_damage_triggered=False))
    ctx['equipment']['derive_observed']=True
    ref=dict(buff_id=102108036,skill_id=102108031) if rank==6 else {}
    es=[gear(w=5103731),turn(2),enemy_start(3,target=9,hp=1000,shield=0),area(4),
        loss(5,4,9,hp=600,shield=0),callback(6,trigger_hit=4,**context(callback_effect_context=ctx),**ref)]
    ms=[dict(unit_id=1,doll_id=1021,rank=rank),LOTTA]
    out=replay(es,ms)
    r=out['observed_callback_attacks'][0]['callback_effect_receipt']['equipment_receipt']
    assert r['state']['target_hp_permille']==400
    assert r['applied_effects']['crit_damage_bonus_pp']==20
    with pytest.raises(ValueError): replay(es[:4]+[es[-1]],ms)
