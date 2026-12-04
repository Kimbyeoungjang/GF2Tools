"""Static-table support slot feasibility and safe allocation regression."""
from copy import deepcopy

from gfl2tool.services.support_allocation import suggest_support_chips


def fixture():
    slots=[]
    for frame in range(1,7):
        for position in range(1,8):
            tier=1 if position<5 else 2 if position<7 else 3
            slots.append({'id':(frame-1)*7+position,'frame_type':frame,
                          'slot_position':position,'chip_tier':tier,
                          'capacity_cost':{1:6,2:12,3:24}[tier]})
    ref={'support_slots':slots,'support_normal':[
        {'id':1,'attribute_id':1,'chip_tier':1},
        {'id':2,'attribute_id':2,'chip_tier':1},
        {'id':3,'attribute_id':1,'chip_tier':2},
    ]}
    doc={'status':{'support_formations':'observed','support_chips':'observed'},
         'sections':{
             'support_formations':{'formations':[
                 {'position':1,'used_capacity':12,'frames':{
                     '1':{'frame_id':1,'slots':['100','101',None,None,None,None,None]}}},
                 {'position':2,'used_capacity':6,'frames':{
                     '1':{'frame_id':1,'slots':['102',None,None,None,None,None,None]}}},
             ]},
             'support_chips':{'normal':{
                 '100':{'uid':'100','model_id':1,'attributes':[10,0,0,0,0,0]},
                 '101':{'uid':'101','model_id':1,'attributes':[20,0,0,0,0,0]},
                 '102':{'uid':'102','model_id':1,'attributes':[100,0,0,0,0,0]},
                 '103':{'uid':'103','model_id':1,'attributes':[40,0,0,0,0,0]},
                 '104':{'uid':'104','model_id':2,'attributes':[999,0,0,0,0,0]},
                 '105':{'uid':'105','model_id':3,'attributes':[888,0,0,0,0,0]},
             },'special':{}}
         }}
    return doc,ref


def test_only_unassigned_compatible_chips_used_without_modifying_account():
    doc,ref=fixture();snapshot=deepcopy(doc)
    result=suggest_support_chips(doc,ref,formation_positions=[1],weights=(1,0,0,0,0,0))
    assert result['status']=='ok'
    assert result['checked_slots']==2
    assert result['protected_uids']==1
    assert result['total_gain']==30
    assert [(r['old_uid'],r['new_uid']) for r in result['changes']]==[('100','103')]
    assert doc==snapshot


def test_wrong_grade_or_frame_does_not_qualify():
    doc,ref=fixture();result=suggest_support_chips(doc,ref,formation_positions=[1])
    assert result['status']=='ok'
    assert all(r['new_uid'] not in ('104','105','102') for r in result['changes'])


def test_all_groups_cannot_reuse_one_uid():
    doc,ref=fixture()
    result=suggest_support_chips(doc,ref,formation_positions=[1,2])
    assert result['status']=='ok'
    assert result['checked_slots']==3
    assert result['total_gain']==30
    assert result['reused_uids']==3
    assert len({r['new_uid'] for r in result['changes']})==len(result['changes'])


def test_perfect_assignment_does_not_suggest_spurious_reordering():
    doc,ref=fixture();doc['sections']['support_chips']['normal']['103']['attributes'][0]=0
    result=suggest_support_chips(doc,ref,formation_positions=[1])
    assert result['status']=='ok'
    assert result['changes']==[]
    assert result['total_gain']==0


def test_status_missing_and_old_reference_fail_closed():
    doc,ref=fixture()
    assert suggest_support_chips(None,ref)['status']=='missing_capture'
    doc['status']['support_chips']='missing'
    assert suggest_support_chips(doc,ref)['status']=='missing_capture'
    doc['status']['support_chips']='observed'
    assert suggest_support_chips(doc,{'support_normal':ref['support_normal']})['status']=='missing_reference'


def test_mismatched_capacity_and_equipment_tier_rejected():
    doc,ref=fixture();doc['sections']['support_formations']['formations'][0]['used_capacity']=15
    assert suggest_support_chips(doc,ref)['status']=='capacity_mismatch'
    doc['sections']['support_formations']['formations'][0]['used_capacity']=12
    doc['sections']['support_chips']['normal']['100']['model_id']=3
    assert suggest_support_chips(doc,ref)['status']=='unsupported_layout'


def test_invalid_weight_or_selection_fail_closed():
    doc,ref=fixture()
    assert suggest_support_chips(doc,ref,weights=(0,0,0,0,0,0))['status']=='invalid_weights'
    assert suggest_support_chips(doc,ref,formation_positions=[1,1])['status']=='invalid_selection'
    assert suggest_support_chips(doc,ref,formation_positions=[3])['status']=='invalid_selection'


def test_empty_slots_are_never_automatically_filled():
    doc,ref=fixture()
    result=suggest_support_chips(doc,ref,formation_positions=[1])
    assert result['checked_slots']==2
    assert result['changes'][0]['slot_position']==1


def test_malformed_unused_candidates_excluded_and_installed_model_rejected():
    from gfl2tool.services.support_allocation import suggest_support_layout
    doc, ref = fixture()
    owned = doc['sections']['support_chips']['normal']
    expected = suggest_support_layout(doc, ref, 1, 24)
    owned['bad-model'] = {'model_id': [], 'attributes': [999] * 6}
    owned[''] = {'model_id': 1, 'attributes': [999] * 6}
    owned[42] = {'model_id': 1, 'attributes': [999] * 6}
    assert suggest_support_layout(doc, ref, 1, 24) == expected
    owned['100']['model_id'] = []
    assert suggest_support_layout(doc, ref, 1, 24)['status'] == 'unsupported_layout'


def test_missing_other_formation_frames_fail_closed():
    from gfl2tool.services.support_allocation import suggest_support_layout
    doc, ref = fixture()
    other = doc['sections']['support_formations']['formations'][1]
    other['frames'] = None
    other['used_capacity'] = None
    assert suggest_support_layout(doc, ref, 1, 24)['status'] == 'invalid_capture'
