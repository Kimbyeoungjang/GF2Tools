from copy import deepcopy
from fractions import Fraction as F
from itertools import product

import pytest
from gf2_account_import.account_panel import term
from gfl2tool.services.final_panel_keys import FIELDS, optimize_final_panel_keys
from gfl2tool.services.final_panel_joint import optimize_final_panel_joint
from gfl2tool.services.formation_loadouts import FormationLoadouts
from test_final_panel_keys import scenario
from test_final_panel_joint import setup


def oracle(e, d, panel, values, goals, order, required=None):
    choices = [('a','b','c','d','e',None) for _ in range(6)]
    best = None
    for seq in product(*choices):
        if seq[0] is None or seq[3] is None:
            continue
        physical = [u for u in seq if u]
        if len(physical) != len(set(physical)):
            continue
        rows = {'1':seq[:3], '2':seq[3:]}
        if required and any(rows[p][i]!=u for (p,_,i),u in required.items()):
            continue
        scores = []
        for p in order:
            goal=goals[p]; f=FIELDS[goal]
            m=panel.metric(int(p),goal,display_mode='detail')
            factor=F(m['groups']['base']['subtotal'],100) if goal in ('attack','hp','defense') else F(1)
            old=sum(values[u][f] for u in d[p]['keys'] if u)
            new=sum(values[u][f] for u in rows[p] if u)
            scores.append(F(panel.calculated_combat_metric(int(p),goal)['exact'])+(new-old)*factor)
        score=tuple(scores)+(-sum(a!=b for p in rows for a,b in zip(d[p]['keys'],rows[p])),)
        if best is None or score>best: best=score
    return best


@pytest.mark.parametrize('goal',list(FIELDS))
def test_empty_slots_exact_oracle(monkeypatch,goal):
    e,d,p,values=scenario(monkeypatch)
    goals={'1':goal,'2':'hp'}; order=['2','1']; original=deepcopy(d)
    expected=oracle(e,d,p,values,goals,order)
    r=optimize_final_panel_keys(e,p,d,goals,order,fill_empty_keys=True)
    assert tuple(r['scores'][pos][1] for pos in order)+(-r['changed'],)==expected
    assert r['filled_empty_keys']==3 and d==original
    assert 'bond' not in sum((r['loadouts'][p]['keys'] for p in order),[])


def test_empty_kept_when_no_improvement(monkeypatch):
    e,d,p,values=scenario(monkeypatch)
    for u in 'abcde': values[u][29]=0
    for pos in d:
        p.results[int(pos)]['metrics']['attack']['bonus_pp']['terms']['keys']=term(3,'fixed bond only')
    r=optimize_final_panel_keys(e,p,d,dict.fromkeys(d,'attack'),['1','2'],fill_empty_keys=True)
    assert r['filled_empty_keys']==0
    assert all(row['keys'][1:]==[None,None] for row in r['loadouts'].values())


def test_all_empty_and_no_candidates(monkeypatch):
    e,d,p,values=scenario(monkeypatch)
    for pos in d:
        d[pos]['keys']=[None]*3
        e.key_slots[pos]=[]
        p.results[int(pos)]['metrics']['attack']['bonus_pp']['terms']['keys']=term(3,'fixed bond only')
    monkeypatch.setattr(e,'observed_empty_key_slots',lambda did:{0,1,2})
    goals=dict.fromkeys(d,'attack')
    r=optimize_final_panel_keys(e,p,d,goals,['1','2'],fill_empty_keys=True)
    assert r['filled_empty_keys']==3
    for u in 'abcde': values[u][29]=None
    r=optimize_final_panel_keys(e,p,d,goals,['1','2'],fill_empty_keys=True)
    assert r['loadouts']==d and r['changed']==0


def test_incomplete_vector_and_combined_model_protected(monkeypatch):
    e,d,p,values=scenario(monkeypatch)
    monkeypatch.setattr(e,'observed_empty_key_slots',lambda did:{1,2} if did=='2' else set())
    e.keys['bond']['key_id']='911002' # even the matching doll cannot use type 4 as a common key
    r=optimize_final_panel_keys(e,p,d,{'1':'attack','2':'hp'},['2','1'],fill_empty_keys=True)
    assert r['loadouts']['1']==d['1'] and '1' in r['skipped']
    assert not ({'a','bond','f'} & set(r['loadouts']['2']['keys']))


