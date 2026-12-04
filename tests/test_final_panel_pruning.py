from fractions import Fraction as F
from itertools import product
from random import Random

import pytest

from gfl2tool.services.final_panel_pruning import prune_panel_candidates
from gfl2tool.services.formation_attachment_optimizer import AssignmentCancelled
from test_final_panel_parts import scenario, solve, objective, seq
from test_final_panel_joint import setup, solve as joint_solve, objective as joint_objective
from test_final_panel_sets import known_sets


def unpruned(slots, check):
    lists = [list(entries) for _, _, entries in slots]
    n = sum(map(len, lists))
    return lists, {'candidate_edges_before': n, 'candidate_edges_after': n, 'candidate_edges_pruned': 0}


def oracle(slots, members, contexts):
    best = None
    for edges in product(*(e for _, _, e in slots)):
        ids = [(s[0], e[0]) for s, e in zip(slots, edges) if e[0]]
        if len(set(ids)) != len(ids):
            continue
        totals = [[F(0), F(0)] for _ in contexts]
        changed = 0
        for i, (uid, x, y) in enumerate(edges):
            totals[members[i]][0] += x
            totals[members[i]][1] += y
            changed += uid != slots[i][1]
        score = tuple((a+x)*(b+y/100)+c for (a,b,c),(x,y) in zip(contexts,totals))+(-changed,)
        if best is None or score > best:
            best = score
    return best


def test_random_sparse_edges_preserve_optimum_and_feasibility():
    rng = Random(556)
    removed = 0
    for _ in range(120):
        slots = []
        for i, kind in enumerate(('keys','keys','parts','parts','parts')):
            old = '' if i == 1 else str(i)
            # Some incumbents deliberately missing, modelling required edges.
            ids = [str(j) for j in range(6) if rng.randrange(3)]
            if old and rng.randrange(2) and old not in ids:
                ids.append(old)
            if kind == 'keys' and rng.randrange(2):
                ids.append('')
            if not ids:
                ids = ['0']
            slots.append((kind,old,[(u,F(rng.randrange(5)),F(rng.randrange(5))) if u else (u,F(0),F(0)) for u in ids]))
        members = [0,0,0,1,1]
        contexts = [(F(rng.randrange(10)),F(rng.randrange(3)),F(2)),(F(3),F(1),F(0))]
        reduced, counts = prune_panel_candidates(slots,lambda: None)
        assert oracle(slots,members,contexts) == oracle([(k,o,e) for (k,o,_),e in zip(slots,reduced)],members,contexts)
        removed += counts['candidate_edges_pruned']
        for (_,old,entries), kept in zip(slots,reduced):
            assert all(e in kept for e in entries if e[0] in (old,''))
    assert removed > 0


def test_asymmetric_competition_preserves_capacity_and_cross_kind_uid():
    slots = [('parts','old',[('a',10,10),('b',9,9),('old',0,0),('c',1,1)]),
             ('parts','a',[('a',1,1)]),('parts','b',[('b',1,1)]),
             ('keys','a',[('a',0,0),('b',1,1),('c',0,0)])]
    reduced,_ = prune_panel_candidates(slots,lambda: None)
    assert 'c' in {u for u,_,_ in reduced[0]}  # both superior items may be occupied
    assert reduced[3] == [('a',0,0),('b',1,1)]  # separate kind does not compete


def test_cancel_during_pruning():
    calls = 0
    def check():
        nonlocal calls
        calls += 1
        if calls > 5:
            raise AssignmentCancelled('cancel')
    with pytest.raises(AssignmentCancelled):
        prune_panel_candidates([('parts','0',[(str(i),i,i) for i in range(100)])],check)


def large_parts(monkeypatch):
    e,d,p,v = scenario(monkeypatch)
    known_sets(monkeypatch,e)
    for i in range(1000):
        uid = f'new{i:04}'
        e.parts[uid] = {'part_id':'20' if i%2 else '21','weapon_uid':'0'}
        v[uid] = {f:F(i+1,10) for f in v['a']}
    return e,d,p,v


def test_large_inventory_reduces_edges_and_proves_optimum(monkeypatch):
    import gfl2tool.services.final_panel_parts as module
    e,d,p,v = large_parts(monkeypatch)
    goals = {'1':'attack','2':'hp'}; order = ['1','2']
    result = solve(e,d,p,goals,order,allow_set_changes=True,node_budget=100_000)
    assert result['optimal'] and result['candidate_count']==1008
    assert result['candidate_edges_after']<=12
    with monkeypatch.context() as m:
        m.setattr(module,'prune_panel_candidates',unpruned)
        before = solve(e,d,p,goals,order,allow_set_changes=True,node_budget=100_000)
    assert before['optimal']
    assert objective(v,goals,order,seq(result)) == objective(v,goals,order,seq(before))
    assert result['nodes'] < before['nodes']


