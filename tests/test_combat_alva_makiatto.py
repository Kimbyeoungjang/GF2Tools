"""Alva allied effects on both components of Makiatto's conditional chain."""
from copy import deepcopy
from fractions import Fraction
from math import ceil

import pytest

from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
from gfl2tool.services.doll_combat.support_alva import ALLY_ICE_FIELD
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence
from test_combat_alva_ally_ice import case
from test_combat_enemy_state import loss
from test_combat_observed_lifecycle import change
from test_team_followup_mechanics import maki
from test_team_survival import e, m


def chain(provider, rank, rate=30, placement='both'):
    args = case(provider)
    args['members'][1] = m(2,1034,rank)
    obs = args['events'][-2][ALLY_ICE_FIELD]
    h = maki(6,rank,panel=dict(attack='1000.125',crit_rate=rate,crit_damage=150),target_base_defense=1000)
    h['unit_id'] = h['hit']['attacker_id'] = 2
    args['events'][-2:] = [h,dict(loss(7,6,hp=100,shield=0),damage_offered=100)]
    if placement in ('both','first'):
        h[ALLY_ICE_FIELD] = deepcopy(obs)
    if rank:
        second = deepcopy(h)
        second.update(event='makiatto_second_hit',occurrence=8,first_hit=6)
        second.pop(ALLY_ICE_FIELD,None)
        if placement in ('both','second'):
            second[ALLY_ICE_FIELD] = deepcopy(obs)
        args['events'].extend([second,dict(loss(9,8,hp=100,shield=0),damage_offered=100)])
    return args


@pytest.mark.parametrize('provider',range(7))
@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('rate',[0,30,100])
def test_conditional_chain(provider,rank,rate):
    args = chain(provider,rank,rate)
    saved = deepcopy(args)
    result = replay_team_sequence(**args)
    first = result['hits'][0]['alva_ally_ice_projection']
    atk = Fraction('1000.125')
    raw = atk*atk/(atk+1000)*(1+Fraction(20+(6 if provider==6 else 3),100))
    crit = Fraction(150+(6 if provider==6 else 3 if provider>=3 else 0),100)
    p = Fraction(rate,100)
    first_raw = raw*(Fraction(8,5) if rank==0 else 1)
    assert first['after']['normal_hit'] == ceil(first_raw)
    assert first['after']['critical_hit'] == ceil(first_raw*(crit+(Fraction(3,10) if rank==0 else 0)))
    assert Fraction(first['after']['expected_damage']) == ceil(first_raw)*(1-p)+Fraction(first['after']['critical_hit'])*p
    if rank:
        row = result['hits'][1]
        projection = row['alva_ally_ice_projection']
        branches = projection['conditional_critical_branches']['after']
        assert branches['first_critical_probability'] == p
        assert branches['if_first_normal']['normal_hit'] == ceil(raw)
        assert branches['if_first_normal']['critical_hit'] == ceil(raw*crit)
        assert branches['if_first_critical']['critical_hit'] == ceil(raw*(crit+Fraction(8,10)))
        assert branches['if_first_critical_probability'] == 1
        expected = (1-p)*(ceil(raw)*(1-p)+ceil(raw*crit)*p)+p*ceil(raw*(crit+Fraction(8,10)))
        assert Fraction(projection['after']['expected_damage']) == expected
        assert projection['after']['normal_hit'] is None and projection['after']['critical_hit'] is None
        assert projection['before'] == row['after']
        comparison = row['alva_ally_ice_comparison']
        assert comparison['first_critical_observed'] is None
        assert [v['first_critical'] for v in comparison['branch_comparisons']] == ([False] if rate==0 else [True] if rate==100 else [False,True])
        for branch in comparison['branch_comparisons']:
            if branch['first_critical']:
                assert branch['possible_second_outcomes'] == [True]
                assert branch['exact_observed_minus_critical'] == str(100-ceil(raw*(crit+Fraction(8,10))))
    assert args == saved
    for event in saved['events']:
        event.pop(ALLY_ICE_FIELD,None)
    assert result['expected_total'] == replay_team_sequence(**saved)['expected_total']


@pytest.mark.parametrize('placement',['first','second','both'])
def test_chain_independent_effects(placement):
    args = chain(6,1,placement=placement)
    result = replay_damage_ledger(**args)
    assert ['alva_ally_ice_projection' in row for row in result['hits']] == [placement!='second',placement!='first']
    assert 'alva_ally_ice_research_excluded' in result['coverage_flags']


