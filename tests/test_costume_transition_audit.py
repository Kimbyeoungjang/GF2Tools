"""RC53 observed transitions, with synthetic in-memory account documents."""
from copy import deepcopy
import pytest
from tools.costume_transition_audit import compare_costume_snapshots


def doc(raw, wardrobe_status='observed'):
    return {'status': {'dolls':'observed', 'wardrobe_11627':wardrobe_status},
            'sections': {'dolls': {'wardrobe_11101': {
                '1':{'costume_id':1,'state_raw':raw},
                '2':{'costume_id':2,'state_raw':0x111},
            }}}}


def test_one_lower_part_changes_and_other_nibbles_preserved():
    before, after = doc(0x321), doc(0x331, 'missing')
    originals = deepcopy((before, after))
    result = compare_costume_snapshots(before, after)
    assert result == {'source':'11101', 'compared':2, 'changed_costumes':1,
             'unknown_part_changes':0, 'changed_parts':{'상의':0,'하의':1,'다리':0},
             'missing_from_after':0,'new_in_after':0,
             'source_11627_before':'observed','source_11627_after':'missing',
             'source_11627_comparable_across_snapshots':False}
    assert originals == (before, after)
    assert 'uid' not in repr(result).lower()


def test_unrecognized_states_are_not_assigned_parts():
    d = compare_costume_snapshots(doc(0x333), doc(0x432))
    assert d['changed_costumes'] == 1 and d['unknown_part_changes'] == 1
    assert not any(d['changed_parts'].values())


def test_missing_dolls_is_explicit_not_zero_changes():
    a = doc(0x321)
    a['status']['dolls'] = 'missing'
    with pytest.raises(ValueError, match='observed'):
        compare_costume_snapshots(a, doc(0x331))


def test_new_and_deleted_costume_counts_without_user_id_leaks():
    a, b = doc(0x321), doc(0x321)
    del b['sections']['dolls']['wardrobe_11101']['2']
    b['sections']['dolls']['wardrobe_11101']['3'] = {'costume_id':3,'state_raw':0x111}
    d = compare_costume_snapshots(a, b)
    assert d['compared']==1 and d['missing_from_after']==1 and d['new_in_after']==1
    assert d['changed_costumes']==0
