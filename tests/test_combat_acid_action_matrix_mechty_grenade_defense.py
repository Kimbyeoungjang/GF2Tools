"""Strong acid action-start snapshots; synthetic research only."""
from copy import deepcopy
from fractions import Fraction
from math import ceil
import pytest
from test_combat_acid_action_matrix_mechty_grenade_formula import GEO, POS, raw_config, formula
from test_combat_acid_action_matrix_mechty_grenade_critical import probability
from test_combat_acid_action_matrix_mechty_grenade import enable_grenades
from test_combat_acid_action_matrix_mechty_grenade_support import enable_extra
from test_combat_acid_action_matrix_mechty_sleepwalking import leap_config
from test_combat_acid_action_matrix_mechty_dream import multi_turn
from test_combat_acid_action_matrix_modifiers import enable
from test_combat_acid_vitals import state
from gfl2tool.services.doll_combat.mechty_grenade import configure_grenades, grenade_sequence


def opt(raw):
    raw['formula_by_target']['strong_acid_defense'] = dict(assume_base_defense_excludes_strong_acid=True,
        assume_action_start_snapshot=True)
    return raw


def replay(cfg, counts=None, rank=2, mode='per_stack_percent', **kw):
    states = {i:state(1000,30) for i in GEO['target_tiles']}
    snapshot = dict(counts=counts if counts is not None else {1:15,2:1},rank=rank,mode=mode)
    return grenade_sequence(cfg,3,POS,states,'immediate_zero',None,set(),(2,1),4,acid_snapshot=snapshot,**kw)


@pytest.mark.parametrize('rank,mode,stacks,reduction',[(0,'per_stack_percent',15,0),(1,'single_percent',15,0),
    (2,'per_stack_percent',15,150),(6,'single_percent',15,10),(4,'per_stack_percent',1,10),
    (5,'single_percent',0,0),(3,'per_stack_percent',0,0)])
def test_exact_defense(rank,mode,stacks,reduction):
    cfg=configure_grenades(opt(raw_config(bonus=True)),GEO,4)
    saved=deepcopy(cfg)
    r=replay(cfg,{1:stacks},rank,mode,dream_state=(3,0))
    assert r[-1] is None and cfg==saved
    h=r[0]['events'][0]['hits'][0]; f=h['formula_research']; d=f['strong_acid_defense']
    defense=100*(1-Fraction(reduction,1000))
    assert d['effective_defense']==str(defense) and d['reduction_permille']==reduction
    assert h['assumed_damage']==ceil(Fraction(117,2)*200/(100+defense))
    assert r[0]['events'][0]['hits'][1]['formula_research']['strong_acid_defense']['stacks']==0
    b=r[0]['events'][1]['hits'][0]['formula_research']
    assert b['enhancement_bonus_percent']==100 and b['strong_acid_defense']==d
    assert b['damage']==ceil(Fraction(195,2)*200/(100+defense)*Fraction(3,2))
    assert r[4]==r[5]+r[6]


@pytest.mark.parametrize('critical',[False,True])
def test_probability_and_base_unchanged(critical):
    cfg=configure_grenades(opt(probability(raw_config(),rate=25)),GEO,4)
    r=replay(cfg,decisions={('mechty_grenade',2,1,1,1,'area',False):critical,
        ('mechty_grenade',2,1,3,1,'area',False):critical})
    assert r[-1] is None
    f=r[0]['events'][0]['hits'][0]['formula_research']
    assert f['critical_probability']=='1/4' and f['conditional_critical'] is critical
    assert f['damage']==ceil(Fraction(117,2)*200/185*(Fraction(3,2) if critical else 1))
    assert f['operands']['target_defense']=='100'
    assert cfg['formula_receipts'][1]['area_unbroken']['normal_hit']==59


@pytest.mark.parametrize('counts,rank,mode',[({1:16},2,'per_stack_percent'),({1:-1},2,'per_stack_percent'),
    ({1:True},2,'per_stack_percent'),({4:1},2,'per_stack_percent'),({True:1},2,'per_stack_percent'),
    ({1:1},7,'per_stack_percent'),({1:1},2,'auto')])
def test_snapshot_validation(counts,rank,mode):
    with pytest.raises(ValueError): replay(configure_grenades(opt(raw_config()),GEO,4),counts,rank,mode)


def test_flag_and_missing_snapshot():
    raw=opt(raw_config()); raw['formula_by_target']['strong_acid_defense']['assume_action_start_snapshot']=False
    with pytest.raises(ValueError): configure_grenades(raw,GEO,4)
    cfg=configure_grenades(opt(raw_config()),GEO,4)
    with pytest.raises(ValueError): grenade_sequence(cfg,1,POS,{i:state(1000,30) for i in GEO['target_tiles']},'immediate_zero',None,set(),(2,1),4)
    with pytest.raises(ValueError): replay(configure_grenades(raw_config(),GEO,4))


def test_integrated_snapshot_and_no_same_action_grants():
    p,sid,ult,g,n=leap_config(); raw=opt(formula(enable_extra(n),bonus=True))
    acid=p['klukai_resource']['strong_acid']; acid['initial_stacks']=[dict(target_id=1,stacks=10,duration=2)]
    slots=[(2,sid,1),(2,ult,3)]
    with pytest.raises(ValueError): multi_turn(p,sid,ult,slots)
    enable(p); saved=deepcopy(p)
    m=multi_turn(p,sid,ult,slots); assert m['complete'] and p==saved
    a=m['paths'][0]['actions'][0]; gr=a['mechty_grenades']
    assert gr['strong_acid_defense_research']['stacks_by_target']=={1:10}
    for event in gr['events']:
        for h in event['hits']:
            assert h['formula_research']['strong_acid_defense']['stacks']==(10 if h['target_id']==1 else 0)
        for h in event.get('support',{}).get('hits',[]):
            assert 'formula_research' not in h
    assert a['strong_acid']['stacks_after'][1]>10


