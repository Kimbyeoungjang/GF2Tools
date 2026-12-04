"""Explicit independent grenade critical outcomes; synthetic, not game evidence."""
from copy import deepcopy
from fractions import Fraction
import pytest
from test_combat_acid_action_matrix_mechty_grenade_formula import GEO, POS, raw_config, formula
from test_combat_acid_action_matrix_mechty_grenade import enable_grenades
from test_combat_acid_action_matrix_mechty_sleepwalking import leap_config
from test_combat_acid_action_matrix_mechty_grenade_state import carry, resource
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_toxic import run, chain
from test_combat_acid_vitals import state
from gfl2tool.services.doll_combat.mechty_grenade import configure_grenades, grenade_sequence


def probability(raw, tid=1, field='area_unbroken', rate=50):
    spec=raw['formula_by_target']
    spec['assume_independent_grenade_hits']=True
    next(r for r in spec['rows'] if r['target_id']==tid)[field].update(critical=None,crit_rate_percent=rate)
    return raw


def replay(cfg, hp=(70,1000,1000), count=2, decisions=None, dream=None):
    st={i:state(h,30) for i,h in enumerate(hp,1)}
    result=grenade_sequence(cfg,count,POS,st,'immediate_zero',None,set(),(2,1),4,decisions=decisions,dream_state=dream)
    return result,st


@pytest.mark.parametrize('rate,critical,damage',[(0,False,59),(100,True,88)])
def test_extreme_probabilities_no_branch(rate,critical,damage):
    cfg=configure_grenades(probability(raw_config(),rate=rate),GEO,4)
    result,_=replay(cfg,count=1)
    assert result[-1] is None
    h=result[0]['events'][0]['hits'][0]
    assert h['assumed_damage']==damage and h['formula_research']['conditional_critical'] is critical
    assert cfg['damage'][1]['area_unbroken'] is None


def test_unresolved_area_is_atomic_and_exact():
    raw=probability(raw_config(),tid=2,rate='12.5')
    cfg=configure_grenades(raw,GEO,4); saved=deepcopy(cfg)
    result,st=replay(cfg,count=1)
    assert result[-1]['rate']=='1/8'
    assert result[-1]['decision_key']==['mechty_grenade',2,1,1,2,'area',False]
    assert not result[0]['complete'] and result[0]['executed_count']==0
    assert st[1]['hp']==70 and st[2]['hp']==1000 and result[4:7]==(0,0,0)
    assert cfg==saved


@pytest.mark.parametrize('critical,center',[(False,1),(True,2)])
def test_branch_death_retargets(critical,center):
    cfg=configure_grenades(probability(raw_config()),GEO,4)
    result,st=replay(cfg,decisions={('mechty_grenade',2,1,1,1,'area',False):critical})
    assert result[-1] is None and result[0]['events'][1]['center_target_id']==center
    assert result[4]==result[5]+result[6]
    assert result[5]==2070-sum(v['hp'] for v in st.values())


@pytest.mark.parametrize('critical,damage',[(False,98),(True,147)])
def test_enhancement_preserves_probability(critical,damage):
    raw=probability(raw_config(bonus=True),field='basic_unbroken',rate=25)
    cfg=configure_grenades(raw,GEO,4)
    result,_=replay(cfg,hp=(1000,1000,1000),dream=(3,0),decisions={('mechty_grenade',2,1,2,1,'basic',False):critical})
    h=result[0]['events'][1]['hits'][0]
    assert h['assumed_damage']==damage and h['formula_research']['critical_probability']=='1/4'
    assert h['formula_research']['enhancement_bonus_percent']==100


@pytest.mark.parametrize('bad',['negative','over','bool','nan','fixed','missing_rate','missing_flag','false_flag','unused_flag'])
def test_invalid_probability(bad):
    raw=probability(raw_config()); spec=raw['formula_by_target']; op=spec['rows'][0]['area_unbroken']
    if bad=='negative': op['crit_rate_percent']=-1
    if bad=='over': op['crit_rate_percent']=101
    if bad=='bool': op['crit_rate_percent']=True
    if bad=='nan': op['crit_rate_percent']='nan'
    if bad=='fixed': op['critical']=True
    if bad=='missing_rate': op.pop('crit_rate_percent')
    if bad=='missing_flag': spec.pop('assume_independent_grenade_hits')
    if bad=='false_flag': spec['assume_independent_grenade_hits']=False
    if bad=='unused_flag': op.pop('crit_rate_percent'); op['critical']=False
    with pytest.raises(ValueError): configure_grenades(raw,GEO,4)


