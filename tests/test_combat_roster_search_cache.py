"""Long history admission, memory limits, and exact cross-path numeric reuse."""
from copy import deepcopy
from decimal import Decimal, localcontext, ROUND_DOWN

import pytest

from gfl2tool.services.doll_combat import buff_damage, team_round_search
from gfl2tool.services.doll_combat.team_replay_memo import TeamReplayMemo
from gfl2tool.services.doll_combat.roster_search import _evaluate_paths
from test_combat_roster_replay_memo import scenario
from test_combat_roster_cycles import cycle_data
from test_combat_roster_adaptive import large_data
from test_combat_roster_replay_capacity import BOUNDARY


def test_long_admission_and_short_priority():
    memo = TeamReplayMemo(max_entries=3)
    def run(**kw):
        return dict(events=kw['events'])
    long = list(range(40))
    for _ in range(2):
        memo.replay(run, {}, [1])
    memo.replay(run, {}, long)
    assert memo.stats()['peak_entries'] == 1
    memo.replay(run, {}, long)
    output = memo.replay(run, {}, long)
    output['events'][0] = -1
    assert memo.replay(run, {}, long)['events'] == long
    memo.replay(run, {}, [2])
    memo.replay(run, {}, [3])
    assert memo.replay(run, {}, [1]) == {'events': [1]}
    assert all(v[0] <= 24 for v in memo.entries.values())
    assert memo.stats()['cache_hits'] == 4


def test_size_limit_and_executor_identity():
    memo = TeamReplayMemo(max_bytes=10000)
    def big(**kw):
        return {'large': 'x'*20000}
    for _ in range(2):
        assert len(memo.replay(big, {}, [])['large']) == 20000
    assert not memo.entries
    def one(**kw): return {'n': Decimal('1.0')}
    def two(**kw): return {'n': Decimal('2.0')}
    for fn in (one, two, one, two):
        assert memo.replay(fn, {'x': Decimal('1.0')}, []) == fn()
    assert memo.stats()['cache_hits'] == 2
    assert memo.stats()['peak_estimated_bytes'] <= 10000


def test_plan_isolation_and_validation():
    memo = TeamReplayMemo()
    calls = []
    def prepare(rounds, roster, library, selected):
        calls.append(1)
        if not selected:
            raise ValueError('invalid')
        return deepcopy(rounds), 1, 1
    r = [{'actions': [1]}]
    for _ in range(2):
        plan = memo.prepare(prepare, r, {}, None, True)
        plan[0][0]['actions'].append(2)
    assert calls == [1] and r == [{'actions': [1]}]
    assert memo.plan_hits == 1
    for _ in range(2):
        with pytest.raises(ValueError):
            memo.prepare(prepare, r, {}, None, False)
    assert len(calls) == 3


@pytest.mark.parametrize('large', [False, True])
def test_full_search_equivalence_and_work_reduction(monkeypatch, large):
    d = large_data() if large else cycle_data()
    if large:
        d.update(turns=4, turn_boundary=deepcopy(BOUNDARY))
    s = scenario(d, d['pool'] if large else [1021, 1024])
    calls = {'price': 0, 'plan': 0}
    hit, prepare = buff_damage._hit, team_round_search._prepare_rounds
    def counted_hit(*a, **kw):
        calls['price'] += 1
        return hit(*a, **kw)
    def counted_plan(*a, **kw):
        calls['plan'] += 1
        return prepare(*a, **kw)
    monkeypatch.setattr(buff_damage, '_hit', counted_hit)
    monkeypatch.setattr(team_round_search, '_prepare_rounds', counted_plan)
    before = deepcopy(s)
    a = _evaluate_paths(s, 8, 'adaptive', _reuse_replays=False)
    old = calls.copy()
    calls.update(price=0, plan=0)
    b = _evaluate_paths(s, 8, 'adaptive')
    a.pop('replay_cache'); stats = b.pop('replay_cache')
    assert a == b and s == before
    assert calls['price'] < old['price'] and calls['plan'] == 1 < old['plan']
    assert stats['plan_cache_hits'] == 7
    assert buff_damage._search_price.get() is None


def test_price_scope_restored_on_failure():
    with pytest.raises(RuntimeError):
        with buff_damage._use_search_price(buff_damage._hit_memo()):
            assert buff_damage._search_price.get() is not None
            raise RuntimeError('test')
    assert buff_damage._search_price.get() is None
