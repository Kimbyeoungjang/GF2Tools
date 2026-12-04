"""Dream variant, rank-bound direct coefficients and explicit high-rank effects."""
from copy import deepcopy
from decimal import Decimal

import pytest

from gfl2tool.services.doll_combat.roster_search import search_roster
from gfl2tool.services.doll_combat.damage import _selection
from test_combat_roster_mechty_dream import setup, replay
from test_combat_roster_acid_support import unit


def high(rank=4, remaining=1):
    d=setup(rank,remaining)
    m=d['templates'][1]
    m['mechty_dream']['assume_dream_basic_gain_and_crit_excluded']=True
    if rank>=4:
        m['mechty_dream'].update(assume_high_rank_fixed_and_basic_bonus_excluded=True,fixed_reference_attack=1001)
        m['actions'][0]['candidate']['skill_id']=10510502
        m['actions'][0]['events'][0]['hit']['selection']['skill_id']=10510502
        m['resource']['initial_cooldowns'][0]['skill_id']=10510502
        d['templates'][0]['peritya_support']['eligible_source_skill_ids']=[10510502]
    if rank>=5:
        m['actions'][1]['candidate']['skill_id']=10510403
        m['resource']['initial_cooldowns'][1]['skill_id']=10510403
    basic=unit(1051,10510101,rank)['actions'][0]
    dream=deepcopy(basic)
    dream['id']='dream-basic'
    dream['events'][0]['hit']['element']='acid'
    dream['events'][0]['hit']['selection']['mechty_dream_variant_id']=10510102
    m['actions'] += [basic,dream]
    m['resource']['initial_cooldowns'].append(dict(skill_id=10510101,remaining=0))
    return d


def solo(d,turns=1):
    d.update(team_size=1,required=[1051],turns=turns)
    if turns>1:
        d['turn_boundary']=dict(cooldowns_tick=True,buffs_tick=True,external_gains=[])
    return d


def selected(d):
    r=search_roster(**d)['results'][0]
    assert r['status']=='ranked',r
    assert replay(d,r)['expected_total']['after']==r['expected_damage']
    return r


@pytest.mark.parametrize('rank,damage,gain',[(0,880,1),(1,1000,1),(2,1000,1),(3,1000,1),(4,1000,1),(5,1000,2),(6,1000,2)])
def test_dream_basic(rank,damage,gain):
    d=solo(high(rank)); m=d['templates'][1]
    m['actions']=m['actions'][-2:]
    old=deepcopy(d)
    r=selected(d)
    assert d==old and r['expected_damage']==damage
    receipt=r['best_turns'][0]['mechty_action_receipts'][0]
    assert receipt['actual_skill_id']==10510102 and receipt['nominal_basic_gain']==gain and receipt['applied_basic_gain']==gain
    assert r['best_turns'][0]['resources'][1]['points']==3+gain
    assert next(e for e in r['best_replay_events'] if e['event']=='confirmed_hit')['hit']['selection']['skill_id']==10510101


@pytest.mark.parametrize('rank',[4,5,6])
def test_high_burst_fixed(rank):
    d=high(rank); m=d['templates'][1]; m['actions']=m['actions'][:1]
    r=selected(d)
    assert r['expected_damage']==3525
    hit=next(e['hit'] for e in r['best_replay_events'] if e['event']=='confirmed_hit' and e['hit']['selection']['skill_id']==10510502)
    assert hit['other_effects']['fixed_damage']==500
    assert r['best_turns'][0]['peritya'][1]['used']==1
    assert r['best_turns'][0]['mechty_dream'][2]['next_basic_bonus_remaining']==2
    m['mechty_dream']['initial_remaining']=0
    awake=selected(d)
    assert awake['expected_damage']==3025
    assert awake['best_turns'][0]['mechty_dream'][2]['next_basic_bonus_remaining']==0


