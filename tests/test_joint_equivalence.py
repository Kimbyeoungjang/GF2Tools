"""RC44: score-safe compaction of equivalent *free* physical UIDs only."""
from __future__ import annotations

from copy import deepcopy
from decimal import Decimal
from random import Random

import pytest

from gfl2tool.services.joint_part_audit import compare_joint_parts
from gfl2tool.services.part_allocation import ATTACK_ESTIMATE, CRIT_EXPECTATION
from test_joint_part_quality import _tiny_case

ORDER = [(1, 60), (2, 60)]


def _run_both(payload, account, objective, **kwargs):
    options = dict(objective=objective, max_uids=30, max_assignments=100_000, **kwargs)
    before = deepcopy(account)
    baseline = compare_joint_parts(payload, account, ORDER, compact_equivalent_free=False, **options)
    reduced = compare_joint_parts(payload, account, ORDER, compact_equivalent_free=True, **options)
    assert account == before, 'read-only diagnostics must not change imported records'
    assert baseline['status'] == reduced['status'] == 'exact'
    for field in ('team_total', 'priority_total', 'greedy_total',
                  'team_scores', 'priority_scores', 'greedy_scores',
                  'team_uids', 'priority_uids', 'greedy_uids',
                  'greedy_matches_priority_scores'):
        assert baseline[field] == reduced[field], field
    assert reduced['evaluated_assignments'] <= baseline['evaluated_assignments']
    return baseline, reduced


def test_hundreds_identical_parts_can_be_certified_without_false_budget_skip():
    payload, account, part = _tiny_case(old_a=(0, 0), old_b=(0, 0))
    for n in range(400):
        account['attachments_by_uid'][f'free{n:04d}'] = part(40, 0)
    assert compare_joint_parts(payload, account, ORDER)['status'] == 'exact'
    compacted = compare_joint_parts(payload, account, ORDER)
    assert compacted['original_free_candidates'] == 400
    assert compacted['considered_free_candidates'] == 2
    assert compacted['equivalent_free_uids_pruned'] == 398
    assert compacted['team_total'] == Decimal(1300 + 80)
    assert set(sum(compacted['team_uids'], [])) == {'free0000', 'free0001'}
    assert compare_joint_parts(payload, account, ORDER, compact_equivalent_free=False)['status'] == 'skipped'


@pytest.mark.parametrize('objective', [1, ATTACK_ESTIMATE])
def test_random_equivalence_preserves_all_optimal_scores_and_tiebreaks(objective):
    rng = Random(4400 + objective)
    for _ in range(65):
        free = [(rng.randint(0, 35), rng.randint(0, 100)) for _ in range(rng.randint(1, 4))]
        free += [rng.choice(free) for _ in range(rng.randint(1, 6))]
        payload, account, _ = _tiny_case((rng.randrange(15), 0),
                                        (rng.randrange(15), 0), free=free)
        _run_both(payload, account, objective)


def test_different_effects_and_lock_state_are_not_mistaken_for_equivalents():
    payload, account, part = _tiny_case(free=[(10, 0)] * 4)
    account['attachments_by_uid']['effect'] = part(10, 0, effect=3)
    account['attachments_by_uid']['locked'] = part(10, 0, state=1)
    baseline, reduced = _run_both(payload, account, 1, include_locked=True)
    assert reduced['equivalent_free_uids_pruned'] == 2
    assert baseline['team_uids'] == reduced['team_uids']


def _pack(*opts):
    return sum((code * 256 + amount) << (16 * i)
               for i, (code, amount) in enumerate(opts))


def _manual_crit_score(account, uid, did):
    """Independent fixture decoder and *hypothetical* capped expectation."""
    raw = account['attachments_by_uid'][uid]['packed_stats']
    stats = {1: Decimal(0), 29: Decimal(0), 9: Decimal(0), 10: Decimal(0)}
    for i in range(4):
        word = (raw >> (16 * i)) & 0xffff
        code, amount = word >> 8, word & 255
        if word and code in stats:
            stats[code] += Decimal(amount) / (10 if code != 1 else 1)
    attack = (Decimal(200 if did == 1 else 1100) + stats[1]) * (1 + stats[29] / 100)
    crit_rate = min(Decimal(100), Decimal(10) + stats[9]) / 100
    return attack * (1 + crit_rate * ((Decimal(300) + stats[10]) / 100 - 1))


