from gfl2tool.services.key_allocation import allocate_keys, score_uids, ATTACK_RATIO
from gfl2tool.services.account_reference import common_key_contribution
from test_keys_and_progress import _static


def account():
    return {'dolls': {'1001': {'common_key_uids': [10]},
                      '1002': {'common_key_uids': [20]}},
            'common_keys_by_uid': {'10': {'key_id': 91001}, '20': {'key_id': 91003}}}


def test_transfer_replaces_taken_original_even_if_score_decreases():
    result = allocate_keys(_static(), account(), [(1001,60),(1002,60)], allow_reassign=True)
    assert not result['reason'] and not result['skipped']
    assert [r['new_uids'] for r in result['rows']] == [['20'],['10']]
    assert [r['gain'] for r in result['rows']] == [2,-2]


def test_infeasible_partial_transfer_is_not_returned():
    user = account()
    # First doll can take key 20. Second doll cannot complete 3 slots.
    user['common_keys_by_uid'].update({'30': {'key_id':91002}, '40': {'key_id':91002}})
    result = allocate_keys(_static(), user, [(1001,60),(1002,60)], allow_reassign=True, fill_empty=True)
    assert result['reason'] and not result['rows'] and result['changed'] == 0


def test_modern_bond_not_allocated_as_common_even_with_legacy_opt_in():
    p = _static()
    p['combined_key_properties'][0]['property_raw']['29'] = 100
    user = {'dolls':{'1001':{'common_key_uids':[10]}},'common_keys_by_uid':{
        '10':{'key_id':91001}, '20':{'key_id':911001,'key_type':'4','evolution_observation_status':'field_absent'}}}
    assert allocate_keys(p,user,[(1001,60)],include_combined=True)['rows'][0]['new_uids']==['10']
    assert score_uids(p,user['common_keys_by_uid'],['20'],base={},objective=ATTACK_RATIO,allow_combined=True) is None
    user['dolls']['1001']['common_key_uids']=[20]
    assert common_key_contribution(p,user,1001) is None


def test_missing_vector_not_same_as_observed_empty():
    p = _static()
    user = {'dolls':{'1001':{'common_key_uids':[],'common_uids_observed':False}},
        'common_keys_by_uid':{str(i):{'key_id':91001} for i in range(3)}}
    assert common_key_contribution(p,user,1001) is None
    assert not allocate_keys(p,user,[(1001,60)],fill_empty=True)['rows']
    user['dolls']['1001']['common_uids_observed']=True
    assert common_key_contribution(p,user,1001)['29']==0
    assert len(allocate_keys(p,user,[(1001,60)],fill_empty=True)['rows'][0]['new_uids'])==3


def test_unknown_baseline_keys_are_protected_before_transfer():
    p = _static()
    user = account()
    user['dolls']['1002']['common_key_uids'].append(30)
    user['common_keys_by_uid']['30'] = {'key_id':99999}
    result = allocate_keys(p,user,[(1001,60),(1002,60)],allow_reassign=True)
    assert not result['reason']
    assert result['rows'][0]['new_uids'] == ['10']
    assert len(result['skipped']) == 1
