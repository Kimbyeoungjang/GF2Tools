"""Branch-local toxic and Tusk distance hypotheses; no inferred HP operands."""
from copy import deepcopy

import pytest

from test_combat_acid_action_matrix_pull import moving
from test_combat_acid_action_matrix_precision import enable
from test_combat_acid_action_matrix_tusk import tusk
from test_combat_acid_action_matrix_toxic import combined, run, tick, chain
from test_combat_acid_action_matrix_ultimate_area import make
from test_combat_acid_action_matrix_geometry import geometry
from test_combat_acid_action_matrix_dynamic import model
from test_combat_acid_action_matrix_area_acid import states
from test_combat_acid_vitals import state


def spatial(p):
    k=p['klukai_resource']; k['assume_spatial_effect_distances']=True
    t=k['strong_acid']['toxic_lifecycle']; t.pop('assume_static_distances'); t['assume_branch_manhattan_distances']=True
    if 'tusk' in k:
        t=k['tusk']; t.pop('assume_static_provider_distances'); t['assume_branch_manhattan_provider_distances']=True
        for r in t['targets']: r.pop('distance')
    if 'precision' in k and 'pull' in k['precision']:
        t=k['precision']['pull']; t.pop('assume_other_effect_distances_remain_declared'); t['assume_other_effect_distances_follow_geometry']=True
    return p


def ch(active=(), damages=()):
    return dict(chain(active=active,damages=damages),distances=[])


def test_tusk_uses_post_dash_position():
    p,sid=make(3); geometry(p,((3,4),(4,6),(10,4)),destinations=((6,4),),primaries=(1,))
    spatial(tusk(p)); before=deepcopy(p)
    r=run(p,slots=((1,sid,1),),ch=ch()); a=model(r)['paths'][0]['actions'][0]['tusk']
    assert model(r)['complete'] and p==before and not r['damage_scoring']
    assert a['caster_tile']==[6,4] and a['distance_mode']=='branch_manhattan'
    assert [(h['target_id'],h['distance']) for h in a['hits']]==[(1,3),(2,4),(3,4)]
    assert not r['death_chain_assumptions']['static_distances']


def test_tusk_uses_post_pull_positions():
    p=combined(rank=4,initial=()); p['units']=p['units'][:1]; enable(p,4)
    spatial(tusk(moving(p,((4,4),(7,4),(8,4)))))
    m=model(run(p,slots=((1,10520502,1),),ch=ch())); assert m['complete']
    a=m['paths'][0]['actions'][0]['tusk']
    assert [(h['target_id'],h['distance']) for h in a['hits']]==[(1,2),(2,4),(3,6)]


@pytest.mark.parametrize('rank,expected',[(0,[]),(1,[2]),(4,[2]),(5,[2,3]),(6,[2,3])])
def test_boundary_spread_after_pull(rank,expected):
    p=combined(rank=rank,initial=((1,2),),boundaries=[tick(2,1,1)])
    p['units']=p['units'][:1]; enable(p,rank)
    spatial(moving(p,((4,4),(7,4),(8,4))))
    sid=10520501 if rank<4 else 10520502
    m=model(run(p,slots=((1,sid,1),(2,sid,1)),ch=ch((1,))))
    assert m['complete']; e=m['paths'][0]['actions'][1]['strong_acid']['preceding_boundaries'][0]
    assert e['toxic_spread_target_ids']==expected and e['toxic_distance_mode']=='branch_manhattan'
    assert {(r['a'],r['b']):r['distance'] for r in e['toxic_distance_snapshot']}=={(1,2):2,(1,3):4,(2,3):2}


def test_death_origin_can_share_vacated_tile():
    p=combined(rank=4,initial=((1,2),)); p['units']=p['units'][:1]; enable(p,4)
    spatial(moving(p,((4,4),(5,4),(6,4))))
    st=states(); st[1]=state(50,0)
    m=model(run(p,st,slots=((1,10520502,1),),ch=ch((1,),((1,2,0),(1,3,0)))))
    assert m['complete']; path=m['paths'][0]; b=path['death_chains'][0]
    assert b['bursts'][0]['targets']==[2,3]
    assert next(r for r in b['distance_snapshot'] if r['a']==1 and r['b']==2)['distance']==0
    assert path['projected_target_tiles'][2]==[4,4]


