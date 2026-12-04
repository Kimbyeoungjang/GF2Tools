from copy import deepcopy
import pytest
from gf2_account_import.account_panel import read_partial_panel, term, primary_projection, combine
from gfl2tool.services.panel_calculation import AccountPanel
from gfl2tool.services.panel_research import PanelResearch, SCENARIOS
from test_v35_synthetic_integration import synthetic_bundle, _with_embedded_state


def test_coverage_does_not_confuse_sum_with_resolved_rules():
    blocked = primary_projection({'doll': term(100)}, {'doll': term(0)}, term(0), ['rank_panel_effect_unverified'])
    partial = combine({'doll': term(None)})
    partial['unresolved_rules'] = []
    ready = combine({'doll': term(0)})
    ready['unresolved_rules'] = []
    raw = {'schema': 'gf2-partial-panel-1', 'bundle_sha256': 'a'*64,
           'mode': 'partial_no_opt_in_scenarios', 'confirmed_final_values': 0,
           'options': {}, 'private_results': {1: {'metrics': {'attack': blocked, 'crit_pp': partial, 'crit_damage_pp': ready}}}}
    panel = AccountPanel({'bundle_sha256': 'a'*64, 'reference_data': {}, 'sidecar_status': {}, 'panel': raw})
    expected = {'total': 5, 'incomplete': 3, 'rule_unresolved': 1, 'candidate': 1}
    assert panel.coverage() == panel.coverage(1) == expected
    research = PanelResearch(panel, {**raw, 'mode': 'explicit_scenario', 'options': {'scenario': True, 'round_each_affix': True}}, 'basic')
    assert research.coverage(1) == expected
    assert panel.metric(1, 'attack')['confirmed'] is False
    assert panel.metric(1, 'crit_damage_pp')['confirmed'] is False


@pytest.mark.parametrize('variant,flag', [('without_rank_rule','keep_rank_rule_unknown'), ('without_oath_flag','keep_oath_flag_unknown'), ('without_helix_gate','keep_helix_gate_unknown')])
def test_new_switches_guard_default_and_identity(tmp_path, variant, flag):
    with pytest.raises(ValueError, match='scenario=True'):
        read_partial_panel(tmp_path/'unused.zip', **{flag: True})
    raw = {'schema':'gf2-partial-panel-1','bundle_sha256':'a'*64,'mode':'partial_no_opt_in_scenarios',
           'confirmed_final_values':0,'options':{},'private_results':{}}
    session = {'bundle_sha256':'a'*64,'reference_data':{},'sidecar_status':{},'panel':raw}
    invalid = deepcopy(session)
    invalid['panel']['options'][flag] = True
    with pytest.raises(ValueError):
        AccountPanel(invalid)
    panel = AccountPanel(session)
    result = {**raw,'mode':'explicit_scenario','options':{'scenario':True,'round_each_affix':True,**SCENARIOS[variant][1]}}
    PanelResearch(panel,result,variant)
    with pytest.raises(ValueError, match='설정 불일치'):
        PanelResearch(panel,result,'all')


@pytest.mark.parametrize('vowed', [False,True])
def test_rank_exclusion_retains_numeric_terms_and_observed_oath_helix(tmp_path,vowed):
    path = synthetic_bundle(tmp_path/'fixture',panel_ready=True,vowed=vowed)
    path = _with_embedded_state(path,tmp_path/'state.zip',panel_values=(36,'positive_flag' if vowed else 'both_absent','observed',10,0,0,0,0))
    def metrics(variant):
        return read_partial_panel(path,scenario=True,**SCENARIOS[variant][1])['private_results'][1008]['metrics']
    full=metrics('all')
    rank=metrics('without_rank_rule')
    oath=metrics('without_oath_flag')
    for name, metric in full.items():
        assert oath[name].get('modeled_total',oath[name].get('value')) == metric.get('modeled_total',metric.get('value'))
    assert metrics('without_helix_gate') == full
    for name,a in full.items():
        b=rank[name]
        assert 'rank_panel_effect_unverified' not in a['unresolved_rules']
        assert 'rank_panel_effect_unverified' in b['unresolved_rules']
        assert b['status']=='rule_unresolved'
        assert b['total_candidate'] is None
        assert a.get('modeled_total',a.get('value')) == b.get('modeled_total',b.get('value'))
