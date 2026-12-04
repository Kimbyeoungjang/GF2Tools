"""Dream Burst independent direct hits and post-area support."""
from copy import deepcopy
import pytest
from test_combat_acid_action_matrix_peritya_spatial import configure
from test_combat_acid_action_matrix_skill_policy import rule
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_toxic import run, chain
from test_combat_acid_vitals import state
from test_combat_acid_action_matrix_footprints import multi


def setup(rank=4,key=False,leap=False,used=0,radius=8,targets=((3,4),(3,5),(5,4))):
    p,ult,g=configure(leap=leap,used=used,radius=radius)
    sid=(10510501 if rank<4 else 10510502)+10*int(key)
    for row,t in zip(g['target_tiles'],targets): row['tile']=list(t)
    p['units'].append(dict(doll_id=1051,point_cap=6,initial_points=0,turn_gain=0,turn_cooldown_tick=1,skills=[rule(sid,0)]))
    g['allies']['units'].append(dict(doll_id=1051,tile=[2,2],budget=0,skill_ranges=[dict(skill_id=sid,radius=8)]))
    cast=p['klukai_resource']['ultimate_area']['casts'][0]
    cast['case_id']=2; cast['secondary_targets']=[dict(target_id=i,base_damage=0) for i in (1,2)]
    p['mechty_area']=dict(rank=rank,key_205103=key,casts=[dict(case_id=1,secondary_hits=[dict(case_id=210,target_id=2),dict(case_id=211,target_id=3)])],assume_manhattan_radius=True,assume_one_hit_per_entity=True,assume_support_after_all_direct_hits=True)
    return p,sid,ult,g


def execute(p,sid,ult,*,st=None,rows=None):
    if st is None: st={i:state(1000,20) for i in (1,2,3)}
    if rows is None:
        ids=[1,2,210,211]+([201,202,203] if 'peritya_support' in p else [])
        if p.get('peritya_support',{}).get('assume_leap_spatial_area'): ids += [221,222,223]
        rows=[condition(i,attack=100) for i in ids]
    return model(run(p,st,rows,slots=((1,sid,1),(1,ult,3)),ch=chain(active=(),damages=((1,2,0),(1,3,0),(2,1,0),(2,3,0)))))


@pytest.mark.parametrize('rank,key,nominal',[(0,False,3),(3,True,3),(4,False,5),(6,True,5)])
def test_variants(rank,key,nominal):
    p,sid,ult,g=setup(rank,key); saved=deepcopy(p)
    m=execute(p,sid,ult); assert m['complete'] and p==saved
    a=m['paths'][0]['actions'][0]
    assert a['mechty_area']['hit_target_ids']==[1,2]
    assert [h['predicted_damage'] for h in a['hits'][:2]]==[130,130]
    assert [h['nominal_stability_argument'] for h in a['hits'][:2]]==[nominal,nominal]
    assert a['peritya_support']['case_id']==201 and a['peritya_support']['used_after']==1
    assert [e['cause'] for e in a['klukai_resource']['events']]==['ally_acid_damage']


def test_fallback_on_primary_death():
    p,sid,ult,g=setup(); st={1:state(100,20),2:state(1000,20),3:state(1000,20)}
    m=execute(p,sid,ult,st=st); assert m['complete']
    a=m['paths'][0]['actions'][0]
    assert a['peritya_support']['case_id']==202
    assert a['spatial_support_selection']['positive_hit_ids']==[1,2]


def test_independent_critical_branches():
    p,sid,ult,g=setup(); st={1:state(180,20),2:state(1000,20),3:state(1000,20)}
    rows=[condition(1,attack=100,critical=None,rate=50)]+[condition(i,attack=100) for i in (2,210,201,202)]
    m=execute(p,sid,ult,st=st,rows=rows); assert m['complete']
    assert {a['actions'][0]['peritya_support']['case_id'] for a in m['paths']}=={201,202}


def test_secondary_only_positive_support_and_resource():
    p,sid,ult,g=setup(); zero=condition(1,attack=100); zero['operands']['base_bonus_percent']=-100; rows=[zero]+[condition(i,attack=100) for i in (2,210,202)]
    m=execute(p,sid,ult,rows=rows); assert m['complete']
    a=m['paths'][0]['actions'][0]
    assert a['peritya_support']['case_id']==202
    assert [e['cause'] for e in a['klukai_resource']['events']]==['ally_acid_damage']


