from copy import deepcopy

import pytest

from gf2_account_import.account_panel import read_partial_panel
from gfl2tool.services.panel_calculation import AccountPanel
from gfl2tool.services.panel_research import PanelResearch, SCENARIOS, scenario_assumptions
from test_v35_synthetic_integration import synthetic_bundle, _with_embedded_state


@pytest.mark.parametrize('food_state,ready', [('absent', False), ('observed', True)])
def test_food_and_amplification_can_be_excluded_independently(tmp_path, food_state, ready):
    bundle = synthetic_bundle(tmp_path/'fixture', panel_ready=ready)
    values = (1, 'both_absent', 'absent', None, None, None, None, None) if food_state == 'absent' else (1, 'both_absent', 'observed', 10, 0, 0, 0, 0)
    path = _with_embedded_state(bundle, tmp_path/'state.zip', panel_values=values)
    def result(variant):
        return read_partial_panel(path, scenario=True, **SCENARIOS[variant][1])
    full = result('all')
    food = result('without_food_absence')
    amp = result('without_amplification_absence')
    def terms(r):
        return r['private_results'][1008]['metrics']['attack']
    a,b,c = map(terms, (full,food,amp))
    assert a['bonus_pp'] == b['bonus_pp']
    assert a['base'] == c['base']
    assert a['base']['terms']['food']['value'] is not None
    if food_state == 'absent':
        assert b['base']['terms']['food']['value'] is None
        assert food['private_results'][1008]['element_food_candidate']['xp_candidate'] is None
        assert c['bonus_pp']['terms']['cooperation']['value'] is None
    else:
        assert a == b == c
    for r in (full,food,amp):
        assert r['confirmed_final_values'] == 0
    for flag in ('keep_food_absence_unknown','keep_amplification_absence_unknown'):
        with pytest.raises(ValueError, match='scenario=True'):
            read_partial_panel(path, **{flag:True})


def test_research_option_identity_and_default_boundary():
    raw = {'schema':'gf2-partial-panel-1','bundle_sha256':'a'*64,'mode':'partial_no_opt_in_scenarios',
           'confirmed_final_values':0,'options':{},'private_results':{}}
    session = {'bundle_sha256':'a'*64,'reference_data':{'sha256':'b'*64},'sidecar_status':{},'panel':raw}
    panel = AccountPanel(session)
    for flag in ('assume_first_helix_locked','keep_food_absence_unknown','keep_amplification_absence_unknown'):
        bad = deepcopy(session)
        bad['panel']['options'][flag] = True
        with pytest.raises(ValueError):
            AccountPanel(bad)
    result = {**raw,'mode':'explicit_scenario','options':{'scenario':True,'round_each_affix':True,**SCENARIOS['without_food_absence'][1]}}
    PanelResearch(panel,result,'without_food_absence')
    with pytest.raises(ValueError,match='설정 불일치'):
        PanelResearch(panel,result,'all')
    assert '음식 생략 미확인 유지' in scenario_assumptions('without_food_absence')
    assert '증폭 생략 미확인 유지' in scenario_assumptions('without_amplification_absence')


@pytest.mark.parametrize('variant,flag', [
    ('without_weapon','weapon_no_panel_effect'),
    ('without_parts','absent_calibration_base'),
    ('without_keys','key_overlay'),
    ('without_slots','assume_absent_slots_empty'),
    ('without_core','assume_absent_core_empty'),
    ('without_helix','assume_first_helix_locked'),
])
def test_optional_hypotheses_leave_one_out(variant, flag):
    full = SCENARIOS['all'][1]
    selected = SCENARIOS[variant][1]
    assert full[flag] is True and selected[flag] is False
    assert {k for k in full if full[k] != selected[k]} == {flag}
    assert set(full) == set(selected)
    raw = {'schema':'gf2-partial-panel-1','bundle_sha256':'a'*64,'mode':'partial_no_opt_in_scenarios',
           'confirmed_final_values':0,'options':{},'private_results':{}}
    panel = AccountPanel({'bundle_sha256':'a'*64,'reference_data':{'sha256':'b'*64},'sidecar_status':{},'panel':raw})
    result = {**raw,'mode':'explicit_scenario','options':{'scenario':True,'round_each_affix':True,**selected}}
    PanelResearch(panel,result,variant)
    with pytest.raises(ValueError,match='설정 불일치'):
        PanelResearch(panel,result,'all')
