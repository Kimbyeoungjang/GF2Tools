"""Observed Alva ice effects, exact arithmetic and replay guards."""
from copy import deepcopy
from fractions import Fraction
from math import ceil

import pytest

from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence
from gfl2tool.services.doll_combat.support_alva import SHIELD_EFFECT_BY_RANK
from test_combat_alva_counter import scenario
from test_combat_observed_lifecycle import instance
from test_team_survival import e


def ice_case(rank, key=0, stacks=2, target=True, vulnerability=None):
    args = scenario(rank)
    events = args['events']
    events[1]['shield'] = 1875
    events.insert(2,e(3,'ally_shield_instances_start',unit_id=1,instances=[instance(21,1750,buff=SHIELD_EFFECT_BY_RANK[rank][0]),instance(22,125)]))
    for n, event in enumerate(events, 1):
        event['occurrence'] = n
    events[-1]['trigger_hit'] = events[-2]['occurrence']
    events[-2]['damage_context'] = dict(target_defense=1000,weakness_count=1,cover_multiplier='0.7',
                                    crit_rate_percent=30,crit_damage_percent=150,damage_bonus_percent=10)
    events[-2]['ice_effect_observation'] = dict(confirmed_pre_effect_inputs=True,target_shield_type_observed=target,
        target_command_buff_id=106505012 if target else None,self_crit_command_buff_id=106505014 if rank<4 else 106505024,
        vulnerability_command_buff_id=vulnerability,shield_stacks=dict(key_count=key,damage_stacks=stacks,
        crit_stacks=stacks if rank>=3 else None,confirmed_mapping=True))
    return args


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('key',[0,1])
@pytest.mark.parametrize('target',[False,True])
@pytest.mark.parametrize('vulnerability',[None,106507212,106507216,106507232])
def test_ice_projection(rank,key,target,vulnerability,did=1065):
    args = ice_case(rank,key,target=target,vulnerability=vulnerability)
    original = deepcopy(args)
    state = replay_team_sequence(**args)
    comparison = state['alva_counter_damage_comparisons'][0]
    projection = comparison['ice_effect_projection']
    bonus = (20 if target else 0) + (6 if rank==6 else 3) + {None:0,106507212:20,106507216:20,106507232:40}[vulnerability]
    crit = 150 + (0 if rank<3 else 4 if rank==6 else 2)
    attack = Fraction('1000.125')
    raw = attack*Fraction(3,5)*attack/(attack+1000)*(1+Fraction(10+bonus,100))*Fraction(11,10)*Fraction(7,10)
    assert projection['after']['normal_hit']==ceil(raw)
    assert projection['after']['critical_hit']==ceil(raw*Fraction(crit,100))
    assert projection['after']['expected_damage']==Fraction(ceil(raw)+ceil(raw*Fraction(crit,100)),2)
    assert projection['damage_bonus_permille']==bonus*10
    assert projection['crit_damage_bonus_permille']==(crit-150)*10
    assert projection['shield_stack_proof']['exact_shield']=='1750'
    assert Fraction(projection['shield_stack_proof']['damage_stacks']['exact_raw_count'])==Fraction(1750,1000-500*key)
    assert comparison['before_effect_comparison']['model']==projection['before']
    assert not projection['damage_scoring'] and args==original
    ledger = replay_damage_ledger(**args)
    assert ledger['hits'][0]['research_comparison']==comparison
    assert ledger['total']['all_recorded_expected'] is None


@pytest.mark.parametrize('bad',['overlap','target_type','target_command','target_missing','critical','vulnerability','key','rank_crit','rank_shield','source','missing_ledger','no_context','false_mapping','bool_stack','empty_positive','duplicate_shield'])
def test_ice_projection_reject(bad,did=1065):
    args = ice_case(0)
    events = args['events']
    hit = events[-2]
    obs = hit['ice_effect_observation']
    spec = obs['shield_stacks']
    if bad=='overlap': obs['confirmed_pre_effect_inputs']=False
    elif bad=='target_type': obs['target_shield_type_observed']=1
    elif bad=='target_command': obs['target_command_buff_id']=106505011
    elif bad=='target_missing': obs['target_shield_type_observed']=False
    elif bad=='critical': obs['self_crit_command_buff_id']=106505024
    elif bad=='vulnerability': obs['vulnerability_command_buff_id']=106507215
    elif bad=='key': spec['key_count']=2
    elif bad=='rank_crit': spec['crit_stacks']=0
    elif bad=='rank_shield': events[2]['instances'][0]['buff_id']=10650803
    elif bad=='source': events[2]['instances'][0]['source_id']=2
    elif bad=='missing_ledger': events.pop(2)
    elif bad=='no_context': del hit['damage_context']
    elif bad=='false_mapping': spec['confirmed_mapping']=False
    elif bad=='bool_stack': spec['damage_stacks']=True
    elif bad=='empty_positive': events[2]['instances'][0]['buff_id']=67132011
    elif bad=='duplicate_shield': events[2]['instances'][1]['buff_id']=10650801
    with pytest.raises(ValueError):
        replay_team_sequence(**args)


