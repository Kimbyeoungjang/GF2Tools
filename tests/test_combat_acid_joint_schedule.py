"""Round plan compiler, strict input binding and exact round totals."""
from copy import deepcopy
from fractions import Fraction

import pytest

from gfl2tool.services.doll_combat import acid_account_joint_experiments as joint
from test_combat_acid_account_experiments import condition
from test_combat_acid_account_auto_experiments import options
from test_owned_weapons import inventory, REV


def action(targets=None, **kwargs):
    return dict(dict(doll_id=1051, skill_position=3, kind='primary', target_ids=targets or [1]), **kwargs)


def request():
    return dict(variant_ids=['joint-1', 'current'], rounds=[[action([1,2])], [action()]],
                confirmed_comparable_schedule=True)


def plan(b, schedule, cases=None, **kwargs):
    return joint.plan_account_acid_joint_experiments(b, revision=REV, doll_ids=[1051],
        compare_intermediate=True, auto_search=options(['weapon']), cases=cases or [], schedule=schedule, **kwargs)


def prepared(b, s):
    report = plan(b,s)['joint_schedule']
    s['input_schedule_token'] = report['schedule_token']
    cases = deepcopy(report['case_templates'])
    for c in cases:
        filled = condition(b)
        c['operands'].update(filled['operands'])
        c['state'].update(filled['state'])
        c.update(confirmed_loadout=True, confirmed_no_overlap=True, other_damage_terms=[])
    return cases


def test_generation_and_order():
    b, _ = inventory()
    s = request()
    r = plan(b,s)
    p = r['joint_schedule']
    assert p['missing_input_case_ids']==list(range(1,7))
    assert r['joint_evaluation']['status']=='blocked_missing_predictions'
    assert [m['target_id'] for m in p['mapping']]==[1,2,1]*2
    assert [m['turn'] for m in p['mapping']]==[1,1,2]*2
    assert [m['variant_id'] for m in p['mapping']]==['current']*3+['joint-1']*3
    assert not p['round_totals'] and not p['automatic_battle_simulated']
    assert p['case_templates'][0]['operands']['final_attack'] is None
    s['variant_ids'].reverse()
    assert r==plan(b,s)


def test_round_totals_match_total():
    b, _ = inventory()
    s = request()
    cases = prepared(b,s)
    r = plan(b,s,cases)
    assert r['planned_count']==6
    assert r['joint_evaluation']['status']=='evaluated_research_models'
    rounds = r['joint_schedule']['round_totals']
    assert len(rounds)==4
    for v in r['joint_evaluation']['variants']:
        for model,total in v['exact_expected_totals'].items():
            assert Fraction(total)==sum(Fraction(x['exact_expected_totals'][model]) for x in rounds if x['variant_id']==v['variant_id'])


def test_partial_and_unconfirmed():
    b, _ = inventory()
    s = request()
    cases = prepared(b,s)
    r = plan(b,s,cases[:-1])
    assert r['joint_schedule']['missing_input_case_ids']==[6]
    assert not r['joint_schedule']['round_totals']
    s['confirmed_comparable_schedule']=False
    assert plan(b,s,cases)['joint_evaluation']['status']=='blocked_unconfirmed_schedule'


@pytest.mark.parametrize('modify', [lambda s:s['rounds'][0][0].update(target_ids=[2,1]),
    lambda s:s['rounds'].reverse(), lambda s:s.pop('input_schedule_token')])
def test_stale_schedule_inputs(modify):
    b, _ = inventory()
    s = request()
    cases = prepared(b,s)
    modify(s)
    with pytest.raises(ValueError,match='토큰'):
        plan(b,s,cases)


@pytest.mark.parametrize('change', [lambda c:c[0].update(variant_id='joint-1'), lambda c:c[0].update(skill_id=1),
    lambda c:c[0].update(doll_id=True), lambda c:c[1].update(case_id=1)])
def test_invalid_case_binding(change):
    b, _ = inventory()
    s = request()
    cases = prepared(b,s)
    change(cases)
    with pytest.raises(ValueError,match='연결 불일치'):
        plan(b,s,cases)


