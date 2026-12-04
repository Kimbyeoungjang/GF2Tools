"""Explicit multi-tile target footprint hypothesis; unique entity hits."""
from copy import deepcopy
from random import Random

import pytest

from gfl2tool.services.doll_combat.acid_matrix_ultimate_area import (
    _configure_geometry, position_from_geometry, position_areas, footprint_distance)
from gfl2tool.services.doll_combat.acid_matrix_death_chain import spatial_chain_config
from gfl2tool.services.doll_combat.acid_matrix_tick_damage import resolve_tick_area
from test_combat_acid_action_matrix_geometry import geometry
from test_combat_acid_action_matrix_ultimate_area import make
from test_combat_acid_action_matrix_pull import board, moving
from test_combat_acid_action_matrix_precision import enable
from test_combat_acid_action_matrix_toxic import combined, run, tick
from test_combat_acid_action_matrix_tusk import tusk
from test_combat_acid_action_matrix_spatial import spatial, ch
from test_combat_acid_action_matrix_dynamic import model
from test_combat_acid_action_matrix_area_acid import states
from test_combat_acid_vitals import state


def multi(g, tid=2, offsets=((0,0),(0,-1),(1,-1),(1,0))):
    for k in ('branch_local','static'):
        old=f'assume_{k}_single_tile_targets'
        if old in g:
            g[f'assume_{k}_target_anchors']=g.pop(old)
    g.update(target_footprints=[dict(target_id=tid,offsets=[list(t) for t in offsets])],
             assume_minimum_occupied_tile_distance=True,assume_multi_tile_targets_immovable=True)
    return g


def test_ultimate_partial_footprint_counts_once():
    p,sid=make(3,bosses=(2,)); a=geometry(p,((3,4),(4,7),(10,10)))
    multi(a['geometry']); old=deepcopy(p)
    r=run(p,slots=((1,sid,1),)); m=model(r); path=m['paths'][0]; a=path['actions'][0]['ultimate_area']
    assert m['complete'] and p==old and not r['damage_scoring']
    assert a['hit_target_ids']==[1,2] and a['boss_hit'] and a['count_bonus_percent']==50
    assert [h['target_id'] for h in a['secondary_hits']]==[2]
    assert path['projected_target_footprints'][2]==[[4,6],[4,7],[5,6],[5,7]]
    assert r['skill_policy']['klukai_resource']['multi_tile_targets']


@pytest.mark.parametrize('alive',[True,False])
def test_landing_on_non_anchor(alive):
    p,sid=make(3); a=geometry(p,((3,4),(6,5),(10,10)))
    multi(a['geometry']); st=states(); st[2]=state(1000 if alive else 0,0)
    m=model(run(p,st,slots=((1,sid,1),))); path=m['paths'][0]
    assert m['complete']==(not alive)
    if alive:
        assert 'ultimate_geometry_destination_occupied' in path['actions'][0]['skill_selection']['candidates'][0]['blocking_reasons']
    else:
        assert path['projected_klukai_position']==[6,4]
        assert path['actions'][0]['ultimate_area']['hit_target_ids']==[1]


@pytest.mark.parametrize('bad',['duplicate','no_anchor','off_board','overlap','obstacle','caster','unknown','bool','missing_assumption','oversize'])
def test_invalid_footprints(bad):
    g=multi(board(((4,4),(6,4),(10,10))))
    row=g['target_footprints'][0]
    if bad=='duplicate': row['offsets'].append([0,0])
    if bad=='no_anchor': row['offsets'].remove([0,0])
    if bad=='off_board': row['offsets'].append([6,0])
    if bad=='overlap': row['offsets'].append([-2,0])
    if bad=='obstacle': g['blocked_tiles']=[[7,3]]
    if bad=='caster': row['offsets'].append([-4,0])
    if bad=='unknown': row['target_id']=99
    if bad=='bool': row['offsets'].append([True,0])
    if bad=='missing_assumption': g['assume_multi_tile_targets_immovable']=False
    if bad=='oversize': row['offsets']=[[0,0]]+[[i,1] for i in range(64)]
    with pytest.raises(ValueError): _configure_geometry(g,states())


def test_precision_range_and_immovable():
    p=combined(rank=4,initial=()); p['units']=p['units'][:1]; enable(p,4)
    moving(p,((4,4),(8,4),(4,8)))
    multi(p['klukai_resource']['precision']['pull']['geometry'],offsets=((0,0),(-1,0)))
    m=model(run(p,slots=((1,10520502,1),))); path=m['paths'][0]; a=path['actions'][0]['precision']
    assert m['complete'] and [h['target_id'] for h in a['hits']]==[1,2]
    assert a['hits'][1]['distance']==3
    assert next(e for e in a['pull']['events'] if e['target_id']==2)['reason']=='immune'
    assert path['projected_target_footprints'][2]==[[7,4],[8,4]]


