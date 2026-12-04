"""Synthetic target-local leap debuff and remaining enemy buff defense tests."""
from copy import deepcopy
from fractions import Fraction
from math import ceil
import pytest
from test_combat_acid_action_matrix_mechty_grenade_support_formula import raw_config, support_formula, POS
from test_combat_acid_action_matrix_mechty_grenade_support_movement import movement
from test_combat_acid_action_matrix_mechty_grenade_formula import GEO
from test_combat_acid_action_matrix_mechty_grenade_support import enable_extra
from test_combat_acid_action_matrix_mechty_sleepwalking import leap_config
from test_combat_acid_action_matrix_mechty_dream import multi_turn
from test_combat_acid_action_matrix_mechty_keys import keys, buffs
from test_combat_acid_action_matrix_peritya_debuff import enable
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_toxic import run, chain
from test_combat_acid_vitals import state
from gfl2tool.services.doll_combat.mechty_grenade import configure_grenades, grenade_sequence


def options(raw, *, debuff=True, defense=True):
    m=raw['extra_effects']['support_formula_by_target']
    if debuff:
        m['debuff']=dict(assume_base_bonus_excludes_debuff=True,assume_action_start_snapshot=True,assume_additive_debuff_bonus=True)
    if defense:
        m['enemy_buff_defense']=dict(assume_base_defense_excludes_buffs=True,assume_action_start_snapshot=True)
    return raw


def replay(cfg, counts=None, defense=None, used=2, leap=True, **kw):
    st={i:state(1000,30) for i in GEO['target_tiles']}
    support=dict(used=used,cap=6,rank=5,leap=leap,radius=8,gain=3,guardian_remaining=2,movement_remaining=2,
        debuff_counts=counts,enemy_buff_defense=defense)
    return grenade_sequence(cfg,1,POS,st,'immediate_zero',None,set(),(2,1),4,support,**kw)


@pytest.mark.parametrize('count',[0,1,4,5,6,66])
@pytest.mark.parametrize('used',[0,2])
def test_target_debuff_cap_and_normal_exclusion(count,used):
    cfg=configure_grenades(options(raw_config(),defense=False),GEO,4); saved=deepcopy(cfg)
    r=replay(cfg,{1:count,2:1,3:0},used=used)
    assert r[-1] is None and cfg==saved
    for h in r[0]['events'][0]['support']['hits']:
        f=h['formula_research']; n=count if h['target_id']==1 else 1
        if used==2:
            assert f['debuff']['count']==n and f['debuff']['bonus_percent']==min(n,5)*5
        else:
            assert 'debuff' not in f
        assert h['assumed_damage']==ceil(Fraction(25,2)*Fraction(150+(min(n,5)*5 if used==2 else 0),100))
    assert r[4]==r[5]+r[6]


@pytest.mark.parametrize('critical',[False,True])
@pytest.mark.parametrize('flat',[0,20,100])
def test_combined_bonuses_and_defense_order(critical,flat):
    cfg=configure_grenades(options(movement(raw_config(rate=25,guardian=True,acid=True))),GEO,4)
    r=replay(cfg,{1:6,2:1,3:0},{1:flat,2:0,3:0},acid_snapshot=dict(counts={1:15},rank=2,mode='per_stack_percent'),
        decisions={('mechty_grenade_support',2,1,1,i,'leap',False):critical for i in (1,2)})
    assert r[-1] is None
    h=r[0]['events'][0]['support']['hits'][0]; f=h['formula_research']
    d=Fraction(100+flat)*Fraction(85,100)
    exact=50*Fraction(100,100+d)*Fraction(225,100)*Fraction(1,2)
    assert Fraction(f['exact_damage_before_critical_and_rounding'])==exact
    assert h['assumed_damage']==ceil(exact*(Fraction(3,2) if critical else 1))
    assert f['enemy_buff_defense']['flat_defense']==flat
    assert Fraction(f['strong_acid_defense']['effective_defense'])==d
    assert f['movement']['bonus_percent']==20 and f['guardian']['bonus_percent']==30 and f['debuff']['bonus_percent']==25


