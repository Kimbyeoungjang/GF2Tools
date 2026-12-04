"""Corrupt or malicious full-backup ZIPs must be rejected before extraction."""
import json
import zipfile

import pytest

from gfl2tool.services.data_backup import (
    BACKUP_SCHEMA,
    MANIFEST_NAME,
    BackupFormatError,
    _validated_archive_members,
)


def _payload():
    return json.dumps({"schema": BACKUP_SCHEMA, "application": "GFL2 Tools"})


def _check(tmp_path, entries):
    path = tmp_path / "input.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(MANIFEST_NAME, _payload())
        for name, contents in entries:
            archive.writestr(name, contents)
    with zipfile.ZipFile(path) as archive:
        return _validated_archive_members(archive)


def test_valid_full_backup_members(tmp_path):
    assert len(_check(tmp_path, [("data/file.json", "{}")])) == 2


@pytest.mark.parametrize("bad", [
    "../escape.txt", "data/../../escape.txt", "data/C:/temp.txt", "data/./n.txt",
    "data//oops", "data/..\\escape.txt", "data\\folder.txt", "/data/out.txt",
])
def test_unsafe_backup_paths_rejected_before_extract(tmp_path, bad):
    with pytest.raises(BackupFormatError):
        _check(tmp_path, [(bad, "x")])


def test_duplicate_zip_members_rejected(tmp_path):
    with pytest.warns(UserWarning, match="Duplicate"):
        with pytest.raises(BackupFormatError, match="중복"):
            _check(tmp_path, [("data/dup.json", "1"), ("data/dup.json", "2")])


def test_large_manifest_declared_size_rejected(tmp_path, monkeypatch):
    path = tmp_path / "one.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(MANIFEST_NAME, _payload())
    with zipfile.ZipFile(path) as archive:
        info = archive.getinfo(MANIFEST_NAME)
        monkeypatch.setattr(info, "file_size", 3 * 1024**2)
        with pytest.raises(BackupFormatError, match="정보"):
            _validated_archive_members(archive)


def test_large_total_declared_size_rejected(tmp_path, monkeypatch):
    path = tmp_path / "one.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(MANIFEST_NAME, _payload())
        archive.writestr("data/large.bin", b"hi")
    with zipfile.ZipFile(path) as archive:
        info = archive.getinfo("data/large.bin")
        monkeypatch.setattr(info, "file_size", 5 * 1024**3)
        with pytest.raises(BackupFormatError, match="압축 해제"):
            _validated_archive_members(archive)


def test_invalid_schema_type_is_controlled_error(tmp_path):
    path = tmp_path / "invalid-schema.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(MANIFEST_NAME, json.dumps({"schema": {"unexpected": 1}, "application": "GFL2 Tools"}))
    with zipfile.ZipFile(path) as archive:
        with pytest.raises(BackupFormatError, match="스키마"):
            _validated_archive_members(archive)


def test_portable_case_insensitive_collision_rejected(tmp_path):
    with pytest.raises(BackupFormatError, match="대소문자"):
        _check(tmp_path, [("data/Test.json", "1"), ("data/test.json", "2")])
