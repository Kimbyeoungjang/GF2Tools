"""Branch-local terrain generation, never retroactive to a completed hit."""
from copy import deepcopy
import pytest
from test_combat_acid_action_matrix_terrain_grenade import configured, lower_weakness
from test_combat_acid_action_matrix_mechty_dream import multi_turn
from test_combat_acid_action_matrix_mechty_grenade_support import enable_extra
from test_combat_acid_action_matrix_mechty_grenade_support_formula import support_formula
from test_combat_acid_action_matrix_mechty_grenade_formula import formula


def run(p,sid,ult):
    saved=deepcopy(p)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
    assert m['complete'] and p==saved
    return m['paths'][0]['actions'][0]


@pytest.mark.parametrize('scope',['enemy','all','ally',None])
@pytest.mark.parametrize('native',[(),(1,)])
def test_immediate_generation(scope,native):
    p,sid,ult,w=configured(initial=False,native=native)
    p['mechty_area']['dream_state']['acid_tiles']['ownership']['generated_target_scope']=scope
    baseline=run(p,sid,ult)
    w['assume_intra_grenade_creation']=True
    a=run(p,sid,ult); r=a['mechty_grenades']; info=r['terrain_weakness_research']
    assert info['snapshot']=='before_each_grenade_and_support' and info['complete']
    assert info['eligible_target_ids']==[]
    assert info['provisional_tiles']==[e['acid_tiles']['after'] for e in r['events'] if 'acid_tiles' in e][-1]
    assert info['direct_prefix']==a['mechty_acid_tiles']
    assert a['hits']==baseline['hits']
    for e in r['events']:
        if 'acid_tiles' in e:
            assert e['provisional_acid_tiles']==e['acid_tiles']
        for h in e['hits']:
            assert ('terrain_weakness' in h['formula_research'])==(h['target_id'] in e['terrain_weakness_before_grenade'])
    affected={h['target_id'] for e in r['events'] for h in e['hits'] if 'terrain_weakness' in h['formula_research']}
    assert affected==({1,2}-set(native) if scope in ('enemy','all') else set())


@pytest.mark.parametrize('bad',[False,1,None,'true','missing_grenade'])
def test_validation(bad):
    p,sid,ult,w=configured()
    w['assume_intra_grenade_creation']=True if bad=='missing_grenade' else bad
    if bad=='missing_grenade': del w['assume_grenade_operands_exclude_terrain']
    with pytest.raises(ValueError): run(p,sid,ult)


def test_explicit_damage_unchanged():
    p,sid,ult,w=configured(initial=False,explicit=True)
    base=run(p,sid,ult)['mechty_grenades']
    w['assume_intra_grenade_creation']=True
    r=run(p,sid,ult)['mechty_grenades']
    assert [e['hits'] for e in r['events']]==[e['hits'] for e in base['events']]


def test_integrated_support():
    p,sid,ult,w=configured(initial=False)
    n=p['mechty_area']['dream_state']['night']
    lower_weakness(formula(support_formula(enable_extra(n))))
    support=p['peritya_support']; support.pop('assume_no_leap'); support['assume_leap_spatial_area']=True
    rule=support['rules'][0]; rule['leap_case_id']=221
    for i,row in enumerate(rule['spatial_hits'],222): row['leap_case_id']=i
    w['assume_intra_grenade_creation']=True
    events=run(p,sid,ult)['mechty_grenades']['events']
    assert events[0]['support']['skill_id']==102108011
    assert events[2]['support']['skill_id']==102109081
    assert all('terrain_weakness' not in h['formula_research'] for h in events[0]['support']['hits'])
    assert any('terrain_weakness' in h['formula_research'] for h in events[2]['support']['hits'])
    for h in events[2]['support']['hits']:
        assert ('terrain_weakness' in h['formula_research'])==(h['target_id'] in events[2]['terrain_weakness_before_support'])


@pytest.mark.parametrize('used',[0,2])
@pytest.mark.parametrize('scope',['enemy','ally'])
def test_no_retroactive_grenade(used,scope):
    from test_combat_acid_action_matrix_mechty_grenade_formula import GEO
    from test_combat_acid_action_matrix_mechty_grenade_support_formula import raw_config,replay
    from test_combat_acid_action_matrix_mechty_grenade_secondary import secondary
    from gfl2tool.services.doll_combat.mechty_grenade import configure_grenades
    raw=lower_weakness(formula(raw_config())); secondary(raw,None,True)
    cfg=configure_grenades(raw,GEO,4)
    ctx=dict(tiles=(),geometry=dict(board_size=(10,10),blocked_tiles=set()),ownership=dict(generated_target_scope=scope),native=frozenset())
    saved=deepcopy(ctx); result=replay(cfg,used=used,count=3,terrain_targets=frozenset(),terrain_context=ctx)
    assert result[-1] is None and ctx==saved
    a,b,c=result[0]['events']; assert a['terrain_weakness_before_grenade']==[]
    assert all('terrain_weakness' not in h['formula_research'] for h in a['hits'])
    assert a['terrain_weakness_before_support']==([1,2] if scope=='enemy' else [])
    assert ('terrain_weakness' in b['hits'][0]['formula_research'])==(scope=='enemy')
    assert all(('terrain_weakness' in h['formula_research'])==(scope=='enemy' and used==2) for h in a['support']['hits'])


def test_unresolved_critical_does_not_create_tile():
    from test_combat_acid_action_matrix_mechty_grenade_formula import GEO,raw_config,POS
    from test_combat_acid_action_matrix_mechty_grenade_critical import probability
    from test_combat_acid_action_matrix_mechty_grenade_secondary import secondary
    from test_combat_acid_vitals import state
    from gfl2tool.services.doll_combat.mechty_grenade import configure_grenades,grenade_sequence
    raw=lower_weakness(probability(raw_config(),field='area_unbroken',rate=37)); secondary(raw,None,True)
    cfg=configure_grenades(raw,GEO,4)
    ctx=dict(tiles=(),geometry=dict(board_size=(10,10),blocked_tiles=set()),ownership=dict(generated_target_scope='enemy'),native=frozenset())
    st={i:state(1000,30) for i in GEO['target_tiles']}; before=deepcopy(st)
    r=grenade_sequence(cfg,3,POS,st,'immediate_zero',None,set(),(2,1),4,terrain_targets=frozenset(),terrain_context=ctx)
    assert r[-1] is not None and not r[0]['complete'] and not r[0]['events']
    assert r[0]['terrain_weakness_research']['provisional_tiles']==[] and st==before
