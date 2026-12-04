"""Conditional grenade alternation, retargeting and damage/chain integration."""
from copy import deepcopy
import random
import pytest
from test_combat_acid_action_matrix_mechty_awakening import recovery, awaken
from test_combat_acid_action_matrix_mechty_sleepwalking import leap_config
from test_combat_acid_action_matrix_mechty_dream import multi_turn
from test_combat_acid_action_matrix_toxic import chain
from test_combat_acid_vitals import state
from gfl2tool.services.doll_combat.mechty_grenade import configure_grenades, grenade_sequence


def enable_grenades(n, rank=4, first='area', damage=100):
    recovery(n)
    spec=n['sleepwalking']['action_end_recovery']
    spec['assume_omit_grenade_damage']=False
    spec['grenades']=dict(first_kind=first,area_skill_id=1051090811 if rank<4 else 1051090851,
        basic_skill_id=1051090813 if rank<4 else 1051090853,
        damage_by_target=[dict(target_id=i,area_unbroken=damage,area_broken=damage*2,basic_unbroken=damage,basic_broken=damage*2) for i in (1,2,3)],
        assume_reset_alternation_each_action=True,assume_nearest_live_each_shot=True,
        assume_manhattan_radius_three=True,assume_explicit_final_damage=True,
        assume_omit_extra_support_and_resource_effects=True,assume_omit_secondary_skill_effects=True)
    return spec['grenades']


def run_sequence(rank=4,first='area',hp=(90,150,500),stability=20,count=3,damage=100,chain_cfg=None,toxic=(),position=None,timing='immediate_zero'):
    p,sid,ult,g,n=leap_config(rank=rank)
    raw=enable_grenades(n,rank,first,damage)
    cfg=configure_grenades(raw,dict(target_tiles={1:(3,2),2:(4,2),3:(8,2)}),rank)
    pos=position or ((0,0),((1,(3,2)),(2,(4,2)),(3,(8,2))),(),((1051,(2,2)),))
    st={i:state(h,stability) for i,h in enumerate(hp,1)}
    return grenade_sequence(cfg,count,pos,st,timing,({k:v for k,v in chain_cfg.items() if not k.startswith('assume_')} if chain_cfg else None),set(toxic),(2,1),4),st


@pytest.mark.parametrize('rank,count,area_id,basic_id,stable',[(0,2,1051090811,1051090813,3),(2,2,1051090811,1051090813,3),(3,3,1051090811,1051090813,3),(4,3,1051090851,1051090853,5),(6,3,1051090851,1051090853,5)])
def test_integrated_alternation(rank,count,area_id,basic_id,stable):
    p,sid,ult,g,n=leap_config(rank=rank)
    enable_grenades(n,rank); saved=deepcopy(p)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
    assert m['complete'] and p==saved
    path=m['paths'][0]; a,b=path['actions']
    r=a['mechty_grenades']; events=r['events']
    assert r['nominal_count']==r['executed_count']==count
    assert [e['candidate_skill_id'] for e in events]==[area_id,basic_id,area_id][:count]
    assert events[0]['center_target_id']==1
    assert [h['target_id'] for h in events[0]['hits']]==[1,2,3]
    assert all(h['nominal_stability_argument']==stable for h in events[0]['hits'])
    assert a['mechty_sleepwalking_recovery']['grenade_damage_omitted'] is False
    assert 'mechty_grenades' not in b
    assert a['peritya_support']['used_after']==1
    assert len(a['klukai_resource']['events'])==1
    assert path['projected_targets'][2]['hp']<10000-100
    assert path['predicted_damage']>=sum(h['assumed_damage'] for e in events for h in e['hits'])


def test_retarget_after_each_shot():
    (r,deaths,reports,toxic,total,loss,overkill,blocking),st=run_sequence()
    assert blocking is None and not reports
    assert [e['center_target_id'] for e in r['events']]==[1,2,3]
    assert [[h['target_id'] for h in e['hits']] for e in r['events']]==[[1,2],[2],[3]]
    assert [d['target_id'] for d in deaths]==[1,2]
    assert total==400 and loss==340 and overkill==60 and st[3]['hp']==400


def test_basic_first_and_all_dead():
    (r,deaths,*_),st=run_sequence(first='basic',hp=(10,10,10),count=4)
    assert [e['kind'] for e in r['events']]==['basic','area','basic']
    assert [e['center_target_id'] for e in r['events']]==[1,2,3]
    assert r['skipped_no_live_target']==1 and len(deaths)==3
    assert all(v['hp']==0 for v in st.values())


@pytest.mark.parametrize('timing',['immediate_zero','action_end'])
def test_break_changes_next_shot(timing):
    (r,*_),st=run_sequence(hp=(500,500,500),stability=3,count=2,timing=timing)
    assert r['events'][1]['hits'][0]['assumed_damage']==200
    assert st[1]['broken'] and st[1]['hp']==200


def test_footprint_once_and_tie():
    pos=((0,0),((1,(3,2)),(2,(4,2)),(3,(8,2))),((2,((0,0),(0,1))),),((1051,(3,3)),))
    (r,*_),st=run_sequence(position=pos,hp=(1000,1000,1000),count=1)
    assert r['events'][0]['center_target_id']==1
    assert [h['target_id'] for h in r['events'][0]['hits']]==[1,2]
    assert st[2]['hp']==900


