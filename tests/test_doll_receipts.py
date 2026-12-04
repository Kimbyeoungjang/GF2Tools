from decimal import Decimal
from copy import deepcopy
import pytest
from gfl2tool.services.doll_combat.mechanics import resolve_doll_mechanics
from gfl2tool.services.doll_combat.profile import doll_combat_catalog, doll_combat_profile
from gfl2tool.services.doll_combat.damage import compare_doll_skill_damage

REV='1216453'
def run(doll, rank, kind, state):
    return resolve_doll_mechanics(revision=REV,doll_id=doll,rank=rank,mechanic=kind,state=state)['result']
def attack(occ=1,sid=10250702,buffs=3,weak=False,kill=False,other=0):
    return dict(event='confirmed_attack_end',occurrence=occ,skill_id=sid,own_buff_count=buffs,weakness_hit=weak,target_killed=kill,other_confirmed_gain=other)
def potential(rank, points, events, stacks=0):
    return run(1025,rank,'potential_replay',dict(initial_points=points,initial_stacks=stacks,events=events))
@pytest.mark.parametrize('rank,sid,count,gain,element,bonus',[(0,10250701,1,0,'physical',0),(0,10250701,2,2,'physical',20),(0,10250701,3,2,'physical',20),(2,10250702,2,2,'physical',20),(2,10250702,3,3,'water',20)])
def test_tololo_gain(rank,sid,count,gain,element,bonus):
    result=potential(rank,0,[attack(sid=sid,buffs=count)])
    assert result['points']==gain
    row=result['events'][0]
    assert row['raw_coefficient']==1300 and row['skill_displayed_element']==element and row['skill_displayed_damage_bonus_percent']==bonus
@pytest.mark.parametrize('rank,sid,weak,gain',[(0,10250501,True,2),(0,10250501,False,0),(6,10250502,True,2)])
def test_blackhole(rank,sid,weak,gain):
    assert potential(rank,0,[attack(sid=sid,weak=weak)])['points']==gain

def test_extra_action():
    rows=[dict(event='confirmed_battle_start',occurrence=1),dict(event='confirmed_action_start',occurrence=2,extra_action=False),attack(3),dict(event='confirmed_action_start',occurrence=4,extra_action=True)]
    r=potential(6,3,rows)
    assert r['events'][0]['points_after']==6 and r['events'][1]['random_buff_count']==3
    assert r['events'][2]['consumed']==6 and r['events'][2]['overflow']==3 and r['events'][2]['extra_action_granted']
    assert r['points']==0 and not r['extra_action_pending'] and r['events'][3]['random_buff_count']==0
@pytest.mark.parametrize('rank,rate',[(0,24),(4,24),(5,40),(6,40)])
def test_water_stack_cap(rank,rate):
    r=potential(rank,0,[dict(event='confirmed_ally_water_damage',occurrence=i) for i in range(1,12)])
    assert r['stacks']==8 and r['events'][-1]['displayed_crit_rate_pp']==rate and r['events'][-1]['displayed_crit_damage_pp']==rate

def test_kill_gain():
    assert potential(6,0,[attack(sid=10250403,kill=True)])['points']==1
@pytest.mark.parametrize('events',[[attack(),attack(1)], [attack(),attack(2)], [dict(event='confirmed_action_start',occurrence=1,extra_action=True)], [attack(sid=10250701)], [attack(buffs=True)]])
def test_invalid_potential(events):
    with pytest.raises(ValueError): potential(6,6,events)

def turn(n=1,occ=1): return dict(event='confirmed_turn_start',turn=n,occurrence=occ)
def support(occ): return dict(event='confirmed_support_attack',occurrence=occ,ally_single_damage=True,in_range=True)
def ultimate(occ,sid=10270403,full=True): return dict(event='confirmed_ultimate',occurrence=occ,skill_id=sid,full_potential=full)
def q(rank,events):return run(1027,rank,'support_replay',dict(events=events))
@pytest.mark.parametrize('rank,sid',[(0,10270401),(4,10270402),(6,10270403)])
def test_support_limit(rank,sid):
    r=q(rank,[turn(),support(2),ultimate(3,sid),support(4),support(5),support(6),turn(2,7),support(8)])
    assert r['events'][5]['used']==4 and r['events'][5]['remaining']==0 and r['nominal_point_gain']==5
    assert r['events'][-1]['limit']==3 and r['events'][-1]['raw_coefficient']==900 and r['events'][-1]['nominal_stability_damage']==2
@pytest.mark.parametrize('events',[[support(1)],[turn(),support(2),support(3),support(4),support(5)],[turn(),ultimate(2),ultimate(3)],[turn(),support(2)|{'in_range':False}],[turn(),ultimate(2,10270401)],[turn(),turn(1,2)]])
def test_support_invalid(events):
    with pytest.raises(ValueError):q(6,events)

def vector(sid=10440502,targets=(1,2,3),burn=True,attack=3000):
    return dict(skill_id=sid,panel=dict(attack=3000,crit_rate=100,crit_damage=150),main_hit=dict(target_defense=0,weakness_count=0,cover_multiplier=1,effects=dict(attack_buff_percent=0,crit_rate_bonus_pp=0,crit_damage_bonus_pp=0,damage_bonus_percent=0,fixed_damage=0)),burn_debuff_confirmed=burn,fixed_target_ids=list(targets),effective_attack_at_fixed_event=attack)
@pytest.mark.parametrize('rank,sid,burn,targets,direct,fixed',[(0,10440501,True,[1,2],5400,3000),(0,10440501,False,[],5400,0),(3,10440502,False,[1,2,3],6750,7200)])
def test_vector(rank,sid,burn,targets,direct,fixed):
    state=vector(sid,targets,burn);before=deepcopy(state)
    r=run(1044,rank,'fixed_splash',state)
    assert r['direct_hit']['expected_damage']==direct and r['nominal_fixed_total']==fixed and state==before
@pytest.mark.parametrize('patch',[{'fixed_target_ids':[1,1]},{'fixed_target_ids':[True]},{'effective_attack_at_fixed_event':-1},{'skill_id':10440501}])
def test_vector_invalid(patch):
    with pytest.raises(ValueError):run(1044,6,'fixed_splash',vector()|patch)

def test_vector_conditional():
    with pytest.raises(ValueError):run(1044,0,'fixed_splash',vector(10440501,[1],False))

def test_special_profile_and_guard():
    catalog=doll_combat_catalog(revision=REV)['dolls']
    assert sum(bool(set(r['reviewed_mechanics']) & {'critical_chain','stack_replay','recast_eligibility','potential_replay','support_replay','fixed_splash'}) for r in catalog)==6
    for did,sid,rank in [(1044,10440502,6),(1025,10250702,6)]:
        profile=doll_combat_profile(revision=REV,doll_id=did,rank=rank)
        assert next(r for r in profile['skills'] if r['skill_id']==sid)['requires_special_mechanic']
        panel=vector()['panel']
        with pytest.raises(ValueError,match='고유 조건부'):
            compare_doll_skill_damage(revision=REV,doll_id=did,stacking_model='assume_additive',before=panel,after=panel,before_selection=dict(rank=rank,skill_id=sid),after_selection=dict(rank=rank,skill_id=sid),hits=[])
