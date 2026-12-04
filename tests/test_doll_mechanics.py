from copy import deepcopy
from decimal import Decimal
import pytest

from gfl2tool.services.doll_combat.mechanics import resolve_doll_mechanics
from gfl2tool.services.doll_combat.profile import doll_combat_profile, doll_combat_catalog, replay_doll_timeline
from gfl2tool.services.doll_combat.damage import compare_doll_skill_damage

REV = '1216453'


def run(did, rank, mechanic, state):
    return resolve_doll_mechanics(revision=REV, doll_id=did, rank=rank, mechanic=mechanic, state=state)['result']


def hit(**changes):
    return dict(target_defense=0, weakness_count=0, cover_multiplier=1,
                effects=dict(attack_buff_percent=0, crit_rate_bonus_pp=0, crit_damage_bonus_pp=0, damage_bonus_percent=0, fixed_damage=0) | changes)


@pytest.mark.parametrize('rate, expected', [(0, 6000), (50, 9075), (100, 11400), (120, 11400)])
def test_critical_chain(rate, expected):
    state = dict(skill_id=10340502, panel=dict(attack=3000, crit_rate=rate, crit_damage=150), hits=[hit(), hit()])
    original = deepcopy(state)
    result = run(1034, 1, 'critical_chain', state)
    assert result['expected_total'] == expected
    assert result['second_if_first_critical']['critical_hit'] == 6900
    assert state == original


def test_makiatto_base():
    state = dict(skill_id=10340501, panel=dict(attack=3000, crit_rate=100, crit_damage=150), hits=[hit()])
    assert run(1034, 0, 'critical_chain', state)['expected_total'] == 8640


@pytest.mark.parametrize('rank,sid,cap', [(0,10320401,3),(3,10320402,6),(6,10320403,6)])
def test_daiyan_ultimate(rank, sid, cap):
    result = run(1032, rank, 'stack_replay', dict(ordinary=10, permanent=cap-1, events=[dict(event='confirmed_ultimate', occurrence=1, skill_id=sid)]))
    assert result['ordinary'] == 0 and result['permanent'] == cap
    assert result['events'][0]['ordinary_consumed'] == 10
    assert result['events'][0]['displayed_damage_bonus_percent'] == (40 if rank >= 4 else 20 if cap >= 4 else 0)


@pytest.mark.parametrize('rank,sid,gain', [(0,10320701,3),(2,10320702,6)])
def test_daiyan_gain(rank,sid,gain):
    result = run(1032,rank,'stack_replay',dict(ordinary=0,permanent=0,events=[dict(event='confirmed_action_start',occurrence=1),dict(event='confirmed_stack_skill',occurrence=2,skill_id=sid)]))
    assert result['ordinary'] == 1+gain and result['nominal_point_gain'] == 1


def test_death_and_cap():
    events = [dict(event='confirmed_enemy_death',occurrence=i) for i in range(1,4)]
    assert run(1032,6,'stack_replay',dict(ordinary=0,permanent=5,events=events))['permanent'] == 6
    with pytest.raises(ValueError):
        run(1032,5,'stack_replay',dict(ordinary=0,permanent=5,events=events))


@pytest.mark.parametrize('rank,sid,hits,kills,boss,used,eligible,bonus',[(0,10520401,2,1,False,False,False,0),(0,10520401,2,2,False,False,True,0),(3,10520402,2,0,False,False,True,20),(3,10520402,1,0,True,False,True,50),(6,10520403,6,0,False,True,False,50),(6,10520403,1,0,False,False,False,10)])
def test_klukai(rank,sid,hits,kills,boss,used,eligible,bonus):
    result=run(1052,rank,'recast_eligibility',dict(skill_id=sid,hit_count=hits,kill_count=kills,boss_hit=boss,recast_used=used))
    assert result['recast_available'] is eligible and result['displayed_damage_bonus_percent'] == bonus


@pytest.mark.parametrize('patch',[{'hit_count':0,'boss_hit':True},{'kill_count':3},{'recast_used':1},{'skill_id':10520401}])
def test_klukai_invalid(patch):
    with pytest.raises(ValueError):
        run(1052,6,'recast_eligibility',dict(skill_id=10520403,hit_count=2,kill_count=0,boss_hit=False,recast_used=False)|patch)


def test_invalid_stack_events():
    event=dict(event='confirmed_action_start',occurrence=1)
    for events in ([event,event],[dict(event='confirmed_stack_skill',occurrence=1,skill_id=10320702)],[dict(event='unknown',occurrence=1)]):
        with pytest.raises(ValueError):
            run(1032,0,'stack_replay',dict(ordinary=0,permanent=0,events=events))


def test_catalog_and_profile():
    rows=doll_combat_catalog(revision=REV)['dolls']
    assert sum(bool(r['reviewed_mechanics']) for r in rows)>=3
    profile=doll_combat_profile(revision=REV,doll_id=1034,rank=1)
    assert next(r for r in profile['skills'] if r['skill_id']==10340502)['requires_special_mechanic']=='critical_chain'


def test_generic_damage_cannot_drop_second_hit():
    panel=dict(attack=3000,crit_rate=50,crit_damage=150)
    h=hit()
    with pytest.raises(ValueError,match='치명 연계'):
        compare_doll_skill_damage(revision=REV,doll_id=1034,stacking_model='assume_additive',before=panel,after=panel,
                                   before_selection=dict(rank=1,skill_id=10340502),after_selection=dict(rank=1,skill_id=10340502),
                                   hits=[dict(target_defense=0,weakness_count=0,cover_multiplier=1,before=h['effects'],after=h['effects'])])


def test_reduction_after_unrelated_event_rejected():
    with pytest.raises(ValueError,match='직전 시전'):
        replay_doll_timeline(revision=REV,doll_id=1025,rank=6,key_ids=[],initial_points=6,point_cap=6,
            initial_cooldowns=[dict(skill_id=10250403,remaining=0)],events=[
                dict(event='confirmed_skill_cast',skill_id=10250403,occurrence=1,spent_points=0,cooldown_on_use=4,other_requirements_confirmed=True),
                dict(event='confirmed_external_gain',points=1),
                dict(event='confirmed_skill_reduction',skill_id=10250403,cast_occurrence=1,evidence=3)])
