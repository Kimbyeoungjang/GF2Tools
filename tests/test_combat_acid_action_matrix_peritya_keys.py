"""Source-backed fixed key research, separated from unverified event timing."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.peritya_keys import key_event, validate_keys
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_order_policy import run
from test_combat_acid_action_matrix_skill_policy import rule
from test_combat_acid_vitals import state
from test_combat_peritya_support import config, snap
from test_combat_klukai_allies import fixture, result


def policy(sid, keys, *, points=0, cost=0, immune=(), start=True):
    return dict(objective='effective_hp_loss_then_expected_kills',assume_fixed_primary_slots=True,
        assume_no_other_resource_or_trigger_changes=True,units=[dict(doll_id=1021,point_cap=6,
        initial_points=points,turn_gain=0,turn_cooldown_tick=1,skills=[rule(sid,cost)])],choices=[],
        peritya_keys=dict(key_ids=list(keys),assume_checkpoint_before_battle_start=start,
        assume_base_excludes_key_damage=True,immune_target_ids=list(immune)))


def execute(sid, keys, **kw):
    p=policy(sid,keys,**kw)
    before=deepcopy(p)
    r=run([condition(1,attack=100)],p,{1:state(1000,10)},slots=((1,sid,1),))
    assert p==before and not r['damage_scoring']
    return r,model(r)


@pytest.mark.parametrize('start,points,expected',[(True,0,3),(True,5,6),(False,1,1)])
def test_start_key(start,points,expected):
    r,m=execute(10210401,[202105],start=start,points=points)
    assert m['complete'] and r['skill_policy']['initial_resources'][1021]['points']==expected
    assert m['paths'][0]['projected_resources'][1021]['points']==expected


def test_start_key_unlocks_cost():
    _,m=execute(10210401,[202105],cost=3)
    assert m['complete'] and m['paths'][0]['projected_resources'][1021]['points']==0


@pytest.mark.parametrize('sid,keys,immune,expected',[(10210701,[202104],[1],103),(10210711,[202104],[1],103),(10210701,[202104],[],90),(10210701,[],[1],90),(10210401,[202104],[1],100)])
def test_displacement_bonus(sid,keys,immune,expected):
    _,m=execute(sid,keys,immune=immune)
    assert m['complete'] and m['paths'][0]['actions'][0]['hits'][0]['predicted_damage']==expected


@pytest.mark.parametrize('sid,keys,expected',[(10210501,[],1),(10210501,[202106],5),(10210502,[202106],5),(10210511,[202106],5),(10210512,[202106],5)])
def test_stability_primary_no_double_count(sid,keys,expected):
    _,m=execute(sid,keys)
    hit=m['paths'][0]['actions'][0]['hits'][0]
    assert m['complete'] and hit['nominal_stability_argument']==expected and hit['after']['stability']==10-expected


@pytest.mark.parametrize('remainder,damage,gain,rest',[(0,9,0,9),(9,1,1,0),(8,25,3,3),(0,0,0,0)])
def test_key_event_threshold(remainder,damage,gain,rest):
    r=key_event(validate_keys([202101]),remainder=remainder,stability_damage=damage,remaining_movement=3,moved_before=False,action_end=True,self_debuff_ids=[])
    assert (r['nominal_point_gain'],r['stability_remainder'])==(gain,rest)


@pytest.mark.parametrize('moved,end,remaining,buff,removed',[(False,True,2,2,[3,1]),(True,True,2,2,[]),(False,False,2,0,[3,1]),(False,True,0,0,[3,1])])
def test_key_event_buff_and_cleanse(moved,end,remaining,buff,removed):
    r=key_event(validate_keys([202102,202103]),remainder=0,stability_damage=1,remaining_movement=remaining,moved_before=moved,action_end=end,self_debuff_ids=[3,1,2])
    assert r['movement_bonus']==buff and r['movement_buff_duration']==int(bool(buff)) and r['removed_debuff_ids']==removed


def test_explicit_observation_receipt():
    s=fixture(ally_rank=0)
    a=snap(2,[91],points=dict(before=4,after=5))
    a['key_state']=dict(remainder=8,stability_damage=3,action_end=True,self_debuff_ids=[12,13,14])
    s['peritya_observations']=[config([a],keys=[202101,202102,202103])]
    before=deepcopy(s)
    r=result(s)['support_observations']['ally_attacks'][0]['peritya_candidate']['key_state_receipt']
    assert s==before and r['nominal_point_gain']==1 and r['stability_remainder']==1 and r['movement_bonus']==2 and r['removed_debuff_ids']==[12,13]


@pytest.mark.parametrize('keys',[[202101],[202102],[202103],[202104,202104],[202104,202105,202106,202101],[True],[999]])
def test_invalid_automatic_keys(keys):
    with pytest.raises(ValueError): execute(10210401,keys)
