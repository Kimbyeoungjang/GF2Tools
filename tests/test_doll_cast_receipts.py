import pytest

from gfl2tool.services.combat_key_effects import REVISION
from gfl2tool.services.doll_combat.profile import doll_combat_catalog, doll_combat_profile, replay_doll_timeline
from gfl2tool.services.doll_combat.registry import BY_DOLL


def _cast(sid, occurrence=1, spent=0, cooldown=4):
    return dict(event='confirmed_skill_cast', skill_id=sid, occurrence=occurrence,
                spent_points=spent, cooldown_on_use=cooldown, other_requirements_confirmed=True)


def _reduce(sid, evidence, occurrence=1):
    return dict(event='confirmed_skill_reduction', skill_id=sid, cast_occurrence=occurrence, evidence=evidence)


def _replay(did, rank, sid, events, *, points=3, cap=6, initial=0, keys=()):
    return replay_doll_timeline(revision=REVISION, doll_id=did, rank=rank, key_ids=list(keys),
                               initial_points=points, point_cap=cap,
                               initial_cooldowns=[dict(skill_id=sid, remaining=initial)], events=events)


def test_base_properties_for_all_dolls():
    rows = doll_combat_catalog(revision=REVISION)['dolls']
    assert len(rows) == 67
    for row in rows:
        base = doll_combat_profile(revision=REVISION, doll_id=row['doll_id'], rank=0)['base_gauge']
        assert base['base_max_potential'] == 6 and base['base_start_potential'] == 3
        assert base['round_potential_field'] is None
    assert sum(r['skill_recast_rules'] for r in rows) == 7
    assert sum(bool(m.SKILL_RECAST_RULES) for m in BY_DOLL.values()) == 3


@pytest.mark.parametrize('did,rank,sid,evidence,cooldown,remaining,bonus', [
    (1021,0,10210701,0,3,3,0),
    (1021,0,10210701,1,3,2,0),
    (1021,0,10210701,3,3,0,0),
    (1021,6,10210702,8,3,0,0),
    (1025,0,10250401,2,4,4,0),
    (1025,0,10250401,3,4,2,150),
    (1025,6,10250403,3,4,1,300),
    (1026,6,10260703,True,3,2,0),
    (1026,6,10260703,False,3,3,0),
])
def test_cooldown_receipt_condition_and_clamp(did, rank, sid, evidence, cooldown, remaining, bonus):
    out = _replay(did, rank, sid, [_cast(sid, cooldown=cooldown), _reduce(sid, evidence)])
    assert out['remaining_points'] == 3
    assert out['cooldowns'] == [dict(skill_id=sid, remaining=remaining)]
    assert out['events'][1]['skill_receipt']['conditional_damage_bonus_permille'] == bonus
    assert out['events'][1]['cooldown_before'] == cooldown


def test_every_recast_rule_rank_bound():
    seen = set()
    for did, module in BY_DOLL.items():
        if not did or not module.SKILL_RECAST_RULES:
            continue
        for rank in range(7):
            for s in doll_combat_profile(revision=REVISION, doll_id=did, rank=rank)['skills']:
                r = s['skill_recast_rule']
                if not r:
                    continue
                sid = s['skill_id']
                seen.add((did, sid))
                evidence = True if r['mode'] == 'target_defense_debuff' else 3
                out = _replay(did, rank, sid, [_cast(sid), _reduce(sid, evidence)])
                assert out['events'][1]['skill_receipt']['rule'] == r
    assert seen == {(did, sid) for did, m in BY_DOLL.items() for sid in m.SKILL_RECAST_RULES}


def test_cast_cannot_repeat_before_ready():
    sid = 10250401
    with pytest.raises(ValueError, match='쿨타임 중'):
        _replay(1025,0,sid,[_cast(sid),_reduce(sid,3),_cast(sid,2)])
    out = _replay(1025,0,sid,[_cast(sid),_reduce(sid,3),dict(event='confirmed_cooldown_elapsed',skill_id=sid,units=2),_cast(sid,2)])
    assert out['cooldowns'][0]['remaining']==4