def test_bonus_after_dream_expiry():
    d=solo(high(),3); m=d['templates'][1]
    m['actions']=[m['actions'][0],m['actions'][-2]]
    m['resource']['initial_points']=1
    r=selected(d)
    assert [a['actions'][0]['action_id'] for a in r['best_turns']]==['1051:burst','1051:basic','1051:basic']
    assert [a['expected_damage'] for a in r['best_turns']]==[1930,1760,880]
    assert [a['mechty_dream'][1]['next_basic_bonus_remaining'] for a in r['best_turns']]==[2,0,0]


def test_bonus_on_dream_basic_and_cap():
    d=solo(high(5,2),2); m=d['templates'][1]
    m['actions']=[m['actions'][0],m['actions'][-1]]
    m['actions'][0]['candidate']['cooldown_on_use']=2
    m['resource']['initial_points']=6
    r=selected(d)
    assert [a['expected_damage'] for a in r['best_turns']]==[1930,2000]
    receipt=r['best_turns'][1]['mechty_action_receipts'][0]
    assert receipt['nominal_basic_gain']==2 and receipt['applied_basic_gain']==1
    assert r['best_turns'][1]['resources'][1]['points']==6
    assert r['best_turns'][1]['mechty_dream'][1]['next_basic_bonus_remaining']==0


def test_basic_gain_unlocks_burst():
    d=solo(high(5,2),2); m=d['templates'][1]
    m['actions']=[m['actions'][0],m['actions'][-1]]
    m['actions'][0]['candidate']['spent_points']=2
    m['resource']['initial_points']=0
    r=selected(d)
    assert [a['actions'][0]['action_id'] for a in r['best_turns']]==['1051:dream-basic','1051:burst']
    assert [a['resources'][1]['points'] for a in r['best_turns']]==[2,0]


def test_high_night_support_and_sleep():
    d=high(6); m=d['templates'][1]
    m['mechty_dream']['assume_sweet_sleep_additive_excluded_from_operands']=True
    r=selected(d)
    assert r['expected_damage']==3811
    receipt=r['best_turns'][0]['mechty_action_receipts'][0]
    assert receipt['followup_skill_id']==10510502
    assert r['best_turns'][0]['peritya'][1]['used']==1


@pytest.mark.parametrize('fault',['no_flag','wrong_rank','wrong_attack','fixed_overlap','wrong_variant','wrong_element','different_slot','no_basic_flag'])
def test_invalid_high_rank_or_variant(fault):
    d=high();m=d['templates'][1];cfg=m['mechty_dream']
    if fault=='no_flag':cfg.pop('assume_high_rank_fixed_and_basic_bonus_excluded')
    elif fault=='wrong_rank':m['rank']=3
    elif fault=='wrong_attack':cfg['fixed_reference_attack']=-1
    elif fault=='fixed_overlap':m['actions'][0]['events'][0]['hit']['other_effects']['fixed_damage']=1
    elif fault=='wrong_variant':m['actions'][-1]['events'][0]['hit']['selection']['mechty_dream_variant_id']=10510103
    elif fault=='wrong_element':m['actions'][-1]['events'][0]['hit']['element']='physical'
    elif fault=='different_slot':m['actions'][-1]['candidate']['cooldown_on_use']=1
    else:cfg.pop('assume_dream_basic_gain_and_crit_excluded')
    with pytest.raises(ValueError):search_roster(**d)


def test_rank_bound_direct_component():
    d=high()
    assert _selection(d['revision'],1051,dict(rank=4,skill_id=10510502))['components']==[Decimal('1.3')]
    with pytest.raises(ValueError):_selection(d['revision'],1051,dict(rank=3,skill_id=10510502))
    with pytest.raises(ValueError):_selection(d['revision'],1041,dict(rank=4,skill_id=10510101,mechty_dream_variant_id=10510102))


