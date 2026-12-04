from copy import deepcopy
import pytest
from gf2_account_import.account_panel import _panel_from_bundle
from gf2_account_import.bundle_import import read_bundle
from gf2_account_import.panel_references import read_static_csv
from gf2_account_import.panel_state_evidence import weapon_slot_evidence
from test_v35_synthetic_integration import synthetic_bundle
from test_v36_copy_links import upgrade
from gfl2tool.services.formation_loadouts import FormationLoadouts

@pytest.mark.parametrize('version,conflict,expected', [(36,'none',True),(35,'none',False),(36,'reverse',False),(36,'owner_absent',False),(36,'partial',False),(36,'duplicate',False),(36,'no_rows',False)])
def test_full_empty_vector(tmp_path,version,conflict,expected):
    path=synthetic_bundle(tmp_path/'fixture')
    if version==36: path=upgrade(path,tmp_path/'v36.zip')
    b=read_bundle(path)
    rows=b.rows['weapon_slot_observations.csv']; template=rows[0].copy(); uid=int(template['weapon_uid'])
    rows[:]=[dict(template,wire_position=str(i),attachment_uid='') for i in range(1,5)]
    part=b.rows['attachments.csv'][0]; part['weapon_uid']='0'
    if conflict=='reverse': part['weapon_uid']=str(uid)
    if conflict=='owner_absent': part['weapon_uid']=''
    if conflict=='partial': rows.pop()
    if conflict=='duplicate': rows[-1]['wire_position']='3'
    if conflict=='no_rows': rows.clear()
    before=deepcopy(b.rows)
    result=weapon_slot_evidence(b)[uid]
    assert result['all_empty_v36_corroborated'] is expected
    if conflict!='reverse':
        r=_panel_from_bundle(b,(None,{}),read_static_csv())['private_results'][1008]
        t=r['metrics']['attack']['base']['terms']['parts']
        assert (t['value']=='0') is expected
    assert b.rows==before

def test_helix_invariant_not_mask_assumption(tmp_path):
    b=read_bundle(synthetic_bundle(tmp_path/'fixture',level=10))
    before=deepcopy(b.rows)
    r=_panel_from_bundle(b,(None,{}),read_static_csv())['private_results'][1008]['metrics']
    assert r['attack']['base']['terms']['helix']['value'] is None
    assert r['defense']['base']['terms']['helix']['value'] is None
    for t in (r['hp']['base']['terms']['helix'],r['crit_pp']['terms']['helix'],r['crit_damage_pp']['terms']['helix']):
        assert t['value']=='0' and t['basis']=='conditional_static_level_gate_invariant'
    assert b.rows==before
    r=_panel_from_bundle(b,(None,{}),read_static_csv(),scenario=True,keep_helix_gate_unknown=True)['private_results'][1008]['metrics']
    assert r['crit_pp']['terms']['helix']['value'] is None

def test_formation_full_empty():
    e=FormationLoadouts.__new__(FormationLoadouts)
    e.catalog={'dolls':{'1008':1},'types':{str(i):[1,i,str(i)] for i in range(1,5)}}
    e.parts={};e.members={'1':'1008'};e.dolls={'1008':{'weapon_uid':'w'}}
    e.weapons={'w':{'owner_reference_status':'verified','equipped_doll_id':'1008'}};e.key_slots={'1008':[]}
    e.weapon_slots={'w':[dict(attachment_uid='',wire_position=str(i)) for i in range(1,5)]}
    assert set(e.current()['1']['parts'].values())=={None}
    e.panel_slot_evidence={1008:{'weapon_slot_context':{'all_empty_v36_corroborated':True}}}
    assert set(e.current()['1']['parts'].values())=={''}
    e.weapon_slots['w'].pop()
    assert set(e.current()['1']['parts'].values())=={None}
