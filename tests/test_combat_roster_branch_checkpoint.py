"""Experimental prefix forks retain exact results, validation and isolation."""
from copy import deepcopy
from decimal import localcontext
import ast
import inspect

import pytest

from gfl2tool.services.doll_combat import team_sequence
from gfl2tool.services.doll_combat.team_replay_memo import TeamReplayMemo
from gfl2tool.services.doll_combat.roster_search import _evaluate_paths
from gfl2tool.services.combat_replay_limits import replay_event_limit
from gfl2tool.services.doll_combat.roster_templates import search_reviewed_account_roster
from test_combat_roster_replay_memo import scenario
from test_combat_roster_cycles import cycle_data
from test_combat_roster_adaptive import large_data
from test_combat_roster_replay_capacity import BOUNDARY
from test_combat_roster_acid_resources import configured
from test_team_sequence import turn, regular, MEMBERS

EXEC = team_sequence.replay_team_sequence


def base(members=MEMBERS[:2]):
    return dict(revision='1216453', members=deepcopy(members), model=team_sequence.SEQUENCE_MODEL, tololo_initial=[])


def test_sibling_paths_and_failed_suffix_leave_checkpoint_intact():
    kw = base()
    events = [turn()] + [regular(i) for i in range(2, 22)]
    original = deepcopy(events)
    memo = TeamReplayMemo(max_branches=4)
    first = memo.replay(EXEC, kw, events)
    assert memo.branch_stores == 1
    first['trace'].clear()
    # Two siblings share the same validated prefix, not the sibling state.
    a = events + [regular(22)]
    b = events + [regular(23), regular(24)]
    broken = events + [dict(event='unreviewed', occurrence=22)]
    old = memo.branch_stores
    with pytest.raises(ValueError):
        memo.replay(EXEC, kw, broken)
    assert memo.branch_stores == old
    for stream in (a, b):
        assert memo.replay(EXEC, kw, stream) == EXEC(**kw, events=stream)
    assert memo.branch_hits == 2 and memo.branch_saved_events == 42
    assert events == original and replay_event_limit() == 64


@pytest.mark.parametrize('large', [False, True])
def test_search_preserves_damage_order_and_blocked_paths(large):
    data = large_data() if large else cycle_data()
    if large:
        data.update(turns=4, turn_boundary=deepcopy(BOUNDARY))
    s = scenario(data, data['pool'] if large else [1021, 1024])
    original = deepcopy(s)
    ordinary = _evaluate_paths(s, 8, 'adaptive')
    forked = _evaluate_paths(s, 8, 'adaptive', _reuse_branches=True)
    plain, branch = ordinary.pop('replay_cache'), forked.pop('replay_cache')
    assert ordinary == forked and s == original
    assert not plain['branch_hits'] and branch['branch_hits'] > 0
    assert branch['branch_avoided_events'] > 0
    assert branch['peak_branch_estimated_bytes'] <= 8 * 1024 * 1024


def test_acid_account_full_turn_forks():
    b, s, d = configured()
    d.update(team_size=3, turns=4, path_strategy='adaptive', turn_boundary=deepcopy(BOUNDARY))
    row = search_reviewed_account_roster(b, **d, panel_session=s)['results'][0]
    kw = base(row['members'])
    events = row['best_replay_events']
    memo = TeamReplayMemo(max_branches=4)
    for t in row['best_turns']:
        stream = events[:t['event_count']]
        assert memo.replay(EXEC, kw, stream) == EXEC(**kw, events=stream)
    assert memo.branch_hits == 3 and memo.branch_saved_events == 222


