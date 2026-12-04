"""Explicit pre-cast movement, not confirmed in-game path rules."""
from copy import deepcopy
from random import Random

import pytest

from gfl2tool.services.doll_combat.acid_matrix_movement import reachable_walks
from gfl2tool.services.doll_combat.acid_matrix_ultimate_area import _configure_geometry
from test_combat_acid_action_matrix_geometry import geometry
from test_combat_acid_action_matrix_ultimate_area import make
from test_combat_acid_action_matrix_footprints import multi
from test_combat_acid_action_matrix_pull import board, moving
from test_combat_acid_action_matrix_precision import enable
from test_combat_acid_action_matrix_toxic import combined, run
from test_combat_acid_action_matrix_dynamic import model
from test_combat_acid_action_matrix_area_acid import states
from test_combat_acid_vitals import state


def walking(g, budget=2, costs=()):
    g.pop('assume_only_ultimate_moves_caster')
    g['movement'] = dict(budget=budget,terrain_costs=[dict(tile=list(t),cost=c) for t,c in costs],
        assume_cardinal_steps=True,assume_enter_tile_cost=True,assume_live_enemies_block_walk=True,
        assume_one_budget_per_primary_cast=True,assume_no_extra_action_walk=True)
    return g


def test_weighted_path_detours_and_tie_is_stable():
    args = ((0,1),(5,3),frozenset(),frozenset(),dict(budget=4,costs={(1,1):5}))
    walks = dict(reachable_walks(*args))
    assert walks[(2,1)]['cost']==4
    assert walks[(2,1)]['path']==[[0,1],[0,0],[1,0],[2,0],[2,1]]
    assert (1,1) not in walks and walks[(0,1)]['cost']==0
    assert dict(reachable_walks(*args))==walks


def test_ultimate_walk_unlocks_cardinal_dash():
    p,sid=make(3); g=geometry(p,((4,5),(5,7),(10,10)),start=(2,4),destinations=((7,5),))['geometry']
    walking(g,1); old=deepcopy(p)
    m=model(run(p,slots=((1,sid,1),))); path=m['paths'][0]; a=path['actions'][0]
    assert m['complete'] and p==old
    assert a['movement']['destination']==[2,5] and a['movement']['cost']==1
    assert a['ultimate_area']['geometry']['origin']==[2,5]
    assert a['ultimate_area']['hit_target_ids']==[1,2] and path['projected_klukai_position']==[7,5]


def test_precision_walk_unlocks_range():
    p=combined(rank=4,initial=()); p['units']=p['units'][:1]; enable(p,4)
    moving(p,((11,4),(10,6),(10,10)))
    walking(p['klukai_resource']['precision']['pull']['geometry'],1)
    m=model(run(p,slots=((1,10520502,1),))); path=m['paths'][0]
    assert m['complete'] and path['actions'][0]['movement']['destination']==[3,4]
    assert path['projected_klukai_position']==[3,4]


@pytest.mark.parametrize('alive',[True,False])
def test_live_footprint_blocks_walk_dead_frees(alive):
    p,sid=make(3); g=geometry(p,((4,5),(3,5),(10,10)),start=(2,4),destinations=((7,5),))['geometry']
    multi(g,2,((0,0),(-1,0))); walking(g,1)
    st=states(); st[2]=state(1000 if alive else 0,0)
    m=model(run(p,st,slots=((1,sid,1),))); assert m['complete']==(not alive)
    assert all(c['movement']['destination']!=[2,5] for c in m['paths'][0]['actions'][0]['skill_selection']['candidates']) if alive else m['paths'][0]['actions'][0]['movement']['destination']==[2,5]


@pytest.mark.parametrize('bad',['budget','bool','cost','duplicate','outside','blocked','assumption','old_assumption'])
def test_invalid_movement(bad):
    g=walking(board(((4,4),(6,4),(10,10)),blocked=((3,3),)),costs=(((3,4),2),))
    cfg=g['movement']
    if bad=='budget': cfg['budget']=9
    if bad=='bool': cfg['budget']=True
    if bad=='cost': cfg['terrain_costs'][0]['cost']=0
    if bad=='duplicate': cfg['terrain_costs']*=2
    if bad=='outside': cfg['terrain_costs'][0]['tile']=[12,4]
    if bad=='blocked': cfg['terrain_costs'][0]['tile']=[3,3]
    if bad=='assumption': cfg['assume_no_extra_action_walk']=False
    if bad=='old_assumption': g['assume_only_ultimate_moves_caster']=True
    with pytest.raises(ValueError): _configure_geometry(g,states())


def test_random_walk_cost_against_relaxation():
    rng=Random(394)
    for _ in range(100):
        size=(5,5); start=(2,2); tiles={(x,y) for x in range(5) for y in range(5)}
        blocked=frozenset(t for t in tiles-{start} if rng.random()<.2)
        costs={t:rng.randint(1,4) for t in tiles}; budget=rng.randint(0,8)
        got=dict(reachable_walks(start,size,blocked,frozenset(),dict(budget=budget,costs=costs)))
        dist={start:0}
        for _ in range(budget):
            for a,d in list(dist.items()):
                for b in tiles-blocked:
                    if abs(a[0]-b[0])+abs(a[1]-b[1])==1 and d+costs[b]<=budget:
                        dist[b]=min(dist.get(b,100),d+costs[b])
        assert {t:w['cost'] for t,w in got.items()}==dist
        for t,w in got.items():
            path=[tuple(v) for v in w['path']]
            assert path[0]==start and path[-1]==t and sum(costs[v] for v in path[1:])==w['cost']
            assert not set(path)&blocked


def test_no_walk_on_recast():
    from test_combat_acid_action_matrix_ultimate_recast import enable as recast, execute
    p,sid=make(3); recast(p,sid,tid=3)
    g=geometry(p,((3,4),(4,6),(8,4)),destinations=((6,4),(10,4)),primaries=(1,3))['geometry']
    walking(g,1)
    m=model(execute(p,sid)); assert m['complete']
    a,b=m['paths'][0]['actions']
    assert a['movement']['cost']==0 and 'movement' not in b
    assert b['ultimate_area']['geometry']['origin']==[6,4]


def test_walk_and_automatic_landing_joint_search():
    from test_combat_acid_action_matrix_spatial_search import auto
    p,sid=make(3); g=geometry(p,((3,5),(5,7),(10,10)),start=(2,4))['geometry']
    walking(g,1); auto(p)
    m=model(run(p,slots=((1,sid,1),))); assert m['complete']
    a=m['paths'][0]['actions'][0]
    assert a['ultimate_area']['hit_target_ids']==[1,2]
    assert a['movement']['destination']==a['ultimate_area']['geometry']['origin']
    assert a['skill_selection']['selected_destination']==a['ultimate_area']['geometry']['destination']
    assert len({tuple(c['movement']['destination']) for c in a['skill_selection']['candidates']})>1


def test_recast_cannot_walk_to_align_second_dash():
    from test_combat_acid_action_matrix_ultimate_recast import enable as recast, execute
    p,sid=make(3); recast(p,sid,tid=3)
    g=geometry(p,((3,4),(4,6),(8,4)),destinations=((6,4),(10,5)),primaries=(1,3))['geometry']
    walking(g,1)
    # A second dash could be aligned by walking one tile, but a recast must not walk.
    m=model(execute(p,sid)); assert not m['complete']
