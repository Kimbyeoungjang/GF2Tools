from copy import deepcopy
from fractions import Fraction

import pytest

from gfl2tool.services.doll_combat.acid_formula_comparison import coefficient
from test_combat_acid_element_context import setup, element
from test_combat_acid_target_context import snapshot
from test_combat_klukai_allies import fixture, result
from test_combat_observed_team import report, run


def row(n, i, target, **changes):
    return dict(dict(occurrence=n, hit_index=i, target_id=target, isolated_observed=True,
                     model='assume_community_final_operands', final_attack=1000, damage_bonus_percent=0,
                     crit_rate_percent=50, crit_damage_percent=150, observed_critical=False), **changes)


def scenario(rank=6):
    s = setup(rank)
    s['formula_comparison_observations'] = [row(1,i,t) for i,t in ((1,91),(2,91),(3,92))]
    return s


@pytest.mark.parametrize('rank', range(7))
def test_precision(rank):
    s = scenario(rank)
    original = deepcopy(s)
    r = result(s)
    assert s == original
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded'] == '400'
    a,b,c = [h['acid_formula_comparison'] for h in r['hits']]
    assert [x['inputs']['exact_coefficient_permille'] for x in (a,b,c)] == (['800','600','600'] if rank<4 else ['1000','750','700'])
    assert a['inputs']['execution_skill_id'] == (10520501 if rank<4 else 10520502)
    assert b['inputs']['coefficient_provenance'] == 'existing_reviewed_dynamic_candidate'
    assert r['support_observations']['formula_comparison']['summary']['conditional_compared_count'] == 3
    assert all(h['exact_expected_damage'] is None for h in r['hits'])


def test_exact_and_overkill():
    s = scenario()
    c = result(s)['hits'][0]['acid_formula_comparison']
    assert c['exact_normal_hit'] == '294' and c['exact_critical_hit'] == '440'
    assert c['exact_expected_damage'] == '367' and c['exact_signed_error'] == '706'
    assert c['exact_observed_offered'] == '1000'
    s['formula_comparison_observations'][0]['observed_critical'] = True
    assert result(s)['hits'][0]['acid_formula_comparison']['exact_signed_error'] == '560'
    s['formula_comparison_observations'][0]['observed_critical'] = None
    r = result(s)
    assert r['hits'][0]['acid_formula_comparison']['exact_signed_error'] is None
    assert r['support_observations']['formula_comparison']['summary']['conditional_compared_count'] == 2


def test_ally_coefficients():
    s = fixture()
    s['target_context_observations'] = setup()['target_context_observations']+[snapshot(2,1,91,3),snapshot(3,1,92,2),snapshot(4,1,93)]
    s['element_context_observations'] = setup()['element_context_observations']+[element(2,1,91,0),element(3,1,92),element(4,1,93)]
    s['formula_comparison_observations'] = scenario()['formula_comparison_observations']+[row(2,1,91),row(3,1,92),row(4,1,93)]
    r = result(s)
    assert [h['acid_formula_comparison']['inputs']['exact_coefficient_permille'] for h in r['hits'][3:]] == ['500','1300','1300']
    assert r['support_observations']['formula_comparison']['by_unit'][3]['calculated_count'] == 2
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded'] == '650'


@pytest.mark.parametrize('sid', (10520401,10520402,10520403,10520411,10520412,10520413))
def test_child_coefficient(sid):
    assert coefficient(dict(skill_id=sid,event='direct_attack')) == (sid*10+1,Fraction(1000),'reviewed_literal_command')


def test_incomplete_and_unsupported():
    s = scenario()
    s['element_context_observations'][0]['element_id'] = None
    r = result(s)
    assert r['hits'][0]['acid_formula_comparison']['status'] == 'context_incomplete'
    assert r['support_observations']['formula_comparison']['incomplete']
    assert 'pending_followup' in r['coverage_flags']
    s = scenario()
    s['formula_comparison_observations'].pop()
    assert result(s)['support_observations']['formula_comparison']['missing_hits'] == [dict(occurrence=1,hit_index=3)]
    assert coefficient(dict(skill_id=10210401,event='ally_active')) is None
    assert coefficient(dict(skill_id=None,event='acid_tick')) is None


@pytest.mark.parametrize('field,value',[('final_attack',0),('final_attack',True),('damage_bonus_percent',-101),('crit_rate_percent',-1),('crit_damage_percent',99),('observed_critical',1),('model','confirmed'),('isolated_observed',1),('target_id',92),('hit_index',4),('occurrence',2)])
def test_invalid(field,value):
    s = scenario()
    s['formula_comparison_observations'][0][field] = value
    with pytest.raises(ValueError):
        result(s)


def test_cohorts():
    a,b,c,d = (scenario() for _ in range(4))
    b['formula_comparison_observations'][0]['observed_critical'] = True
    c['formula_comparison_observations'][0]['damage_bonus_percent'] = 20
    d['formula_comparison_observations'].pop()
    out = report(*(run(s,i,mode='klukai') for i,s in enumerate((a,b,c,d),1)))
    assert [g['run_ids'] for g in out['path_cohorts']] == [[1,2],[3]]
    assert out['pending_run_ids'] == [4]
    assert out['path_cohorts'][0]['acid_formula_comparison']['conditional_compared_count'] == 6
    assert out['path_cohorts'][1]['acid_formula_comparison']['calculated_count'] == 3


def test_legacy_duplicate_and_no_context():
    s = scenario()
    s['formula_comparison_observations'].append(deepcopy(s['formula_comparison_observations'][0]))
    with pytest.raises(ValueError):
        result(s)
    s = scenario()
    del s['element_context_observations']
    with pytest.raises(ValueError):
        result(s)
    s = setup()
    assert 'formula_comparison' not in result(s)['support_observations']
