"""Bounded normal Peritya support in resource-aware stochastic action search."""
from copy import deepcopy
from fractions import Fraction
import pytest

from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_order_policy import B, run, selected, setup_policy
from test_combat_acid_action_matrix_skill_policy import ULT, rule, rec
from test_combat_acid_action_matrix_extra_policy import grant
from test_combat_acid_vitals import state

P = 10210401
SLOTS = ((1,ULT,1),(1,B,1),(1,P,1))


def support_rule(source=1,cid=201,moved=False):
    return dict(source_case_id=source,case_id=cid,moved_before=moved)


def policy(rank=0,used=0,rules=None,*,cost=0,reorder=True):
    p=setup_policy(reorder=reorder)
    p['units'].append(dict(doll_id=1021,point_cap=6,initial_points=0,turn_gain=0,turn_cooldown_tick=1,skills=[rule(P,cost)]))
    p['peritya_support']=dict(rank=rank,initial_used=used,assume_no_leap=True,
        assume_fixed_eligibility_and_movement=True,assume_support_before_death_chain=True,
        rules=[support_rule()] if rules is None else rules)
    return p


def execute(p=None,rows=None,states=None,slots=SLOTS,**kwargs):
    return run(rows if rows is not None else [condition(i,attack=100) for i in (1,2,3,201)],
               p if p is not None else policy(),states,slots=slots,**kwargs)


def test_support_unlocks_peritya_active_without_spending_extra_slot():
    p=policy(rank=5,cost=3)
    rows=[condition(i,attack=100) for i in (1,2,3,201)]
    before=deepcopy((p,rows)); r=execute(p,rows); m=model(r); path=m['paths'][0]
    assert m['complete'] and selected(m)==[1,2,3]
    assert path['completed_actions']==3 and m['conditional_expectations']['effective_hp_loss']=='380'
    a=path['actions'][0]; assert [h['case_id'] for h in a['hits']]==[1,201]
    assert a['hits'][1]['hit_source']=='hypothetical_peritya_support'
    assert a['peritya_support']==dict(used_before=0,used_after=1,cap=6,fired=True,case_id=201,nominal_gain=3,applied_point_gain=3)
    assert rec(m,2)['resources_before'][1021]['points']==3
    assert path['projected_resources'][1021]['points']==0
    assert path['projected_support_used']==1 and (p,rows)==before
    assert not r['skill_policy']['peritya_support']['actual_triggers_confirmed'] and not r['damage_scoring']


@pytest.mark.parametrize('rank,moved,expected,sid',[(0,False,1,102108011),(4,False,1,102108011),(5,False,3,102108011),(5,True,1,102108011),(6,False,3,102108031),(6,True,1,102108031)])
def test_rank_and_movement(rank,moved,expected,sid):
    m=model(execute(policy(rank=rank,rules=[support_rule(moved=moved)])))
    a=m['paths'][0]['actions'][0]
    assert a['hits'][1]['skill_id']==sid and a['peritya_support']['nominal_gain']==expected


@pytest.mark.parametrize('rank,cap',[(0,6),(6,10)])
def test_cap_is_shared_then_resets(rank,cap):
    p=policy(rank=rank,used=cap-1,rules=[support_rule(),support_rule(2,202),support_rule(4,204)])
    p['units'][0]['skills'][0]['cost']=0
    slots=(*SLOTS,(2,ULT,1))
    m=model(execute(p,[condition(i,attack=100) for i in (1,2,3,4,201,202,204)],slots=slots))
    assert m['complete']
    a=m['paths'][0]['actions']; fired=[x['peritya_support'] for x in a if x['peritya_support']['fired']]
    assert [(x['used_before'],x['used_after']) for x in fired]==[(cap-1,cap),(0,1)]
    assert sum(x['peritya_support'].get('reason')=='nominal_turn_cap' for x in a)==1
    assert m['paths'][0]['projected_support_used']==1


def test_cap_skips_missing_damage_input():
    m=model(execute(policy(used=6),[condition(i,attack=100) for i in (1,2,3)]))
    assert m['complete'] and m['paths'][0]['actions'][0]['peritya_support']['reason']=='nominal_turn_cap'


