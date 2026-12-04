"""Release candidate regression tests that do not require a running Qt desktop."""
from __future__ import annotations

import importlib.util
from pathlib import Path
import zipfile

import pytest

from gfl2tool import __version__
from gfl2tool.services.app_update import ApplicationUpdater
from gfl2tool.services import ocr_import

ROOT = Path(__file__).resolve().parents[1]


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def test_release_candidate_identity_and_named_source_archive(tmp_path):
    # Future RC releases must not require editing the same test's version literals.
    version = __version__
    assert f'__version__ = "{version}"' in _read("src/gfl2tool/_version.py")
    spec = importlib.util.spec_from_file_location("rc_packager", ROOT / "tools/package_release.py")
    assert spec and spec.loader
    packager = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(packager)
    assert packager._source_release_stem("1.0.9-RC7") == "gfl2-tools-v1.0.9-source-RC7"
    assert packager._source_release_stem("1.0.10") == "gfl2-tools-v1.0.10-source"
    archive, _, _ = packager.package(version, tmp_path)
    assert archive.name == f"{packager._source_release_stem(version)}.zip"
    with zipfile.ZipFile(archive) as zf:
        assert zf.testzip() is None
        assert version.encode() in zf.read("src/gfl2tool/_version.py")
        validated, _ = ApplicationUpdater.validate_release_package(archive.read_bytes(), expected_version=version)
        assert validated == version


def test_direct_link_extracts_prerelease_from_filename():
    updater = ApplicationUpdater(Path("/unused"))
    assert ApplicationUpdater._version_from_asset_name("gfl2-tools-v1.0.9-source-RC2.zip") == "1.0.9-RC2"
    assert ApplicationUpdater._version_from_asset_name("gfl2-tools-v1.0.9-RC2-source.zip").lower() == "1.0.9-rc2"
    assert ApplicationUpdater.version_is_newer("1.0.9", "1.0.9-RC2") is True
    assert ApplicationUpdater.version_is_newer("1.0.9-RC2", "1.0.9") is False
    result = updater._latest_release("https://example.com/gfl2-tools-v1.0.9-source-RC2.zip")
    assert result["version"] == "1.0.9-RC2"


def test_target_editor_preserves_readable_numeric_columns_at_narrow_width():
    source = _read("src/gfl2tool/qtui/dialogs/remolding_profiles.py")
    cls = source.split("class TargetProfileDialog", 1)[1].split("class SlotProfileDialog", 1)[0]
    rows = cls.split("def _add_row", 1)[1].split("def _remove_row", 1)[0]
    assert 'self.spin = QLineEdit' in source
    assert 'QIntValidator(self.minimum, self.maximum' in source
    assert 'TargetNumberEdit' in source
    assert 'self.down.setFixedWidth(30)' in source
    assert 'self.up.setFixedWidth(30)' in source
    assert 'numeric.addLayout(column, 1)' in rows
    assert 'layout.addLayout(title_row)' in rows
    assert 'layout.addLayout(numeric)' in rows
    assert '"목표 레벨"' in rows and '"가중치"' in rows and '"우선순위"' in rows
    assert 'dialog_layout(self, preferred=(810, 730), minimum=(660, 555))' in cls


def test_ocr_late_results_are_guarded_by_scan_generation():
    source = _read("src/gfl2tool/qtui/data_entry.py")
    assert 'self._live_generation += 1' in source.split('def stop_continuous', 1)[1].split('def _grab_live_image', 1)[0]
    start = source.split('def _start_live_ocr', 1)[1].split('def _live_ocr_failed', 1)[0]
    assert 'generation = self._live_generation' in start
    assert 'g == self._live_generation' in start
    assert 'if self._working:' in start
    assert 'self._live_ocr_ready(sig, result)' in start
    assert 'self._live_gate.mark_ocr(signature)' in start  # failed saves do not spin


def test_ocr_engine_check_caches_language_probe_and_allows_refresh(monkeypatch):
    ocr_import._engine_status_cache = None
    calls = []
    monkeypatch.setattr(ocr_import, 'find_tesseract', lambda: '/fake/tesseract')
    class Result:
        returncode = 0
        stdout = 'List of available languages (2):\neng\nkor\n'
    monkeypatch.setattr(ocr_import.subprocess, 'run', lambda *args, **kwargs: (calls.append(args) or Result()))
    monkeypatch.setattr(ocr_import.time, 'monotonic', lambda: 100.0)
    try:
        first = ocr_import.ocr_engine_status()
        second = ocr_import.ocr_engine_status()
        assert first['korean'] and first['english']
        assert first == second
        assert len(calls) == 1
        first['languages'].append('fake')
        assert 'fake' not in ocr_import.ocr_engine_status()['languages']
        refreshed = ocr_import.ocr_engine_status(refresh=True)
        assert len(calls) == 2
        assert 'fake' not in refreshed['languages']
    finally:
        ocr_import._engine_status_cache = None
