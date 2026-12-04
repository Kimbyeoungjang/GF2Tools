"""Precision child, scoped kill reward, and action-start stack snapshot."""
from copy import deepcopy
from fractions import Fraction
import pytest
from test_combat_acid_action_matrix_order_policy import run
from test_combat_acid_action_matrix_skill_policy import policy, rule
from test_combat_acid_action_matrix_area_acid import acid, states
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_toxic import combined, run as combined_run, chain
from test_combat_acid_action_matrix_tusk import tusk
from test_combat_acid_vitals import state


def enable(p, rank, scope='primary_only', factors=(1000,1000,1000), distances=(0,3,4)):
    sid=10520501 if rank<4 else 10520502
    rules=p['units'][0]['skills']
    for r in rules:
        if r['skill_id'] in (10520501,10520502):
            r['skill_id']=sid
    p['klukai_resource']['precision']=dict(attack=100, no_kill_grant_scope=scope,
        centers=[dict(target_id=1,cast_distance=8,targets=[dict(target_id=i,distance=d,factor_permille=f)
            for i,(d,f) in enumerate(zip(distances,factors),1)])],
        assume_static_distances=True,assume_action_start_acid_snapshot=True,
        assume_child_before_tusk_and_death_chain=True,assume_one_active_occurrence_per_cast=True,
        assume_no_child_stability_or_movement=True,assume_child_factor_includes_all_damage_modifiers=True,
        assume_no_other_precision_effects=True,assume_child_hit_grants_and_no_kill_additive=True,
        assume_no_precision_support=True)
    return p


def setup(rank=4, **kw):
    ult=10520401 if rank<3 else 10520402 if rank<6 else 10520403
    sid=10520501 if rank<4 else 10520502
    p=policy(choices=[],rules=[rule(ult,initial=3),rule(sid)],points=0)
    return enable(acid(p,initial=((1,2),(2,4)),rank=rank,counter=0),rank,**kw)


def execute(p, st=None, rr=None):
    sid=p['klukai_resource']['precision']['centers'][0]['target_id']
    skill=p['units'][0]['skills'][1]['skill_id']
    return run(rr if rr is not None else [condition(1,attack=100)],p,st if st is not None else states(),slots=((1,skill,sid),))