def test_support_can_be_suppressed_on_critical_death():
    p=policy(reorder=False)
    rows=[condition(1,attack=100,critical=None,rate=25),condition(2,attack=10),condition(3,attack=10),condition(201,attack=100)]
    m=model(execute(p,rows,{1:state(125,0),2:state(1000,0)},slots=((1,ULT,1),(1,B,2),(1,P,2))))
    assert m['complete'] and [a['probability'] for a in m['paths']]==['3/4','1/4']
    a,b=[a['actions'][0]['peritya_support'] for a in m['paths']]
    assert a['fired'] and not b['fired'] and b['reason']=='direct_target_dead'
    assert [a['projected_support_used'] for a in m['paths']]==[1,0]
    assert m['conditional_expectations']['effective_hp_loss']=='148'


def test_support_critical_probability_and_break_timing():
    p=policy(reorder=False)
    rows=[condition(1,attack=100),condition(2,True,attack=10),condition(3,True,attack=10),
          condition(201,attack=100,critical=None,rate=50),condition(201,True,attack=200,critical=None,rate=50)]
    r=execute(p,rows,{1:state(1000,1)})
    for timing,expected in [('immediate_zero','248'),('action_end_zero','371/2')]:
        m=model(r,timing=timing)
        assert m['complete'] and m['conditional_expectations']['effective_hp_loss']==expected
        assert all(Fraction(a['probability'])==Fraction(1,2) for a in m['paths'])


def test_missing_support_operands_blocks_selection():
    m=model(execute(rows=[condition(i,attack=100) for i in (1,2,3)]))
    assert not m['complete'] and m['paths'][0]['predicted_damage']==0
    assert m['paths'][0]['blocking']['reason']=='incomplete_skill_policy_comparison'


def test_support_zero_direct_damage_does_not_trigger():
    m=model(execute(rows=[condition(1,attack=1,defense=1000),condition(2,attack=100),condition(3,attack=100),condition(201,attack=100)]))
    assert m['complete'] and m['paths'][0]['actions'][0]['peritya_support']['reason']=='nonpositive_direct_damage'


def test_support_death_not_direct_kill_grant():
    p=policy(reorder=True)
    p.update(extra_actions=[grant(source=1,sid=ULT,trigger='direct_target_killed',recipient=1052)],assume_extra_actions_required_normal_cost=True)
    p['extra_actions'][0]['choices'][0]['case_id']=202
    rows=[condition(1,attack=100),condition(2,attack=10),condition(3,attack=10),condition(201,attack=100)]
    m=model(execute(p,rows,{1:state(120,0),2:state(1000,0)},slots=((1,ULT,1),(1,B,2),(1,P,2))))
    assert m['complete'] and selected(m)==[1,2,3]
    a=m['paths'][0]['actions'][0]
    assert a['peritya_support']['fired'] and not a['granted_extra_slot_case_ids']
    assert m['paths'][0]['projected_deaths'][0]['case_id']==201


@pytest.mark.parametrize('mutate',[
 lambda p:p['peritya_support'].update(rank=7),
 lambda p:p['peritya_support'].update(initial_used=7),
 lambda p:p['peritya_support'].update(assume_no_leap=False),
 lambda p:p['peritya_support'].update(assume_fixed_eligibility_and_movement=False),
 lambda p:p['peritya_support'].update(assume_support_before_death_chain=False),
 lambda p:p['peritya_support'].update(rules=[]),
 lambda p:p['peritya_support'].update(rules=[support_rule(),support_rule(1,202)]),
 lambda p:p['peritya_support'].update(rules=[support_rule(cid=2)]),
 lambda p:p['peritya_support'].update(rules=[support_rule(3)]),
 lambda p:p['peritya_support'].update(rules=[support_rule(99)]),
 lambda p:p['peritya_support'].update(rules=[support_rule(moved=1)]),
])
def test_invalid_support(mutate):
    p=policy(); mutate(p)
    with pytest.raises(ValueError): execute(p,[])


def test_support_kill_seeds_death_chain():
    from test_combat_acid_action_matrix_branch import chain
    cfg=chain(damages=((1,3,120),)); cfg['active_toxic_ids']=[1]
    cfg['distances']=[dict(a=1,b=2,distance=5),dict(a=1,b=3,distance=1),dict(a=2,b=3,distance=5)]
    rows=[condition(1,attack=100),condition(2,attack=10),condition(3,attack=10),condition(201,attack=100)]
    m=model(execute(policy(reorder=False),rows,{1:state(125,0),2:state(1000,0),3:state(100,0)},
        slots=((1,ULT,1),(1,B,2),(1,P,2)),assume_no_death_effects=False,death_chain=cfg))
    assert m['complete'] and len(m['paths'][0]['projected_deaths'])==2
    assert m['paths'][0]['projected_deaths'][0]['case_id']==201
    assert m['paths'][0]['projected_deaths'][1]['death_burst_origin']==1


