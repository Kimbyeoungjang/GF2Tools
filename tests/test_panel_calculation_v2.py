from copy import deepcopy
from fractions import Fraction as F
import os
from pathlib import Path

import pytest

from gf2_account_import.account_panel import term, primary_projection, combine
from gfl2tool.services.panel_calculation import AccountPanel, METRICS, display_number, input_number
from gfl2tool.services.data_exchange import import_user_csv_bundle
from gfl2tool.repository import Repository


def fixture():
    flat = {'doll': term(100, 'growth'), 'food': term(basis='missing_food'), 'parts': term(0, 'no_parts')}
    rates = {'doll': term(0, 'model'), 'food': term(0, 'model'), 'parts': term(F(25, 2), 'parts')}
    primary = primary_projection(flat, rates, term(1, 'emblem'), ['rank_panel_effect_unverified'])
    direct = combine({'doll': term(30, 'base'), 'keys': term(basis='unknown_keys')})
    direct['unresolved_rules'] = []
    return {'bundle_sha256': 'a'*64, 'reference_data': {'sha256': 'b'*64}, 'sidecar_status': {'panel_state':'valid'},
            'panel': {'schema': 'gf2-partial-panel-1', 'bundle_sha256': 'a'*64,
                      'confirmed_final_values':0,'mode':'partial_no_opt_in_scenarios','options':{},
                      'private_results': {1: {'metrics':{'attack':primary, 'crit_pp':direct}, 'base_auxiliary_panel': {'movement':'7'}}}}}


def test_unknown_and_zero_are_distinct_and_no_default_final():
    session = fixture()
    before = deepcopy(session)
    panel = AccountPanel(session)
    result = panel.metric(1, 'attack', observed='114')
    assert result['modeled'] is None and result['predicted'] is None and result['residual'] is None
    assert result['remaining'] == (('base','food'),)
    assert result['groups']['base'] == {'subtotal':F(100), 'complete':False}
    assert next(r for r in result['rows'] if r['key']==('base','parts'))['value']==0
    assert result['rules']==('rank_panel_effect_unverified',)
    assert result['confirmed'] is False
    assert session==before


def test_explicit_overrides_are_local_exact_and_compare_display_candidate():
    panel = AccountPanel(fixture())
    result = panel.metric(1, 'attack', overrides={('base','food'):'0'}, observed='115')
    assert result['status']=='scenario'
    assert result['modeled']==F(227,2)
    assert result['predicted']==114 and result['residual']==1
    assert not result['confirmed'] and result['rules']
    assert panel.metric(1,'attack')['modeled'] is None
    direct = panel.metric(1,'crit_pp',overrides={('direct','keys'):'3.25'},observed='33.2')
    assert direct['modeled']==direct['predicted']==F(133,4)
    assert direct['residual']==F(-1,20)
    assert panel.auxiliary(1)=={'movement':'7'}


@pytest.mark.parametrize('value',['','nan','inf','1/2','1e3','1,000','1234567890','0.1234567'])
def test_manual_numeric_input_validation(value):
    with pytest.raises(ValueError):
        input_number(value)


def test_invalid_override_and_negative_measurement_and_mode():
    session=fixture()
    panel=AccountPanel(session)
    for key in (('base','doll'),('bonus_pp','food'),('invalid','food')):
        with pytest.raises(ValueError):
            panel.metric(1,'attack',overrides={key:'1'})
    with pytest.raises(ValueError):
        panel.metric(1,'attack',observed='-1')
    session['panel']['options']['scenario']=True
    with pytest.raises(ValueError):
        AccountPanel(session)
    assert display_number(F(1,3))=='≈0.333333'
    assert display_number(F(3,2))=='1.5'
    assert display_number(0)=='0'
    assert display_number(None)=='미확인'


def test_actual_panel_against_importer_and_stale_account(tmp_path):
    path=os.environ.get('GF2_V35_TEST_ZIP')
    if not path:
        pytest.skip('external private fixture not supplied')
    with Repository(tmp_path/'test.db') as repo:
        import_user_csv_bundle(repo, Path(path))
        panel=AccountPanel.from_repo(repo)
        assert panel is not None and panel.doll_ids
        for did in panel.doll_ids:
            for name in METRICS:
                result=panel.metric(did,name)
                original=panel.results[did]['metrics'][name]
                original_model=original.get('modeled_total') if 'base' in original else original['value']
                assert result['modeled']==(None if original_model is None else F(original_model))
                assert result['confirmed'] is False
                if result['missing']:
                    simulated=panel.metric(did,name,overrides={k:'0' for k in result['missing']})
                    assert simulated['modeled'] is not None and simulated['status']=='scenario'
                    assert not simulated['confirmed']
                assert all(r['status']!='manual' for r in result['rows'])
        repo.replace_dolls([])
        assert AccountPanel.from_repo(repo) is None


def test_missing_auxiliary_reference_is_not_an_exception_or_zero():
    session = fixture()
    session['panel']['private_results'][1]['base_auxiliary_panel'] = None
    panel = AccountPanel(session)
    assert panel.auxiliary(1) == {}
    assert panel.metric(1, 'attack')['modeled'] is None
    assert session['panel']['private_results'][1]['base_auxiliary_panel'] is None


def test_blank_observation_remains_optional_and_exact():
    panel = AccountPanel(fixture())
    overrides = {('base', 'food'): '0'}
    result = panel.metric(1, 'attack', overrides=overrides, observed='  ')
    assert result['predicted'] == 114
    assert result['observed'] is None and result['residual'] is None
    assert panel.metric(1, 'attack', overrides=overrides, observed=' 115.25 ')['residual'] == F(5, 4)
    for invalid in ('-1', 'NaN', '1e2'):
        with pytest.raises(ValueError):
            panel.metric(1, 'attack', overrides=overrides, observed=invalid)


@pytest.mark.parametrize('raw,detail,overview', [
    ('101.234', '101.23', 102), ('101.235', '101.24', 102),
    ('101.999', '102', 102), ('101', '101', 101), ('0', '0', 0),
    ('-0.005', '-0.01', 0),
])
def test_explicit_display_rounding_candidates(raw, detail, overview):
    from gfl2tool.services.panel_calculation import panel_display_prediction
    assert panel_display_prediction(F(raw), 'detail') == F(detail)
    assert panel_display_prediction(F(raw), 'overview') == overview


def test_detailed_measurement_not_compared_to_overview_integer():
    panel = AccountPanel(fixture())
    overrides = {('base', 'food'): '0'}
    detailed = panel.metric(1, 'attack', overrides=overrides, observed='113.50', display_mode='detail')
    overview = panel.metric(1, 'attack', overrides=overrides, observed='114', display_mode='overview')
    assert detailed['modeled'] == overview['modeled'] == F('113.5')
    assert detailed['predicted'] == F('113.5') and overview['predicted'] == 114
    assert detailed['residual'] == overview['residual'] == 0
    assert not detailed['confirmed'] and not overview['confirmed']
    assert panel.metric(1, 'attack', observed='114', display_mode='detail')['predicted'] is None
    with pytest.raises(ValueError):
        panel.metric(1, 'attack', display_mode='invalid')


def test_display_mode_does_not_round_direct_percentages():
    panel = AccountPanel(fixture())
    for mode in ('detail', 'overview'):
        result = panel.metric(1, 'crit_pp', overrides={('direct', 'keys'): '3.234'},
                              observed='33.234', display_mode=mode)
        assert result['predicted'] == F('33.234') and result['residual'] == 0