def test_death_chain_precedes_retarget():
    c=chain(active=(1,),damages=((1,2,200),(2,3,0)))
    # Explicit distances: 1->2 inside explosion, 3 is outside both.
    for row in c['distances']:
        row['distance']=1 if {row['a'],row['b']}=={1,2} else 9
    (r,deaths,reports,toxic,total,loss,overkill,blocking),st=run_sequence(chain_cfg=c,toxic=(1,))
    assert blocking is None and [e['center_target_id'] for e in r['events']]==[1,3,3]
    assert [d['target_id'] for d in deaths]==[1,2]
    assert reports[0]['grenade_index']==1 and st[3]['hp']==300
    assert total==600 and loss==440 and overkill==160


def test_missing_chain_damage_blocks_next_shot():
    c=chain(active=(1,),damages=())
    for row in c['distances']:
        row['distance']=1 if {row['a'],row['b']}=={1,2} else 9
    (r,deaths,reports,toxic,total,loss,overkill,blocking),st=run_sequence(chain_cfg=c,toxic=(1,))
    assert blocking['reason']=='missing_death_burst_damage' and not r['complete']
    assert r['executed_count']==1 and st[2]['hp']==50


@pytest.mark.parametrize('bad',['first','candidate','missing','duplicate','negative','boolean','flag','omit'])
def test_invalid_config(bad):
    p,sid,ult,g,n=leap_config(); raw=enable_grenades(n)
    if bad=='first': raw['first_kind']='random'
    if bad=='candidate': raw['area_skill_id']=1051090811
    if bad=='missing': raw['damage_by_target'].pop()
    if bad=='duplicate': raw['damage_by_target'][1]['target_id']=1
    if bad=='negative': raw['damage_by_target'][0]['area_broken']=-1
    if bad=='boolean': raw['damage_by_target'][0]['area_broken']=True
    if bad=='flag': raw['assume_omit_extra_support_and_resource_effects']=False
    if bad=='omit': n['sleepwalking']['action_end_recovery']['assume_omit_grenade_damage']=True
    with pytest.raises(ValueError): multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])


def test_awakening_disables_grenade():
    p,sid,ult,g,n=leap_config(); enable_grenades(n); awaken(n,turn=2,destination=(2,2))
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
    assert m['complete'] and 'mechty_grenades' not in m['paths'][0]['actions'][0]


def test_random_reselection_and_damage_conservation():
    rng=random.Random(415)
    for _ in range(100):
        coords=rng.sample([(x,y) for x in range(1,9) for y in range(1,9)],4)
        hp=tuple(rng.randint(1,500) for _ in range(3))
        pos=((0,0),tuple((i+1,t) for i,t in enumerate(coords[:3])),(),((1051,coords[3]),))
        (r,deaths,reports,toxic,total,loss,overkill,blocking),st=run_sequence(position=pos,hp=hp,count=3,damage=rng.randint(0,200))
        remaining=dict(enumerate(hp,1))
        for e in r['events']:
            center=min((i for i,h in remaining.items() if h),key=lambda i:(sum(abs(a-b) for a,b in zip(coords[i-1],coords[3])),i))
            assert e['center_target_id']==center
            expected=[center] if e['kind']=='basic' else [i for i,h in remaining.items() if h and sum(abs(a-b) for a,b in zip(coords[i-1],coords[center-1]))<=3]
            assert [h['target_id'] for h in e['hits']]==expected
            for h in e['hits']:
                i=h['target_id']; remaining[i]=max(0,remaining[i]-h['assumed_damage'])
        assert {i:v['hp'] for i,v in st.items()}==remaining
        assert sum(hp)-sum(remaining.values())==loss and total==loss+overkill


def test_integrated_grenade_kills_feed_chain_and_later_actions():
    from test_combat_acid_action_matrix_dynamic import condition, model
    from test_combat_acid_action_matrix_toxic import run
    p,sid,ult,g,n=leap_config(rank=4)
    enable_grenades(n,damage=100)
    st={1:state(350,30),2:state(350,30),3:state(10000,30)}
    rows=[condition(i,attack=100) for i in (1,2,210,211,201,202,203)]
    p["klukai_resource"]["strong_acid"]["toxic_lifecycle"]["initial_durations"]=[dict(target_id=1,duration=2)]
    ch=chain(active=(1,),damages=tuple((i,j,0) for i in (1,2,3) for j in (1,2,3) if i!=j))
    m=model(run(p,st,rows,slots=((2,sid,1),(2,ult,3)),ch=ch))
    assert m['complete']
    path=m['paths'][0]; a,b=path['actions']
    assert a['mechty_grenades']['events'][0]['center_target_id']==1
    assert any(d.get('source')=='mechty_grenade' for d in path['projected_deaths'])
    assert any('grenade_index' in report for report in path['death_chains'])
    assert path['effective_hp_loss']==sum(st[i]['hp']-path['projected_targets'][i]['hp'] for i in st)
    assert path['predicted_damage']==path['effective_hp_loss']+path['overkill']
    assert b['hits'][0]['before']['hp']<st[3]['hp']