def test_independent_direct_and_support_crit_distribution():
    from random import Random
    rng=Random(373)
    for _ in range(20):
        a=rng.randrange(1,100); b=rng.randrange(1,100)
        rows=[condition(1,attack=100,critical=None,rate=a),condition(2,attack=10),condition(3,attack=10),
              condition(201,attack=100,critical=None,rate=b)]
        m=model(execute(policy(reorder=False),rows))
        expected={(x,y):Fraction(a if x else 100-a,100)*Fraction(b if y else 100-b,100)
                  for x in (False,True) for y in (False,True)}
        actual={tuple(h['assumed_critical'] for h in p['actions'][0]['hits']):Fraction(p['probability']) for p in m['paths']}
        assert actual==expected and m['complete']
        assert Fraction(m['conditional_expectations']['effective_hp_loss'])==173+Fraction(a,2)+Fraction(b,4)


def test_support_from_granted_extra_slot():
    p=policy(rules=[support_rule(202,201)])
    p.update(extra_actions=[grant(source=2,sid=B,recipient=1052,cid=202,skill=ULT)],assume_extra_actions_required_normal_cost=True)
    p['units'][0]['skills'][0]['cost']=0
    rows=[condition(i,attack=100) for i in (1,2,3,201,202)]
    m=model(execute(p,rows)); assert m['complete']
    extra=next(a for a in m['paths'][0]['actions'] if a['action_kind']=='extra')
    assert extra['peritya_support']['fired'] and [h['case_id'] for h in extra['hits']]==[202,201]
    assert m['paths'][0]['completed_actions']==4


def test_support_cap_and_resource_overflow_receipts():
    p=policy(rank=6,used=9); p['units'][2]['initial_points']=5
    m=model(execute(p)); s=m['paths'][0]['actions'][0]['peritya_support']
    assert s['nominal_gain']==3 and s['applied_point_gain']==1 and s['used_after']==10
    assert m['paths'][0]['projected_resources'][1021]['points']==6


def test_support_only_peritya_after_primary_checkpoint():
    p=policy(); m=model(execute(p,[condition(i,attack=100) for i in (1,2,201)],slots=SLOTS[:2]))
    assert m['complete'] and selected(m)==[1,2]
    assert m['paths'][0]['projected_resources'][1021]['points']==1


def test_order_allocates_last_support_to_highest_value():
    p=policy(used=5,rules=[support_rule(),support_rule(2,202)])
    rows=[condition(i,attack=100) for i in (1,2,3,201)]+[condition(202,attack=400)]
    m=model(execute(p,rows)); assert m['complete'] and selected(m)==[2,1,3]
    assert m['conditional_expectations']['effective_hp_loss']=='530'
    assert m['paths'][0]['actions'][1]['peritya_support']['reason']=='nominal_turn_cap'


def test_rank_and_leap_roster_validation():
    from gfl2tool.services.doll_combat.acid_matrix_skill_policy import configure_skill_policy
    from test_combat_acid_action_matrix_stability import _hit
    p=policy(); refs={cid:dict(_hit(sid,cid=cid,action=cid+1,tid=tid),turn=turn) for cid,(turn,sid,tid) in enumerate(SLOTS,1)}
    paths={1:[(dict(turn=t,action_index=cid+1,doll_id=sid//10000,skill_id=sid,kind='primary'),[refs[cid]])
              for cid,(t,sid,_) in enumerate(SLOTS,1)]}
    roster={u['doll_id']:dict(rank=0,skills=u['skills'],loadout={'other_key_ids':[]}) for u in p['units']}
    cfg,_=configure_skill_policy(p,paths,refs,{1:state(1000,0)},(1,1),set(refs),roster)
    assert cfg['support']['cap']==6
    for rank,keys in [(1,[]),(0,[921021])]:
        roster[1021].update(rank=rank,loadout={'other_key_ids':keys})
        with pytest.raises(ValueError,match='돌파/도약 불일치'):
            configure_skill_policy(p,paths,refs,{1:state(1000,0)},(1,1),set(refs),roster)
