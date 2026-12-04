"""Public synthetic account data; actual static reference, no private capture."""
import csv
import io
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

from gf2_account_import.account_csv import CSV_SCHEMA, deserialize, serialize
from gf2_account_import.account_extension import SCHEMA, VERSION, TYPES
from gf2_account_import.bundle_import import optional_state
from gf2_account_import.reference_data import baseline
from gf2_account_import.support_stage_candidates import support_stage_candidates
from gfl2tool.services.support_observations import SupportObservations


def support_document():
    # IDs below are static catalog IDs; all UIDs and inventory are synthetic.
    chips = {str(n): {'uid': str(n), 'model_id': 2101206,
                      'attributes': [0, 0, 0, 0, 0, 40]} for n in range(100, 105)}
    special = {'200': {'uid': '200', 'model_id': 2201601,
                       'current_player_amplification_level': None}}
    form = {'position': 1, 'used_capacity': 6,
            'units': [{'unit_id': 1001, 'skill_id': 10105, 'ammunition_ids': []}, None],
            'attributes': {str(i): {'attribute_id': i, 'value': 960 if i == 6 else 920}
                           for i in range(1, 7)},
            'frames': {'6': {'frame_id': 6, 'slots': ['100', None, None, None, None, None, None]}},
            'special_slots': ['200']}
    sections = {'support_formations': {'level': 60, 'selected_position_raw': 1,
                                      'ammunition_ids': [], 'formations': [form]},
                'support_chips': {'normal': chips, 'special': special},
                'support_unit_ids': [1001],
                'achievement_states': {'rows': {}, 'counted_state1': 0},
                'remoldings': {}, 'dolls': {'rows': {}, 'wardrobe_11101': {}},
                'wardrobe_11627': {}}
    return {'schema_id': SCHEMA, 'schema_version': VERSION, 'sections': sections,
            'status': {k: 'observed' for k in TYPES.values()}}


def rows_from(files):
    return {name: list(csv.DictReader(io.StringIO(raw.decode('utf-8-sig'))))
            for name, raw in files.items()}


def change(files, name, fn):
    reader = csv.DictReader(io.StringIO(files[name].decode('utf-8-sig')))
    rows = list(reader)
    fn(rows)
    stream = io.StringIO(newline='')
    writer = csv.DictWriter(stream, reader.fieldnames, lineterminator='\n')
    writer.writeheader()
    writer.writerows(rows)
    return {**files, name: stream.getvalue().encode('utf-8-sig')}


@pytest.fixture
def support_files():
    return serialize(support_document())


def test_observed_csv_roundtrip(support_files):
    document = deserialize(support_files, doll_ids=set(), remolding_uids=set())
    assert document == support_document()
    assert serialize(document) == support_files
    assert rows_from(support_files)['support_chips.csv'][-1]['player_amplification_level'] == ''


@pytest.mark.parametrize('name,field,value', [
    ('support_chips.csv', 'uid', '0100'),
    ('support_frame_slots.csv', 'uid', '0100'),
    ('support_formations.csv', 'position', '01'),
    ('support_settings.csv', 'level', '060'),
    ('support_units.csv', 'unit_id', '01001'),
    ('support_attributes.csv', 'attribute_id', '01'),
    ('account_status.csv', 'format_version', f'0{CSV_SCHEMA}'),
    ('support_chips.csv', 'uid', '18446744073709551616'),
    ('support_attributes.csv', 'value', '-1'),
    ('support_settings.csv', 'level', '６０'),
])
def test_reject_noncanonical_numeric_fields(support_files, name, field, value):
    invalid = change(support_files, name, lambda rows: rows[0].update({field: value}))
    with pytest.raises(ValueError, match='Numeric out of range|Invalid numeric field'):
        deserialize(invalid)


@pytest.mark.parametrize('name,field,value', [
    ('support_formations.csv', 'capacity_comparison_status', 'matches_both'),
    ('support_attributes.csv', 'normal_chip_sum', '999'),
    ('support_frame_slots.csv', 'static_slot_id', '1'),
    ('support_chips.csv', 'primary_base_value', '999'),
    ('support_chips.csv', 'secondary_value_reference_status', 'value_mismatch'),
    ('support_units.csv', 'skill_group_reference_status', 'unrecognized'),
])
def test_reject_forged_reference_projection(support_files, name, field, value):
    invalid = change(support_files, name, lambda rows: rows[0].update({field: value}))
    with pytest.raises(ValueError, match='mismatch'):
        deserialize(invalid)


