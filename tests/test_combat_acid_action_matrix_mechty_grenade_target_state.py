"""Synthetic direct grenade defense and optional key debuff count integration."""
from copy import deepcopy
from fractions import Fraction
from math import ceil
import pytest
from test_combat_acid_action_matrix_mechty_grenade_formula import GEO, POS, raw_config, formula
from test_combat_acid_action_matrix_mechty_grenade_defense import opt, night_opt
from test_combat_acid_action_matrix_mechty_grenade_critical import probability
from test_combat_acid_action_matrix_mechty_grenade_support_formula import raw_config as support_raw, support_formula, POS as SUPPORT_POS
from test_combat_acid_action_matrix_mechty_grenade_support_debuff import options
from test_combat_acid_action_matrix_mechty_grenade_support import enable_extra
from test_combat_acid_action_matrix_mechty_sleepwalking import leap_config
from test_combat_acid_action_matrix_mechty_dream import multi_turn
from test_combat_acid_action_matrix_mechty_keys import keys, buffs
from test_combat_acid_action_matrix_peritya_debuff import enable
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_toxic import run, chain
from test_combat_acid_vitals import state
from gfl2tool.services.doll_combat.mechty_grenade import configure_grenades, grenade_sequence


def defense(raw):
    raw['formula_by_target']['enemy_buff_defense'] = dict(assume_base_defense_excludes_buffs=True,assume_action_start_snapshot=True)
    return raw


def key_option(raw):
    options(raw,defense=False)
    raw['extra_effects']['support_formula_by_target']['debuff']['assume_other_counts_exclude_mechty_keys']=True
    return raw


def replay(cfg, **kw):
    return grenade_sequence(cfg,1,POS,{i:state(1000,30) for i in GEO['target_tiles']},'immediate_zero',None,set(),(2,1),4,**kw)


@pytest.mark.parametrize('flat',[0,20,140])
@pytest.mark.parametrize('crit',[False,True])
def test_direct_defense_combined(flat,crit):
    cfg=configure_grenades(defense(night_opt(opt(probability(raw_config(),rate=25)))),GEO,4)
    saved=deepcopy(cfg)
    r=replay(cfg,enemy_defense_snapshot={1:flat,2:0,3:0},acid_snapshot=dict(counts={1:15},rank=2,mode='per_stack_percent'),night_snapshot=dict(sleep_stacks=3,excitement_stacks=2),decisions={('mechty_grenade',2,1,1,1,'area',False):crit})
    assert r[-1] is None and cfg==saved
    f=r[0]['events'][0]['hits'][0]['formula_research']; d=Fraction(100+flat)*Fraction(85,100)
    exact=130*Fraction(100,100+d)*Fraction(190,100)*Fraction(12,10)*Fraction(1,2)
    assert Fraction(f['exact_damage_before_critical_and_rounding'])==exact
    assert f['damage']==ceil(exact*(Fraction(3,2) if crit else 1))
    assert f['enemy_buff_defense']['flat_defense']==flat and f['critical_probability']=='1/4'
    assert r[0]['events'][0]['hits'][1]['formula_research']['enemy_buff_defense']['flat_defense']==0
    assert r[4]==r[5]+r[6]


@pytest.mark.parametrize('bad',[None,{}, {1:0,2:0}, {1:True,2:0,3:0},{1:-1,2:0,3:0},{1:64000001,2:0,3:0},{1:1,2:0,4:0}])
def test_bad_defense_snapshot(bad):
    with pytest.raises(ValueError): replay(configure_grenades(defense(raw_config()),GEO,4),enemy_defense_snapshot=bad)


def test_defense_requires_opt_in_and_ledger():
    raw=defense(raw_config()); raw['formula_by_target']['enemy_buff_defense']['assume_action_start_snapshot']=False
    with pytest.raises(ValueError): configure_grenades(raw,GEO,4)
    with pytest.raises(ValueError): replay(configure_grenades(raw_config(),GEO,4),enemy_defense_snapshot={1:0,2:0,3:0})
    p,sid,ult,g,n=leap_config(); defense(formula(enable_extra(n)))
    with pytest.raises(ValueError,match='적 버프'): multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])


def test_integrated_direct_and_support_defense_after_dispel():
    p,sid,ult,g,n=leap_config(); raw=defense(formula(support_formula(enable_extra(n)),bonus=True)); options(raw,debuff=False)
    k=keys(p,[205105]); buffs(k); saved=deepcopy(p)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3),(3,10510102,3)])
    assert m['complete'] and p==saved
    for path in m['paths']:
        for a,flat in ((path['actions'][0],140),(path['actions'][2],60)):
            gr=a['mechty_grenades']; snap={1:0,2:0,3:flat}
            assert gr['enemy_buff_defense_research']['by_target']==gr['support_enemy_defense_research']['by_target']==snap
            for e in gr['events']:
                for h in e['hits']+e.get('support',{}).get('hits',[]):
                    assert h['formula_research']['enemy_buff_defense']['flat_defense']==snap[h['target_id']]


