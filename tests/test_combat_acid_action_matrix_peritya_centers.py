"""Tile-targeted Suppression: independent aim tile and damage operand anchor."""
from copy import deepcopy
from random import Random
import pytest
from gfl2tool.services.doll_combat.peritya_area import area_center_candidates, area_candidate, finish_peritya_area
from test_combat_acid_action_matrix_peritya_area import setup, go
from test_combat_acid_action_matrix_peritya_key_state import keys
from test_combat_acid_action_matrix_dynamic import condition
from test_combat_acid_vitals import state


def configured(skill=10210702, rank=2, targets=((3,4),(3,8),(10,10)), **kwargs):
    p,sid=setup(skill,rank,targets,**kwargs)
    p['peritya_area']['enumerate_centers']=True
    return p,sid


def test_empty_center_selected_and_both_pulled():
    p,sid=configured()
    old=deepcopy(p)
    m=go(p,sid,10210702)
    assert m['complete'] and p==old
    a=m['paths'][0]['actions'][0]
    r=a['peritya_area']
    assert r['center_tile']==[3,6] and r['center_id'] is None
    assert r['operand_anchor_id']==1 and r['center_occupied_by_target_ids']==[]
    assert r['hit_target_ids']==[1,2] and r['applied_cooldown_reduction']==2
    assert r['pull']['target_tiles_after']=={1:[3,5],2:[3,7],3:[10,10]}
    assert a['skill_selection']['selected_center_tile']==[3,6]
    assert [h['predicted_damage'] for h in a['hits']]==[90,90]


@pytest.mark.parametrize('skill,rank,keys_on',[(10210701,0,False),(10210702,2,False),(10210711,0,True),(10210712,6,True)])
def test_all_suppression_variants(skill,rank,keys_on):
    p,sid=configured(skill,rank,((3,4),(3,6),(10,10)),immune=(2,) if keys_on else ())
    if keys_on:
        keys(p,[202104]); p['peritya_keys'].pop('state'); p['peritya_keys']['immune_target_ids']=[2]
    m=go(p,sid,skill)
    assert m['complete']
    r=m['paths'][0]['actions'][0]['peritya_area']
    assert r['hit_target_ids']==[1,2]
    assert r['radius']==(1 if rank<2 else 2)
    if keys_on:
        assert next(e for e in r['pull']['events'] if e['target_id']==2)['reason']=='immune'


def test_blocked_center_excluded():
    p,sid=configured()
    p['klukai_resource']['ultimate_area']['geometry']['blocked_tiles']=[[3,6]]
    m=go(p,sid,10210702)
    assert m['complete']
    a=m['paths'][0]['actions'][0]
    assert a['peritya_area']['center_tile']!=[3,6]
    assert all(c['geometry']['center_tile']!=[3,6] for c in a['skill_selection']['candidates'])


def test_missing_secondary_does_not_silently_choose_known_center():
    p,sid=configured()
    m=go(p,sid,10210702,rows=[condition(i,attack=100) for i in (1,2,211)])
    assert not m['complete']
    assert m['paths'][0]['blocking']['reason']=='incomplete_skill_policy_comparison'


@pytest.mark.parametrize('value',[1,'true',None])
def test_invalid_flag(value):
    p,sid=configured(); p['peritya_area']['enumerate_centers']=value
    with pytest.raises(ValueError): go(p,sid,10210702)


def test_erosion_not_tile_targeted():
    p,sid=configured(10210502,1)
    p['peritya_area']['erosion']=True
    with pytest.raises(ValueError,match='영역 제압 후보'): go(p,sid,10210502)


def test_footprint_overlap_and_center_collision():
    from test_combat_acid_action_matrix_footprints import multi
    p,sid=configured(targets=((3,4),(3,8),(10,10)))
    g=p['klukai_resource']['ultimate_area']['geometry']
    multi(g,2,((0,0),(0,-1)))
    g.pop('assume_static_target_anchors',None); g.pop('assume_branch_local_single_tile_targets',None)
    g['assume_branch_local_target_anchors']=True
    m=go(p,sid,10210702)
    assert m['complete']
    a=m['paths'][0]['actions'][0]
    assert a['peritya_area']['hit_target_ids']==[1,2]
    assert next(e for e in a['peritya_area']['pull']['events'] if e['target_id']==2)['reason']=='immune'


