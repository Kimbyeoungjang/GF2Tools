from copy import deepcopy
from fractions import Fraction as F
from itertools import permutations, product
from random import Random
import pytest
from gf2_account_import.account_panel import term, primary_projection, combine
from gfl2tool.services.panel_calculation import AccountPanel, VALIDATED_PANEL_REFERENCE
from gfl2tool.services.final_panel_parts import optimize_final_panel_parts, FLAT
from gfl2tool.services.final_panel_keys import FIELDS
from gfl2tool.services.formation_attachment_optimizer import AssignmentCancelled
from test_formation_attachment_optimizer_v2 import synthetic
from test_panel_calculation_v2 import fixture


def scenario(monkeypatch):
    e,d=synthetic()
    e.identity=VALIDATED_PANEL_REFERENCE
    e.members.pop('3'); d.pop('3')
    d['1']['parts']={'1':'a','2':'x'}; d['2']['parts']={'1':'b','2':'y'}
    e.parts={u:{'part_id':'20' if u in 'abcde' else '21','weapon_uid': {'a':'10','b':'11','x':'10','y':'11','e':'99'}.get(u,'0')} for u in 'abcdexyzq'}
    values={u:{f:0 for f in (2,3,5,29,30,32,9,10)} for u in e.parts}
    for i,u in enumerate(values):
        for f in (2,3,5,29,30,32,9,10):
            values[u][f]=F((i*7+f)%19,2)
    for f in values['e']: values['e'][f]=99999
    monkeypatch.setattr(e,'current',lambda:deepcopy(d))
    monkeypatch.setattr(e,'part_contributions',lambda u,**kw:values[u])
    monkeypatch.setattr(e,'part_set',lambda u:(None,'no_static_set_plan') if u in 'xyzq' else (1,'screen_corroborated_set_id_candidate'))
    s=fixture(); s['bundle_sha256']=s['panel']['bundle_sha256']=e.digest
    s['reference_data']['sha256']=e.identity
    s['sidecar_status']['equipment_state']='valid'
    s['panel']['options']['round_each_affix']=True
    for pos,row in d.items():
        metrics={}
        for goal,f in FIELDS.items():
            v=sum(values[u][f] for u in row['parts'].values())
            if goal in FLAT:
                flat=sum(values[u][FLAT[goal]] for u in row['parts'].values())
                metrics[goal]=primary_projection({'doll':term(100*int(pos),'base'),'remolding':term(0,'core'),'parts':term(flat,'parts')},
                    {'doll':term(20,'rate'),'remolding':term(0,'rate'),'parts':term(v,'parts')},term(7,'emblem'))
            else:
                metrics[goal]=combine({'doll':term(30,'base'),'parts':term(v,'parts')})
                metrics[goal]['unresolved_rules']=[]
        s['panel']['private_results'][int(pos)]={'metrics':metrics}
    return e,d,AccountPanel(s),values


def objective(values,goals,order,seq):
    out={}
    for pos,us in zip(('1','2'),(seq[:2],seq[2:])):
        goal=goals[pos]; f=FIELDS[goal]
        v=sum(values[u][f] for u in us)
        if goal in FLAT:
            a=sum(values[u][FLAT[goal]] for u in us)
            out[pos]=(100*int(pos)+a)*(F(6,5)+v/100)+7
        else: out[pos]=30+v
    return tuple(out[p] for p in order)+(-sum(a!=b for a,b in zip(seq,'axby')),)


def solve(e,d,p,goals,order,**kw):
    return optimize_final_panel_parts(e,p,d,goals,order,complete_part_owners=True,**kw)


def seq(r):
    return tuple(r['loadouts'][p]['parts'][s] for p in ('1','2') for s in ('1','2'))


@pytest.mark.parametrize('goal',list(FIELDS))
def test_exhaustive_all_metrics(monkeypatch,goal):
    e,d,p,v=scenario(monkeypatch); original=deepcopy(d)
    goals=dict.fromkeys(d,goal); order=['2','1']
    r=solve(e,d,p,goals,order)
    expected=max(objective(v,goals,order,(a,x,b,y)) for (a,b),(x,y) in product(permutations('abcd',2),permutations('xyzq',2)))
    assert r['optimal'] and objective(v,goals,order,seq(r))==expected
    assert tuple(r['scores'][pos][1] for pos in order)==expected[:-1]
    assert all(r['scores'][pos][0]==p.calculated_combat_metric(int(pos),goal)['exact'] for pos in d)
    assert d==original and not r['confirmed']


def test_random_nonlinear_mixed_priorities(monkeypatch):
    e,d,p,v=scenario(monkeypatch); rng=Random(549)
    goals={'1':'attack','2':'hp'}
    for i in range(40):
        for u in 'cdzq':
            for f in v[u]: v[u][f]=F(rng.randrange(300),rng.choice((1,2,10)))
        order=['1','2'] if i%2 else ['2','1']
        expected=max(objective(v,goals,order,(a,x,b,y)) for (a,b),(x,y) in product(permutations('abcd',2),permutations('xyzq',2)))
        r=solve(e,d,p,goals,order)
        assert r['optimal'] and objective(v,goals,order,seq(r))==expected


