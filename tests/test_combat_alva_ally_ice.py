"""Cross-unit Alva effects: exact projection, lifecycle and search isolation."""
from copy import deepcopy
from fractions import Fraction
from math import ceil

import pytest

from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
from gfl2tool.services.doll_combat.support_alva import SHIELD_EFFECT_BY_RANK, ALLY_ICE_FIELD, ally_ice_overlap_ids
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence
from test_combat_alva_counter import scenario
from test_combat_observed_lifecycle import instance, change
from test_team_sequence import regular
from test_team_survival import e, m, ally
from test_combat_enemy_state import loss


def case(rank, key=0, target=True, vulnerability=None, recipient_rank=0):
    args = scenario(rank)
    args['members'][1] = m(2,1041,recipient_rank)
    args['events'][1] = ally(2,1,shield=0)
    args['events'][2] = ally(3,2,shield=1875)
    args['events'][3]['instances'] = [instance(21,1750,SHIELD_EFFECT_BY_RANK[rank][0]),instance(22,125,source=2)]
    hit = regular(6,u=2,sid=10410501 if recipient_rank<4 else 10410502,rank=recipient_rank,element='ice',attack_type='area',
                  target_base_defense=1000,weakness_count=1,cover_multiplier='0.7',panel=dict(attack='1000.125',crit_rate=30,crit_damage=150))
    hit['hit']['other_effects']['damage_bonus_percent']=10
    hit[ALLY_ICE_FIELD] = dict(provider_id=1,provider_buff_id=10650501 if rank<4 else 10650502,
        confirmed_pre_effect_inputs=True,target_shield_type_observed=target,
        target_command_buff_id=106505012 if target else None,vulnerability_command_buff_id=vulnerability,
        shield_stacks=dict(key_count=key,damage_stacks=2,crit_stacks=3 if rank>=3 else None,confirmed_mapping=True))
    args['events'][-2]=hit
    return args


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('key',[0,1])
@pytest.mark.parametrize('target',[False,True])
@pytest.mark.parametrize('vulnerability',[None,106507212,106507216,106507232])
def test_ally_ice_projection(rank,key,target,vulnerability,did=1065):
    args=case(rank,key,target,vulnerability)
    before=deepcopy(args)
    state=replay_team_sequence(**args)
    row=state['hits'][0]
    projection=row['alva_ally_ice_projection']
    rate=Fraction(10+(20 if target else 0)+(6 if rank==6 else 3)+{None:0,106507212:20,106507216:20,106507232:40}[vulnerability],100)
    crit=Fraction(150+(0 if rank<3 else 6 if rank==6 else 3),100)
    attack=Fraction('1000.125')
    raw=attack*Fraction(3,5)*attack/(attack+1000)*(1+rate)*Fraction(11,10)*Fraction(7,10)
    assert projection['after']['normal_hit']==ceil(raw)
    assert projection['after']['critical_hit']==ceil(raw*crit)
    assert projection['after']['expected_damage']==Fraction(ceil(raw)*7+ceil(raw*crit)*3,10)
    assert projection['crit_rate_bonus_permille']==0
    proof=projection['shield_stack_proof']
    assert proof['exact_shield']=='1750' and proof['instances'][0]['source_id']==1
    assert Fraction(proof['damage_stacks']['exact_raw_count'])==Fraction(1750,1000-500*key)
    assert projection['provider_rank']==rank and projection['recipient_id']==2
    assert state['alva_ally_ice_comparisons'][0]['exact_observed_minus_normal']==str(500-ceil(raw))
    ledger=replay_damage_ledger(**args)
    assert ledger['hits'][0]['alva_ally_ice_projection']==projection
    assert 'alva_ally_ice_research_excluded' in ledger['coverage_flags']
    assert args==before
    del before['events'][-2][ALLY_ICE_FIELD]
    baseline=replay_team_sequence(**before)
    assert state['expected_total']==baseline['expected_total'] and row['after']==baseline['hits'][0]['after']
    assert ledger['total']['all_recorded_expected']==baseline['expected_total']['after']


