"""Conditional pre-cast poison terrain on grenade and leap support formula rows."""
from copy import deepcopy
from fractions import Fraction
from math import ceil
import pytest
from test_combat_acid_action_matrix_mechty_grenade_formula import GEO, POS, raw_config, formula
from test_combat_acid_action_matrix_mechty_grenade_support_formula import raw_config as support_raw, POS as SUPPORT_POS
from test_combat_acid_action_matrix_mechty_grenade_critical import probability
from test_combat_acid_action_matrix_mechty_grenade_vulnerability import opt
from test_combat_acid_action_matrix_mechty_sleepwalking import leap_config
from test_combat_acid_action_matrix_mechty_grenade import enable_grenades
from test_combat_acid_action_matrix_mechty_grenade_secondary import secondary
from test_combat_acid_action_matrix_mechty_tiles import enable_tiles
from test_combat_acid_action_matrix_terrain_ownership import ownership
from test_combat_acid_action_matrix_mechty_dream import multi_turn
from test_combat_acid_vitals import state
from gfl2tool.services.doll_combat.mechty_grenade import configure_grenades, grenade_sequence


def lower_weakness(raw,n=0):
    for row in raw['formula_by_target']['rows']:
        for field,op in row.items():
            if field!='target_id':
                op['weakness_count']=n
    return raw


def replay(raw,targets,*,used=None,decisions=None,count=1):
    cfg=configure_grenades(raw,GEO,4); saved=deepcopy(cfg)
    st={i:state(1000,30) for i in GEO['target_tiles']}
    support=None if used is None else dict(used=used,cap=6,rank=5,leap=True,radius=8,gain=3)
    result=grenade_sequence(cfg,count,POS if support is None else SUPPORT_POS,st,'immediate_zero',None,set(),(2,1),4,support,terrain_targets=targets,decisions=decisions)
    assert cfg==saved
    return result


@pytest.mark.parametrize('n',[0,1])
@pytest.mark.parametrize('kind',['area','basic'])
@pytest.mark.parametrize('vulnerability',[False,True])
def test_exact_factor(n,kind,vulnerability):
    raw=lower_weakness(raw_config(),n); raw['first_kind']=kind
    if vulnerability:
        opt(raw)
    base=replay(raw,None)[0]['events'][0]['hits'][0]['formula_research']
    result=replay(raw,frozenset({1})); assert result[-1] is None
    h=result[0]['events'][0]['hits'][0]; row=h['formula_research']
    exact=Fraction(base['exact_damage_before_critical_and_rounding'])*Fraction(11+n,10+n)
    assert Fraction(row['exact_damage_before_critical_and_rounding'])==exact
    assert h['assumed_damage']==ceil(exact*(Fraction(3,2) if kind=='basic' else 1))
    assert row['terrain_weakness']['effective_count']==n+1
    assert row['operands']['weakness_count']==n
    assert all('terrain_weakness' not in x['formula_research'] for x in result[0]['events'][0]['hits'][1:])
    assert result[4]==result[5]+result[6]


@pytest.mark.parametrize('used',[0,2])
def test_support_element(used):
    raw=lower_weakness(formula(support_raw()))
    base=replay(raw,None,used=used)[0]['events'][0]['support']['hits'][0]['formula_research']
    r=replay(raw,frozenset({1}),used=used); assert r[-1] is None
    row=r[0]['events'][0]['support']['hits'][0]['formula_research']
    assert ('terrain_weakness' in row)==(used==2)
    assert Fraction(row['exact_damage_before_critical_and_rounding'])==Fraction(base['exact_damage_before_critical_and_rounding'])*(Fraction(11,10) if used==2 else 1)


@pytest.mark.parametrize('crit',[False,True])
def test_critical_branch(crit):
    raw=lower_weakness(probability(raw_config(),field='basic_unbroken',rate=37)); raw['first_kind']='basic'
    r=replay(raw,frozenset({1}),decisions={('mechty_grenade',2,1,1,1,'basic',False):crit})
    row=r[0]['events'][0]['hits'][0]['formula_research']
    assert r[-1] is None and row['critical_probability']=='37/100' and row['conditional_critical']==crit
    assert row['damage']==ceil(Fraction(row['exact_damage_before_critical_and_rounding'])*(Fraction(3,2) if crit else 1))


