"""Component provenance and source-isolation checks; synthetic account only."""
from copy import deepcopy
from fractions import Fraction as F

import pytest

from gf2_account_import.account_panel import _panel_from_bundle, primary_projection, term, part_terms, key_terms
from gf2_account_import.bundle_import import read_bundle
from gf2_account_import.doll_growth_catalog import affinity_thresholds, core_models
from gf2_account_import.panel_equipment import equipped_key_scenarios
from gf2_account_import.panel_ledger import Component, ledger
from gf2_account_import.panel_references import (
    affinity_gate_projection, cooperation, emblem_total, food_stage_values,
    management_for_model, read_static_csv,
)
from test_v35_synthetic_integration import synthetic_bundle
from test_v2_account_csv_validation import support_document, rows_from, serialize


@pytest.fixture
def account(tmp_path):
    return read_bundle(synthetic_bundle(tmp_path/'fixture'))


@pytest.fixture
def static():
    return read_static_csv()


def metric(account, static, **kwargs):
    return _panel_from_bundle(account, (None, {}), static, **kwargs)['private_results'][1008]['metrics']['attack']


def test_core_presence_and_model_validation(account, static):
    p = account.rows['doll_progress.csv'][0]
    core = lambda: metric(account, static)['base']['terms']['remolding']
    assert core()['value'] is None
    model = core_models()[1008]
    p.update(core_present='1', core_level='1', core_model_id=str(model), core_model_reference_status='catalog_consistent')
    assert core()['value'] is not None
    p['core_model_id'] = str(next(k for k in static[-1][2] if k != model))
    p['core_model_reference_status'] = 'doll_model_mismatch'
    assert core()['value'] is None


def test_class_zero_and_absent_are_distinct(account, static):
    row = account.rows['dolls.csv'][0]
    assert metric(account, static)['base']['terms']['doll']['value'] is None
    row.update(class_stage='0', class_stage_reference_status='explicit_zero')
    assert metric(account, static)['base']['terms']['doll']['value'] is not None
    row.update(class_stage='1', class_stage_reference_status='level_cap_mismatch')
    assert metric(account, static)['base']['terms']['doll']['value'] is None


def test_affinity_level_and_xp_conflict_withholds_bonus_and_oath(account, static):
    p=account.rows['doll_progress.csv'][0]
    p.update(affinity_level='6', affinity_cumulative_xp='0', affinity_reference_status='threshold_mismatch')
    m=metric(account,static)
    assert m['base']['terms']['affinity']['value'] is None
    assert m['bonus_pp']['terms']['oath']['value'] is None
    p.update(affinity_cumulative_xp=str(affinity_thresholds()[6][0]), affinity_reference_status='threshold_consistent')
    m=metric(account,static)
    assert m['base']['terms']['affinity']['value'] is not None
    assert m['bonus_pp']['terms']['oath']['value']=='5'


def test_affinity_gate_checks_xp_even_above_five():
    for status,xp in [('threshold_mismatch',0), ('xp_absent',None),('threshold_consistent',0)]:
        assert affinity_gate_projection(6,xp,status)['vowed_candidate'] is None
    assert affinity_gate_projection(6,13300,'threshold_consistent')['vowed_candidate'] is True
    assert affinity_gate_projection(6,13300,'threshold_consistent',False)['status']=='conflict'


def test_weapon_level_reference_mismatch_withholds_weapon(account,static):
    w=account.rows['weapons.csv'][0]
    assert metric(account,static)['base']['terms']['weapon']['value'] is not None
    w.update(level='61',level_reference_status='outside_observed_positive_range')
    assert metric(account,static)['base']['terms']['weapon']['value'] is None


def test_wrong_key_slot_role_withholds_key_not_double_counted(account):
    row=next(r for r in account.rows['doll_key_values.csv'] if r['kind']=='common_uids')
    original=ledger(account)[0][1008]
    assert original[3]['common_keys']==1
    row['kind']='bond_uids'
    comps,missing,_,info=ledger(account)[0][1008]
    assert 'key_type_or_owner_reference' in missing
    assert not any(c.source=='common_key_base' for c in comps)
    assert not info.get('common_keys')
    keys=equipped_key_scenarios(account.rows)[1008]
    prog={'common_uids_present':'1','bond_uids_present':'1','affinity_level':'1'}
    assert all(t['value'] is None for t in key_terms(comps,missing,prog,info,{1:0},keys,overlay=False).values())


