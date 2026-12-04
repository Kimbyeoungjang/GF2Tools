"""Opt-in compound model comparisons and Alva observed stack boundaries."""
from copy import deepcopy
from fractions import Fraction
from math import ceil

import pytest

from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence
from gfl2tool.services.doll_combat.sentinel_lainie import PERSONA_ATTACK_PAIRS, PERSONA_ATTACK_FORMULAS, DIRECT_COMPOUND_SKILLS
from test_combat_persona_lifecycle import scenario, formula
from test_combat_named_records import lainie_args, alva_args
from test_combat_team_mirages import colphne
from test_combat_persona_linked_attacks import release_scenario


def context(defense=1000):
    return dict(target_defense=defense, weakness_count=2, cover_multiplier='0.75', crit_rate_percent=35,
                crit_damage_percent=175, damage_bonus_percent=25, confirmed_final_inputs=True,
                hypothesis='whole_component_atk_defense')


def verify(args, attack, nominal, hit):
    saved=deepcopy(args)
    ledger=replay_damage_ledger(**args)
    row=next(r for r in ledger['hits'] if r['occurrence']==hit)
    comp=row['compound_damage_comparison']
    model=comp['model']
    exact=nominal*attack/(attack+1000)*Fraction(5,4)*Fraction(6,5)*Fraction(3,4)
    assert Fraction(model['exact_before_rounding'])==exact
    assert model['normal_hit']==ceil(exact)
    assert model['critical_hit']==ceil(exact*Fraction(7,4))
    assert Fraction(model['expected_damage'])==ceil(exact)*Fraction(65,100)+ceil(exact*Fraction(7,4))*Fraction(35,100)
    assert Fraction(comp['exact_observed_minus_normal'])==Fraction(comp['observed_damage_offered'])-ceil(exact)
    assert not model['final_damage_confirmed'] and not comp['damage_scoring']
    assert row['expected_damage'] is None and ledger['total']['all_recorded_expected'] is None
    assert args==saved


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('slot',range(6))
def test_persona_comparison(rank,slot,did=1058):
    args=scenario(rank)
    sid=list(PERSONA_ATTACK_PAIRS[rank].values())[slot]
    fid=PERSONA_ATTACK_FORMULAS[sid]
    obs=formula(fid)
    obs['damage_context']=context()
    area=fid in (105805011,105805031)
    if area:
        obs['operands']['2:1:105805013']=4
    args['events'][5].update(skill_id=sid,persona_observation=obs)
    attack=Fraction('2000.125')
    base={105801011:8,105805011:14,105805031:16,105807011:12}[fid]
    nominal=attack*(base+Fraction(9,2)-(6 if area else 0))/10+600
    verify(args,attack,nominal,6)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('slot',range(3))
def test_direct_comparison(rank,slot,did=1058):
    sid=[10580101,10580501 if rank<2 else 10580502 if rank<6 else 10580503,10580701][slot]
    args=lainie_args(rank,sid)
    obs=formula(DIRECT_COMPOUND_SKILLS[sid])
    obs['damage_context']=context()
    args['events'][2]['formula_observation']=obs
    attack=Fraction('2000.125')
    base=[8,16 if rank==6 else 14,12][slot]
    verify(args,attack,attack*(base+Fraction(9,2))/10+600,3)


@pytest.mark.parametrize('rank',range(7))
def test_collapse_comparison(rank,did=1084):
    args=colphne(rank)
    args['events'][2]['observation']['damage_context']=context()
    attack=Fraction('1000.125')
    verify(args,attack,attack*(6 if rank<3 else 7),3)


@pytest.mark.parametrize('case',['unconfirmed','wrong_hypothesis','negative_defense','bad_crit','extra','zero_attack','named_release'])
def test_compound_reject(case,did=1058):
    args=release_scenario(0,False) if case=='named_release' else scenario()
    obs=args['events'][2]['formula_observation'] if case=='named_release' else args['events'][5]['persona_observation']
    obs['damage_context']=context()
    ctx=obs['damage_context']
    if case=='unconfirmed':
        ctx['confirmed_final_inputs']=False
    elif case=='wrong_hypothesis':
        ctx['hypothesis']='confirmed'
    elif case=='negative_defense':
        ctx['target_defense']=-1
    elif case=='bad_crit':
        ctx['crit_damage_percent']=99
    elif case=='extra':
        ctx['fixed_damage']=1
    elif case=='zero_attack':
        obs['operands']['1:pow,1']=0
    with pytest.raises(ValueError):
        replay_team_sequence(**args)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('fid',[10650821,10650822])
