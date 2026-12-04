"""Append-only buff checkpoints preserve full replay receipts and validation."""
from copy import deepcopy

import pytest

from gfl2tool.services.combat_replay_limits import team_replay_scope
from gfl2tool.services.doll_combat import active_buffs as buffs
from gfl2tool.services.doll_combat import team_sequence as sequence
from test_active_buffs import observe, REV
from test_team_sequence import buff, regular, support, turn, run as team_run
from test_combat_buff_chains import phaetusa_seed, chain

MEMBERS = [dict(unit_id=1, doll_id=1041, rank=0), dict(unit_id=2, doll_id=1060, rank=0)]
MODEL = 'assume_additive'


def grant(n=1, **changes):
    return observe(10410701, 10410701, 1, 201103, n=n, recipient=7) | dict(source_unit_id=1) | changes


def tick(n, **changes):
    return dict(event='confirmed_duration_tick', occurrence=n, recipient_id=7, buff_id=201103) | changes


def full(events, model=MODEL, members=MEMBERS):
    return buffs.replay_team_buffs(revision=REV, members=members, summation_model=model, events=events)


def cursor(model=MODEL, members=MEMBERS):
    return buffs._TeamBuffCheckpoint(REV, members, model)


@pytest.mark.parametrize('model', ['assume_additive', 'separate'])
def test_each_prefix_matches_full(model):
    events = [grant(), tick(3, event='observe_stack_delta', stacks_before=1, delta=1),
              grant(5, event='observe_refresh', observed_stacks=1, remaining_confirmed_ticks=3),
              dict(event='confirmed_duration_batch', occurrence=7,
                   buffs=[dict(recipient_id=7, buff_id=201103, remaining_before=3, elapsed=2)]),
              tick(8), grant(11, remaining_confirmed_ticks=None), tick(13, event='observe_remove')]
    original = deepcopy(events)
    cp = cursor(model)
    prior = cp.advance([])
    for i, row in enumerate(events, 1):
        saved = deepcopy(prior)
        result = cp.advance([row])
        assert result == full(events[:i], model)
        assert prior == saved
        prior = result
    assert events == original


def test_failed_suffix_is_transactional():
    cp = cursor()
    initial = cp.advance([grant()])
    saved = deepcopy(initial)
    with pytest.raises(ValueError):
        cp.advance([tick(2), tick(3, buff_id=123)])
    assert cp.advance([]) == saved == initial
    assert cp.advance([tick(2), tick(3)]) == full([grant(), tick(2), tick(3)])


def test_batch_order_and_total_limit():
    cp = cursor()
    events = [grant()] + [grant(i, event='observe_refresh') for i in range(2, 65)]
    cp.advance(events)
    with pytest.raises(ValueError, match='64'):
        cp.advance([grant(65, event='observe_refresh')])
    with team_replay_scope():
        with pytest.raises(ValueError, match='번호'):
            cp.advance([grant(64, event='observe_refresh')])
        more = [grant(i, event='observe_refresh') for i in range(65, 513)]
        assert cp.advance(more) == full(events + more)
        with pytest.raises(ValueError, match='512'):
            cp.advance([grant(513, event='observe_refresh')])


def test_chain_generation_and_duplicate_guards_survive_checkpoint():
    cp = cursor()
    first = dict(phaetusa_seed(0) | dict(unit_id=2), occurrence=2)
    second = dict(chain(10600801, unit=2), occurrence=4, source_grant_occurrence=2)
    assert cp.advance([first]) == full([first])
    with pytest.raises(ValueError, match='발생 번호'):
        cp.advance([dict(second, source_grant_occurrence=1)])
    assert cp.advance([second]) == full([first, second])
    remove = dict(event='observe_remove', occurrence=5, recipient_id=1, buff_id=106008014)
    assert cp.advance([remove]) == full([first, second, remove])
    with pytest.raises(ValueError, match='중복'):
        cp.advance([dict(second, occurrence=6)])
    with pytest.raises(ValueError, match='중복'):
        cp.advance([dict(first, occurrence=7)])


def test_independent_cursors_do_not_share_state():
    a, b = cursor(), cursor()
    a.advance([grant()])
    assert b.advance([]) == full([])
    b.advance([grant(2, remaining_confirmed_ticks=1)])
    assert a.advance([tick(3)]) == full([grant(), tick(3)])
    assert b.advance([tick(3)]) == full([grant(2, remaining_confirmed_ticks=1), tick(3)])


def test_processed_event_count(monkeypatch):
    original = buffs._events
    calls = []

    def counted(events):
        calls.append(len(events))
        yield from original(events)

    monkeypatch.setattr(buffs, '_events', counted)
    events = [grant()] + [grant(i, event='observe_refresh') for i in range(2, 61)]
    cp = cursor()
    for row in events:
        result = cp.advance([row])
    assert sum(calls) == 60
    calls.clear()
    for i in range(1, len(events) + 1):
        old = full(events[:i])
    assert sum(calls) == 1830
    assert old == result


def test_team_sequence_matches_full_replay(monkeypatch):
    es = [turn(), regular(2), buff(3, 2), support(4, 2),
          tick(5, recipient_id=2), regular(6), support(7, 6),
          tick(8, recipient_id=2), regular(9), support(10, 9)]
    expected = team_run(es)

    class FullReplay:
        def __init__(self, revision, members, model):
            self.revision, self.members, self.model = revision, members, model
            self.events = []

        def advance(self, events):
            self.events.extend(events)
            return buffs.replay_team_buffs(revision=self.revision, members=self.members,
                                           summation_model=self.model, events=self.events)

    monkeypatch.setattr(sequence, '_TeamBuffCheckpoint', FullReplay)
    assert team_run(es) == expected


def test_variant_duplicate_across_batches():
    from test_combat_variant_buffs import GRANTS, setup
    did, rank, *_ = GRANTS[0]
    _, row = setup(*GRANTS[0])
    members = [dict(unit_id=1, doll_id=did, rank=rank)]
    cp = cursor(members=members)
    assert cp.advance([row]) == full([row], members=members)
    with pytest.raises(ValueError, match='중복'):
        cp.advance([dict(row, occurrence=row['occurrence'] + 1)])
    assert cp.advance([]) == full([row], members=members)


def test_chain_effect_sequence_advances_only_suffix(monkeypatch):
    from test_combat_buff_chain_effects import example, effect, numbered
    from test_combat_buff_chain_bridges import run
    did, rank, bid, cmd, path = example(24)
    members = [dict(unit_id=1, doll_id=did, rank=rank)]
    first = effect(bid, cmd)
    second = dict(first, source_recipient_id=2)
    events = numbered(turn(), *path, first, dict(path[0], recipient_id=2), second)
    original = sequence._TeamBuffCheckpoint.advance
    calls = []

    def counted(self, rows):
        calls.append(len(rows))
        return original(self, rows)

    monkeypatch.setattr(sequence._TeamBuffCheckpoint, 'advance', counted)
    result = run(events, members)
    assert calls == [0, 2, 2]
    assert result['trace'][2]['chain_effect_reference']['source_grant_occurrence'] == 2
    assert result['trace'][4]['chain_effect_reference']['source_grant_occurrence'] == 4
