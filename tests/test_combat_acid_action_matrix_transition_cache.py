"""Exact cross-search replay reuse, with unchanged logical limits."""
from copy import deepcopy
from fractions import Fraction

import pytest

from gfl2tool.services.doll_combat import acid_matrix_dynamic as dynamic
from test_combat_acid_action_matrix_order_policy import B, ULT, setup_policy, run
from test_combat_acid_action_matrix_dynamic import condition
from test_combat_acid_vitals import state


@pytest.mark.parametrize('rate', [0,25,100])
def test_competing_order_cache_equivalence(monkeypatch, rate):
    rows=[condition(i,b,attack=100+i*10,critical=None,rate=rate) for i in range(1,5) for b in (False,True)]
    slots=((1,ULT,1),(1,B,2),(2,ULT,1),(2,B,2))
    p=setup_policy(points=6)
    targets={1:state(10000,3),2:state(10000,2)}
    before=deepcopy((rows,p,targets))
    def execute():
        return run(rows,p,targets,slots=slots,compare_action_order=True,cache_order_transitions=True,limit=64)
    cached=execute()
    original=dynamic._comparison_transition
    monkeypatch.setattr(dynamic,'_comparison_transition',lambda cache,read,*a,**kw:original(None,read,*a,**kw))
    uncached=execute()
    assert cached['pairs']==uncached['pairs'] and (rows,p,targets)==before
    m=cached['action_order_comparison']; u=uncached['action_order_comparison']
    assert m['baseline_transition_cache_hits']>0
    assert 0<m['baseline_cached_replay_calls']<=u['baseline_replay_calls']
    assert m['baseline_replay_calls']+m['baseline_cached_replay_calls']==u['baseline_replay_calls']==m['baseline_logical_replay_calls']
    assert all(sum(Fraction(path['probability']) for path in model['paths'])==1 for model in cached['pairs'][0]['models'])


def test_cache_key_distinguishes_order_and_types():
    key=dynamic._transition_key
    assert key({'a':1,'b':2})!=key({'b':2,'a':1})
    assert key([True])!=key([1])!=key((1,))
    with pytest.raises(TypeError):
        key(lambda: None)


def test_cached_results_are_isolated_and_budget_preserved(monkeypatch):
    calls=[]
    def fake(*a,**kw):
        calls.append(1)
        if a[6][0]<3:
            raise ValueError('budget')
        a[6][0]-=3
        return dict(complete=True,paths=[{'hp':7}])
    monkeypatch.setattr(dynamic,'_branches',fake)
    cache=dict(entries={},saved=0,hits=0)
    def execute(read,budget,**kw):
        return dynamic._comparison_transition(cache,read,{1:{'hp':9}},[],{},'m','t',16,budget,None,0,**kw)
    first=execute(False,[9]); first['paths'][0]['hp']=0
    budget=[9]; second=execute(True,budget); assert second['paths'][0]['hp']==7 and budget==[6]
    second['paths'][0]['hp']=1
    assert execute(True,[3])['paths'][0]['hp']==7
    assert len(calls)==1 and cache['saved']==6
    with pytest.raises(ValueError,match='budget'):
        execute(True,[2])
    execute(False,[9],grenade_context=('callback',lambda:None))
    execute(True,[9],grenade_context=('callback',lambda:None))
    assert len(calls)==4 and len(cache['entries'])==1


def test_three_doll_terrain_cache_equivalence(monkeypatch):
    from test_combat_acid_action_matrix_terrain_projected import prepare
    from test_combat_acid_action_matrix_support import P
    from test_combat_acid_action_matrix_toxic import chain
    import test_combat_acid_action_matrix_toxic as fixtures
    p,sid,ult,_ = prepare((1,3,(2,)))
    slots=((1,sid,1),(1,ult,3),(1,P,2))
    targets={1:state(10000,20),2:state(10000,20),3:state(10000,20)}
    rows=[condition(1,attack=100)]+[condition(i,attack=100) for i in (2,3,210,211,201,202,203)]
    cfg=fixtures.config
    monkeypatch.setattr(fixtures,'config',lambda *a,**k:dict(cfg(*a,**k),compare_action_order=True,cache_order_transitions=True))
    def execute():
        return fixtures.run(p,targets,rows,slots=slots,ch=chain(active=(),damages=()))
    cached=execute()
    original=dynamic._comparison_transition
    monkeypatch.setattr(dynamic,'_comparison_transition',lambda cache,read,*a,**kw:original(None,read,*a,**kw))
    full=execute()
    assert cached['pairs']==full['pairs']
    assert cached['action_order_comparison']['baseline_cached_replay_calls']>0


@pytest.mark.parametrize('value,compare', [(False,True),(1,True),(True,False)])
def test_cache_explicit_opt_in(value,compare):
    kwargs={'compare_action_order':True} if compare else {}
    with pytest.raises(ValueError,match='재생 캐시'):
        run([condition(1),condition(2)],setup_policy(),cache_order_transitions=value,**kwargs)


def test_default_does_not_allocate_cache(monkeypatch):
    def reject(value):
        raise AssertionError('default must not build transition keys')
    monkeypatch.setattr(dynamic,'_transition_key',reject)
    result=run([condition(1),condition(2)],setup_policy(),compare_action_order=True)
    assert result['action_order_comparison']['baseline_cached_replay_calls']==0
