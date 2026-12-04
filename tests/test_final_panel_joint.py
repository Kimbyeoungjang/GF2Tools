from copy import deepcopy
from fractions import Fraction as F
from itertools import permutations, product
from random import Random

import pytest
from gf2_account_import.account_panel import term, primary_projection, combine
from gfl2tool.services.final_panel_joint import optimize_final_panel_joint
from gfl2tool.services.final_panel_keys import FIELDS
from gfl2tool.services.final_panel_parts import FLAT
from gfl2tool.services.formation_attachment_optimizer import AssignmentCancelled
from test_final_panel_weapons import setup as weapon_setup
from test_final_panel_keys import scenario as key_setup


def setup(monkeypatch):
    e,d,p,w = weapon_setup(monkeypatch)
    # The weapon fixture retains its own original part-contribution closure.
    parts = {u:e.part_contributions(u) for u in e.parts}
    k,_,_,keys = key_setup(monkeypatch)
    for name in ('keys','key_slots','key_owners','complete_key_owners'):
        setattr(e,name,getattr(k,name))
    e.key_contributions = k.key_contributions
    e.observed_empty_key_slots = k.observed_empty_key_slots
    for pos,uid in [('1','a'),('2','b')]:
        d[pos]['keys'] = [uid,None,None]
    # Reduce the detached pool for a tractable, independent exhaustive oracle.
    for u in ('d','e','bond'):
        e.keys.pop(u)
    for u in ('13',):
        e.weapons.pop(u)
    for u in ('d','q'):
        e.parts.pop(u)
    def rebuild():
        for pos,row in d.items():
            v=w[row['weapon']]; key=keys[row['keys'][0]]
            metrics={}
            for goal,f in FIELDS.items():
                pp=sum(parts[u][f] for u in row['parts'].values())
                if goal in FLAT:
                    flat=sum(parts[u][FLAT[goal]] for u in row['parts'].values())
                    metrics[goal]=primary_projection(
                        {'doll':term(100*int(pos),'base'),'remolding':term(0,'core'),'weapon':term(v[FLAT[goal]],'weapon'),'parts':term(flat,'parts'),'keys':term(0,'keys')},
                        {'doll':term(20,'rate'),'remolding':term(0,'rate'),'weapon':term(v[f],'weapon'),'parts':term(pp,'parts'),'keys':term(key[f]+3,'keys incl bond')},term(7,'emblem'))
                else:
                    metrics[goal]=combine({'doll':term(30,'base'),'weapon':term(v[f],'weapon'),'parts':term(pp,'parts'),'keys':term(key[f]+3,'keys incl bond')})
                    metrics[goal]['unresolved_rules']=[]
            p.results[int(pos)]['metrics']=metrics
    rebuild()
    return e,d,p,w,parts,keys,rebuild


def solve(e,d,p,goals,order,**kw):
    return optimize_final_panel_joint(e,p,d,goals,order,complete_part_owners=True,**kw)


def objective(d,w,parts,keys,goals,order):
    scores={}
    changed=0
    for pos,oldw,oldp,oldk in [('1','10','ax','a'),('2','11','by','b')]:
        r=d[pos]; g=goals[pos]; f=FIELDS[g]
        v=w[r['weapon']]; ps=[parts[u] for u in r['parts'].values()]; k=keys[r['keys'][0]]
        rate=v[f]+sum(x[f] for x in ps)+k[f]+3
        scores[pos]=(100*int(pos)+v[FLAT[g]]+sum(x[FLAT[g]] for x in ps))*(F(6,5)+rate/100)+7 if g in FLAT else 30+rate
        changed+=int(r['weapon']!=oldw)+int(r['keys'][0]!=oldk)+sum(a!=b for a,b in zip(r['parts'].values(),oldp))
    return tuple(scores[p] for p in order)+(-changed,)


def exhaustive(w,parts,keys,goals,order):
    def plans():
        for ws,ks,ps,qs in product(permutations(('10','11','12'),2),permutations('abc',2),permutations('abc',2),permutations('xyz',2)):
            yield {str(i+1):{'weapon':ws[i],'keys':[ks[i],None,None],'parts':{'1':ps[i],'2':qs[i]}} for i in range(2)}
    return max(objective(d,w,parts,keys,goals,order) for d in plans())


