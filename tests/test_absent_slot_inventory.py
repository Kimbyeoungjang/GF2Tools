from copy import deepcopy
import pytest
from gf2_account_import.account_panel import _panel_from_bundle
from gf2_account_import.bundle_import import read_bundle
from gf2_account_import.panel_references import read_static_csv
from gf2_account_import.panel_state_evidence import weapon_slot_evidence
from gfl2tool.services.formation_loadouts import FormationLoadouts
from test_v35_synthetic_integration import synthetic_bundle
from test_v36_copy_links import upgrade


@pytest.mark.parametrize('case,expected', [('complete',True),('v35',False),('owner_absent',False),('reverse_claim',False),('unsupported',False),('summary_mismatch',False),('no_observed_groups',False),('partial_target',False),('snapshot_unavailable',False)])
def test_absent_slot_vector(tmp_path,case,expected):
    p=synthetic_bundle(tmp_path/'fixture')
    if case!='v35': p=upgrade(p,tmp_path/'v36.zip')
    b=read_bundle(p)
    target=b.rows['weapons.csv'][0]; uid=int(target['uid']); other=str(uid+10000)
    b.rows['weapons.csv'].append(dict(target,uid=other,equipped_doll_id='0'))
    slots=b.rows['weapon_slot_observations.csv']; template=slots[0].copy()
    slots[:]=[dict(template,weapon_uid=other,wire_position=str(i),attachment_uid='') for i in range(1,5)]
    b.rows['attachments.csv'][0]['weapon_uid']='0'
    meta=b.manifest['weapon_slot_observations']
    meta.update(weapons_with_field8=1,weapons_with_supported_structure=1,observed_positions=4)
    if case=='owner_absent': b.rows['attachments.csv'][0]['weapon_uid']=''
    if case=='reverse_claim': b.rows['attachments.csv'][0]['weapon_uid']=str(uid)
    if case=='unsupported': meta['unsupported_weapons']=1
    if case=='summary_mismatch': meta['observed_positions']=5
    if case=='no_observed_groups': slots.clear(); meta.update(weapons_with_field8=0,weapons_with_supported_structure=0,observed_positions=0)
    if case=='partial_target': slots.append(dict(template,weapon_uid=str(uid),wire_position='1',attachment_uid=''));meta.update(weapons_with_field8=2,weapons_with_supported_structure=2,observed_positions=5)
    if case=='snapshot_unavailable': meta['status']='attachment_snapshot_unavailable'
    before=deepcopy((b.rows,b.manifest))
    ctx=weapon_slot_evidence(b)[uid]
    assert ctx['no_rows_v36_inventory_empty'] is expected
    assert not ctx['explicit_complete'] and not ctx['all_empty_v36_corroborated']
    if case in ('reverse_claim','snapshot_unavailable'):
        with pytest.raises(ValueError):
            _panel_from_bundle(b,(None,{}),read_static_csv())
    else:
        m=_panel_from_bundle(b,(None,{}),read_static_csv())['private_results'][1008]['metrics']
        t=m['attack']['base']['terms']['parts']
        assert (t['value']=='0') is expected
        if expected: assert 'no_rows_v36_complete_owner_inventory' in t['basis']
    assert (b.rows,b.manifest)==before


def test_formation_empty_without_wire_rows():
    e=FormationLoadouts.__new__(FormationLoadouts)
    e.catalog={'dolls':{'1008':1},'types':{str(i):[1,i,str(i)] for i in range(1,5)}}
    e.parts={};e.members={'1':'1008'};e.dolls={'1008':{'weapon_uid':'w'}}
    e.weapons={'w':{'owner_reference_status':'verified','equipped_doll_id':'1008'}};e.key_slots={'1008':[]};e.weapon_slots={}
    assert set(e.current()['1']['parts'].values())=={None}
    e.panel_slot_evidence={1008:{'weapon_slot_context':{'no_rows_v36_inventory_empty':True}}}
    assert set(e.current()['1']['parts'].values())=={''}
    e.weapon_slots['w']=[dict(attachment_uid='',wire_position='1')]
    assert set(e.current()['1']['parts'].values())=={None}
    e.weapon_slots.clear(); e.weapons['w']['owner_reference_status']='no_link_observed'
    assert set(e.current()['1']['parts'].values())=={None}