def test_limits_and_future_dependent_stream_fallback():
    kw = base()
    events = [turn()] + [regular(i) for i in range(2, 20)]
    memo = TeamReplayMemo(max_branches=1)
    memo.replay(EXEC, kw, events)
    before = memo.branch_stores
    with pytest.raises(ValueError):
        memo.replay(EXEC, kw, events + [dict(event='mirage_observed', occurrence=20, unit_id=1, observation={})])
    with pytest.raises(ValueError):
        memo.replay(EXEC, kw, events + [regular(19)])
    with pytest.raises(ValueError, match='512'):
        memo.replay(EXEC, kw, [turn()] + [regular(i) for i in range(2, 514)])
    assert memo.branch_stores == before and memo.branch_hits == 0
    memo.replay(EXEC, kw, events + [regular(20)])
    assert len(memo.branches) == 1 and memo.branch_hits == 1
    tiny = TeamReplayMemo(max_branches=4, max_branch_bytes=1)
    tiny.replay(EXEC, kw, events)
    assert not tiny.branches and tiny.peak_branch_bytes == 0


def test_dedicated_ledgers_across_turn_fork():
    from test_team_sequence import event, action, attack, support, INITIAL
    from test_combat_roster_dedicated_checkpoint import daiyan_start, daiyan_stack, daiyan_attack
    members = MEMBERS + [dict(unit_id=4, doll_id=1032, rank=6)]
    kw = dict(base(members), tololo_initial=deepcopy(INITIAL))
    es = [event(1, 'tololo_battle_start', unit_id=3), turn(2), regular(3, element='water'),
          event(4, 'tololo_water_stack', unit_id=3, trigger_hit=3), action(5), attack(6),
          support(7, 6), action(8, True), attack(9, buffs=2, element='physical')]
    for e in (daiyan_start(10, 3, 0), daiyan_stack(11, 'confirmed_action_start'),
              daiyan_attack(12, 6), daiyan_stack(13, 'confirmed_ultimate', skill_id=10320403), daiyan_attack(14, 6)):
        e['unit_id'] = 4
        if 'hit' in e:
            e['hit']['attacker_id'] = 4
        es.append(e)
    memo = TeamReplayMemo(max_branches=4)
    for stream in (es, es + [turn(15, 2), regular(16), support(17, 16)]):
        assert memo.replay(EXEC, kw, stream) == EXEC(**kw, events=stream)
    assert memo.branch_hits == 1 and memo.branch_saved_events == 14


def test_context_and_roster_change_do_not_resume():
    kw = base()
    events = [turn()] + [regular(i) for i in range(2, 20)]
    memo = TeamReplayMemo(max_branches=4)
    memo.replay(EXEC, kw, events)
    with localcontext() as ctx:
        ctx.prec += 2
        stream = events + [regular(20)]
        assert memo.replay(EXEC, kw, stream) == EXEC(**kw, events=stream)
    different = deepcopy(kw)
    different['members'][1]['rank'] = 1
    stream = events + [regular(21)]
    assert memo.replay(EXEC, different, stream) == EXEC(**different, events=stream)
    assert memo.branch_hits == 0


def test_checkpoint_schema_covers_initial_state_and_matches_restore():
    """New top-level mutable state must be added to both checkpoint sites."""
    fn = ast.parse(inspect.getsource(team_sequence._replay_team_sequence)).body[0]
    initial = set()
    for node in fn.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'start' for t in node.targets):
            break
        if isinstance(node, ast.Assign):
            for target in node.targets:
                initial.update(n.id for n in ast.walk(target) if isinstance(n, ast.Name))
    initial -= {'external_water', 'initial_buff_replay', 'grades', '_'}
    restore = next(n for n in ast.walk(fn) if isinstance(n, ast.Assign) and isinstance(n.value, ast.Call)
                   and isinstance(n.value.func, ast.Name) and n.value.func.id in ('deepcopy', 'clone_checkpoint')
                   and isinstance(n.targets[0], ast.Tuple))
    capture = next(n for n in ast.walk(fn) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == '_capture')
    assert [n.id for n in restore.targets[0].elts] == [n.id for n in capture.args[0].args[0].elts]
    assert {n.id for n in restore.targets[0].elts} == initial
