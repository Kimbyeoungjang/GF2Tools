import pytest

from gfl2tool.services.combat_key_effects import REVISION
from gfl2tool.services.doll_combat.profile import doll_combat_catalog, doll_combat_profile, replay_doll_timeline
from gfl2tool.services.doll_combat.registry import BY_DOLL


def cast(sid, occurrence=1, cooldown=3):
    return dict(event='confirmed_skill_cast', skill_id=sid, occurrence=occurrence, spent_points=0,
                cooldown_on_use=cooldown, other_requirements_confirmed=True)


def outcome(sid, evidence=True, occurrence=1):
    return dict(event='confirmed_skill_outcome', skill_id=sid, cast_occurrence=occurrence, evidence=evidence)


def gain(sid, occurrence=1, **fields):
    return dict(event='confirmed_skill_cast_gain', skill_id=sid, cast_occurrence=occurrence, **fields)


def replay(did, rank, sid, events, targets=(), points=3, keys=()):
    return replay_doll_timeline(revision=REVISION, doll_id=did, rank=rank, key_ids=list(keys),
                                initial_points=points, point_cap=6,
                                initial_cooldowns=[dict(skill_id=sid, remaining=0), *[dict(skill_id=t, remaining=cd) for t, cd in targets]],
                                events=events)


def test_all_rank_outcome_rules():
    assert sum(r['skill_outcome_rules'] for r in doll_combat_catalog(revision=REVISION)['dolls']) == 7
    seen = set()
    count = 0
    for did, module in BY_DOLL.items():
        if not getattr(module, 'SKILL_OUTCOMES', {}):
            continue
        for rank in range(7):
            for skill in doll_combat_profile(revision=REVISION, doll_id=did, rank=rank)['skills']:
                rule = skill['skill_outcome_rule']
                if not rule:
                    continue
                sid = skill['skill_id']
                seen.add(sid)
                count += 1
                targets = [(t, 4) for t in rule['target_skill_ids']]
                out = replay(did, rank, sid, [cast(sid), outcome(sid)], targets)
                assert out['remaining_points'] == 3 + rule['nominal_gain']
                expected = 0 if rule['operation'] == 'reset' else 4-rule['reduction']
                assert all(r['remaining'] == expected for r in out['cooldowns'] if r['skill_id'] != sid)
                assert out['events'][1]['skill_receipt']['rule'] == rule
    assert count == 22 and len(seen) == 7


@pytest.mark.parametrize('evidence,points,cd,expected,wasted,remaining', [
    (True, 5, 4, 6, 1, 3), (True, 6, 0, 6, 2, 0), (False, 5, 4, 5, 0, 4),
    (True, 0, 1, 2, 0, 0),
])
def test_klukai_kill_combined_receipt(evidence, points, cd, expected, wasted, remaining):
    out = replay(1052, 6, 10520502, [cast(10520502), outcome(10520502, evidence)], [(10520403, cd)], points)
    assert out['remaining_points'] == expected and out['wasted_gain'] == wasted
    assert out['cooldowns'][0]['remaining'] == remaining
    assert out['events'][1]['nominal_gain'] == (2 if evidence else 0)
    assert len(out['events'][1]['cooldown_changes']) == int(evidence)


def test_tololo_own_reduction_and_kill_reward_separate():
    sid = 10250403
    out = replay(1025, 6, sid, [cast(sid, cooldown=4), dict(event='confirmed_skill_reduction', skill_id=sid, cast_occurrence=1, evidence=3), outcome(sid)])
    assert out['remaining_points'] == 4
    assert out['cooldowns'][0]['remaining'] == 1
    assert out['events'][1]['skill_receipt']['conditional_damage_bonus_permille'] == 300


def test_balthilde_requires_both_targets():
    sid = 10610402
    out = replay(1061, 6, sid, [cast(sid), outcome(sid)], [(10610503, 4), (10610703, 2)])
    assert [r['remaining'] for r in out['cooldowns']] == [3, 0, 0]
    with pytest.raises(ValueError, match='대상 쿨타임'):
        replay(1061, 6, sid, [cast(sid), outcome(sid)], [(10610503, 4)])


@pytest.mark.parametrize('events', [
    [outcome(10520502)],
    [cast(10520502), outcome(10520502), outcome(10520502)],
    [cast(10520502), outcome(10520502, occurrence=2)],
    [cast(10520502), outcome(10520501)],
    [cast(10520502), outcome(10520502, 1)],
    [cast(10520502), dict(event='confirmed_cooldown_elapsed', skill_id=10520502, units=1), outcome(10520502)],
    [cast(10520502), dict(event='confirmed_outcome', gain=2, cooldown_changes=[])],
])
def test_bad_outcomes(events):
    with pytest.raises(ValueError):
        replay(1052, 6, 10520502, events, [(10520403, 4)])


def test_rank_bound_target_not_guessed():
    with pytest.raises(ValueError):
        replay(1052, 6, 10520502, [cast(10520502), outcome(10520502)], [(10520401, 4)])
    with pytest.raises(ValueError):
        replay(1048, 0, 10480701, [cast(10480701), outcome(10480701, False)], [(10480401, 4)])


@pytest.mark.parametrize('count,expected,waste', [(0, 3, 0), (1, 4, 0), (4, 6, 1), (64, 6, 61)])
def test_cast_linked_cheeta_gain(count, expected, waste):
    sid = 10240401
    out = replay(1024, 0, sid, [cast(sid), gain(sid, recipient_count=count)])
    assert out['remaining_points'] == expected and out['wasted_gain'] == waste
    assert out['events'][1]['skill_receipt']['recipient_count'] == count


def test_all_existing_gain_rules_linked_to_cast():
    seen = set()
    for did, module in BY_DOLL.items():
        if not module.SKILL_GAINS:
            continue
        for rank in range(7):
            for skill in doll_combat_profile(revision=REVISION, doll_id=did, rank=rank)['skills']:
                rule = skill['skill_gain_rule']
                if not rule:
                    continue
                sid = skill['skill_id']
                seen.add(sid)
                kwargs = {} if rule['mode'] == 'fixed' else {'recipient_count': 2}
                expected = rule['points'] * (1 if not kwargs else 2)
                out = replay(did, rank, sid, [cast(sid), gain(sid, **kwargs)], points=0)
                assert out['remaining_points'] == min(6, expected)
                assert out['wasted_gain'] == max(0, expected-6)
    assert len(seen) == 38


@pytest.mark.parametrize('events', [
    [gain(10240401, recipient_count=2)],
    [cast(10240401), gain(10240401, recipient_count=2), gain(10240401, recipient_count=2)],
    [cast(10240401), gain(10240401, occurrence=2, recipient_count=2)],
    [cast(10240401), gain(10240401, recipient_count=True)],
    [cast(10240401), gain(10240401, recipient_count=65)],
    [cast(10240401), gain(10240401)],
    [cast(10240401), gain(10240401, recipient_count=2), dict(event='confirmed_skill_gain', skill_id=10240401, occurrence=2, recipient_count=2)],
    [cast(10240401), dict(event='confirmed_skill_gain', skill_id=10240401, occurrence=2, recipient_count=2), gain(10240401, recipient_count=2)],
])
def test_bad_linked_gain(events):
    with pytest.raises(ValueError):
        replay(1024, 0, 10240401, events)


def test_distinct_casts_each_can_gain():
    sid = 10240401
    out = replay(1024, 0, sid, [cast(sid, cooldown=0), gain(sid, recipient_count=1), cast(sid, 2, cooldown=0), gain(sid, 2, recipient_count=1)], points=0)
    assert out['remaining_points'] == 2
