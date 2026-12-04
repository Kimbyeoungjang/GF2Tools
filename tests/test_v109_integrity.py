"""Regressions for v1.0.9 RC8 exchange/backup safety."""
from __future__ import annotations

import json
import warnings
import zipfile
from pathlib import Path

import pytest

from gfl2tool import reference
from gfl2tool.repository import Repository
from gfl2tool.services import data_exchange
from gfl2tool.services.automatic_backup import read_auto_backup_state, auto_backup_due
from gfl2tool.services.data_backup import _iter_data_files


def _zip_with_members(tmp_path: Path, members: list[tuple[str, str | zipfile.ZipInfo]]) -> Path:
    archive = tmp_path / "malformed.zip"
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", UserWarning)
        with zipfile.ZipFile(archive, "w") as out:
            out.writestr("manifest.json", "{}")
            for name, content in members:
                if isinstance(content, zipfile.ZipInfo):
                    out.writestr(content, "external")
                else:
                    out.writestr(name, content)
    return archive


@pytest.mark.parametrize("names", [
    ["Dolls.json", "dolls.json"],
    ["foo", "foo/bar.json"],
    ["data/file.json", "data/file.json"],
    ["CON.json"],
    ["data/trailing. "],
    ["data/bad\\name.json"],
])
def test_untrusted_exchange_zip_rejects_collisions_and_nonportable_paths(tmp_path, names):
    archive = _zip_with_members(tmp_path, [(name, "{}") for name in names])
    with pytest.raises(ValueError, match="ZIP"):
        data_exchange._extract_checked_zip(archive, tmp_path / "unpacked")


def test_exchange_zip_rejects_symlink_member(tmp_path):
    symlink = zipfile.ZipInfo("unsafe-link")
    symlink.create_system = 3
    symlink.external_attr = (0o120777 << 16)
    archive = _zip_with_members(tmp_path, [("unsafe-link", symlink)])
    with pytest.raises(ValueError, match="심볼릭"):
        data_exchange._extract_checked_zip(archive, tmp_path / "unpacked")


def test_user_dataset_single_import_rolls_back_partial_file_write(tmp_path, monkeypatch):
    with Repository(tmp_path / "source" / "gfl2.db") as source:
        folder = source.path.parent / "tactics"
        folder.mkdir()
        (folder / "library.json").write_text('{"version":2}')
        (folder / "overlay_state.json").write_text('{"overlay":2}')
        exported = tmp_path / "tactics.json"
        data_exchange.export_user_dataset(source, "tactics", exported)
    with Repository(tmp_path / "dest" / "gfl2.db") as dest:
        folder = dest.path.parent / "tactics"
        folder.mkdir()
        (folder / "library.json").write_text('{"version":1}')
        (folder / "overlay_state.json").write_text('{"overlay":1}')
        before = [(folder / name).read_bytes() for name in ("library.json", "overlay_state.json")]
        actual_write = data_exchange.atomic_write_json
        def failing_write(path, *args, **kwargs):
            if Path(path).name == "overlay_state.json":
                raise OSError("deliberate failure")
            return actual_write(path, *args, **kwargs)
        monkeypatch.setattr(data_exchange, "atomic_write_json", failing_write)
        with pytest.raises(OSError, match="deliberate"):
            data_exchange.import_user_dataset(dest, "tactics", exported)
        assert [(folder / name).read_bytes() for name in ("library.json", "overlay_state.json")] == before


def test_full_reference_import_rolls_back_all_file_changes_on_write_failure(tmp_path, monkeypatch):
    origin = tmp_path / "origin"
    target = tmp_path / "target"
    reference.configure_override_root(origin)
    try:
        archive = tmp_path / "reference.zip"
        data_exchange.export_all_reference_data(origin, archive)
        ref_folder = target / "reference_data"
        ref_folder.mkdir(parents=True)
        old_path = ref_folder / "dolls.json"
        old_bytes = b'{"1008":"old"}'
        old_path.write_bytes(old_bytes)
        actual_write = data_exchange.atomic_write_json
        count = 0
        def failing_write(path, *args, **kwargs):
            nonlocal count
            count += 1
            if count == 3:
                raise OSError("staged write failure")
            return actual_write(path, *args, **kwargs)
        monkeypatch.setattr(data_exchange, "atomic_write_json", failing_write)
        with pytest.raises(OSError, match="staged write failure"):
            data_exchange.import_all_reference_data(target, archive)
        assert old_path.read_bytes() == old_bytes
        assert sorted(file.name for file in ref_folder.iterdir()) == ["dolls.json"]
    finally:
        reference.configure_override_root(None)


