"""Synthetic support formula and branch replay, not observed runtime values."""
from copy import deepcopy
from fractions import Fraction
from math import ceil
import pytest
from test_combat_acid_action_matrix_mechty_grenade_formula import GEO, formula
from test_combat_acid_action_matrix_mechty_grenade_support import enable_extra
from test_combat_acid_action_matrix_mechty_sleepwalking import leap_config
from test_combat_acid_action_matrix_mechty_dream import multi_turn
from test_combat_acid_action_matrix_modifiers import enable
from test_combat_acid_vitals import state
from gfl2tool.services.doll_combat.mechty_grenade import configure_grenades, grenade_sequence
from gfl2tool.services.doll_combat.mechty_grenade_formula import SUPPORT_FIELDS, FORMULA_MODE

POS=((0,0),tuple(GEO['target_tiles'].items()),(),((1021,(3,3)),(1051,(2,2))))


def support_formula(raw, *, rate=None, guardian=False, acid=False):
    spec=raw['extra_effects']
    spec.pop('support_damage_by_target')
    spec['assume_explicit_final_support_damage']=False
    m=dict(rows=[dict(target_id=i,**{k:dict(final_attack=100,target_defense=100,damage_bonus_percent=50,
        weakness_count=0,cover_multiplier='0.5' if k.endswith('_unbroken') else '1',critical=False,
        crit_damage_percent=150) for k in SUPPORT_FIELDS}) for i in GEO['target_tiles']],assume_community_formula=True,
        assume_effective_operands_static_by_kind_and_break=True,assume_per_hit_ceiling=True)
    spec['support_formula_by_target']=m
    if rate is not None:
        m['assume_independent_support_hits']=True
        for row in m['rows']:
            for k in SUPPORT_FIELDS:
                row[k].update(critical=None,crit_rate_percent=rate)
    if guardian:
        m['guardian']=dict(assume_base_bonus_excludes_guardian=True,assume_action_start_snapshot=True,assume_additive_30_percent=True)
    if acid:
        m['strong_acid_defense']=dict(assume_base_defense_excludes_strong_acid=True,assume_action_start_snapshot=True)
    return raw


def raw_config(**kw):
    *_,n=leap_config()
    return support_formula(enable_extra(n),**kw)


def replay(cfg, *, used=0, rank=5, stability=30, timing='immediate_zero', hp=(1000,1000,1000), remaining=0, count=1, **kw):
    st={i:state(h,stability) for i,h in enumerate(hp,1)}
    provider=dict(used=used,cap=10 if rank==6 else 6,rank=rank,leap=True,radius=8,gain=3,guardian_remaining=remaining)
    return grenade_sequence(cfg,count,POS,st,timing,None,set(),(2,1),4,provider,**kw)


@pytest.mark.parametrize('used,rank,sid,ids',[(0,5,102108011,[1]),(0,6,102108031,[1]),(2,5,102109081,[1,2])])
@pytest.mark.parametrize('timing,expected',[('immediate_zero',38),('action_end',19)])
def test_coefficient_and_break(used,rank,sid,ids,timing,expected):
    cfg=configure_grenades(raw_config(),GEO,4); saved=deepcopy(cfg)
    r=replay(cfg,used=used,rank=rank,stability=5,timing=timing)
    support=r[0]['events'][0]['support']
    assert r[-1] is None and cfg==saved and r[0]['support_damage_mode']==FORMULA_MODE
    assert support['skill_id']==sid and [h['target_id'] for h in support['hits']]==ids
    for h in support['hits']:
        assert h['assumed_damage']==expected and h['formula_research']['coefficient_permille']==500
    assert r[4]==r[5]+r[6]


@pytest.mark.parametrize('remaining',[0,1,2])
@pytest.mark.parametrize('rank',[1,2,6])
def test_guardian_acid(remaining,rank):
    cfg=configure_grenades(raw_config(guardian=True,acid=True),GEO,4)
    r=replay(cfg,used=2,remaining=remaining,acid_snapshot=dict(counts={1:15},rank=rank,mode='per_stack_percent'))
    ev=r[0]['events'][0]; support=ev['support']; h=support['hits'][0]
    assert 'formula_research' not in ev['hits'][0]
    f=h['formula_research']; reduction=150 if rank>=2 else 0
    exact=100*Fraction(1,2)*Fraction(100,200-Fraction(reduction,10))*Fraction(150+30*bool(remaining),100)*Fraction(1,2)
    assert h['assumed_damage']==ceil(exact)
    assert f['strong_acid_defense']['reduction_permille']==reduction
    assert f['guardian']['bonus_percent']==30*bool(remaining)
    assert ('mechty_guardian_activation' in support)==bool(remaining)
    assert support['hits'][1]['formula_research']['strong_acid_defense']['stacks']==0


