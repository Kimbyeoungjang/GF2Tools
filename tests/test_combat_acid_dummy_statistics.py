"""Fixed sample manual CSV tests with familywise conditional error control."""
from copy import deepcopy
from fractions import Fraction as F
from math import comb
import json

import pytest

from gfl2tool.services.doll_combat.acid_dummy_statistics import (
    _options, _schedule, _samples, _tails, prepare_acid_statistical_plan,
    compare_acid_statistical_runs,
)
from gfl2tool.services.doll_combat.acid_dummy_experiments import _score_plans
from test_combat_acid_dummy_experiments import experiment_inputs, synthetic, deterministic

OPTS = dict(error_probability='1/20', max_runs=200, assume_independent_runs=True)
HEADER = 'run_id,same_setup,completed,turns,damage,path_matches\n'


def csv_rows(damage, turns=1):
    return (HEADER+''.join(f'{i},true,true,{turns},{d},true\n' for i,d in enumerate(damage,1))).encode()


def test_family_budget_and_exact_tails():
    a = synthetic([[(100,'3/4'),(200,'1/4')],[(100,'1/4'),(200,'3/4')],deterministic(300)])
    s = _schedule(_score_plans([('a',a)]),(F(1,20),200))
    assert s['allocated_directional_tests']==6 and s['per_test_alpha']=='1/120'
    assert s['scheduled_directional_tests']==6
    for t in s['experiments'][0]['tests']:
        n=s['experiments'][0]['fixed_runs']
        r=t['common_count_pairwise_rule']
        assert r['runs']==n
        assert F(r['false_right_given_left'])<=F(1,120)
        assert F(r['false_left_given_right'])<=F(1,120)
    lp,rp=_tails(16,8,F(3,4),F(1,4))
    assert lp==sum(comb(16,i)*F(3,4)**i*F(1,4)**(16-i) for i in range(9))
    assert rp==sum(comb(16,i)*F(1,4)**i*F(3,4)**(16-i) for i in range(8,17))
    assert _tails(1,0,F(1),F(0))==(F(0),F(1))
    assert _tails(1,1,F(1),F(0))==(F(1),F(0))


def test_unresolved_and_weak_conditions():
    a=synthetic([[(100,'51/100'),(200,'49/100')],[(100,'49/100'),(200,'51/100')]])
    s=_schedule(_score_plans([('a',a)]),(F(1,20),8))
    assert not s['experiments'] and s['skipped'][0]['reason']=='no_rule_on_tested_counts'
    assert s['total_requested_runs']==0 and s['allocated_directional_tests']==2
    b=synthetic([deterministic(100),deterministic(100)])
    assert _schedule(_score_plans([('b',b)]),(F(1,20),8))['per_test_alpha'] is None


def test_filtered_counter_excluded():
    a=synthetic([deterministic(100),deterministic(200)])
    a['protocol']['damage_filter']={'source':'unconfirmed'}
    s=_schedule(_score_plans([('a',a)]),(F(1,20),8))
    assert not s['experiments'] and s['skipped'][0]['reason']=='receipt_scope_not_game_counter_confirmed'


@pytest.mark.parametrize('raw', [b'', csv_rows([1,2]), (HEADER+'1,false,true,1,1,true\n').encode(),
    (HEADER+'1,true,false,1,,true\n').encode(), (HEADER+'1,true,true,2,1,true\n').encode(),
    (HEADER+'1,true,true,1,1,\n').encode(), (HEADER+'1,true,true,1,,true\n').encode()])
def test_invalid_fixed_samples(raw):
    with pytest.raises(ValueError):
        _samples(raw,1,1)


def test_duplicate_attempt_ids():
    with pytest.raises(ValueError,match='중복'):
        _samples((HEADER+'1,true,true,1,1,true\n'*2).encode(),2,1)


def test_independence_explicit():
    with pytest.raises(ValueError,match='독립'):
        _options(dict(OPTS,assume_independent_runs=False))