def test_reject_duplicate_or_orphan_and_missing_csv(support_files):
    duplicate = change(support_files, 'support_chips.csv', lambda rows: rows.append(dict(rows[0])))
    with pytest.raises(ValueError, match='Duplicate'):
        deserialize(duplicate)
    orphan = change(support_files, 'support_attributes.csv', lambda rows: rows[0].update(formation_position='2'))
    with pytest.raises(ValueError, match='Unreferenced'):
        deserialize(orphan)
    incomplete = dict(support_files)
    incomplete.pop('support_frames.csv')
    with pytest.raises(ValueError, match='CSV set mismatch'):
        deserialize(incomplete)


def test_missing_is_not_observed_empty():
    doc = support_document()
    doc['sections'].pop('support_unit_ids')
    doc['status']['support_unit_ids'] = 'missing'
    files = serialize(doc)
    assert 'support_owned_units.csv' not in files
    assert deserialize(files) == doc
    doc['sections']['support_unit_ids'] = []
    doc['status']['support_unit_ids'] = 'observed'
    files = serialize(doc)
    assert rows_from(files)['support_owned_units.csv'] == []
    assert deserialize(files) == doc


@pytest.fixture
def view(support_files):
    deserialize(support_files)
    rows = rows_from(support_files)
    snapshot = baseline()
    stages = support_stage_candidates(SimpleNamespace(rows=rows))
    return SupportObservations({'reference_data': snapshot.metadata(), 'rows': rows,
                                'support_stages': stages}, snapshot)


def test_support_read_only_views_and_target_calculation(view):
    before = deepcopy(view.rows)
    assert len(view.reference['support_slots']) == 42
    assert view.capacity_limit(1) == 324
    assert view.chip_rows('normal')[0]['assignments'] == [(1, 6, 1)]
    assert view.chip_rows('special')[0]['assignments'] == [(1, None, 1)]
    assert view.special_effects(view.chip_rows('special')[0]) == []
    assert view.chip_name('normal', 'missing') == '미확인 참조'
    unit = view.unit_detail(view.units[1][0])
    assert unit['name'] and unit['stage']['status'] == 'matches_observed'
    assert view.suggest(1)['status'] == 'ok'
    assert view.suggest(1, full_layout=True)['status'] == 'ok'
    result = view.suggest_stages(1, {1: 6}, use_solver=False)
    assert result['status'] == 'ok'
    assert result['unit_stages'][0]['target_met'] is True
    assert result['suggested_panel'][5] >= 1075
    assert view.rows == before


def test_support_target_validation(view):
    assert view.suggest_stages(1, {1: 99})['status'] == 'invalid_targets'
    assert view.suggest_stages(1, {True: 6})['status'] == 'invalid_targets'
    view.attributes[1][0]['value'] = ''
    assert view.suggest_stages(1, {1: 6})['status'] == 'missing_attributes'


def test_support_cancellation_before_validation(view):
    with pytest.raises(InterruptedError):
        view.suggest_stages(1, {1: 6}, should_cancel=lambda: True)


def test_support_cancellation_after_validation(view):
    checks = iter([False, True])
    with pytest.raises(InterruptedError):
        view.suggest_stages(1, {1: 6}, should_cancel=lambda: next(checks))


def test_optional_state_classification(tmp_path):
    path = tmp_path / 'sidecar.csv'
    assert optional_state(Path.read_bytes, path) == ('missing', None)
    path.write_bytes(b'valid')
    assert optional_state(Path.read_bytes, path) == ('valid', b'valid')
    path.write_bytes(b'\xff')
    assert optional_state(lambda p: p.read_text(encoding='utf-8'), path) == ('invalid', None)
    def missing(_):
        raise FileNotFoundError()
    assert optional_state(missing, path) == ('invalid', None)
    assert optional_state(missing, b'embedded') == ('invalid', None)


def test_optional_state_dangling_link(tmp_path):
    path = tmp_path / 'sidecar.csv'
    try:
        path.symlink_to(tmp_path / 'missing.csv')
    except (OSError, NotImplementedError):
        pytest.skip('symlink unavailable')
    assert optional_state(Path.read_bytes, path) == ('invalid', None)


def test_optional_state_failed_path_probe(tmp_path, monkeypatch):
    def missing(_):
        raise FileNotFoundError()
    def inaccessible(_):
        raise PermissionError()
    monkeypatch.setattr('gf2_account_import.bundle_import.os.lstat', inaccessible)
    assert optional_state(missing, tmp_path / 'sidecar.csv') == ('invalid', None)
