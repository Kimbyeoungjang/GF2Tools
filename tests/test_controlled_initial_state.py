"""Exact-model stage corroboration, provenance and strict fallback."""
from copy import deepcopy
import pytest
from gf2_account_import.panel_references import cooperation, read_static_csv
from gf2_account_import.account_panel import read_partial_panel
from test_v2_account_csv_validation import support_document, serialize, rows_from
from test_v35_synthetic_integration import synthetic_bundle, _with_embedded_state


@pytest.mark.parametrize('model,basis', [(2211401,'controlled_transition_first_stage_candidate'),
                                         (2211506,'screen_matched_first_stage_candidate')])
def test_corroborated_stage_is_scoped_and_non_mutating(model,basis):
    doc=support_document()
    doc['sections']['support_chips']['special']['200']['model_id']=model
    rows=rows_from(serialize(doc)); before=deepcopy(rows); refs=read_static_csv()[2]
    result=cooperation(rows,refs,allow_corroborated_stage_one=True,allow_stage_invariant=True)
    assert result['slots'][0]['stage_status']==basis
    assert result['bonus_pp']==['5/2']*3
    assert result['status']=='corroborated_first_stage_candidate'
    assert rows==before
    assert cooperation(rows,refs,allow_stage_invariant=True)['bonus_pp']==[None]*3
    altered=dict(refs); altered[model,2]=(0,0,(99,99,99,0),())
    assert cooperation(rows,altered,allow_corroborated_stage_one=True,allow_stage_invariant=True)['slots'][0]['stage'] is None
    chip=next(r for r in rows['support_chips.csv'] if r['kind']=='special')
    chip['amplification_break_record_id']='999'
    assert cooperation(rows,refs,allow_corroborated_stage_one=True,allow_stage_invariant=True)['slots'][0]['stage'] is None


def test_other_model_is_not_promoted():
    rows=rows_from(serialize(support_document()))
    r=cooperation(rows,read_static_csv()[2],allow_corroborated_stage_one=True,allow_stage_invariant=True)
    assert r['slots'][0]['stage'] is None


def test_explicit_stage_overrides_corroboration():
    doc=support_document()
    doc['sections']['support_chips']['special']['200'].update(model_id=2211401,current_player_amplification_level=2)
    rows=rows_from(serialize(doc))
    r=cooperation(rows,read_static_csv()[2],allow_corroborated_stage_one=True)
    assert r['slots'][0]['stage_status']=='explicit' and r['slots'][0]['stage']==2
    assert r['bonus_pp']==['13/5']*3


@pytest.mark.parametrize('observation,values,basis,scenario_basis', [
    ('absent',(None,None,None,None,None),'food_field_absent','food_absent_zero_hypothesis'),
    ('unavailable',(None,None,None,None,None),'food_state_unavailable','food_state_unavailable'),
    ('observed',(20,0,0,0,0),'food_first_stage_observed_gain','food_first_stage_observed_gain'),
])
def test_food_provenance_and_scope(tmp_path,observation,values,basis,scenario_basis):
    bundle=synthetic_bundle(tmp_path/'fixture')
    path=_with_embedded_state(bundle,tmp_path/'state.zip',panel_values=(1,'both_absent',observation,*values))
    def food(scenario):
        return read_partial_panel(path,scenario=scenario)['private_results'][1008]['metrics']['attack']['base']['terms']['food']
    assert food(False)['basis']==basis and food(True)['basis']==scenario_basis
    if observation=='unavailable':
        assert food(False)['value'] is None and food(True)['value'] is None
    if observation=='observed':
        assert food(False)['value']=='5' and food(True)['value']=='5'
