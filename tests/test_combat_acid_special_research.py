"""Special bases, independent basic hits and experiment discrimination."""
from copy import deepcopy
from fractions import Fraction
from itertools import combinations

import pytest

from gfl2tool.services.doll_combat.acid_experiment_design import design_stacking_experiments
from test_combat_acid_attack_buffs import receipt
from test_combat_acid_element_context import element
from test_combat_acid_formula_comparison import row
from test_combat_acid_loadout_research import with_loadout
from test_combat_acid_stacking_research import stacking
from test_combat_acid_target_context import snapshot
from test_combat_klukai_acid import event
from test_combat_klukai_allies import result
from test_combat_klukai_chain import dist, hit, loss, target
from test_combat_klukai_key_cycle import obs
from test_combat_klukai_team import scenario
from test_combat_klukai_unified import fixture as unified
from test_combat_mechty_attacks import fixture as mechty
from test_combat_mechty_leap import fixture as leap
from test_combat_observed_team import report, run


def special(s):
    s['special_damage_research'] = True
    return s


def test_periodic_and_forced_burst():
    s = special(scenario(unified()))
    original = deepcopy(s)
    r = result(s)
    d = r['support_observations']['special_damage_research']
    assert s == original
    assert [x['kind'] for x in d['rows']] == ['acid_tick', 'acid_tick', 'toxic_forced']
    first = d['rows'][0]
    assert Fraction(first['models']['display_basis']['exact_nominal_basis']) == Fraction('1000.125')*Fraction(36,100)
    assert first['models']['leap_display_candidate']['exact_nominal_basis'] == '24003/50'
    assert first['models']['leap_display_candidate']['comparisons']['ceil']['exact_prediction'] == '481'
    assert first['models']['leap_display_candidate']['comparisons']['floor']['exact_prediction'] == '480'
    assert first['exact_applied_damage'] == '480' and first['exact_observed_offered'] == '1000'
    assert d['rows'][2]['models']['display_basis']['exact_nominal_basis'] == '800'
    assert d['summary']['acid_tick']['exact_applied_total'] == '800'
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded'] == '1300'
    assert all(not x['direct_formula_applied'] and not x['final_damage_formula_confirmed'] for x in d['rows'])


@pytest.mark.parametrize('rank', range(7))
def test_fixed_rank(rank):
    s = special(mechty(rank))
    r = result(s)
    d = r['support_observations']['special_damage_research']
    assert len(d['rows']) == (2 if rank >= 4 else 0)
    if rank >= 4:
        assert d['summary']['mechty_observed_fixed_damage']['models']['fixed_attack_basis_half_up']['exact_match_count'] == 2
        assert all(x['models']['fixed_attack_basis']['exact_nominal_basis'] == '500' for x in d['rows'])
        assert all(x['hit_index'] is None for x in d['rows'])
    assert r['total'] == result(mechty(rank))['total']


@pytest.mark.parametrize('rank', range(7))
def test_grenade_remains_unresolved(rank):
    d = result(special(leap(rank)))['support_observations']['special_damage_research']
    assert len(d['rows']) == (2 if rank < 3 else 3)
    assert all(x['status'] == 'coefficient_unresolved' and not x['models'] for x in d['rows'])
    assert all(x['source']['skill_id'] is None for x in d['rows'])


def test_special_repeat_and_legacy():
    a, b, c = special(mechty()), special(mechty(delta=5)), mechty()
    r = report(run(a,mode='klukai'),run(b,2,mode='klukai'),run(c,3,mode='klukai'))
    assert [g['run_ids'] for g in r['path_cohorts']] == [[1,2],[3]]
    assert r['path_cohorts'][0]['acid_special_damage']['mechty_observed_fixed_damage']['observed_count'] == 4
    assert 'special_damage_research' not in r['runs'][2]['support_observations']
    assert 'acid_special_damage' not in r['path_cohorts'][1]


@pytest.mark.parametrize('flag',[False,1,None,'true'])
def test_special_flag(flag):
    s = mechty()
    s['special_damage_research'] = flag
    with pytest.raises(ValueError):
        result(s)


def basic(rank=6):
    chain = dict(keys=[921052], passive_initial=dict(zeal=3,tusk_counter=0), targets=[target(91)],
                 events=[event(1,'basic_attack',source_id=77,skill_id=10520101,hits=[dict(target_id=91,**loss(1000,800))])])
    s = scenario(dict(chain=chain, initial_counter=0,initial_cooldown=3,events=[]),rank)
    bid = 10520801 if rank < 2 else 10520802
    s['target_context_observations'] = [snapshot(1,1,91,rank=rank,cover_ignore_observed=False)]
    s['element_context_observations'] = [element(1,1,91,0)]
    s['formula_comparison_observations'] = [row(1,1,91)]
    s['attack_buff_observations'] = [receipt(1,1,(bid,3))]
    s['stacking_research_observations'] = [stacking(1,1,91)]
    return s


@pytest.mark.parametrize('rank',range(7))
def test_basic(rank):
    s = basic(rank)
    r = result(s)
    h = r['hits'][0]
    assert h['event'] == 'basic_attack' and h['skill_id'] == 10520101
    assert h['acid_formula_comparison']['inputs']['exact_coefficient_permille'] == '800'
    assert h['acid_target_context']['stability']['comparison']['nominal_argument'] == 3
    assert h['acid_element_context']['source_element_id'] == 0
    assert h['acid_stacking_research']['terms'] == []
    assert h['acid_stacking_research']['models']['additive_ceil']['exact_damage_factor'] == '6/5'
    assert h['acid_stacking_research']['excluded'][0]['reason'] == 'not_acid_hit'
    assert r['total']['applied_damage_including_transitions']['exact_all_recorded'] == '200'
    assert not r['support_observations']['stacking_research']['incomplete']


