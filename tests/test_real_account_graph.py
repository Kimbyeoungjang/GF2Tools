"""Alternate-form weapon ownership is isolated, never offered for allocation."""
import pytest
from gf2_account_import.equipment_graph_audit import audit_equipment_graph
from gfl2tool.services.doll_combat.team_account import _graph_ready
from test_owned_weapons import inventory, pool


def distinct_form(b):
    b.rows['weapons.csv'][1].update(equipped_doll_id='1999',owner_reference_status='verified')
    b.rows['additional_doll_observations.csv']=[dict(doll_id='1999',weapon_uid=b.rows['weapons.csv'][1]['uid'])]


def test_separate_form_does_not_block_normal_inventory():
    b,ids=inventory(); distinct_form(b)
    graph=audit_equipment_graph(b)
    assert graph['current_doll_weapons']['counts']['reverse_without_matching_claim']==1
    assert graph['separate_records']['distinct_separate_weapon_reverse_matches']==1
    assert _graph_ready(graph,'current_doll_weapons')
    p=pool(b,ids)
    assert p['baseline_ready'] and len(p['choices'])==1
    assert p['excluded_counts']=={'additional_form_claim':1}


@pytest.mark.parametrize('change',['wrong_owner','wrong_weapon','duplicate_claim','normal_owner','extra_orphan'])
def test_separate_record_does_not_excuse_unmatched_reverse(change):
    b,ids=inventory(extras=2); distinct_form(b)
    extra=b.rows['additional_doll_observations.csv']
    if change=='wrong_owner':extra[0]['doll_id']='1998'
    elif change=='wrong_weapon':extra[0]['weapon_uid']=b.rows['weapons.csv'][2]['uid']
    elif change=='duplicate_claim':extra.append(dict(extra[0]))
    elif change=='normal_owner':
        extra[0]['doll_id']='1051'; b.rows['weapons.csv'][1]['equipped_doll_id']='1051'
    elif change=='extra_orphan':b.rows['weapons.csv'][2]['equipped_doll_id']='1998'
    assert not _graph_ready(audit_equipment_graph(b),'current_doll_weapons')
    with pytest.raises(ValueError,match='소유 관계'):pool(b,ids)


@pytest.mark.parametrize('change,ready',[('none',True),('wrong_count',False),('unknown_owner',False),('unsupported',False),('partial',False),('unknown_inventory',False)])
def test_no_slot_rows_use_existing_v36_inventory_evidence(change,ready):
    b,ids=inventory()
    target=b.rows['weapons.csv'][0]['uid']
    b.rows['weapon_slot_observations.csv'][:]=[r for r in b.rows['weapon_slot_observations.csv'] if r['weapon_uid']!=target]
    b.rows['attachments.csv'].clear()
    b.manifest['account_data_contract']=36
    b.manifest['weapon_slot_observations'].update(weapons_with_field8=1,weapons_with_supported_structure=1,observed_positions=4,unsupported_weapons=0)
    if change=='wrong_count':b.manifest['weapon_slot_observations']['observed_positions']=5
    elif change=='unknown_owner':b.rows['attachments.csv'].append(dict(uid='1234',weapon_uid=''))
    elif change=='unsupported':b.manifest['weapon_slot_observations']['unsupported_weapons']=1
    elif change=='partial':b.rows['weapon_slot_observations.csv'].append(dict(weapon_uid=target,wire_position='1',attachment_uid='0'))
    elif change=='unknown_inventory':b.manifest['account_data_contract']=35
    p=pool(b,ids)
    assert p['baseline_ready'] is ready
    if ready: assert p['choices'][0]['set_skill_id']==0


@pytest.mark.parametrize('change,ready',[('none',True),('other_model',False),('parent_stage',False),('no_link',False),('parent_unknown',False),('child_unknown',False)])
def test_corroborated_copy_without_inheriting_enhancement(change,ready):
    from test_account_traits import key, pool as trait_pool
    b,ids=inventory()
    parent=key(b,1,model=901070,evolution_observation_status='structure_candidate',evolution_option_count_candidate='3',
               evolution_stat_code_1='29',evolution_stage_candidate_1='10',evolution_stat_code_2='10',evolution_stage_candidate_2='10',evolution_stat_code_3='9',evolution_stage_candidate_3='10')
    child=key(b,2,model=901070,evolution_observation_status='field_absent',evolution_option_count_candidate='')
    b.rows['common_key_copy_links.csv']=[dict(uid=parent,field6_status='observed',copy_uids=child),dict(uid=child,field6_status='field_absent',copy_uids='')]
    keys=b.rows['common_keys.csv']
    if change=='other_model':
        keys[0]['key_id']=keys[1]['key_id']='901044'
    elif change=='parent_stage':keys[0]['evolution_stage_candidate_3']='9'
    elif change=='no_link':b.rows['common_key_copy_links.csv'][0].update(field6_status='field_absent',copy_uids='')
    elif change=='parent_unknown':keys[0]['evolution_observation_status']='field_absent'
    elif change=='child_unknown':keys[1]['evolution_observation_status']='withheld_unrecognized'
    p=trait_pool(b,ids)
    child_choice=p['key_choices'][1]
    assert (child_choice['panel_properties'] is not None) is ready
    if ready:
        assert child_choice['linked_as_copy']
        assert child_choice['panel_basis']=='corroborated_901070_copy_base_only'
        assert [child_choice['panel_properties'][k] for k in ('29','9','10')]==['5','0','0']
        assert [p['key_choices'][0]['panel_properties'][k] for k in ('29','9','10')]==['5','5','5']
