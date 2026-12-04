"""Makiatto passive target condition and observed per-hit chain stack changes."""
from copy import deepcopy
from fractions import Fraction
from math import ceil
import pytest

from gfl2tool.services.doll_combat.sentinel_makiatto import DIRECT_EFFECT_FIELD, passive_target_effect, direct_effects
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence
from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
from test_combat_makiatto_direct import proof
from test_combat_alva_makiatto import chain
from test_team_followup_mechanics import hit


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('element',['physical','ice'])
@pytest.mark.parametrize('buff_id',[330101,330102,330201,330202])
def test_display_condition_matrix(rank,element,buff_id,did=1034):
    # Independent display table, weak/strong condition, physical/ice.
    matrix = (((4,200),(6,300),(4,200),(6,300)),
              ((4,200),(6,300),(6,200),(10,300)),
              ((4,200),(6,300),(10,300),(10,300)))
    stage = 0 if rank<3 else 1 if rank<5 else 2
    index = 2*(element=='ice') + (buff_id in (330201,330202))
    row = passive_target_effect(rank,element,buff_id)
    assert (row['displayed_stability_ignore'],row['damage_bonus_permille']) == matrix[stage][index]
    assert row['passive_skill_id'] == (10340801,10340802,10340803)[stage]
    assert row['stability_formula_confirmed'] is False


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('buff_id',[330101,330202])
@pytest.mark.parametrize('stacks',[0,2,3])
def test_chain_observations(rank,buff_id,stacks,did=1034):
    args=chain(6,rank,placement='none')
    first_after=min(3,stacks+1)
    hs=[v for v in args['events'] if v['event'] in ('makiatto_first_hit','makiatto_second_hit')]
    for i,event in enumerate(hs):
        before=stacks if i==0 else first_after
        event[DIRECT_EFFECT_FIELD]=dict(proof(attack=before),passive_target_buff_id=buff_id,chain_stacks_after=min(3,before+1))
    saved=deepcopy(args)
    result=replay_damage_ledger(**args)
    assert args==saved
    for i,row in enumerate(result['hits']):
        before=stacks if i==0 else first_after
        p=row['makiatto_direct_projection']
        assert p['attack_bonus_permille']==100*before
        attack=Fraction('1000.125')*(1+Fraction(before,10))
        bonus=Fraction(13 if buff_id==330202 or rank>=5 else 12,10)
        normal=ceil(attack*attack/(attack+1000)*bonus*(Fraction(8,5) if not rank else 1))
        assert p['after']['normal_hit']==normal if i==0 else p['conditional_critical_branches']['after']['if_first_normal']['normal_hit']==normal
        cmp=row['makiatto_direct_comparison']['chain_stack_comparison']
        assert cmp['nominal_after']==min(3,before+1) and cmp['observed_minus_nominal']==0
    assert 'makiatto_direct_research_excluded' in result['coverage_flags']
    for event in saved['events']:
        event.pop(DIRECT_EFFECT_FIELD,None)
    assert replay_team_sequence(**args)['expected_total']==replay_team_sequence(**saved)['expected_total']


@pytest.mark.parametrize('bad',[None,True,330301,[330101,330201],330101.0])
def test_invalid_target(bad,did=1034):
    with pytest.raises(ValueError): passive_target_effect(6,'ice',bad)


@pytest.mark.parametrize('bad',[True,-1,4,None])
def test_invalid_stack(bad,did=1034):
    with pytest.raises(ValueError):
        direct_effects(dict(proof(),chain_stacks_after=bad),1,hit(2,10340502,1,'ice'),[],[],2,1)


def test_physical_cannot_report_chain_gain(did=1034):
    with pytest.raises(ValueError):
        direct_effects(dict(proof(),chain_stacks_after=0),6,hit(2,10340101,6,'physical'),[],[],2,1)


@pytest.mark.parametrize('positive',[False,True])
def test_observation_disagreement_retained(positive,did=1034):
    args=chain(6,0,placement='none')
    args['events'][-2][DIRECT_EFFECT_FIELD]=dict(proof(attack=1),chain_stacks_after=0)
    if not positive:
        args['events'][-1].update(hp_lost=0,damage_offered=0)
    cmp=replay_team_sequence(**args)['hits'][0]['makiatto_direct_comparison']['chain_stack_comparison']
    assert cmp['positive_hp_or_shield_loss'] is positive
    assert cmp['nominal_after']==(2 if positive else None)
    assert cmp['observed_minus_nominal']==(-2 if positive else None)


def test_chain_discontinuous_rejected(did=1034):
    args=chain(6,1,placement='none')
    args['events'][5][DIRECT_EFFECT_FIELD]=dict(proof(),chain_stacks_after=1)
    args['events'][7][DIRECT_EFFECT_FIELD]=proof(attack=2)
    with pytest.raises(ValueError,match='스택 불일치'): replay_team_sequence(**args)
