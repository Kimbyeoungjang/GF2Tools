"""Opt-in grenade support and Klukai resource accounting, not observed combat."""
from copy import deepcopy
import pytest
from test_combat_acid_action_matrix_mechty_grenade import enable_grenades
from test_combat_acid_action_matrix_mechty_sleepwalking import leap_config
from test_combat_acid_action_matrix_mechty_dream import multi_turn
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_toxic import run, chain
from test_combat_acid_action_matrix_peritya_key_state import keys
from test_combat_acid_vitals import state
from gfl2tool.services.doll_combat.mechty_grenade import configure_grenades, grenade_sequence


def enable_extra(n, rank=4, first='area', damage=100, support_damage=25):
    raw=enable_grenades(n,rank,first,damage)
    raw['assume_omit_extra_support_and_resource_effects']=False
    raw['extra_effects']=dict(support_damage_by_target=[dict(target_id=i,normal_unbroken=support_damage,normal_broken=2*support_damage,
        leap_unbroken=support_damage+10,leap_broken=2*(support_damage+10)) for i in (1,2,3)],
        assume_area_only_one_support=True,assume_support_before_death_chain=True,
        assume_acid_resource_once_per_positive_occurrence=True,assume_existing_acid_ledger_at_action_end=True,
        assume_explicit_final_support_damage=True)
    return raw


def replay(first='area',used=0,leap=False,rank=5,radius=8,hp=(500,500,500),damage=100,support_damage=25,count=3,stability=30,timing='immediate_zero',ch=None):
    p,sid,ult,g,n=leap_config()
    raw=enable_extra(n,first=first,damage=damage,support_damage=support_damage)
    cfg=configure_grenades(raw,dict(target_tiles={1:(3,2),2:(4,2),3:(8,2)}),4)
    pos=((0,0),((1,(3,2)),(2,(4,2)),(3,(8,2))),(),((1021,(3,3)),(1051,(2,2))))
    st={i:state(h,stability) for i,h in enumerate(hp,1)}
    result=grenade_sequence(cfg,count,pos,st,timing,ch,set(ch['active_toxic_ids']) if ch else set(),(2,1),4,
        dict(used=used,cap=10 if rank==6 else 6,rank=rank,leap=leap,radius=radius,gain=3 if rank>=5 else 1))
    return result,st


@pytest.mark.parametrize('first,expected',[('area',[True,False,True]),('basic',[False,True,False])])
def test_support_only_area(first,expected):
    (r,*_),_=replay(first=first)
    assert [e['support']['fired'] for e in r['events']]==expected
    assert r['support_used_after']==sum(expected)
    assert all(e['acid_occurrence_positive'] for e in r['events'])


@pytest.mark.parametrize('used,rank,expected',[(5,5,1),(6,5,0),(6,6,2),(9,6,1),(10,6,0)])
def test_cap(used,rank,expected):
    (r,*_),_=replay(used=used,rank=rank)
    assert r['support_used_after']==used+expected
    assert sum(e['support']['fired'] for e in r['events'])==expected


def test_leap_cycle_and_area():
    (r,*_),_=replay(used=1,leap=True)
    a,b,c=r['events']
    assert a['support']['skill_id']==102108011
    assert not b['support']['fired']
    assert c['support']['skill_id']==102109081
    assert [h['target_id'] for h in c['support']['hits']]==[1,2]
    assert all(h['nominal_stability_argument']==2 for h in c['support']['hits'])


def test_surviving_fallback_and_retarget():
    (r,deaths,reports,toxic,total,loss,overkill,blocking),st=replay(hp=(90,120,500),count=2)
    assert r['events'][0]['support']['selected_target_id']==2
    assert r['events'][1]['center_target_id']==3
    assert [d['source'] for d in deaths]==['mechty_grenade','mechty_grenade_support']
    assert total==loss+overkill and st[3]['hp']==400


def test_range_and_zero_damage():
    (r,*_),_=replay(radius=0)
    assert not any(e['support']['fired'] for e in r['events'])
    (r,*_),_=replay(damage=0)
    assert not any(e['support']['fired'] or e['acid_occurrence_positive'] for e in r['events'])


@pytest.mark.parametrize('timing,expected',[('immediate_zero',50),('action_end',25)])
def test_support_break_timing(timing,expected):
    (r,*_),_=replay(stability=5,count=1,timing=timing)
    assert r['events'][0]['support']['hits'][0]['assumed_damage']==expected


def test_support_zero_consumes_activation_not_acid_damage():
    (r,*_),_=replay(support_damage=0,count=1)
    e=r['events'][0]['support']
    assert e['fired'] and e['used_after']==1 and e['hits'][0]['assumed_damage']==0


def test_support_death_chain_before_next_grenade():
    c=chain(active=(2,),damages=((2,1,400),))
    for row in c['distances']:
        row['distance']=1 if {row['a'],row['b']}=={1,2} else 9
    cfg={k:v for k,v in c.items() if not k.startswith('assume_')}
    (r,deaths,reports,toxic,total,loss,overkill,blocking),st=replay(hp=(500,120,500),count=2,ch=cfg)
    # First center 1 survives, so its support takes priority; move initial HP below 100 to trigger fallback.
    assert r['events'][0]['support']['selected_target_id']==1
    assert blocking is None and total==loss+overkill
    (r,deaths,reports,toxic,total,loss,overkill,blocking),st=replay(hp=(90,120,500),count=2,ch=cfg)
    assert reports[0]['grenade_index']==1 and r['events'][1]['center_target_id']==3
    assert total==loss+overkill


