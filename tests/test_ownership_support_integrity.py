"""V35 current ownership and support summaries, independent of saved plans."""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from gfl2tool.services.equipment_planner import equipped_weapon
from gfl2tool.services.formation_loadouts import FormationLoadouts
from gfl2tool.services.integrated_formation import _audit_final_ownership
from gfl2tool.services.key_allocation import allocate_keys, key_owner_compatible
from gfl2tool.services.support_allocation import suggest_support_chips, suggest_support_layout
from gfl2tool.services.support_capture import support_inventory_summary
from gfl2tool.services.support_stage_allocation import suggest_support_stage_layout
from test_integrated_formation_joint_resources import _scenario
from test_support_allocation import fixture
from test_v2_account_csv_validation import support_document


def owner(status, present, did):
    return {'reference_status': status, 'owner_field_present': present, 'owner_doll_id': did}


@pytest.mark.parametrize('link,did,expected', [
    (owner('verified','1','1'),1,True),
    (owner('verified','1','2'),1,False),
    (owner('slot_only','0',''),1,True),
    (owner('slot_only','1','0'),1,False),
    (owner('owner_only','1','2'),None,False),
    (owner('detached','0',''),None,False),
    (owner('detached','1','0'),None,True),
    (None,None,False),
])
def test_reverse_owner_state(link,did,expected):
    assert key_owner_compatible({'owner_link':link},did) is expected


def test_reverse_only_key_protected_by_allocator_and_independent_replay():
    payload, imported, plan, _, _ = _scenario()
    imported['common_keys_by_uid']['k_old']['owner_link'] = owner('verified','1','1')
    imported['common_keys_by_uid']['k_new']['owner_link'] = owner('owner_only','1','2')
    before = deepcopy(imported)
    result = allocate_keys(payload,imported,[(1,60)])
    assert result['changed'] == 0 and result['unbound_count'] == 0
    with pytest.raises(ValueError,match='다른 인형'):
        _audit_final_ownership(imported,{'rows':[{'doll_id':1,'old_uids':['k_old'],'new_uids':['k_new']}]}, {'rows':[]},plan,payload=payload)
    assert imported == before
    imported['common_keys_by_uid']['k_new']['owner_link'] = owner('detached','1','0')
    assert allocate_keys(payload,imported,[(1,60)])['changed'] == 1


@pytest.mark.parametrize('direct', [0, 81])
def test_contradictory_direct_weapon_is_not_replaced_by_reverse_join(direct):
    _,imported,_,_,_ = _scenario()
    imported['dolls']['1']['weapon_uid'] = direct
    imported['weapons_by_uid']['81']['equipped_doll_id'] = 2
    imported['weapons_by_uid']['82']['equipped_doll_id'] = 1
    assert equipped_weapon(imported,1) == (None,None)
    imported['dolls']['1']['weapon_uid'] = None
    assert equipped_weapon(imported,1)[0] == '82'


def test_two_reverse_claims_are_not_valid_even_with_direct_match():
    _,imported,_,_,_ = _scenario()
    imported['weapons_by_uid']['82']['equipped_doll_id'] = 1
    assert equipped_weapon(imported,1) == (None,None)


def test_saved_key_reference_is_independent_from_current_owner():
    catalog = {'schema':1,'reference_sha256':'test','dolls':{'1':1},'weapons':{},'parts':{},'types':{},'key_names':{}}
    rows = {'common_keys.csv':[{'uid':'40','key_type':'2'}],
            'doll_key_values.csv':[{'doll_id':'1','kind':'common_uids','position':'1','value':'40'}],
            'equipment_owner_links.csv':[{'kind':'common_key','uid':'40',**owner('slot_mismatch','1','2')}]}
    plan={'members':[{'position':1,'doll_id':1}]}
    source={'bundle_sha256':'archive','slots':[{'slot_position':'1','doll_id':'1','weapon_reference_status':'empty','weapon_uid':'',
             'equipment':[{'reference_kind':'common_key','key_role':'common_key','reference_position':'1','reference_status':'verified','uid':'40'}]}]}
    def engine():
        return FormationLoadouts({'bundle_sha256':'archive','reference_data':{'sha256':'test'},'rows':rows},SimpleNamespace(sha256='test'),plan,source,catalog)
    assert engine().current()['1']['keys']==[None,None,None]
    assert engine().captured()['1']['keys']==['40',None,None]
    rows['equipment_owner_links.csv'][0].update(owner('verified','1','1'))
    assert engine().current()['1']['keys']==['40',None,None]
    rows['doll_key_values.csv'].append({'doll_id':'2','kind':'bond_uids','position':'1','value':'40'})
    assert engine().current()['1']['keys']==[None,None,None]


