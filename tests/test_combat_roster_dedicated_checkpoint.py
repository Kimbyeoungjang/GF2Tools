"""Dedicated receipt continuation must preserve full-history results and limits."""
from copy import deepcopy

import pytest

from gfl2tool.services.combat_replay_limits import team_replay_scope
from gfl2tool.services.doll_combat import mechanics, receipts, team_sequence
from gfl2tool.services.doll_combat.profile import _rank_catalog
from gfl2tool.services.doll_combat.roster_search import search_roster
from test_doll_receipts import attack, support, turn, ultimate
from test_team_sequence import (run as team_run, event, turn as team_turn,
    regular, support as team_support, action, attack as team_attack)
from test_team_followup_mechanics import daiyan_start, daiyan_stack, daiyan_attack
from test_combat_roster_mechanics import scenario
from test_combat_roster_replay_capacity import BOUNDARY

REV = '1216453'
KINDS = {1027: 'support_replay', 1025: 'potential_replay', 1032: 'stack_replay'}


def inputs(did, rank):
    allowed = {r['skill_id'] for r in _rank_catalog()[0][did, rank]}
    if did == 1027:
        sid = next(s for s in (10270401, 10270402, 10270403) if s in allowed)
        return {}, [turn(), support(2), ultimate(3, sid), support(4), support(5), support(6),
                    turn(2, 7), ultimate(8, sid, False), support(9)]
    if did == 1025:
        sid = next(s for s in (10250701, 10250702) if s in allowed)
        return dict(initial_points=1, initial_stacks=7), [
            dict(event='confirmed_battle_start', occurrence=1),
            dict(event='confirmed_action_start', occurrence=2, extra_action=False),
            dict(event='confirmed_ally_water_damage', occurrence=3), attack(4, sid=sid),
            dict(event='confirmed_action_start', occurrence=5, extra_action=True),
            attack(6, sid=sid, buffs=1), dict(event='confirmed_ally_water_damage', occurrence=7)]
    sid = next(s for s in (10320401, 10320402, 10320403) if s in allowed)
    gain = next(s for s in (10320701, 10320702) if s in allowed)
    rows = [dict(event='confirmed_action_start', occurrence=1),
            dict(event='confirmed_stack_skill', occurrence=2, skill_id=gain),
            dict(event='confirmed_ultimate', occurrence=3, skill_id=sid),
            dict(event='confirmed_action_start', occurrence=4)]
    if rank == 6:
        rows += [dict(event='confirmed_enemy_death', occurrence=5)]
    return dict(ordinary=9, permanent=2), rows


def full(did, rank, initial, events):
    return mechanics.resolve_doll_mechanics(revision=REV, doll_id=did, rank=rank,
        mechanic=KINDS[did], state=dict(initial, events=events))['result']


def advance(did, rank, initial, tail, previous):
    return mechanics._advance_dedicated_receipts(revision=REV, doll_id=did, rank=rank,
        mechanic=KINDS[did], state=dict(initial, events=tail), previous=previous)


@pytest.mark.parametrize('did', KINDS)
@pytest.mark.parametrize('rank', range(7))
def test_every_rank_prefix_and_batch(did, rank):
    initial, rows = inputs(did, rank)
    original = deepcopy(rows)
    prior = full(did, rank, initial, [])
    for i, row in enumerate(rows):
        old = deepcopy(prior)
        updated = advance(did, rank, initial, [row], prior)
        assert prior == old == full(did, rank, initial, rows[:i])
        assert updated == full(did, rank, initial, rows[:i+1])
        prior = updated
    for split in range(len(rows)+1):
        prefix = full(did, rank, initial, rows[:split])
        assert advance(did, rank, initial, rows[split:], prefix) == prior
    assert rows == original


@pytest.mark.parametrize('did', KINDS)
def test_invalid_tail_keeps_prefix_and_rejects_duplicates(did):
    initial, rows = inputs(did, 6)
    prior = full(did, 6, initial, rows[:2])
    original = deepcopy(prior)
    for bad in ([rows[1]], [rows[2], dict(event='invalid', occurrence=99)],
                [dict(rows[2], occurrence=True)]):
        with pytest.raises(ValueError):
            advance(did, 6, initial, bad, prior)
        assert prior == original
    assert advance(did, 6, initial, rows[2:], prior) == full(did, 6, initial, rows)


