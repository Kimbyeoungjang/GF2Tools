"""Only grounded support capture status is surfaced; no synthetic power claim."""
from gfl2tool.services.support_capture import support_inventory_summary


def test_empty_legacy_account_is_unknown():
    summary=support_inventory_summary(None)
    assert not summary['formations_captured']
    assert summary['owned_normal'] is None
    assert summary['free_normal'] is None
    assert summary['level'] is None


def test_support_captured_with_assigned_and_unassigned_chips():
    doc={'sections':{
        'support_formations':{
            'level':21,'selected_position_raw':1,
            'formations':[{'position':1,'used_capacity':12,'units':[None,{'unit_id':7}],
                           'frames':{'11':{'slots':['100',None,'101',None,None,None,None]}},
                           'special_slots':['300']},
                          {'position':2,'used_capacity':9,'units':[],
                           'frames':{'11':{'slots':['101',None,None,None,None,None,None]}},
                           'special_slots':[]}]},
        'support_chips':{
            'normal':{'100':{},'101':{},'102':{}},
            'special':{'300':{},'301':{}}},
        'support_unit_ids':[7,8],
    }}
    info=support_inventory_summary(doc)
    assert info['owned_normal']==3 and info['owned_special']==2
    assert info['assigned_normal_unique']==2 and info['assigned_special_unique']==1
    assert info['free_normal']==1 and info['free_special']==1
    assert [r['normal_slots'] for r in info['formations']]==[2,1]
    assert info['owned_units']==2


def test_partial_support_capture_never_claims_free_count():
    info=support_inventory_summary({'sections':{'support_chips':{'normal':{'1':{}},'special':{}}}})
    assert info['owned_normal']==1
    assert info['formations_captured'] is False
    assert info['free_normal'] is None
