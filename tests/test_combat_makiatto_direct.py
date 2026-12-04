"""Makiatto direct scalar research, with optional Alva and conditional critical chain."""
from copy import deepcopy
from fractions import Fraction
from math import ceil

import pytest

from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
from gfl2tool.services.doll_combat.sentinel_makiatto import DIRECT_EFFECT_FIELD, direct_effects
from gfl2tool.services.doll_combat.sentinel_lainie import persona_research_event
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence
from test_combat_alva_makiatto import chain, ambush_case
from test_combat_makiatto_effects import effects, AMBUSH_EFFECT_FIELD
from test_combat_enemy_state import loss
from test_team_followup_mechanics import hit
from test_team_survival import e


def proof(stacks=0, attack=0, passive=False, imprint=False, high=False, boss=False, previous=None):
    return dict(confirmed_pre_effect_inputs=True,damage_stacks=stacks,previous_stack_hit=previous,
                chain_attack_stacks=attack,passive_observed=passive,imprint_observed=imprint,
                high_ground_observed=high,boss_mark_buff_id=103409084 if boss else None)


def add_keys(args):
    for event in args['events']:
        event['occurrence'] += 1
        for key in ('trigger_hit','first_hit'):
            if key in event:
                event[key] += 1
    args['events'].insert(0,e(1,'team_key_loadout',unit_id=2,key_ids=[921034,92103401]))
    hits=[r['occurrence'] for r in args['events'] if r['event'] in ('makiatto_first_hit','makiatto_second_hit')]
    for n in hits:
        args['events'].append(e(args['events'][-1]['occurrence']+1,'team_key_hit',unit_id=2,hit_occurrence=n,
                                confirmations={'921034:103409086':False},guard_state={}))


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('provider',[0,3,6])
@pytest.mark.parametrize('rate',[0,30,100])
@pytest.mark.parametrize('high',[False,True])
def test_chain_projection(rank,provider,rate,high,did=1034):
    args=chain(provider,rank,rate)
    add_keys(args)
    for event in args['events']:
        if event['event'] in ('makiatto_first_hit','makiatto_second_hit'):
            event[DIRECT_EFFECT_FIELD]=proof(4 if rank==6 else 0,2 if event['event']=='makiatto_first_hit' else 3,
                                            True,True,high,True)
    saved=deepcopy(args)
    result=replay_team_sequence(**args)
    assert args==saved
    base=Fraction('1000.125')
    p=min(Fraction(1),Fraction(rate+40,100))
    bonus=Fraction(100+30*(rank==6)+80*high+15+20+(6 if provider==6 else 3),100)
    cd=Fraction(150-10+30*high+(6 if provider==6 else 3 if provider>=3 else 0),100)
    first_atk=base*Fraction(3,2)
    first_raw=first_atk*first_atk/(first_atk+700)*bonus*(Fraction(8,5) if rank==0 else 1)
    first=result['hits'][0]['makiatto_direct_projection']
    assert first['projected_target_defense']==700
    assert first['after']['normal_hit']==ceil(first_raw)
    assert first['after']['critical_hit']==ceil(first_raw*(cd+Fraction(3,10)*(rank==0)))
    assert Fraction(first['after']['expected_damage'])==(1-p)*Fraction(first['after']['normal_hit'])+p*Fraction(first['after']['critical_hit'])
    if rank:
        a=base*Fraction(8,5)
        raw=a*a/(a+700)*bonus
        branch=result['hits'][1]['makiatto_direct_projection']['conditional_critical_branches']['after']
        assert Fraction(branch['first_critical_probability'])==p
        assert branch['if_first_normal']['normal_hit']==ceil(raw)
        assert branch['if_first_normal']['critical_hit']==ceil(raw*cd)
        assert branch['if_first_critical']['critical_hit']==ceil(raw*(cd+Fraction(4,5)))
        assert Fraction(branch['expected_damage'])==(1-p)*((1-p)*ceil(raw)+p*ceil(raw*cd))+p*ceil(raw*(cd+Fraction(4,5)))
    for event in saved['events']:
        event.pop(DIRECT_EFFECT_FIELD,None)
    assert result['expected_total']==replay_team_sequence(**saved)['expected_total']
    assert 'makiatto_direct_research_excluded' in replay_damage_ledger(**args)['coverage_flags']


@pytest.mark.parametrize('skill',[10340101,10340702])
def test_physical_after_ambush(skill,did=1034):
    args=ambush_case(6,6,False)
    es=args['events']
    es[-2][AMBUSH_EFFECT_FIELD]=effects(2,True,3)
    h=hit(2,skill,6,'physical',panel=dict(attack=1000,crit_rate=20,crit_damage=150),target_base_defense=1000)
    es.extend([e(8,'confirmed_hit',hit=h,**{DIRECT_EFFECT_FIELD:proof(3,previous=6)}),
               dict(loss(9,8,hp=100,shield=0),damage_offered=100)])
    row,=replay_team_sequence(**args)['hits']
    projection=row['makiatto_direct_projection']
    raw=500*Fraction(1225,1000)*Fraction(8 if skill==10340101 else 13,10)
    assert projection['after']['normal_hit']==ceil(raw)
    assert projection['previous_stack_hit']==6
    assert projection['damage_scoring'] is False
    es[-2][DIRECT_EFFECT_FIELD]['damage_stacks']=2
    with pytest.raises(ValueError,match='직전'):
        replay_team_sequence(**args)


@pytest.mark.parametrize('bad',['no_key','high','rank','wrong_element','missing_second','missing_first','stale','missing_offered','no_confirm','count','bool','boss','wrong_owner','fixed','chain_bypass'])
def test_reject(bad,did=1034):
    args=chain(6,1)
    es=args['events']
    first,second=es[5],es[7]
    first[DIRECT_EFFECT_FIELD]=proof()
    second[DIRECT_EFFECT_FIELD]=proof()
    s=first[DIRECT_EFFECT_FIELD]
    if bad=='no_key': s['imprint_observed']=True
    elif bad=='high': s['high_ground_observed']=True
    elif bad=='rank': s['damage_stacks']=1
    elif bad=='wrong_element': first['hit']['element']='physical'
    elif bad=='missing_second': del second[DIRECT_EFFECT_FIELD]
    elif bad=='missing_first': del first[DIRECT_EFFECT_FIELD]
    elif bad=='stale': es.pop(6)
    elif bad=='missing_offered': del es[-1]['damage_offered']
    elif bad=='no_confirm': s['confirmed_pre_effect_inputs']=False
    elif bad=='count': s['chain_attack_stacks']=4
    elif bad=='bool': s['passive_observed']=1
    elif bad=='boss': s['boss_mark_buff_id']=103409084
    elif bad=='wrong_owner': args['members'][1]['doll_id']=1041
    elif bad=='fixed': first['hit']['other_effects']['fixed_damage']=1
    else:
        first['event']='confirmed_hit'
        del first['unit_id']
    with pytest.raises(ValueError):
        replay_team_sequence(**args)


def test_research_guard(did=1034):
    assert persona_research_event({DIRECT_EFFECT_FIELD:proof()})
    assert not persona_research_event({'event':'confirmed_hit'})


def test_reject_physical_chain_stacks(did=1034):
    with pytest.raises(ValueError):
        direct_effects(proof(attack=1),6,hit(2,10340101,6,'physical'),[],[],2,1)
