"""Cardinal rectangular dash hypothesis with branch-local caster position."""
from copy import deepcopy
from random import Random

import pytest

from gfl2tool.services.doll_combat.acid_matrix_ultimate_area import ultimate_geometry_candidate
from test_combat_acid_action_matrix_ultimate_area import make
from test_combat_acid_action_matrix_ultimate_recast import enable, execute
from test_combat_acid_action_matrix_toxic import run, chain
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_area_acid import states
from test_combat_acid_vitals import state


def geometry(p, tiles=((3,4),(4,6),(5,7)), start=(2,4), destinations=((6,4),), primaries=(1,), blocked=(), size=(12,12)):
    cfg=p['klukai_resource']['ultimate_area']
    cfg.pop('assume_static_declared_area')
    cfg['geometry']=dict(board_size=list(size),initial_caster_tile=list(start),
        target_tiles=[dict(target_id=i,tile=list(t)) for i,t in enumerate(tiles,1)],
        blocked_tiles=[list(t) for t in blocked],assume_cardinal_rectangle_excludes_origin=True,
        assume_static_single_tile_targets=True,assume_only_ultimate_moves_caster=True,
        assume_blocked_tiles_stop_dash=True,assume_enemies_traversable_but_not_destination=True)
    for cast,destination,primary in zip(cfg['casts'],destinations,primaries,strict=True):
        cast.pop('dash_distance')
        cast['destination']=list(destination)
        cast['secondary_targets']=[dict(target_id=i,base_damage=100) for i in range(1,len(tiles)+1) if i!=primary]
    return cfg


@pytest.mark.parametrize('rank,narrow,ids,width,damage',[(0,False,[1,2],5,100),(1,True,[1],3,120),
    (3,False,[1,2],5,120),(4,True,[1],3,130),(6,False,[1,2,3],7,130),(6,True,[1],3,150)])
def test_width_rank_and_live_hit_count(rank,narrow,ids,width,damage):
    p,sid=make(rank,narrow); geometry(p); old=deepcopy(p)
    r=run(p,slots=((1,sid,1),)); m=model(r); path=m['paths'][0]; a=path['actions'][0]['ultimate_area']
    assert m['complete'] and p==old and not r['damage_scoring']
    assert a['automatic_geometry'] and not a['geometry']['actual_geometry_confirmed']
    assert a['hit_target_ids']==ids and a['width']==width and a['primary_damage']==damage
    assert a['geometry']['path']==[[3,4],[4,4],[5,4],[6,4]]
    assert len(a['geometry']['footprint'])==width*4 and path['projected_klukai_position']==[6,4]
    assert r['skill_policy']['klukai_resource']['ultimate_area_automatic_geometry']


@pytest.mark.parametrize('start,end,tiles', [((8,4),(4,4),((7,4),(5,6),(4,7))),
    ((4,2),(4,6),((4,3),(6,5),(7,6))),((4,8),(4,4),((4,7),(6,5),(7,4)))])
def test_other_cardinal_directions(start,end,tiles):
    p,sid=make(3); geometry(p,tiles,start,(end,))
    path=model(run(p,slots=((1,sid,1),)))['paths'][0]; a=path['actions'][0]['ultimate_area']
    assert a['hit_target_ids']==[1,2] and a['geometry']['path'][-1]==list(end)
    assert path['projected_klukai_position']==list(end)


def test_boundary_clip_and_origin_exclusion():
    p,sid=make(6); geometry(p,((3,0),(2,1),(6,3)),(2,0),((6,0),))
    a=model(run(p,slots=((1,sid,1),)))['paths'][0]['actions'][0]['ultimate_area']
    assert a['hit_target_ids']==[1,3] and len(a['geometry']['footprint'])==16
    assert [2,1] not in a['geometry']['footprint'] and [6,3] in a['geometry']['footprint']


@pytest.mark.parametrize('end,tiles,blocked,reason', [((5,4),((3,4),(4,6),(5,7)),(),'ultimate_geometry_invalid_cardinal_distance'),
    ((11,4),((3,4),(4,6),(5,7)),(),'ultimate_geometry_invalid_cardinal_distance'),
    ((6,5),((3,4),(4,6),(5,7)),(),'ultimate_geometry_invalid_cardinal_distance'),
    ((2,4),((3,4),(4,6),(5,7)),(),'ultimate_geometry_invalid_cardinal_distance'),
    ((6,4),((3,4),(6,4),(5,7)),(),'ultimate_geometry_destination_occupied'),
    ((6,4),((3,4),(4,6),(5,7)),((4,4),),'ultimate_geometry_blocked_path'),
    ((6,4),((1,4),(4,6),(5,7)),(),'ultimate_geometry_primary_outside_live_footprint')])