@pytest.mark.parametrize('scope',[('keys','weapon','parts'),('keys','parts'),('parts',)])
def test_joint_reduction_with_required_and_locked(monkeypatch,scope):
    import gfl2tool.services.final_panel_joint as module
    e,d,p,w,parts,keys,_=setup(monkeypatch)
    known_sets(monkeypatch,e)
    for i in range(30):
        uid = f'extra{i:02}'
        e.parts[uid]={'part_id':'20','weapon_uid':'0'}
        parts[uid]=dict.fromkeys(parts['a'],F(i))
    monkeypatch.setattr(e,'part_contributions',lambda u,**kw:parts[u])
    goals={'1':'attack','2':'hp'}; order=['2','1']
    req={('1','parts','1'):'extra00'}
    kw=dict(kinds=scope,required_slots=req,allow_set_changes=True,locked_members=('2',))
    result=joint_solve(e,d,p,goals,order,**kw)
    with monkeypatch.context() as m:
        m.setattr(module,'prune_panel_candidates',unpruned)
        before=joint_solve(e,d,p,goals,order,**kw)
    assert result['optimal'] and before['optimal']
    assert result['loadouts']['2']==d['2'] and result['loadouts']['1']['parts']['1']=='extra00'
    # The forced low UID must remain even if dozens of candidates dominate it.
    assert joint_objective(result['loadouts'],w,parts,keys,goals,order)==joint_objective(before['loadouts'],w,parts,keys,goals,order)


def test_joint_large_inventory_with_unlocked_members(monkeypatch):
    import gfl2tool.services.final_panel_joint as module
    e,d,p,w,parts,keys,_=setup(monkeypatch)
    known_sets(monkeypatch,e)
    for i in range(100):
        uid=f'extra{i:03}'
        e.parts[uid]={'part_id':'20' if i%2 else '21','weapon_uid':'0'}
        parts[uid]=dict.fromkeys(parts['a'],F(i))
    monkeypatch.setattr(e,'part_contributions',lambda u,**kw:parts[u])
    goals={'1':'attack','2':'hp'}; order=['1','2']
    result=joint_solve(e,d,p,goals,order,allow_set_changes=True)
    with monkeypatch.context() as m:
        m.setattr(module,'prune_panel_candidates',unpruned)
        before=joint_solve(e,d,p,goals,order,allow_set_changes=True)
    assert result['optimal'] and before['optimal']
    assert result['candidate_edges_pruned']>0 and result['nodes'] < before['nodes']
    assert joint_objective(result['loadouts'],w,parts,keys,goals,order)==joint_objective(before['loadouts'],w,parts,keys,goals,order)


def test_tradeoff_envelope_exact_and_reduces_search(monkeypatch):
    import gfl2tool.services.final_panel_parts as module
    e,d,p,v = scenario(monkeypatch)
    known_sets(monkeypatch,e)
    for i in range(80):
        uid=f'trade{i:03}'
        e.parts[uid]={'part_id':'20' if i%2 else '21','weapon_uid':'0'}
        v[uid]=dict.fromkeys(v['a'],F(0))
        v[uid][2]=v[uid][3]=F(i*2)
        v[uid][29]=v[uid][30]=F((80-i)*2)
    class NoEnvelope:
        def __init__(self,*args):
            self.ratios={}
    goals={'1':'attack','2':'hp'}; order=['1','2']
    result=solve(e,d,p,goals,order,allow_set_changes=True)
    with monkeypatch.context() as m:
        m.setattr(module,'PanelTradeoffBound',NoEnvelope)
        before=solve(e,d,p,goals,order,allow_set_changes=True)
    assert before['optimal'] and result['optimal']
    assert result['nodes'] < before['nodes']
    assert objective(v,goals,order,seq(result)) == objective(v,goals,order,seq(before))


def test_tradeoff_bound_is_admissible_at_every_prefix():
    from gfl2tool.services.final_panel_pruning import PanelTradeoffBound
    rng=Random(5561)
    for _ in range(50):
        slots=[('1',[(str(j),F(rng.randrange(20)),F(rng.randrange(100))) for j in range(4)]) for _ in range(3)]
        contexts={'1':(F(rng.randrange(10)),F(rng.randrange(4)),F(7),F(0))}
        a,b,c,_=contexts['1']
        suffix=[{'1':(F(0),F(0))} for _ in range(4)]
        for i in range(2,-1,-1):
            x,y=suffix[i+1]['1']; entries=slots[i][1]
            suffix[i]['1']=(x+max(e[1] for e in entries),y+max(e[2] for e in entries))
        env=PanelTradeoffBound(contexts,slots,suffix,lambda:None)
        for i in range(4):
            for prefix in product(*(e for _,e in slots[:i])):
                x=sum((e[1] for e in prefix),F(0)); y=sum((e[2] for e in prefix),F(0))
                dx,dy=suffix[i]['1']
                upper=(a+x+dx)*(b+(y+dy)/100)+c
                exact=max((a+x+sum((e[1] for e in rest),F(0)))*(b+(y+sum((e[2] for e in rest),F(0)))/100)+c for rest in product(*(e for _,e in slots[i:])))
                tightened=env.tighten(i,'1',contexts['1'],(x,y),upper)
                assert exact<=tightened<=upper


def test_equivalent_resources_single_metric_keep_eligible_profiles():
    copies=[(f'c{i}',F(5),F(2)) for i in range(30)]
    slots=[('weapon','c0',copies+[('local',F(5),F(2))]),
           ('weapon','c1',[(u,F(2),F(5)) for u,_,_ in copies]),
           ('parts','c2',[('c2',F(1),F(0))])]
    reduced,report=prune_panel_candidates(slots,lambda:None)
    assert report['equivalent_resources_pruned']==28
    assert {'c0','c1'} <= {u for u,_,_ in reduced[0]}
    assert reduced[2]==slots[2][2]
    contexts=[(F(10),F(1),F(0)),(F(20),F(1),F(0))]
    assert oracle(slots,[0,1,1],contexts)==oracle([(k,o,e) for (k,o,_),e in zip(slots,reduced)],[0,1,1],contexts)
