from copy import deepcopy
from fractions import Fraction as F
import pytest
from gf2_account_import.account_panel import term, read_partial_panel
from gf2_account_import.panel_references import cooperation, read_static_csv, food_stage_values
from gfl2tool.services.panel_calculation import AccountPanel, modeled_range
from test_panel_calculation_v2 import fixture
from test_v2_account_csv_validation import support_document, serialize, rows_from
from test_v35_synthetic_integration import synthetic_bundle, _with_embedded_state


def test_range_preserves_missing_and_manual_override():
    session = fixture()
    food = session['panel']['private_results'][1]['metrics']['attack']['base']['terms']
    food['food'] = term(basis='food_field_absent', candidate_range=(0, 15))
    original = deepcopy(session)
    panel = AccountPanel(session)
    result = panel.metric(1, 'attack', observed='120')
    assert result['modeled_range'] == (F(227, 2), F(1043, 8))
    assert result['modeled'] is None and result['residual'] is None
    assert result['remaining'] == (('base', 'food'),) and not result['confirmed']
    assert panel.metric(1, 'attack', overrides={('base','food'):'0'})['modeled_range'] is None
    assert panel.metric(1, 'crit_pp')['modeled_range'] is None
    assert session == original


def test_interval_corners_and_unknown_guard():
    rows = [{'section':'base','value':None,'candidate_range':(-3, 5)},
            {'section':'bonus_pp','value':None,'candidate_range':(-200, 50)},
            {'section':'emblem','value':F(2)}]
    assert modeled_range(rows, True) == (F(-3), F(19, 2))
    rows[1]['candidate_range'] = None
    assert modeled_range(rows, True) is None
    with pytest.raises(ValueError): term(candidate_range=(2,1))
    with pytest.raises(ValueError): term(0,candidate_range=(0,0))


def test_stage_bounds_preserve_known_components():
    rows=rows_from(serialize(support_document()))
    chip=next(r for r in rows['support_chips.csv'] if r['kind']=='special')
    model=int(chip['model_id']); refs=read_static_csv()[2]
    variants=[v[2] for (m,_),v in refs.items() if m==model]
    result=cooperation(rows,refs,allow_stage_invariant=True)
    expected=[(F(min(v[i] for v in variants),10),F(max(v[i] for v in variants),10)) for i in range(4)]
    assert [tuple(map(F,b)) for b in result['bonus_pp_bounds']]+[tuple(map(F,result['crit_damage_pp_bounds']))]==expected
    assert result['slots'][0]['stage'] is None
    assert result['bonus_pp']==[None]*3


@pytest.mark.parametrize('observation,values,bounded',[
    ('absent',(None,None,None,None,None),True),
    ('unavailable',(None,None,None,None,None),False),
    ('observed',(20,0,0,0,0),False),
    ('observed',(20,0,0,0,1),False),
])
def test_food_range_only_for_omission(tmp_path,observation,values,bounded):
    bundle=synthetic_bundle(tmp_path/'fixture')
    path=_with_embedded_state(bundle,tmp_path/'state.zip',panel_values=(1,'both_absent',observation,*values))
    result=read_partial_panel(path)['private_results'][1008]['metrics']['attack']['base']['terms']['food']
    assert ('candidate_range' in result)==bounded
    if bounded:
        food=read_static_csv()[1]
        v=[food_stage_values(food,(i,0,0))[0] for i in range(4)]
        assert tuple(map(F,result['candidate_range']))==(min(v),max(v)) and result['value'] is None
