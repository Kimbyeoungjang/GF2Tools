"""Explicit independent death burst critical outcomes, not game observations."""
from copy import deepcopy
from fractions import Fraction
import pytest
from gfl2tool.services.doll_combat.acid_matrix_death_chain import _chain, death_chain_snapshot
from test_combat_acid_action_matrix_death_formula import formula
from test_combat_acid_action_matrix_followup import _cfg, _obs
from test_combat_acid_vitals import state


def probability(rate=25, tid=2, base=None):
    f = formula() if base is None else base
    f['assume_independent_death_hits'] = True
    for field in ('unbroken','broken'):
        f['rows'][tid-1][field].update(critical=None,crit_rate_percent=rate)
    return f


@pytest.mark.parametrize('rate,damage,critical', [(0,30,False),(100,45,True)])
def test_extremes(rate,damage,critical):
    r = _chain(dict(_cfg(damages=()),formula=probability(rate)),_obs(),(1,1),2)
    h = r['bursts'][0]['hits'][0]['formula_receipt']
    assert r['complete'] and h['damage']==damage and h['conditional_critical'] is critical


def test_atomic_multitarget():
    cfg = dict(_cfg(damages=()),formula=probability('12.5',3))
    cfg['distances'][1]['distance']=3
    obs=_obs(); old=deepcopy((cfg,obs))
    r=_chain(cfg,obs,(1,1),2)
    assert r['blocking']['rate']=='1/8' and r['blocking']['decision_key']==['death_chain',1,1,1,3,1,False]
    assert not r['complete'] and not r['bursts'] and r['projected_hp']=={1:0,2:100,3:100}
    assert r['projected_active_toxic_ids']==[] and (cfg,obs)==old


@pytest.mark.parametrize('critical,expected', [(False,{1:0,2:10,3:100}),(True,{1:0,2:0,3:70})])
def test_death_changes_queue(critical,expected):
    obs=_obs(); obs['final_targets'][2]=state(40)
    cfg=dict(_cfg(damages=()),formula=probability())
    r=_chain(cfg,obs,(1,1),2,decisions={('death_chain',1,1,1,2,1,False):critical})
    assert r['complete'] and r['projected_hp']==expected
    assert [b['origin'] for b in r['bursts']]==([1,2] if critical else [1])


@pytest.mark.parametrize('bad',['missing_flag','false_flag','unused_flag','negative','over','bool','nan','fixed'])
def test_invalid(bad):
    f=probability()
    if bad=='missing_flag': f.pop('assume_independent_death_hits')
    elif bad=='false_flag': f['assume_independent_death_hits']=False
    elif bad=='unused_flag': f= dict(formula(),assume_independent_death_hits=True)
    elif bad=='fixed': f['rows'][1]['unbroken']['critical']=True
    else: f['rows'][1]['unbroken']['crit_rate_percent']={'negative':-1,'over':101,'bool':True,'nan':'nan'}[bad]
    with pytest.raises(ValueError): _chain(dict(_cfg(damages=()),formula=f),_obs(),(1,1),2)


def test_dynamic_preserves_probability():
    from test_combat_acid_action_matrix_death_dynamic import dynamic
    cfg=dict(_cfg(damages=()),formula=probability('12.5',base=dynamic()))
    local=death_chain_snapshot(cfg,{2:(15,2)},'allied_action_start')
    r=_chain(local,_obs(),(1,1),2,decisions={('death_chain',1,1,1,2,1,False):True})
    h=r['bursts'][0]['hits'][0]['formula_receipt']
    assert h['critical_probability']=='1/8' and h['conditional_critical'] and h['strong_acid_defense']['stacks']==15
    assert h['damage']==h['critical_hit']


def test_integrated_conditional_queue_and_weights():
    from test_combat_acid_action_matrix_toxic import combined,run,chain
    from test_combat_acid_action_matrix_leap_resource import B
    from test_combat_acid_action_matrix_dynamic import model,condition
    p=combined(initial=((1,2),)); st={1:state(10),2:state(40),3:state(100)}
    f=probability(); probability(50,3,base=f)
    m=model(run(p,st,[condition(1,attack=100)],slots=((1,B,1),),ch=dict(chain(active=(1,),damages=()),formula=f)))
    assert m['complete'] and m['total_probability']=='1' and m['path_count']==3
    assert sorted(Fraction(r['probability']) for r in m['paths'])==[Fraction(1,8),Fraction(1,8),Fraction(3,4)]
    for r in m['paths']:
        assert r['effective_hp_loss']==sum(st[i]['hp']-v['hp'] for i,v in r['projected_targets'].items())
        assert r['predicted_damage']==r['effective_hp_loss']+r['overkill']


