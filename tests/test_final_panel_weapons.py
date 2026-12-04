from copy import deepcopy
from fractions import Fraction as F
from itertools import permutations
from random import Random

import pytest
from gf2_account_import.account_panel import term, primary_projection, combine
from gfl2tool.services import final_panel_weapons as w
from gfl2tool.services.final_panel_keys import FIELDS
from gfl2tool.services.final_panel_parts import FLAT
from gfl2tool.services.formation_attachment_optimizer import AssignmentCancelled
from test_final_panel_parts import scenario


def setup(monkeypatch):
    e,d,p,_=scenario(monkeypatch)
    e.weapons={u:dict(item_id='10',rank='1',rank_reference_status='within_observed_positive_range',
                  owner_reference_status='verified' if u in ('10','11','external') else 'no_link_observed',
                  equipped_doll_id={'10':'1','11':'2','external':'9'}.get(u,''))
               for u in ('10','11','12','13','external','unknown')}
    e.weapons['unknown']['owner_reference_status']='field_absent'
    e.dolls={'1':{'weapon_uid':'10'},'2':{'weapon_uid':'11'},'9':{'weapon_uid':'external'}}
    e.weapon_slots={r['weapon']:[{'attachment_uid':u} for u in r['parts'].values()] for r in d.values()}
    values={u:{f:F((i*13+f)%37,2) for f in (2,3,5,29,30,32,9,10)} for i,u in enumerate(e.weapons)}
    for u in ('external','unknown'):
        values[u]=dict.fromkeys(values[u],F(99999))
    monkeypatch.setattr(w,'weapon_properties',lambda _,u:values[u])
    for pos,row in d.items():
        v=values[row['weapon']]
        metrics={}
        for goal,f in FIELDS.items():
            if goal in FLAT:
                metrics[goal]=primary_projection({'doll':term(100*int(pos),'base'),'remolding':term(0,'core'),'weapon':term(v[FLAT[goal]],'weapon')},
                    {'doll':term(20,'rate'),'remolding':term(0,'rate'),'weapon':term(v[f],'weapon')},term(7,'emblem'))
            else:
                metrics[goal]=combine({'doll':term(30,'base'),'weapon':term(v[f],'weapon')})
                metrics[goal]['unresolved_rules']=[]
        p.results[int(pos)]['metrics']=metrics
    return e,d,p,values


def solve(e,d,p,goals,order,**kwargs):
    return w.optimize_final_panel_weapons(e,p,d,goals,order,complete_part_owners=True,**kwargs)


def objective(values,goals,order,ids):
    scores={}
    for pos,u in zip(('1','2'),ids):
        g=goals[pos]; v=values[u]; f=FIELDS[g]
        scores[pos]=(100*int(pos)+v[FLAT[g]])*(F(6,5)+v[f]/100)+7 if g in FLAT else 30+v[f]
    return tuple(scores[pos] for pos in order)+(-sum(a!=b for a,b in zip(ids,('10','11'))),)


@pytest.mark.parametrize('goal',list(FIELDS))
def test_all_metrics_against_exhaustive(monkeypatch,goal):
    e,d,p,v=setup(monkeypatch); original=deepcopy(d); goals=dict.fromkeys(d,goal); order=['2','1']
    r=solve(e,d,p,goals,order)
    ids=tuple(r['loadouts'][pos]['weapon'] for pos in d)
    expected=max(objective(v,goals,order,ids) for ids in permutations(('10','11','12','13'),2))
    assert objective(v,goals,order,ids)==expected
    assert tuple(r['scores'][pos][1] for pos in order)==expected[:-1]
    assert all(r['loadouts'][pos]['parts']==d[pos]['parts'] and r['loadouts'][pos]['keys']==d[pos]['keys'] for pos in d)
    assert d==original and r['optimal'] and not r['confirmed']


def test_random_mixed_goals(monkeypatch):
    e,d,p,v=setup(monkeypatch); rng=Random(550)
    for _ in range(60):
        for u in ('12','13'):
            v[u]={f:F(rng.randrange(100),rng.choice((1,2,10))) for f in v[u]}
        goals={pos:rng.choice(list(FIELDS)) for pos in d}; order=rng.sample(list(d),2)
        r=solve(e,d,p,goals,order)
        ids=tuple(r['loadouts'][pos]['weapon'] for pos in d)
        assert objective(v,goals,order,ids)==max(objective(v,goals,order,ids) for ids in permutations(('10','11','12','13'),2))


