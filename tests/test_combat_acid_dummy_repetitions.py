"""Conditional sample-size and exact binomial rule regression."""
from fractions import Fraction as F
from math import comb
from copy import deepcopy
import json

import pytest

from gfl2tool.services.doll_combat.acid_dummy_repetitions import _design, _exclusive, _threshold, repetition_options, plan_repetitions
from gfl2tool.services.doll_combat.acid_dummy_experiments import _score_plans, prepare_acid_experiment_plan
from test_combat_acid_dummy_experiments import synthetic, deterministic, experiment_inputs


OPTIONS = (F(1,20),200)


def test_disjoint_single_run():
    assert _design(F(1),F(0),*OPTIONS)==dict(status='bounded_pairwise_rule',runs=1,left_if_event_count_at_least=1,false_right_given_left='0',false_left_given_right='0')


def test_one_sided_rare_outcome():
    rule = _design(F(1,2),F(0),*OPTIONS)
    assert rule['runs']==8 and rule['left_if_event_count_at_least']==1
    assert F(rule['false_right_given_left'])==F(1,256)
    assert _exclusive(F(1,2),*OPTIONS)==5
    assert _exclusive(F(0),*OPTIONS) is None
    assert _exclusive(F(1),*OPTIONS)==1


def test_overlapping_support_exact_errors():
    p,q=F(3,4),F(1,4)
    rule=_design(p,q,*OPTIONS)
    n,k=rule['runs'],rule['left_if_event_count_at_least']
    assert n==16
    left=sum((comb(n,i)*p**i*(1-p)**(n-i) for i in range(k)),F(0))
    right=sum((comb(n,i)*q**i*(1-q)**(n-i) for i in range(k,n+1)),F(0))
    assert left==F(rule['false_right_given_left'])<=OPTIONS[0]
    assert right==F(rule['false_left_given_right'])<=OPTIONS[0]
    assert _threshold(8,p,q,OPTIONS[0]) is None


def test_limit_not_global_impossibility():
    assert _design(F(51,100),F(49,100),*OPTIONS)['status']=='no_rule_on_tested_counts'
    assert _design(F(1,2),F(0),F(1,20),5)['runs']==5
    assert _design(F(1,2),F(0),F(1,20),4)['status']=='no_rule_on_tested_counts'


def test_precision_limit():
    assert _design(F(1,2**33),F(0),*OPTIONS)['status']=='probability_precision_limit'


@pytest.mark.parametrize('bad',[{'error_probability':'1e999999999','max_runs':200},{'error_probability':'0','max_runs':200},{'error_probability':'1/2','max_runs':200},{'error_probability':'1/0','max_runs':200},{'error_probability':0.05,'max_runs':200},{'error_probability':'1/20','max_runs':201},{'error_probability':'1/20','max_runs':True},{'error_probability':'1/20','max_runs':0},{}])
def test_bad_options(bad):
    with pytest.raises(ValueError):
        repetition_options(bad)


def test_event_and_direction_and_protocol():
    a=synthetic([[(10,'3/4'),(20,'1/4')],[(10,'1/4'),(20,'3/4')]])
    b=synthetic([deterministic(1),deterministic(2)],auto=True)
    c=synthetic([deterministic(1),deterministic(2)],unconfirmed=True)
    r=_score_plans([('a',a),('b',b),('c',c)],repetitions=OPTIONS)
    row=r['experiments'][0]['repetition_plan']['contrasts'][0]
    assert row['event_damage']==[10] and row['left_event_probability']=='3/4' and row['right_event_probability']=='1/4'
    assert row['left_exclusive_detection_runs'] is None and row['right_exclusive_detection_runs'] is None
    assert r['experiments'][0]['repetition_plan']['bounded_pair_count']==1
    for report in r['experiments'][1:]:
        assert report['repetition_plan']['contrasts']==[dict(contrast_index=0,status='ineligible_protocol')]
        assert report['repetition_plan']['bounded_pair_count']==0


def test_same_and_incomplete_no_rule():
    r=_score_plans([('a',synthetic([deterministic(1),deterministic(1),None]))],repetitions=OPTIONS)
    p=r['experiments'][0]['repetition_plan']
    assert p['contrasts']==[] and p['bounded_pair_count']==0 and not p['all_separated_pairs_have_rule']


def test_distinct_budget_and_cache():
    cache={(F(i,257),F(0)):dict(status='no_rule_on_tested_counts') for i in range(1,257)}
    groups=[([1],{1:F(1)}),([2],{2:F(1)})]
    contrast=dict(left_candidate_ids=[1],right_candidate_ids=[2],left_exclusive_probability='1',right_exclusive_probability='1')
    r=plan_repetitions(groups,[contrast],options=OPTIONS,eligible=True,cache=cache)
    assert r['contrasts'][0]['status']=='distinct_test_budget'
    cache[(F(1),F(0))]=_design(F(1),F(0),*OPTIONS)
    r=plan_repetitions(groups,[contrast],options=OPTIONS,eligible=True,cache=cache)
    assert r['contrasts'][0]['runs']==1


def test_actual_plan_compatibility_and_token():
    cases,v=experiment_inputs()
    opts=dict(error_probability='1/20',max_runs=200)
    saved=deepcopy((cases,v,opts))
    old=prepare_acid_experiment_plan(experiments=cases,variants=v)
    new=prepare_acid_experiment_plan(experiments=cases,variants=v,repetitions=opts)
    assert new['plan_token']!=old['plan_token'] and new['sample_size_estimated']
    assert new['selected_experiments']==old['selected_experiments']
    assert new['experiments'][0]['repetition_plan']['bounded_pair_count']==0
    high=new['experiments'][1]['repetition_plan']
    assert high['bounded_pair_count']==324 and high['max_suggested_runs']==1
    assert high['contrasts'][0]['event_damage']==[438]
    assert not new['repetition_assumptions']['simultaneous_error_control'] and not new['repetition_assumptions']['actual_statistical_validation_performed']
    assert (cases,v,opts)==saved


def test_cli(tmp_path,capsys):
    from gfl2tool.cli import main
    cases,v=experiment_inputs()
    f=tmp_path/'design.json'
    f.write_text(json.dumps(dict(experiments=cases,variants=v,repetitions=dict(error_probability='0.05',max_runs=10))),encoding='utf8')
    main(['combat-acid-experiment-plan',str(f)])
    r=json.loads(capsys.readouterr().out)
    assert r['repetition_assumptions']['error_probability_per_direction']=='1/20'
    assert r['experiments'][1]['repetition_plan']['max_suggested_runs']==1
