from gfl2tool.services.inventory_presentation import (
    common_key_copy_roles, common_key_copy_selection, common_key_copy_summary,
    common_key_instance_detail,
)
from gf2_account_import.common_key_copy_links import validate_rows


def records():
    keys = [dict(uid=str(i), key_id='10') for i in range(1, 5)]
    observations = [dict(uid=str(i), field6_status='observed' if i==1 else 'field_absent',
                         copy_uids='2' if i==1 else '') for i in range(1, 5)]
    links = validate_rows(observations, keys)
    return [{**r, 'copy_observation': links[r['uid']], 'evolution_observation_status':'field_absent'} for r in keys]


def test_roles_do_not_infer_unlinked_original():
    rows = records()
    assert [common_key_copy_roles(r) for r in rows] == [('source',), ('copy',), ('unknown',), ('unknown',)]
    assert common_key_copy_roles({}) == ('unknown',)
    assert common_key_copy_summary(rows) == {'source':1, 'copy':1, 'unknown':2}


def test_filters_keep_physical_identity_and_do_not_mutate():
    rows = records()
    assert common_key_copy_selection(rows) == rows
    assert [r['uid'] for r in common_key_copy_selection(rows, 'copy')] == ['2']
    assert [r['uid'] for r in common_key_copy_selection(rows, 'source')] == ['1']
    assert [r['uid'] for r in common_key_copy_selection(rows, 'unknown')] == ['3','4']
    assert len(rows) == 4


def test_privacy_and_independent_upgrade_status():
    rows = records()
    source, copy = rows[:2]
    source.update(uid='1234567', evolution_observation_status='structure_candidate', evolution_stat_code_1='9', evolution_stage_candidate_1='10')
    copy['uid'] = '9876543'
    assert '치명타 10단계' in common_key_instance_detail(source)
    text = common_key_instance_detail(copy)
    assert '복각 공용키' in text and '미수집' in text and '10단계' not in text
    assert 'UID' not in text and '9876543' not in text
    assert '원본 UID 1' in common_key_instance_detail(copy, developer=True)


def test_chain_roles_not_miscounted_as_partition():
    row = {'copy_observation': {'field6_status':'observed','observed_copy_count':1,'linked_as_copy':True,'original_uid':'9'}}
    assert common_key_copy_roles(row) == ('source','copy')
    assert common_key_copy_summary([row]) == {'source':1,'copy':1,'unknown':0}
