"""Explicit precision pull and branch-local spatial continuation."""
from copy import deepcopy
from random import Random

import pytest

from gfl2tool.services.doll_combat.acid_matrix_precision import _pull_targets
from test_combat_acid_action_matrix_precision import setup, execute, enable
from test_combat_acid_action_matrix_geometry import geometry
from test_combat_acid_action_matrix_ultimate_area import make
from test_combat_acid_action_matrix_toxic import run, combined
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_area_acid import states
from test_combat_acid_vitals import state


def board(tiles, start=(2,4), blocked=()):
    return dict(board_size=[12,12],initial_caster_tile=list(start),
        target_tiles=[dict(target_id=i,tile=list(t)) for i,t in enumerate(tiles,1)],
        blocked_tiles=[list(t) for t in blocked],assume_cardinal_rectangle_excludes_origin=True,
        assume_branch_local_single_tile_targets=True,assume_only_ultimate_moves_caster=True,
        assume_blocked_tiles_stop_dash=True,assume_enemies_traversable_but_not_destination=True)


def moving(p, tiles=((4,4),(6,4),(7,5)), start=(2,4), blocked=(), immune=(), shared=False):
    c=p['klukai_resource']['precision']
    c.pop('assume_static_distances')
    c.pop('assume_no_child_stability_or_movement')
    c['assume_no_child_stability']=True
    for center in c['centers']:
        center.pop('cast_distance')
        for row in center['targets']:
            row.pop('distance')
    c['pull']=dict(immune_target_ids=list(immune),assume_manhattan_radius=True,
        assume_damage_then_pull=True,assume_nearest_first_target_id_ties=True,
        assume_x_then_y_free_step=True,assume_dead_tiles_free=True,
        assume_other_effect_distances_remain_declared=True)
    if not shared:
        c['pull']['geometry']=board(tiles,start,blocked)
    return p


@pytest.mark.parametrize('rank',range(7))
def test_all_ranks_pull_and_range(rank):
    p=moving(setup(rank)); original=deepcopy(p); report=execute(p); m=model(report)
    path=m['paths'][0]; r=path['actions'][0]['precision']
    assert p==original and m['complete'] and not report['damage_scoring']
    assert r['automatic_movement'] and r['pull']['actual_movement_confirmed'] is False
    assert [h['target_id'] for h in r['hits']]==[1,2]
    assert path['projected_target_tiles']=={1:[4,4],2:[5,4],3:[7,5]}
    assert path['projected_klukai_position']==[2,4]
    assert report['skill_policy']['klukai_resource']['precision_automatic_movement']


@pytest.mark.parametrize('tiles,blocked,immune,expected,reason',[
    (((4,4),(5,4),(6,4)),(),(),[5,4],'blocked'),
    (((4,4),(6,4),(9,9)),((5,4),),(),[6,4],'blocked'),
    (((4,4),(5,5),(9,9)),((4,5),),(),[5,4],'moved'),
    (((4,4),(5,5),(9,9)),(),(),[4,5],'moved'),
    (((4,4),(6,4),(9,9)),(),(2,),[6,4],'immune'),
])
def test_collision_and_immunity(tiles,blocked,immune,expected,reason):
    m=model(execute(moving(setup(),tiles,blocked=blocked,immune=immune)))
    assert m['complete']; events=m['paths'][0]['actions'][0]['precision']['pull']['events']
    e=next(e for e in events if e['target_id']==2)
    assert e['after']==expected and e['reason']==reason


def test_dead_target_not_pulled_and_dead_tile_free():
    p=moving(setup(),((4,4),(5,4),(6,4)))
    st=states(); st[2]=state(1,0)
    path=model(execute(p,st))['paths'][0]; r=path['actions'][0]['precision']['pull']
    assert r['events'][1]['reason']=='dead'
    assert path['projected_target_tiles'][3]==[5,4]


def test_cast_outside_radius_is_illegal():
    p=moving(setup(),((11,11),(10,11),(9,11)))
    m=model(execute(p)); assert not m['complete']
    assert 'precision_geometry_cast_outside_radius' in m['paths'][0]['actions'][0]['skill_selection']['candidates'][0]['blocking_reasons']


def test_critical_branch_changes_occupancy():
    p=moving(setup(),((4,4),(5,4),(6,4)))
    st=states(); st[1]=state(140,0)
    # Keep the primary alive only on the normal-hit branch.
    p['klukai_resource']['precision']['centers'][0]['targets'][0]['factor_permille']=0
    m=model(execute(p,st,[condition(1,attack=100,critical=None,rate=25)]))
    paths={x['probability']:x for x in m['paths']}
    assert m['complete'] and paths['1/4']['projected_target_tiles'][2]==[4,4]
    assert paths['3/4']['projected_target_tiles'][2]==[5,4]
    assert paths['1/4']['projected_target_tiles'][3]==[5,4]
    assert paths['3/4']['projected_target_tiles'][3]==[6,4]
    assert m['precision_expectations']['moved_targets']=='1/2'