def test_ice_without_stack_observation(did=1065):
    args = ice_case(6)
    obs = args['events'][-2]['ice_effect_observation']
    del obs['shield_stacks']
    obs['target_command_buff_id']=None
    obs['self_crit_command_buff_id']=None
    result = replay_team_sequence(**args)['alva_counter_damage_comparisons'][0]['ice_effect_projection']
    assert result['before']==result['after'] and result['shield_stack_proof'] is None


def test_ice_empty_shield_observation(did=1065):
    args = ice_case(6,stacks=0)
    args['events'][2]['instances'][0]['buff_id']=67132011
    proof = replay_team_sequence(**args)['alva_counter_damage_comparisons'][0]['ice_effect_projection']['shield_stack_proof']
    assert proof['exact_shield']=='0' and proof['damage_stacks']['matches_floor']


@pytest.mark.parametrize('before,after,broken',[(7,3,False),(3,0,True),(0,0,True),(7,1,False),(7,6,False),(3,0,False)])
def test_counter_stability_comparison(before,after,broken,did=1065):
    args = scenario(6)
    events = args['events']
    events.insert(-2,e(6,'stability_start',target_id=9,maximum=10,current=before,broken=before==0))
    events[-2]['observed_state_after'] = dict(stability=dict(command_index=1,current_before=before,broken_before=before==0,current_after=after,broken_after=broken))
    events[-2]['occurrence']=7
    events[-1].update(occurrence=8,trigger_hit=7)
    row = replay_damage_ledger(**args)['hits'][0]['stability_comparison']
    assert row['observed_stability_damage']==before-after
    assert row['nominal_clamped_damage']==min(4,before)
    assert row['exact_match']==(before-after==min(4,before))
    assert row['observed_broken_after'] is broken and not row['break_rule_confirmed']


def test_counter_stale_stability(did=1065):
    from test_combat_alva_counter import counter
    from test_combat_enemy_state import loss
    args = scenario(0)
    events = args['events']
    events.insert(-2,e(6,'stability_start',target_id=9,maximum=10,current=7,broken=False))
    events[-2]['occurrence']=7
    events[-1].update(occurrence=8,trigger_hit=7)
    events.extend([counter(9,0,2),dict(loss(10,9,hp=1,shield=0),damage_offered=1)])
    events[-2]['observed_state_after']=dict(stability=dict(command_index=1,current_before=7,broken_before=False,current_after=3,broken_after=False))
    with pytest.raises(ValueError,match='미처리 안정'):
        replay_team_sequence(**args)
    events.insert(-2,e(9,'stability_observed',target_id=9,current_after=7,broken_after=False))
    events[-2]['occurrence']=10
    events[-1].update(occurrence=11,trigger_hit=10)
    assert replay_team_sequence(**args)['stability_states'][9]['current']==3


def test_latest_shield_snapshot(did=1065):
    from test_combat_observed_lifecycle import change
    args=ice_case(6)
    events=args['events']
    events.insert(-2,e(7,'ally_shield_instances_damage',unit_id=1,hp_lost=0,changes=[change(21,1750,1000)]))
    for n,event in enumerate(events,1):
        event['occurrence']=n
    events[-1]['trigger_hit']=events[-2]['occurrence']
    proof=replay_team_sequence(**args)['alva_counter_damage_comparisons'][0]['ice_effect_projection']['shield_stack_proof']
    assert proof['exact_shield']=='1000'
    assert not proof['damage_stacks']['matches_floor'] and not proof['damage_stacks']['matches_ceil']
