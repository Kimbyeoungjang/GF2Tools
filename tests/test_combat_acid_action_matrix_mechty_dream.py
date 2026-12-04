"""Explicit dream checkpoint, fixed loss and one-use basic bonus research."""
from copy import deepcopy
import pytest
from test_combat_acid_action_matrix_mechty_area import setup, execute
from test_combat_acid_action_matrix_skill_policy import rule
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_toxic import run, chain
from test_combat_acid_vitals import state


def dream(p, remaining=3, attack=101, bonus=0):
    c=p['mechty_area']; c['dream_state']=dict(initial_remaining=remaining,initial_basic_bonus_remaining=bonus,
        fixed_attack_by_case=[dict(case_id=1,effective_attack=attack)] if c['rank']>=4 else [],
        assume_round_tick=True,assume_fixed_after_direct_before_support=True,assume_floor_fixed_damage=True,
        assume_basic_bonus_through_next_turn=True,assume_operands_exclude_basic_bonus=True)
    return c['dream_state']


def basic(p,g,sid):
    p['units'][-1]['skills'].append(rule(sid,0))
    g['allies']['units'][-1]['skill_ranges'].append(dict(skill_id=sid,radius=8))


def multi_turn(p,sid,ult,slots):
    ids=[1,2,3,4,210,211,201,202,203]
    rows=[condition(i,attack=100) for i in ids if i in {1,210,211,201,202,203}|set(range(2,len(slots)+1))]
    return model(run(p,{i:state(10000,30) for i in (1,2,3)},rows,slots=slots,ch=chain(active=(),damages=((1,2,0),(1,3,0),(2,1,0),(2,3,0),(3,1,0),(3,2,0)))))


@pytest.mark.parametrize('rank,remaining,expected',[(0,3,0),(3,3,0),(4,0,0),(4,3,2),(6,1,2)])
def test_fixed_eligibility(rank,remaining,expected):
    p,sid,ult,g=setup(rank); dream(p,remaining); saved=deepcopy(p)
    m=execute(p,sid,ult); assert m['complete'] and p==saved
    a=m['paths'][0]['actions'][0]; hits=a['mechty_area'].get('fixed_hits',[])
    assert len(hits)==expected
    assert all(h['assumed_damage']==50 for h in hits)
    assert a['mechty_dream']['after']['basic_bonus_remaining']==(2 if expected else 0)
    assert a['peritya_support']['used_after']==1
    assert [e['cause'] for e in a['klukai_resource']['events']]==['ally_acid_damage']


def test_fixed_kill_fallback():
    p,sid,ult,g=setup(); dream(p)
    m=execute(p,sid,ult,st={1:state(150,20),2:state(1000,20),3:state(1000,20)})
    assert m['complete']; a=m['paths'][0]['actions'][0]
    assert a['peritya_support']['case_id']==202
    assert a['mechty_area']['fixed_hits'][0]['hp_after']==0
    assert a['mechty_area']['fixed_hits'][0]['overkill']==30


def test_fixed_no_double_kill():
    p,sid,ult,g=setup(); dream(p)
    m=execute(p,sid,ult,st={1:state(100,20),2:state(1000,20),3:state(1000,20)})
    assert m['complete']; a=m['paths'][0]['actions'][0]
    assert [h['target_id'] for h in a['mechty_area']['fixed_hits']]==[2]
    assert [d['target_id'] for d in m['paths'][0]['projected_deaths']].count(1)==1


def test_basic_bonus_next_turn_consumed_once():
    p,sid,ult,g=setup(); dream(p); b=10510102; basic(p,g,b)
    m=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(2,b,3),(3,b,3)])
    assert m['complete']; a=m['paths'][0]['actions']
    assert a[2]['hits'][0]['predicted_damage']==160 and a[2]['mechty_dream']['basic_bonus_consumed']
    assert a[3]['hits'][0]['predicted_damage']==80
    assert m['paths'][0]['projected_mechty_dream']['remaining']==1


