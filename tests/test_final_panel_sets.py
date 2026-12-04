from fractions import Fraction as F
from itertools import permutations, product
from copy import deepcopy

import pytest

from gfl2tool.services.final_panel_keys import FIELDS
from gfl2tool.services.final_panel_parts import optimize_final_panel_parts
from test_final_panel_parts import scenario, objective, seq, solve
from test_final_panel_joint import setup, solve as joint_solve


def known_sets(monkeypatch, engine):
    monkeypatch.setattr(engine,'set_effects',lambda:{1:(3,1001,'A'),2:(3,1002,'B')})
    monkeypatch.setattr(engine,'part_set',lambda u: (None,'empty') if not u else
                        (None,'no_static_set_plan') if engine.part_slot(u)[1]==2 else
                        (2 if u in ('c','d','f','g') else 1,'screen_corroborated_set_id_candidate'))


@pytest.mark.parametrize('goal', list(FIELDS))
def test_wide_exact_oracle(monkeypatch,goal):
    e,d,p,v=scenario(monkeypatch)
    known_sets(monkeypatch,e)
    e.catalog['parts']['22']=[30,'other compatible model']
    e.parts['c']['part_id']='22'
    goals={'1':goal,'2':'hp' if goal!='hp' else 'attack'}; order=['1','2']
    before=deepcopy(d)
    r=solve(e,d,p,goals,order,allow_set_changes=True)
    expected=max(objective(v,goals,order,(a,x,b,y)) for (a,b),(x,y) in
                 product(permutations('abcd',2),permutations('xyzq',2)))
    assert r['optimal'] and objective(v,goals,order,seq(r))==expected
    assert d==before and r['allow_set_changes'] and r['scope']=='occupied_compatible_parts_static_only'
    assert 'e' not in seq(r)
    assert not solve(e,d,p,goals,order)['allow_set_changes']


def test_set_activation_change_and_unknown_protection(monkeypatch):
    e,d,p,v=scenario(monkeypatch)
    # Three counted slots and a muzzle. Extra slots have zero affixes so
    # the reviewed baseline is unchanged, while set counts can change.
    for slot,model,typ,old1,old2,new in [('3','23','33','h','j','f'),('4','24','34','i','k','g')]:
        e.catalog['types'][typ]=[1,int(slot),slot]
        e.catalog['parts'][model]=[int(typ),model]
        for u,owner in [(old1,'10'),(old2,'11'),(new,'0')]:
            e.parts[u]={'part_id':model,'weapon_uid':owner}
            v[u]=dict.fromkeys(v['a'],F(0))
        d['1']['parts'][slot]=old1; d['2']['parts'][slot]=old2
        v[new][2]=F(200)
    # catalog uses string type keys; part_slot converts model type to str.
    known_sets(monkeypatch,e)
    v['c'][2]=F(200)
    goals=dict.fromkeys(d,'attack'); order=['1','2']
    old=solve(e,d,p,goals,order)
    new=solve(e,d,p,goals,order,allow_set_changes=True)
    assert new['optimal'] and new['scores']['1'][1]>old['scores']['1'][1]
    assert new['set_changes']['1']=={'before':[(1,3,3,'A')],'after':[(2,3,3,'B')], 'removed':['A'],'added':['B']}
    assert set(new['loadouts']['1']['parts'].values()) >= {'c','f','g'}
    base_set=e.part_set
    monkeypatch.setattr(e,'part_set',lambda u:(None,'unconfirmed') if u in ('a','c') else base_set(u))
    result=solve(e,d,p,goals,order,allow_set_changes=True)
    assert result['loadouts']['1']==d['1'] and '세트' in result['skipped']['1']
    assert not {'a','c'} & set(result['loadouts']['2']['parts'].values())


