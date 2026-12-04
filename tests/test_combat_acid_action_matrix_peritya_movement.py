"""Peritya shared-turn movement: isolated conditional bonus and resource ledger."""
from copy import deepcopy
import pytest
from test_combat_acid_action_matrix_allies import configure, go
from test_combat_acid_action_matrix_support import P
from test_combat_acid_action_matrix_toxic import run
from test_combat_acid_action_matrix_dynamic import model, condition

def setup(*, budget=3, spent=0, rank=5, first=False, radius=8, support=8, ally=(2,7)):
    p,sid,g=configure(ally=ally,budget=budget,radius=radius,support=support)
    cfg=p['peritya_support']
    cfg['rank']=rank
    del cfg['assume_fixed_eligibility_and_movement']
    cfg['movement_state']=dict(initial_spent=spent,assume_shared_turn_budget=True,assume_reset_each_turn=True,
        assume_base_and_terms_exclude_movement_bonus=True)
    cfg['rules']=[dict(source_case_id=2 if first else 1,case_id=201)]
    return p,sid,g

@pytest.mark.parametrize('budget,spent,damage,gain',[(0,0,50,3),(1,0,55,3),(2,0,60,3),(3,0,65,3),(8,0,65,3),(3,1,60,1),(3,3,50,1)])
def test_support_damage_and_gain(budget,spent,damage,gain):
    p,sid,g=setup(budget=budget,spent=spent)
    saved=deepcopy(p)
    m=go(p,sid,support_input=True)
    assert m['complete'] and p==saved
    a=m['paths'][0]['actions'][0]
    assert a['hits'][1]['predicted_damage']==damage
    r=a['peritya_support']
    assert r['nominal_gain']==gain and r['movement_state']['remaining']==budget-spent

def test_walk_before_support_uses_actual_cost():
    p,sid,g=setup(budget=2,first=True,radius=3)
    m=go(p,sid,ally_first=True,support_input=True)
    assert m['complete']
    a,b=m['paths'][0]['actions']
    assert a['movement']['cost']==1
    assert b['peritya_support']['movement_state']['remaining']==1
    assert b['peritya_support']['nominal_gain']==1
    assert b['hits'][1]['predicted_damage']==55

def test_out_of_range_not_applied():
    p,sid,g=setup(support=3)
    m=go(p,sid)
    assert m['complete']
    r=m['paths'][0]['actions'][0]['peritya_support']
    assert not r['fired'] and r['nominal_gain']==0

@pytest.mark.parametrize('bad',['spent','fixed','manual','assumption','boolean'])
def test_invalid_movement_mode(bad):
    p,sid,g=setup()
    c=p['peritya_support']
    if bad=='spent': c['movement_state']['initial_spent']=4
    if bad=='fixed': c['assume_fixed_eligibility_and_movement']=True
    if bad=='manual': c['rules'][0]['moved_before']=False
    if bad=='assumption': c['movement_state']['assume_base_and_terms_exclude_movement_bonus']=False
    if bad=='boolean': c['movement_state']['initial_spent']=True
    with pytest.raises(ValueError): go(p,sid,support_input=True)

def test_rank_zero_has_no_stationary_bonus():
    p,sid,g=setup(rank=0)
    m=go(p,sid,support_input=True)
    assert m['complete']
    assert m['paths'][0]['actions'][0]['peritya_support']['nominal_gain']==1


def test_next_turn_resets_spent_and_keeps_position():
    p,sid,g=setup(budget=3,spent=2,first=True)
    p['klukai_resource']['ultimate_area']['casts'][0]['case_id']=2
    m=model(run(p,rr=[condition(i,attack=100) for i in (1,2,201)],
        slots=((1,P,2),(2,sid,1))))
    assert m['complete']
    a,b=m['paths'][0]['actions']
    assert b['peritya_support']['movement_state']['spent']==0
    assert b['peritya_support']['nominal_gain']==3 and b['hits'][1]['predicted_damage']==65
    assert b['peritya_support']['range_check']['origin']==a['movement']['destination']

def test_initial_spent_limits_remaining_walk():
    p,sid,g=setup(budget=1,spent=1,first=True,radius=3)
    m=go(p,sid,ally_first=True,support_input=True)
    assert not m['complete']

def test_leap_area_uses_same_bonus_once_per_hit_and_gain_once():
    p,sid,g=setup(budget=3)
    cfg=p['peritya_support']; del cfg['assume_no_leap']
    cfg.update(initial_used=2,assume_leap_declared_area=True)
    cfg['rules'][0].update(leap_case_id=221,leap_area_hits=[dict(case_id=231,target_id=2)])
    m=model(run(p,rr=[condition(i,attack=100) for i in (1,2,221,231)],slots=((1,sid,1),(1,P,3))))
    assert m['complete']
    a=m['paths'][0]['actions'][0]
    assert [h['predicted_damage'] for h in a['hits'][1:]]==[65,65]
    assert a['peritya_support']['nominal_gain']==3 and a['peritya_support']['used_after']==3

def test_bonus_before_critical_rounding():
    p,sid,g=setup(budget=1)
    m=model(run(p,rr=[condition(1,attack=100),condition(2,attack=100),
        condition(201,attack=101,critical=None,rate=50)],slots=((1,sid,1),(1,P,2))))
    assert m['complete']
    assert [a['actions'][0]['hits'][1]['predicted_damage'] for a in m['paths']]==[55,83]
