"""Toxic cast grant and opt-in forced survivor burst state continuation."""
from copy import deepcopy

import pytest

from gfl2tool.services.doll_combat.acid_matrix_death_chain import _chain
from test_combat_acid_action_matrix_toxic import combined, run, chain, tick
from test_combat_acid_action_matrix_tusk import tusk
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_skill_policy import rule
from test_combat_acid_action_matrix_area_acid import states
from test_combat_acid_vitals import state


def setup(rank=1, initial=(), acid=(), timing='after_hit', damage=((1,1,30),(1,2,40)), count=False):
    p=combined(rank=rank,initial=initial,acid=acid)
    p['units']=p['units'][:1]
    sid=10520701 if rank==0 else 10520702 if rank<5 else 10520703
    p['units'][0]['skills'].append(rule(sid))
    p['klukai_resource']['toxic_cast']=dict(forced_damage=[dict(origin=a,target_id=b,damage=d) for a,b,d in damage],
        normal_grant_timing=timing,count_forced_for_tusk=count,assume_declared_single_hit_only=True,
        assume_only_tracked_acid_debuffs=True,assume_direct_operands_action_start=True,
        assume_forced_after_deaths_and_tusk=True,assume_no_rank6_global_activation=True,assume_no_other_cast_effects=True)
    return p,sid


@pytest.mark.parametrize('rank',range(7))
def test_rank_grant_force(rank):
    p,sid=setup(rank); st=states(); orig=deepcopy((p,st))
    r=run(p,st,slots=((1,sid,1),)); m=model(r); path=m['paths'][0]
    assert m['complete'] and (p,st)==orig and not r['damage_scoring']
    assert path['actions'][0]['toxic_cast']['granted_target_ids']==[1]
    assert path['projected_toxic_durations']==({1:2} if rank==0 else {1:2,2:2})
    assert m['forced_toxic_expectations']['activations']==str(int(rank>0))
    assert m['forced_toxic_expectations']['assumed_damage']==('0' if rank==0 else '70')
    assert path['projected_targets'][1]['hp']==1000-(90 if rank<5 else 110)-(30 if rank else 0)


@pytest.mark.parametrize('rank,timing,acid,pre',[(1,'after_hit',(),False),(1,'before_hit',(),True),(5,'after_hit',((1,2,2),),True),(5,'after_hit',(),False)])
def test_pregrant_death_vs_postgrant(rank,timing,acid,pre):
    p,sid=setup(rank,acid=acid,timing=timing); st=states(); st[1]=state(50,0)
    m=model(run(p,st,slots=((1,sid,1),),ch=chain(active=(),damages=((1,2,30),))))
    assert m['complete']; path=m['paths'][0]; a=path['actions'][0]
    assert a['toxic_cast']['pregrant']==pre
    assert a['toxic_cast']['forced_candidate_ids']==[]
    assert path['projected_toxic_durations']==({2:2} if pre else {})
    assert m['forced_toxic_expectations']['activations']=='0'


def test_forced_self_death_and_fifo_distinct_once():
    p,sid=setup(damage=((1,1,100),(1,2,100)))
    st=states(); st[1]=state(150,0); st[2]=state(50,0)
    m=model(run(p,st,slots=((1,sid,1),),ch=chain(active=(),damages=((2,3,20),))))
    assert m['complete']; path=m['paths'][0]; bursts=path['death_chains'][0]['bursts']
    assert [(b['origin'],b.get('trigger','death')) for b in bursts]==[(1,'forced'),(1,'death'),(2,'death')]
    assert [d['target_id'] for d in path['projected_deaths']]==[1,2]
    assert path['projected_toxic_durations']=={3:2}
    assert path['effective_hp_loss']==220 and path['overkill']==90


@pytest.mark.parametrize('count',[False,True])
def test_tusk_counter_toggle(count):
    p,sid=setup(count=count); tusk(p,counter=7)
    m=model(run(p,slots=((1,sid,1),))); path=m['paths'][0]
    assert m['complete'] and path['projected_tusk_counter']==7+int(count)
    assert path['actions'][0]['tusk']['counter']==7


