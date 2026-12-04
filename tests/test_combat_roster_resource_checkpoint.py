"""Incremental resource receipts must match authoritative full history."""
from copy import deepcopy
from random import Random

import pytest

from gfl2tool.services.combat_replay_limits import team_replay_scope
from gfl2tool.services.doll_combat import team_resources as module
from gfl2tool.services.doll_combat.team_resources import TeamResources
from gfl2tool.services.doll_combat.roster_templates import search_reviewed_account_roster
from gfl2tool.services.doll_combat.roster_search import search_roster
from test_combat_roster_acid_resources import configured
from test_combat_roster_adaptive import large_data
from test_combat_roster_replay_capacity import BOUNDARY

REV = '1216453'
SID = 10210701


def ledger(keys=()):
    obj = TeamResources(REV, {1: dict(unit_id=1, doll_id=1021, rank=0)})
    obj.initial[1] = dict(initial_points=3, point_cap=6,
                          initial_cooldowns=[dict(skill_id=SID, remaining=0)], key_ids=list(keys))
    obj.streams[1] = []
    obj.states[1] = obj._replay(1, [])
    return obj


def cast(n, cost=0, cd=2):
    return dict(event='confirmed_skill_cast', skill_id=SID, occurrence=n,
                spent_points=cost, cooldown_on_use=cd, other_requirements_confirmed=True)


def compare(obj, event, n):
    before = deepcopy(event)
    expected = obj._replay(1, obj.streams[1] + [event])
    previous = obj.states[1]
    snapshot = deepcopy(previous)
    receipt = obj._append(1, event, n, 1)
    assert obj.states[1] == expected
    assert receipt == dict(unit_id=1, receipt=expected['events'][-1])
    assert event == before and previous == snapshot
    receipt['receipt']['points_after'] = -1
    assert obj.states[1] == expected


def test_incremental_mixed_resource_history():
    with team_replay_scope():
        obj = ledger()
        rng = Random(520)
        for n in range(1, 121):
            state = obj.states[1]
            points, cd = state['remaining_points'], state['cooldowns'][0]['remaining']
            options = [dict(event='confirmed_external_gain', points=rng.randint(1, 4)),
                       dict(event='confirmed_cooldown_set', skill_id=SID, remaining=rng.randint(0, 4)),
                       dict(event='confirmed_cooldown_elapsed', skill_id=SID, units=rng.randint(1, 3))]
            if points:
                options.append(dict(event='confirmed_spend', points=rng.randint(1, points)))
            if not cd:
                options.append(cast(n, rng.randint(0, points), rng.randint(0, 3)))
            compare(obj, rng.choice(options), n)
        assert len(obj.states[1]['events']) == 120


def test_incremental_work_count(monkeypatch):
    actual = []
    original = module.replay_doll_timeline

    def counted(**kw):
        actual.append(len(kw['events']))
        return original(**kw)

    monkeypatch.setattr(module, 'replay_doll_timeline', counted)
    with team_replay_scope():
        obj = ledger()
        for n in range(1, 81):
            obj._append(1, dict(event='confirmed_external_gain', points=1), n, 1)
        assert actual == [0] + [1]*80
        assert obj.states[1]['wasted_gain'] == 77
        assert obj.states[1] == original(revision=REV, doll_id=1021, rank=0,
                                         **obj.initial[1], events=obj.streams[1])
        actual.clear()
        monkeypatch.setattr(TeamResources, '_extend', lambda *args: None)
        old = ledger()
        for n in range(1, 81):
            old._append(1, dict(event='confirmed_external_gain', points=1), n, 1)
        assert actual == list(range(81))
        assert old.states == obj.states


def test_key_and_linked_history_fallback(monkeypatch):
    lengths = []
    original = module.replay_doll_timeline

    def counted(**kw):
        lengths.append(len(kw['events']))
        return original(**kw)

    monkeypatch.setattr(module, 'replay_doll_timeline', counted)
    obj = ledger([202105])
    gain = dict(event='key_gain', receipt=dict(event='confirmed_battle_start_gain', key_id=202105))
    obj._append(1, gain, 1, 0)
    obj._append(1, cast(2), 2, 1)
    reduction = dict(event='confirmed_skill_reduction', skill_id=SID, cast_occurrence=2, evidence=2)
    obj._append(1, reduction, 3, 1)
    assert lengths == [0, 1, 1, 3]
    compare(obj, dict(event='confirmed_external_gain', points=1), 4)
    before = deepcopy(obj.states)
    for bad in (gain, reduction, cast(2)):
        with pytest.raises(ValueError):
            obj._append(1, bad, 5, 1)
        assert obj.states == before and len(obj.streams[1]) == 4


@pytest.mark.parametrize('event', [dict(event='confirmed_external_gain', points=True),
    dict(event='confirmed_spend', points=4), dict(event='confirmed_cooldown_elapsed', skill_id=SID, units=0),
    dict(event='confirmed_cooldown_set', skill_id=1, remaining=1), cast(0), cast(1, cost=4)])
def test_invalid_append_does_not_commit(event):
    obj = ledger()
    before = deepcopy(obj.states)
    with pytest.raises(ValueError):
        obj._append(1, event, 1, 1)
    assert obj.states == before and obj.streams[1] == [] and obj.casts == {}
    compare(obj, cast(2), 2)


def test_standalone_and_team_limits():
    obj = ledger()
    gain = dict(event='confirmed_external_gain', points=1)
    for n in range(1, 65):
        obj._append(1, gain, n, 1)
    with pytest.raises(ValueError, match='64'):
        obj._append(1, gain, 65, 1)
    assert len(obj.states[1]['events']) == 64
    with team_replay_scope():
        for n in range(65, 513):
            obj._append(1, gain, n, 1)
        with pytest.raises(ValueError, match='512'):
            obj._append(1, gain, 513, 1)
        assert len(obj.states[1]['events']) == 512
        assert obj.states[1]['wasted_gain'] == 509


@pytest.mark.parametrize('acid', [True, False])
def test_four_turn_search_matches_full(monkeypatch, acid):
    if acid:
        b,s,d = configured()
        d.update(team_size=3, turns=4, path_budget=2, path_strategy='adaptive', turn_boundary=deepcopy(BOUNDARY))
        def run():
            return search_reviewed_account_roster(b, **d, panel_session=s)
    else:
        d = large_data()
        d.update(team_size=6, required=d['pool'], turns=4, path_budget=2,
                 path_strategy='adaptive', turn_boundary=deepcopy(BOUNDARY))
        def run():
            return search_roster(**d)
    new = run()
    monkeypatch.setattr(TeamResources, '_extend', lambda *args: None)
    old = run()
    assert new == old and new['results'][0]['status'] == 'ranked'