@pytest.mark.parametrize('bad',[None,{}, {1:1,2:2}, {1:True,2:0,3:0},{1:-1,2:0,3:0},{1:67,2:0,3:0},{1:1,2:0,4:0}])
def test_invalid_debuff_snapshot(bad):
    cfg=configure_grenades(options(raw_config(),defense=False),GEO,4)
    with pytest.raises(ValueError): replay(cfg,bad)


@pytest.mark.parametrize('bad',[None,{}, {1:1,2:2}, {1:True,2:0,3:0},{1:-1,2:0,3:0},{1:64000001,2:0,3:0}])
def test_invalid_defense_snapshot(bad):
    cfg=configure_grenades(options(raw_config(),debuff=False),GEO,4)
    with pytest.raises(ValueError): replay(cfg,defense=bad)


def test_no_leap_and_missing_ledger():
    cfg=configure_grenades(options(raw_config(),defense=False),GEO,4)
    with pytest.raises(ValueError,match='도약'): replay(cfg,{1:1,2:2,3:0},leap=False)
    p,sid,ult,g,n=leap_config(); options(support_formula(enable_extra(n)),defense=False)
    with pytest.raises(ValueError,match='디버프'): multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
    p,sid,ult,g,n=leap_config(); options(support_formula(enable_extra(n)),debuff=False)
    with pytest.raises(ValueError,match='적 버프'): multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])


def test_integrated_debuff_snapshot():
    p,sid,ult,g,n=leap_config(); options(support_formula(enable_extra(n)),defense=False)
    c=p['peritya_support']; c.pop('assume_no_leap'); c['assume_leap_spatial_area']=True
    r=c['rules'][0]; r['leap_case_id']=221
    for i,row in enumerate(r['spatial_hits'],222): row['leap_case_id']=i
    enable(p,(1,4,0))
    p['klukai_resource']['strong_acid']['initial_stacks']=[dict(target_id=1,stacks=10,duration=2)]
    p['klukai_resource']['strong_acid']['toxic_lifecycle']['initial_durations']=[dict(target_id=1,duration=2)]
    saved=deepcopy(p)
    rows=[condition(i,attack=100) for i in (1,2,3,210,211,201,202,203,221,222,223)]
    m=model(run(p,{i:state(10000,30) for i in (1,2,3)},rows,slots=[(2,sid,1),(2,ult,3),(3,10510102,3)],ch=chain(active=(1,),damages=((1,2,0),(1,3,0),(2,1,0),(2,3,0),(3,1,0),(3,2,0)))))
    assert m['complete'] and p==saved
    for path in m['paths']:
        a=path['actions'][0]['mechty_grenades']
        assert a['support_debuff_research']['by_target']=={1:3,2:4,3:0}
        hits=[h for e in a['events'] for h in e['support']['hits'] if 'debuff' in h['formula_research']]
        assert hits and all(h['formula_research']['debuff']['count']==a['support_debuff_research']['by_target'][h['target_id']] for h in hits)


def test_integrated_enemy_defense_after_dispel():
    p,sid,ult,g,n=leap_config(); options(support_formula(enable_extra(n)),debuff=False)
    k=keys(p,[205105]); buffs(k)
    saved=deepcopy(p)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3),(3,10510102,3)])
    assert m['complete'] and p==saved
    for path in m['paths']:
        a,_,b=path['actions']
        assert a['mechty_grenades']['support_enemy_defense_research']['by_target']=={1:0,2:0,3:140}
        assert b['mechty_grenades']['support_enemy_defense_research']['by_target']=={1:0,2:0,3:60}
        for action in (a,b):
            gr=action['mechty_grenades']; hits=[h for e in gr['events'] for h in e['support']['hits']]
            assert hits and all(h['formula_research']['enemy_buff_defense']['flat_defense']==gr['support_enemy_defense_research']['by_target'][h['target_id']] for h in hits)