def test_illegal_candidate_is_not_executed(end,tiles,blocked,reason):
    p,sid=make(3); geometry(p,tiles,destinations=(end,),blocked=blocked)
    m=model(run(p,slots=((1,sid,1),))); path=m['paths'][0]
    assert not m['complete'] and path['projected_klukai_position']==[2,4]
    assert reason in path['actions'][0]['skill_selection']['candidates'][0]['blocking_reasons']
    assert not path['actions'][0]['hits']


def test_dead_destination_and_dead_boss_do_not_count():
    p,sid=make(3,bosses=(2,)); geometry(p,((3,4),(6,4),(5,7)))
    st=states(); st[2]=state(0,0)
    m=model(run(p,st,slots=((1,sid,1),))); a=m['paths'][0]['actions'][0]['ultimate_area']
    assert m['complete'] and a['hit_target_ids']==[1] and not a['boss_hit']


def test_recast_uses_landing_as_origin_and_new_hit_set():
    p,sid=make(3); enable(p,sid,tid=3)
    geometry(p,((3,4),(4,6),(8,4)),destinations=((6,4),(10,4)),primaries=(1,3))
    m=model(execute(p,sid)); path=m['paths'][0]; a,b=[x['ultimate_area'] for x in path['actions']]
    assert m['complete'] and a['hit_target_ids']==[1,2] and b['hit_target_ids']==[3]
    assert b['geometry']['origin']==a['geometry']['destination']==[6,4]
    assert path['projected_klukai_position']==[10,4] and b['recast_executed']


def test_recast_same_endpoint_is_infeasible():
    p,sid=make(3); enable(p,sid,tid=1)
    geometry(p,destinations=((6,4),(6,4)),primaries=(1,1))
    m=model(execute(p,sid)); assert not m['complete']


def test_recast_after_conditional_kills():
    p,sid=make(2); enable(p,sid,tid=3)
    geometry(p,((3,4),(4,6),(8,4)),destinations=((6,4),(10,4)),primaries=(1,3))
    st=states(); st[1]=state(125,0); st[2]=state(50,0)
    m=model(execute(p,sid,st,[condition(1,attack=100,critical=None,rate=25),condition(201,attack=100)]))
    assert m['complete']
    assert sorted((x['probability'],x['projected_klukai_position']) for x in m['paths'])==[('1/4',[10,4]),('3/4',[6,4])]


@pytest.mark.parametrize('change',[lambda c:c['geometry'].update(board_size=[0,12]),
    lambda c:c['geometry'].update(initial_caster_tile=[True,4]),
    lambda c:c['geometry']['target_tiles'].pop(),
    lambda c:c['geometry']['target_tiles'][1].update(tile=[3,4]),
    lambda c:c['geometry']['target_tiles'][0].update(tile=[2,4]),
    lambda c:c['geometry'].update(blocked_tiles=[[3,4]]),
    lambda c:c['geometry'].update(assume_only_ultimate_moves_caster=False),
    lambda c:c['casts'][0]['secondary_targets'].pop(),
    lambda c:c['casts'][0].update(destination=[12,4]),
    lambda c:c['casts'][0].update(dash_distance=4)])
def test_malformed_geometry_rejected(change):
    p,sid=make(3); cfg=geometry(p); change(cfg)
    with pytest.raises(ValueError): run(p,slots=((1,sid,1),))


