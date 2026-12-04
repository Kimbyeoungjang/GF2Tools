"""Exact receipt copying and bounded comparison-key construction."""
from copy import deepcopy
from fractions import Fraction
from itertools import product

import pytest

from gfl2tool.services.doll_combat import acid_matrix_dynamic as dynamic
from test_combat_acid_action_matrix_order_policy import B, ULT, setup_policy, run
from test_combat_acid_action_matrix_dynamic import condition
from test_combat_acid_vitals import state


def old_key(value):
    kind = type(value)
    if kind in (type(None), bool, int, str, Fraction):
        return kind, value
    if kind is dict:
        return kind, tuple((old_key(k),old_key(v)) for k,v in value.items())
    if kind in (list,tuple,set,frozenset):
        return kind, tuple(old_key(v) for v in value)
    raise TypeError


def test_compact_keys_preserve_equivalence():
    values=[None,False,True,0,1,'1','',Fraction(1),Fraction(1,2),[],(),{},set(),frozenset(),
            [1],[True],(1,),{1:True},{True:1},{'x':1,'y':2},{'y':2,'x':1},
            {'x':[Fraction(1,2),1]},{'x':[Fraction(1,2),True]}, {1,2},frozenset({1,2})]
    for a,b in product(values,repeat=2):
        assert (dynamic._transition_key(a)==dynamic._transition_key(b)) == (old_key(a)==old_key(b))
    with pytest.raises(TypeError):
        dynamic._transition_key({'x':1.0})


def test_receipt_copy_preserves_aliases_and_isolation():
    shared={'hp':[100], 'rate':Fraction(1,3)}
    fallback={1,2}
    value={'a':shared,'b':(shared,fallback),'c':fallback,'d':(1,'x',None)}
    copied=dynamic._copy_transition(value)
    assert copied==deepcopy(value)
    assert copied['a'] is copied['b'][0] and copied['b'][1] is copied['c']
    assert copied['a'] is not shared and copied['c'] is not fallback
    copied['a']['hp'][0]=0; copied['c'].add(3)
    assert shared['hp']==[100] and fallback=={1,2}


def test_receipt_copy_cycles():
    items=[]; loop=(items,); items.append(loop)
    copied=dynamic._copy_transition(loop)
    assert copied is not loop and copied[0] is not items and copied[0][0] is copied
    obj={}; obj['self']=obj
    other=dynamic._copy_transition(obj)
    assert other is not obj and other['self'] is other


@pytest.mark.parametrize('read', [False,True])
def test_skip_useless_key_generation(monkeypatch,read):
    def reject(value):
        raise AssertionError('key must not be constructed')
    monkeypatch.setattr(dynamic,'_transition_key',reject)
    monkeypatch.setattr(dynamic,'_branches',lambda *a,**kw:dict(complete=True,paths=[]))
    cache=dict(entries={} if read else dict.fromkeys(range(128)),saved=0,hits=0)
    assert dynamic._comparison_transition(cache,read,{},[],{},'m','t',16,[9],None,0)['complete']
    assert len(cache['entries'])==(0 if read else 128)


@pytest.mark.parametrize('cached',[False,True])
def test_receipt_copy_matches_deepcopy_across_turns(monkeypatch,cached):
    rows=[condition(i,b,attack=100+i*10,critical=None,rate=25) for i in range(1,5) for b in (False,True)]
    targets={1:state(10000,3),2:state(10000,2)}; p=setup_policy(points=6)
    before=deepcopy((rows,targets,p))
    def execute():
        return run(rows,p,targets,slots=((1,ULT,1),(1,B,2),(2,ULT,1),(2,B,2)),compare_action_order=True,
                   **({'cache_order_transitions':True} if cached else {}),limit=64)
    actual=execute()
    monkeypatch.setattr(dynamic,'_copy_transition',deepcopy)
    assert actual==execute() and (rows,targets,p)==before