def test_priority_can_reduce_lower_member(monkeypatch):
    e,d,p,v=setup(monkeypatch)
    # Only the original two weapons are eligible. The second is stronger for both.
    e.weapons['12']['owner_reference_status']=e.weapons['13']['owner_reference_status']='field_absent'
    goal=next(g for g in FIELDS if objective(v,dict.fromkeys(d,g),['1','2'],('11','10'))[:1]>objective(v,dict.fromkeys(d,g),['1','2'],('10','11'))[:1])
    r=solve(e,d,p,dict.fromkeys(d,goal),['1','2'])
    assert r['loadouts']['1']['weapon']=='11' and r['loadouts']['2']['weapon']=='10'


@pytest.mark.parametrize('defect',['panel','claim','part','slot','rank'])
def test_skipped_weapons_protected(monkeypatch,defect):
    e,d,p,v=setup(monkeypatch)
    if defect=='panel': p.results[2]['metrics']['attack']['base']['terms']['weapon']=term(999,'bad')
    elif defect=='claim': e.dolls['8']={'weapon_uid':'11'}
    elif defect=='part': e.parts['q']['weapon_uid']='11'
    elif defect=='slot': e.weapon_slots['11'].append({'attachment_uid':'b'})
    else: e.weapons['11']['rank']=''
    for f in v['12']: v['12'][f]=0
    for f in v['13']: v['13'][f]=0
    r=solve(e,d,p,dict.fromkeys(d,'attack'),['1','2'])
    assert '2' in r['skipped'] and r['loadouts']['2']==d['2'] and r['loadouts']['1']['weapon']!='11'


def test_detached_with_parts_and_cancel(monkeypatch):
    e,d,p,v=setup(monkeypatch); goals=dict.fromkeys(d,'attack')
    e.parts['q']['weapon_uid']='12'; e.weapon_slots['13']=[{'attachment_uid':'c'}]
    r=solve(e,d,p,goals,['1','2'])
    assert r['candidate_count']==2
    with pytest.raises(AssignmentCancelled): solve(e,d,p,goals,['1','2'],should_cancel=lambda:True)
    with pytest.raises(ValueError,match='원본'): w.optimize_final_panel_weapons(e,p,d,goals,['1','2'])
    bad=deepcopy(d); bad['1']['weapon']='12'
    with pytest.raises(ValueError,match='현재 장비'): solve(e,bad,p,goals,['1','2'])


@pytest.mark.parametrize('model,level,expected',[(11047,1,47),(11047,46,232),(11044,60,369)])
def test_growth_reference_and_correction(model,level,expected):
    from gf2_account_import.reference_data import current
    from gfl2tool.services.formation_loadouts import FormationLoadouts
    e=FormationLoadouts.__new__(FormationLoadouts)
    e.snapshot=current()
    e.weapons={'w':dict(item_id=str(model),level=str(level),rank='1',
                        level_reference_status='within_observed_positive_range',rank_reference_status='within_observed_positive_range')}
    v=w.weapon_properties(e,'w')
    assert v[2]==expected and v[29]==15
    assert v==e.contributions({'weapon':'w','parts':{},'keys':[]})['weapon']
    e.weapons['w']['rank']='999'
    assert w.weapon_properties(e,'w') is None
    e.weapons['w']['rank']='1'; e.weapons['w']['level']='61'
    assert w.weapon_properties(e,'w') is None


def test_compatibility_and_tie_preservation(monkeypatch):
    e,d,p,v=setup(monkeypatch)
    v['12']=deepcopy(v['10']); v['13']=deepcopy(v['11'])
    e.catalog['weapons']['11']=[2,'other type']
    e.weapons['13']['item_id']='11'
    goals=dict.fromkeys(d,'crit_pp')
    # Equal stats cannot displace the incumbent; incompatible weapon excluded.
    r=solve(e,d,p,goals,['2','1'])
    assert r['candidate_count']==3
    assert r['loadouts']['2']['weapon']=='11' and r['loadouts']['1']['weapon']=='10'
