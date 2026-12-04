"""The two wardrobe reports are separate observations, not merge candidates."""
from copy import deepcopy
from gfl2tool.services.costume_source_audit import compare_costume_sources
from gfl2tool.services.costume_part_state import costume_part_choices


def document():
    return {
        'status': {'dolls': 'observed', 'wardrobe_11627': 'observed'},
        'sections': {
            'dolls': {'wardrobe_11101': {
                '99': {'costume_id': 99, 'state_raw': 0x321},
                '100': {'costume_id': 100, 'state_raw': 0x111},
                '101': {'costume_id': 101, 'state_raw': None},
                '102': {'costume_id': 102, 'state_raw': 0x222},
            }},
            'wardrobe_11627': {
                '99': {'costume_id': 99, 'state_raw': 0x111},
                '100': {'costume_id': 100, 'state_raw': 0x111},
                '101': {'costume_id': 101, 'state_raw': 0x111},
                '103': {'costume_id': 103, 'state_raw': 0x111},
            },
        },
    }


def test_costume_source_counts_and_never_merges_raw_values():
    doc = document()
    old = deepcopy(doc)
    assert compare_costume_sources(doc) == {
        'comparable': True, 'matching': 1, 'conflicting': 1,
        'unknown': 1, 'only_11101': 1, 'only_11627': 1,
    }
    assert doc == old
    assert costume_part_choices(doc['sections']['dolls']['wardrobe_11101']['99']['state_raw']) == (1, 2, 3)


def test_missing_or_unknown_wardrobe_source_is_not_zero_conflict_claim():
    doc = document()
    doc['status']['wardrobe_11627'] = 'missing'
    res = compare_costume_sources(doc)
    assert res['comparable'] is False
    doc['status']['wardrobe_11627'] = 'invalid'
    assert compare_costume_sources(doc)['comparable'] is False


def test_empty_but_observed_is_a_valid_comparison():
    doc = document()
    doc['sections']['wardrobe_11627'] = {}
    res = compare_costume_sources(doc)
    assert res['comparable'] and res['only_11101'] == 4
