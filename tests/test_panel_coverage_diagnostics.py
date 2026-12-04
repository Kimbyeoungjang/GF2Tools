from copy import deepcopy
import pytest
from gf2_account_import.account_panel import term, primary_projection, combine
from gfl2tool.services.panel_calculation import METRICS
from tools.panel_coverage_diagnostics import diagnose_coverage, compare_coverage


def metric(terms, rules=()):
    return {**combine(terms), 'unresolved_rules': list(rules)}


def fixture():
    known = metric({'doll': term(0)})
    data = {1: {'metrics': {k: deepcopy(known) for k in METRICS}}}
    m = data[1]['metrics']
    m['attack'] = primary_projection({'parts': term(None, blockers=['slot','amp'])},
                                     {'parts': term(None, blockers=['slot'])}, term(0), ['rank'])
    m['defense'] = metric({'parts': term(None, blockers=['slot']), 'food': term(None, blockers=['food'])}, ['rank'])
    m['hp'] = metric({'food': term(None, blockers=['food'])})
    return data


def test_counts_are_per_metric_and_exclusive():
    data = fixture(); copy = deepcopy(data)
    d = diagnose_coverage(data)
    assert d['coverage'] == {'total':5,'incomplete':3,'rule_unresolved':0,'candidate':2}
    assert {x['name']:(x['affected_metrics'],x['sole_missing_metrics']) for x in d['blockers']} == {'slot':(2,0),'food':(2,1),'amp':(1,0)}
    assert {x['name']:(x['affected_metrics'],x['sole_missing_metrics']) for x in d['sources']} == {'parts':(2,1),'food':(2,1)}
    assert d['rule_counts'] == {'rank':2}
    assert d['missing_reason_count_distribution'] == {1:1,2:2}
    assert d['confirmed_final_values'] == 0 and data == copy


def test_comparison_separates_rule_changes_and_numeric_changes():
    a = fixture(); b = deepcopy(a)
    b[1]['metrics']['hp'] = metric({'food':term(0)})
    b[1]['metrics']['crit_pp'] = metric({'doll':term(1)})
    b[1]['metrics']['attack']['unresolved_rules'] = []
    b[1]['metrics']['crit_damage_pp'] = metric({'doll':term(None, blockers=['missing'])})
    assert compare_coverage(a,b) == {'newly_incomplete':1,'newly_summable':1,'both_incomplete':2,
        'both_summable_equal':0,'both_summable_changed':1,'rule_set_changed':1}
    assert compare_coverage(b,a)['newly_incomplete'] == 1
    with pytest.raises(ValueError, match='identity'):
        compare_coverage(a,{2:b[1]})


def test_equal_numeric_value_different_rule():
    a = fixture(); b = deepcopy(a)
    b[1]['metrics']['crit_pp']['unresolved_rules'] = ['rank']
    delta = compare_coverage(a,b)
    assert delta['both_summable_equal'] == 2 and delta['both_summable_changed'] == 0
    assert delta['rule_set_changed'] == 1


def test_inconsistent_metric_rejected():
    data = fixture(); data[1]['metrics']['attack']['modeled_total'] = '0'
    with pytest.raises(ValueError, match='inconsistent'):
        diagnose_coverage(data)
