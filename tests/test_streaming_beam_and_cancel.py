"""RC40: streaming beam is equivalent to the old unbounded materialization."""
from __future__ import annotations

import ast
import random
from decimal import Decimal
from pathlib import Path

import pytest

from gfl2tool.services.part_allocation import CRIT_BEAM_WIDTH, _beam_critical_states


def _reference(states, choices, old_uid, remaining, score):
    candidates = {}
    for accum, changes, ids in states:
        for vector, cid in choices:
            total = tuple(a + b for a, b in zip(accum, vector))
            item = (total, changes + (cid != old_uid), ids + (cid,))
            if total not in candidates or item[1:] < candidates[total][1:]:
                candidates[total] = item
    return sorted(candidates.values(), key=lambda s: (
        -score(tuple(a + b for a, b in zip(s[0], remaining))), s[1], s[2],
    ))[:CRIT_BEAM_WIDTH]


@pytest.mark.parametrize('seed', range(30))
def test_streaming_beam_matches_full_materialization_across_ties(seed):
    rng = random.Random(seed + 4000)
    zero = Decimal(0)
    states = [(
        tuple(Decimal(rng.randrange(5)) for _ in range(4)),
        rng.randrange(4), (f'old{index:03}',),
    ) for index in range(rng.randrange(1, 75))]
    choices = [(
        tuple(Decimal(rng.randrange(12)) for _ in range(4)),
        f'part{index:03}',
    ) for index in range(rng.randrange(1, 100))]
    choices.insert(0, (tuple([zero] * 4), 'original'))
    remaining = tuple(Decimal(rng.randrange(9)) for _ in range(4))
    def score(v):
        a, b, c, d = v
        return (a + 100) * (1 + b / 100) * (1 + c * d / 1000)
    actual = _beam_critical_states(states, choices, 'original', remaining, score)
    assert actual == _reference(states, choices, 'original', remaining, score)
    assert len(actual) <= CRIT_BEAM_WIDTH


def test_streaming_beam_cancelled_mid_expansion():
    states = [((Decimal(0),) * 4, 0, ())] * 64
    choices = [((Decimal(i),) * 4, f'part{i}') for i in range(300)]
    calls = 0
    def should_cancel():
        nonlocal calls
        calls += 1
        return calls >= 10
    with pytest.raises(RuntimeError, match='계산 취소'):
        _beam_critical_states(states, choices, 'original', (Decimal(0),) * 4,
                              lambda v: v[0], should_cancel)
    assert calls == 10


def test_integrated_gui_has_explicit_cancel_and_rejects_late_result():
    path = Path(__file__).resolve().parents[1] / 'src/gfl2tool/qtui/dialogs/integrated_formation.py'
    tree = ast.parse(path.read_text(encoding='utf-8'))
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef)
               and n.name == 'IntegratedFormationDialog')
    methods = {node.name: node for node in cls.body if isinstance(node, ast.FunctionDef)}
    assert {'cancel_active_job', 'cancel_calculation', '_ready', '_failed', '_finished'} <= methods.keys()
    assert any(isinstance(node, ast.If) and 'cancel_requested' in ast.unparse(node.test)
               for node in ast.walk(methods['_ready']))
    assert any(isinstance(node, ast.Call) and getattr(node.func, 'attr', None) == 'cancel_active_job'
               for node in ast.walk(methods['cancel_calculation']))


def test_benchmark_is_deterministic_and_synthetic_only():
    path = Path(__file__).resolve().parents[1] / 'tools' / 'benchmark_allocation_repeated.py'
    source = path.read_text(encoding='utf-8')
    assert 'from benchmark_allocation_baseline import scenario, profile' in source
    assert 'synthetic_only' in source
    ast.parse(source)