@pytest.mark.parametrize('field,value',[('capacity_cost',5),('chip_tier',4),('frame_type',7)])
def test_slot_reference_rejected_by_all_support_modes(field,value):
    doc,ref=fixture();ref['support_slots'][0][field]=value
    assert suggest_support_chips(doc,ref)['status']=='invalid_reference'
    assert suggest_support_layout(doc,ref,1,24)['status']=='invalid_reference'
    assert suggest_support_stage_layout(doc,ref,1,24,base=[0]*6,required=[0]*6)['status']=='invalid_reference'


def test_unobserved_special_slots_and_unit_id_do_not_become_counts():
    doc=support_document(); data=doc['sections']['support_formations']['formations'][0]
    data['special_slots']=None
    data['units'].append({'unit_id':None,'skill_id':None,'ammunition_ids':[]})
    result=support_inventory_summary(doc)
    assert result['free_special'] is None and result['assigned_special_unique'] is None
    assert result['formations'][0]['special_slots'] is None
    assert result['formations'][0]['unit_count']==1
    data['special_slots']=[]
    assert support_inventory_summary(doc)['free_special']==1


def test_v35_protected_pool_reserves_unknown_and_reverse_only_gear():
    from gfl2tool.services.integrated_loadouts import _ProtectedPool
    engine = SimpleNamespace(members={'1':'1'}, parts={
        'unknown':{'weapon_uid':''},'free':{'weapon_uid':'0'},
        'external':{'weapon_uid':'99'},'planned':{'weapon_uid':'99'}},
        keys=dict.fromkeys(('unknown','free','reverse','bond','planned','member')),
        key_slots={'1':[{'kind':'common_uids','value':'member'}, {'kind':'bond_uids','value':'bond'}]},
        key_owners={'free':owner('detached','1','0'), 'reverse':owner('owner_only','1','2'),
                    'bond':owner('verified','1','1'), 'member':owner('verified','1','1')})
    baseline={'1':{'weapon':'1','parts':{'1':'planned'},'keys':['planned',None,None]}}
    pool=_ProtectedPool(engine,baseline)
    assert pool.parts == {'unknown','external'}
    assert pool.keys == {'unknown','reverse','bond'}


def test_v35_projection_preserves_absent_owner_fields(tmp_path):
    from test_v35_synthetic_integration import synthetic_bundle
    from gfl2tool.services.account_v35 import _project, read_application_session
    archive=synthetic_bundle(tmp_path/'fixture')
    session,bundle=read_application_session(archive, tmp_path, include_bundle=True)
    # Exercise the compatibility projection of an already validated in-memory
    # row shape. This is not a fabricated claim of full-bundle validation.
    bundle.rows['attachments.csv'][0]['weapon_uid']=''
    bundle.rows['dolls.csv'][0]['weapon_uid']=''
    out=tmp_path/'out';out.mkdir()
    _,payload,_,_=_project(out,bundle,session,{})
    assert payload['attachments_by_uid']['201']['weapon_uid'] is None
    assert payload['dolls']['1008']['weapon_uid'] is None
    assert payload['common_keys_by_uid']['301']['owner_link']['reference_status']=='verified'
    bundle.rows['attachments.csv'][0]['weapon_uid']='0'
    bundle.rows['dolls.csv'][0]['weapon_uid']='0'
    _,payload,_,_=_project(out,bundle,session,{})
    assert payload['attachments_by_uid']['201']['weapon_uid']==0
    assert payload['dolls']['1008']['weapon_uid']==0
