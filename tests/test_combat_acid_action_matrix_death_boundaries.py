"""Boundary and post-action death critical replay, conditional research only."""
from copy import deepcopy
from fractions import Fraction
import pytest

from test_combat_acid_action_matrix_death_critical import probability
from test_combat_acid_action_matrix_death_formula import formula
from test_combat_acid_action_matrix_dynamic import condition, model
from test_combat_acid_action_matrix_global_ultimate import global_setup
from test_combat_acid_action_matrix_tick_damage import enable, boundaries
from test_combat_acid_action_matrix_toxic import combined, run, tick, chain
from test_combat_acid_action_matrix_leap_resource import B, ULT
from test_combat_acid_action_matrix_area_acid import states
from test_combat_acid_vitals import state


def tick_case(order='tick_first', hp=1000):
    p=enable(combined(acid=((1,2,2),(2,15,2)),initial=((1,2),),boundaries=[tick(2,1,1,order,targets=(1,))]))
    st=states(); st[1]=state(100,1); st[2]=state(hp,5)
    return p,st


def terrain_case():
    from test_combat_acid_action_matrix_support import P
    from test_combat_acid_action_matrix_mechty_area import setup
    from test_combat_acid_action_matrix_terrain_end import config
    from test_combat_acid_action_matrix_terrain_interleave import schedule
    p,sid,ult,_=setup(); t=config(p)
    t['ownership']['attack_snapshot']['generated_creator_attack']=2001
    t['action_end_schedule']=dict(schedule((1,3,(1,))),assume_terrain_deaths_before_bursts=True)
    return p,{i:state(1000,30) for i in (1,2,3)},[condition(i,attack=100) for i in (1,2,3,210,211,201,202,203)],((1,sid,1),(1,ult,3),(1,P,2))


def field_case():
    p,ult=global_setup(initial=((1,1),),acid=((1,2,1),))
    st=states(); st[1]=state(100,0)
    return p,st,((1,ult,3),)


def assert_accounting(m, st):
    assert m['complete'] and m['total_probability']=='1'
    for path in m['paths']:
        assert path['effective_hp_loss']==sum(st[i]['hp']-v['hp'] for i,v in path['projected_targets'].items())
        assert path['predicted_damage']==path['effective_hp_loss']+path['overkill']
        assert len({d['target_id'] for d in path['projected_deaths']})==len(path['projected_deaths'])
    assert Fraction(m['conditional_expectations']['effective_hp_loss'])==sum(Fraction(r['probability'])*r['effective_hp_loss'] for r in m['paths'])


@pytest.mark.parametrize('order',['tick_first','grant_first'])
@pytest.mark.parametrize('rate',[0,25,100])
def test_tick_probability_and_replay(order,rate):
    p,st=tick_case(order); ch=dict(chain(active=(1,),damages=()),formula=probability(rate))
    before=deepcopy((p,st,ch))
    m=model(run(p,st,slots=((1,B,3),(2,ULT,3)),ch=ch)); assert_accounting(m,st)
    assert (p,st,ch)==before
    assert m['path_count']==(2 if rate==25 else 1)
    for path in m['paths']:
        e=boundaries(path)[0]; burst=e['conditional_tick_chain']['bursts'][0]
        hit=burst['hits'][0]; assert hit['assumed_damage'] in (30,45)
        assert len(boundaries(path))==1 and len(e['conditional_tick_hits'])==1
        assert len([d for d in path['projected_deaths'] if d['target_id']==1])==1
        assert path['projected_targets'][2]['hp']==1000-hit['assumed_damage']
        if rate==25:
            assert Fraction(path['probability'])==(Fraction(1,4) if hit['formula_receipt']['conditional_critical'] else Fraction(3,4))


@pytest.mark.parametrize('source',['tick','terrain','field'])
def test_branch_limit(source,monkeypatch):
    import test_combat_acid_action_matrix_toxic as helpers
    from test_combat_acid_action_matrix_retarget import share
    monkeypatch.setattr(helpers,'share',lambda:share(1))
    with pytest.raises(ValueError,match='경로 상한'):
        if source=='tick':
            p,st=tick_case(); run(p,st,slots=((1,B,3),(2,ULT,3)),ch=dict(chain(active=(1,),damages=()),formula=probability()))
        elif source=='terrain':
            p,st,rr,slots=terrain_case(); run(p,st,rr,slots=slots,ch=dict(chain(active=(),damages=()),formula=probability()))
        else:
            p,st,slots=field_case(); run(p,st,slots=slots,ch=dict(chain(active=(1,),damages=()),formula=probability()))


@pytest.mark.parametrize('rate',[0,25,100])
def test_field_probability_and_fixed_parity(rate):
    p,st,slots=field_case(); f=probability(rate); ch=dict(chain(active=(1,),damages=()),formula=f)
    original=deepcopy((p,st,ch)); m=model(run(p,st,slots=slots,ch=ch)); assert_accounting(m,st)
    assert original==(p,st,ch) and m['path_count']==(2 if rate==25 else 1)
    for path in m['paths']:
        g=path['actions'][0]['global_ultimate']; e=g['ticks'][0]; hit=e['conditional_tick_chain']['bursts'][0]['hits'][0]
        assert hit['assumed_damage'] in (40,60)
        assert hit['formula_receipt']['conditional_critical'] is (hit['assumed_damage']==60)
        fixed=formula()
        for key in ('broken','unbroken'):
            fixed['rows'][1][key]['critical']=hit['formula_receipt']['conditional_critical']
        q=model(run(p,st,slots=slots,ch=dict(chain(active=(1,),damages=()),formula=fixed)))['paths'][0]
        for key in ('projected_targets','predicted_damage','effective_hp_loss','overkill','projected_toxic_durations','projected_resources'):
            assert path[key]==q[key]