@pytest.mark.parametrize('rounds', [[[action(kind='extra')]], [[action(),action()]],
    [[action(doll_id=1052)]], [[action(skill_position=2)]], [[action([True])]], [[]], []])
def test_invalid_schedule(rounds):
    b, _ = inventory()
    s = request()
    s['rounds']=rounds
    with pytest.raises(ValueError):
        plan(b,s)


def test_extra_explicit_not_inferred():
    b, _ = inventory()
    s = request()
    s['rounds']=[[action(),action(kind='extra')]]
    r = plan(b,s)['joint_schedule']
    assert [x['kind'] for x in r['mapping']]==['primary','extra']*2
    assert not r['action_legality_confirmed'] and not r['additional_attacks_inferred']


def test_budget():
    b, _ = inventory()
    s = request()
    s['rounds']=[[action(list(range(1,17))),action(list(range(1,17)),kind='extra')]]*5
    with pytest.raises(ValueError,match='상한'):
        plan(b,s)


def test_manual_evaluation_exclusive():
    b, _ = inventory()
    with pytest.raises(ValueError,match='배타적'):
        plan(b,request(),evaluation={})


def test_schedule_tokens_bind_measurements():
    b, _ = inventory()
    s = request()
    cases = prepared(b,s)
    r = plan(b,s,cases)
    p = r['research']['cases'][0]
    sample = dict(p['observation_template'], actual_operands_confirmed=True, observed_critical=True,
                  damage_offered=p['models']['additive_floor']['exact_critical_hit'])
    assert 'additive_floor' in plan(b,s,cases,observations=[sample])['followup']['surviving_models']
    s.pop('input_schedule_token')
    s['rounds'][0][0]['target_ids'] = [2,1]
    s['input_schedule_token'] = plan(b,s)['joint_schedule']['schedule_token']
    with pytest.raises(ValueError,match='토큰'):
        plan(b,s,cases,observations=[sample])


def test_multi_actor_rank_bound_skill_mapping():
    from gf2_account_import.doll_growth_catalog import core_models
    from test_team_account import synthetic
    b,_ = inventory()
    other = synthetic(1052,0,None)
    other.rows['dolls.csv'][0]['weapon_uid'] = '987654322'
    b.rows['weapons.csv'][1].update(equipped_doll_id='1052',owner_reference_status='verified')
    other.rows['doll_progress.csv'][0].update(core_slots_present='1',core_model_reference_status='catalog_consistent',
        core_model_id=str(core_models()[1052]),core_level='60')
    other.rows['doll_core_slots.csv'] = [dict(doll_id='1052',slot=str(i),uid='0') for i in range(1,7)]
    for name, rows in other.rows.items():
        b.rows[name].extend(rows)
    s = request()
    s['rounds']=[[action(),action(doll_id=1052,skill_position=2),action(kind='extra')]]
    r=joint.plan_account_acid_joint_experiments(b,revision=REV,doll_ids=[1051,1052],compare_intermediate=True,
        auto_search=options(['weapon'],cap=4),cases=[],schedule=s)['joint_schedule']
    assert [m['skill_id'] for m in r['mapping']]==[10510501,10520401,10510501]*2
    assert [m['action_index'] for m in r['mapping']]==[1,2,3]*2


def test_cli_schedule(monkeypatch,tmp_path):
    import json
    import sys
    from tools import plan_account_acid_experiments as cli
    b,_=inventory()
    source,output=tmp_path/'input.json',tmp_path/'result.json'
    source.write_text(json.dumps(dict(revision=REV,doll_ids=[1051],compare_intermediate=True,cases=[],
                                     auto_search=options(['weapon']),schedule=request())))
    monkeypatch.setattr(cli,'read_application_session',lambda *args,**kwargs: ({},b))
    monkeypatch.setattr(sys,'argv',['planner',str(tmp_path/'account.zip'),str(source),str(output),'--joint-variants'])
    cli.main()
    assert len(json.loads(output.read_text())['joint_schedule']['case_templates'])==6
