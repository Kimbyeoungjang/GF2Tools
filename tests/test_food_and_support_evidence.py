from copy import deepcopy
import pytest
from gf2_account_import.panel_references import (read_static_csv, packed_food_slots, basic_food_metric_stage, basic_food_stage_basis, food_stage_values, element_food_projection, cooperation)
from test_v2_account_csv_validation import support_document, serialize, rows_from
from test_v35_synthetic_integration import synthetic_bundle, _with_embedded_state
from gf2_account_import.account_panel import read_partial_panel

@pytest.mark.parametrize('name,idx,xp,expected', [('attack',0,20,5),('defense',1,12,5),('hp',2,12,10)])
def test_reported_food_gain(name,idx,xp,expected):
    food=read_static_csv()[1]
    xps=[0,0,0]
    xps[idx]=xp
    state=packed_food_slots(food,*xps,False,False,element_xp=0)
    assert basic_food_metric_stage(state,name)==1
    stages=[0,0,0]
    stages[idx]=1
    assert food_stage_values(food,stages)[idx]==expected
    assert basic_food_stage_basis(state,name,expected)=='food_first_stage_observed_gain'
    assert basic_food_stage_basis(state,name,expected+1)=='basic_food_byte_candidate'
    assert basic_food_stage_basis(dict(state,unmapped_nonzero=True),name,expected)=='basic_food_byte_candidate'
    assert basic_food_stage_basis(dict(state,**{name+'_stage':2}),name,expected)=='basic_food_byte_candidate'


def test_physical_food_observed_scope():
    food=read_static_csv()[1]
    def project(xp,group=0,unmapped=False):
        state=packed_food_slots(food,0,0,0,bool(xp),unmapped,element_xp=xp)
        return element_food_projection(food,state,(group,'explicit'))
    assert 'property_pp' not in project(4)
    assert project(13)['property_pp']=={39:'1'}
    assert project(13)['unit_status']=='physical_first_stage_observed'
    for r in (project(25),project(13,1),project(13,unmapped=True)):
        assert 'property_pp' not in r


def test_controlled_vision_initial_and_explicit_stage():
    doc=support_document()
    doc['sections']['support_chips']['special']['200']['model_id']=2211404
    refs=read_static_csv()[2]
    rows=rows_from(serialize(doc)); before=deepcopy(rows)
    r=cooperation(rows,refs,allow_stage_invariant=True,allow_corroborated_stage_one=True)
    assert r['slots'][0]['stage']==1 and r['bonus_pp']==['5/2']*3
    assert rows==before
    altered=dict(refs); altered[2211404,3]=(291,70001042,(99,99,99,0),((301,85),))
    assert cooperation(rows,altered,allow_stage_invariant=True,allow_corroborated_stage_one=True)['slots'][0]['stage'] is None
    doc['sections']['support_chips']['special']['200']['current_player_amplification_level']=3
    r=cooperation(rows_from(serialize(doc)),refs,allow_corroborated_stage_one=True)
    assert r['slots'][0]['stage']==3 and r['bonus_pp']==['27/10']*3
    assert r['property_new_raw']=={301:85}


def test_food_evidence_in_actual_panel_path(tmp_path):
    p=synthetic_bundle(tmp_path/'fixture',panel_ready=True)
    p=_with_embedded_state(p,tmp_path/'state.zip',panel_values=(36,'both_absent','observed',20,12,12,0,0))
    m=read_partial_panel(p)['private_results'][1008]['metrics']
    for name,value in [('attack','5'),('defense','5'),('hp','10')]:
        t=m[name]['base']['terms']['food']
        assert t['value']==value and t['basis']=='food_first_stage_observed_gain'