def test_shield_changes_between_hits():
    args = chain(6,1)
    args['events'].insert(7,e(8,'ally_shield_instances_damage',unit_id=2,hp_lost=0,changes=[change(21,1750,750)]))
    args['events'][-2]['occurrence'] = 9
    args['events'][-2][ALLY_ICE_FIELD]['shield_stacks'].update(damage_stacks=1,crit_stacks=1)
    args['events'][-1].update(occurrence=10,trigger_hit=9)
    rows = replay_team_sequence(**args)['hits']
    assert [row['alva_ally_ice_projection']['shield_stack_proof']['exact_shield'] for row in rows] == ['1750','750']
    assert [row['alva_ally_ice_projection']['damage_bonus_permille'] for row in rows] == [260,230]


@pytest.mark.parametrize('bad',['stale','missing_offered','no_observation','wrong_rank','wrong_target','wrong_provider','non_ice','wrong_first'])
def test_chain_reject(bad):
    args = chain(6,1)
    es = args['events']
    if bad=='stale':
        es.pop(6)
    elif bad=='missing_offered':
        del es[-1]['damage_offered']
    elif bad=='no_observation':
        es.pop()
    elif bad=='wrong_rank':
        es[-2]['hit']['selection']['rank']=0
    elif bad=='wrong_target':
        es[-2]['hit']['target_id']=10
    elif bad=='wrong_provider':
        es[-2][ALLY_ICE_FIELD]['provider_id']=2
    elif bad=='non_ice':
        es[-2]['hit']['element']='physical'
    else:
        es[-2]['first_hit']=5
    with pytest.raises(ValueError):
        replay_team_sequence(**args)


def ambush_case(provider, rank, with_effect=True):
    args = chain(provider,rank)
    es = args['events']
    obs = es[5][ALLY_ICE_FIELD]
    es[5:] = [e(6,'makiatto_ambush_observed',unit_id=2,target_id=9,skill_id=103404011,
        buff_id=10340401 if rank<2 else 10340402 if rank<6 else 10340403,enemy_action_id=1,distance=9,
        effective_attack='1000.125',activation_observed=True,before_enemy_active_attack=True,shield_effect_observed=True,
        damage_context=dict(target_defense=1000,weakness_count=0,cover_multiplier=1,crit_rate_percent=30,
                            crit_damage_percent=150,damage_bonus_percent=0)),dict(loss(7,6,hp=100,shield=0),damage_offered=100)]
    if with_effect:
        es[5][ALLY_ICE_FIELD] = obs
    return args


@pytest.mark.parametrize('provider',range(7))
@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('with_effect',[False,True])
def test_ambush_research(provider,rank,with_effect):
    args = ambush_case(provider,rank,with_effect)
    saved = deepcopy(args)
    result = replay_team_sequence(**args)
    row, = result['observed_callback_attacks']
    atk = Fraction('1000.125')
    raw = atk*Fraction(9,10)*atk/(atk+1000)
    crit = Fraction(3,2)
    if with_effect:
        raw *= 1+Fraction(20+(6 if provider==6 else 3),100)
        crit += Fraction(6 if provider==6 else 3 if provider>=3 else 0,100)
        assert row['alva_ally_ice_projection']['before']['normal_hit'] == ceil(atk*Fraction(9,10)*atk/(atk+1000))
        assert len(result['alva_ally_ice_comparisons']) == 1
    assert row['research_damage']['normal_hit'] == ceil(raw)
    assert row['research_damage']['critical_hit'] == ceil(raw*crit)
    assert row['turn_limit'] == (2 if rank<2 else 3 if rank<6 else 4)
    assert row['nominal_stability_damage'] == 2
    assert row['research_comparison']['exact_observed_minus_normal'] == str(100-ceil(raw))
    assert result['expected_total'] == dict(before=0,after=0)
    assert 'modeled_damage' not in row
    ledger = replay_damage_ledger(**args)
    assert ledger['total']['all_recorded_expected'] is None
    assert ledger['hits'][0]['makiatto_ambush_reference']['turn_limit'] == row['turn_limit']
    assert saved == args


