"""RC51: keep inactive AI strategies without breaking old CSV backups."""
import csv
import io
import pytest
from gfl2tool import account_extension as ae, account_csv


def n(v):
    data = bytearray()
    while v >= 128:
        data.append((v & 127) | 128)
        v >>= 7
    return bytes(data + bytes((v,)))

def var(k, value):
    return n(k << 3) + n(value)

def message(k, value):
    return n((k << 3) | 2) + n(len(value)) + value


def document():
    older = var(1, 2) + message(2, message(1, var(1, 45) + var(2, 9)))
    active = var(1, 3) + message(2, message(1, var(1, 47) + var(2, 10)))
    settings = var(1, 259) + message(2, older) + message(2, active)
    collector = ae.ExtensionCollector()
    collector.observe(11101, message(1, var(1, 1049) + message(57, settings)))
    result = collector.document()
    assert result['status']['dolls'] == 'observed'
    return result


def test_saved_strategy_roundtrip_with_optional_pair():
    source = document()
    files = account_csv.serialize(source)
    assert 'doll_saved_strategies.csv' in files
    assert 'doll_saved_strategy_skills.csv' in files
    row = source['sections']['dolls']['rows']['1049']['skill_setting_raw']
    assert row['submode_raw'] == 3
    assert row['saved_variants_raw'] == [{'submode_raw': 2,
                                         'entries': [{'skill_id': 45, 'parameter_raw': 9}]}]
    assert account_csv.deserialize(files) == source


def test_empty_saved_variant_is_preserved():
    source = document()
    variants = source['sections']['dolls']['rows']['1049']['skill_setting_raw']['saved_variants_raw']
    variants[0]['entries'].clear()
    files = account_csv.serialize(source)
    names = list(csv.DictReader(io.StringIO(files['doll_saved_strategies.csv'].decode('utf-8-sig'))))
    assert len(names) == 1
    assert account_csv.deserialize(files) == source


def test_old_capture_without_pair_still_imports():
    source = document()
    del source['sections']['dolls']['rows']['1049']['skill_setting_raw']['saved_variants_raw']
    files = account_csv.serialize(source)
    assert 'doll_saved_strategies.csv' not in files
    assert 'doll_saved_strategy_skills.csv' not in files
    assert account_csv.deserialize(files) == source


def test_missing_sidecar_is_rejected():
    files = account_csv.serialize(document())
    del files['doll_saved_strategy_skills.csv']
    with pytest.raises(ValueError, match='Incomplete saved strategy'):
        account_csv.deserialize(files)


def test_orphan_saved_strategy_entry_is_rejected():
    files = account_csv.serialize(document())
    raw = files['doll_saved_strategy_skills.csv'].decode('utf-8-sig')
    files['doll_saved_strategy_skills.csv'] = raw.replace('1049,1,1,45,9', '9999,1,1,45,9').encode('utf-8-sig')
    with pytest.raises(ValueError, match='Unreferenced'):
        account_csv.deserialize(files)


def test_invalid_duplicate_submodes_rejected():
    source = document()
    source['sections']['dolls']['rows']['1049']['skill_setting_raw']['saved_variants_raw'][0]['submode_raw'] = 3
    with pytest.raises(ValueError, match='중복 전략'):
        ae.validate_document(source)


def test_legacy_capture_keeps_original_single_active_variant():
    one = message(2, var(1, 2) + message(2, b''))
    collector = ae.ExtensionCollector()
    collector.observe(11101, message(1, var(1, 1049) + message(57, var(1, 257) + one)))
    assert 'saved_variants_raw' not in collector.document()['sections']['dolls']['rows']['1049']['skill_setting_raw']


def test_empty_saved_strategy_sidecar_cannot_silently_disappear():
    files = account_csv.serialize(document())
    for name in ('doll_saved_strategies.csv', 'doll_saved_strategy_skills.csv'):
        files[name] = files[name].split(b'\n', 1)[0] + b'\n'
    with pytest.raises(ValueError, match='Empty saved strategy'):
        account_csv.deserialize(files)
