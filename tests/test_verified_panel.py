from copy import deepcopy
import pytest
from gf2_account_import.account_panel import term
from gfl2tool.services.panel_calculation import AccountPanel
from test_panel_calculation_v2 import fixture


def test_verified_result_does_not_promote_complete_model_or_matching_observation():
    session = fixture()
    session['panel']['private_results'][1]['metrics']['attack']['base']['terms']['food'] = term(0, 'candidate')
    session['panel']['private_results'][1]['metrics']['attack']['unresolved_rules'] = []
    before = deepcopy(session)
    panel = AccountPanel(session)
    research = panel.metric(1, 'attack', observed='114')
    assert research['residual'] == 0 and research['modeled'] is not None
    assert panel.verified_metric(1, 'attack') == {'value': None, 'status': 'not_verified', 'confirmed': False}
    assert session == before


def test_verified_interface_does_not_accept_research_parameters_or_ranges():
    session = fixture()
    session['panel']['private_results'][1]['metrics']['attack']['base']['terms']['food'] = term(basis='food_field_absent', candidate_range=(0, 15))
    panel = AccountPanel(session)
    assert panel.metric(1, 'attack')['modeled_range'] is not None
    assert panel.verified_metric(1, 'attack')['value'] is None
    with pytest.raises(TypeError):
        panel.verified_metric(1, 'attack', overrides={('base', 'food'): '0'})
    with pytest.raises(ValueError):
        panel.verified_metric(1, 'invalid')
    with pytest.raises(KeyError):
        panel.verified_metric(2, 'attack')
