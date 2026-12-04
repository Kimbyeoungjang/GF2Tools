"""Opt-in terrain weakness, with explicit native weakness and scope."""
from copy import deepcopy
import pytest
from test_combat_acid_action_matrix_mechty_area import setup, execute
from test_combat_acid_action_matrix_mechty_dream import dream, multi_turn
from test_combat_acid_action_matrix_mechty_tiles import enable_tiles
from test_combat_acid_action_matrix_terrain_ownership import ownership
from test_combat_acid_action_matrix_mechty_night import add_klukai_basic
from test_combat_acid_action_matrix_dynamic import condition
from test_combat_acid_action_matrix_footprints import multi


def enable(p, tiles=(((3,4),1),), scope='enemy', owner=1051, native=()):
    t=enable_tiles(dream(p),tiles)
    ownership(t,scope)
    for row in t['initial']:
        row.update(owner_doll_id=owner,target_scope=scope)
    t['weakness']=dict(assume_base_excludes_terrain=True,assume_action_start_snapshot=True,
        assume_exhaustive_native_acid_weakness=True,native_acid_weakness_target_ids=list(native))
    return t


@pytest.mark.parametrize('scope,owner,native,expected',[
    ('enemy',1051,(),True),('all',1051,(),True),('ally',1051,(),False),
    (None,1051,(),False),('enemy',None,(),False),('enemy',1021,(),False),
    ('enemy',1051,(1,),False)])
def test_scope_owner_native(scope,owner,native,expected):
    p,sid,ult,g=setup(); enable(p,scope=scope,owner=owner,native=native)
    rows=[condition(i,attack=100) for i in (1,2,210,211,201,202,203)]
    if native:
        rows[0]['operands']['weakness_count']=1
    saved=deepcopy(p); m=execute(p,sid,ult,rows=rows)
    assert m['complete'] and p==saved
    a=m['paths'][0]['actions'][0]
    assert a['hits'][0]['predicted_damage']==(143 if expected or native else 130)
    assert ('terrain_weakness' in a['hits'][0].get('target_modifier_hypothesis',{}))==expected
    assert a['hits'][1]['predicted_damage']==130
    assert a['hits'][-1]['predicted_damage']==65


@pytest.mark.parametrize('n',[0,1])
def test_weapon_weakness_and_multiple_tiles(n):
    p,sid,ult,g=setup(targets=((3,4),(4,5),(5,4)))
    multi(g,tid=2,offsets=((0,0),(-1,0)))
    enable(p,tiles=(((3,5),1),((4,5),1)))
    rows=[condition(i,attack=100) for i in (1,2,210,211,201,202,203)]
    next(r for r in rows if r['case_id']==210)['operands']['weakness_count']=n
    m=execute(p,sid,ult,rows=rows); assert m['complete']
    a=m['paths'][0]['actions'][0]
    h=a['hits'][1]; assert h['target_id']==2 and h['predicted_damage']==143+13*n
    assert h['target_modifier_hypothesis']['terrain_weakness']['effective_count']==n+1


@pytest.mark.parametrize('bad',['ownership','flag','unknown','duplicate','bool','double'])
def test_validation(bad):
    p,sid,ult,g=setup(); t=enable(p); w=t['weakness']; rows=None
    if bad=='ownership':
        del t['ownership']; del t['initial'][0]['owner_doll_id']; del t['initial'][0]['target_scope']
    elif bad=='flag': w['assume_base_excludes_terrain']=False
    elif bad=='unknown': w['native_acid_weakness_target_ids']=[999]
    elif bad=='duplicate': w['native_acid_weakness_target_ids']=[1,1]
    elif bad=='bool': w['native_acid_weakness_target_ids']=[True]
    elif bad=='double':
        rows=[condition(i,attack=100) for i in (1,2,210,211,201,202,203)]
        rows[0]['operands']['weakness_count']=2
    with pytest.raises(ValueError): execute(p,sid,ult,rows=rows)


def test_created_tile_and_expiry():
    p,sid,ult,g=setup(targets=((3,4),(3,5),(3,3)))
    enable(p,tiles=()); add_klukai_basic(p)
    m=multi_turn(p,sid,ult,[(1,sid,1),(1,ult,3),(3,10520101,3)])
    assert m['complete']; a,b,c=m['paths'][0]['actions']
    assert 'terrain_weakness' not in a['hits'][0].get('target_modifier_hypothesis',{})
    assert b['hits'][0]['target_modifier_hypothesis']['terrain_weakness']['effective_count']==1
    assert 'terrain_weakness' not in c['hits'][0].get('target_modifier_hypothesis',{})
    assert m['paths'][0]['projected_mechty_acid_tiles']==[]


@pytest.mark.parametrize('leap',[False,True])
def test_support_element(leap):
    p,sid,ult,g=setup(leap=leap,used=2 if leap else 0)
    enable(p,tiles=(((3,4),1),((3,5),1)))
    m=execute(p,sid,ult); assert m['complete']
    a=m['paths'][0]['actions'][0]
    for h in a['hits'][2:]:
        assert ('terrain_weakness' in h.get('target_modifier_hypothesis',{}))==leap
        assert h['predicted_damage']==(71 if leap else 65)


def test_key_trigger_on_terrain_weakness():
    from test_combat_acid_action_matrix_mechty_keys import keys
    p,sid,ult,g=setup(); enable(p); keys(p,[205102])
    m=execute(p,sid,ult); assert m['complete']
    a=m['paths'][0]['actions'][0]
    assert a['mechty_fixed_keys']['post_grants']
    assert a['hits'][0]['target_modifier_hypothesis']['terrain_weakness']['effective_count']==1


def test_critical_branch_exact():
    from fractions import Fraction
    p,sid,ult,g=setup(); enable(p)
    rows=[condition(1,attack=100,critical=None,rate=37)]+[condition(i,attack=100) for i in (2,210,211,201,202,203)]
    m=execute(p,sid,ult,rows=rows); assert m['complete']
    assert {a['actions'][0]['hits'][0]['predicted_damage'] for a in m['paths']}=={143,214}
    assert sum(Fraction(a['probability']) for a in m['paths'] if a['actions'][0]['hits'][0]['assumed_critical'])==Fraction(37,100)
