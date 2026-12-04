import pytest
from gf2_account_import.account_panel import read_partial_panel
from test_v35_synthetic_integration import synthetic_bundle, _with_embedded_state
from test_v36_copy_links import upgrade

@pytest.mark.parametrize('version,observation,expected,basis', [
    (36,'absent','0','food_absent_zero_corroborated_v36'),
    (36,'unavailable',None,'food_state_unavailable'),
    (35,'absent',None,'food_field_absent'),
    (35,'unavailable',None,'food_state_unavailable'),
])
def test_initial_food_scope(tmp_path,version,observation,expected,basis):
    p=synthetic_bundle(tmp_path/'base')
    if version==36: p=upgrade(p,tmp_path/'v36.zip')
    p=_with_embedded_state(p,tmp_path/'state.zip',panel_values=(1,'both_absent',observation,None,None,None,None,None))
    r=read_partial_panel(p)['private_results'][1008]
    for name in ('attack','defense','hp'):
        term=r['metrics'][name]['base']['terms']['food']
        assert term['value']==expected and term['basis']==basis
        assert r['food_state_candidate'][name+'_xp'] is None
    assert r['food_state_candidate']['status']==('field_absent' if observation=='absent' else 'unavailable')
    s=read_partial_panel(p,scenario=True,keep_food_absence_unknown=True)['private_results'][1008]
    assert s['metrics']['attack']['base']['terms']['food']['value'] is None

@pytest.mark.parametrize('xp,expected', [(0,0),(4,0),(9,0),(10,5),(24,5),(25,10),(49,10),(50,15),(51,None)])
def test_food_attack_thresholds(tmp_path,xp,expected):
    p=upgrade(synthetic_bundle(tmp_path/'base'),tmp_path/'v36.zip')
    p=_with_embedded_state(p,tmp_path/'state.zip',panel_values=(1,'both_absent','observed',xp,0,0,0,0))
    r=read_partial_panel(p)['private_results'][1008]
    assert r['metrics']['attack']['base']['terms']['food']['value']==(None if expected is None else str(expected))
    assert r['food_state_candidate']['attack_xp']==xp
    assert not r['food_state_candidate'].get('initial_zero_corroborated')