def test_bond_scale_rejects_invalid_affinity():
    prog={'common_uids_present':'1','bond_uids_present':'1','affinity_level':'1'}
    comps=[Component('bond_key','property_raw',1,((29,20),))]
    keys={'blockers':[],'base_raw':{},'overlay_raw_candidate':{}}
    assert key_terms(comps,[],prog,{'bond_keys':1},{1:0},keys,overlay=False)[29]['value']=='2'
    assert key_terms(comps,['affinity'],prog,{'bond_keys':1},{1:0},keys,overlay=False)[29]['value'] is None


def test_weapon_nested_absent_uid_not_explicit_zero(account,static):
    rows=account.rows['weapon_slot_observations.csv']
    extra=dict(rows[0],wire_position='2',attachment_uid='0')
    rows.append(extra)
    # Existing part has missing affix data; use a stat without its own affix
    # blocker by replacing only the part structure with an explicit zero.
    part=account.rows['attachments.csv'][0]
    part.update(affix_reference_status='explicit_zero',affix_count='0')
    account.rows['attachment_affixes.csv'].clear()
    # Two rows are not a complete four-slot observation, even if neither UID is blank.
    assert metric(account,static)['base']['terms']['parts']['value'] is None
    rows.extend(dict(extra, wire_position=str(i)) for i in (3,4))
    assert metric(account,static)['base']['terms']['parts']['value']=='0'
    extra['attachment_uid']=''
    assert metric(account,static)['base']['terms']['parts']['value'] is None
    assert metric(account,static,scenario=True,assume_absent_slots_empty=True)['base']['terms']['parts']['value']=='0'
    # Missing or duplicate positions must not pass even the research hypothesis.
    rows[-1]['wire_position']='3'
    assert metric(account,static,scenario=True,assume_absent_slots_empty=True)['base']['terms']['parts']['value'] is None


def test_affix_amplified_only_and_no_double_count():
    comps=[Component('part_base','affix_flat_milli',1,((1,1100),)),
           Component('part_amplified_candidate','affix_flat_milli',1,((1,2200),)),
           Component('part_base','affix_percentage_points_milli',2,((29,1051),)),
           Component('part_amplified_candidate','affix_percentage_points_milli',2,((29,2102),))]
    out=part_terms(comps,[],{},round_each=True,weapon_slots_known=True)
    assert out[2]['value']=='3' and F(out[29]['value'])==F(22,10)
    out=part_terms(comps[:-1],[],{},round_each=True,weapon_slots_known=True)
    assert out[2]['value']=='3' and out[29]['value'] is None


def test_support_absent_stage_only_in_explicit_scenario(static):
    rows=rows_from(serialize(support_document())); refs=static[2]
    with pytest.raises(ValueError,match='stage unobserved'):
        cooperation(rows,refs)
    result=cooperation(rows,refs,assume_absent_stage_one=True)
    assert result['slots'][0]['stage_status']=='absent_first_stage_candidate'
    chip=next(r for r in rows['support_chips.csv'] if r['kind']=='special')
    stage=2; ref=refs[int(chip['model_id']),stage]
    chip.update(player_amplification_level=str(stage),amplification_break_record_id=str(ref[0]))
    result=cooperation(rows,refs)
    assert result['status']=='explicit_stage_static_reference'
    assert [F(x) for x in result['bonus_pp']]==[F(x,10) for x in ref[2][:3]]
    assert F(result['crit_damage_pp'])==F(ref[2][3],10)
    assert result['property_new_raw']==dict(ref[3])


def test_support_present_empty_vector_is_zero_missing_vector_is_unknown(static):
    doc=support_document(); form=doc['sections']['support_formations']['formations'][0]
    for slots in ([],[None]):
        form['special_slots']=slots
        assert cooperation(rows_from(serialize(doc)),static[2])['bonus_pp']==['0']*3
    form['special_slots']=None
    with pytest.raises(ValueError,match='slot state absent'):
        cooperation(rows_from(serialize(doc)),static[2])


