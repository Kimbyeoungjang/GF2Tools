"""Branch-local fixed key ledger: capped stability, next-turn movement and ordered cleanse."""
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.peritya_keys import key_turn
from test_combat_acid_action_matrix_peritya_keys import policy
from test_combat_acid_action_matrix_peritya_movement import setup
from test_combat_acid_action_matrix_support import P, ULT, B, policy as support_policy, execute
from test_combat_acid_action_matrix_order_policy import run
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_vitals import state
from test_combat_acid_action_matrix_toxic import run as spatial_run


def keys(p, ids, *, remainder=0, active=False, pending=False, debuffs=()):
    p['peritya_keys']=dict(key_ids=list(ids),assume_checkpoint_before_battle_start=False,
        assume_base_excludes_key_damage=True,immune_target_ids=[],state=dict(initial_remainder=remainder,
        initial_active_movement_bonus=active,initial_pending_movement_bonus=pending,self_debuff_ids=list(debuffs),
        assume_capped_stability_loss=True,assume_next_turn_movement_bonus=True,assume_ordered_cleanse=True))
    return p


@pytest.mark.parametrize('initial,stability,gain,rest',[(9,8,1,1),(7,8,0,9),(9,0,0,9),(9,1,1,0)])
def test_direct_capped_stability(initial,stability,gain,rest):
    p=keys(policy(P,[]),[202101],remainder=initial)
    before=deepcopy(p)
    m=model(run([condition(1,broken=stability==0,attack=100)],p,{1:state(1000,stability,stability==0)},slots=((1,P,1),)))
    assert m['complete'] and before==p
    path=m['paths'][0]; receipt=path['actions'][0]['peritya_key_state']
    assert receipt['nominal_point_gain']==gain and receipt['applied_point_gain']==gain
    assert path['projected_peritya_key_state']['stability_remainder']==rest
    assert path['projected_resources'][1021]['points']==gain


def test_gain_unlocks_next_turn_cast():
    p=keys(policy(P,[],points=1,cost=1),[202101],remainder=9)
    m=model(run([condition(1,attack=100),condition(2,attack=100)],p,{1:state(1000,8)},slots=((1,P,1),(2,P,1))))
    assert m['complete']
    a,b=m['paths'][0]['actions']
    assert a['peritya_key_state']['applied_point_gain']==1
    assert b['skill_selection']['resources_before'][1021]['points']==1
    assert m['paths'][0]['projected_resources'][1021]['points']==0


def test_support_gain_counts_only_peritya_hit():
    p=keys(support_policy(reorder=False),[202101],remainder=9)
    m=model(execute(p,states={1:state(1000,15)}))
    assert m['complete']; path=m['paths'][0]; a=path['actions'][0]
    assert a['peritya_key_state']['hit_count']==1 and a['peritya_key_state']['capped_stability_loss']==1
    assert a['peritya_key_state']['applied_point_gain']==1
    assert path['projected_resources'][1021]['points']==2


def test_resource_cap_does_not_preserve_consumed_threshold():
    p=keys(policy(P,[],points=6),[202101],remainder=9)
    m=model(run([condition(1)],p,{1:state(1000,10)},slots=((1,P,1),)))
    a=m['paths'][0]['actions'][0]['peritya_key_state']
    assert a['nominal_point_gain']==1 and a['applied_point_gain']==0 and a['stability_remainder']==1


@pytest.mark.parametrize('elapsed,active',[(0,False),(1,True),(2,False),(3,False)])
def test_buff_boundary(elapsed,active):
    assert key_turn((7,False,True,(12,)),elapsed)==(7,active,elapsed==0,(12,))


def test_support_and_own_attack_cleanse_and_buff_next_turn():
    p,sid,g=setup(budget=2,first=True)
    keys(p,[202102,202103],debuffs=(12,13,14,15,16))
    p['klukai_resource']['ultimate_area']['casts'][0]['case_id']=2
    m=model(spatial_run(p,rr=[condition(i,attack=100) for i in (1,2,201)],slots=((1,P,2),(2,sid,1))))
    assert m['complete']; path=m['paths'][0]; a,b=path['actions']
    assert a['peritya_key_state']['removed_debuff_ids']==[12,13]
    assert a['peritya_key_state']['state_after']['pending_next_turn_movement_bonus']==2
    assert b['peritya_support']['movement_state']['budget']==4
    assert b['peritya_key_state']['removed_debuff_ids']==[14,15]
    assert b['peritya_key_state']['movement_bonus']==0
    assert path['projected_peritya_key_state']['self_debuff_ids']==[16]


def test_movement_disables_cleanse():
    p,sid,g=setup(budget=2,first=True,radius=3)
    keys(p,[202102,202103],debuffs=(12,13,14))
    p['klukai_resource']['ultimate_area']['casts'][0]['case_id']=2
    m=model(spatial_run(p,rr=[condition(i,attack=100) for i in (1,2,201)],slots=((1,P,1),(1,sid,1))))
    assert m['complete']; path=m['paths'][0]; a,b=path['actions']
    assert a['movement']['cost']==1
    assert a['peritya_key_state']['removed_debuff_ids']==[] and b['peritya_key_state']['removed_debuff_ids']==[]
    assert path['projected_peritya_key_state']['self_debuff_ids']==[12,13,14]


@pytest.mark.parametrize('bad',['assumption','remainder','duplicate','unowned','no_movement'])
def test_invalid_state(bad):
    p=keys(policy(P,[]),[202101],remainder=1)
    cfg=p['peritya_keys']; s=cfg['state']
    if bad=='assumption': s['assume_capped_stability_loss']=False
    if bad=='remainder': s['initial_remainder']=10
    if bad=='duplicate': s['self_debuff_ids']=[1,1]
    if bad=='unowned': s['initial_active_movement_bonus']=True
    if bad=='no_movement': cfg['key_ids']=[202101,202102]
    with pytest.raises(ValueError): run([condition(1)],p,{1:state(1000,10)},slots=((1,P,1),))


def test_critical_death_skips_support_key_credit():
    p=keys(support_policy(reorder=False),[202101],remainder=9)
    rows=[condition(1,attack=100,critical=None,rate=25),condition(2,attack=10),condition(3,attack=10),condition(201,attack=100)]
    m=model(execute(p,rows,{1:state(125,10),2:state(1000,10)},slots=((1,ULT,1),(1,B,2),(1,P,2))))
    assert m['complete']
    a,b=m['paths']
    assert a['actions'][0]['peritya_key_state']['applied_point_gain']==1
    assert 'peritya_key_state' not in b['actions'][0]
    assert a['projected_resources'][1021]['points']==2
    assert b['projected_resources'][1021]['points']==1


def test_checkpoint_active_bonus_allows_spent_above_base():
    p,sid,g=setup(budget=1,spent=2)
    keys(p,[202102],active=True)
    m=model(spatial_run(p,rr=[condition(i,attack=100) for i in (1,2,201)],slots=((1,sid,1),(1,P,2))))
    assert m['complete']
    assert m['paths'][0]['actions'][0]['peritya_support']['movement_state']['remaining']==1


def test_buff_expires_on_skipped_turn():
    p,sid,g=setup(budget=2,first=True)
    keys(p,[202102])
    p['klukai_resource']['ultimate_area']['casts'][0]['case_id']=2
    m=model(spatial_run(p,rr=[condition(i,attack=100) for i in (1,2,201)],slots=((1,P,2),(3,sid,1))))
    assert m['complete']
    assert m['paths'][0]['actions'][1]['peritya_support']['movement_state']['budget']==2
