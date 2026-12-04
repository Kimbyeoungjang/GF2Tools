"""Opt-in dream gate and immediate paid Night follow-up in roster search."""
from copy import deepcopy

import pytest

from gfl2tool.services.doll_combat.roster_search import search_roster
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from gfl2tool.services.doll_combat.peritya_support import ROSTER_SUPPORT_EVENT
from test_combat_roster_acid_support import scenario, unit
from test_combat_roster_mechanics import action


def setup(rank=0, remaining=1):
    d=scenario()
    m=unit(1051,10510501,rank,element='acid',attack_type='area',points=3,cost=1)
    m['actions'][0]['id']='burst'
    dream=10510401 if rank==0 else 10510402
    night=10510701 if rank<3 else 10510702
    m['actions'] += [action(dream,[],'dream'),dict(action(night,[],'night'),mechty_followup_id='burst')]
    m['resource']['initial_cooldowns'] += [dict(skill_id=s,remaining=0) for s in (dream,night)]
    m['mechty_dream']=dict(initial_remaining=remaining,assume_three_turn_dream=True,
        assume_immediate_normal_cost_followup=True,assume_omit_other_dream_night_effects=True)
    d['templates'][1]=m
    return d


def replay(d,row):
    return replay_team_sequence(revision=d['revision'],model=SEQUENCE_MODEL,members=row['members'],tololo_initial=[],events=row['best_replay_events'])


@pytest.mark.parametrize('rank',range(4))
def test_paid_followup(rank):
    d=setup(rank)
    m=d['templates'][1]
    m['actions'][2]['candidate']['spent_points']=1
    original=deepcopy(d)
    row=search_roster(**d)['results'][0]
    assert d==original and row['status']=='ranked',row
    # The night+burst and burst paths tie; request the night path via actual selection by inspecting all best orders.
    assert any(any(a['action_id']=='1051:night' for a in path) for path in row['best_orders'])
    # Force the night choice to be listed first, so its actual receipts are returned.
    m['actions'].reverse()
    row=search_roster(**d)['results'][0]
    assert any(a['action_id']=='1051:night' for a in row['best_orders'][0])
    r=replay(d,row)
    assert len([h for h in r['hits'] if h['sequence_kind']==ROSTER_SUPPORT_EVENT])==1
    assert r['expected_total']['after']==row['expected_damage']
    assert row['best_turns'][0]['resources'][2]['points']==1
    assert row['best_turns'][0]['mechty_dream'][2]['remaining']==1
    casts=[e['receipt']['skill_id'] for e in row['best_replay_events'] if e['event']=='team_resource_event' and e['unit_id']==2 and e['receipt']['event']=='confirmed_skill_cast']
    assert casts==[10510701 if rank<3 else 10510702,10510501]


def test_no_dream_no_followup():
    d=setup(remaining=0)
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked'
    assert all(a['action_id']!='1051:night' for path in row['best_orders'] for a in path)


def test_no_points_no_followup():
    d=setup()
    d['templates'][1]['actions'][2]['candidate']['spent_points']=3
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked'
    assert all(a['action_id']!='1051:night' for path in row['best_orders'] for a in path)


def test_dream_expiry_and_selected_replay():
    d=setup(remaining=1)
    d['templates'][1]['actions'].reverse()
    d.update(turns=2,turn_boundary=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[]))
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    assert [t['mechty_dream'][2]['remaining'] for t in row['best_turns']]==[1,0]
    assert all(a['action_id']!='1051:night' for path in row['best_orders'] for a in path if a['turn']==2)
    sampled=search_roster(**d,path_budget=32,path_strategy='adaptive')['results'][0]
    assert sampled['status']=='ranked' and sampled['expected_damage']==row['expected_damage']


@pytest.mark.parametrize('fault',['false','wrong_followup','missing_followup','key','rank','effects'])
def test_invalid_dream(fault):
    d=setup(); m=d['templates'][1]
    if fault=='false':m['mechty_dream']['assume_three_turn_dream']=False
    elif fault=='wrong_followup':m['actions'][2]['mechty_followup_id']='dream'
    elif fault=='missing_followup':m['actions'][2].pop('mechty_followup_id')
    elif fault=='key':m['resource']['key_ids']=[205104]
    elif fault=='rank':m['rank']=4
    else:m['actions'][1]['events']=deepcopy(m['actions'][0]['events'])
    with pytest.raises(ValueError):search_roster(**d)


