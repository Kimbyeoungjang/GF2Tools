import pytest
from gf2_account_import.panel_equipment import key_stage_scenarios, observed_key_overlay
from gf2_account_import.common_key_enhancement_catalog import base_properties
from gfl2tool.services.account_reference import instance_key_properties
from gfl2tool.services.formation_loadouts import FormationLoadouts
from gf2_account_import.reference_data import current


def row(model, pairs):
    r = dict(key_id=str(model), key_type='2', evolution_observation_status='structure_candidate', evolution_option_count_candidate=str(len(pairs)))
    for i,(code,stage) in enumerate(pairs,1):
        r.update({f'evolution_stat_code_{i}':str(code),f'evolution_stage_candidate_{i}':str(stage)})
    return r

@pytest.mark.parametrize('model,pairs,expected',[
    (901024, [(29,10),(10,10)], {29:50,10:50}),
    (901022, [(9,10),(29,10),(10,10)], {29:50,10:50,9:50}),
    (901074, [(10,10),(29,10),(9,10)], {29:50,10:50,9:50}),
    (901044, [(29,10),(10,10),(9,1)], {29:50,10:50,9:5}),
    (901070, [(29,10),(10,10),(9,10)], {29:50,10:50,9:50}),
])
def test_stage_endpoint_shared(model,pairs,expected):
    r=row(model,pairs); s=key_stage_scenarios(r,linear=True)
    assert observed_key_overlay(r,s)
    assert s['max_stage_overlay_candidate']==expected
    static={'property_raw':{str(p.field_code):p.value_units for p in base_properties(model)}}
    p=instance_key_properties(static,r)
    e=FormationLoadouts.__new__(FormationLoadouts);e.snapshot=current();e.keys={'k':r}
    for f,v in expected.items():
        assert p[str(f)]==e.key_contributions('k')[f]==v/10
    assert observed_key_overlay(r,{**s,'base':{29:999}}) is False

@pytest.mark.parametrize('model,pairs',[(901024,[(29,9),(10,10)]),(901024,[(9,10),(10,10)]),(901024,[(29,10),(29,10)]),(901024,[(29,10),(30,10)]),(901070,[(29,10),(10,10),(9,2)])])
def test_outside_rule(model,pairs):
    r=row(model,pairs); s=key_stage_scenarios(r,linear=True)
    assert not observed_key_overlay(r,s)

@pytest.mark.parametrize('change,expected',[
    ('none',True),('mask',False),('different_level',False),('different_doll',False),
    ('fixed',False),('missing_fixed',False),('wrong_reference',False),('v35',False),
    ('capture_incomplete',False),('unknown_context',False),('threshold',False),('helix_present',False),
])
def test_initial_helix_evidence_guard(monkeypatch,change,expected):
    from types import SimpleNamespace
    from gf2_account_import import panel_state_evidence as ev
    monkeypatch.setattr(ev,'current',lambda:SimpleNamespace(sha256=ev.RC88_HELIX_REFERENCE))
    b=SimpleNamespace(complete_capture=True,manifest={'account_data_contract':36,'reference_data':{'sha256':ev.RC88_HELIX_REFERENCE}},
        rows={'doll_key_values.csv':[dict(doll_id='1008',kind='fixed_keys',position=str(i),value='0') for i in range(1,4)]})
    p={'helix_present':'0','fixed_keys_present':'1'};ctx={'eligible_direct_nodes':1,'eligible_fixed_nodes':0,'possible_thresholds':[],'possibly_nonzero_fields':[2,5]}
    did,level,mask=1008,10,False
    if change=='mask':mask=True
    if change=='different_level':level=11
    if change=='different_doll':did=1009
    if change=='fixed':b.rows['doll_key_values.csv'][0]['value']='200801'
    if change=='missing_fixed':b.rows['doll_key_values.csv'].pop()
    if change=='wrong_reference':b.manifest['reference_data']['sha256']='wrong'
    if change=='v35':b.manifest['account_data_contract']=35
    if change=='capture_incomplete':b.complete_capture=False
    if change=='unknown_context':ctx=None
    if change=='threshold':ctx['possible_thresholds']=[2]
    if change=='helix_present':p['helix_present']='1'
    assert ev.nemesis_initial_helix_corroborated(b,did,level,p,ctx,mask) is expected