def test_expired_dream_normal_basic_can_use_pending():
    p,sid,ult,g=setup(); dream(p,remaining=1); b=10510101; basic(p,g,b)
    m=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(2,b,3)])
    assert m['complete']; a=m['paths'][0]['actions'][-1]
    assert a['hits'][0]['predicted_damage']==160 and a['mechty_dream']['before']['remaining']==0


def test_bonus_expires_without_basic():
    p,sid,ult,g=setup(); dream(p); b=10510102; basic(p,g,b)
    m=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(3,b,3)])
    assert m['complete'] and m['paths'][0]['actions'][-1]['hits'][0]['predicted_damage']==80


def test_wrong_basic_variant_illegal():
    p,sid,ult,g=setup(); dream(p); b=10510101; basic(p,g,b)
    m=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(2,b,3)])
    assert not m['complete']


@pytest.mark.parametrize('bad',['remaining','duplicate','missing','assumption','negative','bool'])
def test_bad_dream_state(bad):
    p,sid,ult,g=setup(); c=dream(p)
    if bad=='remaining': c['initial_remaining']=4
    if bad=='duplicate': c['fixed_attack_by_case']*=2
    if bad=='missing': c['fixed_attack_by_case']=[]
    if bad=='assumption': c['assume_round_tick']=False
    if bad=='negative': c['fixed_attack_by_case'][0]['effective_attack']=-1
    if bad=='bool': c['initial_remaining']=True
    with pytest.raises(ValueError): execute(p,sid,ult)


def test_critical_branch_changes_fixed_kill_and_support():
    p,sid,ult,g=setup(); dream(p)
    rows=[condition(1,attack=100,critical=None,rate=50)]+[condition(i,attack=100) for i in (2,210,201,202)]
    m=execute(p,sid,ult,st={1:state(200,20),2:state(1000,20),3:state(1000,20)},rows=rows)
    assert m['complete']
    for path in m['paths']:
        a=path['actions'][0]
        crit=a['hits'][0]['assumed_critical']
        assert a['peritya_support']['case_id']==(202 if crit else 201)
        assert a['mechty_area']['fixed_hits'][0]['hp_after']==(0 if crit else 20)


def test_peritya_key_state_and_dream_tick_coexist():
    from test_combat_acid_action_matrix_peritya_key_state import keys
    p,sid,ult,g=setup(); dream(p); keys(p,[202101],remainder=9)
    b=10510102; basic(p,g,b)
    m=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(2,b,3)])
    assert m['complete']; path=m['paths'][0]
    assert path['actions'][0]['peritya_key_state']['nominal_point_gain']==1
    assert path['actions'][-1]['hits'][0]['predicted_damage']==160
    assert path['projected_mechty_dream']['remaining']==2


def test_movement_state_and_dream_coexist():
    p,sid,ult,g=setup(); dream(p)
    c=p['peritya_support']
    c['movement_state']=dict(initial_spent=0,assume_shared_turn_budget=True,assume_reset_each_turn=True,assume_base_and_terms_exclude_movement_bonus=True)
    b=10510102; basic(p,g,b)
    m=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(2,b,3)])
    assert m['complete']; path=m['paths'][0]
    assert path['actions'][-1]['hits'][0]['predicted_damage']==160
    assert path['projected_peritya_movement']['spent']==0


def test_zero_fixed_attack_keeps_support_and_no_extra_resource():
    p,sid,ult,g=setup(); dream(p,attack=0)
    m=execute(p,sid,ult); assert m['complete']; a=m['paths'][0]['actions'][0]
    assert all(h['assumed_damage']==0 for h in a['mechty_area']['fixed_hits'])
    assert a['peritya_support']['case_id']==201
    assert [e['cause'] for e in a['klukai_resource']['events']]==['ally_acid_damage']
