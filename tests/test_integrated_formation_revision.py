"""RC34: file-backed equipment/reference revisions must invalidate previews."""
from __future__ import annotations

import os
from pathlib import Path
from unittest.mock import patch

import pytest

from gfl2tool.services.integrated_formation_revision import (
    formation_file_token, formation_inputs_current,
)
from gfl2tool.services.integrated_formation import _audit_final_ownership


def _profile(tmp_path: Path) -> Path:
    return tmp_path / 'account.db'


def _write(db_path: Path, relative: str, value: str) -> Path:
    path = db_path.parent / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(value, encoding='utf-8')
    return path


def test_new_or_removed_user_sidecar_invalidates_preview(tmp_path):
    db = _profile(tmp_path)
    original = formation_file_token(db)
    assert len(original) >= 3
    assert all(marker == 'missing' for _name, marker in original)
    sidecar = _write(db, 'master_data/tactic_equipment_user.json', '{"schema":1}')
    created = formation_file_token(db)
    assert created != original
    assert not formation_inputs_current(original, original, created, created)
    sidecar.unlink()
    assert formation_file_token(db) == original


def test_same_length_and_restored_mtime_still_detected(tmp_path):
    db = _profile(tmp_path)
    sidecar = _write(db, 'master_data/tactic_equipment_user.json', 'a' * 100)
    old = formation_file_token(db)
    stat = sidecar.stat()
    sidecar.write_text('b' * 100, encoding='utf-8')
    os.utime(sidecar, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    new = formation_file_token(db)
    assert old != new  # mtime/size-only snapshots would miss this.
    assert formation_inputs_current(old, old, old, old)
    assert not formation_inputs_current(old, old, new, new)


@pytest.mark.parametrize('file', [
    'remolding_allocation_priorities.json',
    'reference_data/account_reference.json',
    'reference_data/program_dolls.json',
    'reference_data/dolls.json',
    'reference_data/tactic_equipment_catalog.json',
    'reference_data/program_version.json',
    'reference_data/remolding_rules.json',
    'reference_data/program_remolding_catalog.json',
])
def test_reference_update_invalidates_preview(tmp_path, file):
    db = _profile(tmp_path)
    old = formation_file_token(db)
    _write(db, file, '{"version": 1}')
    assert formation_file_token(db) != old


def test_token_is_stable_and_does_not_expose_private_content(tmp_path):
    db = _profile(tmp_path)
    uid = '9876543210123456789'
    _write(db, 'master_data/tactic_equipment_user.json', uid)
    before = formation_file_token(db)
    assert before == formation_file_token(db)
    assert uid not in repr(before)
    assert all('sha256:' in value or value == 'missing' for _, value in before)


def test_change_during_digest_rejected(tmp_path):
    db = _profile(tmp_path)
    path = _write(db, 'master_data/tactic_equipment_user.json', '{"x":1}')
    original_stat = Path.stat

    def replacement(self, *args, **kwargs):
        stat = original_stat(self, *args, **kwargs)
        if self == path:
            path.write_text('{"x":2}', encoding='utf-8')
        return stat

    with patch.object(Path, 'stat', replacement):
        with pytest.raises(ValueError, match='변경'):
            formation_file_token(db)


def test_owner_audit_does_not_trust_unknown_weapon_or_missing_key_record():
    imported = {
        'dolls': {'1': {'weapon_uid': '101', 'common_key_uids': ['k1']}},
        'common_keys_by_uid': {'k1': {}},
        'weapons_by_uid': {'999': {'equipped_doll_id': 1}},
        'attachments_by_uid': {'p1': {'weapon_uid': '101'}},
    }
    plan = {'members': [{'doll_id': 1}]}
    with pytest.raises(ValueError, match='무기.*보유|보유.*무기'):
        _audit_final_ownership(imported, {'rows': []}, {'rows': [
            {'doll_id': 1, 'rows': [{'old_uid': 'p1', 'new_uid': 'p1'}]}
        ]}, plan)
    imported['weapons_by_uid']['101'] = {'equipped_doll_id': 1}
    del imported['dolls']['1']['common_key_uids']
    with pytest.raises(ValueError, match='키.*장착.*정보'):
        _audit_final_ownership(imported, {'rows': [
            {'doll_id': 1, 'old_uids': [], 'new_uids': []}
        ]}, {'rows': []}, plan)
