"""Exact experiment separation, no evidence from unmatched policies."""
from copy import deepcopy
import json

import pytest

from gfl2tool.services.doll_combat.acid_dummy_experiments import prepare_acid_experiment_plan, _score_plans, _minimum_cover
from test_combat_acid_dummy_hypotheses import death_inputs, variants


def synthetic(rows, *, auto=False, unconfirmed=False, order=None):
    order = order or list(range(len(rows)))
    candidates = [dict(candidate_id=i+1,variant='v',axes={'formula':str(i)}) for i in order]
    groups = {}
    for i, row in enumerate(rows,1):
        if row is not None:
            groups.setdefault(tuple(row),[]).append(i)
    return dict(candidates=candidates, distribution_groups=[dict(candidate_ids=ids,outcomes=[dict(damage=d,probability=p) for d,p in mass]) for mass,ids in groups.items()],
                protocol=dict(mode='auto' if auto else 'manual_replay',coverage_confirmed=not unconfirmed), plan_token='local')


def deterministic(d):
    return [(d,'1')]


def test_greedy_complementary_conditions():
    a = synthetic([deterministic(1),deterministic(1),deterministic(2),deterministic(2)])
    b = synthetic([deterministic(1),deterministic(2),deterministic(1),deterministic(2)],order=[3,2,1,0])
    result = _score_plans([('a',a),('b',b)])
    assert result['candidate_pair_count']==6 and result['separated_pair_count']==6
    assert [r['newly_separated_pair_count'] for r in result['selected_experiments']]==[4,2]
    assert not result['unresolved_pairs'] and result['minimum_experiment_count_proven']


def test_equal_mean_and_exclusive_probability():
    a = synthetic([[(100,'1/2'),(200,'1/2')],[(100,'1/4'),(200,'3/4')],[(150,'1')]])
    r = _score_plans([('a',a)])
    first = r['experiments'][0]['contrasts'][0]
    assert first['total_variation']=='1/4' and first['left_exclusive_probability']==first['right_exclusive_probability']=='0'
    assert r['experiments'][0]['disjoint_pair_count']==2
    assert r['separated_pair_count']==3


def test_asymmetric_exclusive_support():
    a = synthetic([[(100,'1/4'),(200,'3/4')],[(100,'1')]])
    e = _score_plans([('a',a)])['experiments'][0]['contrasts'][0]
    assert e['left_exclusive_probability']=='3/4' and e['right_exclusive_probability']=='0'
    assert e['total_variation']=='3/4' and e['left_only_damage']==[200]


def test_incomplete_and_auto_excluded():
    a = synthetic([deterministic(1),None,deterministic(2)])
    b = synthetic([deterministic(1),deterministic(3),deterministic(2)],auto=True)
    c = synthetic([deterministic(1),deterministic(3),deterministic(2)],unconfirmed=True)
    r = _score_plans([('a',a),('b',b),('c',c)])
    assert r['experiments'][0]['excluded_candidate_ids']==[2]
    assert r['unresolved_pairs']==[[1,2],[2,3]]
    assert r['unresolved_no_joint_complete_manual_pairs']==[[1,2],[2,3]]
    assert not r['unresolved_same_distribution_pairs']
    assert [e['label'] for e in r['selected_experiments']]==['a']
    assert not r['experiments'][1]['eligible_for_manual_selection']
    assert not r['experiments'][2]['eligible_for_manual_selection']


def test_disjoint_preferred_on_tie():
    a = synthetic([[(100,'1/2'),(200,'1/2')],deterministic(100)])
    b = synthetic([deterministic(100),deterministic(200)])
    r = _score_plans([('a',a),('b',b)])
    assert [e['label'] for e in r['selected_experiments']]==['b']


def test_identity_mismatch_rejected():
    a = synthetic([deterministic(1),deterministic(2)])
    b = synthetic([deterministic(1)])
    with pytest.raises(ValueError,match='가설 집합'):
        _score_plans([('a',a),('b',b)])


def test_bad_distribution_rejected():
    a = synthetic([[(1,'1/2')],deterministic(2)])
    with pytest.raises(ValueError,match='분포'):
        _score_plans([('a',a)])


def experiment_inputs():
    p,s=death_inputs()
    weak=deepcopy(s)
    for row in weak['config']['death_chain']['formula']['rows']:
        for phase in ('unbroken','broken'):
            row[phase].update(final_attack=101,target_defense=100)
    return [dict(label='low',protocol=p,scenario=weak),dict(label='high',protocol=deepcopy(p),scenario=s)],variants({'death_snapshot':'boundary'},{'death_snapshot':'direct'})


def test_actual_death_conditions_and_no_mutation():
    cases,v=experiment_inputs()
    saved=deepcopy((cases,v))
    r=prepare_acid_experiment_plan(experiments=cases,variants=v)
    assert len(r['candidates'])==36 and r['candidate_pair_count']==630
    assert r['experiments'][0]['separated_pair_count']==0
    assert r['experiments'][1]['separated_pair_count']==324
    assert r['selected_experiments']==[dict(label='high',newly_separated_pair_count=324,newly_disjoint_pair_count=324)]
    assert len(r['unresolved_pairs'])==306
    assert len(r['unresolved_same_distribution_pairs'])==306
    assert not r['unresolved_no_joint_complete_manual_pairs']
    assert (cases,v)==saved and not r['rule_identified'] and not r['sample_size_estimated']


@pytest.mark.parametrize('kind',['empty','duplicate_label','duplicate_condition','build'])
def test_invalid_experiments(kind):
    cases,v=experiment_inputs()
    if kind=='empty':
        cases=[]
    elif kind=='duplicate_label':
        cases[1]['label']=cases[0]['label']
    elif kind=='duplicate_condition':
        cases[1]['scenario']=deepcopy(cases[0]['scenario'])
    else:
        cases[1]['protocol']['game_build']='other'
    with pytest.raises(ValueError):
        prepare_acid_experiment_plan(experiments=cases,variants=v)


def test_cli(tmp_path,capsys):
    from gfl2tool.cli import main
    cases,v=experiment_inputs()
    f=tmp_path/'design.json'
    f.write_text(json.dumps(dict(experiments=cases,variants=v)),encoding='utf8')
    main(['combat-acid-experiment-plan',str(f)])
    r=json.loads(capsys.readouterr().out)
    assert r['selected_experiments'][0]['label']=='high' and not r['optimizer_changed']


def test_exact_cover_avoids_greedy_trap():
    from fractions import Fraction
    evidence = [{p:Fraction(1) for p in ids} for ids in ((1,2,3,4),(1,2,5),(3,4,6),(5,),(6,))]
    assert _minimum_cover(evidence,set(range(1,7)))==(1,2)


def test_no_distinguishable_pairs():
    a=synthetic([deterministic(1),deterministic(1)])
    r=_score_plans([('a',a)])
    assert r['selected_experiments']==[] and r['unresolved_pairs']==[[1,2]]
    assert r['minimum_experiment_count_proven']