@pytest.mark.parametrize('bad',['provider','provider_rank','provider_dead','recipient_dead','provider_unobserved','recipient_unobserved',
    'non_ice','self','overlap','target_type','target_missing','wrong_command','vulnerability','key','wrong_shield_rank','wrong_source',
    'missing_ledger','rank_crit','false_mapping','duplicate_shield','missing_observation','missing_offered','stale_target','fixed_damage','self_crit'])
def test_ally_ice_reject(bad,did=1065):
    args=case(0)
    es=args['events']
    h=es[-2]
    obs=h[ALLY_ICE_FIELD]
    if bad=='provider': obs['provider_id']=99
    elif bad=='provider_rank': obs['provider_buff_id']=10650502
    elif bad=='provider_dead': es[1]['hp']=0
    elif bad=='recipient_dead': es[2]['hp']=0
    elif bad=='provider_unobserved': es.pop(1)
    elif bad=='recipient_unobserved': es.pop(2)
    elif bad=='non_ice': h['hit']['element']='physical'
    elif bad=='self': obs['provider_id']=2
    elif bad=='overlap': obs['confirmed_pre_effect_inputs']=False
    elif bad=='target_type': obs['target_shield_type_observed']=1
    elif bad=='target_missing': obs['target_shield_type_observed']=False
    elif bad=='wrong_command': obs['target_command_buff_id']=106505011
    elif bad=='vulnerability': obs['vulnerability_command_buff_id']=106507215
    elif bad=='key': obs['shield_stacks']['key_count']=2
    elif bad=='wrong_shield_rank': es[3]['instances'][0]['buff_id']=10650803
    elif bad=='wrong_source': es[3]['instances'][0]['source_id']=2
    elif bad=='missing_ledger': es.pop(3)
    elif bad=='rank_crit': obs['shield_stacks']['crit_stacks']=1
    elif bad=='false_mapping': obs['shield_stacks']['confirmed_mapping']=False
    elif bad=='duplicate_shield': es[3]['instances'][1].update(buff_id=10650801,source_id=1)
    elif bad=='missing_observation': es.pop()
    elif bad=='missing_offered': del es[-1]['damage_offered']
    elif bad=='stale_target':
        es.insert(-2,regular(6,u=2,sid=10410501,element='ice',attack_type='area'))
        h['occurrence']=7
        es[-1].update(occurrence=8,trigger_hit=7)
    elif bad=='fixed_damage': h['hit']['other_effects']['fixed_damage']=1
    else: obs['self_crit_command_buff_id']=106505014
    with pytest.raises(ValueError):
        replay_team_sequence(**args)


def test_ally_recipient_rank_not_provider(did=1065):
    args=case(0,recipient_rank=6)
    row=replay_team_sequence(**args)['hits'][0]['alva_ally_ice_projection']
    assert row['crit_damage_bonus_permille']==0 and row['provider_rank']==0


def test_ally_ice_snapshot_and_second_hit(did=1065):
    args=case(6)
    es=args['events']
    es.append(e(8,'ally_shield_instances_damage',unit_id=2,hp_lost=0,changes=[change(21,1750,750)]))
    hit=deepcopy(es[5])
    hit['occurrence']=9
    hit[ALLY_ICE_FIELD]['shield_stacks'].update(damage_stacks=1,crit_stacks=1)
    es.extend([hit,dict(loss(10,9,hp=100,shield=0),damage_offered=100)])
    rows=replay_team_sequence(**args)['hits']
    assert [r['alva_ally_ice_projection']['shield_stack_proof']['exact_shield'] for r in rows]==['1750','750']
    assert [r['alva_ally_ice_projection']['damage_bonus_permille'] for r in rows]==[260,230]


