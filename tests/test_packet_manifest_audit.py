"""Synthetic, non-sensitive packet index tests. Never touch private captures."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import zipfile

import pytest

TOOL = Path(__file__).resolve().parents[1] / 'tools/audit_packet_manifests.py'
spec = importlib.util.spec_from_file_location('capture_audit_rc48', TOOL)
assert spec is not None and spec.loader is not None
audit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(audit)


def capture(path, types, *, declared=None, truncated=False):
    counts = {str(v): types.count(v) for v in set(types)} if declared is None else declared
    manifest = {'total_payloads': len(types), 'payload_type_counts': counts,
                'raw_truncated': truncated, 'raw_skipped_records': 0,
                'account_uid': 'SECRET-DO-NOT-LEAK', 'markers': ['PRIVATE-MARKER']}
    index = [{'payload_type': v, 'size_bytes': 15, 'flow_number': 'SECRET-FLOW', 'shape_category': 'protobuf_shaped'} for v in types]
    with zipfile.ZipFile(path, 'w') as zf:
        zf.writestr('manifest.json', json.dumps(manifest))
        zf.writestr('payload_index.jsonl', '\n'.join(json.dumps(v) for v in index))
        zf.writestr('raw/11021/secret.bin', 'SECRET-RAW-PACKET')
    return path


def test_compare_only_aggregates_types_never_private_fields(tmp_path):
    a = capture(tmp_path/'a.zip', [11021, 11061, 11101, 11101, 22062])
    b = capture(tmp_path/'b.zip', [11021, 11101, 11627, 22062])
    report = audit.compare_capture_indexes(a, b)
    assert report['union_types'] == 5
    assert report['shared_types'] == 3
    assert report['first_only_types'] == {'11061': 1}
    assert report['second_only_types'] == {'11627': 1}
    assert report['shared_count_changes']['11101'] == {'first': 2, 'second': 1}
    text = json.dumps(report)
    assert not any(s in text for s in ('SECRET', 'raw/11021', 'account_uid', 'flow_number'))
    assert report['first']['login_expected_missing']
    assert report['exclusive_shape_categories']['first'] == {'11061': ['protobuf_shaped']}


def test_manifest_index_count_mismatch_rejected(tmp_path):
    source = capture(tmp_path/'bad.zip', [22062], declared={'22062': 2})
    with pytest.raises(ValueError, match='건수'):
        audit.read_capture_index(source)


def test_non_numeric_or_missing_type_rejected(tmp_path):
    source = capture(tmp_path/'bad.zip', [11021], declared={'a': 1})
    with pytest.raises(ValueError, match='유형'):
        audit.read_capture_index(source)
    with zipfile.ZipFile(source, 'w') as zf:
        zf.writestr('manifest.json', '{}')
    with pytest.raises(ValueError, match='필수'):
        audit.read_capture_index(source)


def test_manifests_are_read_only(tmp_path):
    a = capture(tmp_path/'a.zip', [11021, 11101])
    b = capture(tmp_path/'b.zip', [11021])
    content_before = (a.read_bytes(), b.read_bytes())
    audit.compare_capture_indexes(a, b)
    assert (a.read_bytes(), b.read_bytes()) == content_before


def test_oversized_manifest_rejected_without_loading_raw(tmp_path):
    source = tmp_path/'oversize.zip'
    with zipfile.ZipFile(source, 'w') as zf:
        zf.writestr('manifest.json', b' ' * (512 * 1024 + 1))
        zf.writestr('payload_index.jsonl', '')
    with pytest.raises(ValueError, match='크기'):
        audit.read_capture_index(source)