def test_night_selects_basic_when_burst_unavailable():
    d=solo(high(5));m=d['templates'][1]
    m['mechty_dream']['assume_sweet_sleep_additive_excluded_from_operands']=True
    m['resource']['initial_points']=0
    night=deepcopy(m['actions'][2])
    night.update(id='night-basic',mechty_followup_id='dream-basic')
    m['actions'].append(night)
    r=selected(d)
    assert r['expected_damage']==1200
    receipt=r['best_turns'][0]['mechty_action_receipts'][0]
    assert receipt['followup_skill_id']==10510102 and receipt['applied_basic_gain']==2
    assert r['best_turns'][0]['actions'][0]['action_id']=='1051:night-basic'
    assert r['best_turns'][0]['resources'][1]['points']==2
    m['resource']['initial_points']=1
    r=selected(d)
    assert r['best_turns'][0]['actions'][0]['action_id']=='1051:night'
    assert r['expected_damage']==2216


def test_five_rank_dream_cast_and_variant_switch():
    d=solo(high(5,0),2); m=d['templates'][1]
    m['actions']=[m['actions'][1],m['actions'][-1]]
    r=selected(d)
    assert [a['actions'][0]['action_id'] for a in r['best_turns']]==['1051:dream','1051:dream-basic']
    assert r['best_turns'][0]['mechty_action_receipts'][0]['actual_skill_id']==10510403
    assert r['best_turns'][1]['resources'][1]['points']==5


def test_dream_basic_enables_klukai():
    from test_combat_roster_klukai_counter import config
    d=config();m=high(1)['templates'][1]
    m['actions']=m['actions'][-2:]
    d['templates'][0]=m
    r=selected(d)
    assert [a['action_id'] for a in r['best_orders'][0]]==['1051:dream-basic','1052:basic']
    assert replay(d,r)['klukai_nominal_counter_events'][0]['cause']=='ally_acid_damage'
    m['mechty_dream']['initial_remaining']=0
    assert search_roster(**d)['results'][0]['status']=='no_complete_path'


def test_account_dream_basic():
    from test_combat_roster_search import account_data
    from test_integrated_search import key_obs
    b,session,d=account_data()
    m=high(0)['templates'][1]
    m['actions']=m['actions'][-2:]
    m['resource'].pop('key_ids')
    for a in m['actions']:
        e=a['events'][0]; e['hit']['panel']=None; e['hit_observations']=[key_obs({})]
    d['templates']=[m]
    r=search_roster(**d,bundle=b,panel_session=session)['results'][0]
    assert r['status']=='ranked',r
    assert r['best_turns'][0]['mechty_action_receipts'][0]['actual_skill_id']==10510102
    assert next(e for e in r['best_replay_events'] if e['event']=='confirmed_hit')['hit']['panel']['attack']=='228.766'


def test_high_fixed_changes_team_ranking():
    d=high(4,0); m=d['templates'][1]
    m['actions']=m['actions'][:1]
    l=unit(1041,10410101)
    l['actions'][0]['events'][0]['hit']['panel']['attack']=2500
    d['templates'].append(l); d['pool'].append(1041); d['required']=[1021]
    assert search_roster(**d)['ranking'][0]==[1021,1041]
    m['mechty_dream']['initial_remaining']=1
    assert search_roster(**d)['ranking'][0]==[1021,1051]


def test_dream_basic_qiongjiu_uses_actual_source():
    from test_combat_roster_mechanics import qiongjiu
    d=high(1);m=d['templates'][1];m['actions']=m['actions'][-2:]
    d.update(pool=[1027,1051],templates=[qiongjiu([10510102]),m])
    r=selected(d)
    assert r['best_turns'][0]['qiongjiu'][1]['used']==1
    assert r['best_turns'][0]['mechty_action_receipts'][0]['actual_skill_id']==10510102
    m['mechty_dream']['initial_remaining']=0
    r=selected(d)
    assert r['best_turns'][0]['qiongjiu'][1]['used']==0