def test_death_radius_after_pull_and_missing_damage_blocks():
    p=combined(rank=4,initial=((3,2),)); p['units']=p['units'][:1]; enable(p,4)
    spatial(moving(p,((4,4),(7,4),(9,4))))
    # target 2 moves away from target 3: distance goes from 2 to 3, still eligible.
    st=states(); st[3]=state(50,0)
    # Tusk kills target 3 after the pull. Missing damage for target 2 must block.
    # Use zero precision factors and a Tusk factor only on target 3.
    p['klukai_resource']['precision']['centers'][0]['targets'][0]['factor_permille']=0
    tusk(p,mode='conditional_hp',factors={1:0,2:0,3:1000}); t=p['klukai_resource']['tusk']; t.pop('assume_static_provider_distances'); t['assume_branch_manhattan_provider_distances']=True
    for r in t['targets']: r.pop('distance')
    m=model(run(p,st,slots=((1,10520502,1),),ch=ch((3,))))
    assert not m['complete'] and m['paths'][0]['blocking']['reason']=='incomplete_skill_policy_comparison'
    m=model(run(p,st,slots=((1,10520502,1),),ch=ch((3,),((3,2,0),))))
    assert m['complete'] and m['paths'][0]['death_chains'][0]['bursts'][0]['targets']==[2]
    p['klukai_resource']['precision']['pull']['geometry']['target_tiles'][2]['tile']=[10,4]
    m=model(run(p,st,slots=((1,10520502,1),),ch=ch((3,))))
    assert m['complete'] and m['paths'][0]['death_chains'][0]['bursts'][0]['targets']==[]


@pytest.mark.parametrize('bad', ['no_geometry','static_tusk','static_toxic','static_pull','false_mode','nonempty_chain'])
def test_reject_conflicting_spatial_inputs(bad):
    p=combined(rank=4,initial=()); p['units']=p['units'][:1]; enable(p,4)
    spatial(tusk(moving(p))); c=ch()
    k=p['klukai_resource']
    if bad=='no_geometry': k.pop('precision')
    if bad=='static_tusk': k['tusk']['assume_static_provider_distances']=True
    if bad=='static_toxic': k['strong_acid']['toxic_lifecycle']['assume_static_distances']=True
    if bad=='static_pull': k['precision']['pull']['assume_other_effect_distances_remain_declared']=True
    if bad=='false_mode': k['assume_spatial_effect_distances']=False
    if bad=='nonempty_chain': c=chain(active=(),damages=())
    with pytest.raises(ValueError): run(p,slots=((1,10520502,1),),ch=c)


def test_global_forced_burst_uses_current_coordinates():
    from test_combat_acid_action_matrix_global_ultimate import global_setup
    from test_combat_acid_action_matrix_ultimate_area import area_config
    p,sid=global_setup(initial=((3,2),),attack=1)
    area_config(p); geometry(p,((3,4),(4,6),(11,11)))
    spatial(p)
    m=model(run(p,slots=((1,sid,1),),ch=ch((3,))))
    assert m['complete']; r=m['paths'][0]['actions'][0]['global_ultimate']['forced_chain']
    assert r['distance_mode']=='branch_manhattan'
    assert [b['targets'] for b in r['bursts']]==[[1,2],[1,2],[3]]


def test_boundary_tick_death_uses_new_pair_distances():
    from test_combat_acid_action_matrix_tick_damage import enable as tick_damage
    p=combined(rank=4,initial=((3,2),),acid=((3,2,2),),boundaries=[tick(2,3,1,targets=(3,))])
    p['units']=p['units'][:1]; enable(p,4); spatial(moving(p,((4,4),(7,4),(10,4)))); tick_damage(p)
    st=states(); st[3]=state(100,0)
    m=model(run(p,st,slots=((1,10520502,1),(2,10520502,1)),ch=ch((3,))))
    assert m['complete']; e=m['paths'][0]['actions'][1]['strong_acid']['preceding_boundaries'][0]
    assert e['conditional_tick_chain']['bursts'][0]['targets']==[]
    assert e['conditional_tick_chain']['distance_mode']=='branch_manhattan'


def test_tusk_top_three_and_dead_exclusion():
    from gfl2tool.services.doll_combat.acid_matrix_tusk import apply_tusk
    tiles=((1,(5,0)),(2,(2,0)),(3,(0,2)),(4,(1,0)),(5,(0,1)))
    st={i:state(0 if i==4 else 1000,0) for i,_ in tiles}
    cfg=dict(mode='nominal',attack=100,targets={i:{} for i,_ in tiles})
    r=apply_tusk(cfg,0,st,dict(doll_id=1052),[dict(skill_id=10520502,predicted_damage=1)],position=((0,0),tiles))
    assert [(h['target_id'],h['distance']) for h in r['hits']]==[(5,1),(2,2),(3,2)]