def test_cast_with_full_spend_returns_exact_term():
    sid=10650401
    out=_replay(1065,0,sid,[_cast(sid,spent=6,cooldown=0)],points=6)
    assert out['remaining_points']==0
    assert out['events'][0]['skill_receipt']['damage_term']['raw_coefficient']==1800
    assert out['events'][0]['skill_receipt']['damage_term']['stability_damage']==6
    for spent in (0,5,7):
        with pytest.raises(ValueError):
            _replay(1065,0,sid,[_cast(sid,spent=spent,cooldown=0)],points=6)


def test_external_gain_cast_and_key_cooldown_same_state():
    sid=10240401
    events=[_cast(sid,spent=0,cooldown=3),dict(event='confirmed_skill_gain',skill_id=sid,occurrence=2,recipient_count=4),dict(event='key_cooldown',skill_id=sid,key_id=921024,occurrence=1)]
    r=_replay(1024,0,sid,events,keys=(921024,))
    assert r['remaining_points']==6 and r['wasted_gain']==1
    assert r['cooldowns'][0]['remaining']==1


@pytest.mark.parametrize('events', [
    [_reduce(10250401,3)],
    [_cast(10250401),_reduce(10250401,3),_reduce(10250401,3)],
    [_cast(10250401),_reduce(10250401,3,2)],
    [_cast(10250401),_reduce(10250402,3)],
    [_cast(10250401),_reduce(10250401,True)],
    [_cast(10250401),_reduce(10250401,-1)],
    [_cast(10250401),_reduce(10250401,65)],
    [_cast(10250401,spent=4)],
    [_cast(10250401,spent=True)],
    [_cast(10250401,cooldown=-1)],
    [dict(_cast(10250401),other_requirements_confirmed=False)],
    [dict(event='confirmed_cast',skill_id=10250401,spent_points=0,cooldown_on_use=4,spend_all=False)],
    [_cast(10250402)],
    [_cast(10210701)],
])
def test_bad_cast_receipts_rejected(events):
    with pytest.raises(ValueError):
        _replay(1025,0,10250401,events)


def test_missing_initial_cooldown_and_nonzero_initial_rejected():
    sid=10250401
    with pytest.raises(ValueError, match='초기 쿨타임'):
        replay_doll_timeline(revision=REVISION,doll_id=1025,rank=0,key_ids=[],initial_points=3,point_cap=6,initial_cooldowns=[],events=[_cast(sid)])
    with pytest.raises(ValueError, match='쿨타임 중'):
        _replay(1025,0,sid,[_cast(sid)],initial=1)


@pytest.mark.parametrize('rank,sid,stacks,first,second', [
    (0,10520501,[None,None],800,[600,600]),
    (6,10520502,[0,1,2],1000,[600,650,700]),
    (6,10520502,[2,0],1000,[700,600]),
])
def test_klukai_components(rank,sid,stacks,first,second):
    from gfl2tool.services.doll_combat.profile import resolve_doll_skill_components
    r=resolve_doll_skill_components(revision=REVISION,doll_id=1052,rank=rank,skill_id=sid,second_target_stacks=stacks)
    assert r['first_component']['raw_coefficient']==first
    assert [x['raw_coefficient'] for x in r['second_components']]==second
    assert [x['target_index'] for x in r['second_components']]==list(range(1,len(stacks)+1))
    assert next(s for s in doll_combat_profile(revision=REVISION,doll_id=1052,rank=rank)['skills'] if s['skill_id']==sid)['skill_components']==r['rule']
    out=_replay(1052,rank,sid,[_cast(sid)])
    assert out['events'][0]['skill_receipt']['skill_components']==r['rule']


@pytest.mark.parametrize('rank,sid,stacks', [(0,10520501,[0]),(6,10520502,[None]),(6,10520502,[True]),(6,10520502,[-1]),(6,10520502,[65]),(6,10520502,[]),(0,10520502,[1])])
def test_klukai_components_fail_closed(rank,sid,stacks):
    from gfl2tool.services.doll_combat.profile import resolve_doll_skill_components
    with pytest.raises(ValueError):
        resolve_doll_skill_components(revision=REVISION,doll_id=1052,rank=rank,skill_id=sid,second_target_stacks=stacks)
