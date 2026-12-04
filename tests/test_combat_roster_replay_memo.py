"""Exact search-local replay sharing preserves ranked and blocked paths."""
from copy import deepcopy
from decimal import Decimal

import pytest

from gfl2tool.services.doll_combat.team_replay_memo import TeamReplayMemo
from gfl2tool.services.doll_combat.roster_search import _compile, _evaluate_paths, search_roster
from test_combat_roster_cycles import cycle_data
from test_combat_roster_replay_capacity import BOUNDARY
from test_combat_roster_adaptive import large_data


def scenario(data, team):
    s, members = _compile(team, {t['doll_id']: t for t in data['templates']}, data['target'],
                          data['turns'], data['turn_boundary'])
    return dict(revision=data['revision'], members=members, **s)


@pytest.mark.parametrize('strategy', ['adaptive', 'stratified'])
def test_cache_preserves_paths_and_damage(strategy):
    d = cycle_data()
    s = scenario(d, [1021, 1024])
    before = deepcopy(s)
    old = _evaluate_paths(s, 16, strategy, _reuse_replays=False)
    new = _evaluate_paths(s, 16, strategy)
    assert s == before
    a, b = old.pop('replay_cache'), new.pop('replay_cache')
    assert old == new
    assert b['requests'] == a['actual_replays'] == b['actual_replays'] + b['cache_hits']
    assert b['cache_hits'] > 0 and b['avoided_event_replays'] > 0
    assert b['peak_entries'] <= 64 and b['peak_retained_events'] <= 4096
    assert new['status_counts']['blocked'] > 0


def test_long_roster_cache_matches_uncached():
    d = large_data()
    d.update(team_size=6, required=d['pool'], turns=4, path_budget=4,
             path_strategy='adaptive', turn_boundary=deepcopy(BOUNDARY))
    s = scenario(d, d['pool'])
    old = _evaluate_paths(s, 4, 'adaptive', _reuse_replays=False)
    new = _evaluate_paths(s, 4, 'adaptive')
    a, b = old.pop('replay_cache'), new.pop('replay_cache')
    assert old == new and b['actual_replays'] < a['actual_replays']
    row = search_roster(**d)['results'][0]
    assert row['replay_cache'] == b and row['status'] == 'ranked'
    assert row['best_event_count'] == 100


def test_mutation_and_context_isolation():
    memo = TeamReplayMemo()
    calls = []
    def run(**kw):
        calls.append(kw)
        return {'nested': [kw['events'][0]['points']]}
    base = {'revision': '1'}
    events = [{'points': 1}]
    first = memo.replay(run, base, events)
    first['nested'][0] = 99
    hit = memo.replay(run, base, events)
    assert hit == {'nested': [1]}
    hit['nested'][0] = 100
    assert memo.replay(run, base, events) == {'nested': [1]}
    assert memo.replay(run, {'revision': '2'}, events) == {'nested': [1]}
    for value in (True, Decimal('1'), Decimal('1.0'), 1.0):
        memo.replay(run, base, [{'points': value}])
    assert len(calls) == 6 and memo.stats()['cache_hits'] == 2


def test_limits_lru_and_failure_not_cached():
    memo = TeamReplayMemo(max_entries=2, max_events=3)
    def run(**kw):
        if kw['events'][0] == 9:
            raise ValueError('invalid')
        return kw['events']
    for events in ([1], [2, 3], [1], [4, 5], [1]):
        memo.replay(run, {}, events)
    assert memo.stats()['cache_hits'] == 2 and memo.stats()['evictions'] == 1
    for _ in range(2):
        with pytest.raises(ValueError, match='invalid'):
            memo.replay(run, {}, [9])
    for _ in range(2):
        memo.replay(run, {}, [6, 7, 8, 0])
    stats = memo.stats()
    assert stats['requests'] == stats['actual_replays'] + stats['cache_hits'] == 9
    assert stats['peak_entries'] <= 2 and stats['peak_retained_events'] <= 3


def test_long_history_bypasses_cache():
    memo = TeamReplayMemo(max_history=2)
    for _ in range(2):
        memo.replay(lambda **kw: kw['events'], {}, [1, 2, 3])
    assert memo.stats()['actual_replays'] == 2
    assert memo.stats()['peak_entries'] == 0