def test_capped_critical_score_matches_independent_bruteforce_and_compaction():
    payload, account, part = _tiny_case()
    for row in payload['doll_base_properties']:
        row['property_raw'].update({'9': 100, '10': 3000})
    parts = account['attachments_by_uid']
    for uid, options in {
        'rate1': ((9, 220),), 'rate2': ((9, 220),), 'rate3': ((9, 220),),
        'damage1': ((10, 240),), 'damage2': ((10, 240),), 'damage3': ((10, 240),),
        'attack': ((1, 40), (29, 80)),
    }.items():
        parts[uid] = part(0, 0)
        parts[uid]['packed_stats'] = _pack(*options)
    baseline, reduced = _run_both(payload, account, CRIT_EXPECTATION)
    choices = list(parts)
    possibilities = []
    initial = {did: _manual_crit_score(account, uid, did) for did, uid in ((1, 'a'), (2, 'b'))}
    for first in choices:
        if first not in ('a',) and parts[first]['weapon_uid'] != 0:
            continue
        s1 = _manual_crit_score(account, first, 1)
        if s1 < initial[1]:
            continue
        for second in choices:
            if second == first or (second != 'b' and second != 'a' and parts[second]['weapon_uid'] != 0):
                continue
            if second == 'a' and first == 'a':
                continue
            s2 = _manual_crit_score(account, second, 2)
            if s2 >= initial[2]:
                possibilities.append(((s1, s2), (first, second)))
    best_team = max(sum(v, Decimal(0)) for v, _ in possibilities)
    best_lex = max(v for v, _ in possibilities)
    assert reduced['team_total'] == best_team
    assert tuple(reduced['priority_scores']) == best_lex
    assert reduced['equivalent_free_uids_pruned'] == 2


def test_compaction_argument_validation_and_cancellation():
    payload, account, _ = _tiny_case(free=[(10, 0)] * 200)
    with pytest.raises(ValueError, match='동등 UID'):
        compare_joint_parts(payload, account, ORDER, compact_equivalent_free=1)
    polls = [0]
    def cancelled():
        polls[0] += 1
        return polls[0] > 3
    with pytest.raises(RuntimeError, match='계산 취소'):
        compare_joint_parts(payload, account, ORDER, should_cancel=cancelled)


def test_three_doll_release_and_equal_candidates_preserve_score_and_uid_order():
    # Three one-slot Dolls; an existing mounted UID is released by an earlier
    # member and may be reused later.  Free UID equivalence must not collapse
    # any of the installed originals.
    from test_part_allocation import fixture
    payload, account, part = fixture()
    account['attachments_by_uid'] = {
        'a': part(10, 0, 81), 'b': part(5, 0, 82), 'z': part(1, 0, 83),
        **{f'c{i}': part(30, 0) for i in range(7)},
    }
    order = [(1, 60), (2, 60), (3, 60)]
    base = compare_joint_parts(payload, account, order, objective=1,
                               max_uids=20, compact_equivalent_free=False)
    reduced = compare_joint_parts(payload, account, order, objective=1,
                                  max_uids=20, compact_equivalent_free=True)
    assert base['status'] == reduced['status'] == 'exact'
    assert reduced['equivalent_free_uids_pruned'] == 4
    for field in ('team_scores', 'priority_scores', 'priority_uids', 'team_uids'):
        assert base[field] == reduced[field]
    assert 'a' in set(account['attachments_by_uid'])


def test_critical_rate_is_clamped_at_100_percent_in_independent_score_check():
    payload, account, part = _tiny_case()
    for row in payload['doll_base_properties']:
        row['property_raw'].update({'9': 100, '10': 3000})
    account['attachments_by_uid']['critical'] = part(0, 0)
    account['attachments_by_uid']['critical']['packed_stats'] = _pack((9, 200))
    for n in range(4):
        account['attachments_by_uid'][f'damage{n}'] = part(0, 0)
        account['attachments_by_uid'][f'damage{n}']['packed_stats'] = _pack((10, 200))
    contexts = {1: {'additional_crit': 95}, 2: {'additional_crit': 95}}
    base, reduced = _run_both(payload, account, CRIT_EXPECTATION, contexts=contexts)
    assert reduced['equivalent_free_uids_pruned'] == 2
    # Both Dolls are already at 100% critical probability: increasing only
    # critical rate cannot change their provisional score.  A 20 percentage
    # point damage increase does, and the independent arithmetic is elementary.
    for did, score in zip((1, 2), reduced['team_scores']):
        assert score == Decimal(200 if did == 1 else 1100) * Decimal('3.2')
    assert base['team_scores'] == reduced['team_scores']