@pytest.mark.parametrize('rate,critical',[(0,False),(100,True),(25,False),(25,True)])
def test_independent_support_branch(rate,critical):
    cfg=configure_grenades(raw_config(rate=rate),GEO,4)
    key=('mechty_grenade_support',2,1,1,1,'leap',False)
    if rate==25:
        r=replay(cfg,used=2)
        assert tuple(r[-1]['decision_key'])==key
        r=replay(cfg,used=2,decisions={key:critical})
        assert tuple(r[-1]['decision_key'])==('mechty_grenade_support',2,1,1,2,'leap',False)
    r=replay(cfg,used=2,decisions={key:critical,('mechty_grenade_support',2,1,1,2,'leap',False):not critical})
    assert r[-1] is None
    hits=r[0]['events'][0]['support']['hits']
    assert hits[0]['formula_research']['conditional_critical'] is critical
    assert hits[0]['assumed_damage']==(29 if critical else 19)


@pytest.mark.parametrize('bad',['duplicate','missing','flag','both','rate','guardian','acid','critical','coefficient'])
def test_validation(bad):
    raw=raw_config(); s=raw['extra_effects']; m=s['support_formula_by_target']
    if bad=='duplicate': m['rows'][1]['target_id']=1
    if bad=='missing': m['rows'].pop()
    if bad=='flag': s['assume_explicit_final_support_damage']=True
    if bad=='both': s['support_damage_by_target']=[]
    if bad=='rate': m['assume_independent_support_hits']=True
    if bad=='guardian': m['guardian']={}
    if bad=='acid': m['strong_acid_defense']={}
    if bad=='critical': m['rows'][0]['normal_unbroken']['critical']=None
    if bad=='coefficient': m['rows'][0]['normal_unbroken']['coefficient']=500
    with pytest.raises(ValueError): configure_grenades(raw,GEO,4)


def test_integrated_equivalence():
    p,sid,ult,g,n=leap_config(); raw=support_formula(formula(enable_extra(n)))
    slots=[(2,sid,1),(2,ult,3)]
    saved=deepcopy(p); result=multi_turn(p,sid,ult,slots)
    assert p==saved and result['complete']
    cfg=configure_grenades(raw,GEO,4); spec=raw['extra_effects']
    spec.pop('support_formula_by_target'); spec['assume_explicit_final_support_damage']=True
    spec['support_damage_by_target']=[dict(target_id=i,**v) for i,v in cfg['extra_effects'].items()]
    explicit=multi_turn(p,sid,ult,slots)
    assert explicit['complete'] and len(result['paths'])==len(explicit['paths'])
    for a,b in zip(result['paths'],explicit['paths']):
        for k in ('predicted_damage','effective_hp_loss','overkill','projected_targets'):
            assert a[k]==b[k]


def test_integrated_support_only_acid_and_probability():
    p,sid,ult,g,n=leap_config(); support_formula(enable_extra(n),rate=25,acid=True)
    slots=[(2,sid,1),(2,ult,3)]
    with pytest.raises(ValueError,match='강산'): multi_turn(p,sid,ult,slots)
    enable(p); p['klukai_resource']['strong_acid']['initial_stacks']=[dict(target_id=1,stacks=10,duration=2)]
    result=multi_turn(p,sid,ult,slots)
    assert result['complete'] and len(result['paths'])>=4
    assert sum(Fraction(r['probability']) for r in result['paths'])==1
    for path in result['paths']:
        gr=path['actions'][0]['mechty_grenades']
        assert gr['support_damage_mode']==FORMULA_MODE
        for ev in gr['events']:
            assert all('formula_research' not in h for h in ev['hits'])
            for h in ev['support']['hits']:
                assert h['formula_research']['strong_acid_defense']['stacks']==(10 if h['target_id']==1 else 0)


def test_guardian_requires_night_ledger():
    p,sid,ult,g,n=leap_config(); support_formula(enable_extra(n),guardian=True)
    n.pop('damage_buffs')
    with pytest.raises(ValueError): multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])


@pytest.mark.parametrize('critical,center',[(False,1),(True,2)])
def test_support_death_changes_next_grenade(critical,center):
    cfg=configure_grenades(raw_config(rate=25),GEO,4)
    r=replay(cfg,hp=(125,1000,1000),count=2,decisions={('mechty_grenade_support',2,1,1,1,'normal',False):critical})
    assert r[-1] is None and r[0]['events'][1]['center_target_id']==center
    assert r[1][0]['source']==('mechty_grenade_support' if critical else 'mechty_grenade')
    assert r[4]==r[5]+r[6]


def test_integrated_guardian_inactive_in_sleepwalking_fixture():
    p,sid,ult,g,n=leap_config(); support_formula(enable_extra(n),guardian=True)
    m=multi_turn(p,sid,ult,[(2,sid,1),(2,ult,3)])
    assert m['complete']
    for ev in m['paths'][0]['actions'][0]['mechty_grenades']['events']:
        for h in ev['support']['hits']:
            assert h['formula_research']['guardian']['remaining']==0
            assert 'mechty_guardian_activation' not in ev['support']