def test_joint_required_and_scope(monkeypatch):
    e,d,p,w,parts,keys,_=setup(monkeypatch)
    known_sets(monkeypatch,e)
    goals=dict.fromkeys(d,'attack'); order=['1','2']; req={('1','parts','1'):'c'}
    with pytest.raises(ValueError,match='필수'):
        joint_solve(e,d,p,goals,order,required_slots=req)
    result=joint_solve(e,d,p,goals,order,required_slots=req,allow_set_changes=True,node_budget=1)
    assert result['loadouts']['1']['parts']['1']=='c' and result['allow_set_changes']
    assert result['set_changes']['1']['after']==[(2,1,3,'B')]
    assert result['set_changes']['1']['added']==[]
    with pytest.raises(ValueError,match='세트 변경'):
        joint_solve(e,d,p,goals,order,kinds=('keys',),allow_set_changes=True)
    with pytest.raises(ValueError,match='세트 변경'):
        joint_solve(e,d,p,goals,order,allow_set_changes=1)


def test_pool_reuse(monkeypatch):
    e,d,p,v=scenario(monkeypatch)
    known_sets(monkeypatch,e)
    original=e.choices; calls=[]
    def counted(did,kind,slot=None):
        calls.append((did,kind,slot))
        return original(did,kind,slot)
    monkeypatch.setattr(e,'choices',counted)
    result=solve(e,d,p,dict.fromkeys(d,'attack'),['1','2'],allow_set_changes=True)
    assert result['optimal'] and len(calls)==2


def test_joint_wide_exact_oracle(monkeypatch):
    from test_final_panel_joint import exhaustive, objective as joint_objective
    e,d,p,w,parts,keys,_=setup(monkeypatch)
    known_sets(monkeypatch,e)
    goals={'1':'attack','2':'crit_damage_pp'}; order=['2','1']
    r=joint_solve(e,d,p,goals,order,allow_set_changes=True)
    assert r['optimal'] and joint_objective(r['loadouts'],w,parts,keys,goals,order)==exhaustive(w,parts,keys,goals,order)
    locked=joint_solve(e,d,p,goals,order,allow_set_changes=True,locked_members=('1',))
    assert locked['loadouts']['1']==d['1']
    assert 'a' not in locked['loadouts']['2']['parts'].values()


def test_unmapped_effect_rejected_and_empty_preserved(monkeypatch):
    e,d,p,v=scenario(monkeypatch)
    known_sets(monkeypatch,e)
    old=e.part_set
    monkeypatch.setattr(e,'part_set',lambda u:(99,'screen_corroborated_set_id_candidate') if u=='c' else old(u))
    v['c'][2]=F(100000)
    r=solve(e,d,p,dict.fromkeys(d,'attack'),['1','2'],allow_set_changes=True)
    assert 'c' not in seq(r)
    # Missing slots are not an invitation to fill them. A positively empty
    # slot has no contribution and stays empty even in the wider mode.
    from gf2_account_import.account_panel import term
    d['1']['parts']['2']=''
    m=p.results[1]['metrics']['attack']
    m['base']['terms']['parts']=term(v['a'][2],'parts')
    m['bonus_pp']['terms']['parts']=term(v['a'][29],'parts')
    r=solve(e,d,p,dict.fromkeys(d,'attack'),['1','2'],allow_set_changes=True)
    assert r['loadouts']['1']['parts']['2']==''


def test_large_pool_reuses_reference_vectors_and_respects_budget(monkeypatch):
    e,d,p,v=scenario(monkeypatch)
    known_sets(monkeypatch,e)
    for i in range(1000):
        u=f'new{i}'
        e.parts[u]={'part_id':'20' if i%2 else '21','weapon_uid':'0'}
        v[u]={f:F((i+f)%41,2) for f in v['a']}
    original=e.choices; calls=[]
    def counted(did,kind,slot=None):
        calls.append((did,kind,slot))
        return original(did,kind,slot)
    monkeypatch.setattr(e,'choices',counted)
    goals=dict.fromkeys(d,'attack'); order=['1','2']
    r=solve(e,d,p,goals,order,allow_set_changes=True,node_budget=32)
    assert r['candidate_count']==1008 and len(calls)==2 and r['nodes']<=32
    assert objective(v,goals,order,seq(r))>=objective(v,goals,order,tuple('axby'))
    assert len(set(seq(r)))==4