def test_enumeration_matches_bruteforce():
    rng=Random(404)
    for _ in range(200):
        w,h=rng.randint(4,18),rng.randint(4,18)
        pts=rng.sample([(x,y) for x in range(w) for y in range(h)],4)
        caster,anchor,other,wall=pts
        radius=rng.choice((1,2)); skill=10210701 if radius==1 else 10210702
        pos=((0,0),((1,anchor),(2,other)),(),((1021,caster),))
        st={1:state(1000,10),2:state(1000,10)}
        ref=dict(case_id=1,target_id=1)
        cfg=dict(enumerate_centers=True,casts={1:{1:ref,2:dict(case_id=2,target_id=2)}},geometry=dict(board_size=(w,h),blocked_tiles={wall}))
        expected=[(x,y) for x in range(w) for y in range(h) if (x,y)!=wall and abs(x-caster[0])+abs(y-caster[1])<=8 and abs(x-anchor[0])+abs(y-anchor[1])<=radius]
        actual=list(area_center_candidates(cfg,dict(skill_id=skill),ref,st,pos))
        assert actual==(expected or [anchor])
        for tile in actual:
            r,reason,_=area_candidate(cfg,dict(skill_id=skill),ref,st,pos,tile)
            assert bool(reason)==(not expected)
            if expected: assert 1 in r['hit_target_ids']


def test_tile_occupant_and_ally_collision():
    pos=((0,0),((1,(3,3)),(2,(4,3))),(),((1021,(3,2)),))
    st={1:state(1000,10),2:state(1000,10)}
    ref=dict(case_id=1,target_id=1)
    cfg=dict(casts={1:{1:ref,2:dict(case_id=2,target_id=2)}},geometry=dict(board_size=(6,6),blocked_tiles=set()),immune_target_ids=frozenset())
    r,reason,_=area_candidate(cfg,dict(skill_id=10210702),ref,st,pos,(3,3))
    assert not reason and r['center_occupied_by_target_ids']==[1]
    after=finish_peritya_area(cfg,r,st,pos)['pull']
    assert after['target_tiles_after']=={1:[3,3],2:[4,3]}
    r,reason,_=area_candidate(cfg,dict(skill_id=10210702),ref,st,pos,(3,2))
    assert not reason
    assert finish_peritya_area(cfg,r,st,pos)['pull']['target_tiles_after'][1]==[3,3]


def test_future_coverage_breaks_equal_hit_count_tie():
    p,sid=configured(targets=((3,4),(4,7),(3,6)))
    m=go(p,sid,10210702)
    assert m['complete']
    a,b=m['paths'][0]['actions']
    assert a['peritya_area']['center_tile']==[4,5]
    assert b['ultimate_area']['hit_target_ids']==[1,2,3]
    rows={tuple(c['geometry']['center_tile']):c for c in a['skill_selection']['candidates']}
    assert rows[3,6]['geometry']['hit_target_ids']==rows[4,5]['geometry']['hit_target_ids']==[1,2,3]
    assert rows[3,6]['expected_effective_hp_loss']=='510'
    assert rows[4,5]['expected_effective_hp_loss']=='660'


def test_center_range_is_not_anchor_range():
    pos=((0,0),((1,(10,1)),(2,(9,1))),(),((1021,(1,1)),))
    st={1:state(1000,10),2:state(1000,10)}
    ref=dict(case_id=1,target_id=1)
    cfg=dict(enumerate_centers=True,casts={1:{1:ref,2:dict(case_id=2,target_id=2)}},geometry=dict(board_size=(12,12),blocked_tiles=set()))
    a=dict(skill_id=10210702)
    assert 'peritya_suppression_center_outside_radius' in area_candidate(cfg,a,ref,st,pos)[1]
    assert list(area_center_candidates(cfg,a,ref,st,pos))==[(8,1),(9,1)]
    assert all(not area_candidate(cfg,a,ref,st,pos,t)[1] for t in ((8,1),(9,1)))


def test_critical_branches_keep_independent_center_pull():
    p,sid=configured()
    p['klukai_resource']['ultimate_area']['casts'][0]['secondary_targets'][0]['base_damage']=0
    # A lethal secondary crit must not move that target in the critical path.
    st={1:state(1000,10),2:state(110,10),3:state(1000,10)}
    rows=[condition(i,attack=100) for i in (1,2,211)]+[condition(210,attack=100,critical=None,rate=25)]
    m=go(p,sid,10210702,st=st,rows=rows)
    assert m['complete']
    paths={v['probability']:v for v in m['paths']}
    for probability,reason,expected in [('1/4','dead',[3,8]),('3/4','moved',[3,7])]:
        r=paths[probability]['actions'][0]['peritya_area']
        assert r['center_tile']==[3,6]
        event=next(e for e in r['pull']['events'] if e['target_id']==2)
        assert event['reason']==reason and event['after']==expected


def test_opt_out_preserves_anchor_cast():
    p,sid=configured(); p['peritya_area']['enumerate_centers']=False
    a=go(p,sid,10210702)['paths'][0]['actions'][0]
    assert a['peritya_area']['center_id']==1 and a['peritya_area']['center_tile']==[3,4]
    assert a['peritya_area']['hit_target_ids']==[1]
    assert 'selected_center_tile' not in a['skill_selection']
