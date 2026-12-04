"""Residual movement for conditional grenade support, with synthetic inputs."""
from copy import deepcopy
from fractions import Fraction
from math import ceil
import pytest
from test_combat_acid_action_matrix_mechty_grenade_support_formula import raw_config, support_formula, POS
from test_combat_acid_action_matrix_mechty_grenade_formula import GEO
from test_combat_acid_action_matrix_mechty_grenade_support import enable_extra
from test_combat_acid_action_matrix_mechty_sleepwalking import leap_config
from test_combat_acid_action_matrix_mechty_dream import multi_turn
from test_combat_acid_vitals import state
from gfl2tool.services.doll_combat.mechty_grenade import configure_grenades, grenade_sequence


def movement(raw):
    raw['extra_effects']['support_formula_by_target']['movement'] = dict(
        assume_base_bonus_excludes_movement=True, assume_action_start_snapshot=True,
        assume_additive_movement_bonus=True)
    return raw


def replay(cfg, remaining, *, used=2, guardian=0, acid=None, decisions=None):
    st = {i:state(1000,30) for i in GEO['target_tiles']}
    support = dict(used=used,cap=6,rank=5,leap=True,radius=8,gain=3,
                   guardian_remaining=guardian,movement_remaining=remaining)
    return grenade_sequence(cfg,1,POS,st,'immediate_zero',None,set(),(2,1),4,support,
                            acid_snapshot=acid,decisions=decisions)


@pytest.mark.parametrize('remaining',[0,1,2,3,4,8,10])
@pytest.mark.parametrize('used',[0,2])
def test_movement_cap_and_no_mutation(remaining,used):
    cfg = configure_grenades(movement(raw_config()),GEO,4)
    saved = deepcopy(cfg)
    r = replay(cfg,remaining,used=used)
    assert r[-1] is None and cfg == saved
    event = r[0]['events'][0]
    assert r[0]['support_movement_research']['remaining'] == remaining
    assert len(event['support']['hits']) == (2 if used==2 else 1)
    for h in event['support']['hits']:
        f = h['formula_research']
        assert f['movement']['bonus_percent'] == min(remaining,3)*10
        assert h['assumed_damage'] == ceil(Fraction(25,2)*Fraction(150+min(remaining,3)*10,100))
        assert f['coefficient_permille']==500
    assert event['hits'][0]['assumed_damage']==100
    assert r[4]==r[5]+r[6]


@pytest.mark.parametrize('guardian',[0,2])
@pytest.mark.parametrize('critical',[False,True])
def test_combined_guardian_acid_critical(guardian,critical):
    cfg = configure_grenades(movement(raw_config(rate=25,guardian=True,acid=True)),GEO,4)
    acid = dict(counts={1:15},rank=2,mode='per_stack_percent')
    decisions = {('mechty_grenade_support',2,1,1,i,'leap',False):critical for i in (1,2)}
    r = replay(cfg,2,guardian=guardian,acid=acid,decisions=decisions)
    assert r[-1] is None
    hits = r[0]['events'][0]['support']['hits']
    for h in hits:
        f=h['formula_research']; defense=85 if h['target_id']==1 else 100
        exact=50*Fraction(100,100+defense)*Fraction(170+30*bool(guardian),100)*Fraction(1,2)
        assert h['assumed_damage']==ceil(exact*(Fraction(3,2) if critical else 1))
        assert f['movement']['remaining']==2 and f['guardian']['remaining']==guardian
        assert f['conditional_critical'] is critical


@pytest.mark.parametrize('remaining',[None,-1,11,True,1.5])
def test_bad_snapshot(remaining):
    cfg = configure_grenades(movement(raw_config()),GEO,4)
    with pytest.raises(ValueError,match='이동력'): replay(cfg,remaining)


