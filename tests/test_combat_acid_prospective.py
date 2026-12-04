"""Prospective experiments do not require fictional observed hits."""
from copy import deepcopy
from fractions import Fraction
import json
from pathlib import Path

import pytest

from gfl2tool.services.doll_combat.acid_prospective_research import plan_acid_experiments
from gfl2tool.services.doll_combat.acid_stacking_research import _prediction_models


EXAMPLE = Path(__file__).resolve().parents[1] / 'examples/acid_experiment_plan_SYNTHETIC.json'


def sample():
    return json.loads(EXAMPLE.read_text(encoding='utf-8'))


def test_prospective_no_observation():
    s = sample()
    old = deepcopy(s)
    r = plan_acid_experiments(s)
    assert s == old
    assert r['model_status'] == 'prospective_research_only'
    d = r['experiment_design']
    assert d['model_count'] == 27 and d['pair_count'] == 351
    assert d['covered_pair_count'] == 350 and len(d['suggested_cases']) == 4
    assert d['unresolved_pairs'] == [['scalar_grouped_ceil_precritical','scalar_grouped_half_up_precritical']]
    assert d == plan_acid_experiments(dict(s,cases=list(reversed(s['cases']))))['experiment_design']
    assert not r['actual_loadout_validated'] and not r['damage_scoring']
    assert r['observed_samples']['compared_count'] == 0
    for case in r['cases']:
        assert len(case['models']) == 27
        assert all(m['exact_observed_offered'] is None and m['exact_signed_error'] is None for m in case['models'].values())
        assert case['observation_template']['damage_offered'] is None
    assert r['cases'][3]['excluded'] == [dict(scalar='element_add_poison',raw_permille=300,reason='different_element')]


def test_stage_exact_small():
    models = _prediction_models(attack=Fraction(11,2),defense=Fraction(7,2),coefficient=Fraction(4,5),
        weakness=Fraction(11,10),cover=Fraction(2,5),base=Fraction(1,5),terms=[],resistance=Fraction(1),
        crit_rate=Fraction(1,2),crit_damage=Fraction(3,2),compare_intermediate=True)
    m = models['additive_ceil_each_stage']
    assert m['exact_stage_trace'] == ['5','4','5','2','3','3']
    assert m['exact_normal_hit'] == '3' and m['exact_critical_hit'] == '5'
    assert models['additive_ceil']['exact_normal_hit'] == '2'
    assert models['additive_ceil']['exact_critical_hit'] == '3'
    assert models['additive_ceil_precritical']['exact_normal_hit'] == '2'
    assert models['additive_floor_each_stage']['exact_stage_trace'] == ['4','2','2','0','0','0']


def test_observations_known_unknown_excluded():
    s = sample()
    s['observations'] = [dict(case_id=3,sample_id=1,actual_operands_confirmed=True,observed_critical=True,damage_offered=1000),
        dict(case_id=3,sample_id=2,actual_operands_confirmed=True,observed_critical=None,damage_offered=100),
        dict(case_id=1,sample_id=1,actual_operands_confirmed=False,observed_critical=False,damage_offered=200),
        dict(case_id=2,sample_id=1,actual_operands_confirmed=True,observed_critical=False,damage_offered=None)]
    old = deepcopy(s)
    d = plan_acid_experiments(s)['observed_samples']
    assert s == old and d['submitted_count'] == 4 and d['compared_count'] == 2
    assert len(d['excluded_samples']) == 2
    assert d['model_distinction']['known_critical_hit_count'] == 1
    assert d['model_distinction']['unknown_critical_hit_count'] == 1
    assert d['models']['additive_floor']['conditional_compared_count'] == 1
    assert set(d['by_case']) == {3}
    observed = d['compared_samples'][0]['models']['additive_floor']
    assert Fraction(observed['exact_signed_error']) == 1000 - Fraction(observed['exact_critical_hit'])
    assert d['compared_samples'][1]['models']['additive_floor']['exact_signed_error'] is None


def test_exact_match_not_formula_selection():
    s = sample()
    m = plan_acid_experiments(s)['cases'][2]['models']['scalar_grouped_floor']
    s['observations'] = [dict(case_id=3,sample_id=1,actual_operands_confirmed=True,observed_critical=True,damage_offered=m['exact_critical_hit'])]
    r = plan_acid_experiments(s)['observed_samples']
    assert 'scalar_grouped_floor' in r['model_distinction']['exact_match_on_all_conditional_hits']
    assert not r['formula_selection_confirmed'] and not r['model_distinction']['formula_selection_confirmed']


@pytest.mark.parametrize('rate,crit',[(0,True),(100,False)])
def test_contradictory_outcome_is_excluded(rate,crit):
    s = sample()
    s['cases'][0]['crit_rate_percent'] = rate
    s['observations'] = [dict(case_id=1,sample_id=1,actual_operands_confirmed=True,observed_critical=crit,damage_offered=50)]
    r = plan_acid_experiments(s)['observed_samples']
    assert r['compared_count'] == 0
    assert r['excluded_samples'][0]['reasons'] == ['observed_critical_outcome_disagrees_with_input_rate']


@pytest.mark.parametrize('key,value',[('case_id',True),('case_id',2),('element','ice'),('final_attack',0),('final_attack',True),('target_defense',-1),('coefficient_permille',-1),('weakness_count',3),('cover_reduction_permille',1001),('base_bonus_percent',-101),('effective_resistance_raw',1001),('crit_rate_percent',-1),('crit_damage_percent',99),('terms',[dict(scalar='pow',raw_permille=100)]),('terms',[dict(scalar='hit_damage',raw_permille=True)]),('terms',[dict(scalar='hit_damage',raw_permille=-1000),dict(scalar='hit_damage',raw_permille=-1000)]),('terms',[dict(scalar='element_add_poison',raw_permille=1000001)])])
def test_invalid_prospective(key,value):
    s = sample()
    s['cases'][0][key] = value
    with pytest.raises(ValueError):
        plan_acid_experiments(s)


@pytest.mark.parametrize('key,value',[('case_id',99),('sample_id',0),('actual_operands_confirmed',1),('observed_critical',1),('damage_offered',-1),('damage_offered',True)])
def test_invalid_sample(key,value):
    s = sample()
    s['observations'] = [dict(case_id=1,sample_id=1,actual_operands_confirmed=True,observed_critical=True,damage_offered=100)]
    s['observations'][0][key] = value
    with pytest.raises(ValueError):
        plan_acid_experiments(s)


def test_duplicate_sample():
    s = sample()
    x = dict(case_id=1,sample_id=1,actual_operands_confirmed=True,observed_critical=True,damage_offered=100)
    s['observations'] = [x,x]
    with pytest.raises(ValueError):
        plan_acid_experiments(s)