def test_joint_keys_only_matches_exact_and_required(monkeypatch):
    e,d,p,values=scenario(monkeypatch); goals={'1':'attack','2':'hp'}; order=['2','1']
    r=optimize_final_panel_joint(e,p,d,goals,order,kinds=('keys',),fill_empty_keys=True)
    expected=oracle(e,d,p,values,goals,order)
    assert r['optimal'] and tuple(r['scores'][pos][1] for pos in order)+(-r['changed'],)==expected
    req={('1','keys',1):'e',('2','keys',2):'a'}
    for n in (1,100000):
        r=optimize_final_panel_joint(e,p,d,goals,order,kinds=('keys',),fill_empty_keys=True,required_slots=req,node_budget=n)
        assert all(r['loadouts'][pos]['keys'][i]==u for (pos,_,i),u in req.items())
        if n>1:
            assert r['optimal'] and tuple(r['scores'][pos][1] for pos in order)+(-r['changed'],)==oracle(e,d,p,values,goals,order,req)


def test_joint_all_kinds_and_locked(monkeypatch):
    e,d,p,*_=setup(monkeypatch)
    goals={'1':'attack','2':'hp'}
    r=optimize_final_panel_joint(e,p,d,goals,['1','2'],complete_part_owners=True,fill_empty_keys=True,locked_members=['2'])
    assert r['loadouts']['2']==d['2'] and r['filled_empty_keys']==1
    assert r['optimal'] and r['scores']['1'][1]>=r['scores']['1'][0]
    with pytest.raises(ValueError,match='빈 공용키'):
        optimize_final_panel_joint(e,p,d,goals,['1','2'],complete_part_owners=True,kinds=('weapon',),fill_empty_keys=True)


def test_real_vector_gate(monkeypatch):
    e,d,p,_=scenario(monkeypatch)
    # exercise the actual parser, not the mocked empty-slot fixture
    e.progress={'1':{'common_keys_present':'1','common_uids_present':'1'}}
    e.key_slots['1']=[{'kind':k,'position':str(i+1),'value':v} for k,vs in [('common_keys',[e.keys['a']['key_id'],'0','0']),('common_uids',['a','0','0'])] for i,v in enumerate(vs)]
    assert FormationLoadouts.observed_empty_key_slots(e,'1')=={1,2}
    e.key_slots['1'][-1]['value']='c'
    assert not FormationLoadouts.observed_empty_key_slots(e,'1')


def test_blank_representation_and_cancellation(monkeypatch):
    from gfl2tool.services.formation_attachment_optimizer import AssignmentCancelled
    e,d,p,values=scenario(monkeypatch)
    d['1']['keys'][1]=''
    for u in 'abcde': values[u][29]=0
    for pos in d:
        p.results[int(pos)]['metrics']['attack']['bonus_pp']['terms']['keys']=term(3,'fixed bond only')
    goals=dict.fromkeys(d,'attack')
    for fn in (optimize_final_panel_keys,optimize_final_panel_joint):
        kw={'kinds':('keys',)} if fn is optimize_final_panel_joint else {}
        r=fn(e,p,d,goals,['1','2'],fill_empty_keys=True,**kw)
        assert r['loadouts']==d and r['changed']==0
        with pytest.raises(AssignmentCancelled):
            fn(e,p,d,goals,['1','2'],fill_empty_keys=True,should_cancel=lambda:True,**kw)


def test_required_empty_requires_confirmed_option(monkeypatch):
    e,d,p,_=scenario(monkeypatch)
    goals=dict.fromkeys(d,'attack')
    req={('1','keys',1):'e'}
    with pytest.raises(ValueError,match='필수'):
        optimize_final_panel_joint(e,p,d,goals,['1','2'],kinds=('keys',),required_slots=req)
    monkeypatch.setattr(e,'observed_empty_key_slots',lambda did:{2})
    with pytest.raises(ValueError,match='필수'):
        optimize_final_panel_joint(e,p,d,goals,['1','2'],kinds=('keys',),required_slots=req,fill_empty_keys=True)
