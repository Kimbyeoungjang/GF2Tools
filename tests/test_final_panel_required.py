from copy import deepcopy
from itertools import permutations, product

import pytest
from gfl2tool.services.final_panel_joint import optimize_final_panel_joint
from gfl2tool.services.formation_attachment_optimizer import AssignmentCancelled
from test_final_panel_joint import setup, objective


def solve(e,d,p,requirements,**kw):
    return optimize_final_panel_joint(e,p,d,{'1':'attack','2':'hp'},['2','1'],
                                     complete_part_owners=True,required_slots=requirements,**kw)


def matches(plan,requirements):
    return all((plan[p][k] if k=='weapon' else plan[p][k][s])==u for (p,k,s),u in requirements.items())


@pytest.mark.parametrize('requirements',[
    {('1','weapon',None):'10'},
    {('1','weapon',None):'11'},
    {('1','keys',0):'c',('2','parts','1'):'a'},
    {('1','parts','2'):'y',('2','parts','2'):'x'},
    {('1','keys',0):'a',('2','weapon',None):'12',('1','parts','1'):'c'},
    {('1','weapon',None):'11',('2','weapon',None):'10',('1','keys',0):'b'},
])
def test_required_oracle(monkeypatch,requirements):
    e,d,p,w,parts,keys,_=setup(monkeypatch)
    before=deepcopy(d)
    result=solve(e,d,p,requirements)
    plans=({str(i+1):{'weapon':a[i],'keys':[b[i],None,None],'parts':{'1':c[i],'2':f[i]}} for i in range(2)}
           for a,b,c,f in product(permutations(('10','11','12'),2),permutations('abc',2),permutations('abc',2),permutations('xyz',2)))
    scores=lambda plan: objective(plan,w,parts,keys,{'1':'attack','2':'hp'},['2','1'])
    assert result['optimal'] and matches(result['loadouts'],requirements)
    assert scores(result['loadouts'])==max(scores(x) for x in plans if matches(x,requirements))
    assert tuple(result['scores'][pos][1] for pos in ('2','1'))==scores(result['loadouts'])[:-1]
    assert d==before and result['required_slots']==requirements
    small=solve(e,d,p,requirements,node_budget=1)
    assert matches(small['loadouts'],requirements) and scores(small['loadouts'])<=scores(result['loadouts'])
    assert tuple(small['scores'][pos][1] for pos in ('2','1'))==scores(small['loadouts'])[:-1]


@pytest.mark.parametrize('requirements,options',[
    ([],{}),({('1','keys',1):'a'},{}),({('1','keys',True):'a'},{}),
    ({('3','keys',0):'a'},{}),({('1','parts','9'):'a'},{}),
    ({('1','weapon',0):'10'},{}),({('1','weapon',None):''},{}),
    ({('1','weapon',None):'external'},{}),({('1','parts','1'):'z'},{}),
    ({('1','keys',0):'c',('2','keys',0):'c'},{}),
    ({('1','keys',0):'a'},{'locked_members':('1',)}),
    ({('1','keys',0):'b'},{'locked_members':('2',)}),
    ({('1','keys',0):'a'},{'kinds':('weapon',)}),
    ({('1','weapon',None):'unknown'},{}),
])
def test_invalid_requirements(monkeypatch,requirements,options):
    e,d,p,*_=setup(monkeypatch); before=deepcopy(d)
    with pytest.raises(ValueError,match='필수'):
        solve(e,d,p,requirements,**options)
    assert d==before


def test_unmatchable_and_cancel(monkeypatch):
    e,d,p,*_=setup(monkeypatch)
    original=e.choices
    def choices(did,kind,slot=None):
        if kind=='weapon' and str(did)=='2': return ['11']
        return original(did,kind,slot)
    monkeypatch.setattr(e,'choices',choices)
    with pytest.raises(ValueError,match='필수'):
        solve(e,d,p,{('1','weapon',None):'11'})
    with pytest.raises(AssignmentCancelled):
        solve(e,d,p,{('1','weapon',None):'11'},should_cancel=lambda:True)


def test_required_skipped_member(monkeypatch):
    e,d,p,*_=setup(monkeypatch)
    e.weapons['11']['rank']=''
    with pytest.raises(ValueError,match='필수'):
        solve(e,d,p,{('2','keys',0):'b'})


def test_forced_lower_score_is_not_silently_ignored(monkeypatch):
    e,d,p,w,parts,keys,rebuild=setup(monkeypatch)
    # Forced weaker weapon with all other occupied slots fixed. Baseline is
    # infeasible and must never be returned, even with a one-node budget.
    for f in w['10']: w['10'][f]=100
    for f in w['12']: w['12'][f]=0
    rebuild()
    required={('1','weapon',None):'12',('2','weapon',None):'11'}
    for pos in d:
        required[(pos,'keys',0)]=d[pos]['keys'][0]
        for slot,uid in d[pos]['parts'].items(): required[(pos,'parts',slot)]=uid
    r=solve(e,d,p,required,node_budget=1)
    assert matches(r['loadouts'],required)
    assert r['scores']['1'][1]<r['scores']['1'][0]
    assert r['scores']['2'][1]==r['scores']['2'][0]
    assert r['changed']==1 and r['optimal']  # singleton bound proves the seed