def test_export_failure_leaves_previous_archive_and_no_temporary_zip(tmp_path, monkeypatch):
    destination = tmp_path / "archive.zip"
    destination.write_bytes(b"old archive bytes")
    real_write = zipfile.ZipFile.write
    def failing_write(self, *args, **kwargs):
        raise OSError("deliberate export failure")
    monkeypatch.setattr(zipfile.ZipFile, "write", failing_write)
    reference.configure_override_root(tmp_path / "reference")
    try:
        with pytest.raises(OSError, match="deliberate"):
            data_exchange.export_all_reference_data(tmp_path / "reference", destination)
        assert destination.read_bytes() == b"old archive bytes"
        assert not list(tmp_path.glob(".archive.zip.*.tmp"))
    finally:
        reference.configure_override_root(None)


@pytest.mark.parametrize("schema", ["broken", {"not": "integer"}, [], "Infinity"])
def test_invalid_auto_backup_schema_is_treated_as_missing_state(tmp_path, schema):
    (tmp_path / "auto_backup_state.json").write_text(
        json.dumps({"schema": schema, "last_success_at": "2026-11-19T00:00:00+00:00"}), encoding="utf-8",
    )
    assert read_auto_backup_state(tmp_path)["last_success_at"] == ""
    assert auto_backup_due(tmp_path, interval_days=7) is True


def test_backup_excludes_symlink_to_outside_user_data(tmp_path):
    inside = tmp_path / "data"
    inside.mkdir()
    (inside / "safe.json").write_text('{}', encoding='utf-8')
    external = tmp_path / "secret.txt"
    external.write_text("do-not-back-up", encoding="utf-8")
    link = inside / "external.json"
    try:
        link.symlink_to(external)
    except (OSError, NotImplementedError):
        pytest.skip("Symlinks unavailable on this filesystem")
    files = _iter_data_files(inside, inside / "gfl2.db")
    assert [file.name for file in files] == ["safe.json"]

@pytest.mark.parametrize("bad", ["data/CON.json", "data/AUX", "data/report. ", "data/file:stream"])
def test_full_backup_rejects_portably_invalid_windows_filename(tmp_path, bad):
    from gfl2tool.services.data_backup import BACKUP_SCHEMA, MANIFEST_NAME, BackupFormatError, _validated_archive_members
    archive = tmp_path / "backup.zip"
    with zipfile.ZipFile(archive, "w") as writer:
        writer.writestr(MANIFEST_NAME, json.dumps({"schema": BACKUP_SCHEMA, "application": "GFL2 Tools"}))
        writer.writestr(bad, "payload")
    with zipfile.ZipFile(archive) as reader:
        with pytest.raises(BackupFormatError, match="안전하지"):
            _validated_archive_members(reader)


def test_full_backup_rejects_parent_file_child_path_collision(tmp_path):
    from gfl2tool.services.data_backup import BACKUP_SCHEMA, MANIFEST_NAME, BackupFormatError, _validated_archive_members
    archive = tmp_path / "backup.zip"
    with zipfile.ZipFile(archive, "w") as writer:
        writer.writestr(MANIFEST_NAME, json.dumps({"schema": BACKUP_SCHEMA, "application": "GFL2 Tools"}))
        writer.writestr("data/nested", "not-a-directory")
        writer.writestr("data/nested/item.json", "{}")
    with zipfile.ZipFile(archive) as reader:
        with pytest.raises(BackupFormatError, match="충돌"):
            _validated_archive_members(reader)


def test_auto_backup_state_invalid_utf8_is_treated_as_missing(tmp_path):
    (tmp_path / 'auto_backup_state.json').write_bytes(b'\xff\xfe')
    assert read_auto_backup_state(tmp_path)['last_success_at'] == ''
    assert auto_backup_due(tmp_path, 7)


@pytest.mark.parametrize('date', ['0001-01-01T00:00:00+01:00', '9999-12-31T23:59:59-01:00', 'invalid'])
def test_auto_backup_state_unrepresentable_utc_is_treated_as_missing(tmp_path, date):
    (tmp_path / 'auto_backup_state.json').write_text(
        json.dumps({'schema': 1, 'last_success_at': date}), encoding='utf-8',
    )
    assert auto_backup_due(tmp_path, 7)