def test_actual_scenario_and_token():
    cases,v=experiment_inputs()
    inputs=dict(experiments=cases,variants=v,statistics=OPTS)
    saved=deepcopy(inputs)
    plan=prepare_acid_statistical_plan(**inputs)
    assert plan['total_requested_runs']==1 and plan['allocated_directional_tests']==2
    e=plan['experiments'][0]
    assert e['label']=='high' and plan['per_test_alpha']=='1/40'
    assert e['csv_header']==HEADER.strip()
    r=compare_acid_statistical_runs(**inputs,plan_token=plan['plan_token'],observations={'high':csv_rows([438],e['protocol']['turns'])})
    assert r['complete'] and len(r['statistically_rejected_candidate_ids'])==18
    assert len(r['outside_support_candidate_ids'])==18 and len(r['not_rejected_tested_candidate_ids'])==18
    assert not r['rule_identified'] and inputs==saved
    with pytest.raises(ValueError,match='토큰'):
        compare_acid_statistical_runs(**inputs,plan_token='wrong',observations={'high':csv_rows([438])})
    r=compare_acid_statistical_runs(**inputs,plan_token=plan['plan_token'],observations={'high':csv_rows([999],e['protocol']['turns'])})
    assert len(r['outside_support_candidate_ids'])==36 and not r['not_rejected_tested_candidate_ids']


def test_partial_and_family_budget(monkeypatch):
    import gfl2tool.services.doll_combat.acid_dummy_statistics as m
    a=synthetic([deterministic(1),deterministic(1),deterministic(2),deterministic(2)])
    b=synthetic([deterministic(1),deterministic(2),deterministic(1),deterministic(2)])
    for x in (a,b):
        x['protocol']['turns']=1
    s=_schedule(_score_plans([('a',a),('b',b)]),(F(1,20),200))
    plan=dict(s,plan_token='x',model_version='test',candidates=a['candidates'])
    monkeypatch.setattr(m,'prepare_acid_statistical_plan',lambda **kwargs:plan)
    r=m.compare_acid_statistical_runs(experiments=[],variants=[],statistics={},plan_token='x',observations={'a':csv_rows([1])})
    assert r['pending_experiments']==['b'] and not r['complete']
    assert r['per_test_alpha']=='1/80' and len(r['statistically_rejected_candidate_ids'])==2
    r=m.compare_acid_statistical_runs(experiments=[],variants=[],statistics={},plan_token='x',observations={'a':csv_rows([1]),'b':csv_rows([1])})
    assert r['complete'] and r['not_rejected_tested_candidate_ids']==[1]
    assert not r['rule_identified']


def test_cli(tmp_path,capsys):
    from gfl2tool.cli import main
    cases,v=experiment_inputs()
    data=dict(experiments=cases,variants=v,statistics=OPTS)
    f=tmp_path/'plan.json'
    f.write_text(json.dumps(data),encoding='utf8')
    main(['combat-acid-statistical-plan',str(f)])
    plan=json.loads(capsys.readouterr().out)
    data['plan_token']=plan['plan_token']
    f.write_text(json.dumps(data),encoding='utf8')
    c=tmp_path/'runs.csv'
    c.write_bytes(csv_rows([440],plan['experiments'][0]['protocol']['turns']))
    main(['combat-acid-statistical-compare',str(f),'--observations','high',str(c)])
    r=json.loads(capsys.readouterr().out)
    assert r['complete'] and len(r['not_rejected_tested_candidate_ids'])==18


def test_unfiltered_fallback_and_coverage():
    a=synthetic([deterministic(100),deterministic(200)])
    a['protocol']['damage_filter']={'source':'unconfirmed'}
    b=synthetic([[(100,'3/4'),(200,'1/4')],[(100,'1/4'),(200,'3/4')]])
    plan=_score_plans([('a',a),('b',b)])
    assert plan['selected_experiments'][0]['label']=='a'
    s=_schedule(plan,(F(1,20),200))
    assert s['experiments'][0]['label']=='b' and s['bounded_pair_count']==1
    assert not s['unresolved_pairs']
    weak=_schedule(plan,(F(1,20),1))
    assert weak['bounded_pair_count']==0 and weak['unresolved_pairs']==[[1,2]]
