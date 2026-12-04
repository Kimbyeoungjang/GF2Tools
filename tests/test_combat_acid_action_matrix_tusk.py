"""Klukai first-child Tusk conditional branches and independent lifetime counter."""
from copy import deepcopy
from fractions import Fraction
from random import Random

import pytest

from gfl2tool.services.doll_combat.acid_matrix_tusk import apply_tusk, configure_tusk
from test_combat_acid_action_matrix_toxic import combined, run, tick, chain
from test_combat_acid_action_matrix_tick_damage import enable, boundaries
from test_combat_acid_action_matrix_leap_resource import B, ULT
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_area_acid import states
from test_combat_acid_vitals import state


def tusk(p, mode='nominal', counter=0, attack=101, factors=None):
    targets = [dict(target_id=i,distance=d) for i,d in ((3,2),(2,1),(1,1))]
    if mode=='conditional_hp':
        for r in targets:
            r['factor_permille'] = (factors or {}).get(r['target_id'],1000)
    p['klukai_resource']['tusk'] = dict(initial_counter=counter,attack=attack,mode=mode,targets=targets,
        assume_static_provider_distances=True,assume_positive_active_once_after_support_before_death_chain=True,
        assume_counter_per_tick_and_completed_death_burst=True,assume_tie_by_target_id=True,
        assume_first_child_only=True,assume_no_other_tusk_effects=True)
    return p


def test_nominal_ticks_count_per_origin_not_area_and_preserve_hp():
    p=combined(acid=((1,2,2),),initial=(),boundaries=[tick(2,1,1,targets=(1,2,3)),tick(2,2,1,targets=(1,2))])
    old=model(run(p))['paths'][0]
    tusk(p,counter=4); before=deepcopy(p)
    r=run(p); m=model(r); path=m['paths'][0]; a=path['actions'][-1]; es=boundaries(path)
    assert m['complete'] and p==before and not r['damage_scoring']
    assert not path['actions'][0]['tusk']['fired']
    assert [e['tusk_counter']['counter_after'] for e in es]==[5,5]
    assert a['tusk']['counter']==5 and a['tusk']['coefficient_permille']==1500
    assert [h['target_id'] for h in a['tusk']['hits']]==[1,2,3]
    assert m['tusk_expectations']==dict(nominal_basis='909/2',activations='1')
    assert old['projected_targets']==path['projected_targets'] and old['effective_hp_loss']==path['effective_hp_loss']
    assert path['projected_tusk_counter']==5


def test_conditional_tusk_death_and_chain_and_hp_accounting():
    p=tusk(combined(initial=((1,2),)),mode='conditional_hp',attack=100,factors={1:1000,2:0,3:333})
    st=states(); st[1]=state(90,1); st[2]=state(50,0)
    m=model(run(p,st,ch=chain(active=(1,),damages=((1,2,60),(2,3,70)))))
    path=m['paths'][0]; a=path['actions'][-1]
    assert m['complete'] and [d['target_id'] for d in path['projected_deaths']]==[1,2]
    assert [h['assumed_damage'] for h in a['tusk']['hits']]==[100,0,33]
    assert [b['origin'] for b in path['death_chains'][0]['bursts']]==[1,2]
    assert a['tusk_counter']['counter_after']==2==path['projected_tusk_counter']
    assert path['projected_targets'][1]['stability']==1
    assert path['effective_hp_loss']==sum(st[i]['hp']-v['hp'] for i,v in path['projected_targets'].items())
    assert path['tusk_totals']['effective_hp_loss']=='123'
    assert path['tusk_totals']['overkill']=='10'


def test_branch_death_changes_counter_and_nearest_targets():
    p=tusk(combined(initial=((1,2),),acid=((1,1,2),),boundaries=[tick(2,1,1,targets=(1,2))]))
    st=states(); st[1]=state(150,0)
    rr=[condition(1,attack=100,critical=None,rate=25),condition(2,attack=100)]
    m=model(run(p,st,rr,slots=((1,B,1),(2,ULT,3)),ch=chain(active=(1,),damages=((1,2,0),))))
    assert m['complete']; normal,crit=m['paths']
    assert [x['probability'] for x in (normal,crit)]==['3/4','1/4']
    assert [x['projected_tusk_counter'] for x in (normal,crit)]==[1,1]
    assert [[h['target_id'] for h in x['actions'][-1]['tusk']['hits']] for x in (normal,crit)]==[[1,2,3],[2,3]]
    assert Fraction(m['tusk_expectations']['nominal_basis'])==Fraction(1111,10)*Fraction(11,4)


def test_tick_death_burst_counter_is_counted_once_before_cast():
    p=tusk(enable(combined(acid=((1,2,2),),initial=((1,2),),boundaries=[tick(2,1,1,'tick_first',targets=(1,))])))
    st=states(); st[1]=state(100,1); st[2]=state(50,0)
    m=model(run(p,st,ch=chain(active=(1,),damages=((1,2,60),(2,3,70)))))
    path=m['paths'][0]; e=boundaries(path)[0]; a=path['actions'][-1]
    assert m['complete'] and [v['cause'] for v in e['tusk_counter']['events']]==['strong_acid_tick','toxic_death_burst','toxic_death_burst']
    assert a['tusk']['counter']==path['projected_tusk_counter']==3
    assert a['tusk_counter']['events']==[]


