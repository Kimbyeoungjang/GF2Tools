"""Lightweight checkpoint copies and sparse storage must preserve replay semantics."""
from copy import deepcopy
from decimal import Decimal
from fractions import Fraction

import pytest

from gfl2tool.services.doll_combat.branch_copy import clone_checkpoint
from gfl2tool.services.doll_combat.team_replay_memo import TeamReplayMemo, _branch_bytes
from test_combat_roster_branch_checkpoint import base, turn, regular, EXEC


def test_graph_alias_cycles_and_callback_replacement():
    child = {'numbers': [Decimal('1.00'), Fraction(2, 3)]}
    ring = []
    pair = (ring, child)
    ring.extend((pair, child))
    def callback():
        pass
    graph = {'left': child, 'right': child, 'pair': pair, 'callback': callback,
             'set': {(1, 2)}}
    copy = clone_checkpoint(graph, {id(callback): None})
    assert copy['callback'] is None
    assert copy['left'] is copy['right'] is copy['pair'][1]
    assert copy['pair'][0][0] is copy['pair']
    assert copy['pair'][0][1] is copy['left']
    copy['left']['numbers'].append(3)
    copy['set'].add((3, 4))
    assert child['numbers'] == [Decimal('1.00'), Fraction(2, 3)]
    assert graph['set'] == {(1, 2)}


def test_unknown_copy_protocol_and_alias_preserved():
    class Custom:
        def __deepcopy__(self, memo):
            out = Custom()
            memo[id(self)] = out
            out.marker = 'custom protocol'
            return out
    x = Custom()
    a, b = clone_checkpoint([x, x])
    assert a is b and a is not x and a.marker == 'custom protocol'


def test_sparse_capture_skips_nearby_prefix_and_retains_exact_results():
    kw = base()
    events = [turn()] + [regular(i) for i in range(2, 15)]
    dense = TeamReplayMemo(max_branches=4)
    sparse = TeamReplayMemo(max_branches=4, branch_stride=6)
    for n in range(14, 28):
        stream = events + [regular(i) for i in range(15, n+1)]
        expected = EXEC(**kw, events=stream)
        assert dense.replay(EXEC, kw, stream) == sparse.replay(EXEC, kw, stream) == expected
    assert dense.branch_stores == 14 and sparse.branch_stores == 3
    assert sparse.branch_hits == dense.branch_hits == 13
    assert 0 < sparse.branch_saved_events < dense.branch_saved_events
    assert sparse.peak_branch_bytes <= sparse.max_branch_bytes
    with pytest.raises(ValueError):
        sparse.replay(EXEC, kw, stream + [dict(event='unknown', occurrence=28)])
    assert sparse.branch_stores == 3
    sibling = events + [regular(30)]
    assert sparse.replay(EXEC, kw, sibling) == EXEC(**kw, events=sibling)


def test_iterative_size_counts_alias_once_and_handles_cycles():
    from sys import getsizeof
    obj = []
    child = {'value': 42}
    obj.extend((child, child, obj))
    assert _branch_bytes(obj) == sum(map(getsizeof, (obj, child, 'value', 42)))
    with pytest.raises(TypeError):
        _branch_bytes(object())


def test_checkpoint_clone_matches_standard_copy_on_real_ledgers():
    kw = base()
    memo = TeamReplayMemo(max_branches=4)
    stream = [turn()] + [regular(i) for i in range(2, 20)]
    memo.replay(EXEC, kw, stream)
    saved = next(iter(memo.branches.values()))[1]
    a, b = clone_checkpoint(saved), deepcopy(saved)
    # Compare complete resumed results, rather than comparing ledger identities.
    from gfl2tool.services.doll_combat.team_sequence import _replay_search_branch
    suffix = stream + [regular(20)]
    expected = EXEC(**kw, events=suffix)
    for state in (a, b, saved):
        assert _replay_search_branch(**kw, events=suffix, _branch=(len(stream), state)) == expected
