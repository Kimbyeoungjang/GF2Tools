"""Welrod self-damage and repeatable compound damage comparisons."""
from copy import deepcopy
from fractions import Fraction
import json

import pytest

from gfl2tool.services.doll_combat.team_sequence import replay_team_sequence
from gfl2tool.services.doll_combat.dummy_validation import prepare_dummy_plan
from gfl2tool.services.doll_combat.dummy_hit_validation import compare_dummy_hits
from test_combat_hit_records import welrod_case
from test_combat_persona_lifecycle import scenario, formula
from test_combat_compound_damage import context
from test_combat_named_records import lainie_args
from test_combat_dummy_validation import fixture
from test_combat_dummy_hit_validation import obs
from test_team_survival import e


def action_end_case(rank, instance, before, amount, offered):
    args, rec, _ = welrod_case(instance, 'hp_lost')
    args['members'][0]['rank'] = rank
    rec['transitions'][0].update(amount=before, after=before)
    row = rec['transitions'][1]
    del row['hurt_source']
    row.update(before=before, amount=amount, after=str(Fraction(before)-Fraction(amount)),
               operation='consume' if Fraction(amount) else 'observe', action_end_comparison=dict(
                   damage_before_hp_shield_cap=offered, confirmed_action_end_self_damage=True))
    return args, rec


@pytest.mark.parametrize('rank', range(7))
@pytest.mark.parametrize('instance', [False, True])
@pytest.mark.parametrize('before,amount,offered', [(2000,200,200), (2000,190,200), ('2000.125','200.0125','200.0125'), (2000,0,140)])
def test_welrod_self_damage(rank, instance, before, amount, offered, did=1063):
    args, rec = action_end_case(rank, instance, before, amount, offered)
    # Decimal string rather than rational expression, as required by replay input.
    from decimal import Decimal
    remaining = Fraction(before)-Fraction(amount)
    rec['transitions'][1]['after'] = str(Decimal(remaining.numerator)/Decimal(remaining.denominator))
    saved = deepcopy((args, rec))
    result = replay_team_sequence(**args, record_observations=rec)
    comp = result.pop('record_formula_ledger')['transitions'][1]['action_end_comparison']
    expected = Fraction(before)/10
    assert Fraction(comp['exact_nominal_consumption']) == expected
    assert Fraction(comp['exact_consumption_error']) == Fraction(amount)-expected
    assert Fraction(comp['exact_damage_error']) == Fraction(offered)-expected
    assert Fraction(comp['exact_applied_damage']) == 130
    assert Fraction(comp['exact_unapplied_damage']) == Fraction(offered)-130
    assert comp['consumption_match'] == (Fraction(amount)==expected)
    assert comp['offered_damage_match'] == (Fraction(offered)==expected)
    assert not comp['activation_confirmed'] and not comp['damage_scoring']
    assert result == replay_team_sequence(**args) and (args, rec) == saved


@pytest.mark.parametrize('bad',['unconfirmed','offered_below_applied','negative','wrong_event','wrong_doll','wrong_operation','double_formula','double_scope','enemy_attacker'])
def test_welrod_action_end_reject(bad, did=1063):
    args, rec = action_end_case(0, False, 2000, 200, 200)
    row=rec['transitions'][1]
    spec=row['action_end_comparison']
    if bad=='unconfirmed':
        spec['confirmed_action_end_self_damage']=False
    elif bad=='offered_below_applied':
        spec['damage_before_hp_shield_cap']=129
    elif bad=='negative':
        spec['damage_before_hp_shield_cap']=-1
    elif bad=='wrong_event':
        row['after_occurrence']=2
    elif bad=='wrong_doll':
        args['members'][0]['doll_id']=1022
    elif bad=='wrong_operation':
        row.update(operation='gain', after=2200)
    elif bad=='double_formula':
        row['formula_comparison']=dict(formula_id=106307121,other_operands={'2:1:10630702':1},confirmed_mapping=True)
    elif bad=='double_scope':
        rec['transitions'].insert(1,dict(rec['transitions'][0],record_scope_id=9))
        rec['transitions'].append(dict(row,record_scope_id=9))
    elif bad=='enemy_attacker':
        from test_combat_enemy_state import start
        args['events'].insert(2,dict(start(),occurrence=3))
        args['events'][-1]['observed_enemy_attacker_id']=9
    with pytest.raises(ValueError):
        replay_team_sequence(**args, record_observations=rec)