@pytest.mark.parametrize('kind',['acid_grant','tusk_attack','zeal_gain','resource','bad_skill','multi_target','active_as_basic','basic_as_active'])
def test_basic_is_not_active(kind):
    s = basic()
    chain = s['state']['chain']['events']
    if kind == 'acid_grant':
        chain.append(event(2,kind,target_id=91,source_occurrence=1,stacks_after=2))
    elif kind == 'tusk_attack':
        chain.append(event(2,kind,source_occurrence=1,child_skill_id=105209081,attack=1000,counter_observed=0,candidates=[dist(91,1)],hits=[hit(91,800,700)]))
    elif kind == 'zeal_gain':
        chain.append(event(2,kind,source_occurrence=1,zeal_after=4))
    elif kind == 'resource':
        s['state']['events'].append(obs(2,kind,trigger='own_active_damage',source_id=1,observed_gain=1,counter_after=1,cooldown_after=3,enemy_count=None))
    elif kind == 'multi_target':
        chain[0]['hits'].append(deepcopy(chain[0]['hits'][0]))
    elif kind in ('bad_skill','active_as_basic'):
        chain[0]['skill_id'] = 999 if kind == 'bad_skill' else 10520502
    else:
        chain[0]['event'] = 'direct_attack'
    if len(chain) > 1 or s['state']['events']:
        s['event_turns'].append(dict(occurrence=2,turn=1))
    with pytest.raises(ValueError):
        result(s)


@pytest.mark.parametrize('rank',[0,1])
def test_basic_pre_two_rank_explicit_skill_end(rank):
    s = basic(rank)
    s['state']['chain']['events'].append(event(2,'zeal_gain',source_occurrence=1,zeal_after=4))
    s['event_turns'].append(dict(occurrence=2,turn=1))
    r = result(s)
    assert r['observed_context']['checkpoints'][-1]['klukai_effects']['passive']['zeal'] == 4


def test_design_coverage_and_determinism():
    r = result(with_loadout())
    hits = r['hits']
    d = r['support_observations']['stacking_research']['experiment_design']
    assert d == design_stacking_experiments(list(reversed(hits)))
    assert d['pair_count'] == 36 and d['model_count'] == 9 and d['candidate_hit_count'] == 3
    covered = [tuple(p) for c in d['suggested_cases'] for p in c['newly_distinguished_pairs']]
    assert len(set(covered)) == len(covered) == d['covered_pair_count']
    assert len(covered) + len(d['unresolved_pairs']) == 36
    assert len(d['suggested_cases']) > 0
    for case in d['suggested_cases']:
        predictions = case['predictions']
        assert all(predictions[a] != predictions[b] for a,b in case['newly_distinguished_pairs'])
    assert not d['formula_selection_confirmed']


@pytest.mark.parametrize('rate,outcome',[(0,'normal'),(100,'critical'),(150,'critical')])
def test_design_rate(rate,outcome):
    s = with_loadout()
    for r in s['formula_comparison_observations']:
        r['crit_rate_percent'] = rate
    d = result(s)['support_observations']['stacking_research']['experiment_design']
    assert d['suggested_cases'] and all(c['required_outcome']==outcome for c in d['suggested_cases'])


def test_design_no_comparisons():
    d = design_stacking_experiments(result(mechty())['hits'])
    assert d['model_count'] == 0 and d['suggested_cases'] == []
    assert d['unresolved_pairs'] == []


def test_design_ties_and_unknown_critical():
    s = with_loadout()
    for row in s['formula_comparison_observations']:
        row['observed_critical'] = None
    r = result(s)
    d = r['support_observations']['stacking_research']['experiment_design']
    assert d['covered_pair_count'] > 0
    hits = deepcopy(r['hits'])
    for h in hits:
        for model in h['acid_stacking_research']['models'].values():
            model.update(exact_normal_hit='100',exact_critical_hit='150')
    d = design_stacking_experiments(hits)
    assert d['unresolved_pairs'] == [list(p) for p in combinations(sorted(hits[0]['acid_stacking_research']['models']),2)]
    assert not d['suggested_cases']


def test_intermediate_models_and_cohort():
    a, b, c = with_loadout(), with_loadout(), with_loadout()
    b['intermediate_rounding_research'] = True
    c['intermediate_rounding_research'] = True
    c['formula_comparison_observations'][0]['observed_critical'] = True
    r = report(run(a,mode='klukai'),run(b,2,mode='klukai'),run(c,3,mode='klukai'))
    assert [g['run_ids'] for g in r['path_cohorts']] == [[1],[2,3]]
    h1, h2 = [x['hits'][0]['acid_stacking_research'] for x in r['runs'][:2]]
    assert len(h1['models']) == 9 and len(h2['models']) == 27
    assert all(h2['models'][n] == model for n, model in h1['models'].items())
    model = h2['models']['scalar_grouped_floor_each_stage']
    assert len(model['exact_stage_trace']) == 6
    assert model['exact_precritical_after_stage_rounding'] == model['exact_normal_hit']
    d = r['runs'][1]['support_observations']['stacking_research']['experiment_design']
    assert d['pair_count'] == 351
    assert d['covered_pair_count'] + len(d['unresolved_pairs']) == 351
    assert r['runs'][0]['total'] == r['runs'][1]['total']


@pytest.mark.parametrize('flag',[False,None,1,'true'])
def test_intermediate_flag(flag):
    s = with_loadout()
    s['intermediate_rounding_research'] = flag
    with pytest.raises(ValueError):
        result(s)
    s = mechty()
    s['intermediate_rounding_research'] = True
    with pytest.raises(ValueError):
        result(s)