def test_leap_support_once_after_all_hits():
    p,sid,ult,g=setup(leap=True,used=2); m=execute(p,sid,ult); assert m['complete']
    a=m['paths'][0]['actions'][0]; r=a['peritya_support']
    assert r['hit_case_ids']==[221,222] and r['used_after']==3 and r['nominal_gain']==3
    assert [e['cause'] for e in a['klukai_resource']['events']]==['ally_acid_damage','ally_acid_support_damage']


def test_no_support_in_range():
    p,sid,ult,g=setup(radius=1); m=execute(p,sid,ult,rows=[condition(i,attack=100) for i in (1,2,210)]); assert m['complete']
    assert not m['paths'][0]['actions'][0]['peritya_support']['fired']


def test_missing_secondary_blocks_before_support():
    p,sid,ult,g=setup(); m=execute(p,sid,ult,rows=[condition(i,attack=100) for i in (1,2,201)])
    assert not m['complete']


def test_footprint_entity_once():
    p,sid,ult,g=setup(targets=((3,4),(4,5),(5,4))); multi(g,tid=2,offsets=((0,0),(-1,0)))
    m=execute(p,sid,ult); assert m['complete']
    a=m['paths'][0]['actions'][0]; assert a['mechty_area']['hit_target_ids']==[1,2]
    assert [h['target_id'] for h in a['hits'][:2]]==[1,2]


@pytest.mark.parametrize('bad',['rank','key','duplicate','missing','assumption','no_config'])
def test_validation(bad):
    p,sid,ult,g=setup(); c=p['mechty_area']
    if bad=='rank': c['rank']=0
    if bad=='key': c['key_205103']=True
    if bad=='duplicate': c['casts'][0]['secondary_hits'][1]['case_id']=210
    if bad=='missing': c['casts'][0]['secondary_hits'].pop()
    if bad=='assumption': c['assume_manhattan_radius']=False
    if bad=='no_config': del p['mechty_area']
    with pytest.raises(ValueError): execute(p,sid,ult)


def test_shared_support_cap_with_ultimate():
    p,sid,ult,g=setup(used=5)
    p['peritya_support']['rules'].append(dict(source_case_id=2,case_id=224,spatial_hits=[dict(target_id=1,case_id=225),dict(target_id=2,case_id=226)]))
    m=execute(p,sid,ult); assert m['complete']
    a,b=m['paths'][0]['actions']
    assert a['peritya_support']['used_after']==6
    assert b['peritya_support']['reason']=='nominal_turn_cap'
    assert b['peritya_support']['used_after']==6


def test_no_support_configuration():
    p,sid,ult,g=setup()
    del p['peritya_support']; p['units']=[u for u in p['units'] if u['doll_id']!=1021]
    a=p['klukai_resource']['ultimate_area']; del a['assume_spatial_support']; a['assume_primary_only_support']=True
    allies=g['allies']; del allies['assume_spatial_support']; allies['assume_support_primary_target_only']=True
    allies['support_radius']=None; allies['units']=[u for u in allies['units'] if u['doll_id']!=1021]
    m=execute(p,sid,ult); assert m['complete']
    a=m['paths'][0]['actions'][0]; assert len(a['hits'])==2 and 'peritya_support' not in a


def test_walk_into_range():
    p,sid,ult,g=setup(); u=g['allies']['units'][-1]; u['tile']=[11,4]; u['skill_ranges'][0]['radius']=8
    # Exact distance 8 to center at first; move one tile farther away vertically.
    u['tile']=[11,3]; u['budget']=1
    m=execute(p,sid,ult); assert m['complete']
    a=m['paths'][0]['actions'][0]; assert a['movement']['cost']==1 and a['mechty_area']['distance']==8


def test_dead_secondary_is_not_hit():
    p,sid,ult,g=setup(); st={1:state(1000,20),2:state(0,0),3:state(1000,20)}
    m=execute(p,sid,ult,st=st,rows=[condition(i,attack=100) for i in (1,2,201)]); assert m['complete']
    a=m['paths'][0]['actions'][0]; assert a['mechty_area']['hit_target_ids']==[1]
    assert a['peritya_support']['case_id']==201


def test_support_uses_secondary_break_state():
    p,sid,ult,g=setup(); st={1:state(100,20),2:state(1000,5),3:state(1000,20)}
    rows=[condition(i,attack=100) for i in (1,2,210,202)]+[condition(202,True,attack=200)]
    m=execute(p,sid,ult,st=st,rows=rows); assert m['complete']
    a=m['paths'][0]['actions'][0]
    assert a['hits'][-1]['case_id']==202 and a['hits'][-1]['before']['broken']
    assert a['hits'][-1]['predicted_damage']==130