def test_support_duplicate_uid_rejected(static):
    rows=rows_from(serialize(support_document()))
    rows['support_special_slots.csv'].append(dict(rows['support_special_slots.csv'][0],slot_position='2'))
    with pytest.raises(ValueError,match='duplicate equipped chip'):
        cooperation(rows,static[2],assume_absent_stage_one=True)


def test_management_food_emblem_and_exact_aggregation(static):
    control,food,_,roles,links,_=static
    mg=management_for_model(1008,1,roles,control)
    assert mg==control[1][1][roles[1008][1]]
    foodval=food_stage_values(food,(3,0,0))[0]
    assert foodval==next(v[2] for _,p,s,l,_,_,v in food if (p,s,l)==(1,0,3))
    iid=next(iter(links)); e=emblem_total([{'item_id':str(iid),'item_category_code':'150','quantity':'1'}],links,inventory_complete=True)
    assert e==links[iid][2]
    flat={'management':term(mg[0]),'food':term(foodval),'doll':term(100),'cooperation':term(0)}
    rates={k:term(0) for k in flat}; rates['cooperation']=term(F(3,2))
    before=deepcopy((flat,rates)); result=primary_projection(flat,rates,term(e[0]))
    expected=F(100+mg[0]+foodval)*F(203,200)+e[0]
    assert F(result['modeled_total'])==expected
    assert sum(F(r['value']) for r in result['contributions'].values())==expected
    assert (flat,rates)==before


def test_emblem_unknown_inventory_and_duplicate_rejected(static):
    links=static[4]; iid=next(iter(links)); row={'item_id':str(iid),'item_category_code':'150','quantity':'1'}
    with pytest.raises(ValueError): emblem_total([row],links,inventory_complete=False)
    with pytest.raises(ValueError): emblem_total([row,row],links,inventory_complete=True)


def test_level_one_without_xp_keeps_known_zero_affinity_not_missing_xp(account, static):
    p=account.rows['doll_progress.csv'][0]
    p.update(affinity_present='1',affinity_level='1',affinity_cumulative_xp='',affinity_reference_status='xp_absent')
    a=metric(account,static)['base']['terms']['affinity']
    assert a['value']=='0' and a['basis']=='affinity_level_one_no_xp_candidate'
    assert affinity_gate_projection(1,None,'xp_absent',False)['vowed_candidate'] is False
    assert affinity_gate_projection(1,None,'xp_absent',True)['status']=='conflict'
    p.update(affinity_level='2')
    assert metric(account,static)['base']['terms']['affinity']['value'] is None
    p.update(affinity_level='1',affinity_cumulative_xp='9999')
    assert metric(account,static)['base']['terms']['affinity']['value'] is None


def test_missing_support_stage_only_preserves_invariant_properties(static):
    rows=rows_from(serialize(support_document()))
    chip=next(r for r in rows['support_chips.csv'] if r['kind']=='special')
    model=int(chip['model_id'])
    refs={(model,1):(1,2,(25,30,20,0),()),(model,2):(3,4,(27,30,22,0),())}
    result=cooperation(rows,refs,allow_stage_invariant=True)
    assert result['bonus_pp']==[None,'3',None]
    assert result['crit_damage_pp']=='0'
    assert result['property_new_raw'] is None and result['slots'][0]['stage'] is None
    assert result['status']=='stage_invariant_static_candidate'
    refs[(model,2)]=(3,4,(27,30,22,5),())
    assert cooperation(rows,refs,allow_stage_invariant=True)['crit_damage_pp'] is None