@pytest.mark.parametrize('bad',[{}, {'assume_base_bonus_excludes_movement':True,'assume_action_start_snapshot':True,'assume_additive_movement_bonus':False}])
def test_bad_option(bad):
    raw = movement(raw_config()); raw['extra_effects']['support_formula_by_target']['movement']=bad
    with pytest.raises(ValueError): configure_grenades(raw,GEO,4)


@pytest.mark.parametrize('budget',[0,1,2,3,5])
def test_integrated_turn_ledger(budget):
    p,sid,ult,g,n=leap_config()
    unit=next(u for u in g['allies']['units'] if u['doll_id']==1021)
    unit['budget']=budget
    movement(support_formula(enable_extra(n)))
    saved=deepcopy(p)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
    assert m['complete'] and p==saved
    for path in m['paths']:
        a=path['actions'][0]; gr=a['mechty_grenades']
        assert gr['support_movement_research']['remaining']==budget
        assert a['peritya_support']['movement_state']['remaining']==budget
        for ev in gr['events']:
            for h in ev['support']['hits']:
                assert h['formula_research']['movement']['bonus_percent']==min(budget,3)*10
        assert path['predicted_damage']==path['effective_hp_loss']+path['overkill']


def initial_guardian(n, rows):
    n['damage_buffs']['initial_guardian']=dict(rows=rows,assume_checkpoint_remaining_rounds=True)


@pytest.mark.parametrize('remaining',[1,2])
def test_integrated_guardian_checkpoint_and_expiry(remaining):
    p,sid,ult,g,n=leap_config()
    movement(support_formula(enable_extra(n),guardian=True))
    initial_guardian(n,[dict(doll_id=1021,remaining=remaining)])
    saved=deepcopy(p)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3),(3,10510102,3)])
    assert m['complete'] and p==saved
    for path in m['paths']:
        a,_,b=path['actions']
        for action,expected in ((a,remaining-1),(b,0)):
            hits=[h for ev in action['mechty_grenades']['events'] for h in ev['support']['hits']]
            assert hits
            for h in hits:
                assert h['formula_research']['guardian']['remaining']==expected
                assert h['formula_research']['guardian']['bonus_percent']==30*bool(expected)
        assert any(ev['support']['fired'] for ev in a['mechty_grenades']['events'])
        assert path['projected_mechty_night']['guardian_remaining']=={}


@pytest.mark.parametrize('rows',[[dict(doll_id=1021,remaining=0)], [dict(doll_id=1021,remaining=3)],
    [dict(doll_id=1021,remaining=True)], [dict(doll_id=9999,remaining=1)],
    [dict(doll_id=1021,remaining=1),dict(doll_id=1021,remaining=2)], 'invalid'])
def test_initial_guardian_validation(rows):
    p,sid,ult,g,n=leap_config()
    movement(support_formula(enable_extra(n),guardian=True))
    initial_guardian(n,rows)
    with pytest.raises(ValueError): multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])


def test_walk_before_grenade_and_next_turn_reset():
    from test_combat_acid_action_matrix_support import P
    p,sid,ult,g,n=leap_config()
    movement(support_formula(enable_extra(n)))
    g['allies']['units'][0]['skill_ranges'][0]['radius']=3
    p['mechty_area']['casts'][0]['case_id']=2
    p['mechty_area']['dream_state']['fixed_attack_by_case'][0]['case_id']=2
    p['klukai_resource']['ultimate_area']['casts'][0]['case_id']=3
    p['peritya_support']['rules'][0]['source_case_id']=2
    m=multi_turn(p,sid,ult,[(2,P,1),(2,sid,1),(2,ult,3),(3,10510102,3)])
    assert m['complete']
    for path in m['paths']:
        a,b,_,d=path['actions']
        assert a['movement']['cost']==1
        for action,expected in ((b,2),(d,3)):
            gr=action['mechty_grenades']
            assert gr['support_movement_research']['remaining']==expected
            hits=[h for ev in gr['events'] for h in ev['support']['hits']]
            assert hits and all(h['formula_research']['movement']['bonus_percent']==expected*10 for h in hits)
