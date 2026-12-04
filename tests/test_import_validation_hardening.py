from __future__ import annotations

import json
import zipfile

import pytest

from gfl2tool import reference
from gfl2tool.repository import Repository
from gfl2tool.services.data_exchange import import_all_reference_data, import_user_data_bundle, import_user_csv_bundle
from gfl2tool.services.remote_catalog import _safe_relative


def test_catalog_rejects_absolute_windows_drive_and_dot_paths():
    for unsafe in ("/api/v1/dolls.json", "../api/v1/dolls.json", "C:/escape.txt",
                   "api/v1/../other.json", r"C:\\escape.txt", "api//manifest.json", "./latest.json"):
        with pytest.raises(ValueError):
            _safe_relative(unsafe)
    assert _safe_relative("api/v1/dolls.json") == "api/v1/dolls.json"


@pytest.mark.parametrize("member", ["../escape.json", "/root.json", "C:/bad.json", r"..\\bad.json"])
def test_all_importers_reject_unsafe_zip_member_before_extraction(tmp_path, member):
    archive = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(archive, "w") as out:
        out.writestr("manifest.json", "{}")
        out.writestr(member, "{}")
    with Repository(tmp_path / "account.db") as repo:
        with pytest.raises(ValueError, match="안전하지 않은 경로"):
            import_user_csv_bundle(repo, archive)
        with pytest.raises(ValueError, match="안전하지 않은 경로"):
            import_user_data_bundle(repo, archive)
        with pytest.raises(ValueError, match="안전하지 않은 경로"):
            import_all_reference_data(tmp_path / "reference", archive)


def test_reference_archive_manifest_cannot_escape_extraction_directory(tmp_path):
    archive = tmp_path / "manifest-traversal.zip"
    with zipfile.ZipFile(archive, "w") as out:
        out.writestr("manifest.json", json.dumps({
            "schema_id": "gfl2-reference-exchange", "schema_version": 1,
            "datasets": [{"key": "dolls", "file": "../../target.json"}],
        }))
    with pytest.raises(ValueError, match="안전하지 않은 경로"):
        import_all_reference_data(tmp_path / "reference", archive)


def test_corrupt_reference_override_keeps_working_bundled_rules(tmp_path):
    directory = tmp_path / "reference_data"
    directory.mkdir(parents=True)
    (directory / "remolding_rules.json").write_text(json.dumps({"options": [], "characters": "bad"}), encoding="utf-8")
    reference.configure_override_root(tmp_path)
    try:
        assert len(reference.remolding_characters()) >= 60
        assert "faelynn" in reference.remolding_characters()
    finally:
        reference.configure_override_root(None)