@pytest.mark.parametrize('rank',range(7))
def test_ambush_turn_limit_and_reset(rank):
    args = ambush_case(6,rank)
    es = args['events']
    limit = 2 if rank<2 else 3 if rank<6 else 4
    for i in range(1,limit):
        n = 6+2*i
        hit = deepcopy(es[5])
        hit.update(occurrence=n,enemy_action_id=i+1)
        es.extend([hit,dict(loss(n+1,n,hp=100,shield=0),damage_offered=100)])
    state = replay_team_sequence(**args)
    assert [r['used_this_turn'] for r in state['observed_callback_attacks']] == list(range(1,limit+1))
    n = es[-1]['occurrence']+1
    extra = deepcopy(es[5])
    extra.update(occurrence=n,enemy_action_id=limit+1)
    es.extend([extra,dict(loss(n+1,n,hp=100,shield=0),damage_offered=100)])
    with pytest.raises(ValueError,match='상한'):
        replay_team_sequence(**args)
    es.insert(-2,e(n,'confirmed_turn_start',turn=2))
    extra['occurrence'] = n+1
    es[-1].update(occurrence=n+2,trigger_hit=n+1)
    assert replay_team_sequence(**args)['observed_callback_attacks'][-1]['used_this_turn'] == 1


@pytest.mark.parametrize('bad',['buff','skill','distance','before','shield','activation','duplicate','missing_hit','no_offered','no_context','dead'])
def test_ambush_invalid(bad):
    args = ambush_case(6,1)
    es = args['events']
    hit = es[5]
    if bad=='buff':
        hit['buff_id']=10340402
    elif bad=='skill':
        hit['skill_id']=103404014
    elif bad=='distance':
        hit['distance']=10
    elif bad=='before':
        hit['before_enemy_active_attack']=False
    elif bad=='shield':
        hit['shield_effect_observed']=False
    elif bad=='activation':
        hit['activation_observed']=1
    elif bad=='duplicate':
        es.extend([dict(hit,occurrence=8),dict(loss(9,8,hp=100,shield=0),damage_offered=100)])
    elif bad=='missing_hit':
        es.pop()
    elif bad=='no_offered':
        del es[-1]['damage_offered']
    elif bad=='no_context':
        del hit['damage_context']
    else:
        es[2]['hp']=0
    with pytest.raises(ValueError):
        replay_team_sequence(**args)


@pytest.mark.parametrize('mode',['single','round','branch'])
def test_ambush_search_guard(mode):
    from gfl2tool.services.doll_combat.team_search import search_team_orders
    from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
    from gfl2tool.services.doll_combat.team_branches import compare_team_branches
    args = ambush_case(0,0,False)
    with pytest.raises(ValueError,match='순위 탐색 미지원'):
        if mode=='single':
            search_team_orders(**args,actions=[],action_count=1)
        elif mode=='round':
            search_team_rounds(**args,rounds=[])
        else:
            compare_team_branches(**args,branches=[])


@pytest.mark.parametrize('first_rate,second_rate',[(0,100),(100,0),(25,75)])
def test_chain_first_snapshot(first_rate,second_rate):
    args = chain(6,1,first_rate)
    args['events'][-2]['hit']['panel']['crit_rate'] = second_rate
    row = replay_team_sequence(**args)['hits'][1]['alva_ally_ice_projection']['conditional_critical_branches']['after']
    assert row['first_critical_probability'] == Fraction(first_rate,100)
    assert row['if_first_normal_probability'] == Fraction(second_rate,100)
    assert row['if_first_critical_probability'] == 1


@pytest.mark.parametrize('before,after,broken',[(7,5,False),(1,0,True),(0,0,True),(7,4,False)])
def test_ambush_stability(before,after,broken):
    args = ambush_case(6,1)
    es = args['events']
    es.insert(-2,e(6,'stability_start',target_id=9,maximum=10,current=before,broken=before==0))
    es[-2]['observed_state_after'] = dict(stability=dict(command_index=1,current_before=before,broken_before=before==0,current_after=after,broken_after=broken))
    es[-2]['occurrence'] = 7
    es[-1].update(occurrence=8,trigger_hit=7)
    result = replay_damage_ledger(**args)['hits'][0]['stability_comparison']
    assert result['nominal_clamped_damage'] == min(before,2)
    assert result['observed_stability_damage'] == before-after
    assert result['exact_match'] == (before-after==min(before,2))