def test_model_set_unknown_owner_and_skipped_protection(monkeypatch):
    e,d,p,v=scenario(monkeypatch)
    v['c'][29]=9999; v['d'][29]=9999; v['z'][29]=9999; v['b'][29]=9999
    p.results[2]['metrics']['hp']['unresolved_rules']=['missing']
    e.parts['c']['weapon_uid']=''; e.parts['z']['part_id']='21'
    monkeypatch.setattr(e,'part_set',lambda u: (None,'field_absent_with_set_plan') if u=='d' else (2,'screen_corroborated_set_id_candidate') if u=='z' else (None,'no_static_set_plan') if u in 'xyq' else (1,'screen_corroborated_set_id_candidate'))
    r=solve(e,d,p,{'1':'attack','2':'hp'},['1','2'])
    assert r['loadouts']['2']==d['2'] and '2' in r['skipped']
    assert r['loadouts']['1']['parts']['1']=='a'
    assert r['loadouts']['1']['parts']['2']!='z'


def test_budget_cancel_and_baseline(monkeypatch):
    e,d,p,v=scenario(monkeypatch); goals={'1':'attack','2':'hp'}; order=['1','2']
    r=solve(e,d,p,goals,order,node_budget=1)
    assert not r['optimal'] and r['nodes']==1 and r['loadouts']==d
    with pytest.raises(AssignmentCancelled): solve(e,d,p,goals,order,should_cancel=lambda: True)
    with pytest.raises(ValueError,match='원본'): optimize_final_panel_parts(e,p,d,goals,order)
    with pytest.raises(ValueError,match='예산'): solve(e,d,p,goals,order,node_budget=0)
    bad=deepcopy(d); bad['1']['parts']['1']='c'
    with pytest.raises(ValueError,match='현재 장비'): solve(e,bad,p,goals,order)


def test_subtotal_mismatch_and_unknown_slot(monkeypatch):
    e,d,p,v=scenario(monkeypatch)
    p.results[1]['metrics']['attack']['base']['terms']['parts']=term(99,'bad')
    r=solve(e,d,p,{'1':'attack','2':'hp'},['1','2'])
    assert '1' in r['skipped'] and r['loadouts']['1']==d['1']
    d['2']['parts']['2']=None
    with pytest.raises(ValueError,match='계산 가능한'): solve(e,d,p,{'1':'attack','2':'hp'},['1','2'])


def test_cross_slot_interaction_changes_preferred_part(monkeypatch):
    e,d,p,v=scenario(monkeypatch)
    # Standalone candidate c (+50 flat) beats d (+40 pp) at base 100,
    # but another slot contributes +100 flat, reversing the preference.
    p.results[2]['metrics']['hp']['unresolved_rules']=['not available']
    for u in 'abcdxyzq':
        v[u][2]=v[u][29]=F(0)
    v['c'][2]=F(50); v['d'][29]=F(40); v['x'][2]=F(100)
    m=p.results[1]['metrics']['attack']
    m['base']['terms']['parts']=term(100,'parts')
    m['bonus_pp']['terms']['parts']=term(0,'parts')
    r=solve(e,d,p,{'1':'attack','2':'hp'},['1','2'])
    assert r['optimal'] and r['loadouts']['1']['parts']=={'1':'d','2':'x'}
    assert r['scores']['1']==(F(247),F(327))
    assert 150*F(6,5)>100*F(8,5)  # ranking without the other slot


def test_budget_monotonic_and_repeatable(monkeypatch):
    e,d,p,v=scenario(monkeypatch); goals={'1':'attack','2':'hp'}; order=['1','2']
    last=objective(v,goals,order,tuple('axby'))
    for budget in (1,4,8,16,32,128,1000):
        r=solve(e,d,p,goals,order,node_budget=budget)
        assert r==solve(e,d,p,goals,order,node_budget=budget)
        actual=objective(v,goals,order,seq(r))
        assert actual>=last and r['nodes']<=budget
        last=actual
    assert r['optimal']


def test_real_affix_contribution_rounding(monkeypatch):
    e,d,p,v=scenario(monkeypatch)
    # Real contribution code; observed amplified values in CSV milli-units.
    del e.part_contributions
    for u,row in e.parts.items():
        row.update(affix_reference_status='catalog_consistent',affix_count='2')
        e.affixes[u]=[{'stat_code':'1','stat_unit_candidate':'flat', 'amplified_stat_milli_candidate':'1001'},
                      {'stat_code':'29','stat_unit_candidate':'percentage_points','amplified_stat_milli_candidate':'1001'}]
    # Ceiling per affix: 1.001 flat -> 2, 1.001 pp -> 1.1.
    for pos in d:
        m=p.results[int(pos)]['metrics']['attack']
        m['base']['terms']['parts']=term(4,'parts')
        m['bonus_pp']['terms']['parts']=term(F(22,10),'parts')
    e.affixes['c'][0]['amplified_stat_milli_candidate']='3001'
    r=solve(e,d,p,dict.fromkeys(d,'attack'),['1','2'])
    assert r['optimal'] and r['loadouts']['1']['parts']['1']=='c'
    assert r['scores']['1'][1]-r['scores']['1'][0]==2*F(1222,1000)