def test_integrated_independent_shots_and_exact_weights():
    p,sid,ult,g,n=leap_config(); raw=formula(enable_grenades(n),bonus=True); carry(raw); resource(raw)
    probability(raw,tid=1,field='basic_unbroken',rate=25)
    probability(raw,tid=2,field='area_unbroken',rate=50)
    # Area hits target 2 twice, independently; basic target 1 once.
    saved=deepcopy(p)
    rows=[condition(i,attack=100) for i in (1,2,210,211,201,202,203)]
    ch=chain(active=(),damages=tuple((i,j,0) for i in (1,2,3) for j in (1,2,3) if i!=j))
    m=model(run(p,{i:state(10000,30) for i in (1,2,3)},rows,slots=((2,sid,1),(2,ult,3)),ch=ch))
    assert p==saved and m['complete'] and m['total_probability']=='1'
    assert len(m['paths'])==8
    combos=set()
    for path in m['paths']:
        crits=[]
        for event in path['actions'][0]['mechty_grenades']['events']:
            for hit in event['hits']:
                f=hit['formula_research']
                if 'critical_probability' in f: crits.append(f['conditional_critical'])
        assert len(crits)==3
        combos.add(tuple(crits))
        assert Fraction(path['probability'])==Fraction(1 if crits[1] else 3,16)
        assert path['predicted_damage']==path['effective_hp_loss']+path['overkill']
    assert len(combos)==8
    assert Fraction(m['conditional_expectations']['predicted_damage'])==sum(Fraction(p['probability'])*p['predicted_damage'] for p in m['paths'])


def test_mixed_direct_and_grenade_support_state():
    from test_combat_acid_action_matrix_mechty_grenade_support import enable_extra
    from test_combat_acid_action_matrix_mechty_grenade_secondary import secondary
    p,sid,ult,g,n=leap_config(); raw=formula(enable_extra(n),bonus=True); carry(raw); resource(raw); secondary(raw)
    probability(raw,tid=1,field='basic_unbroken',rate=50)
    rows=[condition(1,attack=100,critical=None,rate=25)]+[condition(i,attack=100) for i in (2,210,211,201,202,203)]
    ch=chain(active=(),damages=tuple((i,j,0) for i in (1,2,3) for j in (1,2,3) if i!=j))
    report=run(p,{i:state(10000,30) for i in (1,2,3)},rows,slots=((2,sid,1),(2,ult,3)),ch=ch)
    assert report['skill_policy']['mechty_area']['grenade_critical_probability_research']
    m=model(report); assert m['complete'] and len(m['paths'])==4
    assert sorted(Fraction(x['probability']) for x in m['paths'])==[Fraction(1,8)]*2+[Fraction(3,8)]*2
    for path in m['paths']:
        a=path['actions'][0]; r=a['mechty_grenades']
        assert r['independent_grenade_hits_assumed'] and not r['actual_critical_distribution_confirmed']
        assert r['next_kind']=='basic' and r['basic_resource']['applied_gain']==1
        assert a['peritya_support']['grenade_support_count']>=0
        assert any('fixed_hits' in e for e in r['events'])
        assert path['predicted_damage']==path['effective_hp_loss']+path['overkill']


def test_integrated_branch_limit_is_enforced(monkeypatch):
    import test_combat_acid_action_matrix_toxic as helpers
    from test_combat_acid_action_matrix_retarget import share
    monkeypatch.setattr(helpers,'share',lambda:share(2))
    p,sid,ult,g,n=leap_config(); raw=formula(enable_grenades(n))
    probability(raw,tid=2,field='area_unbroken',rate=50)
    rows=[condition(i,attack=100) for i in (1,2,210,211,201,202,203)]
    ch=chain(active=(),damages=tuple((i,j,0) for i in (1,2,3) for j in (1,2,3) if i!=j))
    with pytest.raises(ValueError,match='분기 경로 상한'):
        run(p,{i:state(10000,30) for i in (1,2,3)},rows,slots=((2,sid,1),(2,ult,3)),ch=ch)
