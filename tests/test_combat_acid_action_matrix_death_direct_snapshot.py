"""Direct-prefix death snapshots reuse committed grants without mutating resources."""
from copy import deepcopy
from fractions import Fraction
import pytest
from gfl2tool.services.doll_combat.acid_matrix_death_chain import _chain
from test_combat_acid_action_matrix_death_dynamic import dynamic
from test_combat_acid_action_matrix_death_critical import probability
from test_combat_acid_action_matrix_followup import _cfg, _obs
from test_combat_acid_action_matrix_toxic import combined, run, chain
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_leap_resource import B
from test_combat_acid_action_matrix_mechty_area import setup
from test_combat_acid_vitals import state

FLAG='assume_direct_occurrence_snapshot'

@pytest.mark.parametrize('rank,initial,counter,expected', [(0,9,2,9),(2,5,2,6),(2,15,2,15),(5,5,0,5)])
def test_direct_resource_threshold(rank,initial,counter,expected):
    p=combined(acid=((1,2,2),(2,initial,2)),initial=((1,2),),rank=rank)
    p['klukai_resource']['initial_counter']=counter
    st={1:state(10,30),2:state(1000,30),3:state(1000,30)}
    f=dynamic(**{FLAG:True}); ch=dict(chain(active=(1,),damages=()),formula=f)
    old=deepcopy((p,st,ch))
    m=model(run(p,st,[condition(1,attack=100)],slots=((1,B,1),),ch=ch))
    assert m['complete'] and (p,st,ch)==old
    path=m['paths'][0]; r=path['death_chains'][0]; pre=r['direct_prefix_research']
    assert pre['stacks_after']=={2:expected} and pre['counter_after']==(counter+1)%3
    assert r['bursts'][0]['hits'][0]['formula_receipt']['strong_acid_defense']['stacks']==expected
    assert r['bursts'][0]['hits'][0]['formula_receipt']['death_formula_snapshot']=='after_direct_and_support_grants'
    assert path['projected_strong_acid_stacks']=={2:expected}


def scenario(*, initial=5, counter=2, leap=True, enabled=True, rate=None):
    p,sid,ult,g=setup(leap=leap,used=2 if leap else 0)
    p['klukai_resource']['initial_counter']=counter
    p['klukai_resource']['strong_acid']['initial_stacks']=[dict(target_id=i,stacks=n,duration=2) for i,n in ((1,2),(2,initial),(3,1))]
    p['klukai_resource']['strong_acid']['toxic_lifecycle']['initial_durations']=[dict(target_id=1,duration=2)]
    st={1:state(10,30),2:state(1000,30),3:state(1000,30)}
    rows=[condition(i,attack=100) for i in (1,2,210,211,201,202,203)+((221,222,223) if leap else ())]
    f=dynamic(**({FLAG:True} if enabled else {}))
    if rate is not None: probability(rate,base=f)
    ch=dict(chain(active=(1,),damages=()),formula=f)
    saved=deepcopy((p,st,rows,ch))
    m=model(run(p,st,rows,slots=((1,sid,1),(1,ult,3)),ch=ch))
    assert m['complete'] and (p,st,rows,ch)==saved
    return m,st

@pytest.mark.parametrize('initial,counter,leap',[(5,2,True),(14,2,True),(15,0,True),(5,0,False),(5,2,False)])
def test_area_and_support(initial,counter,leap):
    m,st=scenario(initial=initial,counter=counter,leap=leap)
    path=m['paths'][0]; a=path['actions'][0]; r=path['death_chains'][0]; pre=r['direct_prefix_research']
    assert pre['stacks_after']==a['strong_acid']['stacks_after']
    assert pre['resource_events']==a['klukai_resource']['events']
    assert pre['counter_after']==a['klukai_resource']['counter_after']
    expected=min(15,initial+2+2*leap+int(counter+1+leap>=3))
    assert pre['stacks_after'][2]==expected
    for burst in r['bursts']:
        for h in burst['hits']:
            assert h['formula_receipt']['strong_acid_defense']['stacks']==pre['stacks_after'].get(h['target_id'],0)
    assert path['effective_hp_loss']==sum(st[i]['hp']-v['hp'] for i,v in path['projected_targets'].items())


def test_legacy():
    m,_=scenario(enabled=False)
    r=m['paths'][0]['death_chains'][0]
    assert 'direct_prefix_research' not in r
    assert r['bursts'][0]['hits'][0]['formula_receipt']['death_formula_snapshot']=='allied_action_start'
    assert r['bursts'][0]['hits'][0]['formula_receipt']['strong_acid_defense']['stacks']==5


def test_probability():
    m,st=scenario(rate=25)
    assert m['total_probability']=='1'
    observed=set()
    for path in m['paths']:
        r=path['death_chains'][0]; pre=r['direct_prefix_research']
        for burst in r['bursts']:
            for hit in burst['hits']:
                h=hit['formula_receipt']
                assert h['strong_acid_defense']['stacks']==pre['stacks_after'].get(hit['target_id'],0)
                if hit['target_id']==2: observed.add(h['conditional_critical'])
        assert path['effective_hp_loss']==sum(st[i]['hp']-v['hp'] for i,v in path['projected_targets'].items())
        assert path['predicted_damage']==path['effective_hp_loss']+path['overkill']
    assert observed=={True,False}

@pytest.mark.parametrize('bad',[False,1,None,'yes'])
def test_invalid_flag(bad):
    with pytest.raises(ValueError): _chain(dict(_cfg(damages=()),formula=dynamic(**{FLAG:bad})),_obs(),(1,1),2)


def test_precision_child_grants():
    from test_combat_acid_action_matrix_precision import enable
    p=combined(rank=4,initial=((2,2),),acid=((1,2,2),(2,4,2)))
    p['units']=p['units'][:1]; enable(p,4)
    st={1:state(1000,30),2:state(50,30),3:state(1000,30)}
    m=model(run(p,st,[condition(1,attack=100)],slots=((1,10520502,1),),ch=dict(chain(active=(2,),damages=()),formula=dynamic(**{FLAG:True}))))
    assert m['complete']; path=m['paths'][0]; r=path['death_chains'][0]; pre=r['direct_prefix_research']
    assert pre['stacks_after']=={1:6}
    assert [x['cause'] for x in pre['events']]==['own_active_damage','precision_secondary_damage']
    assert path['actions'][0]['strong_acid']['stacks_after']=={1:6}
    assert r['bursts'][0]['hits'][0]['formula_receipt']['strong_acid_defense']['stacks']==6


def test_ultimate_secondary_grants():
    from test_combat_acid_action_matrix_ultimate_area import area_config
    from test_combat_acid_action_matrix_leap_resource import ULT
    p=combined(rank=2,initial=((1,2),),acid=((2,5,2),)); p['units']=p['units'][:1]
    area_config(p,targets=((2,100),(3,100)))
    st={1:state(10,30),2:state(1000,30),3:state(1000,30)}
    m=model(run(p,st,[condition(1,attack=100)],slots=((1,ULT,1),),ch=dict(chain(active=(1,),damages=()),formula=dynamic(**{FLAG:True}))))
    assert m['complete']; path=m['paths'][0]; r=path['death_chains'][0]; pre=r['direct_prefix_research']
    assert pre['stacks_after']=={2:7,3:1}
    assert [x['cause'] for x in pre['events']]==['ultimate_area_damage','ultimate_area_damage']
    assert path['actions'][0]['strong_acid']['stacks_after']==pre['stacks_after']
    assert r['bursts'][0]['hits'][0]['formula_receipt']['strong_acid_defense']['stacks']==7