@pytest.mark.parametrize('observed',[1,2,3])
def test_alva_stack_comparison(rank,fid,observed,did=1065):
    args,obs=alva_args(rank,fid)
    shield=10650801 if rank<3 else 10650802 if rank<6 else 10650803
    args['events'][3]['instance']['buff_id']=shield
    bid=(106508211 if rank<6 else 106508231) if fid==10650821 else (106508221 if rank<6 else 106508331)
    obs['queries'][1]['alva_stack_observation']=dict(observed_stacks=observed,command_buff_id=bid,activation_observed=True)
    if rank<3 and fid==10650822:
        with pytest.raises(ValueError):
            replay_team_sequence(**args,formula_observations=obs)
        return
    row=replay_team_sequence(**args,formula_observations=obs)['formula_ledger']['queries'][1]['shield_stack_comparison']
    rate=(15 if rank<6 else 30) if fid==10650821 else (10 if rank<6 else 20)
    assert row['nominal_observed_bonus_permille']==observed*rate
    assert row['matches_floor']==(observed==1) and row['matches_ceil']==(observed==2)
    assert Fraction(row['exact_observed_minus_raw'])==observed-Fraction('1.7505')
    assert not row['rounding_confirmed'] and not row['damage_scoring']


@pytest.mark.parametrize('case',['wrong_buff','no_proof','not_observed','wrong_command','empty_positive'])
def test_alva_stack_reject(case,did=1065):
    args,obs=alva_args(6)
    args['events'][3]['instance']['buff_id']=10650803
    q=obs['queries'][0 if case=='empty_positive' else 1]
    q['alva_stack_observation']=dict(observed_stacks=1,command_buff_id=106508231,activation_observed=True)
    if case=='wrong_buff':
        args['events'][3]['instance']['buff_id']=10650801
    elif case=='no_proof':
        del q['special_shield_from_instances']
    elif case=='not_observed':
        q['alva_stack_observation']['activation_observed']=False
    elif case=='wrong_command':
        q['alva_stack_observation']['command_buff_id']=106508211
    with pytest.raises(ValueError):
        replay_team_sequence(**args,formula_observations=obs)


@pytest.mark.parametrize('rank',range(7))
def test_colphne_summon_comparison(rank,did=1084):
    from test_combat_mirage_lifecycle import spawn
    from test_combat_team_mirages import wrap
    from test_combat_enemy_state import start, loss
    args=colphne(rank)
    obs=spawn(1084,rank)
    obs.update(trigger='marked_death_summon',skill_id=obs['skill_id']+1)
    args['events'][4]['observation']=obs
    args['events'].extend([start(6,target=21),wrap(7,dict(event='summon_basic',instance_id=10,target_id=21,
        skill_id=10840121,attack='1000.125',activation_observed=True,damage_context=context())),
        dict(loss(8,7,21,hp=100,shield=20),damage_offered=120)])
    attack=Fraction('1000.125')
    verify(args,attack,attack*Fraction(4,5),7)


@pytest.mark.parametrize('attack,nominal,defense', [('1','1',0), ('1','1.0000000000000000000000000001',0),
    ('2','0',3), ('1','0.000000000000000000000001',1)])
def test_exact_research_rounding(attack,nominal,defense):
    from gfl2tool.services.doll_combat.compound_damage_research import compare_compound_damage
    ctx=context(defense)
    ctx.update(weakness_count=0,cover_multiplier=1,damage_bonus_percent=0,crit_damage_percent=200)
    row=compare_compound_damage(attack,nominal,ctx)
    exact=Fraction(attack)*Fraction(nominal)/(Fraction(attack)+defense)
    assert Fraction(row['exact_before_rounding'])==exact
    assert row['normal_hit']==ceil(exact)
    assert row['critical_hit']==ceil(exact*2)