def test_dedicated_state_guards_survive_boundary():
    for did, prefix, bad in [
        (1027, [turn(), ultimate(2)], ultimate(3)),
        (1027, [turn(), support(2), support(3), support(4)], support(5)),
        (1025, [dict(event='confirmed_battle_start', occurrence=1)], dict(event='confirmed_battle_start', occurrence=2)),
        (1025, [attack(1, other=6)], attack(2))]:
        initial, _ = inputs(did, 6)
        prior = full(did, 6, initial, prefix)
        with pytest.raises(ValueError):
            advance(did, 6, initial, [bad], prior)
        with pytest.raises(ValueError):
            full(did, 6, initial, prefix + [bad])


@pytest.mark.parametrize('did', KINDS)
def test_cumulative_limits_and_work_count(did, monkeypatch):
    initial, _ = inputs(did, 6)
    def row(i):
        if did == 1027:
            return turn(i, i)
        return dict(event='confirmed_ally_water_damage' if did == 1025 else 'confirmed_action_start', occurrence=i)
    original = receipts._events
    calls = []
    def counted(events, **kw):
        calls.append(len(events))
        yield from original(events, **kw)
    monkeypatch.setattr(receipts, '_events', counted)
    monkeypatch.setattr(mechanics, '_events', counted)
    rows = [row(i) for i in range(1, 513)]
    prior = full(did, 6, initial, [])
    for e in rows[:64]:
        prior = advance(did, 6, initial, [e], prior)
    assert sum(calls) == 64
    calls.clear()
    for i in range(1, 65):
        reference = full(did, 6, initial, rows[:i])
    assert sum(calls) == 2080 and prior == reference
    with pytest.raises(ValueError, match='64'):
        advance(did, 6, initial, rows[64:65], prior)
    with team_replay_scope():
        prior = advance(did, 6, initial, rows[64:], prior)
        assert prior == full(did, 6, initial, rows)
        with pytest.raises(ValueError, match='512'):
            advance(did, 6, initial, [row(513)], prior)


def test_team_output_and_roster_ranking_equal_full_replay(monkeypatch):
    from test_team_sequence import MEMBERS
    members = MEMBERS + [dict(unit_id=4, doll_id=1032, rank=6)]
    es = [event(1, 'tololo_battle_start', unit_id=3), team_turn(2), regular(3, element='water'),
          event(4, 'tololo_water_stack', unit_id=3, trigger_hit=3), action(5), team_attack(6),
          team_support(7, 6), action(8, True), team_attack(9, buffs=2, element='physical')]
    for e in (daiyan_start(10, 3, 0), daiyan_stack(11, 'confirmed_action_start'),
              daiyan_attack(12, 6), daiyan_stack(13, 'confirmed_ultimate', skill_id=10320403), daiyan_attack(14, 6)):
        e['unit_id'] = 4
        if 'hit' in e:
            e['hit']['attacker_id'] = 4
        es.append(e)
    es += [team_turn(15, 2), regular(16), team_support(17, 16)]
    original = deepcopy(es)
    expected = team_run(es, members)
    d = scenario(6)
    d.update(turns=4, path_budget=12, path_strategy='adaptive', turn_boundary=deepcopy(BOUNDARY))
    ranking = search_roster(**d)
    assert ranking['ranked_teams'] == 1
    old_advance = team_sequence._advance_dedicated_receipts
    # Each previous state is a unique object owned by one replay. Retain its
    # raw prefix separately, not reconstructed from lossy receipt fields.
    histories = {}
    def replay(**kw):
        previous = kw.pop('previous')
        prefix = histories.get(id(previous), (None, []))[1]
        assert len(prefix) == len(previous['events'])
        stream = prefix + kw['state']['events']
        actual = old_advance(previous=previous, **kw)
        output = mechanics.resolve_doll_mechanics(**dict(kw, state=dict(kw['state'], events=stream)))['result']
        assert actual == output
        histories[id(output)] = (output, stream)
        return output
    monkeypatch.setattr(team_sequence, '_advance_dedicated_receipts', replay)
    assert team_run(es, members) == expected and es == original
    assert search_roster(**d) == ranking