@pytest.mark.parametrize('goal',list(FIELDS))
def test_exact_joint(monkeypatch,goal):
    e,d,p,w,parts,keys,_=setup(monkeypatch)
    old=deepcopy(d); goals=dict.fromkeys(d,goal); order=['2','1']
    r=solve(e,d,p,goals,order)
    expected=exhaustive(w,parts,keys,goals,order)
    assert r['optimal'] and objective(r['loadouts'],w,parts,keys,goals,order)==expected
    assert tuple(r['scores'][pos][1] for pos in order)==expected[:-1]
    assert r['changed']==sum(r['changed_by_kind'].values())==-expected[-1]
    assert d==old and not r['confirmed']


def test_random_mixed(monkeypatch):
    e,d,p,w,parts,keys,rebuild=setup(monkeypatch); rng=Random(551)
    for _ in range(12):
        for v in (w['12'],parts['c'],parts['z'],keys['c']):
            for f in v:
                if v is keys['c'] and f in (2,3,5): continue
                v[f]=F(rng.randrange(100),rng.choice((1,2,10)))
        goals={pos:rng.choice(list(FIELDS)) for pos in d}; order=rng.sample(list(d),2)
        r=solve(e,d,p,goals,order)
        assert r['optimal'] and objective(r['loadouts'],w,parts,keys,goals,order)==exhaustive(w,parts,keys,goals,order)


def test_budget_cancel_and_protection(monkeypatch):
    e,d,p,w,parts,keys,_=setup(monkeypatch); goals=dict.fromkeys(d,'attack'); order=['1','2']
    r=solve(e,d,p,goals,order,node_budget=1)
    assert not r['optimal'] and r['loadouts']==d
    with pytest.raises(AssignmentCancelled): solve(e,d,p,goals,order,should_cancel=lambda:True)
    with pytest.raises(ValueError,match='예산'): solve(e,d,p,goals,order,node_budget=0)
    # A single-category failure must reserve ALL equipment of that doll.
    e.weapons['11']['rank']=''
    r=solve(e,d,p,goals,order)
    assert '2' in r['skipped'] and r['loadouts']['2']==d['2']
    assert r['loadouts']['1']['weapon']!='11' and 'b' not in r['loadouts']['1']['parts'].values() and 'y' not in r['loadouts']['1']['parts'].values() and 'b' not in r['loadouts']['1']['keys']
    assert r['loadouts']['1']['weapon'] not in ('external','unknown') and 'f' not in r['loadouts']['1']['keys']


def test_binding_and_current(monkeypatch):
    e,d,p,*_=setup(monkeypatch); goals=dict.fromkeys(d,'attack'); order=['1','2']
    with pytest.raises(ValueError,match='원본'): optimize_final_panel_joint(e,p,d,goals,order)
    bad=deepcopy(d); bad['1']['weapon']='12'
    with pytest.raises(ValueError,match='현재 장비'): solve(e,bad,p,goals,order)


def test_joint_beats_every_independent_change(monkeypatch):
    from gfl2tool.services.final_panel_keys import optimize_final_panel_keys
    from gfl2tool.services.final_panel_parts import optimize_final_panel_parts
    from gfl2tool.services.final_panel_weapons import optimize_final_panel_weapons
    e,d,p,w,parts,keys,rebuild=setup(monkeypatch)
    for v in (*w.values(),*parts.values(),*keys.values()):
        v.update(dict.fromkeys(v,F(0)))
    w['10'][29]=F(90)
    w['12'][2]=F(100)
    parts['a'][2]=F(100)
    parts['c'][29]=F(110)
    rebuild()
    goals=dict.fromkeys(d,'attack'); order=['1','2']
    before=p.calculated_combat_metric(1,'attack')['exact']
    assert before==433
    for fn in (optimize_final_panel_keys,optimize_final_panel_weapons,optimize_final_panel_parts):
        kwargs={} if fn is optimize_final_panel_keys else {'complete_part_owners':True}
        r=fn(e,p,d,goals,order,**kwargs)
        assert r['scores']['1'][1]==before
    r=solve(e,d,p,goals,order)
    assert r['optimal'] and r['scores']['1']==(F(433),F(473))
    assert r['loadouts']['1']['weapon']=='12' and r['loadouts']['1']['parts']['1']=='c'
    assert objective(r['loadouts'],w,parts,keys,goals,order)==exhaustive(w,parts,keys,goals,order)


def test_budget_monotonic(monkeypatch):
    e,d,p,w,parts,keys,_=setup(monkeypatch)
    goals={'1':'attack','2':'hp'}; order=['1','2']; last=objective(d,w,parts,keys,goals,order)
    for budget in (1,8,32,128,512,100000):
        r=solve(e,d,p,goals,order,node_budget=budget)
        score=objective(r['loadouts'],w,parts,keys,goals,order)
        assert score>=last and r['nodes']<=budget
        last=score
    assert r['optimal']