def test_saturation_and_terminal_counter():
    p=tusk(enable(combined(acid=((1,3,2),),initial=(),boundaries=[tick(2,1,1,targets=(1,2,3))])),counter=99999)
    st={i:state(200,0) for i in range(1,4)}
    m=model(run(p,st)); path=m['paths'][0]
    assert m['complete'] and path['terminal_reason']=='all_declared_targets_dead'
    assert path['projected_tusk_counter']==99999 and boundaries(path)[0]['tusk_counter']['events'][0]['counter_after']==99999
    assert m['tusk_expectations']==dict(nominal_basis='0',activations='0')


def test_missing_burst_does_not_emit_expected_tusk_damage():
    p=tusk(combined(initial=((1,2),)),mode='conditional_hp',attack=100)
    st=states(); st[1]=state(90,1)
    m=model(run(p,st,ch=chain(active=(1,),damages=())))
    assert not m['complete'] and all(v is None for v in m['tusk_expectations'].values())


@pytest.mark.parametrize('mutate',[lambda c:c.update(initial_counter=100000),lambda c:c.update(initial_counter=True),
    lambda c:c.update(mode='auto'),lambda c:c.update(assume_first_child_only=False),
    lambda c:c['targets'].pop(),lambda c:c['targets'][0].update(target_id=2),
    lambda c:c['targets'][0].update(distance=-1),lambda c:c['targets'][0].update(factor_permille=True),
    lambda c:c['targets'][0].update(factor_permille=10001),lambda c:c.update(attack=0)])
def test_invalid_config(mutate):
    p=tusk(combined(),mode='conditional_hp'); mutate(p['klukai_resource']['tusk'])
    with pytest.raises(ValueError): run(p)


def test_random_nearest_and_fractional_oracle():
    rng=Random(380)
    for _ in range(100):
        st={i:state(rng.randint(0,500),rng.randint(0,5)) for i in range(1,8)}
        attack,counter=rng.randint(1,1000),rng.randint(0,99999)
        cfg=tusk(combined(),mode='conditional_hp',counter=counter,attack=attack)['klukai_resource']['tusk']
        cfg['targets']=[dict(target_id=i,distance=rng.randint(0,4),factor_permille=rng.randint(0,10000)) for i in st]
        before=deepcopy(st); rows=sorted((r['distance'],r['target_id'],r['factor_permille']) for r in cfg['targets'] if st[r['target_id']]['hp'])[:3]
        receipt=apply_tusk(configure_tusk(cfg,st),counter,st,dict(doll_id=1052),[dict(skill_id=ULT,predicted_damage=1)])
        assert [h['target_id'] for h in receipt['hits']]==[i for _,i,_ in rows]
        for _,i,factor in rows:
            expected=int(Fraction(attack*(1000+counter*100)*factor,1000000))
            assert st[i]['hp']==max(0,before[i]['hp']-expected) and st[i]['stability']==before[i]['stability']


def test_different_counter_branches_are_not_shared():
    p=tusk(combined(initial=(),acid=((1,1,2),),boundaries=[tick(2,1,1,targets=(2,3))]))
    st=states(); st[1]=state(150,0)
    rr=[condition(1,attack=100,critical=None,rate=25),condition(2,attack=100)]
    m=model(run(p,st,rr,slots=((1,B,1),(2,ULT,3))))
    assert m['complete']
    assert [r['projected_tusk_counter'] for r in m['paths']]==[1,0]
    assert [r['actions'][-1]['tusk']['coefficient_permille'] for r in m['paths']]==[1100,1000]
    assert Fraction(m['tusk_expectations']['nominal_basis'])==Fraction(3,4)*Fraction(3333,10)+Fraction(1,4)*202


def test_no_tusk_on_basic_zero_damage_or_other_doll():
    st=states(); cfg=configure_tusk(tusk(combined())['klukai_resource']['tusk'],st)
    for did,sid,damage in ((1052,10520101,100),(1052,ULT,0),(1051,B,100)):
        assert not apply_tusk(cfg,0,st,dict(doll_id=did),[dict(skill_id=sid,predicted_damage=damage)])['fired']


def test_roster_must_contain_leap_key():
    from gfl2tool.services.doll_combat.acid_matrix_skill_policy import configure_skill_policy
    from test_combat_acid_action_matrix_stability import _hit
    p=tusk(combined()); slots=((1,B,3),(2,ULT,3))
    refs={i:dict(_hit(sid,cid=i,action=i+1,tid=tid),turn=turn) for i,(turn,sid,tid) in enumerate(slots,1)}
    paths={1:[(dict(turn=t,action_index=i+1,doll_id=sid//10000,skill_id=sid,kind='primary'),[refs[i]]) for i,(t,sid,_) in enumerate(slots,1)]}
    roster={u['doll_id']:dict(rank=2 if u['doll_id']==1052 else 0,skills=u['skills'],loadout={'other_key_ids':[]}) for u in p['units']}
    with pytest.raises(ValueError,match='도약키'):
        configure_skill_policy(p,paths,refs,states(),(1,1),set(refs),roster)
    roster[1052]['loadout']['other_key_ids']=[921052]
    cfg,_=configure_skill_policy(p,paths,refs,states(),(1,1),set(refs),roster)
    assert cfg['klukai']['tusk']['initial_counter']==0