def test_weakness_cap_and_invalid_snapshot():
    with pytest.raises(ValueError,match='상한'):
        replay(raw_config(),frozenset({1}))
    for bad in ({1},frozenset({999})):
        with pytest.raises(ValueError,match='원장'):
            replay(raw_config(),bad)


def configured(scope='enemy',owner=1051,native=(),initial=True,option=True,explicit=False):
    p,sid,ult,g,n=leap_config()
    t=enable_tiles(p['mechty_area']['dream_state'],[((3,4),2)] if initial else [])
    ownership(t,'enemy')
    for row in t['initial']:
        row.update(owner_doll_id=owner,target_scope=scope)
    w=t['weakness']=dict(assume_base_excludes_terrain=True,assume_action_start_snapshot=True,
        assume_exhaustive_native_acid_weakness=True,native_acid_weakness_target_ids=list(native))
    if option:
        w['assume_grenade_operands_exclude_terrain']=True
    raw=enable_grenades(n)
    if not explicit:
        lower_weakness(formula(raw))
    secondary(raw,None,True)
    return p,sid,ult,w


@pytest.mark.parametrize('scope,owner,native,option,eligible',[('enemy',1051,(),True,True),('all',1051,(),True,True),('ally',1051,(),True,False),(None,1051,(),True,False),('enemy',1021,(),True,False),('enemy',1051,(1,),True,False),('enemy',1051,(),False,False)])
def test_integration_snapshot(scope,owner,native,option,eligible):
    p,sid,ult,w=configured(scope,owner,native,option=option); saved=deepcopy(p)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)]); assert m['complete'] and p==saved
    r=m['paths'][0]['actions'][0]['mechty_grenades']
    assert ('terrain_weakness_research' in r)==option
    for e in r['events']:
        for h in e['hits']:
            assert ('terrain_weakness' in h['formula_research'])==(eligible and h['target_id']==1)


def test_new_tiles_deferred_and_explicit_damage_unchanged():
    p,sid,ult,w=configured(initial=False)
    r=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])['paths'][0]['actions'][0]['mechty_grenades']
    assert not r['terrain_weakness_research']['eligible_target_ids']
    assert any(e.get('acid_tiles') for e in r['events'])
    assert all('terrain_weakness' not in h['formula_research'] for e in r['events'] for h in e['hits'])
    p,sid,ult,w=configured(explicit=True)
    r=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])['paths'][0]['actions'][0]['mechty_grenades']
    assert all('formula_research' not in h for e in r['events'] for h in e['hits'])


def test_false_option_rejected():
    p,sid,ult,w=configured(); w['assume_grenade_operands_exclude_terrain']=False
    with pytest.raises(ValueError):
        multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])


def test_integrated_leap_and_normal_support():
    from test_combat_acid_action_matrix_mechty_grenade_support import enable_extra
    from test_combat_acid_action_matrix_mechty_grenade_support_formula import support_formula
    p,sid,ult,w=configured()
    n=p['mechty_area']['dream_state']['night']
    lower_weakness(formula(support_formula(enable_extra(n))))
    support=p['peritya_support']; support.pop('assume_no_leap'); support['assume_leap_spatial_area']=True
    rule=support['rules'][0]; rule['leap_case_id']=221
    for i,row in enumerate(rule['spatial_hits'],222):
        row['leap_case_id']=i
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)]); assert m['complete']
    events=m['paths'][0]['actions'][0]['mechty_grenades']['events']
    assert events[0]['support']['skill_id']==102108011
    assert events[2]['support']['skill_id']==102109081
    assert all('terrain_weakness' not in h['formula_research'] for h in events[0]['support']['hits'])
    for h in events[2]['support']['hits']:
        assert ('terrain_weakness' in h['formula_research'])==(h['target_id']==1)
    assert any(h['target_id']==1 for h in events[2]['support']['hits'])
