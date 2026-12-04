"""Dummy validation uses only manual observations, never game access or score fitting."""
from copy import deepcopy
from decimal import Decimal
from fractions import Fraction
import json

import pytest

from gfl2tool.services.doll_combat.damage_ledger import replay_damage_ledger
from gfl2tool.services.doll_combat.dummy_validation import (
    prepare_dummy_plan, compare_dummy_runs, inspect_dummy_path_range,
)
from test_team_sequence import REV, SEQUENCE_MODEL, regular, support, turn
from test_team_followup_mechanics import member, vector, recast_parent, recast, end, maki
from test_observed_summon_callbacks import PAPA, LOTTA, spawn, attack
from test_observed_damage_callbacks import CTX
from test_combat_typed_callback_sequence import NAGANT, observed
from test_team_search import action, hit
from test_batch_search import rounds_config, round_plan


def fixture(events=None, members=None, **protocol):
    return dict(protocol=dict(stage='SYNTHETIC-dummy', game_build='SYNTHETIC', setup_label='unchanged', turns=1,
                              mode='manual_replay', damage_scope='all_recorded', coverage_confirmed=True) | protocol,
                scenario=dict(revision=REV, members=members or [member(1,1041,0)], model=SEQUENCE_MODEL,
                              tololo_initial=[], events=events or [turn(), regular(2)]))


def run(i, damage, **kw):
    return dict(run_id=i, same_setup=True, completed=True, turns=1, damage=damage, path_matches=True) | kw


def compare(args, runs):
    return compare_dummy_runs(**args, plan_token=prepare_dummy_plan(**args)['plan_token'], runs=runs)


def test_repeated_mean_and_sample_spread():
    args=fixture()
    old=deepcopy(args)
    data=[run(1,800),run(2,800),run(3,1200),run(4,800),run(5,800)]
    result=compare(args,data)
    stats=result['statistics']
    assert result['status']=='matched_replay_comparison'
    assert stats['mean']==stats['predicted_expected']==880
    assert stats['sample_sd']**2==32000 or abs(stats['sample_sd']**2-32000)<Decimal('1e-20')
    assert stats['observed_minus_predicted']==0 and stats['relative_error_percent']==0
    assert stats['prediction_inside_observed_range'] and not result['calibrated']
    assert result['critical_only_hypothesis']['variance']==25600
    assert args==old


def test_owner_and_turn_reconcile_with_support():
    args=fixture([turn(),regular(2),support(3,2),turn(4,2),regular(5)],
                 [member(1,1041,0),member(2,1027,0)],turns=2)
    ledger=prepare_dummy_plan(**args)['ledger']
    assert ledger['by_unit'][1]['all_recorded_expected']==1760
    assert ledger['by_unit'][2]['all_recorded_expected']==990
    assert ledger['by_turn'][1]['all_recorded_expected']==1870
    assert ledger['by_turn'][2]['all_recorded_expected']==880
    d1=run(1,2500,turns=2,unit_damage=[dict(id=1,damage=1600),dict(id=2,damage=900)],
           turn_damage=[dict(id=1,damage=1700),dict(id=2,damage=800)])
    d2=run(2,3050,turns=2,unit_damage=[dict(id=1,damage=1700),dict(id=2,damage=1350)],
           turn_damage=[dict(id=1,damage=2250),dict(id=2,damage=800)])
    out=compare(args,[d1,d2])
    assert out['statistics']['mean']==2775
    assert out['by_unit']['rows'][2]['mean']==1125
    assert out['by_turn']['rows'][1]['observed_minus_predicted']==105
    assert out['by_turn']['rows'][2]['mean']==800
    out=compare(args,[d1,run(2,3050,turns=2)])
    assert out['by_unit']['status']=='incomplete' and out['by_unit']['rows'] is None


def test_summon_and_typed_callback_no_double_count():
    members=[PAPA, LOTTA, dict(NAGANT,unit_id=3)]
    events=[turn(),spawn(),attack(damage_context=CTX),regular(4,u=2),observed(5,unit_id=3)]
    args=fixture(events,members)
    plan=prepare_dummy_plan(**args)
    total=plan['ledger']['total']
    cats=total['categories']
    assert cats['engine_hit']['expected_subtotal']==880
    assert cats['summon']['expected_subtotal']==567
    assert cats['callback']['expected_subtotal']==567
    assert plan['predicted_expected']==2014
    assert plan['ledger']['by_unit'][1]['all_recorded_expected']==567
    assert plan['ledger']['by_unit'][2]['all_recorded_expected']==880
    assert plan['ledger']['by_unit'][3]['all_recorded_expected']==567
    assert plan['ledger']['critical_only_hypothesis']['all_recorded']['expected']==2014
    assert plan['ledger']['hits'][-1]['occurrence']==5
    assert not plan['ledger']['full_battle_confirmed']


