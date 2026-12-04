"""Opt-in branch-local tick radius and exhaustive cardinal landing search."""
from copy import deepcopy
from random import Random

import pytest

from gfl2tool.services.doll_combat.acid_matrix_tick_damage import resolve_tick_area
from gfl2tool.services.doll_combat.acid_matrix_death_chain import spatial_chain_config
from gfl2tool.services.doll_combat.acid_matrix_ultimate_area import ultimate_landing_contexts
from test_combat_acid_action_matrix_spatial import spatial, ch
from test_combat_acid_action_matrix_pull import moving
from test_combat_acid_action_matrix_precision import enable
from test_combat_acid_action_matrix_tick_damage import enable as tick_damage
from test_combat_acid_action_matrix_toxic import combined, run, tick
from test_combat_acid_action_matrix_ultimate_area import make, area_config
from test_combat_acid_action_matrix_ultimate_recast import enable as recast, execute
from test_combat_acid_action_matrix_global_ultimate import global_setup
from test_combat_acid_action_matrix_geometry import geometry
from test_combat_acid_action_matrix_dynamic import model
from test_combat_acid_action_matrix_area_acid import states
from test_combat_acid_vitals import state


def radius_row(row, radius, damage=True):
    row.pop('tick_target_ids')
    row['tick_radius']=radius
    if damage:
        row['tick_damage_factors']=[dict(target_id=i,factor_permille=1000) for i in (1,2,3)]


def auto(p):
    a=p['klukai_resource']['ultimate_area']
    a['assume_enumerate_all_landings']=True
    for row in a['casts']:
        row.pop('destination')
    return p


@pytest.mark.parametrize('damage',[False,True])
def test_tick_after_pull(damage):
    p=combined(rank=4,initial=(),acid=((1,2,2),),boundaries=[dict(tick(2,1,1,targets=(1,2,3)),attack=100)])
    p['units']=p['units'][:1]; enable(p,4)
    spatial(moving(p,((4,4),(7,4),(8,4))))
    if damage:
        tick_damage(p)
    radius_row(p['klukai_resource']['strong_acid']['boundaries'][0],2,damage)
    before=deepcopy(p)
    r=run(p,slots=((1,10520502,1),(2,10520502,1)),ch=ch()); m=model(r)
    assert m['complete'] and p==before and not r['damage_scoring']
    e=m['paths'][0]['actions'][1]['strong_acid']['preceding_boundaries'][0]
    assert e['tick_target_ids']==[1,2] and e['tick_distance_snapshot']=={1:0,2:2,3:4}
    assert [x['target_id'] for x in e['nominal_tick_target_bases']]==[1,2]
    assert not e['actual_tick_radius_confirmed'] and not r['skill_policy']['klukai_resource']['area_tick_targets_explicit_only']
    if damage:
        assert [x['target_id'] for x in e['conditional_tick_hits']]==[1,2]


@pytest.mark.parametrize('bad',['missing_factor','mixed','bool','negative','not_spatial','unknown_factor'])
def test_invalid_radius(bad):
    p=combined(rank=4,initial=(),acid=((1,2,2),),boundaries=[dict(tick(2,1,1,targets=(1,2,3)),attack=100)])
    p['units']=p['units'][:1]; enable(p,4); moving(p); tick_damage(p)
    if bad!='not_spatial': spatial(p)
    row=p['klukai_resource']['strong_acid']['boundaries'][0]; radius_row(row,2)
    if bad=='missing_factor': row['tick_damage_factors'].pop()
    if bad=='mixed': row['tick_target_ids']=[1,2,3]
    if bad=='bool': row['tick_radius']=True
    if bad=='negative': row['tick_radius']=-1
    if bad=='unknown_factor': row['tick_damage_factors'][0]['target_id']=99
    with pytest.raises(ValueError): run(p,slots=((1,10520502,1),(2,10520502,1)),ch=ch())