def test_integrated_support_resource_and_acid():
    p,sid,ult,g,n=leap_config(rank=4); enable_extra(n)
    p['klukai_resource']['initial_counter']=0
    p['klukai_resource']['support_key']=True
    p['klukai_resource']['strong_acid']['initial_stacks']=[dict(target_id=1,stacks=1,duration=2)]
    saved=deepcopy(p)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
    assert m['complete'] and p==saved
    path=m['paths'][0]; a,b=path['actions']
    r=a['peritya_support']
    assert r['used_after_direct']==1 and r['used_after']==3 and r['grenade_support_count']==2
    assert [e['cause'] for e in a['klukai_resource']['events']]==['ally_acid_damage','ally_support_key','ally_acid_damage','ally_support_key','ally_acid_damage','ally_acid_damage','ally_support_key']
    assert any(e['cause']=='mechty_grenade_acid_damage' for e in a['strong_acid']['events'])
    assert path['predicted_damage']==path['effective_hp_loss']+path['overkill']
    assert b['peritya_support']['used_before']==3


def test_integrated_key_state_per_occurrence():
    p,sid,ult,g,n=leap_config(); enable_extra(n)
    keys(p,[202101,202103],remainder=9,debuffs=(1,2,3,4,5,6,7))
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
    assert m['complete']; a=m['paths'][0]['actions'][0]
    assert a['peritya_key_state']['nominal_point_gain']==1
    e=[v['support'] for v in a['mechty_grenades']['events'] if v['support']['fired']]
    assert [v['peritya_key_state']['removed_debuff_ids'] for v in e]==[[3,4],[5,6]]
    assert m['paths'][0]['projected_peritya_key_state']['self_debuff_ids']==[7]


@pytest.mark.parametrize('bad',['flag','missing','duplicate','bool','negative','omit'])
def test_invalid_config(bad):
    p,sid,ult,g,n=leap_config(); raw=enable_extra(n); spec=raw['extra_effects']
    if bad=='flag': spec['assume_area_only_one_support']=False
    if bad=='missing': spec['support_damage_by_target'].pop()
    if bad=='duplicate': spec['support_damage_by_target'][1]['target_id']=1
    if bad=='bool': spec['support_damage_by_target'][0]['normal_broken']=True
    if bad=='negative': spec['support_damage_by_target'][0]['leap_broken']=-1
    if bad=='omit': raw['assume_omit_extra_support_and_resource_effects']=True
    with pytest.raises(ValueError): multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])


def test_integrated_leap_support_shared_counter():
    p,sid,ult,g,n=leap_config(); enable_extra(n)
    support=p['peritya_support']; support.pop('assume_no_leap'); support['assume_leap_spatial_area']=True
    r=support['rules'][0]; r['leap_case_id']=221
    for i,row in enumerate(r['spatial_hits'],222):
        row['leap_case_id']=i
    # The direct support is normal, the first range grenade is normal, the second is enhanced.
    p['klukai_resource']['strong_acid']['initial_stacks']=[dict(target_id=1,stacks=1,duration=2)]
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
    assert m['complete']
    a,b=m['paths'][0]['actions']
    e=a['mechty_grenades']['events']
    assert [v['support'].get('skill_id') for v in e]==[102108011,None,102109081]
    assert a['peritya_support']['used_after']==b['peritya_support']['used_before']==3
    assert [v['cause'] for v in a['klukai_resource']['events']]==['ally_acid_damage']*4+['ally_acid_support_damage']
    assert any(v['cause']=='mechty_grenade_acid_support_damage' for v in a['strong_acid']['events'])


def test_integrated_turn_reset_and_no_support_rule_for_ultimate():
    from test_combat_acid_action_matrix_mechty_night import add_klukai_basic
    p,sid,ult,g,n=leap_config(); enable_extra(n)
    add_klukai_basic(p)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3),(3,10520101,3)])
    assert m['complete']
    a,b,c=m['paths'][0]['actions']
    assert a['peritya_support']['used_after']==3
    assert b['peritya_support']['used_before']==3
    assert c['peritya_support']['used_before']==c['peritya_support']['used_after']==0


def test_integrated_grenade_cooldown_threshold_and_cap():
    p,sid,ult,g,n=leap_config(); enable_extra(n)
    p['klukai_resource']['initial_counter']=2
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
    assert m['complete']
    a=m['paths'][0]['actions'][0]
    events=a['klukai_resource']['events']
    assert len(events)==4 and sum(e['thresholds'] for e in events)==2
    assert a['klukai_resource']['counter_after']==0
    supports=[e['support'] for e in a['mechty_grenades']['events'] if e['support']['fired']]
    assert [s['nominal_gain'] for s in supports]==[3,3]
    assert [s['applied_point_gain'] for s in supports]==[3,0]


def test_integrated_zero_damage_no_extra_resource():
    p,sid,ult,g,n=leap_config(); enable_extra(n,damage=0)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
    assert m['complete']
    a=m['paths'][0]['actions'][0]
    assert len(a['klukai_resource']['events'])==1
    assert a['peritya_support']['grenade_support_count']==0
    assert a['peritya_support']['used_after']==1


def test_reject_without_movement_state():
    p,sid,ult,g,n=leap_config(); enable_extra(n)
    c=p['peritya_support']; c.pop('movement_state'); c['assume_fixed_eligibility_and_movement']=True
    for r in c['rules']:
        r['moved_before']=False
    with pytest.raises(ValueError,match='유탄 추가 효과'):
        multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
