"""Alva observed counters and shield enhancement hypotheses."""
from copy import deepcopy
from fractions import Fraction

import pytest

from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
from gfl2tool.services.doll_combat.support_alva import SHIELD_EFFECT_BY_RANK
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence, SEQUENCE_MODEL
from test_combat_shield_conversion import alva_case
from test_team_survival import REV, m, ally, e
from test_team_sequence import turn
from test_combat_enemy_state import start, loss
from test_combat_observed_lifecycle import instance


def counter(n, rank, action=1, target=9, **kw):
    return e(n, 'alva_counter_observed', unit_id=1, target_id=target, skill_id=106505111,
             buff_id=10650501 if rank<4 else 10650502, enemy_action_id=action, distance=8,
             effective_attack='1000.125', activation_observed=True, before_enemy_attack=True) | kw


def scenario(rank):
    return dict(revision=REV, members=[m(1,1065,rank),m(2,1022)], model=SEQUENCE_MODEL, tololo_initial=[],
                events=[turn(), ally(2,1), ally(3,2), e(4,'ally_shield_instances_start',unit_id=2,instances=[]),
                        start(5, hp=1000, shield=200), counter(6,rank), dict(loss(7,6,hp=400,shield=100),damage_offered=500)])


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('research',[False,True])
def test_counter_rank(rank,research,did=1065):
    args=scenario(rank)
    if research:
        args['events'][-2]['damage_context']=dict(target_defense=1000,weakness_count=0,cover_multiplier=1,
              crit_rate_percent=0,crit_damage_percent=150,damage_bonus_percent=0)
    original=deepcopy(args)
    result=replay_team_sequence(**args)
    receipt=result['observed_callback_attacks'][0]
    assert Fraction(receipt['nominal_attack_component'])==Fraction('1000.125')*Fraction(3,5)
    assert receipt['nominal_stability_damage']==4 and receipt['used_this_turn']==1
    assert receipt['conversion_formula_id']==(106505015 if rank<4 else 106505025)
    assert result['enemy_hit_receipts'][0]['hit_kind']=='alva_counter_observed'
    assert result['expected_total']==dict(before=0,after=0)
    assert result['observed_attack_damage_summary']['direct_after_plus_all_observed_modeled'] is None
    assert 'modeled_damage' not in receipt and args==original
    assert bool(result.get('alva_counter_damage_comparisons'))==research
    ledger=replay_damage_ledger(**args)
    assert ledger['total']['all_recorded_expected'] is None
    assert ledger['hits'][0]['expected_damage'] is None


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('ids',[[106508014],[106508024],[106509083],[106508014,106509083],[106508024,106509083]])
def test_counter_shield_boost(rank,ids,did=1065):
    args=scenario(rank)
    fid=106505015 if rank<4 else 106505025
    args['events'].append(e(8,'ally_shield_instance_grant',unit_id=2,instance=instance(11,200,buff=SHIELD_EFFECT_BY_RANK[rank][0]),amount_before=0,
                            nominal_from_previous_hit=dict(formula_id=fid,initial_attack=1000,confirmed_mapping=True,
                                enhancement_observation=dict(command_buff_ids=ids,activation_observed=True))))
    result=replay_team_sequence(**args)
    comp=result['shield_instance_ledger']['transitions'][-1]['nominal_comparison']['alva_conversion']
    rates={106508014:300,106508024:500,106509083:800}
    mul=Fraction(1)
    for bid in ids:
        mul*=1+Fraction(rates[bid],1000)
    add=1+Fraction(sum(rates[b] for b in ids),1000)
    nominal=Fraction(500)*Fraction(2 if rank<4 else 3,10)
    boost=comp['enhancement_comparison']
    for basis in ('offered','applied'):
        for name,factor in [('additive',add),('multiplicative',mul)]:
            row=boost['candidates'][basis+'_'+name]
            assert Fraction(row['exact_capped_gain'])==nominal*factor
            assert Fraction(row['exact_error'])==200-nominal*factor
    assert not boost['stacking_confirmed'] and not boost['damage_scoring']