def test_grenade_death_namespace():
    from test_combat_acid_action_matrix_mechty_grenade_critical import GEO,POS,raw_config
    from gfl2tool.services.doll_combat.mechty_grenade import configure_grenades,grenade_sequence
    cfg=configure_grenades(raw_config(),GEO,4)
    st={1:state(10,30),2:state(1000,30),3:state(1000,30)}
    chain=dict(_cfg(damages=()),formula=probability())
    result=grenade_sequence(cfg,1,POS,st,'immediate_zero',chain,{1},(2,1),4)
    assert result[-1]['decision_key'][0]=='grenade_death_1'


def test_branch_limit(monkeypatch):
    import test_combat_acid_action_matrix_toxic as helpers
    from test_combat_acid_action_matrix_retarget import share
    from test_combat_acid_action_matrix_leap_resource import B
    from test_combat_acid_action_matrix_dynamic import condition
    monkeypatch.setattr(helpers,'share',lambda:share(2))
    f=probability(); probability(50,3,base=f)
    with pytest.raises(ValueError,match='분기 경로 상한'):
        helpers.run(helpers.combined(initial=((1,2),)),{1:state(10),2:state(40),3:state(100)},[condition(1,attack=100)],slots=((1,B,1),),ch=dict(helpers.chain(active=(1,),damages=()),formula=f))


def test_tick_probability_is_resolved():
    from test_combat_acid_action_matrix_tick_damage import enable
    from test_combat_acid_action_matrix_toxic import combined,run,tick,chain
    from test_combat_acid_action_matrix_leap_resource import B,ULT
    from test_combat_acid_action_matrix_dynamic import model
    from test_combat_acid_action_matrix_area_acid import states
    p=enable(combined(acid=((1,2,2),(2,15,2)),initial=((1,2),),boundaries=[tick(2,1,1,'tick_first',targets=(1,))]))
    st=states(); st[1]=state(100,1)
    m=model(run(p,st,slots=((1,B,3),(2,ULT,3)),ch=dict(chain(active=(1,),damages=()),formula=probability())))
    assert m['complete'] and m['total_probability']=='1'
    assert sorted(Fraction(r['probability']) for r in m['paths'])==[Fraction(1,4),Fraction(3,4)]
    assert all(r['effective_hp_loss']==sum(st[i]['hp']-v['hp'] for i,v in r['projected_targets'].items()) for r in m['paths'])


def test_terrain_probability_is_resolved():
    from test_combat_acid_action_matrix_dynamic import condition,model
    from test_combat_acid_action_matrix_toxic import run,chain
    from test_combat_acid_action_matrix_support import P
    from test_combat_acid_action_matrix_mechty_area import setup
    from test_combat_acid_action_matrix_terrain_end import config
    from test_combat_acid_action_matrix_terrain_interleave import schedule
    p,sid,ult,g=setup(); t=config(p)
    t['ownership']['attack_snapshot']['generated_creator_attack']=2001
    t['action_end_schedule']=dict(schedule((1,3,(1,))),assume_terrain_deaths_before_bursts=True)
    st={i:state(1000,30) for i in (1,2,3)}
    rows=[condition(i,attack=100) for i in (1,2,3,210,211,201,202,203)]
    m=model(run(p,st,rows,slots=((1,sid,1),(1,ult,3),(1,P,2)),ch=dict(chain(active=(),damages=()),formula=probability())))
    assert m['complete'] and m['total_probability']=='1'
    assert sorted(Fraction(r['probability']) for r in m['paths'])==[Fraction(1,4),Fraction(3,4)]
    assert all(r['effective_hp_loss']==sum(st[i]['hp']-v['hp'] for i,v in r['projected_targets'].items()) for r in m['paths'])
