"""Exact absorption cap and alternative attenuation; observations never change scores."""
from copy import deepcopy
from fractions import Fraction
from math import ceil

import pytest

from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence
from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
from test_combat_compound_formulas import calc
from test_combat_formula_ledger import scenario as ledger_scenario, query, REV
from test_combat_hit_records import welrod_case
from test_combat_compound_damage import context
from test_combat_persona_lifecycle import scenario, formula
from test_combat_named_records import lainie_args
from gfl2tool.services.doll_combat.formula_ledger import calculate_formula_ledger


@pytest.mark.parametrize('rank', range(7))
@pytest.mark.parametrize('values', [(2000,4500,3000),(4000,10000,1000),('1000.125','2000.25','3000.125'),(0,0,0)])
def test_welrod_raw_cap(rank, values, did=1063):
    a,h,i=map(Fraction,values)
    fid=106308012 if rank<2 else 106308022
    assert calc(did,fid,values,rank)==min(a*750*(1 if rank<2 else 2)+h*1250*(1 if rank<2 else 2),i*8000)


@pytest.mark.parametrize('rank', range(7))
@pytest.mark.parametrize('key', [0,1])
def test_welrod_rate(rank,key,did=1063):
    assert calc(did,106308011,[key],rank)==700+key*200


@pytest.mark.parametrize('rank',range(7))
def test_welrod_cap_ledger(rank,did=1063):
    args=ledger_scenario(did,rank)
    args['initial_units'][0]['attributes']['initial_max_hp']=3000
    fid=106308012 if rank<2 else 106308022
    args['queries']=[query(fid,0,{'actor':1},current=[dict(unit_id=1,after_occurrence=0,
                  attributes={'current_attack':2000,'current_max_hp':4500})])]
    out=calculate_formula_ledger(**args)['queries'][0]
    assert Fraction(out['exact_raw_fraction'])==7125000*(1 if rank<2 else 2)
    assert out['operand_provenance']['1:max_hp,0']['kind']=='pinned_initial_basis'
    args['queries'][0]['formula_id']=106308022 if rank<2 else 106308012
    with pytest.raises(ValueError):
        calculate_formula_ledger(**args)


def absorb_spec(key=0,damage='1000.125',hp=4500):
    return dict(start_attack=2000,start_max_hp=hp,initial_max_hp=3000,key_count=key,
                damage_before_absorption=damage,confirmed_start_and_hit=True)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('instance',[False,True])
@pytest.mark.parametrize('key',[0,1])
@pytest.mark.parametrize('before,damage',[(200,'1000.125'),(7000,1000),(30000,2000)])
def test_welrod_absorption(rank,instance,key,before,damage,did=1063):
    args,rec,_=welrod_case(instance,'hp_lost')
    args['members'][0]['rank']=rank
    row=rec['transitions'][1]
    del row['hurt_source']
    row.update(before=before,amount=30,after=before+30,absorption_comparison=absorb_spec(key,damage))
    rec['transitions'][0].update(amount=before,after=before)
    saved=deepcopy(rec)
    replay=replay_team_sequence(**args,record_observations=rec)
    ledger=replay.pop('record_formula_ledger')
    result=ledger['transitions'][1]['absorption_comparison']
    cap=7125*(1 if rank<2 else 2)
    gain=min(max(0,cap-before),Fraction(damage)*Fraction(7+2*key,10))
    assert Fraction(result['exact_cap'])==cap
    assert Fraction(result['exact_nominal_gain'])==gain
    assert Fraction(result['exact_observed_minus_nominal'])==30-gain
    assert result['cap_already_exceeded']==(before>cap)
    assert not result['damage_scoring'] and not result['runtime_binding_confirmed']
    assert replay==replay_team_sequence(**args) and rec==saved