def test_missing_damage_not_zero_and_engine_scope_still_available():
    args=fixture([turn(),spawn(),attack(),regular(4,u=2)],[PAPA,LOTTA])
    plan=prepare_dummy_plan(**args)
    assert plan['predicted_expected'] is None and plan['ledger']['total']['modeled_subtotal']==880
    assert plan['ledger']['by_unit'][1]['modeled_subtotal'] is None
    assert plan['critical_only_hypothesis']['status']=='missing_damage'
    result=compare(args,[run(1,1000),run(2,1100)])
    assert result['statistics']['observed_minus_predicted'] is None
    assert result['statistics']['mean']==1050
    args['protocol']['damage_scope']='engine_hits'
    assert prepare_dummy_plan(**args)['predicted_expected']==880


def test_auto_never_claims_matched_prediction_and_exclusions():
    args=fixture(mode='auto')
    result=compare(args,[run(1,800,path_matches=None),run(2,1200,path_matches=False),
                         run(3,None,completed=False,turns=0),run(4,7777,same_setup=False)])
    assert result['status']=='descriptive_only' and result['attempt_count']==4
    assert result['statistics']['count']==2 and result['statistics']['mean']==1000
    assert result['statistics']['observed_minus_predicted']==120
    assert result['path_matched_count']==0 and len(result['excluded_attempts'])==2
    assert {'automatic_policy_not_modeled','path_unconfirmed_or_different','excluded_attempts_present'}<=set(result['coverage_flags'])


@pytest.mark.parametrize('change', [dict(damage=-1),dict(damage=True),dict(damage='880'),dict(completed=1),
    dict(path_matches=1),dict(turns=True),dict(turns=65),dict(unit_damage=[dict(id=1,damage=1)]),
    dict(unit_damage=[dict(id=2,damage=880)]),dict(turn_damage=[]),dict(unit_damage=[dict(id=1,damage=880,extra=0)]),
    dict(unknown=0),dict(same_setup='yes')])
def test_invalid_records(change):
    args=fixture()
    with pytest.raises(ValueError): compare(args,[run(1,880)|change])


@pytest.mark.parametrize('change',[dict(stage=''),dict(game_build=1),dict(setup_label='\n'),dict(turns=2),
    dict(turns=True),dict(mode='unknown'),dict(damage_scope='raw'),dict(coverage_confirmed=1)])
def test_invalid_protocol(change):
    with pytest.raises(ValueError): prepare_dummy_plan(**fixture(**change))


def test_token_binds_protocol_and_plan_and_order_independent_dict_keys():
    args=fixture()
    token=prepare_dummy_plan(**args)['plan_token']
    reordered=json.loads(json.dumps(args,sort_keys=True))
    assert prepare_dummy_plan(**reordered)['plan_token']==token
    args['scenario']['events'][1]['hit']['panel']['attack']=1001
    with pytest.raises(ValueError,match='토큰'): compare_dummy_runs(**args,plan_token=token,runs=[run(1,880)])
    args=fixture(setup_label='different')
    with pytest.raises(ValueError,match='토큰'): compare_dummy_runs(**args,plan_token=token,runs=[run(1,880)])


def test_sample_limits_and_zero_prediction():
    args=fixture()
    for records in ([],[run(1,880)]*2,[run(i,880) for i in range(1,202)],[run(1,None,completed=False)]):
        with pytest.raises(ValueError): compare(args,records)
    args['scenario']['events'][1]['hit']['cover_multiplier']=0
    out=compare(args,[run(1,1)])
    assert out['statistics']['predicted_expected']==0 and out['statistics']['relative_error_percent'] is None
    assert out['statistics']['sample_sd'] is None and out['status']=='descriptive_only'


def test_fixed_nominal_and_parent_coverage():
    args=fixture([turn(),vector(2,0)],[member(1,1044,0)])
    plan=prepare_dummy_plan(**args)
    assert plan['predicted_expected']==1320 and plan['ledger']['nominal_excluded']['vector_fixed']==1250
    assert 'vector_nominal_fixed_excluded' in plan['coverage_flags']
    args=fixture([turn(),recast_parent(2,0),recast(3,0),end(4)],[member(1,1052,0)])
    plan=prepare_dummy_plan(**args)
    assert 'klukai_parent_damage_excluded' in plan['coverage_flags'] and plan['predicted_expected']==1100
    args=fixture([turn(),maki(2,5)],[member(1,1034,5)])
    assert 'pending_followup' in prepare_dummy_plan(**args)['coverage_flags']