@pytest.mark.parametrize('base,kc',[(0,0),(0,2),(3,1),(4,2),(66,2)])
@pytest.mark.parametrize('used',[0,2])
def test_key_count_cap_and_normal_exclusion(base,kc,used):
    cfg=configure_grenades(key_option(support_raw()),GEO,4); saved=deepcopy(cfg)
    st={i:state(1000,30) for i in GEO['target_tiles']}
    sp=dict(used=used,cap=6,rank=5,leap=True,radius=8,gain=3,debuff_counts={1:base,2:0,3:0},mechty_key_counts={1:kc,2:1,3:0})
    r=grenade_sequence(cfg,1,SUPPORT_POS,st,'immediate_zero',None,set(),(2,1),4,sp)
    assert r[-1] is None and cfg==saved
    assert r[0]['support_mechty_keys_research']['by_target']==sp['mechty_key_counts']
    for h in r[0]['events'][0]['support']['hits']:
        f=h['formula_research']; tid=h['target_id']; b=sp['debuff_counts'][tid]; k=sp['mechty_key_counts'][tid]
        if used==2:
            assert f['debuff']['count']==b+k and f['debuff']['base_count']==b and f['debuff']['mechty_key_count']==k
            assert f['debuff']['bonus_percent']==min(b+k,5)*5
        else: assert 'debuff' not in f


@pytest.mark.parametrize('bad',[None,{}, {1:0,2:0},{1:3,2:0,3:0},{1:True,2:0,3:0},{1:-1,2:0,3:0}])
def test_invalid_key_snapshot(bad):
    cfg=configure_grenades(key_option(support_raw()),GEO,4)
    sp=dict(used=2,cap=6,rank=5,leap=True,radius=8,gain=3,debuff_counts={1:0,2:0,3:0},mechty_key_counts=bad)
    with pytest.raises(ValueError): grenade_sequence(cfg,1,SUPPORT_POS,{i:state(1000,30) for i in GEO['target_tiles']},'immediate_zero',None,set(),(2,1),4,sp)


def test_integrated_key_pre_grant_and_persistence():
    p,sid,ult,g,n=leap_config(); key_option(support_formula(enable_extra(n)))
    c=p['peritya_support']; c.pop('assume_no_leap'); c['assume_leap_spatial_area']=True
    r=c['rules'][0]; r['leap_case_id']=221
    for i,row in enumerate(r['spatial_hits'],222): row['leap_case_id']=i
    enable(p,(1,4,0)); keys(p,[205103],[1,2])
    p["mechty_area"]["key_205103"]=True
    p["units"][-1]["skills"][0]["skill_id"]=sid+10
    g["allies"]["units"][-1]["skill_ranges"][0]["skill_id"]=sid+10
    sid+=10
    saved=deepcopy(p)
    rows=[condition(i,attack=100) for i in (1,2,3,210,211,201,202,203,221,222,223)]
    m=model(run(p,{i:state(10000,30) for i in (1,2,3)},rows,slots=[(2,sid,1),(2,ult,3),(3,10510102,3)],ch=chain(active=(),damages=((1,2,0),(1,3,0),(2,1,0),(2,3,0),(3,1,0),(3,2,0)))))
    assert m['complete'] and p==saved
    for path in m['paths']:
        a,_,b=path['actions']
        assert a['mechty_grenades']['support_mechty_keys_research']['by_target']=={1:1,2:1,3:0}
        assert b['mechty_grenades']['support_mechty_keys_research']['by_target']=={1:1,2:1,3:0}
        hits=[h for e in a['mechty_grenades']['events'] for h in e['support']['hits'] if 'debuff' in h['formula_research']]
        assert hits and all(h['formula_research']['debuff']['mechty_key_count']==1 for h in hits)


def test_key_post_grant_excluded_until_next_action_and_expiry():
    p,sid,ult,g,n=leap_config(); key_option(support_formula(enable_extra(n)))
    c=p['peritya_support']; c.pop('assume_no_leap'); c['assume_leap_spatial_area']=True
    r=c['rules'][0]; r['leap_case_id']=221
    for i,row in enumerate(r['spatial_hits'],222): row['leap_case_id']=i
    enable(p); keys(p,[205102])
    rows=[condition(i,attack=100) for i in (1,2,3,210,211,201,202,203,221,222,223)]
    rows[0]['operands']['weakness_count']=1
    m=model(run(p,{i:state(10000,30) for i in (1,2,3)},rows,slots=[(2,sid,1),(2,ult,3),(3,10510102,3)],ch=chain(active=(),damages=((1,2,0),(1,3,0),(2,1,0),(2,3,0),(3,1,0),(3,2,0)))))
    assert m['complete']
    for path in m['paths']:
        a,_,b=path['actions']
        assert a['mechty_fixed_keys']['post_grants']==[dict(target_id=1,buff_id=341101,remaining_before=0,remaining_after=1)]
        assert a['mechty_grenades']['support_mechty_keys_research']['by_target']=={1:0,2:0,3:0}
        assert b['mechty_grenades']['support_mechty_keys_research']['by_target']=={1:0,2:0,3:0}


def test_key_option_requires_true_and_existing_key_ledger():
    raw=key_option(support_raw()); raw['extra_effects']['support_formula_by_target']['debuff']['assume_other_counts_exclude_mechty_keys']=False
    with pytest.raises(ValueError): configure_grenades(raw,GEO,4)
    p,sid,ult,g,n=leap_config(); key_option(support_formula(enable_extra(n)))
    c=p['peritya_support']; c.pop('assume_no_leap'); c['assume_leap_spatial_area']=True
    r=c['rules'][0]; r['leap_case_id']=221
    for i,row in enumerate(r['spatial_hits'],222): row['leap_case_id']=i
    enable(p)
    with pytest.raises(ValueError,match='205102/205103'): multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