def test_following_precision_recomputes_range():
    p=combined(rank=4,initial=()); p['units']=p['units'][:1]
    enable(p,4); moving(p,((4,4),(7,4),(8,4)))
    m=model(run(p,slots=((1,10520502,1),(2,10520502,1))))
    assert m['complete']; a,b=m['paths'][0]['actions']
    assert a['precision']['hits'][1]['distance']==3 and b['precision']['hits'][1]['distance']==2
    assert m['paths'][0]['projected_target_tiles'][2]==[5,4]


def test_pull_changes_following_ultimate_hits():
    p,sid=make(3)
    enable(p,3)
    cfg=p['klukai_resource']['ultimate_area']; cfg['casts'][0]['case_id']=2
    geometry(p,((4,5),(5,7),(8,8)),destinations=((6,4),),primaries=(1,))
    # Use center at (4,5) to pull target 2 into the rectangle.
    cfg['geometry']=board(((4,5),(5,7),(8,8)),blocked=((4,7),))
    moving(p,shared=True)
    m=model(run(p,slots=((1,10520501,1),(2,sid,1))))
    assert m['complete']; path=m['paths'][0]; a,b=path['actions']
    assert a['precision']['pull']['target_tiles_after'][2]==[5,6]
    assert b['ultimate_area']['hit_target_ids']==[1,2]
    assert path['projected_klukai_position']==[6,4]
    assert path['projected_target_tiles'][2]==[5,6]


@pytest.mark.parametrize('bad',[lambda c:c.update(immune_target_ids=[9]),lambda c:c.update(immune_target_ids=[2,2]),
    lambda c:c.update(assume_damage_then_pull=False),lambda c:c['geometry'].update(assume_branch_local_single_tile_targets=False),
    lambda c:c['geometry']['target_tiles'][1].update(tile=[4,4]),lambda c:c.update(assume_other_effect_distances_remain_declared=False)])
def test_invalid_pull_config(bad):
    p=moving(setup()); bad(p['klukai_resource']['precision']['pull'])
    with pytest.raises(ValueError): execute(p)


def test_random_pull_invariants():
    rng=Random(389)
    for _ in range(200):
        tiles=dict(enumerate(rng.sample([(x,y) for x in range(8) for y in range(8) if (x,y)!=(0,0)],8),1))
        st={i:state(rng.choice((0,1000)),0) for i in tiles}
        blocked=frozenset(rng.sample([(x,y) for x in range(8) for y in range(8) if (x,y) not in set(tiles.values())|{(0,0)}],4))
        cfg=dict(geometry=dict(blocked_tiles=blocked),immune_target_ids=frozenset({3}))
        ids=[i for i,t in tiles.items() if sum(abs(a-b) for a,b in zip(t,tiles[1]))<=3]
        original=deepcopy(tiles); r=_pull_targets(cfg,tiles,(0,0),st,1,ids)
        assert tiles==original
        out={i:tuple(t) for i,t in r['target_tiles_after'].items()}
        live=[t for i,t in out.items() if st[i]['hp']]
        assert len(live)==len(set(live)) and not (set(live)&(blocked|{(0,0)}))
        for i,t in out.items():
            d=lambda a,b:sum(abs(x-y) for x,y in zip(a,b))
            assert d(t,tiles[i])<=1
            if t!=tiles[i]:
                assert i in ids and i!=1 and i!=3 and st[i]['hp'] and d(t,tiles[1])==d(tiles[i],tiles[1])-1


def test_precision_cast_range_uses_previous_dash_landing():
    p,sid=make(3); enable(p,3)
    c=p['klukai_resource']['precision']['centers'][0]; c['target_id']=3
    cfg=p['klukai_resource']['ultimate_area']
    geometry(p,((3,4),(4,6),(11,4)),destinations=((6,4),),primaries=(1,))
    cfg['geometry']=board(((3,4),(4,6),(11,4)))
    moving(p,shared=True)
    m=model(run(p,slots=((1,sid,1),(2,10520501,3))))
    assert m['complete']
    path=m['paths'][0]; rec=path['actions'][1]['skill_selection']['candidates'][0]
    assert rec['geometry']['cast_distance']==5 and path['projected_klukai_position']==[6,4]


def test_pull_into_landing_prevents_next_dash():
    p,sid=make(3); enable(p,3)
    cfg=p['klukai_resource']['ultimate_area']; cfg['casts'][0]['case_id']=2
    geometry(p,((5,4),(7,4),(10,8)),destinations=((6,4),),primaries=(1,))
    cfg['geometry']=board(((5,4),(7,4),(10,8)))
    moving(p,shared=True)
    m=model(run(p,slots=((1,10520501,1),(2,sid,1))))
    assert not m['complete']
    assert m['paths'][0]['actions'][0]['skill_selection']['candidates'][0]['proven_infeasible_continuation']


def test_untracked_ultimate_rejected_in_standalone_pull_mode():
    p=combined(rank=4,initial=()); p['units']=p['units'][:1]
    enable(p,4); moving(p)
    with pytest.raises(ValueError,match='공유 좌표'):
        run(p,slots=((1,10520502,1),(2,10520402,1)))
