"""Branch-local ally positions, explicit range and occupancy hypotheses."""
from copy import deepcopy
import pytest

from test_combat_acid_action_matrix_ultimate_area import make
from test_combat_acid_action_matrix_geometry import geometry
from test_combat_acid_action_matrix_support import P, support_rule
from test_combat_acid_action_matrix_skill_policy import rule
from test_combat_acid_action_matrix_toxic import run
from test_combat_acid_action_matrix_dynamic import model, condition
from test_combat_acid_action_matrix_area_acid import states
from test_combat_acid_action_matrix_footprints import multi


def configure(*, ally=(2,7), budget=0, radius=3, support=None, targets=((3,4),(4,6),(10,10)), destination=(6,4)):
    p,sid=make(3)
    p['units'].append(dict(doll_id=1021,point_cap=6,initial_points=0,turn_gain=0,turn_cooldown_tick=1,skills=[rule(P,0)]))
    g=geometry(p,targets,destinations=(destination,))['geometry']
    g['allies']=dict(units=[dict(doll_id=1021,tile=list(ally),budget=budget,skill_ranges=[dict(skill_id=P,radius=radius)])],support_radius=support,
        assume_single_tile_living_allies=True,assume_allies_block_walk_dash_and_pull=True,assume_primary_only_walk=True,
        assume_manhattan_active_and_support_range=True,assume_support_primary_target_only=True)
    if support is not None:
        p['peritya_support']=dict(rank=0,initial_used=0,assume_no_leap=True,assume_fixed_eligibility_and_movement=True,
            assume_support_before_death_chain=True,rules=[support_rule()])
    return p,sid,g


def go(p,sid,*, target=1, support_input=False, ally_first=False, st=None):
    slots=((1,P,target),(1,sid,1)) if ally_first else ((1,sid,1),(1,P,target))
    if ally_first:
        p["klukai_resource"]["ultimate_area"]["casts"][0]["case_id"]=2
    rows=[condition(i,attack=100) for i in (1,2)]
    if support_input: rows.append(condition(201,attack=100))
    return model(run(p,st,rows,slots=slots))


def test_ally_walk_unlocks_active_range_and_persists():
    p,sid,g=configure(ally=(2,7),budget=1,radius=3)
    old=deepcopy(p); m=go(p,sid); assert m['complete'] and p==old
    a=m['paths'][0]['actions'][1]
    assert a['movement']['cost']==1 and a['movement']['doll_id']==1021
    assert m['paths'][0]['projected_ally_tiles'][1021]==a['movement']['destination']
    assert m['paths'][0]['projected_ally_tiles'][1052]==[6,4]


def test_ally_range_unreachable():
    p,sid,g=configure(radius=3)
    assert not go(p,sid)['complete']


@pytest.mark.parametrize('tile',[(6,4),(4,4)])
def test_ally_blocks_dash_path_and_landing(tile):
    p,sid,g=configure(ally=tile,radius=8)
    m=go(p,sid); assert not m['complete']
    reasons=m['paths'][0]['actions'][0]['skill_selection']['candidates'][0]['blocking_reasons']
    assert any('ultimate_geometry_ally_' in reason for reason in reasons)


def test_ally_cannot_walk_into_caster_landing():
    p,sid,g=configure(ally=(6,5),budget=1,radius=2)
    m=go(p,sid,target=2); assert m['complete']
    for c in m['paths'][0]['actions'][1]['skill_selection']['candidates']:
        assert c['movement']['destination']!=[6,4]


@pytest.mark.parametrize('radius,fired',[(4,True),(3,False)])
def test_support_range_gate(radius,fired):
    p,sid,g=configure(ally=(2,7),radius=8,support=radius)
    m=go(p,sid,support_input=fired); assert m['complete']
    r=m['paths'][0]['actions'][0]['peritya_support']
    assert r['fired']==fired and r['range_check']['distance']==4
    if not fired: assert r['reason']=='support_outside_declared_range'
    assert r['used_after']==int(fired)


def test_support_in_range_missing_operands_blocks():
    p,sid,g=configure(radius=8,support=4)
    assert not go(p,sid)['complete']


@pytest.mark.parametrize('bad',['collision','roster','range','radius','assumption','budget'])
def test_invalid_ally_config(bad):
    p,sid,g=configure(radius=8)
    cfg=g['allies']; unit=cfg['units'][0]
    if bad=='collision': unit['tile']=[3,4]
    if bad=='roster': unit['doll_id']=1234
    if bad=='range': unit['skill_ranges']=[]
    if bad=='radius': cfg['support_radius']=4
    if bad=='assumption': cfg['assume_allies_block_walk_dash_and_pull']=False
    if bad=='budget': unit['budget']=True
    with pytest.raises(ValueError): go(p,sid)


def test_multitile_support_distance():
    p,sid,g=configure(ally=(2,7),radius=8,support=3)
    multi(g,1,((0,0),(0,1)))
    m=go(p,sid,support_input=True); assert m['complete']
    r=m['paths'][0]['actions'][0]['peritya_support']
    assert r['fired'] and r['range_check']['distance']==3


def test_ally_walk_changes_following_support_range():
    p,sid,g=configure(ally=(2,7),budget=1,radius=3,support=3)
    p['peritya_support']['rules']=[support_rule(2,201,moved=True)]
    m=go(p,sid,ally_first=True,support_input=True)
    assert m['complete']; a,b=m['paths'][0]['actions']
    assert a['movement']['cost']==1 and b['peritya_support']['fired']
    assert b['peritya_support']['range_check']['origin']==a['movement']['destination']
    assert b['peritya_support']['range_check']['distance']==3


def test_ally_walk_frees_dash_path():
    p,sid,g=configure(ally=(4,4),budget=1,radius=2)
    m=go(p,sid,ally_first=True); assert m['complete']
    a,b=m['paths'][0]['actions']
    assert a['movement']['cost']==1 and b['ultimate_area']['geometry']['destination']==[6,4]
    assert m['paths'][0]['projected_ally_tiles'][1021] not in b['ultimate_area']['geometry']['path']


def test_pull_respects_ally_occupancy():
    from test_combat_acid_action_matrix_toxic import combined
    from test_combat_acid_action_matrix_precision import enable
    from test_combat_acid_action_matrix_pull import moving
    template,sid,g=configure(ally=(5,4),radius=8)
    p=combined(rank=4,initial=()); p['units']=p['units'][:1]+template['units'][1:]
    enable(p,4); moving(p,((4,4),(6,4),(10,10)))
    p['klukai_resource']['precision']['pull']['geometry']['allies']=g['allies']
    m=model(run(p,slots=((1,10520502,1),(1,P,2))))
    assert m['complete']; path=m['paths'][0]
    assert path['projected_target_tiles'][2]==[6,4]
    assert path['actions'][0]['precision']['pull']['events'][1]['reason']=='blocked'


def test_klukai_walk_cannot_use_ally_tile():
    from test_combat_acid_action_matrix_movement import walking
    p,sid,g=configure(ally=(2,5),radius=8,targets=((4,5),(5,7),(10,10)),destination=(7,5))
    walking(g,1)
    assert not go(p,sid)['complete']