@pytest.mark.parametrize('rank,expected,stacks',[(0,3168,1),(3,3311,2)])
def test_sweet_sleep_and_replay(rank,expected,stacks):
    d=setup(rank)
    m=d['templates'][1]
    m['mechty_dream']['assume_sweet_sleep_additive_excluded_from_operands']=True
    row=search_roster(**d)['results'][0]
    assert row['expected_damage']==expected
    assert row['best_turns'][0]['mechty_dream'][2]['sweet_sleep_stacks']==stacks
    assert row['best_turns'][0]['mechty_action_receipts'][0]['followup_skill_id']==10510501
    assert replay(d,row)['expected_total']['after']==expected
    assert all(any(a['action_id']=='1051:night' for a in path) for path in row['best_orders'])


@pytest.mark.parametrize('rank,stack_counts',[(0,[1,2,2,0]),(3,[2,3,3,0])])
def test_stack_cap_and_expiry(rank,stack_counts):
    d=setup(rank,remaining=2)
    m=d['templates'][1]
    m['resource']['initial_points']=4
    m['mechty_dream']['assume_sweet_sleep_additive_excluded_from_operands']=True
    d.update(turns=4,team_size=1,required=[1051],turn_boundary=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[]))
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    assert [t['mechty_dream'][1]['sweet_sleep_stacks'] for t in row['best_turns']]==stack_counts
    assert [t['mechty_dream'][1]['remaining'] for t in row['best_turns']]==[2,1,0,0]
    assert sum(t['expected_damage'] for t in row['best_turns'])==row['expected_damage']
    assert replay(d,row)['expected_total']['after']==row['expected_damage']


def test_awake_to_dream_and_next_turn_night():
    d=setup(3,remaining=0)
    m=d['templates'][1]
    m['resource']['initial_cooldowns'][0]['remaining']=1
    m['mechty_dream']['assume_sweet_sleep_additive_excluded_from_operands']=True
    d.update(turns=2,turn_boundary=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[]))
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    assert row['expected_damage']==4191
    assert [t['mechty_dream'][2]['remaining'] for t in row['best_turns']]==[3,2]
    assert [next(a['action_id'] for a in t['actions'] if a['unit_id']==2) for t in row['best_turns']]==['1051:dream','1051:night']


def test_sleep_bonus_changes_team_ranking():
    d=setup(3)
    # Lock Peritya and compare the two candidate teammates.
    d['required']=[1021]
    l=unit(1041,10410101)
    l['actions'][0]['events'][0]['hit']['panel']['attack']=2600
    d['pool'].append(1041)
    d['templates'].append(l)
    without=search_roster(**d)
    assert without['ranking'][0]==[1021,1041],without['ranking']
    d['templates'][1]['mechty_dream']['assume_sweet_sleep_additive_excluded_from_operands']=True
    with_bonus=search_roster(**d)
    assert with_bonus['ranking'][0]==[1021,1051],with_bonus['ranking']


def test_account_panel_for_nested_attack():
    from test_combat_roster_search import account_data
    from test_integrated_search import key_obs
    b,session,d=account_data()
    m=setup()['templates'][1]
    m['resource'].pop('key_ids')
    m['mechty_dream']['assume_sweet_sleep_additive_excluded_from_operands']=True
    e=m['actions'][0]['events'][0]
    e['hit']['panel']=None
    e['hit_observations']=[key_obs({})]
    d['templates']=[m]
    row=search_roster(**d,bundle=b,panel_session=session)['results'][0]
    assert row['status']=='ranked',row
    assert row['best_turns'][0]['mechty_action_receipts'][0]['followup_skill_id']==10510501
    assert next(e for e in row['best_replay_events'] if e['event']=='confirmed_hit')['hit']['panel']['attack']=='228.766'


def test_support_points_unlock_another_unit():
    d=setup(3)
    d['templates'][1]['mechty_dream']['assume_sweet_sleep_additive_excluded_from_operands']=True
    d['templates'][0]['actions'][0]['candidate']['spent_points']=1
    row=search_roster(**d)['results'][0]
    assert row['status']=='ranked',row
    assert [a['action_id'] for a in row['best_orders'][0]]==['1051:night','1021:basic']
    assert row['best_turns'][0]['resources'][1]['points']==0