def research_case(rank=0, persona=False, defense=1000):
    args=scenario(rank) if persona else lainie_args(rank,10580101)
    if not persona:
        args['events'].pop()
    info=formula(105801011 if persona else 10580101)
    info['damage_context']=dict(context(defense),hypothesis='compare_hp_attenuation')
    args['events'][5 if persona else 2]['persona_observation' if persona else 'formula_observation']=info
    protocol=fixture()['protocol']
    plan=prepare_dummy_plan(protocol=protocol,scenario=args)
    hit=6 if persona else 3
    model=plan['ledger']['hits'][0]['compound_damage_comparison']['model']
    return dict(protocol=protocol,scenario=args,plan_token=plan['plan_token']),hit,model


@pytest.mark.parametrize('rank',range(7))
@pytest.mark.parametrize('persona',[False,True])
@pytest.mark.parametrize('defense',[0,1000,4000])
def test_repeated_hypotheses(rank, persona, defense, did=1058):
    args,hit,model=research_case(rank,persona,defense)
    alt=model['alternatives'][0]
    samples=[obs(hit,int(model['normal_hit']),False,1),obs(hit,int(alt['critical_hit']),True,2),
             obs(hit,int(model['normal_hit'])+1,None,3)]
    saved=deepcopy((args,samples))
    result=compare_dummy_hits(**args,observations=samples,research_damage_offered_confirmed=True)
    research=result.pop('research_hypothesis_comparison')
    assert research['compared_count']==3 and research['unknown_critical_count']==1
    assert research['informative_count']==(3 if defense else 0)
    for key,candidate in [('whole_component_atk_defense',model),(alt['hypothesis'],alt)]:
        expected=[abs(samples[0]['damage']-candidate['normal_hit']),abs(samples[1]['damage']-candidate['critical_hit']),
                  min(abs(samples[2]['damage']-candidate[f]) for f in ('normal_hit','critical_hit'))]
        summary=research['hypotheses'][key]
        assert Fraction(summary['exact_mean_nearest_absolute_error'])==Fraction(sum(expected))/3
        assert summary['exact_match_count']==expected.count(0)
    assert not research['hypothesis_confirmed'] and not research['optimizer_changed']
    assert result==compare_dummy_hits(**args,observations=samples)
    assert result['status_counts']['missing_model']==3
    assert (args,samples)==saved


@pytest.mark.parametrize('bad',['wrong_token','duplicate','invalid_flag','no_research','auto','scope'])
def test_research_reject(bad,did=1058):
    args,hit,model=research_case()
    samples=[obs(hit,int(model['normal_hit']))]
    flag=True
    if bad=='wrong_token':
        args['plan_token']='wrong'
    elif bad=='duplicate':
        samples.append(samples[0])
    elif bad=='invalid_flag':
        flag=1
    elif bad=='no_research':
        args=fixture()
        args['plan_token']=prepare_dummy_plan(**args)['plan_token']
        samples=[obs()]
    elif bad in ('auto','scope'):
        args['protocol']['mode' if bad=='auto' else 'damage_scope']='auto' if bad=='auto' else 'engine_hits'
        args['plan_token']=prepare_dummy_plan(protocol=args['protocol'],scenario=args['scenario'])['plan_token']
    with pytest.raises(ValueError):
        compare_dummy_hits(**args,observations=samples,research_damage_offered_confirmed=flag)


def test_research_cli(tmp_path,capsys,did=1058):
    from gfl2tool.cli import main
    args,hit,model=research_case()
    args.update(observations=[obs(hit,int(model['normal_hit']))],research_damage_offered_confirmed=True)
    path=tmp_path/'synthetic.json'
    path.write_text(json.dumps(args))
    main(['combat-team-dummy-hit-compare',str(path)])
    result=json.loads(capsys.readouterr().out)
    assert result['research_hypothesis_comparison']['compared_count']==1
