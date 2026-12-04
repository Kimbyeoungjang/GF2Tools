"""Scheduled awakening retains resources and expires existing independent buffs."""
from copy import deepcopy

import pytest

from gfl2tool.services.doll_combat.roster_search import search_roster
from test_combat_roster_acid_support import scenario
from test_combat_roster_mechty_grenades import with_grenades, result
from test_combat_roster_mechty_grenade_synergy import enable
from test_combat_roster_peritya_leap import replay, support_hits


def scheduled(rank=3, awaken=2):
    d=enable(with_grenades(scenario(),rank))
    d.update(turns=3,path_budget=8,turn_boundary=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[dict(doll_id=1051,points=2)]))
    d['templates'][1]['mechty_sleepwalking'].update(assume_active_through_horizon=False,awaken_turn=awaken)
    return d


@pytest.mark.parametrize('rank',range(7))
def test_awakening_lifecycle(rank):
    d=scheduled(rank)
    original=deepcopy(d)
    row,r=result(d)
    assert d==original
    assert row['mechanic_coverage']['mechty_scheduled_awaken']
    events=r['mechty_nominal_sleepwalking_events']
    assert [e['sleepwalking_active'] for e in events]==[True,False,False]
    assert [e['points_consumed'] for e in events]==[4,0,0]
    assert [e['points_after'] for e in events]==[0,2,4]
    assert [e['sweet_sleep_stacks'] for e in events]==[2 if rank<3 else 3,2 if rank<3 else 3,0]
    assert [e['acid_bonus_percent'] for e in events]==[20,0,0]
    assert [e['nominal_extra_movement'] for e in events]==[0,5,0]
    assert [e['turn'] for e in r['mechty_nominal_grenade_events']]==[1]
    assert len(support_hits(r))==(4 if rank<3 else 5)
    assert [t['resources'][2]['points'] for t in row['best_turns']]==[0,2,4]
    assert [t['nominal_mechty_grenade_damage'] for t in row['best_turns']][1:]==[0,0]


def test_first_turn_awaken():
    d=scheduled(awaken=1)
    row,r=result(d)
    assert not r['mechty_nominal_grenade_events']
    events=r['mechty_nominal_sleepwalking_events']
    assert [e['sweet_sleep_stacks'] for e in events]==[0,0,0]
    assert [e['points_after'] for e in events]==[4,6,6]
    assert len(support_hits(r))==3


def test_third_turn_awaken():
    d=scheduled(awaken=3)
    _,r=result(d)
    assert [e['turn'] for e in r['mechty_nominal_grenade_events']]==[1,2]
    assert [e['points_consumed'] for e in r['mechty_nominal_sleepwalking_events']]==[4,2,0]


def test_awakening_allows_paid_cast():
    d=scheduled(awaken=1)
    d['templates'][1]['actions'][0]['candidate']['spent_points']=2
    row,r=result(d)
    assert [t['resources'][2]['points'] for t in row['best_turns']]==[2,2,2]
    assert not r['mechty_nominal_grenade_events']
    d['templates'][1]['mechty_sleepwalking'].update(assume_active_through_horizon=True)
    d['templates'][1]['mechty_sleepwalking'].pop('awaken_turn')
    assert search_roster(**d)['results'][0]['status']=='no_complete_path'


@pytest.mark.parametrize('invalid',[0,5,True,4,'2'])
def test_invalid_awaken_turn(invalid):
    d=scheduled(awaken=invalid)
    with pytest.raises(ValueError):search_roster(**d)


def test_schedule_cannot_change_mid_replay():
    d=scheduled()
    row,_=result(d)
    e=[e for e in row['best_replay_events'] if e['event']=='mechty_nominal_sleepwalking_turn_start']
    e[1]['awaken_turn']=3
    with pytest.raises(ValueError,match='몽유'):replay(d,row)


def test_incompatible_flags():
    d=scheduled()
    d['templates'][1]['mechty_sleepwalking']['assume_active_through_horizon']=True
    with pytest.raises(ValueError):search_roster(**d)
