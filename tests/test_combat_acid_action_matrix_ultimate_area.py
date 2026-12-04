"""Explicit ultimate footprint, damage assumptions and recast eligibility."""
from copy import deepcopy
import pytest

from test_combat_acid_action_matrix_toxic import combined, run, chain
from test_combat_acid_action_matrix_toxic_cast import setup
from test_combat_acid_action_matrix_global_ultimate import global_setup
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_area_acid import states
from test_combat_acid_vitals import state


def area_config(p, *, targets=((2,100),(3,100)), bosses=(), mode='additive', case_id=1):
    p['klukai_resource']['ultimate_area']=dict(casts=[dict(case_id=case_id,dash_distance=4,
        secondary_targets=[dict(target_id=i,base_damage=d) for i,d in targets])],boss_ids=list(bosses),bonus_mode=mode,
        assume_static_declared_area=True,assume_base_excludes_ultimate_bonuses=True,assume_action_start_operands=True,
        assume_fixed_secondary_base_damage=True,assume_floor_after_base_damage=True,
        assume_primary_only_support=True,assume_no_other_area_effects=True)
    return p


def make(rank=3,narrow=False,**kw):
    p=combined(rank=rank,initial=()) if rank<3 else setup(rank,initial=(),damage=())[0]
    p['units']=p['units'][:1]
    u=p['units'][0]['skills'][0]; u['cost']=0
    if narrow: u['skill_id']+=10
    return area_config(p,**kw),u['skill_id']


@pytest.mark.parametrize('rank,narrow,count,narrow_bonus',[(0,False,0,0),(1,True,0,20),(2,False,0,0),(3,False,30,0),(4,True,30,20),(5,True,30,20),(6,True,30,40),(6,False,30,0)])
def test_rank_and_variant(rank,narrow,count,narrow_bonus):
    p,sid=make(rank,narrow); st=states(); before=deepcopy((p,st))
    m=model(run(p,st,slots=((1,sid,1),))); path=m['paths'][0]; a=path['actions'][0]['ultimate_area']
    assert (p,st)==before and m['complete']
    assert a['count_bonus_percent']==count and a['narrow_bonus_percent']==narrow_bonus
    assert a['hit_target_ids']==[1,2,3] and a['width']==(3 if narrow else 7 if rank==6 else 5)
    assert m['ultimate_area_expectations']['assumed_damage']==str(3*(100+count+narrow_bonus))
    assert a['nominal_recast_eligible']==(rank>=3)
    assert path['projected_toxic_durations']==({1:2,2:2,3:2} if rank>=3 else {})
    assert len(path['actions'][0]['klukai_resource']['events'])==1


@pytest.mark.parametrize('mode,expected',[('additive',190),('multiplicative',210)])
def test_boss_and_combination(mode,expected):
    p,sid=make(6,True,targets=((2,100),),bosses=(2,),mode=mode)
    m=model(run(p,slots=((1,sid,1),))); a=m['paths'][0]['actions'][0]['ultimate_area']
    assert a['boss_hit'] and a['count_bonus_percent']==50 and a['primary_damage']==expected
    assert a['secondary_hits'][0]['assumed_damage']==expected


def test_dead_boss_excluded_and_count_cap():
    p,sid=make(3,bosses=(2,)); st=states(); st[2]=state(0,0)
    m=model(run(p,st,slots=((1,sid,1),))); a=m['paths'][0]['actions'][0]['ultimate_area']
    assert a['hit_target_ids']==[1,3] and not a['boss_hit'] and a['count_bonus_percent']==20


def test_low_rank_direct_kill_recast_not_chain():
    p,sid=make(2); st=states(); st[1]=state(100,0); st[2]=state(100,0)
    m=model(run(p,st,slots=((1,sid,1),))); a=m['paths'][0]['actions'][0]['ultimate_area']
    assert a['direct_killed_target_ids']==[1,2] and a['nominal_recast_eligible'] and not a['automatic_recast']
    assert m['ultimate_area_expectations']['direct_kills']=='2'


def test_secondary_pregrant_death_and_global_compatibility():
    p,sid=global_setup(attack=100); area_config(p,targets=((2,200),))
    st=states(); st[2]=state(50,0)
    m=model(run(p,st,slots=((1,sid,1),),ch=chain(active=(),damages=((2,1,10),(2,3,10)))))
    path=m['paths'][0]; a=path['actions'][0]
    assert m['complete'] and a['ultimate_area']['direct_killed_target_ids']==[2]
    assert path['death_chains'][0]['bursts'][0]['origin']==2
    assert a['global_ultimate']['toxic_origin_ids']==[1,3]
    assert a['global_ultimate']['acid_origin_ids']==[1]


def test_branch_expectation_and_stability():
    p,sid=make(2,targets=((2,100),)); st=states(); st[1]=state(125,2); st[2]=state(1000,2)
    m=model(run(p,st,[condition(1,attack=100,critical=None,rate=25)],slots=((1,sid,1),)))
    assert m['complete'] and len(m['paths'])==2
    assert m['ultimate_area_expectations']['direct_kills']=='1/4'
    assert all(x['projected_targets'][2]['broken'] for x in m['paths'])


@pytest.mark.parametrize('change',[lambda c:c.update(bonus_mode='unknown'),lambda c:c.update(boss_ids=[1,1]),
    lambda c:c['casts'][0].update(dash_distance=3),lambda c:c['casts'][0]['secondary_targets'].append(dict(target_id=1,base_damage=100)),
    lambda c:c['casts'][0]['secondary_targets'][0].update(base_damage=-1),lambda c:c['casts'].clear(),
    lambda c:c.update(assume_base_excludes_ultimate_bonuses=False)])
def test_invalid_config(change):
    p,sid=make(); change(p['klukai_resource']['ultimate_area'])
    with pytest.raises(ValueError): run(p,slots=((1,sid,1),))


def test_count_cap_and_single_boss():
    p,sid=make(3,targets=tuple((i,100) for i in range(2,8)))
    st={i:state(1000,0) for i in range(1,8)}
    m=model(run(p,st,slots=((1,sid,1),),ch=dict(chain(active=(),damages=()),distances=[dict(a=i,b=j,distance=1) for i in range(1,8) for j in range(i+1,8)])))
    assert m['complete'] and m['paths'][0]['actions'][0]['ultimate_area']['count_bonus_percent']==50


def test_single_boss_qualifies_without_secondary():
    p,sid=make(5,targets=(),bosses=(1,))
    a=model(run(p,slots=((1,sid,1),)))['paths'][0]['actions'][0]['ultimate_area']
    assert a['count_bonus_percent']==50 and a['nominal_recast_eligible']
