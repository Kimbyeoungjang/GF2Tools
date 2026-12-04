"""Joint schedule research comparisons and sound feasibility pruning."""
from fractions import Fraction
from itertools import product
from random import Random

import pytest

from gfl2tool.services.doll_combat import acid_account_joint_experiments as joint
from test_combat_acid_account_experiments import condition
from test_combat_acid_account_auto_experiments import options
from test_owned_weapons import inventory, REV


def compare(attacks=(1000, 1200), *, intermediate=True, confirmed=True, mutate=None, evaluation_mutate=None):
    b, _ = inventory()
    cases = [condition(b, case_id=i+1, variant_id=v) for i,v in enumerate(('current','joint-1'))]
    for c, a in zip(cases, attacks, strict=True):
        c['operands']['final_attack'] = a
    request = dict(confirmed_comparable_schedule=confirmed, variants=[dict(variant_id='current',case_ids=[1]),
                   dict(variant_id='joint-1',case_ids=[2])])
    if mutate:
        mutate(cases)
    if evaluation_mutate:
        evaluation_mutate(request)
    return joint.plan_account_acid_joint_experiments(b, revision=REV, doll_ids=[1051],
        compare_intermediate=intermediate, auto_search=options(['weapon']), cases=cases, evaluation=request)


@pytest.mark.parametrize('intermediate,n', [(False,9),(True,27)])
def test_exact_schedule_totals(intermediate,n):
    r = compare(intermediate=intermediate)
    e = r['joint_evaluation']
    assert e['status'] == 'evaluated_research_models'
    assert len(e['models']) == n
    assert e['unanimous_best_variant_ids'] == ['joint-1']
    assert e['nondominated_variant_ids'] == ['joint-1']
    assert not e['global_damage_optimality_confirmed'] and not e['recommendation_changed']
    for row,case in zip(e['variants'],r['research']['cases'],strict=True):
        assert row['exact_expected_totals'] == {k:v['exact_expected_damage'] for k,v in case['models'].items()}


def test_exact_equal_totals_keep_both_physical_variants():
    # Equalize both explicit predictions independently of actual weapon effects.
    def equalize(cases):
        for c in cases:
            c['operands']['cover_reduction_permille'] = 1000
    e = compare(mutate=equalize)['joint_evaluation']
    assert e['equal_total_prediction_groups'] == [['current','joint-1']]
    assert e['unanimous_best_variant_ids'] == ['current','joint-1']
    assert e['nondominated_variant_ids'] == ['current','joint-1']


def test_no_rank_on_incomplete_or_unconfirmed():
    assert compare(confirmed=False)['joint_evaluation']['status']=='blocked_unconfirmed_schedule'
    e = compare(mutate=lambda c:c[1].update(confirmed_loadout=False))['joint_evaluation']
    assert e['status']=='blocked_missing_predictions' and e['missing_cases']=={'joint-1':[2]}
    assert e['models']=={} and e['unanimous_best_variant_ids']==[]


@pytest.mark.parametrize('field,value',[('target_defense',600),('effective_resistance_raw',100),('weakness_count',2),('cover_reduction_permille',400)])
def test_unmatched_target_blocks_comparison(field,value):
    with pytest.raises(ValueError,match='조건 불일치'):
        compare(mutate=lambda c:c[1]['operands'].update({field:value}))


def test_unmatched_break_and_skill():
    with pytest.raises(ValueError,match='조건 불일치'):
        compare(mutate=lambda c:c[1]['state'].update(target_stability_broken=True))
    with pytest.raises(ValueError,match='조건 불일치'):
        compare(mutate=lambda c:c[1].update(skill_id=10510101))


@pytest.mark.parametrize('ids', [[1],[2,2],[3], [True]])
def test_wrong_case_references(ids):
    with pytest.raises(ValueError):
        compare(evaluation_mutate=lambda e:e['variants'][1].update(case_ids=ids))


def test_multiple_hits_sum_exactly():
    def extra(c):
        from copy import deepcopy
        for i in range(2):
            row=deepcopy(c[i])
            row['case_id']=3+i
            row['operands']['crit_rate_percent']=33
            c.append(row)
    def schedule(e):
        e['variants'][0]['case_ids'].append(3)
        e['variants'][1]['case_ids'].append(4)
    r=compare(mutate=extra,evaluation_mutate=schedule)
    predictions={x['case_id']:x for x in r['research']['cases']}
    for row in r['joint_evaluation']['variants']:
        for model,total in row['exact_expected_totals'].items():
            assert Fraction(total)==sum(Fraction(predictions[c]['models'][model]['exact_expected_damage']) for c in row['case_ids'])


def test_required_matching_hall_conflict():
    domains={(1,'weapon',1):[1,2],(2,'weapon',1):[1,2],(3,'weapon',1):[1,2]}
    assert not joint._required_slots_feasible(list(domains),domains,set())
    baseline={k:i+1 for i,k in enumerate(domains)}
    visited=[]
    stats=joint._enumerate(domains,baseline,lambda s:visited.append(dict(s)) or True)
    assert not visited and stats['infeasible_required_slot_branches']==2


def test_matching_pruning_agrees_with_brute_force():
    rng=Random(344)
    for _ in range(100):
        keys=[(i,'weapon' if i<4 else 'key',1) for i in range(1,6)]
        domains={k:sorted(rng.sample(range(1,5) if k[1]=='weapon' else range(4),rng.randint(1,4))) for k in keys}
        baseline={k:99 for k in keys}
        expected=set()
        for vals in product(*(domains[k] for k in keys)):
            identities=[(k[1],v) for k,v in zip(keys,vals,strict=True) if v]
            if len(set(identities))==len(identities):
                expected.add(vals)
        actual=set()
        joint._enumerate(domains,baseline,lambda s:actual.add(tuple(s[k] for k in keys)) or True)
        assert actual==expected


def test_model_tradeoff_and_unevaluated_variant():
    from gfl2tool.services.doll_combat.acid_joint_evaluation import evaluate_joint_schedules
    b,_=inventory()
    cases=[condition(b, case_id=i+1, variant_id=v) for i,v in enumerate(('current','joint-1','joint-2','joint-3'))]
    vectors=[(100,200),(200,100),(99,99),(100,200)]
    predictions=[dict(case_id=c['case_id'],models={m:dict(exact_expected_damage=str(x))
        for m,x in zip(('a','b'),vector,strict=True)}) for c,vector in zip(cases,vectors,strict=True)]
    result=dict(templates=dict(joint_variants=[dict(variant_id=c['variant_id']) for c in cases]+[dict(variant_id='joint-4')]),
                research=dict(cases=predictions))
    req=dict(confirmed_comparable_schedule=True,variants=[dict(variant_id=c['variant_id'],case_ids=[c['case_id']]) for c in cases])
    e=evaluate_joint_schedules(result,cases,req)
    assert e['models']['a']['best_variant_ids']==['joint-1']
    assert e['models']['b']['best_variant_ids']==['current','joint-3']
    assert e['nondominated_variant_ids']==['current','joint-1','joint-3']
    assert e['unanimous_best_variant_ids']==[]
    assert e['unevaluated_variant_ids']==['joint-4']
    assert e['equal_total_prediction_groups']==[['current','joint-3']]


@pytest.mark.parametrize('field,value',[('damage_kind','single'),('out_of_turn',True),('melee',True)])
def test_unmatched_attack_context(field,value):
    with pytest.raises(ValueError,match='조건 불일치'):
        compare(mutate=lambda c:c[1]['state'].update({field:value}))