def test_missing_forced_damage_atomic():
    p,sid=setup(damage=((1,1,30),)); m=model(run(p,slots=((1,sid,1),)))
    assert not m['complete'] and m['forced_toxic_expectations']['assumed_damage'] is None
    # Check atomicity at the shared replay itself; the policy discards incomplete candidates.
    st=states(); cfg=chain(active=(1,),damages=()); cfg={k:v for k,v in cfg.items() if not k.startswith('assume_')}
    r=_chain(cfg,dict(final_targets=st,observed_deaths=[]),(1,2),1,allow_unused=True,
        forced_origins=[1],forced_damage=[dict(origin=1,target_id=1,damage=30)])
    assert not r['complete'] and r['bursts']==[] and r['projected_hp']=={1:1000,2:1000,3:1000}
    assert r['missing_damage']==[dict(origin=1,target_id=2,trigger='forced')]


def test_critical_branch_forced_expectation():
    p,sid=setup(); st=states(); st[1]=state(125,0)
    m=model(run(p,st,[condition(1,attack=100,critical=None,rate=25)],slots=((1,sid,1),)))
    assert m['complete'] and m['forced_toxic_expectations']['activations']=='3/4'
    assert m['forced_toxic_expectations']['assumed_damage']=='105/2'


def test_ultimate_pregrant_and_followup_tick():
    p,sid=setup(3); ult=p['units'][0]['skills'][0]['skill_id']; p['units'][0]['skills'][0]['cost']=0
    p['klukai_resource']['strong_acid']['boundaries']=[tick(2,1,1,targets=(1,))]
    m=model(run(p,slots=((1,ult,1),(2,sid,1)))); path=m['paths'][0]
    assert m['complete'] and path['actions'][0]['toxic_cast']['pregrant']
    assert path['actions'][1]['strong_acid']['preceding_boundaries'][0]['toxic_action_grant']


@pytest.mark.parametrize('change',[lambda c:c.update(normal_grant_timing='unknown'),lambda c:c.update(count_forced_for_tusk=1),
    lambda c:c.update(assume_no_rank6_global_activation=False),lambda c:c['forced_damage'].append(c['forced_damage'][0]),
    lambda c:c['forced_damage'][0].update(damage=-1)])
def test_invalid_config(change):
    p,sid=setup(); change(p['klukai_resource']['toxic_cast'])
    with pytest.raises(ValueError): run(p,slots=((1,sid,1),))


def test_forced_target_killed_by_tusk_before_burst():
    p,sid=setup(); tusk(p,mode='conditional_hp',attack=100,factors={1:1000,2:0,3:0})
    st=states(); st[1]=state(150,0)
    m=model(run(p,st,slots=((1,sid,1),),ch=chain(active=(),damages=((1,2,20),))))
    assert m['complete']; path=m['paths'][0]
    assert path['actions'][0]['toxic_cast']['forced_candidate_ids']==[1]
    assert [b.get('trigger','death') for b in path['death_chains'][0]['bursts']]==['death']
    assert m['forced_toxic_expectations']['activations']=='0' and path['projected_tusk_counter']==1


def test_spread_after_damage_does_not_trigger_uninfected_death():
    p,sid=setup(damage=((1,1,10),(1,2,100))); st=states(); st[2]=state(50,0)
    m=model(run(p,st,slots=((1,sid,1),),ch=chain(active=(),damages=(),order='spread_after_damage')))
    assert m['complete']; path=m['paths'][0]
    assert [b.get('trigger','death') for b in path['death_chains'][0]['bursts']]==['forced']
    assert path['projected_toxic_durations']=={1:2}


def test_rank_radius_boundary_and_invalid_variant():
    for rank in (4,5):
        p,sid=setup(rank,damage=((1,1,30),(1,2,40)))
        m=model(run(p,slots=((1,sid,1),),ch=chain(active=(),damages=(),distance=4)))
        assert m['complete'] and m['forced_toxic_expectations']['assumed_damage']==('30' if rank==4 else '70')
    p,sid=setup(1); p['units'][0]['skills'][-1]['skill_id']=10520701
    with pytest.raises(ValueError): run(p,slots=((1,10520701,1),))


def test_cast_refresh_duration_without_forced_burst():
    p,sid=setup(0,initial=((1,1),)); m=model(run(p,slots=((1,sid,1),)))
    assert m['complete'] and m['paths'][0]['projected_toxic_durations']=={1:2}
