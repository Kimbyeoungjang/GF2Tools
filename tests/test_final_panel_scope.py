from copy import deepcopy
from fractions import Fraction as F
from itertools import combinations, permutations, product

import pytest
from gf2_account_import.account_panel import primary_projection, term
from gfl2tool.services.final_panel_joint import KINDS, optimize_final_panel_joint
from test_final_panel_joint import setup, objective


def oracle(d, w, parts, keys, goals, order, kinds, locked=()):
    plans = []
    ws = permutations(('10','11','12'),2) if 'weapon' in kinds else [('10','11')]
    ks = permutations('abc',2) if 'keys' in kinds else [('a','b')]
    ps = permutations('abc',2) if 'parts' in kinds else [('a','b')]
    qs = permutations('xyz',2) if 'parts' in kinds else [('x','y')]
    for a,b,c,f in product(ws,ks,ps,qs):
        candidate = {str(i+1):{'weapon':a[i],'keys':[b[i],None,None],
                               'parts':{'1':c[i],'2':f[i]}} for i in range(2)}
        if any(candidate[p]!=d[p] for p in locked):
            continue
        plans.append(objective(candidate,w,parts,keys,goals,order))
    return max(plans)


@pytest.mark.parametrize('kinds',[c for n in (1,2,3) for c in combinations(KINDS,n)])
@pytest.mark.parametrize('locked',[(),('1',),('2',)])
def test_scope_oracle(monkeypatch,kinds,locked):
    e,d,p,w,parts,keys,_=setup(monkeypatch)
    before=deepcopy(d); goals={'1':'attack','2':'hp'}; order=['2','1']
    result=optimize_final_panel_joint(e,p,d,goals,order,kinds=kinds,locked_members=locked,complete_part_owners=True)
    assert result['optimal'] and result['selected_kinds']==kinds
    assert result['locked_members']==tuple(x for x in order if x in locked)
    assert objective(result['loadouts'],w,parts,keys,goals,order)==oracle(d,w,parts,keys,goals,order,kinds,locked)
    assert d==before
    for pos in d:
        for kind in KINDS:
            if kind not in kinds or pos in locked:
                assert result['loadouts'][pos][kind]==d[pos][kind]
    assert all(result['changed_by_kind'][k]==0 for k in KINDS if k not in kinds)
    assert all(result['skipped'][x]=='사용자 장비 고정' for x in locked)


def test_unselected_category_guards(monkeypatch):
    e,d,p,*_=setup(monkeypatch); goals=dict.fromkeys(d,'attack'); order=list(d)
    # A missing owner graph for nonselected categories cannot prevent a key-only
    # plan; the complete panel and the key graph remain mandatory.
    e.weapons['10']['rank']=''
    r=optimize_final_panel_joint(e,p,d,goals,order,kinds=('keys',))
    assert r['optimal'] and set(r['scores'])==set(d) and r['loadouts']['1']['weapon']=='10'
    e.complete_key_owners=False
    r=optimize_final_panel_joint(e,p,d,goals,order,kinds=('parts',),complete_part_owners=True)
    assert r['optimal'] and set(r['scores'])==set(d)
    with pytest.raises(ValueError,match='공용키'):
        optimize_final_panel_joint(e,p,d,goals,order,kinds=('keys',))
    with pytest.raises(ValueError,match='부착물'):
        optimize_final_panel_joint(e,p,d,goals,order,kinds=('parts',))


@pytest.mark.parametrize('kinds,locked',[((),()),(('x',),()),(('keys','keys'),()),('keys',()),(('keys',),('3',)),(('keys',),('1','1')),(('keys',),('1','2'))])
def test_invalid_scope(monkeypatch,kinds,locked):
    e,d,p,*_=setup(monkeypatch)
    with pytest.raises(ValueError):
        optimize_final_panel_joint(e,p,d,dict.fromkeys(d,'attack'),list(d),kinds=kinds,locked_members=locked,complete_part_owners=True)


def test_core_growth_preserved(monkeypatch):
    e,d,p,w,parts,keys,_=setup(monkeypatch)
    for pos in d:
        m=p.results[int(pos)]['metrics']['attack']
        base=dict(m['base']['terms']); base['remolding']=term(31*int(pos),'reviewed core growth')
        p.results[int(pos)]['metrics']['attack']=primary_projection(base,m['bonus_pp']['terms'],m['emblem'])
    before=deepcopy(p.results); goals=dict.fromkeys(d,'attack'); order=list(d)
    r=optimize_final_panel_joint(e,p,d,goals,order,complete_part_owners=True)
    def score(plan):
        values=[]; changed=0
        for pos in order:
            row=plan[pos]; weapon=w[row['weapon']]; ps=[parts[u] for u in row['parts'].values()]; key=keys[row['keys'][0]]
            values.append((131*int(pos)+weapon[2]+sum(v[2] for v in ps))*(F(6,5)+(weapon[29]+sum(v[29] for v in ps)+key[29]+3)/100)+7)
            old=d[pos]; changed+=int(row['weapon']!=old['weapon'])+int(row['keys']!=old['keys'])+sum(row['parts'][s]!=u for s,u in old['parts'].items())
        return tuple(values)+(-changed,)
    candidates=({str(i+1):{'weapon':a[i],'keys':[b[i],None,None],'parts':{'1':c[i],'2':f[i]}} for i in range(2)} for a,b,c,f in product(permutations(('10','11','12'),2),permutations('abc',2),permutations('abc',2),permutations('xyz',2)))
    assert r['optimal'] and score(r['loadouts'])==max(map(score,candidates))
    assert tuple(r['scores'][x][1] for x in order)==score(r['loadouts'])[:-1]
    assert p.results==before