@pytest.mark.parametrize('rate',[0,25,100])
def test_terrain_probability_and_followup(rate):
    p,st,rr,slots=terrain_case(); ch=dict(chain(active=(),damages=()),formula=probability(rate))
    original=deepcopy((p,st,rr,ch)); m=model(run(p,st,rr,slots=slots,ch=ch)); assert_accounting(m,st)
    assert original==(p,st,rr,ch) and m['path_count']==(2 if rate==25 else 1)
    for path in m['paths']:
        r=path['actions'][1]['scheduled_terrain_action_end']; h=r['death_chain']['bursts'][0]['hits'][0]
        assert h['assumed_damage'] in (30,45)
        assert path['actions'][2]['hits'][0]['before']['hp']==h['hp_after']
        assert len([a for a in path['actions'] if 'scheduled_terrain_action_end' in a])==1


def test_tick_branch_changes_cascade():
    p,st=tick_case(hp=40); f=probability(); probability(50,3,base=f)
    m=model(run(p,st,slots=((1,B,3),(2,ULT,3)),ch=dict(chain(active=(1,),damages=()),formula=f)))
    assert_accounting(m,st)
    assert sorted(Fraction(r['probability']) for r in m['paths'])==[Fraction(1,8),Fraction(1,8),Fraction(3,4)]
    for path in m['paths']:
        e=boundaries(path)[0]; origins=[b['origin'] for b in e['conditional_tick_chain']['bursts']]
        assert origins==([1,2] if path['projected_targets'][2]['hp']==0 else [1])


def test_joint_direct_and_terrain_independent():
    p,st,rr,slots=terrain_case(); rr[0]=condition(1,attack=100,critical=None,rate=50)
    m=model(run(p,st,rr,slots=slots,ch=dict(chain(active=(),damages=()),formula=probability())))
    assert_accounting(m,st)
    assert sorted(Fraction(r['probability']) for r in m['paths'])==[Fraction(1,8)]*2+[Fraction(3,8)]*2


def test_field_forced_burst_keeps_explicit_damage_and_branches_death():
    p,ult=global_setup(initial=((1,1),),attack=1,damage=tuple((a,b,100 if a==1 and b==2 else 1) for a in range(1,4) for b in range(1,4)))
    st=states(); st[2]=state(50,5)
    m=model(run(p,st,slots=((1,ult,3),),ch=dict(chain(active=(1,),damages=()),formula=probability(25,3))))
    assert_accounting(m,st)
    assert sorted(Fraction(r['probability']) for r in m['paths'])==[Fraction(1,4),Fraction(3,4)]
    for path in m['paths']:
        bursts=path['actions'][0]['global_ultimate']['forced_chain']['bursts']
        assert [(b['origin'],b.get('trigger','death')) for b in bursts]==[(1,'forced'),(2,'death'),(3,'forced')]
        assert [h['assumed_damage'] for h in bursts[0]['hits']]==[1,100]
        assert all('formula_receipt' not in h for h in bursts[0]['hits'])
        assert bursts[1]['hits'][1]['assumed_damage'] in (40,60)


def test_tick_terminal_branch_skips_remaining_action():
    p,st=tick_case(hp=40); st[3]=state(150,5)
    m=model(run(p,st,slots=((1,B,3),(2,ULT,3)),ch=dict(chain(active=(1,),damages=()),formula=probability())))
    assert_accounting(m,st)
    assert m['path_count']==2
    for path in m['paths']:
        if path['probability']=='1/4':
            assert path['terminal_reason']=='all_declared_targets_dead' and path['completed_actions']==1
            assert len(path['terminal_strong_acid_boundaries'])==1
        else:
            assert path['completed_actions']==2


def test_multiple_tick_boundaries_same_id_different_origins():
    p=enable(combined(acid=((1,2,2),(2,15,2)),initial=((1,2),(2,2)),boundaries=[tick(2,1,1,'tick_first',targets=(1,)),tick(2,2,1,'tick_first',targets=(2,))]))
    st=states(); st[1]=state(100,1)
    f=probability(); probability(50,3,base=f)
    m=model(run(p,st,slots=((1,B,3),(2,ULT,3)),ch=dict(chain(active=(1,2),damages=()),formula=f)))
    assert_accounting(m,st)
    assert sorted(Fraction(r['probability']) for r in m['paths'])==[Fraction(1,8)]*2+[Fraction(3,8)]*2
    for path in m['paths']:
        es=boundaries(path)
        assert len(es)==2 and [e['target_id'] for e in es]==[1,2]
        assert [e['conditional_tick_chain']['bursts'][0]['origin'] for e in es]==[1,2]