def test_global_radius_targets():
    p,sid=global_setup(acid=((3,2,2),),attack=1)
    area_config(p); geometry(p,((3,4),(4,6),(11,11))); spatial(p)
    for row in p['klukai_resource']['toxic_cast']['global_ultimate']['tick_areas']:
        radius_row(row,3)
    r=run(p,slots=((1,sid,1),),ch=ch()); m=model(r)
    assert m['complete']
    rows=m['paths'][0]['actions'][0]['global_ultimate']['ticks']
    assert {r['target_id']:r['tick_target_ids'] for r in rows}=={1:[1,2],2:[1,2],3:[3]}
    assert not r['skill_policy']['klukai_resource']['area_tick_targets_explicit_only']


def test_auto_selects_max_hits():
    p,sid=make(3); geometry(p,((3,4),(8,4),(9,5)))
    auto(p); before=deepcopy(p)
    r=run(p,slots=((1,sid,1),)); m=model(r); a=m['paths'][0]['actions'][0]
    assert m['complete'] and p==before and not r['damage_scoring']
    assert a['ultimate_area']['hit_target_ids']==[1,2,3]
    assert a['skill_selection']['selected_destination']==[9,4]
    assert r['skill_policy']['klukai_resource']['ultimate_area_enumerates_landings']
    assert len(a['skill_selection']['candidates'])==10
    assert any('ultimate_geometry_destination_occupied' in c['blocking_reasons'] for c in a['skill_selection']['candidates'])


def test_auto_recast_reenumerates():
    p,sid=make(3); recast(p,sid,tid=3)
    geometry(p,((3,4),(4,6),(8,4)),destinations=((6,4),(10,4)),primaries=(1,3))
    auto(p); m=model(execute(p,sid)); path=m['paths'][0]; a,b=path['actions']
    assert m['complete'] and b['ultimate_area']['recast_executed']
    assert b['ultimate_area']['geometry']['origin']==a['ultimate_area']['geometry']['destination']
    assert b['skill_selection']['selected_destination']==b['ultimate_area']['geometry']['destination']


@pytest.mark.parametrize('bad',['explicit_destination','false_flag','no_geometry'])
def test_auto_invalid_config(bad):
    p,sid=make(3); geometry(p); auto(p); a=p['klukai_resource']['ultimate_area']
    if bad=='explicit_destination': a['casts'][0]['destination']=[6,4]
    if bad=='false_flag': a['assume_enumerate_all_landings']=False
    if bad=='no_geometry': a.pop('geometry')
    with pytest.raises(ValueError): run(p,slots=((1,sid,1),))


def test_auto_no_legal_path():
    p,sid=make(3); geometry(p,blocked=((3,4),),tiles=((4,4),(4,6),(5,7)))
    auto(p); m=model(run(p,slots=((1,sid,1),)))
    assert not m['complete']
    assert all(not c['legal_under_supplied_rules'] for c in m['paths'][0]['actions'][0]['skill_selection']['candidates'])


def test_random_enumeration_and_radius_oracle():
    rng=Random(391)
    for _ in range(200):
        w,h=rng.randint(5,20),rng.randint(5,20); x,y=rng.randrange(w),rng.randrange(h)
        cfg=dict(enumerate_landings=True,position=(x,y),geometry=dict(board_size=(w,h)),casts={1:dict(destination=None)})
        got=[r['casts'][1]['destination'] for r in ultimate_landing_contexts(cfg,dict(skill_id=10520402),dict(case_id=1))]
        expected=sorted((a,b) for a in range(w) for b in range(h) if (a==x or b==y) and 4<=abs(a-x)+abs(b-y)<=8)
        assert got==(expected or [(x,y)]) and cfg['casts'][1]['destination'] is None
        tiles=dict(enumerate(rng.sample([(a,b) for a in range(w) for b in range(h)],8),1))
        st={i:state(rng.choice((0,1000)),0) for i in tiles}; radius=rng.randrange(10)
        event=dict(target_id=1,tick_radius=radius)
        chain=spatial_chain_config({},((x,y),tuple(tiles.items())))
        result=resolve_tick_area(event,st,chain)
        assert result['tick_target_ids']==sorted(i for i,t in tiles.items() if st[i]['hp'] and sum(abs(a-b) for a,b in zip(t,tiles[1]))<=radius)
