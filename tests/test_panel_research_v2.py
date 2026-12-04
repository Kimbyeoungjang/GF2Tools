from copy import deepcopy
from fractions import Fraction as F
import os
from pathlib import Path

import pytest

from gf2_account_import.account_panel import term, primary_projection
from gfl2tool.services.panel_calculation import AccountPanel, METRICS
from gfl2tool.services.panel_research import PanelResearch, SCENARIOS, formula_candidates
from gfl2tool.services.data_exchange import import_user_csv_bundle
from gfl2tool.repository import Repository


def test_formula_candidates_exact_and_distinct():
    groups = {k: {'complete': True, 'subtotal': F(v)} for k, v in
              [('base', 101), ('bonus_pp', '12.5'), ('emblem', 3)]}
    candidates = formula_candidates(groups, F(117))
    assert [x['prediction'] for x in candidates] == [F(933, 8), F(117), F(117), F(117)]
    assert [x['residual'] for x in candidates] == [F(3, 8), F(0), F(0), F(0)]
    assert formula_candidates(groups)[0]['residual'] is None
    groups['base']['complete'] = False
    assert formula_candidates(groups, F(117)) == ()
    assert formula_candidates({'direct': {'complete': True, 'subtotal': F(30)}}) == ()


def test_research_isolation_missing_zero_and_bound_mode():
    flat = {'doll': term(100), 'food': term(basis='food_slot_unmapped')}
    rates = {'doll': term(10), 'food': term(0)}
    original = primary_projection(flat, rates, term(1), ['rank_panel_effect_unverified'])
    scenario = primary_projection({**flat, 'food': term(0, 'absent_food_hypothesis')}, rates, term(1))
    session = {'bundle_sha256': 'a'*64, 'reference_data': {'sha256': 'b'*64}, 'sidecar_status': {},
               'panel': {'schema': 'gf2-partial-panel-1', 'bundle_sha256': 'a'*64,
                         'confirmed_final_values': 0, 'mode': 'partial_no_opt_in_scenarios', 'options': {},
                         'private_results': {1: {'metrics': {'attack': original}}}}}
    panel = AccountPanel(session)
    result = {'bundle_sha256': 'a'*64, 'mode': 'explicit_scenario', 'confirmed_final_values': 0,
              'options': {'scenario': True, 'round_each_affix': True},
              'private_results': {1: {'metrics': {'attack': scenario}}}}
    before = deepcopy(session)
    research = PanelResearch(panel, result, 'basic')
    compared = research.compare(1, 'attack')
    assert (compared['before_missing'], compared['after_missing']) == (1, 0)
    assert compared['modeled'] == F(111) and not compared['confirmed']
    assert compared['changes'][0]['before'] is None and compared['changes'][0]['after'] == 0
    assert panel.metric(1, 'attack')['modeled'] is None
    assert session == before
    with pytest.raises(ValueError):
        PanelResearch(panel, result, 'all')
    with pytest.raises(ValueError):
        PanelResearch(panel, {**result, 'bundle_sha256': 'c'*64}, 'basic')
    with pytest.raises(ValueError):
        PanelResearch(panel, {**result, 'confirmed_final_values': 1}, 'basic')


def test_actual_research_options_and_stale_capture(tmp_path):
    path = os.environ.get('GF2_V35_TEST_ZIP')
    if not path:
        pytest.skip('external private fixture not supplied')
    with Repository(tmp_path/'test.db') as repo:
        import_user_csv_bundle(repo, Path(path))
        panel = AccountPanel.from_repo(repo)
        original = deepcopy(panel.results)
        count = {}
        for variant in SCENARIOS:
            research = PanelResearch.from_repo(repo, panel, variant)
            rows = [research.compare(did, name) for did in panel.doll_ids for name in METRICS]
            assert all(not row['confirmed'] for row in rows)
            assert all(row['after_missing'] == len(row['remaining']) for row in rows)
            assert all(row['modeled'] is None for row in rows if row['after_missing'])
            count[variant] = sum(row['modeled'] is not None for row in rows)
        assert count['all'] >= count['basic']
        assert panel.results == original
        with pytest.raises(ValueError):
            PanelResearch.from_repo(repo, panel, 'invalid')
        repo.replace_dolls([])
        with pytest.raises(ValueError):
            PanelResearch.from_repo(repo, panel, 'all')


def test_detailed_formula_candidates_distinguish_emblem_order_and_rounding():
    groups = {k: {'complete': True, 'subtotal': F(v)} for k, v in
              [('base', 103), ('bonus_pp', '12.6'), ('emblem', 3)]}
    candidates = formula_candidates(groups, F('118.98'), display_mode='detail')
    assert [x['prediction'] for x in candidates] == [F('118.978'), F('118.98'), F('119.356'), F('119.36')]
    assert candidates[1]['residual'] == 0
    assert candidates[3]['residual'] != 0
    assert candidates[1]['rounding'] == 'hundredths'
    with pytest.raises(ValueError):
        formula_candidates(groups, display_mode='bad')


def test_research_measurement_residuals_for_primary_and_direct_metrics():
    from gf2_account_import.account_panel import combine
    base = primary_projection({'doll': term(103)}, {'doll': term('12.6')}, term(3), [])
    direct = combine({'doll': term('30.125')})
    direct['unresolved_rules'] = []
    metrics = {'attack': base, 'crit_pp': direct}
    raw = {'schema': 'gf2-partial-panel-1', 'bundle_sha256': 'a'*64,
           'mode': 'partial_no_opt_in_scenarios', 'confirmed_final_values': 0,
           'options': {}, 'private_results': {1: {'metrics': metrics}}}
    panel = AccountPanel({'panel': raw, 'bundle_sha256': 'a'*64,
                          'reference_data': {'sha256': 'b'*64}, 'sidecar_status': {}})
    research = PanelResearch(panel, {**raw, 'mode': 'explicit_scenario',
                             'options': {'scenario': True, 'round_each_affix': True}}, 'basic')
    detailed = research.compare(1, 'attack', observed='118.98', display_mode='detail')
    overview = research.compare(1, 'attack', observed='119', display_mode='overview')
    assert detailed['modeled'] == overview['modeled'] == F('118.978')
    assert detailed['predicted'] == F('118.98') and overview['predicted'] == 119
    assert detailed['residual'] == overview['residual'] == 0
    for mode in ('detail', 'overview'):
        crit = research.compare(1, 'crit_pp', observed='30.25', display_mode=mode)
        assert crit['predicted'] == F('30.125') and crit['residual'] == F('0.125')
        assert not crit['confirmed']
    assert research.compare(1, 'attack')['residual'] is None
    with pytest.raises(ValueError):
        research.compare(1, 'attack', observed='-1')
    with pytest.raises(ValueError):
        research.compare(1, 'attack', display_mode='invalid')
    assert raw['options'] == {}