def test_random_footprints_against_independent_projection():
    rng=Random(388)
    for _ in range(200):
        width=rng.choice((3,5,7)); rank=6 if width==7 else 3
        sid=10520412 if width==3 else 10520403 if width==7 else 10520402
        start=(10,10); axis=rng.randrange(2); sign=rng.choice((-1,1)); distance=rng.randint(4,8)
        end=tuple(v+sign*distance if i==axis else v for i,v in enumerate(start))
        tile_set=rng.sample([(x,y) for x in range(21) for y in range(21) if (x,y) not in (start,end)],20)
        tiles=dict(enumerate(tile_set,1)); st={i:state(rng.choice((0,1000)),0) for i in tiles}
        cfg=dict(rank=rank,casts={1:dict(destination=end)},geometry=dict(board_size=(21,21),target_tiles=tiles,blocked_tiles=frozenset()))
        receipt,_=ultimate_geometry_candidate(cfg,dict(skill_id=sid),dict(case_id=1,target_id=1),st,start)
        expected=sorted(i for i,t in tiles.items() if st[i]['hp'] and 1<=(t[axis]-start[axis])*sign<=distance and abs(t[1-axis]-start[1-axis])<=width//2)
        assert receipt['hit_target_ids']==expected and len(receipt['footprint'])==distance*width


def test_choose_legal_alternative_destination():
    from test_combat_acid_action_matrix_skill_policy import choice
    p,sid=make(3)
    p['choices'].append(choice(1,101,sid,1))
    p['klukai_resource']['ultimate_area']['casts'].append(dict(case_id=101,dash_distance=4,secondary_targets=[]))
    geometry(p,destinations=((5,4),(6,4)),primaries=(1,1))
    # No damage operands for the illegal base candidate are required.
    m=model(run(p,rr=[condition(101,attack=100)],slots=((1,sid,1),)))
    path=m['paths'][0]; rec=path['actions'][0]['skill_selection']
    assert m['complete'] and rec['selected_case_id']==101
    assert not rec['candidates'][0]['legal_under_supplied_rules']
    assert path['projected_klukai_position']==[6,4]


def test_position_retained_through_other_doll_and_next_turn():
    from test_combat_acid_action_matrix_order_policy import B
    from test_combat_acid_action_matrix_skill_policy import rule
    p,sid=make(3)
    p['units'].append(dict(doll_id=1051,point_cap=6,initial_points=0,turn_gain=0,turn_cooldown_tick=1,skills=[rule(B)]))
    p['klukai_resource']['ultimate_area']['casts'].append(dict(case_id=3,dash_distance=4,secondary_targets=[]))
    geometry(p,((3,4),(4,6),(8,4)),destinations=((6,4),(10,4)),primaries=(1,3))
    m=model(run(p,rr=[condition(i,attack=100) for i in (1,2,3)],slots=((1,sid,1),(1,B,3),(2,sid,3))))
    path=m['paths'][0]
    assert m['complete'] and len(path['actions'])==3
    assert path['actions'][2]['ultimate_area']['geometry']['origin']==[6,4]
    assert path['projected_klukai_position']==[10,4]


def test_geometry_with_rank_six_global_and_tusk():
    from test_combat_acid_action_matrix_global_ultimate import global_setup
    from test_combat_acid_action_matrix_ultimate_area import area_config
    from test_combat_acid_action_matrix_tusk import tusk
    p,sid=global_setup(attack=100,count=True); area_config(p); tusk(p,counter=1)
    geometry(p,((3,4),(4,6),(9,9)))
    m=model(run(p,slots=((1,sid,1),))); path=m['paths'][0]; a=path['actions'][0]
    assert m['complete'] and a['ultimate_area']['hit_target_ids']==[1,2]
    assert 'global_ultimate' in a and 'tusk' in a and path['projected_klukai_position']==[6,4]


def test_position_dependent_future_legality_in_search():
    from test_combat_acid_action_matrix_skill_policy import choice
    p,sid=make(3)
    p['choices'].append(choice(1,101,sid,1))
    p['klukai_resource']['ultimate_area']['casts'].extend([dict(case_id=i,dash_distance=4,secondary_targets=[]) for i in (101,2)])
    geometry(p,((3,4),(4,6),(8,4)),destinations=((7,4),(6,4),(10,4)),primaries=(1,1,3))
    m=model(run(p,rr=[condition(i,attack=100) for i in (1,101,2)],slots=((1,sid,1),(2,sid,3))))
    path=m['paths'][0]; rec=path['actions'][0]['skill_selection']
    assert m['complete'] and rec['selected_case_id']==101
    assert rec['candidates'][0]['legal_under_supplied_rules'] and rec['candidates'][0]['proven_infeasible_continuation']
    assert path['projected_klukai_position']==[10,4]


def test_duplicate_geometry_destination_rejected():
    from test_combat_acid_action_matrix_skill_policy import choice
    p,sid=make(3)
    p['choices'].append(choice(1,101,sid,1))
    p['klukai_resource']['ultimate_area']['casts'].append(dict(case_id=101,dash_distance=4,secondary_targets=[]))
    geometry(p,destinations=((6,4),(6,4)),primaries=(1,1))
    with pytest.raises(ValueError,match='도착 좌표 후보 중복'):
        run(p,slots=((1,sid,1),))


def test_recast_alternate_destination_same_primary():
    p,sid=make(3); enable(p,sid,tid=3)
    p['extra_actions'][0]['choices'].append(dict(case_id=202,skill_id=sid,target_id=3))
    p['klukai_resource']['ultimate_area']['casts'].append(dict(case_id=202,dash_distance=4,secondary_targets=[]))
    geometry(p,((3,4),(4,6),(8,4)),destinations=((6,4),(9,4),(10,4)),primaries=(1,3,3))
    m=model(execute(p,sid,rr=[condition(i,attack=100) for i in (1,202)]))
    path=m['paths'][0]
    assert m['complete'] and path['actions'][1]['skill_selection']['selected_case_id']==202
    assert path['projected_klukai_position']==[10,4]