def test_ally_ice_without_stack(did=1065):
    args=case(6,target=False,vulnerability=106507232)
    del args['events'][-2][ALLY_ICE_FIELD]['shield_stacks']
    args['events'].pop(3)
    row=replay_team_sequence(**args)['hits'][0]['alva_ally_ice_projection']
    assert row['shield_stack_proof'] is None and row['damage_bonus_permille']==400
    assert ally_ice_overlap_ids(row)=={106507212,106507216,106507232}


@pytest.mark.parametrize('mode',['single','round','branch'])
def test_ally_ice_search_guard(mode,did=1065):
    from gfl2tool.services.doll_combat.team_search import search_team_orders
    from gfl2tool.services.doll_combat.team_round_search import search_team_rounds
    from gfl2tool.services.doll_combat.team_branches import compare_team_branches
    args=case(0)
    with pytest.raises(ValueError,match='순위 탐색 미지원'):
        if mode=='single':
            search_team_orders(**args,actions=[],action_count=1)
        elif mode=='round':
            search_team_rounds(**args,rounds=[])
        else:
            compare_team_branches(**args,branches=[])


def test_ally_ice_other_doll(did=1065):
    args=case(6)
    args['members'][1]=m(2,1023)
    args['events'][-2]['hit']['selection']=dict(rank=0,skill_id=10230701)
    row=replay_team_sequence(**args)['hits'][0]
    projection=row['alva_ally_ice_projection']
    assert row['skill_multiplier']==Fraction(1,2)
    attack=Fraction('1000.125')
    raw=attack*Fraction(1,2)*attack/(attack+1000)*Fraction(136,100)*Fraction(11,10)*Fraction(7,10)
    assert projection['after']['normal_hit']==ceil(raw)
    assert projection['after']['critical_hit']==ceil(raw*Fraction(156,100))


def test_ally_ice_target_type_not_aggregate(did=1065):
    args=case(6,target=True)
    args['events'][4]['shield']=0
    args['events'][-1].update(hp_lost=500,shield_consumed=0)
    row=replay_team_sequence(**args)['hits'][0]['alva_ally_ice_projection']
    assert row['damage_bonus_permille']==260
    args=case(6,target=False)
    row=replay_team_sequence(**args)['hits'][0]['alva_ally_ice_projection']
    assert row['damage_bonus_permille']==60


def test_ally_ice_overlap_family(did=1065):
    args=case(6,vulnerability=106507232)
    row=replay_team_sequence(**args)['hits'][0]['alva_ally_ice_projection']
    ids=ally_ice_overlap_ids(row)
    assert {106505012,10650501,10650502,10650801,10650802,10650803,106508211,106508231,106508221,106508331,106507212,106507216,106507232} <= ids


@pytest.mark.parametrize('rank',range(7))
def test_ally_ice_two_recipients(rank,did=1065):
    args=case(rank)
    es=args['events']
    args['members'].append(m(3,1023))
    es.insert(4,ally(5,3,shield=750))
    es.insert(5,e(6,'ally_shield_instances_start',unit_id=3,instances=[instance(31,750,SHIELD_EFFECT_BY_RANK[rank][0])]))
    for n,event in enumerate(es,1):
        event['occurrence']=n
    es[-1]['trigger_hit']=es[-2]['occurrence']
    hit=deepcopy(es[-2])
    hit['occurrence']=10
    hit['hit'].update(attacker_id=3,selection=dict(rank=0,skill_id=10230701))
    hit[ALLY_ICE_FIELD]['shield_stacks'].update(damage_stacks=1,crit_stacks=1 if rank>=3 else None)
    es.extend([hit,dict(loss(11,10,hp=100,shield=0),damage_offered=100)])
    rows=replay_team_sequence(**args)['hits']
    assert [r['alva_ally_ice_projection']['shield_stack_proof']['exact_shield'] for r in rows]==['1750','750']
    assert [r['alva_ally_ice_projection']['recipient_id'] for r in rows]==[2,3]