def test_precision_center_edge_and_collision():
    p=combined(rank=4,initial=()); p['units']=p['units'][:1]; enable(p,4)
    moving(p,((10,4),(7,4),(7,5)))
    multi(p['klukai_resource']['precision']['pull']['geometry'],1,((0,0),(-1,0),(-2,0),(-2,1)))
    m=model(run(p,slots=((1,10520502,1),))); path=m['paths'][0]; a=path['actions'][0]['precision']
    assert m['complete'] and [h['target_id'] for h in a['hits']]==[1,2,3]
    assert all(e['reason']=='blocked' for e in a['pull']['events'] if e['target_id']!=1)


def test_spatial_tusk_edge_distance():
    p,sid=make(3); a=geometry(p,((3,4),(9,4),(5,7)))
    multi(a['geometry'],offsets=((0,0),(-1,0),(-2,0)))
    spatial(tusk(p)); m=model(run(p,slots=((1,sid,1),),ch=ch())); a=m['paths'][0]['actions'][0]['tusk']
    assert m['complete'] and [(h['target_id'],h['distance']) for h in a['hits']]==[(2,1),(1,3),(3,4)]


def test_toxic_and_tick_use_edge_distance():
    p=combined(rank=4,initial=((1,2),),acid=((1,2,2),),boundaries=[dict(tick(2,1,1,targets=(1,2,3)),attack=100)])
    p['units']=p['units'][:1]; enable(p,4); spatial(moving(p,((4,4),(8,4),(10,10))))
    multi(p['klukai_resource']['precision']['pull']['geometry'],offsets=((0,0),(-1,0),(-2,0)))
    row=p['klukai_resource']['strong_acid']['boundaries'][0]; row.pop('tick_target_ids'); row['tick_radius']=2
    m=model(run(p,slots=((1,10520502,1),(2,10520502,1)),ch=ch((1,)))); assert m['complete']
    e=m['paths'][0]['actions'][1]['strong_acid']['preceding_boundaries'][0]
    assert e['tick_target_ids']==[1,2] and e['toxic_spread_target_ids']==[2] and e['tick_distance_snapshot'][2]==2


def test_dead_footprint_overlap_distance_zero():
    g=_configure_geometry(multi(board(((4,4),(6,4),(10,10)))),states())
    pos=position_from_geometry(g); pos=(pos[0],((1,(7,3)),(2,(6,4)),(3,(10,10))),pos[2])
    c=spatial_chain_config(ch(),pos)
    assert next(r['distance'] for r in c['distances'] if (r['a'],r['b'])==(1,2))==0
    assert resolve_tick_area(dict(target_id=2,tick_radius=0),states(),c)['tick_target_ids']==[1,2]


def test_random_distance_reference():
    rng=Random(393)
    for _ in range(200):
        a={(rng.randrange(12),rng.randrange(12)) for _ in range(5)}
        b={(rng.randrange(12),rng.randrange(12)) for _ in range(5)}
        assert footprint_distance(a,b)==next(d for d in range(23) if any((x+dx,y+dy) in b for x,y in a for dx in range(-d,d+1) for dy in range(-d,d+1) if abs(dx)+abs(dy)==d))


def test_death_burst_from_non_anchor_edge():
    p=combined(rank=4,initial=((1,2),)); p['units']=p['units'][:1]; enable(p,4)
    spatial(moving(p,((4,4),(8,4),(11,11))))
    multi(p['klukai_resource']['precision']['pull']['geometry'],1,((0,0),(1,0),(2,0)))
    st=states(); st[1]=state(50,0)
    m=model(run(p,st,slots=((1,10520502,1),),ch=ch((1,),((1,2,10),))))
    assert m['complete']
    b=m['paths'][0]['death_chains'][0]['bursts'][0]
    assert b['targets']==[2] and len(b['hits'])==1


def test_global_force_uses_footprints():
    from test_combat_acid_action_matrix_global_ultimate import global_setup
    from test_combat_acid_action_matrix_ultimate_area import area_config
    from test_combat_acid_action_matrix_spatial_search import radius_row
    p,sid=global_setup(initial=((3,2),),acid=((3,2,2),),attack=1)
    area_config(p); a=geometry(p,((3,4),(4,6),(10,6)))
    multi(a['geometry'],3,((0,0),(-1,0),(-2,0),(-3,0)))
    spatial(p)
    for row in p['klukai_resource']['toxic_cast']['global_ultimate']['tick_areas']:
        radius_row(row,3)
    m=model(run(p,slots=((1,sid,1),),ch=ch((3,)))); assert m['complete']
    g=m['paths'][0]['actions'][0]['global_ultimate']
    assert next(t for t in g['ticks'] if t['target_id']==3)['tick_target_ids']==[2,3]
    assert next(b for b in g['forced_chain']['bursts'] if b['origin']==3)['targets']==[2,3]


def test_auto_landing_avoids_boss_footprint():
    from test_combat_acid_action_matrix_spatial_search import auto
    p,sid=make(3); a=geometry(p,((3,4),(7,5),(10,10)))
    multi(a['geometry'],2,((0,0),(0,-1),(-1,-1)))
    auto(p); m=model(run(p,slots=((1,sid,1),))); assert m['complete']
    a=m['paths'][0]['actions'][0]; assert a['skill_selection']['selected_destination'] not in ([6,4],[7,4])
    assert a['ultimate_area']['hit_target_ids']==[1,2]