def test_path_range_only_final_leaves_and_no_auto_mean():
    a=action('a',cost=0,cooldown=0,events=[hit(1)])
    b=deepcopy(a); b['id']='b'; b['events'][0]['hit']['panel']['attack']=2000
    args=rounds_config([a,b],[round_plan([a,b]),round_plan([a,b])])
    out=inspect_dummy_path_range(scenario=args)
    assert out['ranked_paths']==4 and out['minimum_modeled']==1980 and out['maximum_modeled']==3960
    assert out['auto_expected'] is None and out['status']=='complete_supplied_paths'
    b['candidate']['other_requirements_confirmed']=None
    args=rounds_config([a,b],[round_plan([a,b])])
    out=inspect_dummy_path_range(scenario=args)
    assert out['status']=='incomplete' and out['ranked_paths']==1


def test_cli_end_to_end(tmp_path,capsys):
    from gfl2tool.cli import main
    args=fixture(mode='auto')
    path=tmp_path/'local.json'
    path.write_text(json.dumps(args))
    main(['combat-team-dummy-plan',str(path)])
    plan=json.loads(capsys.readouterr().out)
    path.write_text(json.dumps(args | dict(plan_token=plan['plan_token'],runs=[run(1,800),run(2,1200)])))
    main(['combat-team-dummy-compare',str(path)])
    out=json.loads(capsys.readouterr().out)
    assert out['status']=='descriptive_only' and Decimal(out['statistics']['mean'])==1000


def test_cumulative_turn_readings_and_monotonicity():
    args=fixture([turn(),regular(2),turn(3,2),regular(4)],turns=2)
    r=run(1,1800,turns=2,turn_cumulative=[dict(id=2,damage=1800),dict(id=1,damage=800)])
    out=compare(args,[r])
    assert out['by_turn']['rows'][1]['mean']==800 and out['by_turn']['rows'][2]['mean']==1000
    with pytest.raises(ValueError): compare(args,[r|dict(turn_cumulative=[dict(id=1,damage=1900),dict(id=2,damage=1800)])])
    with pytest.raises(ValueError): compare(args,[r|dict(turn_damage=[])])


def two_paths():
    a=action('a',cost=0,cooldown=0,events=[hit(1)])
    b=deepcopy(a)
    b['id']='b'
    b['events'][0]['hit']['panel']['attack']=2000
    return rounds_config([a,b],[round_plan([a,b])])


def test_choose_nonoptimal_path_and_replay_exactly():
    from gfl2tool.services.doll_combat.dummy_validation import select_dummy_path
    scenario=two_paths()
    protocol=fixture(mode='auto')['protocol']
    path=[dict(turn=1,unit_id=1,action_id='a')]
    original=deepcopy(scenario)
    out=select_dummy_path(scenario=scenario,path=path,protocol=protocol)
    assert out['plan']['predicted_expected']==990 and out['path_engine_delta']==990
    assert scenario==original
    with pytest.raises(ValueError): select_dummy_path(scenario=scenario,path=[dict(turn=True,unit_id=1,action_id='a')],protocol=protocol)
    scenario['rounds'][0]['actions'][0]['candidate']['other_requirements_confirmed']=False
    with pytest.raises(ValueError,match='재생'): select_dummy_path(scenario=scenario,path=path,protocol=protocol)


def test_account_path_uses_confirmed_keys_and_never_mutates_rows():
    from gfl2tool.services.doll_combat.dummy_validation import prepare_account_dummy_path
    from test_team_account import synthetic
    from test_team_resources import init
    from test_batch_search import cast_action
    b=synthetic(1021,0,None)
    old=deepcopy(b.rows)
    a=cast_action(10210701,[dict(hit(1),hit_observations=[dict(event='team_key_hit',confirmations={},guard_state={})])],cost=0,cooldown=0,name='attack')
    account=dict(revision=REV,doll_ids=[1021],model=SEQUENCE_MODEL,tololo_initial=[],events=[init(100,1,[(10210701,0)]),turn(101)],
                 rounds=[round_plan([a])],confirm_equipment=[],confirm_phenomena=[])
    out=prepare_account_dummy_path(b,account=account,path=[dict(turn=1,unit_id=1,action_id='attack')],protocol=fixture()['protocol'])
    assert out['scenario']['members']==[member(1,1021,0)]
    assert out['scenario']['events'][0]['event']=='team_key_loadout'
    assert out['plan']['predicted_expected']==990 and b.rows==old