@pytest.mark.parametrize('bad',['rank','skill','distance','false','phase','dead','missing_hit','no_offered','stale','duplicate','fourth','wrong_formula','bool_id'])
def test_counter_reject(bad,did=1065):
    args=scenario(4)
    events=args['events']
    c=events[-2]
    if bad=='rank': c['buff_id']=10650501
    elif bad=='skill': c['skill_id']=10650501
    elif bad=='distance': c['distance']=9
    elif bad=='false': c['activation_observed']=False
    elif bad=='phase': c['before_enemy_attack']=False
    elif bad=='dead': events[1]['hp']=0
    elif bad=='missing_hit': events.pop()
    elif bad=='no_offered': del events[-1]['damage_offered']
    elif bad=='stale': events.insert(-1,counter(7,4,2)); events[-1]['occurrence']=8
    elif bad=='bool_id': c['enemy_action_id']=True
    elif bad=='duplicate': events.extend([counter(8,4),dict(loss(9,8,hp=100,shield=0),damage_offered=100)])
    elif bad=='fourth':
        for i in range(3):
            events.extend([counter(8+2*i,4,i+2),dict(loss(9+2*i,8+2*i,hp=100,shield=0),damage_offered=100)])
    else:
        events.append(e(8,'ally_shield_instance_grant',unit_id=2,instance=instance(11,100,buff=10650802),amount_before=0,
                        nominal_from_previous_hit=dict(formula_id=106504122,initial_attack=1000,confirmed_mapping=True)))
    with pytest.raises(ValueError):
        replay_team_sequence(**args)


def test_counter_turn_reset(did=1065):
    args=scenario(0)
    args['events'].extend([counter(8,0,2),dict(loss(9,8,hp=1,shield=0),damage_offered=1),
                           counter(10,0,3),dict(loss(11,10,hp=1,shield=0),damage_offered=1),turn(12,2),
                           counter(13,0),dict(loss(14,13,hp=1,shield=0),damage_offered=1)])
    rows=replay_team_sequence(**args)['observed_callback_attacks']
    assert [r['used_this_turn'] for r in rows]==[1,2,3,1]


@pytest.mark.parametrize('ids', [[],[106508014,106508024],[106509083,106509083],[1],[True], '106509083'])
def test_enhancement_reject(ids,did=1065):
    args=alva_case(6,106505025)
    args['events'][-1]['nominal_from_previous_hit']['enhancement_observation']=dict(command_buff_ids=ids,activation_observed=True)
    with pytest.raises(ValueError):
        replay_team_sequence(**args)


def test_enhancement_cap(did=1065):
    args=alva_case(6,106505025,old=2999,after=3000,two=False)
    args['events'][-1]['nominal_from_previous_hit']['enhancement_observation']=dict(command_buff_ids=[106508014,106509083],activation_observed=True)
    result=replay_team_sequence(**args)
    boost=result['shield_instance_ledger']['transitions'][-1]['nominal_comparison']['alva_conversion']['enhancement_comparison']
    assert not boost['distinguishable'] and all(r['exact_match'] for r in boost['candidates'].values())


def test_counter_stability(did=1065):
    args=scenario(0)
    es=args['events']
    es.insert(-2,e(6,'stability_start',target_id=9,maximum=10,current=7,broken=False))
    es[-2]['occurrence']=7
    es[-2]['observed_state_after']=dict(stability=dict(command_index=1,current_before=7,broken_before=False,current_after=3,broken_after=False))
    es[-1].update(occurrence=8,trigger_hit=7)
    result=replay_team_sequence(**args)
    assert result['stability_states'][9]['current']==3
    assert result['stability_receipts'][0]['nominal_receipt']['raw_value']==4
    assert replay_damage_ledger(**args)['hits'][0]['alva_counter_reference']['nominal_stability_damage']==4
    es[-2]['observed_state_after']['stability']['command_index']=0
    with pytest.raises(ValueError):
        replay_team_sequence(**args)


@pytest.mark.parametrize('mode',['single','round','branch'])
def test_counter_search_guard(mode,did=1065):
    from gfl2tool.services.doll_combat.team_search import search_team_orders
    from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
    from gfl2tool.services.doll_combat.team_branches import compare_team_branches
    args=scenario(0)
    with pytest.raises(ValueError,match='순위 탐색 미지원'):
        if mode=='single':
            search_team_orders(**args,actions=[],action_count=1)
        elif mode=='round':
            search_team_rounds(**args,rounds=[])
        else:
            compare_team_branches(**args,branches=[])