def test_funeral_bell_exact_screen_shape_only(account):
    from gf2_account_import.panel_equipment import key_stage_scenarios, observed_key_overlay
    row=account.rows['common_keys.csv'][0]
    row.update(key_id='901044',key_type='2',evolution_observation_status='structure_candidate',
               evolution_option_count_candidate='3',evolution_stat_code_1='29',evolution_stage_candidate_1='10',
               evolution_stat_code_2='10',evolution_stage_candidate_2='10',evolution_stat_code_3='9',evolution_stage_candidate_3='1')
    scenario=key_stage_scenarios(row,linear=True)
    assert observed_key_overlay(row,scenario)
    assert scenario['additive_candidate'][29]==100
    keys=equipped_key_scenarios(account.rows)[1008]
    assert keys['observed_overlay_raw_candidate']=={29:50,10:50,9:5}
    assert keys['uncertain_fields']==[]
    row['evolution_stage_candidate_3']='2'
    assert not observed_key_overlay(row,key_stage_scenarios(row,linear=True))
    assert set(equipped_key_scenarios(account.rows)[1008]['uncertain_fields'])=={29,10,9}


def test_absent_core_zero_only_in_explicit_guarded_scenario(account, static):
    p=account.rows['doll_progress.csv'][0]
    assert metric(account,static)['base']['terms']['remolding']['value'] is None
    assert metric(account,static,scenario=True)['base']['terms']['remolding']['value'] is None
    with pytest.raises(ValueError,match='scenario=True'):
        metric(account,static,assume_absent_core_empty=True)
    result=metric(account,static,scenario=True,assume_absent_core_empty=True)['base']['terms']['remolding']
    assert result['value']=='0' and result['basis']=='absent_core_empty_hypothesis'
    p.update(core_present='1',core_model_reference_status='model_absent')
    assert metric(account,static,scenario=True,assume_absent_core_empty=True)['base']['terms']['remolding']['value'] is None


def test_four_slot_vector_blank_as_empty_only_in_explicit_scenario(account, static):
    rows=account.rows['weapon_slot_observations.csv']
    part=account.rows['attachments.csv'][0]
    part.update(affix_reference_status='explicit_zero',affix_count='0')
    account.rows['attachment_affixes.csv'].clear()
    for pos in (2,3,4):
        rows.append(dict(rows[0],wire_position=str(pos),attachment_uid=''))
    assert metric(account,static)['base']['terms']['parts']['value'] is None
    options={'scenario':True,'assume_absent_slots_empty':True}
    t=metric(account,static,**options)['base']['terms']['parts']
    assert t['value']=='0' and 'partial_slots_empty_hypothesis' in t['basis']
    # Missing or duplicate positions must not qualify.
    rows[-1]['wire_position']='3'
    assert metric(account,static,**options)['base']['terms']['parts']['value'] is None
    rows[-1]['wire_position']='4'
    # A blank reverse owner anywhere makes the inventory insufficient evidence.
    extra=dict(part,uid='99999',weapon_uid='')
    account.rows['attachments.csv'].append(extra)
    assert metric(account,static,**options)['base']['terms']['parts']['value'] is None


def test_single_empty_slot_with_three_verified_links(account, static):
    from gf2_account_import.panel_state_evidence import weapon_slot_evidence
    rows=account.rows['weapon_slot_observations.csv']
    part=account.rows['attachments.csv'][0]
    part.update(affix_reference_status='explicit_zero',affix_count='0')
    account.rows['attachment_affixes.csv'].clear()
    for i in (2,3):
        uid=str(99990+i)
        account.rows['attachments.csv'].append(dict(part,uid=uid))
        rows.append(dict(rows[0],wire_position=str(i),attachment_uid=uid))
    rows.append(dict(rows[0],wire_position='4',attachment_uid=''))
    before=deepcopy(rows)
    state=weapon_slot_evidence(account)[int(rows[0]['weapon_uid'])]
    assert state['single_empty_corroborated'] and not state['explicit_complete']
    t=metric(account,static)['base']['terms']['parts']
    assert t['value']=='0' and 'single_empty_slot_removal_corroborated' in t['basis']
    assert rows==before
    account.rows['attachments.csv'].append(dict(part,uid='99999',weapon_uid=''))
    assert not weapon_slot_evidence(account)[int(rows[0]['weapon_uid'])]['single_empty_corroborated']
    assert metric(account,static)['base']['terms']['parts']['value'] is None