@pytest.mark.parametrize('bad',['key','confirm','negative','zero_hp','wrong_event','double_source','wrong_owner'])
def test_absorption_invalid(bad,did=1063):
    args,rec,_=welrod_case(False,'hp_lost')
    row=rec['transitions'][1]
    source=row.pop('hurt_source')
    row['absorption_comparison']=spec=absorb_spec()
    if bad=='key': spec['key_count']=2
    elif bad=='confirm': spec['confirmed_start_and_hit']=False
    elif bad=='negative': spec['damage_before_absorption']=-1
    elif bad=='zero_hp': spec['initial_max_hp']=0
    elif bad=='wrong_event': row['after_occurrence']=2
    elif bad=='double_source': row['hurt_source']=source
    elif bad=='wrong_owner': args['members'][0]['doll_id']=1022
    with pytest.raises(ValueError):
        replay_team_sequence(**args,record_observations=rec)


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('persona',[False,True])
@pytest.mark.parametrize('defense',[0,1000,4000])
def test_hp_hypotheses(rank,persona,defense,did=1058):
    args=scenario(rank) if persona else lainie_args(rank,10580101)
    obs=formula(105801011 if persona else 10580101)
    obs['damage_context']=dict(context(defense),hypothesis='compare_hp_attenuation')
    args['events'][5 if persona else 2]['persona_observation' if persona else 'formula_observation']=obs
    ledger=replay_damage_ledger(**args)
    hit=next(r for r in ledger['hits'] if r['occurrence']==(6 if persona else 3))
    comp=hit['compound_damage_comparison']
    model=comp['model']
    hp=Fraction(600)
    attack=Fraction('2000.125')
    nominal=attack*Fraction(125,100)+hp
    mult=Fraction(5,4)*Fraction(6,5)*Fraction(3,4)
    exact=(nominal-hp)*attack/(attack+defense)*mult+hp*mult
    alternative=model['alternatives'][0]
    assert Fraction(alternative['exact_before_rounding'])==exact
    assert alternative['normal_hit']==ceil(exact)
    assert alternative['critical_hit']==ceil(exact*Fraction(7,4))
    assert Fraction(comp['alternative_comparisons'][0]['exact_observed_minus_normal'])==Fraction(comp['observed_damage_offered'])-ceil(exact)
    assert hit['expected_damage'] is None and ledger['total']['all_recorded_expected'] is None
    assert not comp['hypothesis_confirmed'] and not model['damage_scoring']


def test_absorption_at_cap_observe(did=1063):
    args,rec,_=welrod_case(False,'hp_lost')
    row=rec['transitions'][1]
    del row['hurt_source']
    rec['transitions'][0].update(amount=7125,after=7125)
    row.update(before=7125,amount=0,after=7125,operation='observe',absorption_comparison=absorb_spec())
    out=replay_team_sequence(**args,record_observations=rec)['record_formula_ledger']['transitions'][1]['absorption_comparison']
    assert out['exact_match'] and out['exact_nominal_gain']=='0'


@pytest.mark.parametrize('change_start',[False,True])
def test_absorption_pinned_start(change_start,did=1063):
    args,rec,_=welrod_case(False,'hp_lost')
    row=rec['transitions'][1]
    del row['hurt_source']
    row['absorption_comparison']=absorb_spec()
    args['events'].append(dict(args['events'][-1],occurrence=5))
    next_row=dict(row,after_occurrence=5,before=row['after'],after=row['after']+30,
                  absorption_comparison=absorb_spec(hp=5000 if change_start else 4500))
    rec['transitions'].append(next_row)
    if change_start:
        with pytest.raises(ValueError,match='전투 시작 능력치'):
            replay_team_sequence(**args,record_observations=rec)
    else:
        assert len(replay_team_sequence(**args,record_observations=rec)['record_formula_ledger']['transitions'])==3


@pytest.mark.parametrize('hp,defense',[(0,1000),(600,0),(600,1000)])
def test_hypothesis_matches_are_arithmetic_only(hp,defense,did=1058):
    from gfl2tool.services.doll_combat.compound_damage_research import compare_compound_damage, compare_observation
    ctx=dict(context(defense),hypothesis='compare_hp_attenuation')
    model=compare_compound_damage(2000,2500+hp,ctx,hp_component=hp)
    result=compare_observation(model,dict(trigger_hit=1,unit_id=1,target_id=9,observed_damage_offered=model['normal_hit']))
    assert {'hypothesis':'whole_component_atk_defense','critical':False} in result['arithmetic_matches']
    assert ({'hypothesis':'hp_component_bypasses_defense','critical':False} in result['arithmetic_matches'])==(hp==0 or defense==0)
    assert not result['hypothesis_confirmed']


def test_alternative_requires_lainie_components(did=1084):
    from test_combat_team_mirages import colphne
    args=colphne(6)
    args['events'][2]['observation']['damage_context']=dict(context(),hypothesis='compare_hp_attenuation')
    with pytest.raises(ValueError):
        replay_team_sequence(**args)
