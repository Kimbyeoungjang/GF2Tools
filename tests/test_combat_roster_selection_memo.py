"""Search-local component reuse does not bypass dynamic hit validation."""
from copy import deepcopy
from decimal import localcontext, ROUND_DOWN
from contextlib import nullcontext

import pytest
from gfl2tool.services.doll_combat import damage, roster_search
from test_combat_roster_replay_memo import scenario
from test_combat_roster_adaptive import large_data
from test_combat_roster_replay_capacity import BOUNDARY
from test_combat_roster_cycles import cycle_data

REV = '1216453'

@pytest.mark.parametrize('did,selection', [
    (1041, dict(rank=0, skill_id=10410101)),
    (1052, dict(rank=6, skill_id=10520502, second_target_stacks=[1,2])),
    (1065, dict(rank=0, skill_id=10650401, spent_points=3)),
    (1025, dict(rank=0, skill_id=10250401, recast_evidence=2)),
    (1051, dict(rank=0, skill_id=10510101, mechty_dream_variant_id=10510102)),
])
def test_selection_result_isolation(did, selection):
    memo = damage._SelectionMemo()
    with localcontext() as ctx:
        ctx.prec = 256
        expected = damage._resolve_selection(REV, did, selection)
        first = memo.resolve(REV, did, selection)
        assert first == expected
        first['components'].clear()
        first['source'].clear()
        assert memo.resolve(REV, did, selection) == expected
        assert memo.hits == 1


def test_strict_keys_failures_and_context():
    memo = damage._SelectionMemo()
    s = dict(rank=0, skill_id=10250401, recast_evidence=2)
    a = memo.resolve(REV, 1025, s)
    assert memo.resolve(REV, 1025, s) == a
    assert memo.resolve(REV, 1025, dict(s,recast_evidence=3)) != a
    for bad in (dict(s,rank=False), dict(s,recast_evidence=True), dict(s,extra=True)):
        for _ in range(2):
            with pytest.raises(ValueError): memo.resolve(REV, 1025, bad)
    with pytest.raises(ValueError): memo.resolve('wrong', 1025, s)
    with localcontext() as ctx:
        ctx.rounding = ROUND_DOWN
        assert memo.resolve(REV, 1025, s) == damage._resolve_selection(REV,1025,s)
    assert memo.hits == 1


def test_bounds_and_scope():
    s = dict(rank=0,skill_id=10410101)
    memo = damage._SelectionMemo(max_bytes=1)
    for _ in range(2): memo.resolve(REV,1041,s)
    assert not memo.entries and memo.calls == 2
    with pytest.raises(RuntimeError):
        with damage._use_search_selection(memo):
            assert damage._search_selection.get() is memo
            raise RuntimeError()
    assert damage._search_selection.get() is None


@pytest.mark.parametrize('large', [False,True])
def test_search_equivalence_and_profile_reduction(monkeypatch, large):
    d = large_data() if large else cycle_data()
    if large: d.update(turns=4,turn_boundary=deepcopy(BOUNDARY))
    s = scenario(d,d['pool'] if large else [1021,1024]); original=deepcopy(s)
    original_scope=roster_search._use_search_selection
    calls=[]; profile=damage.doll_combat_profile
    def count(*a,**kw):
        calls.append(1); return profile(*a,**kw)
    monkeypatch.setattr(damage,'doll_combat_profile',count)
    monkeypatch.setattr(roster_search,'_use_search_selection',lambda memo:nullcontext())
    a=roster_search._evaluate_paths(s,8,'adaptive'); old=len(calls); calls.clear()
    monkeypatch.setattr(roster_search,'_use_search_selection',original_scope)
    b=roster_search._evaluate_paths(s,8,'adaptive')
    assert a==b and s==original and len(calls)<old
    assert damage._search_selection.get() is None