def night_opt(raw):
    raw['formula_by_target']['night_damage_buffs']=dict(assume_base_bonus_excludes_night_bonuses=True,
        assume_additive_sleep_and_excitement=True,assume_action_start_snapshot=True)
    return raw


@pytest.mark.parametrize('sleep,excite',[(0,0),(3,3),(2,6),(0,999)])
def test_night_additive_with_acid_and_enhancement(sleep,excite):
    raw=night_opt(opt(raw_config(bonus=True)))
    cfg=configure_grenades(raw,GEO,4)
    r=replay(cfg,dream_state=(3,0),night_snapshot=dict(sleep_stacks=sleep,excitement_stacks=excite))
    assert r[-1] is None
    for e in r[0]['events']:
        for h in e['hits']:
            f=h['formula_research']; d=f['strong_acid_defense']; enh=f['enhancement_bonus_percent']
            bonus=50+sleep*10+excite*5+enh
            assert f['effective_damage_bonus_percent']==str(bonus)
            exact=100*Fraction(13,10)*Fraction(100,100+Fraction(d['effective_defense']))*(1+Fraction(bonus,100))*Fraction(6,5)*Fraction(1,2)
            assert Fraction(f['exact_damage_before_critical_and_rounding'])==exact
            assert h['assumed_damage']==ceil(exact*(Fraction(3,2) if e['kind']=='basic' else 1))


def test_zero_base_multiplier_reactivated_by_night():
    raw=night_opt(opt(raw_config())); raw['formula_by_target']['rows'][0]['area_unbroken']['damage_bonus_percent']=-100
    cfg=configure_grenades(raw,GEO,4)
    r=replay(cfg,night_snapshot=dict(sleep_stacks=3,excitement_stacks=4))
    f=r[0]['events'][0]['hits'][0]['formula_research']
    assert f['damage']==ceil(Fraction(39,2)*200/185) and cfg['damage'][1]['area_unbroken']==0


@pytest.mark.parametrize('snapshot',[None,{},dict(sleep_stacks=4,excitement_stacks=0),dict(sleep_stacks=1,excitement_stacks=True),dict(sleep_stacks=1,excitement_stacks=1000)])
def test_night_snapshot_validation(snapshot):
    cfg=configure_grenades(night_opt(opt(raw_config())),GEO,4)
    with pytest.raises(ValueError): replay(cfg,night_snapshot=snapshot)


def test_integrated_next_turn_expiry_and_new_buffs():
    from test_combat_acid_action_matrix_lifecycle import event
    p,sid,ult,g,n=leap_config(); night_opt(opt(formula(enable_extra(n),bonus=True)))
    acid=p['klukai_resource']['strong_acid']; acid['initial_stacks']=[dict(target_id=1,stacks=10,duration=2)]
    acid['boundaries']=[event(3,1,1),event(3,1,2)]
    p['units'][-1]['turn_gain']=1
    enable(p); m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3),(3,10510102,3)])
    assert m['complete']
    a,_,b=m['paths'][0]['actions']; first=a['mechty_grenades']; later=b['mechty_grenades']
    assert first['strong_acid_defense_research']['stacks_by_target'][1]==10
    assert 1 not in later['strong_acid_defense_research']['stacks_by_target']
    assert first['night_damage_buffs_research']['excitement_stacks']==4
    assert later['night_damage_buffs_research']['excitement_stacks']==1
    for e in later['events']:
        for h in e['hits']:
            f=h['formula_research']
            assert f['night_damage_buffs']['excitement_stacks']==1
            if h['target_id']==1: assert f['strong_acid_defense']['reduction_permille']==0


def test_night_probability_preserves_exact_branch_and_no_mutation():
    cfg=configure_grenades(night_opt(opt(probability(raw_config(),rate='12.5'))),GEO,4)
    saved=deepcopy(cfg)
    snap=dict(sleep_stacks=3,excitement_stacks=3)
    incomplete=replay(cfg,night_snapshot=snap)
    assert incomplete[-1]['rate']=='1/8' and incomplete[4:7]==(0,0,0)
    r=replay(cfg,night_snapshot=snap,decisions={('mechty_grenade',2,1,1,1,'area',False):True,
        ('mechty_grenade',2,1,3,1,'area',False):False})
    assert r[-1] is None and cfg==saved
    f=r[0]['events'][0]['hits'][0]['formula_research']
    assert f['critical_probability']=='1/8' and f['conditional_critical']
    assert f['damage']==ceil(Fraction(39)*Fraction(195,100)*Fraction(200,185)*Fraction(3,2))


def test_integrated_next_action_reads_updated_stacks():
    p,sid,ult,g,n=leap_config(); opt(formula(enable_extra(n)))
    p['klukai_resource']['strong_acid']['initial_stacks']=[dict(target_id=1,stacks=1,duration=2)]
    enable(p); m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3),(3,10510102,3)])
    assert m['complete']
    a,mid,b=m['paths'][0]['actions']
    assert a['mechty_grenades']['strong_acid_defense_research']['stacks_by_target']=={1:1}
    assert b['mechty_grenades']['strong_acid_defense_research']['stacks_by_target']==mid['strong_acid']['stacks_after']
    assert b['mechty_grenades']['strong_acid_defense_research']['stacks_by_target'][1]>1