def test_cohort_reference_weighted_by_observed_path_not_optimum():
    from gfl2tool.services.doll_combat.dummy_validation import prepare_dummy_cohort,compare_dummy_cohort
    args=dict(protocol=fixture(mode='auto')['protocol'],scenario=two_paths())
    plan=prepare_dummy_cohort(**args)
    paths=[dict(turn=1,unit_id=1,action_id=x) for x in ('a','b')]
    runs=[]
    for i,(damage,p) in enumerate(((900,0),(1000,0),(2000,1)),1):
        r=run(i,damage)
        del r['path_matches']
        runs.append(r|dict(path=[paths[p]]))
    out=compare_dummy_cohort(**args,cohort_token=plan['cohort_token'],runs=runs)
    assert out['statistics']['predicted_expected']==1320
    assert out['statistics']['mean']==1300
    assert out['statistics']['observed_minus_predicted']==-20
    assert out['conditional_reference_available'] and out['classified_count']==3
    assert [p['statistics']['count'] for p in out['path_results']]==[2,1]
    assert out['status']=='descriptive_only'
    runs[-1]['path']=None
    out=compare_dummy_cohort(**args,cohort_token=plan['cohort_token'],runs=runs)
    assert out['statistics']['mean']==1300 and out['statistics']['predicted_expected'] is None
    assert out['unclassified_run_ids']==[3] and not out['conditional_reference_available']
    runs[-1]['path']=[dict(turn=1,unit_id=1,action_id='not_supplied')]
    assert compare_dummy_cohort(**args,cohort_token=plan['cohort_token'],runs=runs)['unclassified_run_ids']==[3]


def test_cohort_blocks_uncertain_damage_scope_and_changed_token():
    from gfl2tool.services.doll_combat.dummy_validation import prepare_dummy_cohort,compare_dummy_cohort
    args=dict(protocol=fixture(mode='auto',coverage_confirmed=False)['protocol'],scenario=two_paths())
    plan=prepare_dummy_cohort(**args)
    r=run(1,900)
    del r['path_matches']
    r['path']=[dict(turn=1,unit_id=1,action_id='a')]
    out=compare_dummy_cohort(**args,cohort_token=plan['cohort_token'],runs=[r])
    assert not out['conditional_reference_available'] and 'incomplete_path_damage_scope' in out['coverage_flags']
    with pytest.raises(ValueError,match='토큰'): compare_dummy_cohort(**args,cohort_token='old',runs=[r])


def test_csv_cli_and_manual_schema(tmp_path,capsys):
    from gfl2tool.cli import main
    from gfl2tool.services.doll_combat.dummy_observation_csv import read_dummy_observation_csv,HEADER
    args=fixture(mode='auto')
    token=prepare_dummy_plan(**args)['plan_token']
    path=tmp_path/'local.json'
    csv_path=tmp_path/'local.csv'
    path.write_text(json.dumps(args|dict(plan_token=token)))
    content=','.join(HEADER)+'\n1,true,true,1,800,\n2,true,true,1,1200,false\n3,true,false,0,,\n'
    csv_path.write_bytes(content.encode('utf-8-sig'))
    main(['combat-team-dummy-compare',str(path),'--runs-csv',str(csv_path)])
    out=json.loads(capsys.readouterr().out)
    assert Decimal(out['statistics']['mean'])==1000 and out['attempt_count']==3
    assert read_dummy_observation_csv(csv_path.read_bytes())[0]['path_matches'] is None
    for bad in (b'x\n',content.replace('800','-1').encode(),content.replace('true','True').encode(),
                content.replace('800','8e2').encode(),content.replace('800','"x').encode(),b'x'*65537,b'\xff'):
        with pytest.raises(ValueError): read_dummy_observation_csv(bad)


def test_no_recorded_attack_is_not_a_zero_full_battle_prediction():
    a=action('wait',cost=0,cooldown=0,events=[])
    scenario=rounds_config([a],[round_plan([a])])
    from gfl2tool.services.doll_combat.dummy_validation import select_dummy_path
    result=select_dummy_path(scenario=scenario,path=[dict(turn=1,unit_id=1,action_id='wait')],protocol=fixture()['protocol'])
    assert result['plan']['predicted_expected'] is None
    assert 'no_recorded_attack' in result['plan']['coverage_flags']


def test_partial_key_rules_are_visible_even_if_user_confirms_scope():
    from test_team_sequence import event
    args=fixture([event(1,'team_key_loadout',unit_id=1,key_ids=[91001]),turn(2),regular(3),
                  event(4,'team_key_hit',unit_id=1,hit_occurrence=3,confirmations={},guard_state={})])
    plan=prepare_dummy_plan(**args)
    assert 'partial_key_rules_present' in plan['coverage_flags']
    assert plan['ledger']['partial_key_rules'][1]==[91001]