@pytest.mark.parametrize('rank,primary,coeffs',[(0,80,(600,600)),(1,80,(600,600)),(2,80,(600,600)),(3,80,(600,600)),(4,100,(700,800)),(5,100,(700,800)),(6,100,(700,800))])
def test_rank_child_snapshot_and_radius(rank,primary,coeffs):
    p=setup(rank); before=deepcopy(p); report=execute(p); m=model(report); a=m['paths'][0]['actions'][0]; r=a['precision']
    assert m['complete'] and p==before and not report['damage_scoring']
    assert a['hits'][0]['predicted_damage']==primary
    assert [h['target_id'] for h in r['hits']]==[1,2]
    assert tuple(h['coefficient_permille'] for h in r['hits'])==coeffs
    assert r['nominal_point_gain']==0 and r['no_kill_grant_target_ids']==[1]
    assert m['precision_expectations']['assumed_damage']==str(sum(coeffs)//10)
    assert [e['cause'] for e in a['klukai_resource']['events']]==['own_active_damage']
    assert r['weakness_cover_ignore_percent']==(15 if rank>=4 else 0)


@pytest.mark.parametrize('hp,secondary',[(50,False),(150,True)])
def test_primary_or_secondary_kill_reward(hp,secondary):
    st=states(); st[1]=state(hp,0); m=model(execute(setup(),st)); path=m['paths'][0]; r=path['actions'][0]['precision']
    assert m['complete'] and r['killed_target_ids']==[1]
    assert (1 in [h['target_id'] for h in r['hits']])==secondary
    assert r['applied_point_gain']==2 and r['applied_cooldown_reduction']==1
    assert path['projected_resources'][1052]['points']==2
    assert path['projected_resources'][1052]['cooldowns'][10520402]==2
    assert r['no_kill_grant_target_ids']==[]


def test_multiple_kills_reward_once():
    st=states(); st[1]=state(50,0); st[2]=state(30,0)
    r=model(execute(setup(),st))['paths'][0]['actions'][0]['precision']
    assert r['killed_target_ids']==[1,2] and r['applied_point_gain']==2


def test_no_kill_scope_and_grant_order():
    p=setup(scope='all_hit_survivors'); m=model(execute(p)); a=m['paths'][0]['actions'][0]
    assert a['precision']['no_kill_grant_target_ids']==[1,2]
    assert a['strong_acid']['stacks_after']=={1:7,2:7}
    assert [r['cause'] for r in a['strong_acid']['events']]==['own_active_damage','precision_secondary_damage','precision_secondary_damage','precision_no_kill','precision_no_kill']


def test_critical_paths_preserve_rewards_and_child_targets():
    st=states(); st[1]=state(145,0)
    m=model(execute(setup(factors=(100,1000,1000)),st,[condition(1,attack=100,critical=None,rate=25)]))
    assert m['complete']
    paths={Fraction(p['probability']):p for p in m['paths']}
    assert paths[Fraction(1,4)]['actions'][0]['precision']['nominal_point_gain']==2
    assert paths[Fraction(3,4)]['actions'][0]['precision']['nominal_point_gain']==0
    assert m['precision_expectations']['nominal_point_gain']=='1/2'
    assert m['precision_expectations']['assumed_damage']=='341/4'


def test_secondary_kill_chain_not_double_reward():
    p=combined(rank=4,initial=((2,2),),acid=((1,2,2),(2,4,2)))
    p['units']=p['units'][:1]
    enable(p,4)
    st=states(); st[2]=state(50,0); st[3]=state(30,0)
    m=model(combined_run(p,st,slots=((1,10520502,1),),ch=chain(active=(2,),damages=((2,1,10),(2,3,40)))))
    assert m['complete']; path=m['paths'][0]; r=path['actions'][0]['precision']
    assert r['killed_target_ids']==[2] and r['nominal_point_gain']==2
    assert [b['origin'] for b in path['death_chains'][0]['bursts']]==[2,3]


def test_tusk_kill_not_precision_reward():
    p=combined(rank=4,initial=(),acid=((1,2,2),(2,4,2))); p['units']=p['units'][:1]
    enable(p,4,factors=(0,0,0)); tusk(p,mode='conditional_hp',attack=100)
    st=states(); st[2]=state(50,0)
    m=model(combined_run(p,st,slots=((1,10520502,1),)))
    assert m['complete']; a=m['paths'][0]['actions'][0]
    assert a['precision']['killed_target_ids']==[] and a['precision']['nominal_point_gain']==0
    assert a['tusk']['fired']
    assert any(h['target_id']==2 and h['hp_after']==0 for h in a['tusk']['hits'])


@pytest.mark.parametrize('bad',[lambda p:p['klukai_resource']['precision']['centers'][0]['targets'].pop(),
    lambda p:p['klukai_resource']['precision']['centers'][0].update(cast_distance=9),
    lambda p:p['klukai_resource']['precision']['centers'][0]['targets'][1].update(distance=0),
    lambda p:p['klukai_resource']['precision'].update(assume_action_start_acid_snapshot=False),
    lambda p:p['units'][0]['skills'][1].update(gain=2),
    lambda p:p['units'][0]['skills'][1].update(skill_id=10520501)])
def test_invalid_config(bad):
    p=setup(); bad(p)
    with pytest.raises(ValueError): execute(p)


def test_kill_reward_unlocks_next_ultimate():
    p=combined(rank=4,initial=(),acid=((1,2,2),(2,4,2))); p['units']=p['units'][:1]
    enable(p,4); p['units'][0]['initial_points']=0
    p['units'][0]['skills'][0].update(initial_cooldown=2,cost=2)
    p['choices']=[dict(base_case_id=2,case_id=102,skill_id=10520502,target_id=1)]
    st=states(); st[2]=state(50,0)
    m=model(combined_run(p,st,[condition(1,attack=100),condition(2,attack=500),condition(102,attack=1)],
        slots=((1,10520502,1),(2,10520402,3))))
    assert m['complete']; a,b=m['paths'][0]['actions']
    assert a['precision']['applied_point_gain']==2 and a['precision']['applied_cooldown_reduction']==1
    assert b['skill_id']==10520402 and b['skill_selection']['resources_before'][1052]['points']==2
    assert b['skill_selection']['resources_before'][1052]['cooldowns'][10520402]==0


def test_exact_fraction_and_cap_with_randomized_inputs():
    from random import Random
    from gfl2tool.services.doll_combat.acid_matrix_precision import apply_precision
    rng=Random(383)
    for _ in range(100):
        rank=rng.randrange(7); attack=rng.randrange(1,10000); n=rng.randrange((10 if rank<2 else 15)+1)
        f=rng.randrange(10001); hp=rng.randrange(1,10000); sid=10520501 if rank<4 else 10520502
        st={1:state(hp,0)}
        cfg=dict(rank=rank,attack=attack,skill_id=sid,no_kill_grant_scope='primary_only',centers={1:{1:dict(distance=0,factor_permille=f)}})
        r=apply_precision(cfg,{1:n},st,dict(skill_id=sid),[dict(target_id=1,after=dict(hp=hp))]); h=r['hits'][0]
        exact=Fraction(attack*(600+50*n*(rank>=4))*f,1000000)
        assert Fraction(h['exact_damage_before_floor'])==exact
        assert h['assumed_damage']==int(exact) and h['effective_hp_loss']==min(hp,int(exact))
        assert h['overkill']==max(0,int(exact)-hp) and st[1]['hp']==max(0,hp-int(exact))
