"""Nominal sleepwalking resource drain, elemental bonus and replay coverage."""
from copy import deepcopy

import pytest

from gfl2tool.services.doll_combat.roster_search import search_roster
from test_combat_roster_acid_support import scenario, unit
from test_combat_roster_peritya_leap import four_dolls, replay, support_hits

EVENT = 'mechty_nominal_sleepwalking_turn_start'


def enable(d, rank=0, points=4):
    m = unit(1051, 10510501 if rank<4 else 10510502,rank,element='acid',attack_type='area',points=points)
    m['resource']['key_ids'] = [921051]
    m['mechty_sleepwalking'] = dict(assume_active_through_horizon=True,assume_turn_start_after_resource_gain=True,
        assume_additive_bonuses_excluded=True,assume_omit_action_end_effects=True)
    d['templates'][1] = m
    p=d['templates'][0].get('peritya_support')
    if p and rank>=4:
        p['eligible_source_skill_ids']=[10510502 if s==10510501 else s for s in p['eligible_source_skill_ids']]
    return d


def selected(d):
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    r=replay(d,row)
    assert row['expected_damage']==r['expected_total']['after']
    return row,r


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('points',[0,6])
def test_rank_points(rank,points):
    d=enable(scenario(),rank,points)
    old=deepcopy(d)
    row,r=selected(d)
    assert d==old
    record=r['mechty_nominal_sleepwalking_events'][0]
    assert record['points_consumed']==points and record['points_after']==0
    assert record['acid_bonus_percent']==points*5
    assert record['sweet_sleep_stacks']==(2 if rank<3 else 3)
    assert row['best_turns'][0]['resources'][2]['points']==0
    hit=next(h for h in r['hits'] if h['attacker_id']==2)
    assert hit['nominal_mechty_sleepwalking']['acid_bonus_percent']==points*5
    assert hit['nominal_mechty_sleepwalking']['sweet_sleep_bonus_percent']==(20 if rank<3 else 30)
    assert all('nominal_mechty_sleepwalking' not in h for h in r['hits'] if h['attacker_id']==1)


def test_turn_refresh_after_gain_and_replay():
    d=enable(scenario(),points=6)
    d.update(turns=3,path_budget=8,turn_boundary=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[dict(doll_id=1051,points=2)]))
    row,r=selected(d)
    assert [e['points_consumed'] for e in r['mechty_nominal_sleepwalking_events']]==[6,2,2]
    assert [t['mechty_sleepwalking'][2]['acid_bonus_percent'] for t in row['best_turns']]==[30,10,10]
    assert [t['resources'][2]['points'] for t in row['best_turns']]==[0,0,0]
    assert row['best_turns'][0]['expected_damage']>row['best_turns'][1]['expected_damage']


def test_no_resource_cost_waiver():
    d=enable(scenario(),points=6)
    d['templates'][1]['actions'][0]['candidate']['spent_points']=1
    assert search_roster(**d)['results'][0]['status']=='no_complete_path'


def test_leap_acid_only():
    d=enable(four_dolls())
    row,r=selected(d)
    supports=support_hits(r)
    assert len(supports)==3
    assert all('nominal_mechty_sleepwalking' not in h for h in supports[:2])
    assert supports[2]['nominal_mechty_sleepwalking']['acid_bonus_percent']==20
    d['templates'][1]['resource']['initial_points']=0
    without,_=selected(d)
    assert row['expected_damage']>without['expected_damage']


def test_ranking_changes():
    d=enable(scenario(),points=6)
    d['required']=[1051]
    # A reviewed additional acid attacker versus a physical attacker. Equalize
    # the candidate's own base damage so the element bonus decides the winner.
    acid=unit(1052,10520701,element='acid')
    physical=unit(1041,10410101)
    d['templates']=[acid,d['templates'][1],physical]
    d['pool']=[1051,1052,1041]
    # The physical candidate starts slightly ahead of the 90% acid skill.
    physical['actions'][0]['events'][0]['hit']['panel']['attack']=1200
    d['templates'][1]['resource']['initial_points']=0
    no=search_roster(**d)
    d['templates'][1]['resource']['initial_points']=6
    yes=search_roster(**d)
    assert no['ranked_teams']==yes['ranked_teams']==2
    assert no['ranking'][0]!=yes['ranking'][0],(no['ranking'],yes['ranking'])
    assert yes['ranking'][0]==[1051,1052]


@pytest.mark.parametrize('fault',['no_key','false','other_key','wrong_doll','duplicate','late','missing_refresh'])
def test_invalid(fault):
    d=enable(scenario())
    m=d['templates'][1]
    if fault in ('no_key','false','other_key','wrong_doll'):
        if fault=='no_key':m['resource']['key_ids']=[]
        elif fault=='false':m['mechty_sleepwalking']['assume_active_through_horizon']=False
        elif fault=='other_key':m['resource']['key_ids'].append(205104)
        else:d['templates'][0]['mechty_sleepwalking']=m.pop('mechty_sleepwalking')
        with pytest.raises(ValueError):search_roster(**d)
        return
    if fault=='missing_refresh':
        d.update(turns=2,turn_boundary=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[]))
    row,_=selected(d)
    events=row['best_replay_events']
    i=next(i for i,e in enumerate(events) if e['event']==EVENT)
    if fault=='duplicate':events.insert(i+1,deepcopy(events[i]))
    elif fault=='late':events.append(events.pop(i))
    else:events.pop(next(i for i in range(len(events)-1,-1,-1) if events[i]['event']==EVENT))
    # Preserve event IDs unless insertion/reordering is needed; a duplicate must
    # have a distinct ID and still fail the semantic same-turn check.
    if fault=='duplicate':
        # initial occurrence values are consecutive; use standalone prefix only
        events=events[:i+2];events[-1]['occurrence']=events[-2]['occurrence']+1
        row['best_replay_events']=events
    if fault=='late':
        events[-1]['occurrence']=events[-2]['occurrence']+1
    with pytest.raises(ValueError,match='몽유'):
        replay(d,row)


def test_account_key_required():
    from test_combat_roster_search import account_data
    from test_team_account import synthetic
    from test_integrated_search import key_obs
    _,session,d=account_data()
    m=enable(scenario())['templates'][1]
    m['resource'].pop('key_ids')
    e=m['actions'][0]['events'][0]
    e['hit']['panel']=None
    e['hit_observations']=[key_obs()]
    d['templates']=[m]
    bundle=synthetic(1051,0,921051)
    bundle.archive_sha256=session['bundle_sha256']
    row=search_roster(**d,bundle=bundle,panel_session=session)['results'][0]
    assert row['status']=='ranked',row
    assert row['best_turns'][0]['mechty_sleepwalking'][1]['points_consumed']==4
    bundle=synthetic(1051,0,None);bundle.archive_sha256=session['bundle_sha256']
    assert search_roster(**d,bundle=bundle,panel_session=session)['results'][0]['status']=='not_evaluated'


def test_known_element_mismatch():
    d=enable(scenario())
    # A reviewed physical basic must not receive an acid bonus.
    d['templates'][0]=unit(1052,10520101,element='acid')
    d['pool']=[1051,1052]
    assert search_roster(**d)['results'][0]['status']=='unresolved_paths'
